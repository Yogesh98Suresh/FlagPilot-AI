"""Distinguish verified Auth0 proposal creators from preserved legacy values."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_verified_proposal_requesters"
down_revision: Union[str, None] = "0003_auth0_memberships"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("feature_proposals", recreate="always") as batch:
        batch.add_column(sa.Column("requester_verified", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    bind = op.get_bind()
    verified_count = bind.execute(sa.text("SELECT COUNT(*) FROM feature_proposals WHERE requester_verified = 1")).scalar_one()
    if verified_count:
        raise RuntimeError("Refusing to discard verified proposal creator attribution during downgrade.")
    with op.batch_alter_table("feature_proposals", recreate="always") as batch:
        batch.drop_column("requester_verified")
