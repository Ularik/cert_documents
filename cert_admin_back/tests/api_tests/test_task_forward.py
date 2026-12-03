"""Переназначение задач вниз по иерархии и дерево переназначений."""
from httpx import AsyncClient
from sqlalchemy import select

from src.database import AsyncSessionMaker
from src.models.task_assignments import TaskAssignments
from tests.api_tests.test_task_targets import create_admin_task, login, org  # noqa: F401


async def forward(ac: AsyncClient, task_id: int, executor_ids: list[int], route: str = "tasks", comment=None):
    return await ac.post(
        f"/api/{route}/{task_id}/forward",
        json={"executor_ids": executor_ids, "comment": comment},
    )


async def test_forward_chain_builds_tree(admin_ac, org):
    # руководство поручает задачу управлению A целиком
    task = await create_admin_task(admin_ac, "chain task", management_ids=[org["man_a"]["id"]])

    # начальник управления передаёт её начальнику отдела
    await login(admin_ac, "mh-a")
    detail = (await admin_ac.get(f"/api/management-head/tasks/{task['id']}")).json()
    assert detail["can_forward"] is True
    response = await forward(admin_ac, task["id"], [org["head_a1"]["id"]], route="management-head/tasks",
                             comment="Подготовьте ответ")
    assert response.status_code == 200, response.text
    assert [u["id"] for u in response.json()["executors"]] == [org["head_a1"]["id"]]
    assert response.json()["target_type"] == "MANAGEMENTS"

    # начальник отдела — своему сотруднику
    await login(admin_ac, "head-a1")
    response = await forward(admin_ac, task["id"], [org["user_a1"]["id"]])
    assert response.status_code == 200, response.text
    assert {u["id"] for u in response.json()["executors"]} == {org["head_a1"]["id"], org["user_a1"]["id"]}

    # сотрудник получил уведомление
    await login(admin_ac, "user-a1")
    notifications = (await admin_ac.get("/api/notifications/", params={"unread": "true"})).json()
    assert any(n["task_id"] == task["id"] for n in notifications)
    assert (await admin_ac.get(f"/api/tasks/{task['id']}")).json()["can_forward"] is False

    tree = (await admin_ac.get(f"/api/tasks/{task['id']}/assignments")).json()
    assert len(tree) == 2
    first, second = tree
    assert first["parent_id"] is None
    assert first["from_user"]["id"] == org["mh_a"]["id"]
    assert first["to_user"]["id"] == org["head_a1"]["id"]
    assert first["comment"] == "Подготовьте ответ"
    assert second["parent_id"] == first["id"]
    assert second["from_user"]["id"] == org["head_a1"]["id"]
    assert second["to_user"]["id"] == org["user_a1"]["id"]
    assert all(node["is_active"] for node in tree)

    async with AsyncSessionMaker() as session:
        rows = (await session.execute(
            select(TaskAssignments).where(TaskAssignments.task_id == task["id"])
        )).scalars().all()
    assert len(rows) == 2


async def test_initial_executors_are_tree_roots(admin_ac, org):
    task = await create_admin_task(admin_ac, "to head directly", executor_ids=[org["head_a1"]["id"]])
    await login(admin_ac, "head-a1")
    assert (await forward(admin_ac, task["id"], [org["deputy_a1"]["id"]])).status_code == 200

    tree = (await admin_ac.get(f"/api/tasks/{task['id']}/assignments")).json()
    root, child = tree
    assert root["from_user"]["status"] == "ADMIN"
    assert root["to_user"]["id"] == org["head_a1"]["id"]
    assert child["parent_id"] == root["id"]


async def test_forward_rules(admin_ac, org):
    task = await create_admin_task(admin_ac, "rules task", management_ids=[org["man_a"]["id"]])

    # рядовой сотрудник передавать не может
    await login(admin_ac, "user-a1")
    assert (await forward(admin_ac, task["id"], [org["user_a2"]["id"]])).status_code == 403

    await login(admin_ac, "head-a1")
    # чужой отдел и чужое управление — нельзя
    assert (await forward(admin_ac, task["id"], [org["user_a2"]["id"]])).status_code == 400
    assert (await forward(admin_ac, task["id"], [org["user_b1"]["id"]])).status_code == 400

    # заместитель не передаёт начальнику (вверх по иерархии)
    await login(admin_ac, "deputy-a1")
    assert (await forward(admin_ac, task["id"], [org["head_a1"]["id"]])).status_code == 400

    # начальник управления не передаёт за пределы адресатов задачи
    await login(admin_ac, "admin")
    dep_task = await create_admin_task(admin_ac, "dep A1 task", departments_ids=[org["dep_a1"]["id"]])
    await login(admin_ac, "mh-a")
    response = await forward(admin_ac, dep_task["id"], [org["user_a2"]["id"]], route="management-head/tasks")
    assert response.status_code == 400

    # повторная передача тому же исполнителю — ошибка
    response = await forward(admin_ac, dep_task["id"], [org["user_a1"]["id"]], route="management-head/tasks")
    assert response.status_code == 200, response.text
    response = await forward(admin_ac, dep_task["id"], [org["user_a1"]["id"]], route="management-head/tasks")
    assert response.status_code == 400


async def test_department_report_shows_chain(admin_ac, org):
    from datetime import date
    from io import BytesIO
    from docx import Document

    task = await create_admin_task(admin_ac, "report chain", management_ids=[org["man_a"]["id"]])
    await login(admin_ac, "mh-a")
    await forward(admin_ac, task["id"], [org["head_a1"]["id"]], route="management-head/tasks")
    await login(admin_ac, "head-a1")
    await forward(admin_ac, task["id"], [org["user_a1"]["id"]])
    await login(admin_ac, "user-a1")
    assert (await admin_ac.patch(f"/api/tasks/{task['id']}", json={"status": "DONE"})).status_code == 200

    await login(admin_ac, "admin")
    today = date.today().isoformat()
    response = await admin_ac.get(
        f"/api/reports/departments/{org['dep_a1']['id']}",
        params={"date_from": today, "date_to": today},
    )
    assert response.status_code == 200, response.text
    document = Document(BytesIO(response.content))
    text = "\n".join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
    assert "Поручение:" in text
    assert "mh-a" in text and "head-a1" in text and "user-a1" in text
