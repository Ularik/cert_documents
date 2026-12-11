from src.schemas.users import UserInCookiesSchema
from src.exceptions.exceptions import ObjectNotFoundException, DepartmentNotFoundException, UniqueObjIsExistException, \
    TaskAlreadyExistException, HasNotRightsToTaskException, UserNotFoundException, DependsDepartmentException, \
    TaskNotFoundException
from src.routers.dependencies import QueryParamsSchema
from src.schemas.users import UserOutSchema
import logging

from src.models.tasks import TaskTargetType
from src.models.users import MANAGEMENT_SCOPED_STATUSES, UserStatus
from src.services.base import BaseService
from src.services.task_access import (ADMIN_TIER, can_assign_executors, can_forward_task, can_modify_task,
                                      can_work_with_task, forward_recipient_error, is_division_level,
                                      is_management_level)
from src.schemas.task_assignments import TaskAssignmentNodeSchema
from src.schemas.tasks import (TaskStatusUpdateSchema, TaskCreateUpdateSchema, TaskUpdateSchema, TaskOutSchema,
                               TaskLiteOutSchema, TaskApiResponseSchema, TaskFullOutSchema, TaskPatchStatusSchema,
                               TaskCalendarItemSchema, BISHKEK_TZ)
from fastapi import UploadFile
from fastapi import HTTPException
from datetime import datetime, timedelta, timezone
from enum import Enum

tasks_logger = logging.getLogger("app.tasks")

# календарь запрашивает месяц с захватом соседних недель
CALENDAR_MAX_DAYS = 62


def _with_timezone(value: datetime) -> datetime:
    # время без часового пояса считаем временем Бишкека
    return value if value.tzinfo is not None else value.replace(tzinfo=BISHKEK_TZ)


def _unique(values: list[int]) -> list[int]:
    return list(dict.fromkeys(values))


def _json_value(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    return value


def _task_changes(old_task, new_task, management_ids, departments_ids, executor_ids, attachment_ids) -> dict:
    """Для лога: какие поля задачи изменились (было -> стало)."""
    changes = {}
    for field in ("title", "description", "deadlines", "note", "target_type"):
        old, new = _json_value(getattr(old_task, field)), _json_value(getattr(new_task, field))
        if old != new:
            changes[field] = {"old": old, "new": new}

    related = {
        "management_ids": ([m.id for m in old_task.managements], management_ids),
        "departments_ids": ([d.id for d in old_task.departments], departments_ids),
        "executor_ids": ([u.id for u in old_task.executors], executor_ids),
        "attachment_ids": ([a.id for a in old_task.attachments], attachment_ids),
    }
    for field, (old, new) in related.items():
        if sorted(old) != sorted(new):
            changes[field] = {"old": sorted(old), "new": sorted(new)}

    return {"title": new_task.title, "changes": changes}


def _ensure_active(users: list[UserOutSchema]) -> None:
    deactivated = [u for u in users if u.is_deactivated]
    if deactivated:
        names = ", ".join(f"{u.last_name} {u.username}" for u in deactivated)
        raise HTTPException(status_code=400, detail=f"Сотрудник деактивирован, назначить нельзя: {names}")


class TasksService(BaseService):
    async def _resolve_targets(
        self,
        actor: UserOutSchema,
        management_ids: list[int],
        department_ids: list[int],
        executor_ids: list[int],
        existing_executor_ids: set[int] = frozenset(),
    ) -> tuple[list[int], list[int], TaskTargetType]:
        """Приводит выбранные адресаты к согласованному виду и определяет тип назначения.

        Задачу можно поручить: управлениям (отделы не выбраны), отделам или
        конкретным сотрудникам. Отделы должны входить в выбранные управления,
        исполнители — в выбранные отделы; если отделы не заданы, но выбраны
        исполнители, отделы берутся у самих исполнителей.
        """
        management_ids = _unique(management_ids)
        department_ids = _unique(department_ids)
        executor_ids = _unique(executor_ids)

        if actor.status == UserStatus.MANAGEMENT_HEAD.value:
            own_management_id = await self.get_user_management_id(actor)
            if own_management_id is None:
                raise HasNotRightsToTaskException
            if any(management_id != own_management_id for management_id in management_ids):
                raise HTTPException(status_code=403, detail="Можно создавать задачи только для своего управления")
            management_ids = [own_management_id]
        elif actor.status not in ADMIN_TIER:
            # HEAD / DEPUTY / USER работают только в рамках своего отдела
            if not actor.department_id:
                raise DependsDepartmentException
            department_ids = [actor.department_id]
            management_ids = []

        department_managements = await self.db.departments.get_management_ids(department_ids)
        if set(department_managements) != set(department_ids):
            raise DepartmentNotFoundException

        executors = await self.db.users.get_users_by_ids(executor_ids)
        if {executor.id for executor in executors} != set(executor_ids):
            raise UserNotFoundException
        # уже назначенные деактивированные исполнители остаются в задаче, новых добавить нельзя
        _ensure_active([e for e in executors if e.id not in existing_executor_ids])

        if any(is_division_level(executor) for executor in executors):
            # руководителю подразделения поручается задача всего подразделения:
            # все управления, без ограничения отделами; остальные исполнители — из любых отделов
            if actor.status not in ADMIN_TIER:
                raise HTTPException(
                    status_code=403,
                    detail="Поручить задачу руководителю подразделения может только руководство",
                )
            all_management_ids = await self.db.managements.get_all_ids()
            if not all_management_ids:
                raise HTTPException(status_code=400, detail="Нет ни одного управления")
            return all_management_ids, [], TaskTargetType.MANAGEMENTS

        management_heads = [executor for executor in executors if is_management_level(executor)]
        if management_heads:
            # начальнику управления поручается задача всего его управления; выбранные
            # управления и отделы не учитываются, остальные исполнители добавляют свои управления
            if actor.status not in ADMIN_TIER and actor.status != UserStatus.MANAGEMENT_HEAD.value:
                raise HTTPException(
                    status_code=403,
                    detail="Поручить задачу начальнику управления может только вышестоящее руководство",
                )
            if any(head.management_id is None for head in management_heads):
                raise HTTPException(status_code=400, detail="У начальника управления не указано управление")
            others = [executor for executor in executors if not is_management_level(executor)]
            if any(executor.department_id is None for executor in others):
                raise HTTPException(status_code=400, detail="У исполнителей должен быть указан отдел")
            other_managements = await self.db.departments.get_management_ids(
                _unique([executor.department_id for executor in others])
            )
            target_management_ids = _unique(
                [head.management_id for head in management_heads] + list(other_managements.values())
            )
            if actor.status == UserStatus.MANAGEMENT_HEAD.value and set(target_management_ids) != set(management_ids):
                raise HTTPException(status_code=403, detail="Можно создавать задачи только для своего управления")
            return target_management_ids, [], TaskTargetType.MANAGEMENTS

        if executor_ids and not department_ids:
            if any(executor.department_id is None for executor in executors):
                raise HTTPException(status_code=400, detail="У исполнителей должен быть указан отдел")
            department_ids = _unique([executor.department_id for executor in executors])
            department_managements = await self.db.departments.get_management_ids(department_ids)

        if any(executor.department_id not in department_ids for executor in executors):
            raise HTTPException(
                status_code=400,
                detail="Исполнители должны состоять в выбранных отделах задачи",
            )

        if department_ids:
            derived_management_ids = _unique(list(department_managements.values()))
            if management_ids and set(management_ids) != set(derived_management_ids):
                raise HTTPException(
                    status_code=400,
                    detail="Отделы задачи должны принадлежать выбранным управлениям, "
                           "а у каждого выбранного управления должен быть хотя бы один отдел",
                )
            management_ids = derived_management_ids

        if not management_ids:
            raise HTTPException(status_code=400, detail="Для задачи необходимо указать хотя бы одно управление")

        if await self.db.managements.get_existing_ids(management_ids) != set(management_ids):
            raise HTTPException(status_code=404, detail="Управление не найдено")

        if executor_ids:
            target_type = TaskTargetType.EXECUTORS
        elif department_ids:
            target_type = TaskTargetType.DEPARTMENTS
        else:
            target_type = TaskTargetType.MANAGEMENTS
        return management_ids, department_ids, target_type

    async def _get_full_task(self, task_id: int) -> TaskFullOutSchema:
        found: TaskApiResponseSchema = await self.db.tasks.get_filtered_tasks(id=task_id)
        if not found.items:
            raise TaskNotFoundException
        return found.items[0]

    async def create_task(
            self,
            user_id: int,
            title: str,
            description: str | None,
            deadlines: datetime | None,
            note: str | None,
            attachments: list[UploadFile] | None,
            management_ids: list[int] = [],
            departments_ids: list[int] = [],
            executor_ids: list[int] = []
    ) -> TaskOutSchema:

        user: UserOutSchema = await self.db.users.get_actor(id=user_id)

        management_ids, departments_ids, target_type = await self._resolve_targets(
            user, management_ids, departments_ids, executor_ids
        )
        executor_ids = _unique(executor_ids)

        task_data = TaskCreateUpdateSchema(
            author_id=user_id,
            title=title,
            description=description,
            deadlines=deadlines,
            note=note,
            target_type=target_type,
        )
        try:
            new_task: TaskLiteOutSchema = await self.db.tasks.add_obj(task_data)
        except UniqueObjIsExistException:
            raise TaskAlreadyExistException

        documents = await self.db.tasks_documents.add_documents(task_id=new_task.id,
                                                                documents_files=set(attachments or []))

        try:
            await self.db.tasks_users.connect_user_task(task_id=new_task.id, executor_ids=executor_ids)
        except ObjectNotFoundException:
            raise UserNotFoundException
        await self.db.notifications.add_task_assigned(
            task_id=new_task.id, user_ids=executor_ids, author_id=user_id,
        )
        await self.db.task_assignments.add_many(task_id=new_task.id, from_user_id=user_id, to_user_ids=executor_ids)

        try:
            await self.db.task_departments.connect_departments_to_task(task_id=new_task.id,
                                                                       departments_ids=departments_ids)
            await self.db.task_managements.set_managements_to_task(task_id=new_task.id,
                                                                   management_ids=management_ids)
        except ObjectNotFoundException:
            raise DepartmentNotFoundException

        await self.db.save()
        tasks_logger.info("Создана задача", extra={"user_id": user_id, "data": {
            "task_id": new_task.id,
            "title": new_task.title,
            "management_ids": management_ids,
            "departments_ids": departments_ids,
            "executor_ids": executor_ids,
            "attachment_ids": [doc.id for doc in documents],
        }})

        return TaskOutSchema(
            **new_task.model_dump(),
            management_ids=management_ids,
            attachments=documents,
            executors=executor_ids,
        )

    async def update_task(
            self,
            user_id: int,
            task_id: int,
            title: str,
            description: str | None,
            deadlines: datetime | None,
            note: str | None,
            attachments: list[UploadFile] | None,
            old_attachments_id_from_front: list[int],
            management_ids: list[int] = [],
            departments_ids: list[int] = [],
            executor_ids: list[int] = []
    ):
        user: UserOutSchema = await self.db.users.get_actor(id=user_id)
        old_task = await self._get_full_task(task_id)

        if not can_modify_task(user, await self.get_user_management_id(user), old_task):
            raise HasNotRightsToTaskException

        management_ids, departments_ids, target_type = await self._resolve_targets(
            user, management_ids, departments_ids, executor_ids,
            existing_executor_ids={executor.id for executor in old_task.executors},
        )
        executor_ids = _unique(executor_ids)

        # автор не меняется: от него зависит, кто может править задачу
        task_data = TaskUpdateSchema(
            title=title,
            description=description,
            deadlines=deadlines,
            note=note,
            target_type=target_type,
        )
        try:
            task = await self.db.tasks.edit(task_data, exclude_unset=True, id=task_id)
        except UniqueObjIsExistException:
            raise TaskAlreadyExistException
        except ObjectNotFoundException:
            raise TaskNotFoundException

        # срок перенесли на будущее — задача больше не просрочена
        await self.db.tasks.reset_expired_status(task_id)

        try:
            await self.update_executors_task(executor_ids=executor_ids, task_id=task_id)
            # уведомляем только тех, кого назначили сейчас
            old_executor_ids = {executor.id for executor in old_task.executors}
            added_ids = [uid for uid in executor_ids if uid not in old_executor_ids]
            await self.db.notifications.add_task_assigned(task_id=task_id, user_ids=added_ids, author_id=user_id)
            await self.db.task_assignments.add_many(task_id=task_id, from_user_id=user_id, to_user_ids=added_ids)
            await self.db.task_departments.connect_departments_to_task(task_id=task_id, departments_ids=departments_ids)
            await self.db.task_managements.set_managements_to_task(task_id=task_id, management_ids=management_ids)
        except ObjectNotFoundException:
            raise DepartmentNotFoundException

        tasks_docs = await self.db.tasks_documents.update_documents(
            task_id=task_id,
            old_docs_id_from_front=old_attachments_id_from_front,
            new_documents=attachments or []
        )

        new_task_full_out = TaskOutSchema(
            **task.model_dump(),
            management_ids=management_ids,
            attachments=tasks_docs,
            executors=executor_ids,
        )
        await self.db.save()
        tasks_logger.info("Изменена задача", extra={"user_id": user_id, "data": {
            "task_id": task_id,
            **_task_changes(old_task, task, management_ids, departments_ids, executor_ids,
                            [doc.id for doc in tasks_docs]),
        }})
        return new_task_full_out

    async def change_status(self, task_id: int, data: TaskPatchStatusSchema, user: UserInCookiesSchema) -> None:
        task = await self._get_full_task(task_id)
        actor = await self.db.users.get_actor(id=user.user_id)
        if not can_work_with_task(actor, await self.get_user_management_id(actor), task):
            raise HasNotRightsToTaskException

        # is_expired не трогаем: если задачу завершили после полуночи, отметка просрочки остаётся
        if data.status == "DONE" and task.status == "DONE":
            update = None  # уже выполнена: дату и автора выполнения не перезаписываем
        elif data.status == "DONE":
            update = TaskStatusUpdateSchema(status="DONE", done_at=datetime.now(timezone.utc), done_by_id=actor.id)
        else:
            update = TaskStatusUpdateSchema(status=data.status, done_at=None, done_by_id=None)
        if update is not None:
            await self.db.tasks.edit(update, exclude_unset=False, id=task_id)
        await self.db.save()
        tasks_logger.info("Изменён статус задачи", extra={"user_id": user.user_id, "data": {
            "task_id": task_id,
            "title": task.title,
            "status": {"old": task.status, "new": data.status},
        }})

    async def _mark_editable(self, actor: UserOutSchema, tasks: list[TaskFullOutSchema]) -> None:
        actor_management_id = await self.get_user_management_id(actor)
        for task in tasks:
            task.can_edit = can_modify_task(actor, actor_management_id, task)
            task.can_change_status = can_work_with_task(actor, actor_management_id, task)
            task.can_assign_executors = can_assign_executors(actor, actor_management_id, task)
            task.can_forward = can_forward_task(actor, actor_management_id, task)

    async def forward_task(
        self,
        task_id: int,
        user_id: int,
        executor_ids: list[int],
        comment: str | None = None,
    ) -> TaskFullOutSchema:
        """Передать (переназначить) задачу нижестоящим сотрудникам.

        Получатели добавляются в исполнители, передающий остаётся (он контролирует выполнение).
        Каждая передача пишется в историю task_assignments с родителем — передачей, по которой
        задача пришла к передающему, так что получается дерево переназначений.
        """
        actor: UserOutSchema = await self.db.users.get_actor(id=user_id)
        actor_management_id = await self.get_user_management_id(actor)
        task = await self._get_full_task(task_id)
        if actor.status in MANAGEMENT_SCOPED_STATUSES and actor_management_id not in {m.id for m in task.managements}:
            raise TaskNotFoundException
        if not can_forward_task(actor, actor_management_id, task):
            raise HasNotRightsToTaskException

        executor_ids = _unique(executor_ids)
        recipients = await self.db.users.get_users_by_ids(executor_ids)
        if {r.id for r in recipients} != set(executor_ids):
            raise UserNotFoundException
        _ensure_active(recipients)
        recipient_managements = await self.db.departments.get_management_ids(
            _unique([r.department_id for r in recipients if r.department_id is not None])
        )
        for recipient in recipients:
            error = forward_recipient_error(
                actor, actor_management_id, task, recipient, recipient_managements.get(recipient.department_id),
            )
            if error:
                raise HTTPException(status_code=400, detail=error)

        old_executor_ids = [executor.id for executor in task.executors]
        added_ids = [uid for uid in executor_ids if uid not in old_executor_ids]
        if not added_ids:
            raise HTTPException(status_code=400, detail="Выбранные сотрудники уже исполняют задачу")

        await self.update_executors_task(executor_ids=_unique(old_executor_ids + added_ids), task_id=task_id)
        added = [r for r in recipients if r.id in added_ids]
        widened_management_ids = None
        if any(is_division_level(r) for r in added):
            # передали руководителю подразделения — задача становится задачей всего подразделения
            widened_management_ids = await self.db.managements.get_all_ids()
        elif any(is_management_level(r) for r in added):
            # передали начальнику управления — задача охватывает всё его управление
            widened_management_ids = _unique(
                [m.id for m in task.managements] + [r.management_id for r in added if is_management_level(r)]
            )
        if widened_management_ids is not None:
            await self.db.task_departments.connect_departments_to_task(task_id=task_id, departments_ids=[])
            await self.db.task_managements.set_managements_to_task(
                task_id=task_id, management_ids=widened_management_ids,
            )
            await self.db.tasks.set_target_type(task_id, TaskTargetType.MANAGEMENTS)
        await self.db.notifications.add_task_assigned(task_id=task_id, user_ids=added_ids, author_id=user_id)
        await self.db.task_assignments.add_many(
            task_id=task_id, from_user_id=user_id, to_user_ids=added_ids, comment=comment,
        )
        await self.db.save()
        tasks_logger.info("Задача передана", extra={"user_id": user_id, "data": {
            "task_id": task_id,
            "title": task.title,
            "to_user_ids": added_ids,
            "comment": comment,
        }})

        updated = await self._get_full_task(task_id)
        await self._mark_editable(actor, [updated])
        return updated

    async def get_assignments(self, task_id: int, user_id: int) -> list[TaskAssignmentNodeSchema]:
        """История переназначений задачи (видна тем же, кто видит задачу)."""
        task = await self.get_one(task_id=task_id, user_id=user_id)
        return await self.db.task_assignments.get_task_tree(task_id, {e.id for e in task.executors})

    async def assign_executors(self, task_id: int, user_id: int, executor_ids: list[int]) -> TaskFullOutSchema:
        """Начальник отдела назначает исполнителей задачи из своего отдела.

        Исполнители из других отделов сохраняются, тип задачи и её адресаты не меняются.
        """
        actor: UserOutSchema = await self.db.users.get_actor(id=user_id)
        task = await self._get_full_task(task_id)
        if not can_assign_executors(actor, await self.get_user_management_id(actor), task):
            raise HasNotRightsToTaskException

        executor_ids = _unique(executor_ids)
        executors = await self.db.users.get_users_by_ids(executor_ids)
        if {executor.id for executor in executors} != set(executor_ids):
            raise UserNotFoundException
        old_ids = {executor.id for executor in task.executors}
        _ensure_active([e for e in executors if e.id not in old_ids])
        if any(executor.department_id != actor.department_id for executor in executors):
            raise HTTPException(status_code=400, detail="Назначать можно только сотрудников своего отдела")

        old_executor_ids = [executor.id for executor in task.executors]
        kept_ids = [executor.id for executor in task.executors if executor.department_id != actor.department_id]
        new_executor_ids = _unique(kept_ids + executor_ids)
        if task.target_type == TaskTargetType.EXECUTORS and not new_executor_ids:
            raise HTTPException(status_code=400, detail="У задачи, поручённой сотрудникам, должен остаться исполнитель")

        await self.update_executors_task(executor_ids=new_executor_ids, task_id=task_id)
        added_ids = [uid for uid in executor_ids if uid not in old_executor_ids]
        await self.db.notifications.add_task_assigned(task_id=task_id, user_ids=added_ids, author_id=user_id)
        await self.db.task_assignments.add_many(task_id=task_id, from_user_id=user_id, to_user_ids=added_ids)
        await self.db.save()
        tasks_logger.info("Назначены исполнители задачи", extra={"user_id": user_id, "data": {
            "task_id": task_id,
            "title": task.title,
            "changes": {"executor_ids": {"old": sorted(old_executor_ids), "new": sorted(new_executor_ids)}},
        }})

        updated = await self._get_full_task(task_id)
        await self._mark_editable(actor, [updated])
        return updated

    async def get_tasks(
        self,
        query_params: QueryParamsSchema,
        user_id: int | None = None,
    ) -> TaskApiResponseSchema:
        management_id = query_params.management_id
        actor = None
        if user_id is not None:
            actor = await self.db.users.get_actor(id=user_id)
            if actor.status in MANAGEMENT_SCOPED_STATUSES:
                actor_management_id = await self.get_user_management_id(actor)
                if actor_management_id is None:
                    return TaskApiResponseSchema(total=0, items=[])
                if (
                    management_id is not None
                    and management_id != actor_management_id
                ):
                    raise HasNotRightsToTaskException
                management_id = actor_management_id

        result = await self.db.tasks.get_filtered_tasks(
            department_id=query_params.department_id,
            management_id=management_id,
            executor_id=query_params.executor_id,
            from_date=query_params.from_date,
            to_date=query_params.to_date,
            rush=query_params.rush,
            extra_rush=query_params.extra_rush,
            is_expired=query_params.is_expired,
            status=query_params.status,
            limit=query_params.limit,
            offset=query_params.offset,
        )
        if actor is not None:
            await self._mark_editable(actor, result.items)
        return result

    async def get_calendar_tasks(
        self,
        user_id: int,
        deadline_from: datetime,
        deadline_to: datetime,
        department_id: int | None = None,
        management_id: int | None = None,
        executor_id: int | None = None,
    ) -> list[TaskCalendarItemSchema]:
        """Задачи со сроком в выбранном периоде (для календаря на главной панели).

        Область видимости та же, что и у списка задач: пользователи, ограниченные
        управлением, видят только задачи своего управления.
        """
        deadline_from = _with_timezone(deadline_from)
        deadline_to = _with_timezone(deadline_to)
        if deadline_to <= deadline_from:
            raise HTTPException(status_code=400, detail="Конец периода должен быть позже начала")
        if deadline_to - deadline_from > timedelta(days=CALENDAR_MAX_DAYS):
            raise HTTPException(status_code=400, detail=f"Период не может превышать {CALENDAR_MAX_DAYS} дней")

        actor = await self.db.users.get_actor(id=user_id)
        actor_management_id = await self.get_user_management_id(actor)
        if actor.status in MANAGEMENT_SCOPED_STATUSES:
            if actor_management_id is None:
                return []
            if management_id is not None and management_id != actor_management_id:
                raise HasNotRightsToTaskException
            management_id = actor_management_id

        tasks = await self.db.tasks.get_calendar_tasks(
            deadline_from=deadline_from,
            deadline_to=deadline_to,
            department_id=department_id,
            management_id=management_id,
            executor_id=executor_id,
        )
        for task in tasks:
            task.can_change_status = can_work_with_task(actor, actor_management_id, task)
        return tasks

    async def get_one(
        self,
        task_id: int,
        user_id: int | None = None,
    ) -> TaskFullOutSchema:
        task = await self._get_full_task(task_id)
        if user_id is not None:
            actor = await self.db.users.get_actor(id=user_id)
            actor_management_id = await self.get_user_management_id(actor)
            if (
                actor.status in MANAGEMENT_SCOPED_STATUSES
                and actor_management_id not in {m.id for m in task.managements}
            ):
                raise TaskNotFoundException
            await self._mark_editable(actor, [task])
        return task

    async def update_executors_task(self, executor_ids: list[int], task_id: int) -> None:
        await self.db.tasks_users.set_user_task(executors_ids=executor_ids, task_id=task_id)

    async def delete_task(self, task_id: int, user_id: int) -> None:
        task = await self._get_full_task(task_id)
        user: UserOutSchema = await self.db.users.get_actor(id=user_id)
        if not can_modify_task(user, await self.get_user_management_id(user), task):
            raise HasNotRightsToTaskException
        await self.db.tasks.delete_bulk(id=task_id)
        await self.db.save()
        tasks_logger.info("Удалена задача", extra={"user_id": user_id, "data": {
            "task_id": task_id,
            "title": task.title,
            "author_id": task.author_id,
        }})
