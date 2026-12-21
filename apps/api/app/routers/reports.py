"""Etapa 24: report stavby (XLSX / PDF). Každá časť sa zaradí iba vtedy, ak ju používateľ smie vidieť – overuje DB (RLS + oprávnenia)."""
import asyncio
import re
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from psycopg import AsyncConnection

from .. import project_report
from ..deps import user_db
from .controlling import indicators
from .diary import list_entries
from .finance import list_invoices
from .organizations import logo_bytes
from .projects import get_project
from .quality import project_quality
from .schedule import get_schedule

router = APIRouter(tags=["Reporty"])
SECTIONS = (("controlling.read", "ekonomika"), ("schedule.read", "harmonogram"), ("quality.read", "nedostatky"),
            ("invoice.read", "faktúry"), ("diary.read", "denník"))


async def collect(conn: AsyncConnection, project_id: UUID) -> dict:
    project = await get_project(project_id, conn)          # 404, ak stavbu nevidí
    perms = await (await conn.execute(
        "SELECT " + ", ".join(f"core.has_project_permission(%s, '{p}') AS \"{p}\"" for p, _ in SECTIONS)
        + ", core.colleague_name(%s, auth.uid()) AS me", [project_id] * len(SECTIONS) + [project.organization_id])).fetchone()
    now = datetime.now(UTC)
    r: dict = {"project": project.model_dump(), "generated_at": now, "generated_by": perms["me"], "hidden": [],
               "diary_from": (now - timedelta(days=30)).date()}
    if not perms["controlling.read"]:
        r["project"]["contract_value"] = None
    for perm, label in SECTIONS:
        if not perms[perm]:
            r["hidden"].append(label)
    if perms["controlling.read"]:
        r["economics"] = (await indicators(project_id, conn)).model_dump()
    if perms["schedule.read"]:
        r["schedule"] = (await get_schedule(project_id, conn)).model_dump()
    if perms["quality.read"]:
        r["quality"] = (await project_quality(project_id, None, conn)).model_dump()
    if perms["invoice.read"]:
        inv = await list_invoices(project.organization_id, conn, project_id=project_id, direction=None, status=None, unpaid=False,
                                  overdue=False, q=None, limit=1000, offset=0)
        r["invoices"] = [i.model_dump() for i in inv]
    if perms["diary.read"]:
        entries = await list_entries(project_id, date_from=r["diary_from"], date_to=None, limit=400, conn=conn)
        r["diary"] = [e.model_dump() for e in entries]
    return r


@router.get("/projects/{project_id}/report", summary="Report stavby do XLSX alebo PDF (iba časti, ktoré smiete vidieť)")
async def project_report_file(project_id: UUID, format: Literal["xlsx", "pdf"] = Query("pdf"),
                              conn: AsyncConnection = Depends(user_db)) -> Response:
    r = await collect(conn, project_id)
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", f"report-{r['project']['project_number']}-{date.today():%Y-%m-%d}").strip("-")
    if format == "xlsx":
        body = await asyncio.to_thread(project_report.to_xlsx, r)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        org = (await (await conn.execute("SELECT organization_id FROM projects.projects WHERE id = %s", [project_id])).fetchone())
        r["logo"] = await logo_bytes(conn, org["organization_id"]) if org else None
        body = await asyncio.to_thread(project_report.to_pdf, r)
        media = "application/pdf"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{base}.{format}"'})
