"""Preserve numeric precision and availability microseconds in MySQL."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    mysql = op.get_context().dialect.name == "mysql"
    for table, columns in (
        ("research_observations", ("value",)),
        ("research_forecasts", ("actual", "forecast")),
    ):
        for column in columns:
            with op.batch_alter_table(table) as batch:
                batch.alter_column(
                    column,
                    type_=sa.Double(),
                    existing_type=sa.Float(),
                    existing_nullable=False,
                )
    if mysql:
        for table, columns in (
            ("research_observations", ("available_at", "retrieved_at", "release_at")),
            ("research_snapshots", ("created_at",)),
            ("research_experiments", ("created_at",)),
        ):
            for column in columns:
                op.alter_column(
                    table,
                    column,
                    type_=DATETIME(fsp=6),
                    existing_type=sa.DateTime(),
                    existing_nullable=column == "release_at",
                )


def downgrade():
    for table, columns in (
        ("research_observations", ("value",)),
        ("research_forecasts", ("actual", "forecast")),
    ):
        for column in columns:
            with op.batch_alter_table(table) as batch:
                batch.alter_column(
                    column,
                    type_=sa.Float(),
                    existing_type=sa.Double(),
                    existing_nullable=False,
                )
    if op.get_context().dialect.name == "mysql":
        for table, columns in (
            ("research_observations", ("available_at", "retrieved_at", "release_at")),
            ("research_snapshots", ("created_at",)),
            ("research_experiments", ("created_at",)),
        ):
            for column in columns:
                op.alter_column(
                    table,
                    column,
                    type_=sa.DateTime(),
                    existing_type=DATETIME(fsp=6),
                    existing_nullable=column == "release_at",
                )
