"""Bankový výpis vo formáte SEPA XML (CAMT.053), ktorý vydávajú slovenské banky v internet bankingu."""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

VS = re.compile(r"(?:^|[/\s,;(])VS[:\s]*0*(\d{1,10})(?!\d)", re.I)


class StatementError(ValueError):
    pass


@dataclass
class Movement:
    ref: str
    booked_on: date
    incoming: bool
    amount: Decimal
    currency: str
    vs: str | None
    partner: str | None
    text: str


def _strip(root: Element) -> Element:
    """Banky používajú rôzne verzie normy, líšia sa iba menným priestorom."""
    for el in root.iter():
        if isinstance(el.tag, str):
            el.tag = el.tag.rsplit("}", 1)[-1]
    return root


def _text(el: Element, *paths: str) -> str | None:
    for p in paths:
        v = (el.findtext(p) or "").strip()
        if v:
            return v
    return None


def _amount(el: Element | None) -> tuple[Decimal, str] | None:
    if el is None:
        return None
    try:
        v = Decimal((el.text or "").strip())
    except InvalidOperation as exc:
        raise StatementError("Výpis obsahuje neplatnú sumu.") from exc
    if not v.is_finite() or v < 0 or v > Decimal("999999999999"):
        raise StatementError("Výpis obsahuje neplatnú sumu.")
    return v.quantize(Decimal("0.01")), el.get("Ccy", "EUR")


def parse_camt053(data: bytes) -> tuple[list[str], list[Movement]]:
    """Vráti čísla účtov (IBAN) a zaúčtované pohyby. Neúčtované (PDNG) a stornované pohyby vynechá."""
    try:
        root = _strip(fromstring(data))
    except (ParseError, DefusedXmlException, ValueError, LookupError) as exc:
        raise StatementError("Súbor nie je platný výpis XML.") from exc
    statements = root.findall("BkToCstmrStmt/Stmt")
    if root.tag != "Document" or not statements:
        raise StatementError("Toto nie je bankový výpis vo formáte SEPA XML (CAMT.053). Stiahnite ho v internet bankingu ako XML.")
    ibans: list[str] = []
    out: list[Movement] = []
    seen: Counter[str] = Counter()
    for st in statements:
        iban = (_text(st, "Acct/Id/IBAN", "Acct/Id/Othr/Id") or "").replace(" ", "")
        if iban and iban not in ibans:
            ibans.append(iban)
        for n in st.findall("Ntry"):
            if (_text(n, "Sts/Cd", "Sts") or "BOOK") != "BOOK" or _text(n, "RvslInd") == "true":
                continue
            total = _amount(n.find("Amt"))
            day = _text(n, "BookgDt/Dt", "BookgDt/DtTm", "ValDt/Dt", "ValDt/DtTm")
            try:
                booked = date.fromisoformat((day or "")[:10])
            except ValueError as exc:
                raise StatementError("Vo výpise chýba dátum pohybu.") from exc
            if total is None:
                raise StatementError("Vo výpise chýba suma pohybu.")
            details = n.findall("NtryDtls/TxDtls")
            parts = [(d, _amount(next((x for x in (d.find("Amt"), d.find("AmtDtls/TxAmt/Amt")) if x is not None), None))) for d in details]
            # Hromadný pohyb sa rozdelí iba vtedy, keď banka uviedla sumu každej platby a súčet sedí.
            split = len(parts) > 1 and all(a and a[1] == total[1] for _, a in parts) and sum(a[0] for _, a in parts) == total[0]
            incoming = _text(n, "CdtDbtInd") == "CRDT"
            for d, amount in parts if split else [(details[0] if len(details) == 1 else n, total)]:
                if amount[0] == 0:
                    continue
                side = "Dbtr" if incoming else "Cdtr"
                partner = _text(d, f"RltdPties/{side}/Nm", f"RltdPties/{side}/Pty/Nm")
                other = _text(d, f"RltdPties/{side}Acct/Id/IBAN") or ""
                e2e = _text(d, "Refs/EndToEndId") or ""
                info = " ".join(x.text.strip() for x in d.findall("RmtInf/Ustrd") if x.text and x.text.strip())
                ref = _text(d, "RmtInf/Strd/CdtrRefInf/Ref") or ""
                m = VS.search(e2e) or VS.search(ref) or VS.search(info)
                vs = m.group(1) if m else (ref.lstrip("0") if re.fullmatch(r"\d{1,10}", ref) else None) or None
                bank = _text(d, "Refs/AcctSvcrRef") or _text(n, "AcctSvcrRef") or ""
                key = "|".join([iban, bank, str(booked), str(incoming), str(amount[0]), amount[1], other, e2e, ref, info])
                seen[key] += 1  # dva úplne rovnaké pohyby v jednom dni sú dva pohyby
                note = info or ("" if vs or e2e in ("NOTPROVIDED", "NOTPROVIDE") else e2e)
                out.append(
                    Movement(
                        ref=hashlib.sha256(f"{key}|{seen[key]}".encode()).hexdigest(),
                        booked_on=booked,
                        incoming=incoming,
                        amount=amount[0],
                        currency=amount[1],
                        vs=vs,
                        partner=partner and partner[:200],
                        text=note[:300],
                    )
                )
    return ibans, out
