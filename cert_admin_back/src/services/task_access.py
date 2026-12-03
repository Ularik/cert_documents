"""Правила: кто может менять задачу и кто может с ней работать (статус)."""
from src.models.tasks import TaskTargetType
from src.models.users import UserStatus
from src.schemas.tasks import TaskCalendarItemSchema, TaskFullOutSchema
from src.schemas.users import UserOutSchema

# Чем выше число, тем выше роль. Нижестоящий не меняет задачи вышестоящего.
ROLE_RANK: dict[str, int] = {
    UserStatus.ADMIN.value: 60,
    UserStatus.DEPUTY_CHAIRMAN.value: 55,
    UserStatus.DIVISION_HEAD.value: 50,
    UserStatus.MANAGEMENT_HEAD.value: 40,
    UserStatus.HEAD.value: 30,
    UserStatus.DEPUTY.value: 20,
    UserStatus.USER.value: 10,
}

# Руководители уровня подразделения: не привязаны к управлению/отделу. Задача, поручённая
# такому руководителю, — задача всего подразделения (всех управлений).
DIVISION_LEVEL = frozenset({UserStatus.DEPUTY_CHAIRMAN.value, UserStatus.DIVISION_HEAD.value})


def is_division_level(user: UserOutSchema) -> bool:
    return user.status in DIVISION_LEVEL and user.department_id is None


def is_management_level(user: UserOutSchema) -> bool:
    """Начальник управления (без отдела): поручённая ему задача — задача всего его управления."""
    return user.status == UserStatus.MANAGEMENT_HEAD.value and user.department_id is None


ADMIN_TIER = frozenset({UserStatus.ADMIN.value, UserStatus.DEPUTY_CHAIRMAN.value, UserStatus.DIVISION_HEAD.value})
DEPARTMENT_TIER = frozenset({UserStatus.HEAD.value, UserStatus.DEPUTY.value})


def can_modify_task(
    actor: UserOutSchema,
    actor_management_id: int | None,
    task: TaskFullOutSchema,
) -> bool:
    """Править и удалять задачу можно, если:

    - вы её автор; или
    - задача поручена конкретным сотрудникам, автор ниже вас по роли и задача целиком
      в вашей зоне (админы — везде, начальник управления — свои управления,
      начальник отдела / заместитель — свой отдел); или
    - у задачи нет автора (его удалили) и вы ADMIN / DIVISION_HEAD.

    Задачи, поручённые управлениям или отделам целиком, меняет автор или вышестоящий:
    ADMIN / DIVISION_HEAD — везде, начальник управления — в своём управлении.

    Исключение — начальник отдела в режиме начальника управления: он меняет любую
    задачу своего управления (автор и тип задачи не важны). Задачи, которые охватывают
    и другие управления, ему недоступны: при сохранении чужие управления бы потерялись.
    """
    if task.author_id is not None and task.author_id == actor.id:
        return True
    if actor.is_acting and actor.status == UserStatus.MANAGEMENT_HEAD.value:
        return actor_management_id is not None and {m.id for m in task.managements} == {actor_management_id}
    if task.author_id is None:
        return actor.status in ADMIN_TIER

    author_rank = ROLE_RANK.get(task.author.status, 0) if task.author else 0
    if ROLE_RANK.get(actor.status, 0) <= author_rank:
        return False

    # админы и начальник управления правят задачи нижестоящих (в том числе И.О. — их роль HEAD)
    # любого типа, в том числе на весь отдел или всё управление; начальник управления —
    # если задача целиком в его управлении
    if actor.status in ADMIN_TIER:
        return True
    if actor.status == UserStatus.MANAGEMENT_HEAD.value:
        return actor_management_id is not None and {m.id for m in task.managements} == {actor_management_id}

    if task.target_type != TaskTargetType.EXECUTORS:
        return False
    if actor.status in DEPARTMENT_TIER:
        return actor.department_id is not None and {d.id for d in task.departments} == {actor.department_id}
    return False


def can_assign_executors(
    actor: UserOutSchema,
    actor_management_id: int | None,
    task: TaskFullOutSchema,
) -> bool:
    """Назначать исполнителей из своего отдела может начальник отдела, если задача
    поручена его управлению целиком или его отделу (в том числе через сотрудников отдела).

    Меняются только исполнители из его отдела; автор, текст, срок и адресаты задачи
    остаются прежними, поэтому автор по роли может быть и выше начальника отдела.
    """
    if actor.status != UserStatus.HEAD.value or actor.department_id is None:
        return False
    if task.target_type == TaskTargetType.MANAGEMENTS:
        return actor_management_id is not None and actor_management_id in {m.id for m in task.managements}
    return actor.department_id in {d.id for d in task.departments}


def can_forward_task(
    actor: UserOutSchema,
    actor_management_id: int | None,
    task: TaskFullOutSchema,
) -> bool:
    """Передать (переназначить) задачу нижестоящему может тот, у кого она «на руках»:
    автор, исполнитель, руководитель управления/отдела, которому она поручена, админ.
    Рядовому сотруднику передавать некому; выполненную задачу не передают."""
    if actor.status == UserStatus.USER.value or task.status == "DONE":
        return False
    if task.author_id is not None and task.author_id == actor.id:
        return True
    return can_work_with_task(actor, actor_management_id, task)


def forward_recipient_error(
    actor: UserOutSchema,
    actor_management_id: int | None,
    task: TaskFullOutSchema,
    recipient: UserOutSchema,
    recipient_management_id: int | None,
) -> str | None:
    """Почему задачу нельзя передать этому сотруднику (None — можно).

    Получатель — ниже по роли, в зоне передающего (админы — везде, начальник управления —
    своё управление, начальник отдела / заместитель — свой отдел) и в пределах адресатов задачи.
    """
    name = " ".join(filter(None, [recipient.last_name, recipient.username]))
    if recipient.id == actor.id:
        return "Нельзя передать задачу самому себе"
    if ROLE_RANK.get(recipient.status, 0) >= ROLE_RANK.get(actor.status, 0):
        return f"Передать задачу можно только нижестоящему сотруднику ({name} — не ниже вас по должности)"
    if is_division_level(recipient):
        # задача станет задачей всего подразделения (это делает сервис)
        return None if actor.status in ADMIN_TIER else f"Передать задачу {name} может только руководство"
    if is_management_level(recipient):
        # задача расширится на всё управление начальника (это делает сервис)
        if recipient.management_id is None:
            return f"У начальника управления {name} не указано управление"
        return None if actor.status in ADMIN_TIER else f"Передать задачу {name} может только руководство"
    if recipient.department_id is None:
        return f"У сотрудника {name} не указан отдел"

    if actor.status == UserStatus.MANAGEMENT_HEAD.value:
        in_zone = actor_management_id is not None and recipient_management_id == actor_management_id
    elif actor.status in ADMIN_TIER:
        in_zone = True
    else:
        in_zone = actor.department_id is not None and recipient.department_id == actor.department_id
    if not in_zone:
        return f"Сотрудник {name} вне вашего управления/отдела"

    if recipient_management_id not in {m.id for m in task.managements}:
        return f"Сотрудник {name} не относится к управлениям задачи"
    if task.departments and recipient.department_id not in {d.id for d in task.departments}:
        return f"Сотрудник {name} не относится к отделам задачи"
    return None


def can_work_with_task(
    actor: UserOutSchema,
    actor_management_id: int | None,
    task: TaskFullOutSchema | TaskCalendarItemSchema,
) -> bool:
    """Менять статус задачи может тот, кому она поручена (или админ)."""
    if actor.status in ADMIN_TIER:
        return True
    if any(executor.id == actor.id for executor in task.executors):
        return True
    if actor.status == UserStatus.MANAGEMENT_HEAD.value:
        return actor_management_id in {m.id for m in task.managements}
    if task.departments:
        return actor.department_id in {d.id for d in task.departments}
    return actor_management_id in {m.id for m in task.managements}
