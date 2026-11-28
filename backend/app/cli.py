"""Explicit local administrative commands. Never run implicitly at startup."""

from __future__ import annotations

import argparse
import sys
import uuid

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.db_models import AuditLogRecord, OrganizationMembershipRecord, OrganizationRecord, UserRecord


def bootstrap_owner(subject: str, organization_slug: str) -> int:
    with SessionLocal() as db:
        user = db.scalar(select(UserRecord).where(UserRecord.auth0_sub == subject, UserRecord.is_active.is_(True)))
        org = db.scalar(select(OrganizationRecord).where(OrganizationRecord.slug == organization_slug))
        if user is None:
            print("No active local user exists for that verified Auth0 subject. Ask the user to sign in first.")
            return 2
        if org is None:
            print("Organization not found.")
            return 2
        existing = db.scalar(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.user_id == user.id, OrganizationMembershipRecord.organization_id == org.id))
        if existing:
            print(f"Membership already exists: organization={org.slug}, role={existing.role}, status={existing.status}.")
            return 0
        owners = db.scalar(select(func.count(OrganizationMembershipRecord.id)).where(OrganizationMembershipRecord.organization_id == org.id, OrganizationMembershipRecord.role == "owner", OrganizationMembershipRecord.status == "active")) or 0
        if owners:
            print("An active Owner already exists; bootstrap cannot assign another Owner.")
            return 3
        print(f"Assign initial Owner membership: subject={user.auth0_sub}, organization={org.slug} ({org.id}).")
        if input('Type "ASSIGN OWNER" to confirm: ').strip() != "ASSIGN OWNER":
            print("Cancelled.")
            return 1
        membership = OrganizationMembershipRecord(id=f"mem-{uuid.uuid4().hex}", user_id=user.id, organization_id=org.id, role="owner", status="active")
        db.add(membership)
        db.add(AuditLogRecord(
            id=f"log-{uuid.uuid4().hex[:10]}", organization_id=org.id,
            event_type="OWNER_BOOTSTRAPPED", actor="local-administrator-cli",
            target_type="organization_membership", target_id=membership.id,
            details_json={"role": "owner", "procedure": "explicit_local_bootstrap"},
        ))
        db.commit()
        print(f"Owner membership created: {membership.id} for {org.slug}.")
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="flagpilot-admin")
    sub = parser.add_subparsers(dest="command", required=True)
    owner = sub.add_parser("bootstrap-owner", help="Assign initial Owner to an existing authenticated local user")
    owner.add_argument("--subject", required=True)
    owner.add_argument("--organization", required=True)
    args = parser.parse_args()
    code = bootstrap_owner(args.subject, args.organization)
    sys.exit(code)


if __name__ == "__main__":
    main()
