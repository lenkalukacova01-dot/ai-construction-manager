import asyncio
import time
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from ..deps import user_db
from ..images import STAMP_MAX_UPLOAD, clean_stamp
from ..schemas import LogoSettings, Member, MemberUpdate, Organization, OrganizationCreate, OrganizationUpdate, Role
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


# ---- Logo firmy -------------------------------------------------------------------------------------------------
LOGO_MAX_UPLOAD = 5 * 1024 * 1024
LOGO_BOX = (800, 300)          # najväčší rozmer po zmenšení (šírka × výška)


def _normalize_logo(raw: bytes) -> tuple[bytes, int, int]:
    """Overí, že ide o obrázok PNG/JPEG/WebP, a prevedie ho na nové PNG (bez metadát, zmenšené).
    SVG a iné formáty sa odmietnu – nové PNG z pixelov nemôže obsahovať skript ani skryté údaje."""
    import io

    from PIL import Image, ImageOps, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = 40_000_000
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("PNG", "JPEG", "WEBP"):
                raise HTTPException(422, "Logo nahrajte ako obrázok PNG, JPG alebo WebP.")
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGBA")
            im.thumbnail(LOGO_BOX, Image.Resampling.LANCZOS)
            for colors in (None, 256, 64):
                out = io.BytesIO()
                (im if colors is None else im.quantize(colors)).save(out, format="PNG", optimize=True)
                if out.tell() <= 380_000:
                    return out.getvalue(), im.width, im.height
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise HTTPException(422, "Súbor sa nedá otvoriť ako obrázok. Nahrajte logo vo formáte PNG, JPG alebo WebP.") from e
    raise HTTPException(422, "Logo je príliš zložité. Nahrajte jednoduchší obrázok.")


async def _require_settings(conn: AsyncConnection, org_id: UUID) -> None:
    row = await (await conn.execute("SELECT core.has_permission(%s, 'org.settings.manage') AS ok", [org_id])).fetchone()
    if not row["ok"]:
        raise HTTPException(403, "Logo a pečiatku môže meniť iba správca firmy.")


# Transakcia sa potvrdí ešte pred odpoveďou, lebo web hneď nadväzuje ďalšou požiadavkou (animácia, obnovenie hlavičky).
SAVED_DB = Depends(user_db, scope="function")


@router.put("/organizations/{org_id}/logo", response_model=Organization, summary="Nahrať logo firmy")
async def upload_logo(org_id: UUID, file: UploadFile = File(...), conn: AsyncConnection = SAVED_DB) -> Organization:
    await _require_settings(conn, org_id)
    raw = await file.read(LOGO_MAX_UPLOAD + 1)
    if len(raw) > LOGO_MAX_UPLOAD:
        raise HTTPException(413, "Logo môže mať najviac 5 MB.")
    png, w, h = await asyncio.to_thread(_normalize_logo, raw)
    await conn.execute(
        "INSERT INTO core.organization_logos (organization_id, image, width, height) VALUES (%s, %s, %s, %s)"
        " ON CONFLICT (organization_id) DO UPDATE SET image = EXCLUDED.image, width = EXCLUDED.width, height = EXCLUDED.height,"
        " updated_at = now(), updated_by = auth.uid()", [org_id, png, w, h])
    # logo_path slúži ako značka verzie (obnovenie vyrovnávacej pamäte v prehliadači) a zapíše zmenu do auditu.
    await conn.execute("UPDATE core.organizations SET logo_path = %s WHERE id = %s",
                       [f"db:{int(time.time())}", org_id])
    return await _get_org(conn, org_id)


@router.patch("/organizations/{org_id}/logo", status_code=204, summary="Animácia loga pri načítaní")
async def update_logo_settings(org_id: UUID, body: LogoSettings, conn: AsyncConnection = SAVED_DB) -> Response:
    await _require_settings(conn, org_id)
    cur = await conn.execute(
        "UPDATE core.organization_logos SET animation = %s, updated_at = now(), updated_by = auth.uid() WHERE organization_id = %s",
        [body.animation.value, org_id])
    if cur.rowcount == 0:
        raise HTTPException(404, "Najprv nahrajte logo firmy.")
    return Response(status_code=204)


@router.delete("/organizations/{org_id}/logo", response_model=Organization, summary="Odstrániť logo firmy")
async def delete_logo(org_id: UUID, conn: AsyncConnection = SAVED_DB) -> Organization:
    await _require_settings(conn, org_id)
    await conn.execute("DELETE FROM core.organization_logos WHERE organization_id = %s", [org_id])
    await conn.execute("UPDATE core.organizations SET logo_path = NULL WHERE id = %s", [org_id])
    return await _get_org(conn, org_id)


async def logo_bytes(conn: AsyncConnection, org_id: UUID) -> bytes | None:
    row = await (await conn.execute("SELECT image FROM core.organization_logos WHERE organization_id = %s", [org_id])).fetchone()
    return bytes(row["image"]) if row else None


@router.get("/organizations/{org_id}/logo", summary="Logo firmy (PNG)", response_class=Response,
            responses={200: {"content": {"image/png": {}}}})
async def get_logo(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    png = await logo_bytes(conn, org_id)
    if png is None:
        raise HTTPException(404, "Firma nemá nahraté logo.")
    return Response(png, media_type="image/png", headers={"Content-Disposition": 'inline; filename="logo.png"'})


# ---- Pečiatka firmy ---------------------------------------------------------------------------------------------
@router.put("/organizations/{org_id}/stamp", status_code=204, summary="Nahrať pečiatku firmy")
async def upload_stamp(org_id: UUID, file: UploadFile = File(...), conn: AsyncConnection = Depends(user_db)) -> Response:
    await _require_settings(conn, org_id)
    raw = await file.read(STAMP_MAX_UPLOAD + 1)
    if len(raw) > STAMP_MAX_UPLOAD:
        raise HTTPException(413, "Pečiatka môže mať najviac 5 MB.")
    png = await asyncio.to_thread(clean_stamp, raw)
    await conn.execute(
        "INSERT INTO core.organization_stamps (organization_id, image) VALUES (%s, %s)"
        " ON CONFLICT (organization_id) DO UPDATE SET image = EXCLUDED.image, updated_at = now(), updated_by = auth.uid()",
        [org_id, png])
    return Response(status_code=204)


@router.delete("/organizations/{org_id}/stamp", status_code=204, summary="Odstrániť pečiatku firmy (faktúry sa nezmenia)")
async def delete_stamp(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _require_settings(conn, org_id)
    await conn.execute("DELETE FROM core.organization_stamps WHERE organization_id = %s", [org_id])
    return Response(status_code=204)


@router.get("/organizations/{org_id}/stamp", summary="Pečiatka firmy (PNG) pre správcu a vystavovateľa faktúr",
            response_class=Response, responses={200: {"content": {"image/png": {}}}})
async def get_stamp(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    row = await (await conn.execute("SELECT image FROM core.organization_stamps WHERE organization_id = %s", [org_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Firma nemá nahratú pečiatku alebo ju nemáte oprávnenie vidieť.")
    return Response(bytes(row["image"]), media_type="image/png")
