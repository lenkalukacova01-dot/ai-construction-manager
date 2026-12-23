"""Faktúry vo formáte XML pre účtovný program MRP-K/S (MRPKSData 2.0, kódovanie Windows-1250).

Kódy DPH a predkontácie nastaví účtovníčka v MRP; aplikácia ich nepozná a nehádže do súboru vlastný odhad."""

import re
from collections.abc import Sequence
from decimal import Decimal
from xml.etree import ElementTree as ET  # noqa: S405 – XML iba vytvárame, nečítame

from .schemas_finance import Direction, InvoiceDetail, VatMode

ZERO, REDUCED, BASE = "ZeroTaxRate", "ReducedTaxRate", "BaseTaxRate"
RATE_GROUP = {Decimal(0): ZERO, Decimal(5): REDUCED, Decimal(19): REDUCED, Decimal(23): BASE}


def _text(v, limit: int) -> str:
    """MRP nedovolí znaky ' # | a tabulátor."""
    return re.sub(r"\s+", " ", re.sub(r"['#|]", "", str(v or ""))).strip()[:limit].strip()


def _m(v: Decimal) -> str:
    return f"{v:.2f}"


def _q(v: Decimal) -> str:
    return f"{v:.6f}".rstrip("0").rstrip(".")


def doc_number(number: str | None) -> str:
    """Číslo dokladu má v MRP najviac 10 znakov: FA2026-0001 sa zapíše ako FA20260001."""
    s = _text(number, 50)
    return s if len(s) <= 10 else re.sub(r"[^A-Za-z0-9]", "", s)


def _add(parent: ET.Element, name: str, value: str | None) -> None:
    if value:
        ET.SubElement(parent, name).text = value


def _invoice(root: ET.Element, i: InvoiceDetail) -> None:
    received = i.direction == Direction.received
    e = ET.SubElement(root, "Invoice")
    if not received:  # prijatým faktúram dá interné číslo MRP; číslo dodávateľa je v OriginalDocumentNumber
        _add(e, "DocumentNumber", doc_number(i.number))
    _add(e, "IssueDate", i.issue_date.isoformat())
    _add(e, "CurrencyCode", i.currency)
    _add(e, "ValuesWithTax", "F")
    sums: dict[str, list[Decimal]] = {}
    for v in i.vat_summary:
        acc = sums.setdefault(RATE_GROUP.get(v.vat_rate, BASE), [Decimal(0), Decimal(0)])
        acc[0] += v.net
        acc[1] += v.vat
    for group in (ZERO, REDUCED, BASE):
        if group in sums:
            _add(e, f"{group}Amount", _m(sums[group][0]))
    for group in (REDUCED, BASE):
        if group in sums:
            _add(e, f"{group}Tax", _m(sums[group][1]))
    _add(e, "TaxPointDate", i.tax_point_date.isoformat())
    _add(e, "DeliveryDate", i.tax_point_date.isoformat())
    _add(e, "PaymentDueDate", i.due_date.isoformat())
    reverse = i.vat_mode == VatMode.reverse_charge
    note = [i.project_number and f"Stavba {i.project_number}", reverse and "Prenesenie daňovej povinnosti", i.note]
    _add(e, "Note", _text(". ".join(x for x in note if x), 1000))
    vs = _text(i.variable_symbol, 50)
    _add(e, "VariableSymbol", vs if len(vs) <= 10 else None)
    _add(e, "OriginalDocumentNumber", _text(i.number, 32))
    _add(e, "InvoiceType", "F")
    c = ET.SubElement(e, "Company")
    _add(c, "CompanyId", _text(i.partner_ico, 12))
    _add(c, "Name", _text(i.partner_name, 50))
    _add(c, "Name2", _text(_text(i.partner_name, 200)[50:], 50))
    _add(c, "Street", _text(i.partner_address, 30))
    _add(c, "VatNumber", _text(i.partner_dic, 17))
    _add(c, "VatNumberSK", _text(i.partner_ic_dph, 14))
    items = ET.SubElement(e, "Items")
    for ln in i.lines:
        x = ET.SubElement(items, "Item")
        _add(x, "Description", _text(ln.description, 100))
        _add(x, "RowType", "1")
        _add(x, "UnitCode", _text(ln.unit, 3))
        _add(x, "Quantity", _q(ln.quantity))
        _add(x, "UnitPrice", _q(ln.unit_price))
        _add(x, "TaxPercent", _m(ln.vat_rate if i.vat_mode == VatMode.standard else Decimal(0)))
    totals = ET.SubElement(e, "SumValues")
    for v in i.vat_summary:
        x = ET.SubElement(totals, "SumValue")
        _add(x, "TaxPercent", _m(v.vat_rate))
        _add(x, "CurrencyCode", i.currency)
        _add(x, "Amount", _m(v.net))
        _add(x, "Tax", _m(v.vat))


def build(invoices: Sequence[InvoiceDetail], direction: Direction) -> bytes:
    root = ET.Element("MRPKSData", version="2.0")
    box = ET.SubElement(root, "IssuedInvoices" if direction == Direction.issued else "IncomingInvoices")
    for i in invoices:
        _invoice(box, i)
    ET.indent(root)
    return ET.tostring(root, encoding="windows-1250", xml_declaration=True)
