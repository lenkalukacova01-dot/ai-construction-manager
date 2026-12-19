from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import AsyncConnection, sql

from ..deps import user_db
from ..schemas import Page, Project, ProjectCreate, ProjectMember, ProjectMemberAdd, ProjectStatus, ProjectUpdate
from ..sqlutil import versioned_update

router = APIRouter(tags=["Projekty"])

# Zmluvnú cenu vidí iba ten, kto smie čítať rozpočet stavby (zamestnanec, majster ani subdodávateľ nie).
PROJECT_COLUMNS = """id, organization_id, project_number, name, client_name, investor_name, site_address, gps_lat,
 gps_lng, building_type, CASE WHEN core.has_project_permission(id, 'budget.read') THEN contract_value END AS contract_value,
 currency, start_date, end_date, project_manager_id, site_manager_id,
 foreman_id, status, description, version, created_at, updated_at"""
PROJECT_UPDATABLE = {"project_number", "name", "client_name", "investor_name", "site_address", "gps_lat", "gps_lng",
                     "building_type", "contract_value", "currency", "start_date", "end_date", "project_manager_id",
                     "site_manager_id", "foreman_id", "status", "description"}
# Zmluvnú cenu smie meniť iba ten, kto môže schvaľovať rozpočty (zadanie 4.3 B).
PRICE_FIELDS = {"contract_value", "currency"}


async def _get_project(conn: AsyncConnection, project_id: UUID) -> Project:
    row = await (await conn.execute(
        f"SELECT {PROJECT_COLUMNS} FROM projects.projects WHERE id = %s AND record_status = 'active'",
        [project_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Projekt neexistuje alebo k nemu nemáte prístup.")
    return Project(**row)


@router.get("/organizations/{org_id}/projects", response_model=Page[Project], summary="Register projektov")
async def list_projects(org_id: UUID, conn: AsyncConnection = Depends(user_db),
                        status: ProjectStatus | None = None, q: str | None = Query(None, max_length=100),
                        limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> Page[Project]:
    where = [sql.SQL("organization_id = %s"), sql.SQL("record_status = 'active'")]
    params: list = [org_id]
    if status:
        where.append(sql.SQL("status = %s"))
        params.append(status.value)
    if q:
        where.append(sql.SQL("(name ILIKE %s OR project_number ILIKE %s)"))
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        params += [like, like]
    query = sql.SQL("SELECT " + PROJECT_COLUMNS + " FROM projects.projects WHERE {} ORDER BY start_date DESC NULLS LAST,"
                    " project_number LIMIT %s OFFSET %s").format(sql.SQL(" AND ").join(where))
    rows = await (await conn.execute(query, [*params, limit, offset])).fetchall()
    return Page[Project](items=[Project(**r) for r in rows], limit=limit, offset=offset)


@router.post("/organizations/{org_id}/projects", response_model=Project, status_code=201, summary="Nový projekt")
async def create_project(org_id: UUID, body: ProjectCreate, conn: AsyncConnection = Depends(user_db)) -> Project:
    data = body.model_dump(mode="python")
    if data.get("contract_value") is not None:
        can_price = await (await conn.execute(
            "SELECT core.has_permission(%s, 'budget.approve.all') OR core.has_permission(%s, 'budget.write.all') AS ok",
            [org_id, org_id])).fetchone()
        if not can_price["ok"]:
            raise HTTPException(403, "Zmluvnú cenu môže zadať iba osoba s oprávnením na rozpočty firmy.")
    new_id = uuid4()
    cols = ["id", "organization_id", *data.keys()]
    query = sql.SQL("INSERT INTO projects.projects ({}) VALUES ({})").format(
        sql.SQL(", ").join(map(sql.Identifier, cols)), sql.SQL(", ").join(sql.Placeholder() * len(cols)))
    await conn.execute(query, [new_id, org_id, *[v.value if isinstance(v, ProjectStatus) else v for v in data.values()]])
    return await _get_project(conn, new_id)


@router.get("/projects/{project_id}", response_model=Project)
async def get_project(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Project:
    return await _get_project(conn, project_id)


@router.patch("/projects/{project_id}", response_model=Project, summary="Úprava projektu")
async def update_project(project_id: UUID, body: ProjectUpdate, conn: AsyncConnection = Depends(user_db)) -> Project:
    current = await _get_project(conn, project_id)
    changes = body.model_dump(mode="python", exclude_unset=True, exclude={"version"})
    if "status" in changes and changes["status"] is not None:
        changes["status"] = changes["status"].value
    if PRICE_FIELDS & changes.keys():
        ok = await (await conn.execute("SELECT core.has_project_permission(%s, 'budget.approve') AS ok",
                                       [project_id])).fetchone()
        if not ok["ok"]:
            raise HTTPException(403, "Zmluvnú cenu môže meniť iba osoba s oprávnením schvaľovať rozpočet.")
    start = changes.get("start_date", current.start_date)
    end = changes.get("end_date", current.end_date)
    if start and end and end < start:
        raise HTTPException(422, "Termín ukončenia nemôže byť pred termínom začiatku.")
    await versioned_update(conn, ("projects", "projects"), project_id, body.version, changes, PROJECT_UPDATABLE)
    return await _get_project(conn, project_id)


@router.get("/projects/{project_id}/members", response_model=list[ProjectMember], summary="Tím projektu")
async def list_project_members(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[ProjectMember]:
    await _get_project(conn, project_id)
    rows = await (await conn.execute(
        """SELECT a.id, a.user_id, u.full_name, u.email::text AS email, a.project_role, a.valid_from, a.valid_until
           FROM core.user_project_assignments a LEFT JOIN core.users u ON u.id = a.user_id
           WHERE a.project_id = %s AND a.record_status = 'active' ORDER BY a.project_role, u.full_name""",
        [project_id])).fetchall()
    return [ProjectMember(**r) for r in rows]


@router.post("/projects/{project_id}/members", response_model=ProjectMember, status_code=201,
             summary="Priradiť používateľa k stavbe")
async def add_project_member(project_id: UUID, body: ProjectMemberAdd,
                             conn: AsyncConnection = Depends(user_db)) -> ProjectMember:
    project = await _get_project(conn, project_id)
    is_member = await (await conn.execute(
        """SELECT 1 FROM core.user_roles WHERE organization_id = %s AND user_id = %s
           AND status = 'active' AND record_status = 'active'""", [project.organization_id, body.user_id])).fetchone()
    if not is_member:
        raise HTTPException(422, "Používateľ nie je aktívnym členom organizácie.")
    new_id = uuid4()
    await conn.execute(
        """INSERT INTO core.user_project_assignments (id, organization_id, user_id, project_id, project_role, valid_from, valid_until)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        [new_id, project.organization_id, body.user_id, project_id, body.project_role, body.valid_from, body.valid_until])
    row = await (await conn.execute(
        """SELECT a.id, a.user_id, u.full_name, u.email::text AS email, a.project_role, a.valid_from, a.valid_until
           FROM core.user_project_assignments a LEFT JOIN core.users u ON u.id = a.user_id WHERE a.id = %s""",
        [new_id])).fetchone()
    return ProjectMember(**row)
