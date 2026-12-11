"""Признак «деактивирован» у пользователя (вместо удаления авторов задач)

Revision ID: a9e1c4d7b250
Revises: f8d4a2c6e193
Create Date: 2026-12-11 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = "a9e1c4d7b250"
down_revision: Union[str, Sequence[str], None] = "f8d4a2c6e193"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_deactivated",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
            comment="Деактивирован: не может входить и не назначается исполнителем, задачи и история сохраняются",
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "is_deactivated")
