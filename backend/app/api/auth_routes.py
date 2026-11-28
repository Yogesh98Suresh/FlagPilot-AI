"""Authenticated profile, organization discovery, and organization administration."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import (
    TenantContext,
    VerifiedPrincipal,
    get_local_user,
    get_tenant_context,
    get_verified_principal,
    require_roles,
    revoke_token,
)
from app.core.database import get_db
from app.core.config import Settings, get_settings
from app.models.db_models import (
    LOCAL_ORGANIZATION_ID,
    AuditLogRecord,
    OrganizationMembershipRecord,
    OrganizationRecord,
    UserRecord,
    utc_now,
)

router = APIRouter(prefix="/api", tags=["Authentication and organizations"])
public_router = APIRouter(prefix="/api", tags=["Health"])


@public_router.get("/health")
def health(settings: Settings = Depends(get_settings)) -> dict:
    return {
        "status": "ok", "service": settings.app_name, "environment": settings.app_env,
        "flagsmith_configured": settings.has_flagsmith_token,
        "demo_mode_enabled": settings.demo_mode_enabled, "ai_provider": settings.ai_provider,
        "ai_credentials_configured": settings.has_ai_credentials,
    }


@router.get("/auth/me")
def me(principal: VerifiedPrincipal = Depends(get_verified_principal), db: Session = Depends(get_db)) -> dict:
    user = __resolve(principal, db)
    return {"id": user.id, "sub": user.auth0_sub, "email": user.email, "display_name": user.display_name, "is_active": user.is_active}


@router.post("/auth/logout")
def logout(
    authorization: str | None = Header(default=None),
    principal: VerifiedPrincipal = Depends(get_verified_principal),
    db: Session = Depends(get_db),
) -> dict:
    scheme, separator, credential = (authorization or "").partition(" ")
    if separator and scheme.lower() == "bearer" and credential.strip():
        revoke_token(credential.strip())
    user = __resolve(principal, db)
    membership = db.scalar(
        select(OrganizationMembershipRecord)
        .where(OrganizationMembershipRecord.user_id == user.id, OrganizationMembershipRecord.status == "active")
    )
    org_id = membership.organization_id if membership else LOCAL_ORGANIZATION_ID
    db.add(
        AuditLogRecord(
            id=f"log-{uuid.uuid4().hex[:10]}",
            organization_id=org_id,
            actor_subject=user.auth0_sub,
            actor=user.auth0_sub,
            event_type="USER_LOGOUT",
            target_type="user",
            target_id=user.id,
            details_json={"auth0_sub": user.auth0_sub},
        )
    )
    db.commit()
    return {"status": "logged_out", "sub": user.auth0_sub}


@router.get("/organizations")
def organizations(user: UserRecord = Depends(get_local_user), db: Session = Depends(get_db)) -> list[dict]:
    memberships = db.scalars(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.user_id == user.id, OrganizationMembershipRecord.status == "active")).all()
    result = []
    for membership in memberships:
        org = db.get(OrganizationRecord, membership.organization_id)
        if org:
            result.append({"id": org.id, "slug": org.slug, "name": org.name, "role": membership.role, "membership_id": membership.id})
    return result


def __resolve(principal: VerifiedPrincipal, db: Session) -> UserRecord:
    from app.core.auth import resolve_local_user
    return resolve_local_user(db, principal)


class MembershipCreate(BaseModel):
    auth0_sub: str = Field(min_length=1, max_length=255)
    role: str = Field(pattern="^(owner|admin|member)$")


class MembershipPatch(BaseModel):
    role: str | None = Field(default=None, pattern="^(owner|admin|member)$")
    status: str | None = Field(default=None, pattern="^(active|disabled)$")


def _membership_data(row: OrganizationMembershipRecord) -> dict:
    return {"id": row.id, "user_id": row.user_id, "auth0_sub": row.user.auth0_sub, "email": row.user.email, "display_name": row.user.display_name, "organization_id": row.organization_id, "role": row.role, "status": row.status, "created_at": row.created_at.isoformat()}


@router.get("/organization/members")
def list_members(context: TenantContext = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.organization_id == context.organization.id).order_by(OrganizationMembershipRecord.created_at)).all()
    return [_membership_data(row) for row in rows]


@router.get("/organization/members/{membership_id}")
def get_member(membership_id: str, context: TenantContext = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)) -> dict:
    row = db.scalar(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.id == membership_id, OrganizationMembershipRecord.organization_id == context.organization.id))
    if row is None:
        raise HTTPException(404, detail={"code": "membership_not_found", "message": "Membership not found."})
    return _membership_data(row)


@router.post("/organization/members", status_code=201)
def add_member(payload: MembershipCreate, context: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    if context.membership.role not in {"owner", "admin"}:
        raise HTTPException(403, detail="Permission denied.")
    if payload.role == "owner" and context.membership.role != "owner":
        raise HTTPException(403, detail="Only Owners can assign Owner.")
    if context.membership.role == "admin" and payload.role != "member":
        raise HTTPException(403, detail="Admins may assign Member only.")
    user = db.scalar(select(UserRecord).where(UserRecord.auth0_sub == payload.auth0_sub, UserRecord.is_active.is_(True)))
    if user is None:
        raise HTTPException(404, detail={"code": "user_not_found", "message": "An existing authenticated user is required; invitations are not configured."})
    existing = db.scalar(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.user_id == user.id, OrganizationMembershipRecord.organization_id == context.organization.id))
    if existing:
        raise HTTPException(409, detail={"code": "membership_exists", "message": "Membership already exists."})
    row = OrganizationMembershipRecord(id=f"mem-{uuid.uuid4().hex}", user_id=user.id, organization_id=context.organization.id, role=payload.role, status="active")
    db.add(row)
    db.add(AuditLogRecord(id=f"log-{uuid.uuid4().hex[:10]}", organization_id=context.organization.id, actor_subject=context.user.auth0_sub, actor=context.user.auth0_sub, event_type="MEMBERSHIP_CREATED", target_type="organization_membership", target_id=row.id, details_json={"role": payload.role}))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "membership_exists", "message": "Membership already exists."}) from exc
    db.refresh(row)
    return _membership_data(row)


@router.patch("/organization/members/{membership_id}")
def update_member(membership_id: str, payload: MembershipPatch, context: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)) -> dict:
    if context.membership.role not in {"owner", "admin"}:
        raise HTTPException(403, detail="Permission denied.")
    row = db.scalar(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.id == membership_id, OrganizationMembershipRecord.organization_id == context.organization.id))
    if row is None:
        raise HTTPException(404, detail="Membership not found.")
    if context.membership.role == "admin" and (row.role != "member" or payload.role not in (None, "member")):
        raise HTTPException(403, detail="Admins may manage Member memberships only.")
    if row.role == "owner" and context.membership.role != "owner":
        raise HTTPException(403, detail="Only Owners may manage Owners.")
    new_role = payload.role or row.role
    new_status = payload.status or row.status
    if row.role == "owner" and (new_role != "owner" or new_status != "active"):
        owners = db.scalar(select(func.count(OrganizationMembershipRecord.id)).where(OrganizationMembershipRecord.organization_id == context.organization.id, OrganizationMembershipRecord.role == "owner", OrganizationMembershipRecord.status == "active")) or 0
        if owners <= 1:
            raise HTTPException(409, detail={"code": "last_active_owner", "message": "The last active Owner cannot be demoted or disabled."})
    if new_role == "owner" and context.membership.role != "owner":
        raise HTTPException(403, detail="Only Owners may assign Owner.")
    old = {"role": row.role, "status": row.status}
    now = utc_now()
    if row.role == "owner" and row.status == "active" and (new_role != "owner" or new_status != "active"):
        active_owner_count = select(func.count(OrganizationMembershipRecord.id)).where(
            OrganizationMembershipRecord.organization_id == context.organization.id,
            OrganizationMembershipRecord.role == "owner",
            OrganizationMembershipRecord.status == "active",
        ).scalar_subquery()
        changed = db.execute(
            update(OrganizationMembershipRecord)
            .where(OrganizationMembershipRecord.id == row.id, active_owner_count > 1)
            .values(role=new_role, status=new_status, updated_at=now)
        )
        if changed.rowcount != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail={"code": "last_active_owner", "message": "The last active Owner cannot be demoted or disabled."})
        db.refresh(row)
    else:
        row.role, row.status, row.updated_at = new_role, new_status, now
    db.add(AuditLogRecord(id=f"log-{uuid.uuid4().hex[:10]}", organization_id=context.organization.id, actor_subject=context.user.auth0_sub, actor=context.user.auth0_sub, event_type="MEMBERSHIP_UPDATED", target_type="organization_membership", target_id=row.id, details_json={"before": old, "after": {"role": new_role, "status": new_status}}))
    db.commit(); db.refresh(row)
    return _membership_data(row)


@router.patch("/organization")
def update_organization(payload: dict, context: TenantContext = Depends(require_roles("owner")), db: Session = Depends(get_db)) -> dict:
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 160:
        raise HTTPException(422, detail="Organization name must be 1–160 characters.")
    context.organization.name = name.strip()
    context.organization.updated_at = utc_now()
    db.add(AuditLogRecord(id=f"log-{uuid.uuid4().hex[:10]}", organization_id=context.organization.id, actor_subject=context.user.auth0_sub, actor=context.user.auth0_sub, event_type="ORGANIZATION_UPDATED", target_type="organization", target_id=context.organization.id, details_json={"name": name.strip()}))
    db.commit()
    return {"id": context.organization.id, "slug": context.organization.slug, "name": context.organization.name}
