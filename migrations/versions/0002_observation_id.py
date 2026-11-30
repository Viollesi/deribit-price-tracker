"""Уникальный идентификатор для повторов записи наблюдения."""

import sqlalchemy as sa
from alembic import op

revision = "0002_observation_id"
down_revision = "0001_prices"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "prices",
        sa.Column(
            "observation_id",
            sa.Uuid(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
    )
    op.create_unique_constraint(
        "uq_prices_observation_id", "prices", ["observation_id"]
    )


def downgrade() -> None:
    op.drop_column("prices", "observation_id")
