"""История переназначений задач (дерево «кто кому передал»)

Revision ID: e7c3f9a1b852
Revises: d4b8e1f7a926
Create Date: 2026-12-03 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e7c3f9a1b852"
down_revision: Union[str, Sequence[str], None] = "d4b8e1f7a926"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "task_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "parent_id", sa.Integer(),
            sa.ForeignKey("task_assignments.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column(
            "from_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True, comment="Кто передал задачу",
        ),
        sa.Column(
            "to_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True, comment="Кому передал",
        ),
        sa.Column("comment", sa.String(1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_task_assignments_task_id", "task_assignments", ["task_id"])

    # Уже назначенные исполнители: считаем, что задачу им передал автор
    op.execute("""
        INSERT INTO task_assignments (task_id, parent_id, from_user_id, to_user_id, created_at)
        SELECT ut.task_id, NULL, t.author_id, ut.user_id, t.created_at
        FROM users_tasks AS ut
        JOIN tasks AS t ON t.id = ut.task_id
        WHERE t.author_id IS DISTINCT FROM ut.user_id
    """)


def downgrade() -> None:
    op.drop_index("ix_task_assignments_task_id", table_name="task_assignments")
    op.drop_table("task_assignments")
