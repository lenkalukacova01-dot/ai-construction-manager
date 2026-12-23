"""Prístup k S3-kompatibilnému úložisku dokumentov (podpísané URL, overenie objektu)."""
from collections.abc import Iterator
from functools import lru_cache

from fastapi import HTTPException

from .config import get_settings


@lru_cache
def _client():
    import boto3
    from botocore.config import Config

    s = get_settings()
    return boto3.client(
        "s3", region_name=s.s3_region, endpoint_url=s.s3_endpoint_url,
        aws_access_key_id=s.s3_access_key_id, aws_secret_access_key=s.s3_secret_access_key,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path" if s.s3_force_path_style else "auto"}),
    )


def _bucket() -> str:
    bucket = get_settings().s3_bucket
    if not bucket:
        raise HTTPException(503, "Úložisko dokumentov nie je nastavené. Kontaktujte administrátora.")
    return bucket


def ensure_configured() -> None:
    _bucket()


def presign_upload(key: str, mime: str, size: int) -> dict:
    """Podpísaná URL na PUT; podpis zahŕňa typ aj veľkosť obsahu, iný súbor úložisko odmietne."""
    url = _client().generate_presigned_url(
        "put_object", Params={"Bucket": _bucket(), "Key": key, "ContentType": mime, "ContentLength": size},
        ExpiresIn=get_settings().s3_url_ttl_seconds, HttpMethod="PUT")
    return {"url": url, "method": "PUT", "headers": {"Content-Type": mime}}


def presign_download(key: str, file_name: str, mime: str) -> str:
    from urllib.parse import quote

    disposition = f"attachment; filename*=UTF-8''{quote(file_name)}"
    return _client().generate_presigned_url(
        "get_object", Params={"Bucket": _bucket(), "Key": key, "ResponseContentDisposition": disposition,
                              "ResponseContentType": mime},
        ExpiresIn=get_settings().s3_url_ttl_seconds)


def stat_object(key: str) -> dict | None:
    """Vráti {size, content_type} alebo None, ak objekt neexistuje."""
    from botocore.exceptions import ClientError

    try:
        head = _client().head_object(Bucket=_bucket(), Key=key)
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            return None
        raise HTTPException(502, "Úložisko dokumentov neodpovedá. Skúste to znova.") from None
    return {"size": head["ContentLength"], "content_type": head.get("ContentType")}


def presign_view(key: str, mime: str) -> str:
    """Krátkodobá URL na zobrazenie obrázka v prehliadači (inline)."""
    return _client().generate_presigned_url(
        "get_object", Params={"Bucket": _bucket(), "Key": key, "ResponseContentDisposition": "inline",
                              "ResponseContentType": mime},
        ExpiresIn=get_settings().s3_url_ttl_seconds)


def read_bytes(key: str, max_bytes: int, first: int | None = None) -> bytes:
    """Načíta objekt (alebo jeho začiatok). Väčší objekt ako max_bytes odmietne."""
    from botocore.exceptions import ClientError

    params = {"Bucket": _bucket(), "Key": key}
    if first is not None:
        params["Range"] = f"bytes=0-{first - 1}"
    try:
        obj = _client().get_object(**params)
    except ClientError:
        raise HTTPException(502, "Úložisko neodpovedá alebo súbor chýba.") from None
    if first is None and obj["ContentLength"] > max_bytes:
        raise HTTPException(422, "Súbor v úložisku je príliš veľký.")
    return obj["Body"].read(max_bytes)


def put_bytes(key: str, data: bytes, mime: str) -> None:
    """Uloží súbor, ktorý vytvoril server (napr. prekódovanú fotografiu z dochádzkového panela)."""
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        _client().put_object(Bucket=_bucket(), Key=key, Body=data, ContentType=mime)
    except (ClientError, BotoCoreError):
        raise HTTPException(502, "Úložisko neodpovedá. Skúste to znova.") from None


def delete_object(key: str) -> bool:
    """Zmaže objekt; True, ak v úložisku už nie je."""
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        _client().delete_object(Bucket=_bucket(), Key=key)
    except (ClientError, BotoCoreError):
        return False
    return True


def iter_object(key: str, chunk: int = 1024 * 1024) -> Iterator[bytes]:
    """Číta objekt po častiach, aby sa veľký súbor nemusel zmestiť do pamäte."""
    body = _client().get_object(Bucket=_bucket(), Key=key)["Body"]
    try:
        yield from body.iter_chunks(chunk)
    finally:
        body.close()
