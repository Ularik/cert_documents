from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TaskAssignmentAddSchema(BaseModel):
    task_id: int
    parent_id: int | None = None
    from_user_id: int | None = None
    to_user_id: int
    comment: str | None = None


class TaskAssignmentOutSchema(TaskAssignmentAddSchema):
    id: int
    to_user_id: int | None = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AssignmentUserSchema(BaseModel):
    id: int
    full_name: str
    status: str
    department_title: str | None = None


class TaskAssignmentNodeSchema(BaseModel):
    """Узел дерева переназначений (плоский список; дерево строится по parent_id)."""
    id: int
    parent_id: int | None
    from_user: AssignmentUserSchema | None
    to_user: AssignmentUserSchema | None
    comment: str | None
    created_at: datetime
    # получатель всё ещё исполнитель задачи (его могли снять позже)
    is_active: bool


class TaskForwardSchema(BaseModel):
    """Передать задачу нижестоящим сотрудникам."""
    executor_ids: list[int] = Field(min_length=1)
    comment: str | None = Field(default=None, max_length=1000)
