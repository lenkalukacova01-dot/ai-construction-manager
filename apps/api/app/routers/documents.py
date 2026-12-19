"""Projektová dokumentácia: nahrávanie cez podpísané URL, verzie, sťahovanie."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection, sql

from .. import storage
from ..config import get_settings
from ..deps import user_db
from ..schemas_documents import (
    Document,
    DocumentCategory,
    DocumentDetail,
    DocumentUpdate,
    DocumentVersion,
    DownloadLink,
    UploadStart,
    UploadTicket,
)
from ..sqlutil import versioned_update

router = APIRouter(tags=["Dokumentácia"])

DOC_SELECT = """
SELECT d.id, d.project_id, d.title, d.category, d.description, d.current_version_no, d.record_status = 'archived' AS archived,
       d.version, d.created_at, d.updated_at, v.file_name AS current_file_name, v.size_bytes AS current_size_bytes
FROM documents.documents d
LEFT JOIN documents.document_versions v ON v.document_id = d.id AND v.version_no = d.current_version_no
"""
VERSION_SELECT = """
SELECT v.id, v.version_no, v.file_name, v.mime_type, v.size_bytes, v.status, v.change_note, v.uploaded_at, v.created_at,
       v.created_by, u.full_name AS created_by_name
FROM documents.document_versions v LEFT JOIN core.users u ON u.id = v.created_by
"""


async def _doc(conn: AsyncConnection, doc_id: UUID) -> Document:
    row = await (await conn.execute(DOC_SELECT + " WHERE d.id = %s", [doc_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Dokument neexistuje alebo k nemu nemáte prístup.")
    return Document(**row)


async def _version(conn: AsyncConnection, version_id: UUID) -> dict:
    row = await (await conn.execute(
        "SELECT id, project_id, document_id, storage_key, file_name, mime_type, size_bytes, status, created_by"
        " FROM documents.document_versions WHERE id = %s", [version_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Verzia dokumentu neexistuje alebo k nej nemáte prístup.")
    return row


@router.get("/projects/{project_id}/documents", response_model=list[Document], summary="Dokumenty projektu")
async def list_documents(project_id: UUID, conn: AsyncConnection = Depends(user_db),
                         category: DocumentCategory | None = None, q: str | None = Query(None, max_length=100),
                         include_archived: bool = False) -> list[Document]:
    where = [sql.SQL("d.project_id = %s")]
    params: list = [project_id]
    if not include_archived:
        where.append(sql.SQL("d.record_status = 'active'"))
    if category:
        where.append(sql.SQL("d.category = %s"))
        params.append(category.value)
    if q:
        where.append(sql.SQL("d.title ILIKE %s"))
        params.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    query = sql.SQL(DOC_SELECT + " WHERE {} ORDER BY d.updated_at DESC LIMIT 500").format(sql.SQL(" AND ").join(where))
    return [Document(**r) for r in await (await conn.execute(query, params)).fetchall()]


@router.post("/projects/{project_id}/documents/uploads", response_model=UploadTicket, status_code=201,
             summary="Začať nahrávanie (nový dokument alebo nová verzia)")
async def start_upload(project_id: UUID, body: UploadStart, conn: AsyncConnection = Depends(user_db)) -> UploadTicket:
    storage.ensure_configured()
    s = get_settings()
    if body.size_bytes > s.document_max_bytes:
        raise HTTPException(422, f"Súbor je väčší ako povolených {s.document_max_bytes // (1024 * 1024)} MB.")
    if body.document_id is None and not body.title:
        raise HTTPException(422, "Zadajte názov dokumentu.")
    row = await (await conn.execute(
        "SELECT * FROM documents.begin_upload(%s, %s, %s, %s, %s, %s, %s, %s)",
        [project_id, body.document_id, body.title, body.category.value, body.file_name, body.mime_type, body.size_bytes,
         body.change_note])).fetchone()
    ticket = storage.presign_upload(row["storage_key"], body.mime_type, body.size_bytes)
    return UploadTicket(document_id=row["document_id"], version_id=row["version_id"], version_no=row["version_no"],
                        upload_url=ticket["url"], method=ticket["method"], headers=ticket["headers"],
                        expires_in=s.s3_url_ttl_seconds)


@router.post("/document-versions/{version_id}/complete", response_model=DocumentVersion,
             summary="Dokončiť nahrávanie (overí súbor v úložisku)")
async def complete_upload(version_id: UUID, conn: AsyncConnection = Depends(user_db)):
    storage.ensure_configured()
    v = await _version(conn, version_id)
    if v["status"] != "pending":
        raise HTTPException(409, "Nahrávanie tejto verzie už bolo ukončené.")
    obj = storage.stat_object(v["storage_key"])
    if obj is None:
        raise HTTPException(409, "Súbor sa v úložisku zatiaľ nenachádza. Nahrajte ho a skúste to znova.")
    if obj["size"] != v["size_bytes"]:
        await conn.execute("SELECT documents.finish_upload(%s, false)", [version_id])
        return JSONResponse(status_code=422, content={
            "detail": "Nahratý súbor nezodpovedá ohlásenej veľkosti. Verzia bola označená ako neúspešná."})
    await conn.execute("SELECT documents.finish_upload(%s, true)", [version_id])
    row = await (await conn.execute(VERSION_SELECT + " WHERE v.id = %s", [version_id])).fetchone()
    return DocumentVersion(**row)


@router.get("/documents/{doc_id}", response_model=DocumentDetail)
async def get_document(doc_id: UUID, conn: AsyncConnection = Depends(user_db)) -> DocumentDetail:
    d = await _doc(conn, doc_id)
    rows = await (await conn.execute(VERSION_SELECT + " WHERE v.document_id = %s ORDER BY v.version_no DESC", [doc_id])).fetchall()
    return DocumentDetail(**d.model_dump(), versions=[DocumentVersion(**r) for r in rows])


@router.patch("/documents/{doc_id}", response_model=Document, summary="Upraviť alebo archivovať dokument")
async def update_document(doc_id: UUID, body: DocumentUpdate, conn: AsyncConnection = Depends(user_db)) -> Document:
    await _doc(conn, doc_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version", "archived"})
    for key in ("title", "category"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, "Povinný údaj dokumentu nemôže byť prázdny.")
    if "category" in changes:
        changes["category"] = changes["category"].value
    if body.archived is not None:
        changes["record_status"] = "archived" if body.archived else "active"
    await versioned_update(conn, ("documents", "documents"), doc_id, body.version, changes,
                           {"title", "category", "description", "record_status"})
    return await _doc(conn, doc_id)


@router.get("/document-versions/{version_id}/download", response_model=DownloadLink,
            summary="Krátkodobý odkaz na stiahnutie verzie")
async def download(version_id: UUID, conn: AsyncConnection = Depends(user_db)) -> DownloadLink:
    storage.ensure_configured()
    v = await _version(conn, version_id)
    if v["status"] != "ready":
        raise HTTPException(409, "Táto verzia ešte nie je nahratá.")
    await conn.execute("SELECT documents.log_download(%s)", [version_id])
    url = storage.presign_download(v["storage_key"], v["file_name"], v["mime_type"])
    return DownloadLink(url=url, expires_in=get_settings().s3_url_ttl_seconds)
