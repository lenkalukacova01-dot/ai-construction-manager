"""Platobný QR kód PAY by square (štandard slovenských bánk): údaje platby sa zbalia do krátkeho textu pre QR kód."""

import binascii
import lzma
from datetime import date
from decimal import Decimal

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUV"
FILTERS = [{"id": lzma.FILTER_LZMA1, "lc": 3, "lp": 0, "pb": 2, "dict_size": 128 * 1024}]


def _clean(value: str | None, limit: int) -> str:
    return " ".join((value or "").split())[:limit]  # tabulátor a nový riadok oddeľujú polia


def encode(
    *, amount: Decimal, currency: str, iban: str, swift: str | None, due: date, variable_symbol: str | None, note: str, beneficiary: str
) -> str:
    fields = [
        "",
        "1",
        "1",
        f"{amount:.2f}",
        currency,
        due.strftime("%Y%m%d"),
        variable_symbol or "",
        "",
        "",
        "",
        _clean(note, 140),
        "1",
        iban,
        swift or "",
        "0",
        "0",
        _clean(beneficiary, 70),
        "",
        "",
    ]
    data = "\t".join(fields).encode()
    total = binascii.crc32(data).to_bytes(4, "little") + data
    packed = b"\x00\x00" + len(total).to_bytes(2, "little") + lzma.compress(total, format=lzma.FORMAT_RAW, filters=FILTERS)
    bits = "".join(f"{b:08b}" for b in packed)
    bits += "0" * (-len(bits) % 5)
    return "".join(ALPHABET[int(bits[i : i + 5], 2)] for i in range(0, len(bits), 5))


def qr_png(code: str) -> bytes:
    import io

    import segno

    out = io.BytesIO()
    segno.make(code, error="m", micro=False).save(out, kind="png", scale=6, border=2)
    return out.getvalue()
