"""Descriptive statistics over past draws.

These describe the past only. Because draws are independent, none of these
numbers changes the probability of any outcome in the next draw.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Literal

from .models import Draw

Field = Literal["first", "last2", "back3", "front3"]
FIELD_SPACE = {"last2": 100, "back3": 1000, "front3": 1000}


def numbers(draw: Draw, field: Field) -> list[str]:
    if field == "first":
        return [draw.first]
    if field == "last2":
        return [draw.last2]
    if field == "back3":
        return list(dict.fromkeys(draw.back3))
    return list(dict.fromkeys(draw.front3))


def window(draws: list[Draw], last_n: int | None) -> list[Draw]:
    return draws[-last_n:] if last_n else draws


def chi_square_uniform(counts: list[int]) -> dict:
    """Chi-square goodness-of-fit against a uniform distribution."""
    n = sum(counts)
    k = len(counts)
    if n == 0:
        return {"chi2": 0.0, "df": k - 1, "p_value": 1.0}
    expected = n / k
    chi2 = sum((c - expected) ** 2 / expected for c in counts)
    return {"chi2": round(chi2, 3), "df": k - 1, "p_value": round(_chi2_sf(chi2, k - 1), 4)}


def _chi2_sf(x: float, df: int) -> float:
    """Survival function of chi-square via the regularized upper gamma function."""
    if x <= 0:
        return 1.0
    a, x2 = df / 2.0, x / 2.0
    # Series for lower gamma when x2 < a + 1, continued fraction otherwise.
    if x2 < a + 1:
        term = total = 1.0 / a
        ap = a
        for _ in range(500):
            ap += 1
            term *= x2 / ap
            total += term
            if abs(term) < abs(total) * 1e-12:
                break
        lower = total * math.exp(-x2 + a * math.log(x2) - math.lgamma(a))
        return max(0.0, 1.0 - lower)
    b = x2 + 1 - a
    c = 1 / 1e-300
    d = 1 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-12:
            break
    return min(1.0, math.exp(-x2 + a * math.log(x2) - math.lgamma(a)) * h)


def digit_frequency(draws: list[Draw], last_n: int | None = None) -> dict:
    """How often each digit 0-9 appeared in each position of the 1st prize."""
    ws = window(draws, last_n)
    positions = []
    for pos in range(6):
        c = Counter(d.first[pos] for d in ws)
        counts = [c.get(str(i), 0) for i in range(10)]
        positions.append({"position": pos + 1, "counts": dict(zip("0123456789", counts)), **chi_square_uniform(counts)})
    return {
        "draws": len(ws),
        "from": ws[0].date if ws else None,
        "to": ws[-1].date if ws else None,
        "expected_per_digit": round(len(ws) / 10, 2),
        "positions": positions,
    }


def number_counts(draws: list[Draw], field: Field) -> Counter:
    c: Counter = Counter()
    for d in draws:
        c.update(numbers(d, field))
    return c


def hot_cold(draws: list[Draw], field: Field = "last2", last_n: int | None = 60, top: int = 10) -> dict:
    ws = [d for d in window(draws, last_n) if numbers(d, field)]
    c = number_counts(ws, field)
    space = FIELD_SPACE.get(field, 100)
    width = 2 if space == 100 else 3
    all_numbers = [f"{i:0{width}d}" for i in range(space)]
    ranked = sorted(all_numbers, key=lambda n: (-c.get(n, 0), n))
    slots = sum(len(numbers(d, field)) for d in ws)
    return {
        "field": field,
        "draws": len(ws),
        "expected_count_per_number": round(slots / space, 3),
        "hot": [{"number": n, "count": c.get(n, 0)} for n in ranked[:top]],
        "cold": [{"number": n, "count": c.get(n, 0)} for n in ranked[::-1][:top]],
        "never_seen_in_window": sum(1 for n in all_numbers if c.get(n, 0) == 0),
    }


def gaps(draws: list[Draw], field: Field = "last2") -> dict[str, int | None]:
    """Draws since each number last appeared (None = never in the data)."""
    space = FIELD_SPACE.get(field, 100)
    width = 2 if space == 100 else 3
    last_seen: dict[str, int] = {}
    relevant = [d for d in draws if numbers(d, field)]
    for i, d in enumerate(relevant):
        for n in numbers(d, field):
            last_seen[n] = i
    total = len(relevant)
    return {
        f"{i:0{width}d}": (total - 1 - last_seen[f"{i:0{width}d}"]) if f"{i:0{width}d}" in last_seen else None
        for i in range(space)
    }


def gap_analysis(draws: list[Draw], field: Field = "last2", number: str | None = None, top: int = 10) -> dict:
    g = gaps(draws, field)
    space = FIELD_SPACE.get(field, 100)
    relevant = sum(1 for d in draws if numbers(d, field))
    out: dict = {
        "field": field,
        "draws": relevant,
        "expected_gap_if_random": round(space / max(1, len(numbers(draws[-1], field))) - 1, 1) if draws else None,
    }
    if number is not None:
        out["number"] = number
        out["draws_since_last_seen"] = g.get(number)
    ranked = sorted(g.items(), key=lambda kv: (-(kv[1] if kv[1] is not None else 10**9), kv[0]))
    out["most_overdue"] = [{"number": n, "draws_since": v} for n, v in ranked[:top]]
    return out
