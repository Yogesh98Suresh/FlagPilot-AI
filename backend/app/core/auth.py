"""Auth0 RS256 access-token verification and server-side tenant resolution."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from jwt import PyJWKClient, PyJWTError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.tenancy import organization_context
from app.models.db_models import OrganizationMembershipRecord, OrganizationRecord, UserRecord

_jwks_clients: dict[str, PyJWKClient] = {}
_revoked_tokens: set[str] = set()


def revoke_token(token: str) -> None:
    """Register an access token as revoked upon explicit logout."""
    if token and token.strip():
        _revoked_tokens.add(token.strip())


def is_token_revoked(token: str) -> bool:
    """Check if an access token has been revoked."""
    return bool(token and token.strip() in _revoked_tokens)


def clear_revoked_tokens() -> None:
    """Reset revoked tokens cache (used in test isolation)."""
    _revoked_tokens.clear()


@dataclass(frozen=True)
class VerifiedPrincipal:
    subject: str
    claims: dict


@dataclass(frozen=True)
class TenantContext:
    user: UserRecord
    organization: OrganizationRecord
    membership: OrganizationMembershipRecord


def verify_access_token(token: str, settings: Settings) -> VerifiedPrincipal:
    if is_token_revoked(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "session_revoked", "message": "This session has been logged out and invalidated."},
        )
    if not settings.auth0_configured:
        raise HTTPException(status_code=503, detail={"code": "auth0_setup_required", "message": "Auth0 API settings are required."})
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise PyJWTError("Unsupported signing key")
        issuer = settings.resolved_auth0_issuer
        client = _jwks_clients.get(issuer)
        if client is None:
            client = PyJWKClient(f"{issuer}.well-known/jwks.json", cache_jwk_set=True, lifespan=300, timeout=5)
            _jwks_clients[issuer] = client
        key = client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=settings.auth0_audience,
            issuer=issuer,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            leeway=30,
        )
        if not isinstance(claims.get("sub"), str) or not claims["sub"].strip():
            raise PyJWTError("Missing subject")
        return VerifiedPrincipal(subject=claims["sub"], claims=claims)
    except HTTPException:
        raise
    except Exception as exc:
        # Do not expose token, claim, or JWKS details to callers.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail={"code": "invalid_access_token", "message": "A valid Auth0 API access token is required."}) from exc


async def get_verified_principal(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> VerifiedPrincipal:
    scheme, separator, credential = (authorization or "").partition(" ")
    if not separator or scheme.lower() != "bearer" or not credential.strip():
        raise HTTPException(status_code=401, detail={"code": "missing_bearer_token", "message": "Bearer access token required."})
    return await run_in_threadpool(verify_access_token, credential.strip(), settings)


def resolve_local_user(db: Session, principal: VerifiedPrincipal, *, create: bool = True) -> UserRecord:
    user = db.scalar(select(UserRecord).where(UserRecord.auth0_sub == principal.subject))
    if user is None and create:
        user = UserRecord(
            id=f"usr-{uuid.uuid4().hex}",
            auth0_sub=principal.subject,
            is_active=True,
        )
        db.add(user)
    if user is None:
        raise HTTPException(status_code=404, detail={"code": "local_user_not_found", "message": "Complete the authenticated profile request before administrative bootstrap."})
    if not user.is_active:
        raise HTTPException(status_code=403, detail={"code": "user_disabled", "message": "This account is disabled."})
    if create:
        # These values are sourced only from a signature-verified access token.
        user.email = principal.claims.get("email") if isinstance(principal.claims.get("email"), str) else user.email
        user.display_name = principal.claims.get("name") if isinstance(principal.claims.get("name"), str) else user.display_name
        db.commit()
        db.refresh(user)
    return user


async def get_local_user(
    principal: VerifiedPrincipal = Depends(get_verified_principal),
    db: Session = Depends(get_db),
) -> UserRecord:
    return resolve_local_user(db, principal)


async def get_tenant_context(
    requested_organization: str | None = Header(default=None, alias="X-Organization-Id"),
    principal: VerifiedPrincipal = Depends(get_verified_principal),
    db: Session = Depends(get_db),
) -> AsyncIterator[TenantContext]:
    user = resolve_local_user(db, principal)
    memberships = db.scalars(
        select(OrganizationMembershipRecord)
        .where(OrganizationMembershipRecord.user_id == user.id, OrganizationMembershipRecord.status == "active")
        .order_by(OrganizationMembershipRecord.created_at)
    ).all()
    if not memberships:
        raise HTTPException(status_code=403, detail={"code": "organization_membership_required", "message": "An active organization membership is required."})
    if requested_organization:
        membership = next((m for m in memberships if m.organization_id == requested_organization), None)
        if membership is None:
            raise HTTPException(status_code=404, detail={"code": "organization_not_found", "message": "Organization not found."})
    elif len(memberships) == 1:
        membership = memberships[0]
    else:
        raise HTTPException(status_code=400, detail={"code": "organization_selection_required", "message": "Select an authorized organization."})
    organization = db.get(OrganizationRecord, membership.organization_id)
    if organization is None:
        raise HTTPException(status_code=403, detail={"code": "organization_unavailable", "message": "Organization is unavailable."})
    with organization_context(organization.id):
        yield TenantContext(user=user, organization=organization, membership=membership)


def require_roles(*roles: str):
    async def dependency(context: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if context.membership.role not in roles:
            raise HTTPException(status_code=403, detail={"code": "permission_denied", "message": "Your organization role does not permit this action."})
        return context
    return dependency
