import re

ICO_RE = re.compile(r"^\d{8}$")


def ico_checksum_ok(ico: str) -> bool:
    """Kontrolná číslica IČO (SR/ČR): váhy 8..2, modulo 11."""
    if not ICO_RE.match(ico):
        return False
    total = sum(int(d) * w for d, w in zip(ico[:7], range(8, 1, -1), strict=True))
    r = total % 11
    check = 1 if r == 0 else 0 if r == 1 else 11 - r
    return check == int(ico[7])


def normalize_iban(v: str) -> str:
    return re.sub(r"\s+", "", v).upper()


def iban_ok(iban: str) -> bool:
    if not re.match(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$", iban):
        return False
    rearranged = iban[4:] + iban[:4]
    digits = "".join(str(int(c, 36)) for c in rearranged)
    return int(digits) % 97 == 1
