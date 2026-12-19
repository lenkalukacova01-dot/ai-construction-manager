from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection

from ..config import Settings, get_settings
from ..deps import user_db
from ..schemas import Invitation, InvitationAccept, InvitationCreate, InvitationCreated

router = APIRouter(tags=["Pozvánky"])


@router.post("/organizations/{org_id}/invitations", response_model=InvitationCreated, status_code=201,
             summary="Pozvať používateľa e-mailom")
async def create_invitation(org_id: UUID, body: InvitationCreate, conn: AsyncConnection = Depends(user_db),
                            settings: Settings = Depends(get_settings)) -> InvitationCreated:
    member = await (await conn.execute(
        """SELECT 1 FROM core.user_roles ur JOIN core.users u ON u.id = ur.user_id
           WHERE ur.organization_id = %s AND u.email = %s AND ur.status = 'active' AND ur.record_status = 'active'""",
        [org_id, body.email])).fetchone()
    if member:
        raise HTTPException(409, "Tento používateľ už je členom organizácie.")
    row = await (await conn.execute(
        "SELECT invitation_id, token FROM core.create_invitation(%s, %s, %s, %s)",
        [org_id, body.email, body.role_id, body.project_ids])).fetchone()
    inv = await (await conn.execute(
        "SELECT id, email::text AS email, expires_at FROM core.invitations WHERE id = %s", [row["invitation_id"]])).fetchone()
    # E-mail s odkazom odošle notifikačný modul (MVP 1, krok 3). Token sa v DB neukladá, iba jeho hash.
    return InvitationCreated(**inv, accept_url=f"{settings.public_app_url}/invite/{row['token']}")


@router.get("/organizations/{org_id}/invitations", response_model=list[Invitation])
async def list_invitations(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Invitation]:
    rows = await (await conn.execute(
        """SELECT id, email::text AS email, role_id, project_ids, status::text AS status, expires_at, created_at
           FROM core.invitations WHERE organization_id = %s ORDER BY created_at DESC""", [org_id])).fetchall()
    return [Invitation(**r) for r in rows]


@router.post("/organizations/{org_id}/invitations/{invitation_id}/revoke", status_code=204,
             summary="Zrušiť nepoužitú pozvánku")
async def revoke_invitation(org_id: UUID, invitation_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    cur = await conn.execute(
        "UPDATE core.invitations SET status = 'revoked' WHERE id = %s AND organization_id = %s AND status = 'pending'",
        [invitation_id, org_id])
    if cur.rowcount != 1:
        raise HTTPException(404, "Pozvánka neexistuje, už bola použitá, alebo ju nemôžete zrušiť.")


@router.post("/invitations/accept", summary="Prijať pozvánku do organizácie")
async def accept_invitation(body: InvitationAccept, conn: AsyncConnection = Depends(user_db)) -> dict:
    row = await (await conn.execute("SELECT core.accept_invitation(%s) AS organization_id", [body.token])).fetchone()
    return {"organization_id": row["organization_id"]}
