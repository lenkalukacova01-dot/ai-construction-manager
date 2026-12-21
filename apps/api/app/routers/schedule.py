"""Harmonogram stavby: etapy, činnosti, závislosti, kritická cesta, základný plán a posun termínov."""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg import AsyncConnection

from ..deps import user_db
from ..schedule_calc import Act, Dep, compute
from ..schemas_schedule import Activity, ActivityIn, ActivityUpdate, Dependency, DependencyIn, Phase, PhaseIn, PhaseUpdate, Schedule
from ..sqlutil import versioned_update

router = APIRouter(tags=["Harmonogram"])

ACT_SELECT = """
SELECT a.id, a.phase_id, a.code, a.name, a.description, a.start_date, a.end_date, a.duration_days, a.responsible_id,
       core.colleague_name(a.organization_id, a.responsible_id) AS responsible_name, a.team, a.planned_hours, a.progress_pct,
       a.status, a.budget_code, a.is_milestone, a.baseline_start, a.baseline_end, a.actual_start, a.actual_end, a.version,
       (core.has_project_permission(a.project_id, 'schedule.manage') OR coalesce(a.responsible_id = auth.uid(), false)) AS can_edit,
       (SELECT count(*) FROM tasks.tasks t WHERE t.activity_id = a.id AND t.status IN ('open', 'in_progress'))::int AS open_tasks
FROM schedule.activities a
"""
ACT_UPDATABLE = {"name", "code", "phase_id", "description", "start_date", "end_date", "responsible_id", "team", "planned_hours",
                 "progress_pct", "status", "budget_code", "is_milestone", "actual_start", "actual_end"}


async def _project(conn: AsyncConnection, project_id: UUID) -> dict:
    row = await (await conn.execute(
        "SELECT p.organization_id, core.has_project_permission(p.id, 'schedule.read') AS can_read,"
        " core.has_project_permission(p.id, 'schedule.manage') AS can_manage FROM projects.projects p WHERE p.id = %s",
        [project_id])).fetchone()
    if row is None or not (row["can_read"] or row["can_manage"]):
        raise HTTPException(404, "Stavba neexistuje alebo k jej harmonogramu nemáte prístup.")
    return row


def _manage(p: dict) -> None:
    if not p["can_manage"]:
        raise HTTPException(403, "Na plánovanie harmonogramu tejto stavby nemáte oprávnenie.")


async def _schedule(conn: AsyncConnection, project_id: UUID) -> Schedule:
    p = await _project(conn, project_id)
    phases = await (await conn.execute("SELECT id, name, position, version FROM schedule.phases WHERE project_id = %s"
                                       " ORDER BY position, name", [project_id])).fetchall()
    rows = await (await conn.execute(ACT_SELECT + " WHERE a.project_id = %s ORDER BY a.start_date, a.code NULLS LAST, a.name",
                                     [project_id])).fetchall()
    deps = await (await conn.execute("SELECT id, predecessor_id, successor_id, lag_days FROM schedule.dependencies"
                                     " WHERE project_id = %s", [project_id])).fetchall()
    acts = [Activity(**r) for r in rows]
    calc, start, finish = compute([Act(a.id, a.start_date, a.duration_days) for a in acts],
                                  [Dep(d["predecessor_id"], d["successor_id"], d["lag_days"]) for d in deps])
    today = date.today()
    for a in acts:
        c = calc[a.id]
        a.early_start, a.early_finish, a.late_start, a.late_finish = c.early_start, c.early_finish, c.late_start, c.late_finish
        a.total_float, a.critical, a.conflict = c.total_float, c.critical, c.conflict
        a.delay_days = (a.end_date - a.baseline_end).days if a.baseline_end else None
        a.overdue = a.end_date < today and a.status.value not in ("done", "approved")
    total_days = sum(a.duration_days for a in acts)
    progress = None
    if total_days:
        progress = (sum(a.progress_pct * a.duration_days for a in acts) / total_days).quantize(Decimal("0.01"), ROUND_HALF_UP)
    critical = [a.id for a in sorted(acts, key=lambda x: (x.early_start, x.name)) if a.critical]
    dl = await (await conn.execute("SELECT * FROM changes.revised_deadline(%s)", [project_id])).fetchone()
    revised = dl["revised_end"] if dl else None
    return Schedule(contract_end=dl["contract_end"] if dl else None, extension_days=dl["extension_days"] if dl else 0,
                    revised_end=revised, finish_vs_deadline_days=(finish - revised).days if finish and revised else None,
                    project_id=project_id, can_manage=p["can_manage"], phases=[Phase(**r) for r in phases], activities=acts,
                    dependencies=[Dependency(**d) for d in deps], project_start=start, project_finish=finish,
                    critical_path=critical, conflicts=sum(a.conflict for a in acts), overdue=sum(a.overdue for a in acts),
                    progress_pct=progress)


@router.get("/projects/{project_id}/schedule", response_model=Schedule, summary="Harmonogram s kritickou cestou")
async def get_schedule(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Schedule:
    return await _schedule(conn, project_id)


# ------------------------------------------------------------ etapy
@router.post("/projects/{project_id}/schedule/phases", response_model=Phase, status_code=201, summary="Nová etapa")
async def create_phase(project_id: UUID, body: PhaseIn, conn: AsyncConnection = Depends(user_db)) -> Phase:
    p = await _project(conn, project_id)
    _manage(p)
    row = await (await conn.execute(
        "INSERT INTO schedule.phases (id, organization_id, project_id, name, position) VALUES (%s, %s, %s, %s, %s)"
        " RETURNING id, name, position, version", [uuid4(), p["organization_id"], project_id, body.name, body.position])).fetchone()
    return Phase(**row)


@router.patch("/schedule-phases/{phase_id}", response_model=Phase, summary="Upraviť etapu")
async def update_phase(phase_id: UUID, body: PhaseUpdate, conn: AsyncConnection = Depends(user_db)) -> Phase:
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if any(v is None for v in changes.values()):
        raise HTTPException(422, "Údaje etapy nemôžu byť prázdne.")
    await versioned_update(conn, ("schedule", "phases"), phase_id, body.version, changes, {"name", "position"})
    row = await (await conn.execute("SELECT id, name, position, version FROM schedule.phases WHERE id = %s", [phase_id])).fetchone()
    return Phase(**row)


@router.delete("/schedule-phases/{phase_id}", status_code=204, summary="Zmazať etapu bez činností")
async def delete_phase(phase_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    row = await (await conn.execute("SELECT project_id FROM schedule.phases WHERE id = %s", [phase_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Etapa neexistuje alebo k nej nemáte prístup.")
    if (await (await conn.execute("SELECT 1 FROM schedule.activities WHERE phase_id = %s LIMIT 1", [phase_id])).fetchone()):
        raise HTTPException(409, "Etapa obsahuje činnosti. Najprv ich presuňte alebo zmažte.")
    cur = await conn.execute("DELETE FROM schedule.phases WHERE id = %s", [phase_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Na plánovanie harmonogramu tejto stavby nemáte oprávnenie.")
    return Response(status_code=204)


# ------------------------------------------------------------ činnosti
async def _activity(conn: AsyncConnection, activity_id: UUID) -> dict:
    row = await (await conn.execute("SELECT project_id FROM schedule.activities WHERE id = %s", [activity_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Činnosť neexistuje alebo k nej nemáte prístup.")
    return row


@router.post("/projects/{project_id}/schedule/activities", response_model=Schedule, status_code=201, summary="Nová činnosť")
async def create_activity(project_id: UUID, body: ActivityIn, conn: AsyncConnection = Depends(user_db)) -> Schedule:
    p = await _project(conn, project_id)
    _manage(p)
    await conn.execute(
        "INSERT INTO schedule.activities (id, organization_id, project_id, phase_id, code, name, description, start_date, end_date,"
        " responsible_id, team, planned_hours, budget_code, is_milestone) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [uuid4(), p["organization_id"], project_id, body.phase_id, body.code, body.name, body.description, body.start_date,
         body.end_date, body.responsible_id, body.team, body.planned_hours, body.budget_code, body.is_milestone])
    return await _schedule(conn, project_id)


@router.patch("/schedule-activities/{activity_id}", response_model=Schedule, summary="Upraviť činnosť alebo zapísať plnenie")
async def update_activity(activity_id: UUID, body: ActivityUpdate, conn: AsyncConnection = Depends(user_db)) -> Schedule:
    a = await _activity(conn, activity_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("name", "start_date", "end_date", "progress_pct", "status", "is_milestone"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Povinné údaje činnosti nemôžu byť prázdne.")
    if "status" in changes:
        changes["status"] = changes["status"].value
    await versioned_update(conn, ("schedule", "activities"), activity_id, body.version, changes, ACT_UPDATABLE)
    return await _schedule(conn, a["project_id"])


@router.delete("/schedule-activities/{activity_id}", response_model=Schedule, summary="Zmazať činnosť")
async def delete_activity(activity_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Schedule:
    a = await _activity(conn, activity_id)
    cur = await conn.execute("DELETE FROM schedule.activities WHERE id = %s", [activity_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Na plánovanie harmonogramu tejto stavby nemáte oprávnenie.")
    return await _schedule(conn, a["project_id"])


# ------------------------------------------------------------ závislosti, základný plán, posun
@router.post("/projects/{project_id}/schedule/dependencies", response_model=Schedule, status_code=201, summary="Nová závislosť")
async def create_dependency(project_id: UUID, body: DependencyIn, conn: AsyncConnection = Depends(user_db)) -> Schedule:
    p = await _project(conn, project_id)
    _manage(p)
    if body.predecessor_id == body.successor_id:
        raise HTTPException(422, "Činnosť nemôže závisieť sama od seba.")
    await conn.execute("INSERT INTO schedule.dependencies (id, organization_id, project_id, predecessor_id, successor_id, lag_days)"
                       " VALUES (%s, %s, %s, %s, %s, %s)",
                       [uuid4(), p["organization_id"], project_id, body.predecessor_id, body.successor_id, body.lag_days])
    return await _schedule(conn, project_id)


@router.delete("/schedule-dependencies/{dep_id}", response_model=Schedule, summary="Zmazať závislosť")
async def delete_dependency(dep_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Schedule:
    row = await (await conn.execute("SELECT project_id FROM schedule.dependencies WHERE id = %s", [dep_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Závislosť neexistuje alebo k nej nemáte prístup.")
    cur = await conn.execute("DELETE FROM schedule.dependencies WHERE id = %s", [dep_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Na plánovanie harmonogramu tejto stavby nemáte oprávnenie.")
    return await _schedule(conn, row["project_id"])


@router.post("/projects/{project_id}/schedule/baseline", response_model=Schedule, summary="Uložiť základný plán")
async def set_baseline(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Schedule:
    await _project(conn, project_id)
    await conn.execute("SELECT schedule.set_baseline(%s)", [project_id])
    return await _schedule(conn, project_id)


@router.post("/projects/{project_id}/schedule/reschedule", response_model=Schedule,
             summary="Posunúť činnosti, ktoré začínajú skôr, než dovoľujú závislosti")
async def reschedule(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Schedule:
    p = await _project(conn, project_id)
    _manage(p)
    # Zámok stavby: dva súbežné prepočty sa neprekryjú.
    await conn.execute("SELECT 1 FROM projects.projects WHERE id = %s FOR UPDATE", [project_id])
    current = await _schedule(conn, project_id)
    for a in current.activities:
        if a.conflict and a.status.value not in ("done", "approved"):
            await conn.execute("UPDATE schedule.activities SET start_date = %s, end_date = %s WHERE id = %s",
                               [a.early_start, a.early_start + timedelta(days=a.duration_days - 1), a.id])
    return await _schedule(conn, project_id)
