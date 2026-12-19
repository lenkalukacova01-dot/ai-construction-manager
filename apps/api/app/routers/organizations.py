from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from ..deps import user_db
from ..schemas import Member, MemberUpdate, Organization, OrganizationCreate, OrganizationUpdate, Role
from ..sqlutil import versioned_update

router = APIRouter(tags=["Organizácie"])

ORG_COLUMNS = """id, name, ico, dic, ic_dph, street, city, postal_code, country, contact_person, email::text AS email,
 phone, logo_path, bank_iban, bank_swift, billing_details, responsible_persons, version, created_at, updated_at"""
ORG_UPDATABLE = {"name", "dic", "ic_dph", "street", "city", "postal_code", "country", "contact_person", "email",
                 "phone", "bank_iban", "bank_swift", "billing_details", "responsible_persons"}


async def _get_org(conn: AsyncConnection, org_id: UUID) -> Organization:
    row = await (await conn.execute(f"SELECT {ORG_COLUMNS} FROM core.organizations WHERE id = %s", [org_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Organizácia neexistuje alebo nie ste jej členom.")
    return Organization(**row)


@router.post("/organizations", response_model=Organization, status_code=201,
             summary="Registrácia stavebnej spoločnosti (prihlásený používateľ sa stáva vlastníkom)")
async def register_organization(body: OrganizationCreate, conn: AsyncConnection = Depends(user_db)) -> Organization:
    payload = body.model_dump(mode="json")
    existing = await (await conn.execute(
        "SELECT 1 FROM core.organizations WHERE ico = %s", [body.ico])).fetchone()
    if existing:
        raise HTTPException(409, "Organizácia s týmto IČO už je zaregistrovaná a ste jej členom.")
    row = await (await conn.execute("SELECT core.register_organization(%s) AS id", [Jsonb(payload)])).fetchone()
    return await _get_org(conn, row["id"])


@router.get("/organizations/{org_id}", response_model=Organization)
async def get_organization(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Organization:
    return await _get_org(conn, org_id)


@router.patch("/organizations/{org_id}", response_model=Organization, summary="Úprava údajov firmy")
async def update_organization(org_id: UUID, body: OrganizationUpdate,
                              conn: AsyncConnection = Depends(user_db)) -> Organization:
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"version"})
    await versioned_update(conn, ("core", "organizations"), org_id, body.version, changes, ORG_UPDATABLE,
                           json_cols=frozenset({"billing_details", "responsible_persons"}))
    return await _get_org(conn, org_id)


@router.get("/organizations/{org_id}/roles", response_model=list[Role], summary="Roly dostupné vo firme")
async def list_roles(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Role]:
    rows = await (await conn.execute(
        """SELECT id, code, name, description, is_system FROM core.roles
           WHERE (organization_id IS NULL OR organization_id = %s) AND core.is_member(%s)
           ORDER BY is_system DESC, name""", [org_id, org_id])).fetchall()
    return [Role(**r) for r in rows]


@router.get("/organizations/{org_id}/members", response_model=list[Member], summary="Používatelia firmy")
async def list_members(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Member]:
    rows = await (await conn.execute(
        """SELECT ur.id AS membership_id, ur.user_id, u.email::text AS email, u.full_name,
                  r.code AS role_code, r.name AS role_name, ur.status, ur.version
           FROM core.user_roles ur
           JOIN core.roles r ON r.id = ur.role_id
           LEFT JOIN core.users u ON u.id = ur.user_id
           WHERE ur.organization_id = %s AND ur.record_status = 'active'
             AND core.has_permission(%s, 'users.read')
           ORDER BY u.full_name, u.email""", [org_id, org_id])).fetchall()
    return [Member(**r) for r in rows]


@router.patch("/organizations/{org_id}/members/{membership_id}", response_model=Member,
              summary="Zmena roly, zablokovanie alebo odobratie používateľa")
async def update_member(org_id: UUID, membership_id: UUID, body: MemberUpdate,
                        conn: AsyncConnection = Depends(user_db)) -> Member:
    owner = await (await conn.execute(
        "SELECT organization_id FROM core.user_roles WHERE id = %s", [membership_id])).fetchone()
    if owner is None or owner["organization_id"] != org_id:
        raise HTTPException(404, "Členstvo neexistuje alebo k nemu nemáte prístup.")
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"version"})
    await versioned_update(conn, ("core", "user_roles"), membership_id, body.version, changes,
                           {"role_id", "status", "status_reason"})
    row = await (await conn.execute(
        """SELECT ur.id AS membership_id, ur.user_id, u.email::text AS email, u.full_name,
                  r.code AS role_code, r.name AS role_name, ur.status, ur.version
           FROM core.user_roles ur JOIN core.roles r ON r.id = ur.role_id LEFT JOIN core.users u ON u.id = ur.user_id
           WHERE ur.id = %s""", [membership_id])).fetchone()
    return Member(**row)
