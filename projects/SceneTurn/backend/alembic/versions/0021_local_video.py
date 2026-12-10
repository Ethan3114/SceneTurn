import sqlalchemy as sa
from alembic import context, op

from app.postgresql import SCENETURN_APP_ROLE, SCENETURN_SCHEMA


revision = "0021_local_video"
down_revision = "0020_project_experience"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "local_video_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_id", sa.String(36), sa.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("result_id", sa.String(36), sa.ForeignKey("assets.id", ondelete="SET NULL")),
        sa.Column("connection_id", sa.String(36), sa.ForeignKey("codex_connections.id", ondelete="SET NULL")),
        sa.Column("attempt", sa.String(36)),
        sa.Column("lease_until", sa.Float()),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.Float(), nullable=False),
    )
    for column in ("owner_id", "project_id", "source_id"):
        op.create_index(f"ix_local_video_jobs_{column}", "local_video_jobs", [column])
    if context.get_bind().dialect.name == "postgresql":
        name = f"{SCENETURN_SCHEMA}.local_video_jobs"
        op.execute(f"REVOKE ALL ON TABLE {name} FROM PUBLIC")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY sceneturn_service_access ON {name} TO {SCENETURN_APP_ROLE} USING (true) WITH CHECK (true)")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {name} TO {SCENETURN_APP_ROLE}")


def downgrade():
    op.drop_table("local_video_jobs")
