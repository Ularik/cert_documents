from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from src.models.departments import Departments
from src.models.task_assignments import TaskAssignments
from src.models.users import Users
from src.repositories.base import BaseRepository
from src.schemas.task_assignments import (AssignmentUserSchema, TaskAssignmentAddSchema,
                                          TaskAssignmentNodeSchema, TaskAssignmentOutSchema)


class TaskAssignmentsRepository(BaseRepository):
    model = TaskAssignments
    schema = TaskAssignmentOutSchema

    async def get_last_received(self, task_id: int, user_id: int) -> int | None:
        """Последняя передача, по которой задача пришла к сотруднику (родитель для его передач)."""
        query = (
            select(self.model.id)
            .where(self.model.task_id == task_id, self.model.to_user_id == user_id)
            .order_by(self.model.created_at.desc(), self.model.id.desc())
            .limit(1)
        )
        return (await self.session.execute(query)).scalar_one_or_none()

    async def add_many(
        self,
        task_id: int,
        from_user_id: int | None,
        to_user_ids: list[int],
        comment: str | None = None,
    ) -> None:
        """Записать передачу задачи от from_user к каждому из to_user_ids.

        Родитель — последняя передача, по которой задача пришла к from_user;
        если её нет (автор или руководитель, получивший задачу на управление/отдел), — корень.
        """
        to_user_ids = [uid for uid in dict.fromkeys(to_user_ids) if uid != from_user_id]
        if not to_user_ids:
            return
        parent_id = None
        if from_user_id is not None:
            parent_id = await self.get_last_received(task_id, from_user_id)
        self.session.add_all([
            TaskAssignments(**TaskAssignmentAddSchema(
                task_id=task_id,
                parent_id=parent_id,
                from_user_id=from_user_id,
                to_user_id=to_user_id,
                comment=comment,
            ).model_dump())
            for to_user_id in to_user_ids
        ])
        await self.session.flush()

    async def get_task_tree(self, task_id: int, active_user_ids: set[int]) -> list[TaskAssignmentNodeSchema]:
        from_user, to_user = aliased(Users), aliased(Users)
        from_dep, to_dep = aliased(Departments), aliased(Departments)

        def name(user):
            return func.concat_ws(" ", user.last_name, user.username)

        query = (
            select(
                self.model,
                from_user.id.label("from_id"), name(from_user).label("from_name"),
                from_user.status.label("from_status"), from_dep.title.label("from_dep"),
                to_user.id.label("to_id"), name(to_user).label("to_name"),
                to_user.status.label("to_status"), to_dep.title.label("to_dep"),
            )
            .outerjoin(from_user, from_user.id == self.model.from_user_id)
            .outerjoin(from_dep, from_dep.id == from_user.department_id)
            .outerjoin(to_user, to_user.id == self.model.to_user_id)
            .outerjoin(to_dep, to_dep.id == to_user.department_id)
            .where(self.model.task_id == task_id)
            .order_by(self.model.created_at, self.model.id)
        )
        rows = (await self.session.execute(query)).all()

        def user(id_, full_name, status, dep):
            if id_ is None:
                return None
            return AssignmentUserSchema(
                id=id_, full_name=full_name, status=getattr(status, "value", status), department_title=dep,
            )

        return [
            TaskAssignmentNodeSchema(
                id=row[0].id,
                parent_id=row[0].parent_id,
                from_user=user(row.from_id, row.from_name, row.from_status, row.from_dep),
                to_user=user(row.to_id, row.to_name, row.to_status, row.to_dep),
                comment=row[0].comment,
                created_at=row[0].created_at,
                is_active=row[0].to_user_id in active_user_ids,
            )
            for row in rows
        ]

    async def get_chains(self, task_ids: list[int]) -> dict[tuple[int, int], list[str]]:
        """Для отчёта: цепочка ФИО «автор → … → получатель» по (task_id, to_user_id).

        Берётся последняя передача сотруднику, путь восстанавливается по parent_id.
        """
        if not task_ids:
            return {}
        from_user, to_user = aliased(Users), aliased(Users)
        query = (
            select(
                self.model.id, self.model.task_id, self.model.parent_id, self.model.to_user_id,
                func.concat_ws(" ", from_user.last_name, from_user.username).label("from_name"),
                func.concat_ws(" ", to_user.last_name, to_user.username).label("to_name"),
            )
            .outerjoin(from_user, from_user.id == self.model.from_user_id)
            .outerjoin(to_user, to_user.id == self.model.to_user_id)
            .where(self.model.task_id.in_(task_ids))
            .order_by(self.model.created_at, self.model.id)
        )
        rows = (await self.session.execute(query)).all()
        by_id = {row.id: row for row in rows}

        chains: dict[tuple[int, int], list[str]] = {}
        for row in rows:  # по времени: последняя передача сотруднику перезапишет предыдущие
            if row.to_user_id is None:
                continue
            path = [row.to_name or "—"]
            current, seen = row, {row.id}
            while True:
                path.append(current.from_name or "—")
                parent = by_id.get(current.parent_id)
                if parent is None or parent.id in seen:
                    break
                seen.add(parent.id)
                current = parent
            chains[(row.task_id, row.to_user_id)] = list(reversed(path))
        return chains
