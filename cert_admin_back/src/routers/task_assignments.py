"""Переназначение задач и дерево переназначений.

Подключается в /api/tasks (все роли, кроме начальника управления) и в /api/management-head/tasks.
"""
from fastapi import APIRouter

from src.routers.dependencies import AuthUserDep, DBDep
from src.schemas.task_assignments import TaskAssignmentNodeSchema, TaskForwardSchema
from src.services.tasks_service import TasksService

router = APIRouter(prefix="/tasks")


@router.post("/{id}/forward")
async def forward_task(db: DBDep, user: AuthUserDep, id: int, data: TaskForwardSchema):
    """Передать задачу нижестоящим: они становятся исполнителями, передача пишется в историю."""
    return await TasksService(db).forward_task(
        task_id=id, user_id=user.user_id, executor_ids=data.executor_ids, comment=data.comment,
    )


@router.get("/{id}/assignments")
async def get_task_assignments(db: DBDep, user: AuthUserDep, id: int) -> list[TaskAssignmentNodeSchema]:
    """История переназначений: плоский список, дерево строится по parent_id."""
    return await TasksService(db).get_assignments(task_id=id, user_id=user.user_id)
