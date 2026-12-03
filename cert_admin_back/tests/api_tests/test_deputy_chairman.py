"""Роль «Зам председателя» (DEPUTY_CHAIRMAN): выше руководителя подразделения."""
from tests.api_tests.test_task_targets import create_admin_task, login, make_user, org  # noqa: F401


async def test_deputy_chairman_has_admin_access_and_outranks_division_head(admin_ac, org):
    chairman = await make_user(admin_ac, "dc", "DEPUTY_CHAIRMAN")
    division = await make_user(admin_ac, "dh", "DIVISION_HEAD")
    assert chairman["status"] == "DEPUTY_CHAIRMAN"
    assert chairman["department_id"] is None and chairman["management_id"] is None

    # задача руководителя подразделения
    await login(admin_ac, "dh")
    dh_task = await create_admin_task(admin_ac, "dh task", management_ids=[org["man_a"]["id"]])

    # зам председателя работает через /admin и правит задачи нижестоящего
    await login(admin_ac, "dc")
    assert (await admin_ac.get("/api/admin/users/tasks-stats")).status_code == 200
    detail = (await admin_ac.get(f"/api/tasks/{dh_task['id']}")).json()
    assert detail["can_edit"] is True
    put = await admin_ac.put(f"/api/admin/tasks/{dh_task['id']}",
                             data={"title": "dh task by dc", "management_ids": [org["man_a"]["id"]]})
    assert put.status_code == 200, put.text

    # может создать руководителя подразделения, но не другого зама председателя
    response = await admin_ac.post("/api/admin/users/", json={
        "username": "dh2", "last_name": "Testov", "status": "DIVISION_HEAD", "password": "password"})
    assert response.status_code == 200, response.text
    response = await admin_ac.post("/api/admin/users/", json={
        "username": "dc2", "last_name": "Testov", "status": "DEPUTY_CHAIRMAN", "password": "password"})
    assert response.status_code == 403

    # задачу зама председателя руководитель подразделения не правит
    dc_task = await create_admin_task(admin_ac, "dc task", management_ids=[org["man_a"]["id"]])
    await login(admin_ac, "dh")
    assert (await admin_ac.get(f"/api/tasks/{dc_task['id']}")).json()["can_edit"] is False
    assert (await admin_ac.put(f"/api/admin/tasks/{dc_task['id']}", data={"title": "x"})).status_code == 403

    # и не меняет/не удаляет зама председателя
    patch = await admin_ac.patch(f"/api/admin/users/{chairman['id']}", json={"status": "USER"})
    assert patch.status_code == 403, patch.text
    assert (await admin_ac.delete(f"/api/admin/users/{chairman['id']}")).status_code == 403
    assert division["id"]
