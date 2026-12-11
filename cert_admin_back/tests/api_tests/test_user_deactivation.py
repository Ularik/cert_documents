"""Деактивация сотрудников: автора задач нельзя удалить, деактивированного нельзя назначить."""
from tests.api_tests.test_task_targets import PASSWORD, create_admin_task, login, make_user, org  # noqa: F401


async def relogin_admin(ac):
    await login(ac, "admin")


async def test_author_of_tasks_cannot_be_deleted_but_can_be_deactivated(admin_ac, org):
    # зам начальника отдела создаёт задачу — становится её автором
    await login(admin_ac, "deputy-a1")
    created = await admin_ac.post(
        "/api/head/tasks/",
        data={"title": "deputy task", "executor_ids": [org["user_a1"]["id"]]},
    )
    assert created.status_code == 200, created.text
    task_id = created.json()["id"]

    await relogin_admin(admin_ac)
    deleted = await admin_ac.delete(f"/api/admin/users/{org['deputy_a1']['id']}")
    assert deleted.status_code == 409, deleted.text

    deactivated = await admin_ac.patch(
        f"/api/admin/users/{org['deputy_a1']['id']}", json={"is_deactivated": True},
    )
    assert deactivated.status_code == 200, deactivated.text
    assert deactivated.json()["is_deactivated"] is True
    # роль и отдел при деактивации не сбрасываются
    assert deactivated.json()["status"] == "DEPUTY"
    assert deactivated.json()["department_id"] == org["dep_a1"]["id"]

    # задача и её автор сохранились
    detail = (await admin_ac.get(f"/api/tasks/{task_id}")).json()
    assert detail["author"]["id"] == org["deputy_a1"]["id"]

    # в списке сотрудников он есть, с признаком
    users = (await admin_ac.get("/api/users/")).json()
    assert next(u for u in users if u["id"] == org["deputy_a1"]["id"])["is_deactivated"] is True

    # войти он больше не может
    response = await admin_ac.post(
        "/api/users/login",
        json={"username": "deputy-a1", "last_name": "Testov", "password": PASSWORD},
    )
    assert response.status_code == 403


async def test_deactivated_session_is_rejected(admin_ac, org):
    await login(admin_ac, "user-a1")
    user_cookie = admin_ac.cookies["access_token"]

    await relogin_admin(admin_ac)
    response = await admin_ac.patch(f"/api/admin/users/{org['user_a1']['id']}", json={"is_deactivated": True})
    assert response.status_code == 200, response.text

    admin_ac.cookies.set("access_token", user_cookie)
    assert (await admin_ac.get("/api/users/me")).status_code == 401


async def test_deactivated_user_cannot_be_assigned(admin_ac, org):
    task = await create_admin_task(
        admin_ac, "existing executor", departments_ids=[org["dep_a1"]["id"]], executor_ids=[org["user_a1"]["id"]],
    )
    response = await admin_ac.patch(f"/api/admin/users/{org['user_a1']['id']}", json={"is_deactivated": True})
    assert response.status_code == 200, response.text

    # новую задачу на деактивированного поставить нельзя
    response = await admin_ac.post(
        "/api/admin/tasks/",
        data={"title": "new for deactivated", "executor_ids": [org["user_a1"]["id"]]},
    )
    assert response.status_code == 400, response.text

    # переназначить на него тоже нельзя
    await login(admin_ac, "head-a1")
    head_task = await admin_ac.post("/api/head/tasks/", data={"title": "head task to forward"})
    assert head_task.status_code == 200, head_task.text
    response = await admin_ac.post(
        f"/api/tasks/{head_task.json()['id']}/forward", json={"executor_ids": [org["user_a1"]["id"]]},
    )
    assert response.status_code == 400, response.text

    # а уже назначенный остаётся в задаче, и её можно редактировать
    await relogin_admin(admin_ac)
    response = await admin_ac.put(
        f"/api/admin/tasks/{task['id']}",
        data={
            "title": "existing executor renamed",
            "departments_ids": [org["dep_a1"]["id"]],
            "executor_ids": [org["user_a1"]["id"]],
        },
    )
    assert response.status_code == 200, response.text


async def test_new_deputy_can_replace_deactivated_one(admin_ac, org):
    response = await admin_ac.patch(f"/api/admin/users/{org['deputy_a1']['id']}", json={"is_deactivated": True})
    assert response.status_code == 200, response.text

    new_deputy = await make_user(admin_ac, "deputy-a1-new", "DEPUTY", department_id=org["dep_a1"]["id"])

    # вернуть старого заместителя, пока есть новый, нельзя — место занято
    response = await admin_ac.patch(f"/api/admin/users/{org['deputy_a1']['id']}", json={"is_deactivated": False})
    assert response.status_code == 409, response.text

    departments = (await admin_ac.get("/api/departments/")).json()
    dep = next(d for d in departments if d["id"] == org["dep_a1"]["id"])
    assert dep["deputy_head"]["id"] == new_deputy["id"]


async def test_cannot_deactivate_self(admin_ac):
    me = (await admin_ac.get("/api/users/me")).json()
    response = await admin_ac.patch(f"/api/admin/users/{me['id']}", json={"is_deactivated": True})
    assert response.status_code == 403, response.text
