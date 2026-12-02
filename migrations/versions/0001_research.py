"""Immutable research schema, independent of the legacy SQLite cache."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "research_snapshots",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("series_id", sa.String(64), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_research_snapshots_series_id", "research_snapshots", ["series_id"]
    )
    op.create_table(
        "research_observations",
        sa.Column(
            "snapshot_id",
            sa.String(64),
            sa.ForeignKey("research_snapshots.id"),
            primary_key=True,
        ),
        sa.Column("reference_month", sa.Date(), primary_key=True),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("available_at", sa.DateTime(), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(), nullable=False),
        sa.Column("release_at", sa.DateTime()),
        sa.Column("availability_basis", sa.String(32), nullable=False),
        sa.Column("data_kind", sa.String(16), nullable=False),
        sa.Column("evidence_url", sa.String(1024), nullable=False),
    )
    op.create_index(
        "ix_research_observations_available_at",
        "research_observations",
        ["available_at"],
    )
    op.create_table(
        "research_experiments",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "snapshot_id",
            sa.String(64),
            sa.ForeignKey("research_snapshots.id"),
            nullable=False,
        ),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "research_forecasts",
        sa.Column(
            "experiment_id",
            sa.String(64),
            sa.ForeignKey("research_experiments.id"),
            primary_key=True,
        ),
        sa.Column("window", sa.String(32), primary_key=True),
        sa.Column("origin", sa.DateTime(), primary_key=True),
        sa.Column("horizon", sa.Integer(), primary_key=True),
        sa.Column("model", sa.String(32), primary_key=True),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("forecast", sa.Float(), nullable=False),
        sa.Column("actual", sa.Float(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
    )
    op.create_table(
        "research_metrics",
        sa.Column(
            "experiment_id",
            sa.String(64),
            sa.ForeignKey("research_experiments.id"),
            primary_key=True,
        ),
        sa.Column("metric_type", sa.String(32), primary_key=True),
        sa.Column("row_number", sa.Integer(), primary_key=True),
        sa.Column("details", sa.JSON(), nullable=False),
    )


def downgrade():
    for table in (
        "research_metrics",
        "research_forecasts",
        "research_experiments",
        "research_observations",
        "research_snapshots",
    ):
        op.drop_table(table)
