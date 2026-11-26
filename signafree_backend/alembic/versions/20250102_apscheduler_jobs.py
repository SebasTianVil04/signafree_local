import os

from alembic import op
import sqlalchemy as sa

revision = "apscheduler_jobs_001"
down_revision = "canary_deployment_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "apscheduler_jobs",
        sa.Column("id", sa.String(length=191), primary_key=True),
        sa.Column("next_run_time", sa.Float(), nullable=True),
        sa.Column("job_state", sa.LargeBinary(), nullable=False),
    )
    op.create_index(
        "ix_apscheduler_jobs_next_run_time",
        "apscheduler_jobs",
        ["next_run_time"],
    )

    runtime_user = os.getenv("RUNTIME_DB_USER", "signafree")
    op.execute(f'GRANT USAGE ON SCHEMA public TO "{runtime_user}"')
    op.execute(
        f'GRANT SELECT, INSERT, UPDATE, DELETE '
        f'ON apscheduler_jobs TO "{runtime_user}"'
    )


def downgrade() -> None:
    op.drop_index("ix_apscheduler_jobs_next_run_time", table_name="apscheduler_jobs")
    op.drop_table("apscheduler_jobs")