"""Stavebný denník (denné záznamy, podpis, doplnky) a úlohy na stavbe.
Oprávnenia, nemennosť podpísaných záznamov a pravidlá úloh vynucuje databáza."""
from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from psycopg import AsyncConnection, sql

from ..deps import user_db
from ..schemas_diary import (
    Addendum,
    AddendumCreate,
    Assignable,
    DiaryCreate,
    DiaryEntry,
    DiaryEntryDetail,
    DiaryUpdate,
    SignBody,
    Task,
    TaskCreate,
    TaskStatus,
    TaskUpdate,
)
from ..sqlutil import versioned_update

router = APIRouter(tags=["Stavebný denník a úlohy"])

DIARY_FIELDS = ("entry_date", "weather", "temperature_min", "temperature_max", "workers_count", "work_description",
                "materials", "machinery", "inspections", "events")
ENTRY_SELECT = """
SELECT e.id, e.project_id, e.entry_date, e.weather, e.temperature_min, e.temperature_max, e.workers_count,
       e.work_description, e.materials, e.machinery, e.inspections, e.events, e.status, e.signed_at,
       core.colleague_name(e.organization_id, e.signed_by) AS signed_by_name,
       core.colleague_name(e.organization_id, e.created_by) AS author_name,
       (SELECT count(*) FROM diary.addenda a WHERE a.entry_id = e.id)::int AS addenda_count, e.version,
       (e.status = 'draft' AND core.has_project_permission(e.project_id, 'diary.write')) AS can_edit,
       (e.status = 'draft' AND core.has_project_permission(e.project_id, 'diary.sign')) AS can_sign,
       (e.status = 'signed' AND core.has_project_permission(e.project_id, 'diary.write')) AS can_add_addendum
FROM diary.entries e
"""
TASK_SELECT = """
SELECT t.id, t.project_id, p.project_number, p.name AS project_name, t.title, t.description, t.assignee_id,
       core.colleague_name(t.organization_id, t.assignee_id) AS assignee_name, t.due_date, t.priority, t.status,
       t.completed_at, coalesce(t.due_date < current_date AND t.status IN ('open', 'in_progress'), false) AS overdue, t.version,
       core.has_project_permission(t.project_id, 'tasks.manage') AS can_manage
FROM tasks.tasks t LEFT JOIN projects.projects p ON p.id = t.project_id
"""
TASK_UPDATABLE = {"title", "description", "assignee_id", "due_date", "priority", "status"}


async def _project_org(conn: AsyncConnection, project_id: UUID) -> UUID:
    row = await (await conn.execute(
        "SELECT organization_id FROM projects.projects WHERE id = %s AND record_status = 'active'", [project_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    return row["organization_id"]


async def _entry(conn: AsyncConnection, entry_id: UUID) -> DiaryEntry:
    row = await (await conn.execute(ENTRY_SELECT + " WHERE e.id = %s", [entry_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Denný záznam neexistuje alebo k nemu nemáte prístup.")
    return DiaryEntry(**row)


async def _task(conn: AsyncConnection, task_id: UUID) -> Task:
    row = await (await conn.execute(TASK_SELECT + " WHERE t.id = %s", [task_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Úloha neexistuje alebo k nej nemáte prístup.")
    return Task(**row)


def _values(model, fields) -> dict:
    out = {}
    for k, v in model.model_dump(exclude_unset=True).items():
        if k in fields:
            out[k] = v.value if hasattr(v, "value") else v
    return out


# ------------------------------------------------------------ stavebný denník
@router.get("/projects/{project_id}/diary", response_model=list[DiaryEntry], summary="Denné záznamy stavby")
async def list_entries(project_id: UUID, date_from: date | None = None, date_to: date | None = None,
                       limit: int = Query(100, ge=1, le=400), conn: AsyncConnection = Depends(user_db)) -> list[DiaryEntry]:
    await _project_org(conn, project_id)
    ok = await (await conn.execute("SELECT core.has_project_permission(%s, 'diary.read') AS ok", [project_id])).fetchone()
    if not ok["ok"]:
        raise HTTPException(403, "Stavebný denník tejto stavby nemáte oprávnenie čítať.")
    where = [sql.SQL("e.project_id = %s")]
    params: list = [project_id]
    if date_from:
        where.append(sql.SQL("e.entry_date >= %s"))
        params.append(date_from)
    if date_to:
        where.append(sql.SQL("e.entry_date <= %s"))
        params.append(date_to)
    q = sql.SQL(ENTRY_SELECT + " WHERE {} ORDER BY e.entry_date DESC LIMIT %s").format(sql.SQL(" AND ").join(where))
    return [DiaryEntry(**r) for r in await (await conn.execute(q, [*params, limit])).fetchall()]


@router.get("/diary/{entry_id}", response_model=DiaryEntryDetail, summary="Denný záznam s doplnkami")
async def get_entry(entry_id: UUID, conn: AsyncConnection = Depends(user_db)) -> DiaryEntryDetail:
    e = await _entry(conn, entry_id)
    rows = await (await conn.execute(
        "SELECT a.id, a.text, a.created_at, core.colleague_name(a.organization_id, a.created_by) AS author_name"
        " FROM diary.addenda a WHERE a.entry_id = %s ORDER BY a.created_at", [entry_id])).fetchall()
    return DiaryEntryDetail(**e.model_dump(), addenda=[Addendum(**r) for r in rows])


@router.post("/projects/{project_id}/diary", response_model=DiaryEntry, status_code=201, summary="Nový denný záznam")
async def create_entry(project_id: UUID, body: DiaryCreate, conn: AsyncConnection = Depends(user_db)) -> DiaryEntry:
    org = await _project_org(conn, project_id)
    vals = _values(body, DIARY_FIELDS)
    new_id = uuid4()
    cols = ["id", "organization_id", "project_id", *vals.keys()]
    q = sql.SQL("INSERT INTO diary.entries ({}) VALUES ({})").format(
        sql.SQL(", ").join(map(sql.Identifier, cols)), sql.SQL(", ").join(sql.Placeholder() * len(cols)))
    await conn.execute(q, [new_id, org, project_id, *vals.values()])
    return await _entry(conn, new_id)


@router.patch("/diary/{entry_id}", response_model=DiaryEntry, summary="Upraviť nepodpísaný záznam")
async def update_entry(entry_id: UUID, body: DiaryUpdate, conn: AsyncConnection = Depends(user_db)) -> DiaryEntry:
    await _entry(conn, entry_id)
    changes = _values(body, DIARY_FIELDS)
    for required in ("entry_date", "work_description"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Dátum a popis prác sú povinné.")
    await versioned_update(conn, ("diary", "entries"), entry_id, body.version, changes, set(DIARY_FIELDS))
    return await _entry(conn, entry_id)


@router.delete("/diary/{entry_id}", status_code=204, summary="Zmazať nepodpísaný záznam")
async def delete_entry(entry_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _entry(conn, entry_id)
    cur = await conn.execute("DELETE FROM diary.entries WHERE id = %s", [entry_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Tento záznam nemáte oprávnenie zmazať.")
    return Response(status_code=204)


@router.post("/diary/{entry_id}/sign", response_model=DiaryEntry, summary="Podpísať a uzamknúť denný záznam")
async def sign_entry(entry_id: UUID, body: SignBody, conn: AsyncConnection = Depends(user_db)) -> DiaryEntry:
    await conn.execute("SELECT diary.sign_entry(%s, %s)", [entry_id, body.version])
    return await _entry(conn, entry_id)


@router.post("/diary/{entry_id}/addenda", response_model=Addendum, status_code=201, summary="Doplnok k podpísanému záznamu")
async def add_addendum(entry_id: UUID, body: AddendumCreate, conn: AsyncConnection = Depends(user_db)) -> Addendum:
    row = await (await conn.execute("SELECT diary.add_addendum(%s, %s) AS id", [entry_id, body.text])).fetchone()
    a = await (await conn.execute(
        "SELECT a.id, a.text, a.created_at, core.colleague_name(a.organization_id, a.created_by) AS author_name"
        " FROM diary.addenda a WHERE a.id = %s", [row["id"]])).fetchone()
    return Addendum(**a)


# ------------------------------------------------------------ úlohy
@router.get("/projects/{project_id}/tasks", response_model=list[Task], summary="Úlohy stavby")
async def list_tasks(project_id: UUID, status: TaskStatus | None = None, include_closed: bool = False,
                     conn: AsyncConnection = Depends(user_db)) -> list[Task]:
    await _project_org(conn, project_id)
    where = [sql.SQL("t.project_id = %s")]
    params: list = [project_id]
    if status:
        where.append(sql.SQL("t.status = %s"))
        params.append(status.value)
    elif not include_closed:
        where.append(sql.SQL("t.status IN ('open', 'in_progress')"))
    q = sql.SQL(TASK_SELECT + " WHERE {} ORDER BY t.status = 'done', t.due_date NULLS LAST, t.priority DESC, t.created_at"
                ).format(sql.SQL(" AND ").join(where))
    return [Task(**r) for r in await (await conn.execute(q, params)).fetchall()]


@router.get("/organizations/{org_id}/my-tasks", response_model=list[Task], summary="Moje otvorené úlohy")
async def my_tasks(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Task]:
    rows = await (await conn.execute(
        TASK_SELECT + " WHERE t.organization_id = %s AND t.assignee_id = auth.uid() AND t.status IN ('open', 'in_progress')"
        " ORDER BY t.due_date NULLS LAST, t.priority DESC", [org_id])).fetchall()
    return [Task(**r) for r in rows]


@router.get("/projects/{project_id}/tasks/assignable", response_model=list[Assignable], summary="Možní riešitelia")
async def assignable(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Assignable]:
    await _project_org(conn, project_id)
    rows = await (await conn.execute("SELECT * FROM tasks.assignable_users(%s)", [project_id])).fetchall()
    return [Assignable(**r) for r in rows]


@router.post("/projects/{project_id}/tasks", response_model=Task, status_code=201, summary="Zadať úlohu")
async def create_task(project_id: UUID, body: TaskCreate, conn: AsyncConnection = Depends(user_db)) -> Task:
    org = await _project_org(conn, project_id)
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO tasks.tasks (id, organization_id, project_id, title, description, assignee_id, due_date, priority)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, org, project_id, body.title, body.description, body.assignee_id, body.due_date, body.priority.value])
    return await _task(conn, new_id)


@router.patch("/tasks/{task_id}", response_model=Task, summary="Upraviť úlohu alebo zmeniť jej stav")
async def update_task(task_id: UUID, body: TaskUpdate, conn: AsyncConnection = Depends(user_db)) -> Task:
    await _task(conn, task_id)
    changes = _values(body, TASK_UPDATABLE)
    for required in ("title", "priority", "status"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Názov, priorita a stav úlohy sú povinné.")
    await versioned_update(conn, ("tasks", "tasks"), task_id, body.version, changes, TASK_UPDATABLE)
    return await _task(conn, task_id)


@router.delete("/tasks/{task_id}", status_code=204, summary="Zmazať úlohu")
async def delete_task(task_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _task(conn, task_id)
    cur = await conn.execute("DELETE FROM tasks.tasks WHERE id = %s", [task_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Úlohu môže zmazať iba vedenie stavby.")
    return Response(status_code=204)
