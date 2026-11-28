"""Trusted, internal organization context and reusable query scoping helpers.

No HTTP header or request body is read here. Phase 4B must bind this context only
after authenticating the caller and resolving organization membership server-side.
"""

from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import Iterator, TypeVar

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

_organization_id: ContextVar[str | None] = ContextVar("flagpilot_organization_id", default=None)
ModelT = TypeVar("ModelT")


def current_organization_id() -> str | None:
    """Return the trusted organization context, if an upstream server set one."""
    return _organization_id.get()


@contextmanager
def organization_context(organization_id: str) -> Iterator[None]:
    """Set an internal organization scope for a request or test task.

    This is deliberately not wired to client-provided values. Production use
    requires an authenticated server-side identity and membership lookup.
    """
    normalized = organization_id.strip()
    if not normalized:
        raise ValueError("organization_id must not be empty")
    token: Token[str | None] = _organization_id.set(normalized)
    try:
        yield
    finally:
        _organization_id.reset(token)


def organization_for_new_record() -> str:
    """Return the trusted request organization; never fall back to a default tenant."""
    organization_id = current_organization_id()
    if organization_id is None:
        raise HTTPException(
            status_code=403,
            detail={"code": "organization_context_required", "message": "An authenticated organization context is required."},
        )
    return organization_id


def scope_statement(statement, model: type[ModelT]):
    """Apply the current trusted organization filter, failing closed when absent."""
    organization_id = current_organization_id()
    if organization_id is None:
        raise HTTPException(
            status_code=403,
            detail={"code": "organization_context_required", "message": "An authenticated organization context is required."},
        )
    return statement.where(model.organization_id == organization_id)  # type: ignore[attr-defined,no-any-return]


def get_organization_scoped(session: Session, model: type[ModelT], record_id: str) -> ModelT | None:
    """Fetch by primary key through SQL so an active organization filter is honored."""
    statement = scope_statement(select(model).where(model.id == record_id), model)  # type: ignore[attr-defined]
    return session.scalars(statement).first()
