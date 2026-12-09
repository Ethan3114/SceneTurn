import sqlalchemy as sa
from alembic import context, op

from app.postgresql import SCENETURN_APP_ROLE, SCENETURN_SCHEMA


revision = "0020_project_experience"
down_revision = "0019_deployment_dispatch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_experience_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("operation_id", sa.String(80), nullable=False),
        sa.Column("event", sa.String(24), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.UniqueConstraint("owner_id", "operation_id"),
    )
    op.create_index("ix_project_experience_events_owner_id", "project_experience_events", ["owner_id"])
    if not context.is_offline_mode() and op.get_bind().dialect.name == "postgresql":
        table = f"{SCENETURN_SCHEMA}.project_experience_events"
        op.execute(f"REVOKE ALL ON TABLE {table} FROM PUBLIC")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY sceneturn_service_access ON {table} TO {SCENETURN_APP_ROLE} USING (true) WITH CHECK (true)")
        op.execute(f"GRANT SELECT, INSERT ON TABLE {table} TO {SCENETURN_APP_ROLE}")


def downgrade() -> None:
    op.drop_table("project_experience_events")
