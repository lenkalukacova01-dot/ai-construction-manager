"""Zápis balíka na odovzdanie po častiach. Súbory sa posielajú hneď, takže veľké prílohy nezaberú pamäť servera."""

import logging
import re
import unicodedata
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime

log = logging.getLogger(__name__)


@dataclass
class Entry:
    path: str
    body: bytes | None = None
    key: str | None = None  # objekt v úložisku


def safe_name(value: str, limit: int = 90) -> str:
    """Názov, ktorý zvládne Windows aj telefón: bez diakritiky, ciest a vyhradených znakov."""
    ascii_ = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    out = re.sub(r"[^A-Za-z0-9._ -]+", "-", ascii_)
    out = re.sub(r"\s+", " ", out).strip(" .-")
    if len(out) > limit:
        stem, dot, ext = out.rpartition(".")
        out = f"{stem[: limit - len(ext) - 1].rstrip(' .')}.{ext}" if dot and len(ext) <= 5 else out[:limit].rstrip(" .")
    return out or "subor"


def unique(paths: Iterable[Entry]) -> list[Entry]:
    seen: set[str] = set()
    out = []
    for e in paths:
        folder, _, name = e.path.rpartition("/")
        stem, dot, ext = name.rpartition(".")
        if not dot:
            stem, ext = name, ""
        n, path = 1, e.path
        while path.lower() in seen:
            n += 1
            path = f"{folder}/{stem} ({n}){dot}{ext}".lstrip("/")
        seen.add(path.lower())
        out.append(Entry(path, e.body, e.key))
    return out


class _Sink:
    """Výstup bez pretáčania: zipfile zapisuje, generátor odoberá."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def write(self, data: bytes) -> int:
        self.buf += data
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


def stream_zip(entries: list[Entry], open_object: Callable[[str], Iterator[bytes]], now: datetime) -> Iterator[bytes]:
    sink = _Sink()
    missing: list[str] = []
    stamp = now.timetuple()[:6]
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED) as z:
        for e in entries:
            info = zipfile.ZipInfo(e.path, stamp)
            if e.body is not None:
                z.writestr(info, e.body, zipfile.ZIP_DEFLATED)
                yield sink.take()
                continue
            chunks = open_object(e.key)
            try:
                first = next(chunks, b"")
            except Exception:  # noqa: BLE001 – jeden chýbajúci súbor nesmie pokaziť celý balík, uvedie sa v zozname
                log.exception("Súbor do odovzdávacieho balíka sa nepodarilo načítať")
                missing.append(e.path)
                continue
            # Ak sa čítanie preruší v polovici súboru, sťahovanie zlyhá celé; poškodený súbor sa nevydáva za správny.
            with z.open(info, "w", force_zip64=True) as f:
                f.write(first)
                yield sink.take()
                for c in chunks:
                    f.write(c)
                    yield sink.take()
        if missing:
            text = "Tieto súbory sa nepodarilo načítať z úložiska a v balíku chýbajú:\r\n\r\n" + "\r\n".join(missing)
            z.writestr(zipfile.ZipInfo("CHYBAJUCE SUBORY.txt", stamp), ("\ufeff" + text).encode(), zipfile.ZIP_DEFLATED)
    yield sink.take()
