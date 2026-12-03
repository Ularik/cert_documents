"""Задача, поручённая руководителю подразделения, — задача всего подразделения."""
from tests.api_tests.test_task_targets import create_admin_task, login, make_user, org  # noqa: F401


async def test_task_for_division_head_covers_whole_division(admin_ac, org):
    division = await make_user(admin_ac, "dh", "DIVISION_HEAD")

    # даже если выбраны отдел и управление, задача ставится на всё подразделение
    task = await create_admin_task(
        admin_ac, "for division",
        executor_ids=[division["id"]],
        departments_ids=[org["dep_a1"]["id"]],
    )
    assert task["target_type"] == "MANAGEMENTS"
    assert set(task["management_ids"]) == {org["man_a"]["id"], org["man_b"]["id"]}
    assert task["executors"] == [division["id"]]

    detail = (await admin_ac.get(f"/api/tasks/{task['id']}")).json()
    assert detail["departments"] == []

    # руководитель подразделения видит задачу и работает с ней
    await login(admin_ac, "dh")
    detail = (await admin_ac.get(f"/api/tasks/{task['id']}")).json()
    assert detail["can_change_status"] is True
    # и передаёт вниз — начальнику управления нельзя (нет отдела), начальнику отдела можно
    response = await admin_ac.post(f"/api/tasks/{task['id']}/forward", json={"executor_ids": [org["head_a1"]["id"]]})
    assert response.status_code == 200, response.text

    # правка задачи с руководителем подразделения среди исполнителей сохраняет охват
    await login(admin_ac, "admin")
    put = await admin_ac.put(f"/api/admin/tasks/{task['id']}", data={
        "title": "for division edited",
        "executor_ids": [division["id"], org["head_a1"]["id"]],
    })
    assert put.status_code == 200, put.text
    assert set(put.json()["management_ids"]) == {org["man_a"]["id"], org["man_b"]["id"]}


async def test_forward_to_division_head_widens_task(admin_ac, org):
    division = await make_user(admin_ac, "dh", "DIVISION_HEAD")
    chairman = await make_user(admin_ac, "dc", "DEPUTY_CHAIRMAN")
    assert chairman["id"]

    await login(admin_ac, "dc")
    task = await create_admin_task(admin_ac, "dep task", departments_ids=[org["dep_a1"]["id"]])
    response = await admin_ac.post(f"/api/tasks/{task['id']}/forward", json={"executor_ids": [division["id"]]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["target_type"] == "MANAGEMENTS"
    assert body["departments"] == []
    assert {m["id"] for m in body["managements"]} == {org["man_a"]["id"], org["man_b"]["id"]}


async def test_only_top_level_assigns_division_head(admin_ac, org):
    division = await make_user(admin_ac, "dh", "DIVISION_HEAD")
    await login(admin_ac, "head-a1")
    response = await admin_ac.post("/api/head/tasks/", data={"title": "upward", "executor_ids": [division["id"]]})
    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Начальник управления: задача всего его управления
# ---------------------------------------------------------------------------

async def test_task_for_management_head_covers_whole_management(admin_ac, org):
    task = await create_admin_task(
        admin_ac, "for mh",
        executor_ids=[org["mh_a"]["id"]],
        departments_ids=[org["dep_a1"]["id"]],
    )
    assert task["target_type"] == "MANAGEMENTS"
    assert task["management_ids"] == [org["man_a"]["id"]]
    detail = (await admin_ac.get(f"/api/tasks/{task['id']}")).json()
    assert detail["departments"] == []
    assert [e["id"] for e in detail["executors"]] == [org["mh_a"]["id"]]

    # вместе с сотрудником другого управления — оба управления
    both = await create_admin_task(
        admin_ac, "for mh and b1", executor_ids=[org["mh_a"]["id"], org["user_b1"]["id"]],
    )
    assert set(both["management_ids"]) == {org["man_a"]["id"], org["man_b"]["id"]}

    # начальник управления видит задачу в своём разделе и передаёт её дальше
    await login(admin_ac, "mh-a")
    detail = (await admin_ac.get(f"/api/management-head/tasks/{task['id']}")).json()
    assert detail["can_change_status"] is True
    response = await admin_ac.post(
        f"/api/management-head/tasks/{task['id']}/forward", json={"executor_ids": [org["head_a1"]["id"]]},
    )
    assert response.status_code == 200, response.text


async def test_management_head_assigns_self_but_not_other_management(admin_ac, org):
    mh_b = await make_user(admin_ac, "mh-b", "MANAGEMENT_HEAD", management_id=org["man_b"]["id"])
    await login(admin_ac, "mh-a")
    own = await admin_ac.post("/api/management-head/tasks/", data={
        "title": "mh self", "executor_ids": [org["mh_a"]["id"]]})
    assert own.status_code == 200, own.text
    assert own.json()["management_ids"] == [org["man_a"]["id"]]
    foreign = await admin_ac.post("/api/management-head/tasks/", data={
        "title": "mh other", "executor_ids": [mh_b["id"]]})
    assert foreign.status_code == 403

    # начальник отдела не поручает задачу начальнику управления
    await login(admin_ac, "head-a1")
    upward = await admin_ac.post("/api/head/tasks/", data={"title": "up", "executor_ids": [org["mh_a"]["id"]]})
    assert upward.status_code == 403


async def test_forward_to_management_head_widens_to_management(admin_ac, org):
    task = await create_admin_task(admin_ac, "dep a1", departments_ids=[org["dep_a1"]["id"]])
    response = await admin_ac.post(f"/api/tasks/{task['id']}/forward", json={"executor_ids": [org["mh_a"]["id"]]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["target_type"] == "MANAGEMENTS"
    assert body["departments"] == []
    assert [m["id"] for m in body["managements"]] == [org["man_a"]["id"]]
