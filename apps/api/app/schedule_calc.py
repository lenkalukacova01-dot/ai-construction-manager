"""Deterministický výpočet harmonogramu (metóda kritickej cesty) v kalendárnych dňoch.

Vstup: činnosti s plánovaným začiatkom a trvaním a závislosti koniec–začiatok s posunom (lag).
 * dopredný prechod: najskorší začiatok = max(plánovaný začiatok, koniec predchodcu + posun + 1),
 * spätný prechod od konca stavby: najneskorší koniec = min(koniec stavby, začiatok nástupcu − posun − 1),
 * rezerva = najneskorší − najskorší začiatok; kritická činnosť má rezervu 0,
 * konflikt: plánovaný začiatok je skôr, než dovoľujú závislosti.
Výpočet nepoužíva AI ani náhodu, rovnaké vstupy dávajú vždy rovnaký výsledok."""
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID


@dataclass(frozen=True)
class Act:
    id: UUID
    start: date
    duration: int  # kalendárne dni, >= 1


@dataclass(frozen=True)
class Dep:
    predecessor: UUID
    successor: UUID
    lag: int


@dataclass
class Result:
    early_start: date
    early_finish: date
    late_start: date
    late_finish: date
    total_float: int
    critical: bool
    conflict: bool


def topological_order(ids: list[UUID], deps: list[Dep]) -> list[UUID]:
    indeg = {i: 0 for i in ids}
    succ: dict[UUID, list[UUID]] = {i: [] for i in ids}
    for d in deps:
        indeg[d.successor] += 1
        succ[d.predecessor].append(d.successor)
    ready = sorted([i for i in ids if indeg[i] == 0], key=str)
    order: list[UUID] = []
    while ready:
        n = ready.pop(0)
        order.append(n)
        for s in sorted(succ[n], key=str):
            indeg[s] -= 1
            if indeg[s] == 0:
                ready.append(s)
    if len(order) != len(ids):
        raise ValueError("Harmonogram obsahuje cyklus.")
    return order


def compute(acts: list[Act], deps: list[Dep]) -> tuple[dict[UUID, Result], date | None, date | None]:
    if not acts:
        return {}, None, None
    by_id = {a.id: a for a in acts}
    deps = [d for d in deps if d.predecessor in by_id and d.successor in by_id]
    order = topological_order(list(by_id), deps)
    preds: dict[UUID, list[Dep]] = {i: [] for i in by_id}
    succs: dict[UUID, list[Dep]] = {i: [] for i in by_id}
    for d in deps:
        preds[d.successor].append(d)
        succs[d.predecessor].append(d)
    one = timedelta(days=1)
    es: dict[UUID, date] = {}
    ef: dict[UUID, date] = {}
    for i in order:
        a = by_id[i]
        start = a.start
        for d in preds[i]:
            start = max(start, ef[d.predecessor] + timedelta(days=d.lag) + one)
        es[i] = start
        ef[i] = start + timedelta(days=a.duration - 1)
    finish = max(ef.values())
    project_start = min(a.start for a in acts)
    lf: dict[UUID, date] = {}
    ls: dict[UUID, date] = {}
    for i in reversed(order):
        a = by_id[i]
        end = finish
        for d in succs[i]:
            end = min(end, ls[d.successor] - timedelta(days=d.lag) - one)
        lf[i] = end
        ls[i] = end - timedelta(days=a.duration - 1)
    out = {}
    for i, a in by_id.items():
        flt = (ls[i] - es[i]).days
        out[i] = Result(es[i], ef[i], ls[i], lf[i], flt, flt == 0, a.start < es[i])
    return out, project_start, finish
