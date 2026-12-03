# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Layout

No part of this tree is a git repo (the `.git` folders in both subprojects were removed; the old remotes were `Ularik/cert-admin` for the backend and `Ularik/admin-front` for the frontend). The root holds two independent subprojects plus `users.puml` (PlantUML of who may create tasks for whom). Detailed technical references live in `cert_admin_back/spec_back.md` and `cert_admin_front/spec_front.md`.

- `cert_admin_back/` — FastAPI + async SQLAlchemy + Postgres backend, Celery/Redis for scheduled jobs. The stack's `docker-compose.yml` and `nginx.conf` live in the repo root.
- `cert_admin_front/dashboard/` — Next.js (App Router) + React Query + shadcn/Tailwind v4 frontend. UI text is Russian.

The domain is a task-assignment system: tasks are created for managements/departments, assigned to executors (users), and executors post replies with attached documents. Comments and some commit/migration names are in Russian.

## Backend (`cert_admin_back/`)

Python 3.13. Commands run from `cert_admin_back/` (a `.venv` exists there):

```
pip install -r requirements.txt
uvicorn src.main:app --reload                 # dev server, routes under /api
alembic upgrade head                          # apply migrations (alembic.ini, src/migrations/)
alembic revision --autogenerate -m "msg"      # new migration
python -m src.cli createsuperuser             # interactive ADMIN creation (password >= 12 chars)
celery -A celery_app.celery_app:celery_instance worker --loglevel=INFO
celery -A celery_app.celery_app:celery_instance beat --loglevel=INFO
pytest                                        # needs a reachable Postgres, see below
pytest tests/api_tests/test_auth.py::test_name   # single test
docker compose up --build                     # run from the repo ROOT; ports via HTTP_PORT/HTTPS_PORT; postgres, redis, backend, celery worker+beat, frontend, nginx
```

Configuration is `src/config.py` (pydantic-settings, reads `cert_admin_back/.env` and the root `.env_back`; template `.env_back.example`). Env files live in the repo root: `.env_back` (backend, used by compose and local runs) and `.env_front` (frontend, compose only — `npm run dev` reads `dashboard/.env`, not the root file). Both are gitignored; `*.example` templates are committed. `MODE` is `LOCAL | DOCKER | PROD | TEST`; in `DOCKER` mode `POSTGRES_HOST_DOCKER` / `REDIS_HOST_DOCKER` are used instead of the plain hosts.

### Architecture

Layering is router → service → repository, all wired through `DbManager` (`src/db_manager/db_manager.py`):
- `DbManager` is an async context manager that opens one session and exposes every repository as an attribute (`db.users`, `db.tasks`, `db.departments`, …). Routers get it via the `DBDep` dependency; it **rolls back on exit**, so writes must call `await db.save()` to commit. Adding a repository means registering it in `DbManager.__aenter__`.
- `BaseRepository` (`src/repositories/base.py`) is generic over `model` + `schema` and returns Pydantic schemas, not ORM objects. It translates asyncpg unique/FK violations into `UniqueObjIsExistException` / `ObjectNotFoundException`; `src/exceptions/exception_handlers.py` maps those to HTTP errors.
- Services (`src/services/`) take a `DbManager` and hold business rules (e.g. `BaseService.get_user_management_id`).

Auth and roles (`src/routers/dependencies.py`): JWT in the `access_token` **cookie** (not an Authorization header). `UserStatus` roles are `ADMIN, DEPUTY_CHAIRMAN, DIVISION_HEAD, MANAGEMENT_HEAD, HEAD, DEPUTY, USER`. `DEPUTY_CHAIRMAN` («Зам председателя», rank 55 in `ROLE_RANK`) sits above DIVISION_HEAD and has the same admin-tier access (`ADMIN_TIER`); only ADMIN may create, edit or delete a DEPUTY_CHAIRMAN. `src/routers/api.py` mounts everything under `/api` with role gates per prefix:
- `/api/admin` → ADMIN, DEPUTY_CHAIRMAN, DIVISION_HEAD
- `/api/head` → ADMIN, DEPUTY_CHAIRMAN, DIVISION_HEAD, HEAD, DEPUTY
- `/api/management-head` → MANAGEMENT_HEAD only; it reuses the admin departments/users routers and head task-write router, plus its own task-read router
- shared `/api/tasks`, `/api/users`, replies, departments, managements — `/api/tasks` is **forbidden to MANAGEMENT_HEAD** (they must use their own prefix)

Acting mode ("заместитель начальника управления"): a HEAD with `Users.can_act_as_management_head` (granted by ADMIN/DIVISION_HEAD or a non-acting MANAGEMENT_HEAD; auto-cleared when the role leaves HEAD) can `POST /api/users/switch-role {"role": "MANAGEMENT_HEAD" | null}`. The token then carries `status=MANAGEMENT_HEAD, acting=true`; `get_current_user` re-checks the flag in the DB on every request (downgrades to the DB role if revoked) and marks the request in `src/utils/acting_context.py`, and `UsersRepository.get_actor` returns that user as MANAGEMENT_HEAD of their department's management with `is_acting=True`. So existing MANAGEMENT_HEAD checks apply unchanged; acting-specific restrictions (can't edit the real MANAGEMENT_HEAD or grant the flag) check `actor.is_acting`. Logs written in this mode get `data.acting_as`. `/users/me` returns `acting` and `can_act_as_management_head`; the frontend toggle is `src/features/acting-mode-toggle`.

Notifications: `TasksService.create_task` / `update_task` call `db.notifications.add_task_assigned` for newly assigned executors (never the author) → table `notifications`; `GET /api/notifications?unread=true` and `POST /api/notifications/read {"ids": [...]}` (no ids = all own). The frontend `src/features/task-assigned-alerts` (mounted in `RolesLayout`) polls unread every 15 s and shows sonner toasts; open/close marks them read.

Reassignment ("переназначение"): `POST /api/tasks/{id}/forward {"executor_ids": [...], "comment"}` (MANAGEMENT_HEAD: `/api/management-head/tasks/{id}/forward`) hands a task to strictly lower-ranked users in the actor's zone and within the task's managements/departments (`can_forward_task` / `forward_recipient_error` in `task_access.py`); recipients are added to executors, the forwarder stays. Every hand-off (also executors added on create/update/`assign_executors`) is a row in `task_assignments` whose `parent_id` is the row through which the forwarder received the task, forming a tree; `GET …/{id}/assignments` returns it flat. The department .docx report prints the chain ("Поручение: A → B → C"). Frontend: `src/features/forward-task` (button + tree in `TaskDetail`).

Department report: `GET /api/reports/departments/{id}?date_from=&date_to=` (dates inclusive, Bishkek time, max 1 year) returns a .docx built by `src/utils/department_report.py` (python-docx). A task counts for an employee if it went DONE in the period (`Tasks.done_at`, set/cleared by `TasksService.change_status` together with `done_by_id`) and they are its executor from this department; tasks with no executors count for `done_by`. Access: ADMIN/DIVISION_HEAD any department, MANAGEMENT_HEAD own management, HEAD/DEPUTY own department. Frontend: `src/features/department-report` (button on the heads dashboard and the admin/management-head department pages).

Division-wide tasks: DIVISION_HEAD / DEPUTY_CHAIRMAN have no department or management (`is_division_level` in `task_access.py`). If such a user is among a task's executors (on create/update), `_resolve_targets` ignores the chosen departments/managements and makes the task `MANAGEMENTS` over **all** managements with no departments; only ADMIN_TIER may do this (403 otherwise). Forwarding to such a user widens the task the same way. Likewise a MANAGEMENT_HEAD executor without a department (`is_management_level`) makes the task `MANAGEMENTS` over their management (plus the managements of any other executors), ignoring chosen departments; allowed for ADMIN_TIER and for a MANAGEMENT_HEAD within their own management; forwarding to one adds their management and clears departments. Frontend helpers: `isDivisionLevelUser` / `isManagementLevelUser` in `entities/user/model/roles.ts`.

Task-creation scoping rules are documented in `users.puml`: executors must belong to the task's department; HEAD/DEPUTY/USER are limited to their own department, MANAGEMENT_HEAD to their own management.

Celery: `celery_app/tasks.py` has `tasks.set_expired_tasks`, run every 10 minutes by beat, which marks overdue tasks expired. It uses `AsyncSessionNullPool` (not the shared engine) because it calls `asyncio.run` per invocation.

Timestamps are `timestamptz` with `server_default=func.now()` (absolute instants); never default to `timezone('Asia/Bishkek', now())` — that yields naive Bishkek wall time which a UTC Postgres stores +6h off. Convert to Bishkek only for display or day boundaries (`BISHKEK_TZ` in `src/schemas/tasks.py`). Migrations live in `src/migrations/versions/`.

### Tests

`tests/` are async API tests (`httpx.AsyncClient` + `ASGITransport`, `asyncio_mode = auto`). `pytest.ini` loads `.env_test`, and `conftest.py` asserts `MODE == "TEST"`, **drops and recreates the `public` schema** at session start/end, and truncates all tables before each test — never point `.env_test` at a database you care about. Fixtures: `ac` (client), `admin_ac` (client logged in as admin via cookie), `test_user`, `test_department`. `.github/agents/api-test-writer.agent.md` describes conventions for adding API tests (test only via cookies, check DB side effects, don't modify `src/`).

## Frontend (`cert_admin_front/dashboard/`)

Commands run from `cert_admin_front/dashboard/`: `npm run dev`, `npm run build`, `npm run lint`. There is no test runner configured. `output: "standalone"` is set for the Docker image.

`AGENTS.md` (imported by the local `CLAUDE.md`) warns that this Next.js (16.x) and React 19 have breaking changes from older versions: read the relevant guide in `node_modules/next/dist/docs/` before writing Next-specific code.

### Architecture

- **Feature-Sliced Design**: all code lives in `src/` as layers `app → pages → widgets → features → entities → shared` (imports go only downwards; cross-slice imports only through a slice's `index.ts`; `eslint-plugin-boundaries` in `eslint.config.mjs` enforces it as errors; the only allowed cross-entity imports go through a slice's `@x/<consumer>.ts` files, e.g. `@/entities/user/@x/task`). `@/*` → `src/*`. The root `app/` holds only thin Next files that re-export from `src/pages/<route-slug>` (`export { default } from "@/pages/..."`; `register` keeps its `metadata` there) and `src/app/layouts`. The root `pages/` folder is an intentional empty placeholder: without it Next would treat `src/pages` as a Pages Router.
- **Routing by role**: `app/(roles)/{admin,management-head,heads,users}/…` — one route tree per role, each with `tasks`, `tasks/[id]`, `tasks/[id]/reply/…`, and (where applicable) `departments`, `executors`, `managements`. `src/app/layouts/RolesLayout.tsx` wraps everything in `src/app/guards/ProtectedLayout.tsx`, a **client-side** guard that calls `useMe()` and redirects by role using `roleDashboardPaths` in `src/entities/user/model/roles.ts`. The sidebar menu per role (`dashboardMenuItems`) is in `src/widgets/sidebar/model/menu.ts`. Role names mirror the backend `UserStatus` enum; keep them in sync.
- **Data layer**: each entity has `api/` (plain axios functions) and `model/` (types + React Query hooks; query keys like `["tasks", tasksPath, params]`; mutations invalidate `["tasks"]` / `["task"]`). Role-specific variants are separate files in the same slice (`admin.ts`, `heads.ts`, `management-head.ts`; management-head department/user writes are `management-head.ts` in `entities/department` and `entities/user`). Hooks such as `useTasks` / `useTaskDetail` take a `tasksPath` argument so the same component can hit `/tasks`, `/head/tasks`, `/admin/tasks` or `/management-head/tasks` depending on role.
- **Shared UI** in `src/shared/ui` (shadcn, `components.json`; also `pagination.tsx`) and widgets/features are role-agnostic and parameterized by path/props; role pages in `src/pages` mostly compose them.
- **HTTP**: `src/shared/api/axiosApi.ts` uses `withCredentials` for the cookie auth. Base URL is `/api` in the browser (relying on nginx to proxy `/api` to the backend; `next.config.ts` has no rewrites) and `${NEXT_BACK_URL}/api` during SSR. On a 401 it calls `/users/logout` and redirects to `/login`. In Docker, `NEXT_BACK_URL=http://backend:8000` comes from `cert_admin_front/dashboard/.env`.
- Backend CORS only allows `http://localhost:3000` (`src/main.py`).
