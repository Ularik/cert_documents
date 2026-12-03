from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base


class TaskAssignments(Base):
    """История поручения задачи: кто кому её передал.

    Записи образуют дерево: parent_id — передача, по которой задача пришла к тому,
    кто передаёт её дальше. Корень дерева (parent_id = NULL) — передача от автора
    задачи либо от руководителя, получившего задачу на своё управление/отдел целиком.
    Записи не удаляются, если исполнителя потом сняли: история остаётся.
    """
    __tablename__ = "task_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("task_assignments.id", ondelete="SET NULL"))
    from_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        comment="Кто передал задачу",
    )
    to_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        comment="Кому передал",
    )
    comment: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
