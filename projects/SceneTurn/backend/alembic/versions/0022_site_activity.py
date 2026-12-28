from datetime import datetime
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from alembic import context, op

from app.postgresql import SCENETURN_APP_ROLE, SCENETURN_SCHEMA


revision = "0022_site_activity"
down_revision = "0021_local_video"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("account_logins",
                    sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("created_at", sa.Float(), nullable=False))
    op.create_index("ix_account_logins_created_at", "account_logins", ["created_at"])
    totals = op.create_table("home_daily",
                             sa.Column("day", sa.Date(), primary_key=True),
                             sa.Column("views", sa.Integer(), nullable=False),
                             sa.Column("started_at", sa.Float(), nullable=False))
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    op.bulk_insert(totals, [{"day": now.date(), "views": 0, "started_at": now.timestamp()}])
    if not context.is_offline_mode() and op.get_bind().dialect.name == "postgresql":
        for name, rights in (("account_logins", "SELECT, INSERT"), ("home_daily", "SELECT, INSERT, UPDATE")):
            table = f"{SCENETURN_SCHEMA}.{name}"
            op.execute(f"REVOKE ALL ON TABLE {table} FROM PUBLIC")
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY sceneturn_service_access ON {table} TO {SCENETURN_APP_ROLE} USING (true) WITH CHECK (true)")
            op.execute(f"GRANT {rights} ON TABLE {table} TO {SCENETURN_APP_ROLE}")


def downgrade():
    op.drop_table("home_daily")
    op.drop_table("account_logins")
