"""Роль «Зам председателя» (DEPUTY_CHAIRMAN) — выше руководителя подразделения

Revision ID: f8d4a2c6e193
Revises: e7c3f9a1b852
Create Date: 2026-12-03 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "f8d4a2c6e193"
down_revision: Union[str, Sequence[str], None] = "e7c3f9a1b852"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE userstatus ADD VALUE IF NOT EXISTS 'DEPUTY_CHAIRMAN'")


def downgrade() -> None:
    # значение enum в Postgres не удаляется; пользователей с ролью переводим в DIVISION_HEAD
    op.execute("UPDATE users SET status = 'DIVISION_HEAD' WHERE status = 'DEPUTY_CHAIRMAN'")
