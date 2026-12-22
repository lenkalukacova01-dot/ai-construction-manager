"""Výpočet simulácie „Čo ak?“: vplyv posunu termínu, počtu ľudí a ceny materiálu na dokončenie, zisk a hotovosť stavby.

Čistý výpočet bez databázy a bez zápisu. Základ (bez zmien) je predikcia z ai_forecast; scenár mení iba to, čo sa ešte nestalo:
  * dokončené činnosti a už vynaložené náklady sa nemenia, objednaný materiál má dohodnutú cenu,
  * ak predchodca skončí neskôr, nasledujúca činnosť sa posunie až po vyčerpaní voľna medzi nimi; ak skončí skôr,
    nasledujúca sa pritiahne o rovnaký počet dní (nikdy nie pred dnešok),
  * hotovosť: úhrady, neuhradené faktúry v deň splatnosti a zvyšné náklady a príjmy rozložené podľa harmonogramu."""
import math
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

from .schedule_calc import Dep, topological_order

ZERO = Decimal(0)
ONE_DAY = timedelta(days=1)
TYPES = ("material", "labor", "subcontract", "equipment", "other")


@dataclass(frozen=True)
class Task:
    id: UUID
    name: str
    code: str | None
    budget_code: str | None
    start: date            # predpokladaný začiatok bez závislostí
    duration: int          # predpokladané trvanie
    state: str             # done | running | open


@dataclass(frozen=True)
class Levers:
    shift_days: int = 0
    shift_activity: UUID | None = None      # None = všetky nezačaté činnosti
    people_from: int | None = None
    people_to: int | None = None
    efficiency_pct: int = 100               # koľko práce urobí každý pridaný človek oproti doterajším
    material_pct: Decimal = ZERO

    @property
    def effective_people(self) -> Fraction:
        extra = self.people_to - self.people_from
        return self.people_from + (Fraction(extra * self.efficiency_pct, 100) if extra > 0 else Fraction(extra))

    @property
    def duration_factor(self) -> Fraction:     # zlomok, aby sa pri zaokrúhlení na celé dni nepridal deň navyše
        return self.people_from / self.effective_people if self.people_from and self.people_to else Fraction(1)

    @property
    def labor_factor(self) -> Decimal:
        """Mzdy na rovnakú prácu: pri plnej účinnosti sa nemenia, pri nižšej pridaní ľudia odpracujú viac hodín."""
        f = self.people_to / self.effective_people if self.people_from and self.people_to else Fraction(1)
        return Decimal(f.numerator) / f.denominator


@dataclass(frozen=True)
class Span:
    start: date
    finish: date


# ------------------------------------------------------------ termín
def base_spans(tasks: list[Task], deps: list[Dep]) -> dict[UUID, Span]:
    preds = _preds(deps)
    by_id = {t.id: t for t in tasks}
    out: dict[UUID, Span] = {}
    for i in topological_order(list(by_id), deps):
        t = by_id[i]
        start = max([t.start, *(_after(out, d) for d in preds[i])])
        out[i] = Span(start, start + timedelta(days=t.duration - 1))
    return out


def scenario_spans(tasks: list[Task], deps: list[Dep], base: dict[UUID, Span], lv: Levers, today: date) -> dict[UUID, Span]:
    preds = _preds(deps)
    by_id = {t.id: t for t in tasks}
    out: dict[UUID, Span] = {}
    for i in topological_order(list(by_id), deps):
        t, b = by_id[i], base[i]
        shift = lv.shift_days if lv.shift_activity == t.id or (lv.shift_activity is None and t.state == "open") else 0
        if t.state == "done":
            out[i] = b
            continue
        after = max((_after(out, d) for d in preds[i]), default=None)
        if t.state == "running":
            # skrátiť sa dá iba zvyšok po dnešku; kladný posun je prerušenie prác
            rest = (t.start - today).days + t.duration - 1
            start = max(t.start, after) if after else t.start
            days = max(1, math.ceil(rest * lv.duration_factor)) + max(shift, 0) + (start - t.start).days
            out[i] = Span(start, today + timedelta(days=days))
            continue
        start = b.start + timedelta(days=shift)
        if after:
            pulled = max(_after(base, d) for d in preds[i]) - after
            start = max(after, start - max(timedelta(0), pulled))
        start = max(start, today)
        out[i] = Span(start, start + timedelta(days=max(1, math.ceil(t.duration * lv.duration_factor)) - 1))
    return out


def _preds(deps: list[Dep]) -> dict[UUID, list[Dep]]:
    out: dict[UUID, list[Dep]] = defaultdict(list)
    for d in deps:
        out[d.successor].append(d)
    return out


def _after(spans: dict[UUID, Span], d: Dep) -> date:
    return spans[d.predecessor].finish + timedelta(days=d.lag) + ONE_DAY


# ------------------------------------------------------------ náklady
@dataclass(frozen=True)
class CostLine:
    """Zvyšné náklady jedného kódu rozpočtu (prognóza − skutočnosť)."""
    code: str | None
    remaining: Decimal
    ordered: Decimal                    # z toho objednané za dohodnutú cenu
    mix: dict[str, Decimal]             # podiel typov nákladov, súčet 1 (prázdne = nezaradené)

    def by_type(self) -> dict[str, Decimal]:
        return {t: self.remaining * share for t, share in self.mix.items()} if self.mix else {"other": self.remaining}


def scenario_line(line: CostLine, lv: Levers) -> tuple[dict[str, Decimal], Decimal, Decimal]:
    """Zvyšné náklady kódu podľa typov po zmene a z toho zmena materiálu a zmena miezd."""
    out = line.by_type()
    material = max(out.get("material", ZERO) - line.ordered, ZERO) * lv.material_pct / 100
    labor = out.get("labor", ZERO) * (lv.labor_factor - 1)
    if material:
        out["material"] += material
    if labor:
        out["labor"] += labor
    return out, material, labor


# ------------------------------------------------------------ hotovosť
@dataclass(frozen=True)
class CashInputs:
    balance: Decimal                              # prijaté − zaplatené k dnešku
    open_items: list[tuple[date, Decimal]]        # neuhradené faktúry: splatnosť, suma (+ príjem, − výdavok)
    to_invoice: Decimal                           # zmluvná cena − vystavené faktúry bez DPH
    customer_days: int
    supplier_days: int


@dataclass
class CashResult:
    end: Decimal
    low: Decimal
    low_date: date
    flows: dict[date, Decimal] = field(repr=False, default_factory=dict)

    def balance_at(self, opening: Decimal, day: date) -> Decimal:
        return opening + sum((v for d, v in self.flows.items() if d <= day), ZERO)


def work_days(tasks: list[Task], spans: dict[UUID, Span], today: date, finish: date) -> dict[str | None, list[date]]:
    """Zostávajúce dni prác podľa kódu rozpočtu; None = celé zostávajúce obdobie stavby."""
    out: dict[str | None, list[date]] = defaultdict(list)
    for t in tasks:
        if t.budget_code and t.state != "done":
            s = spans[t.id]
            out[t.budget_code] += _days(max(today, s.start), s.finish)
    out[None] = _days(today, max(today, finish))
    return out


def _days(a: date, b: date) -> list[date]:
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def simulate_cash(ci: CashInputs, lines: list[tuple[CostLine, dict[str, Decimal]]], days: dict[str | None, list[date]], today: date,
                  finish: date, extra: list[tuple[date, Decimal]]) -> CashResult:
    flows: dict[date, Decimal] = defaultdict(Decimal)
    for due, amount in ci.open_items:
        flows[max(due, today)] += amount
    accrual: dict[date, Decimal] = defaultdict(Decimal)     # rozloženie prác = rozloženie fakturácie (pôvodné ceny)
    for line, types in lines:
        when = days.get(line.code) or days[None]
        n = len(when)
        for d in when:
            accrual[d] += line.remaining / n
            for t, amount in types.items():
                flows[d if t == "labor" else d + timedelta(days=ci.supplier_days)] -= amount / n
    for d, amount in extra:
        flows[d] += amount
    end_day = max(today, finish)
    if ci.to_invoice > 0:
        total = sum(accrual.values(), ZERO)
        if total <= 0:
            accrual, total = {end_day: Decimal(1)}, Decimal(1)
        for d, a in accrual.items():
            # mesačná fakturácia: práce mesiaca sa fakturujú v jeho posledný deň, najneskôr pri dokončení
            issued = min(d.replace(day=monthrange(d.year, d.month)[1]), max(end_day, d))
            flows[issued + timedelta(days=ci.customer_days)] += ci.to_invoice * a / total
    balance = low = ci.balance
    low_date = today
    for d in sorted(flows):
        balance += flows[d]
        if balance < low:
            low, low_date = balance, d
    return CashResult(balance, low, low_date, dict(flows))


def month_ends(today: date, last: date) -> list[date]:
    out, y, m = [], today.year, today.month
    while (y, m) <= (last.year, last.month):
        out.append(date(y, m, monthrange(y, m)[1]))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out
