"""Personal "numerology numbers": a for-fun feature, tested against chance like everything else.

The rule is deterministic: the same birth date and draw date always give the
same numbers. The website runs an identical copy of `numbers()` in JavaScript
(site/numerology.js), so a visitor's birth date never leaves their browser.
tests/test_numerology.py pins test vectors that both copies must match.

Rule
----
* life path  = digital root of all digits of the birth date (YYYYMMDD)
* weekday    = Thai weekday number of the birth date (Sunday = 1 ... Saturday = 7)
* birth day  = digital root of the day of the month
* draw       = digital root of all digits of the draw date
* seed       = [lp, wd, bd, dn, (lp+dn)%10, (wd*bd)%10, (lp*dn+wd)%10], then
               x_k = (7*x_{k-1} + k) % 10 until there are five distinct digits
* core       = the first five distinct digits c0..c4
* 6 digits   = c0 c1 c2 c3 c4 + (sum(core) % 10)
* 3 digits   = c0c1c2, c1c2c3, c2c3c4, c3c4c0, c4c0c1
* 2 digits   = c0c1,   c1c2,   c2c3,   c3c4,   c4c0

Five 2-digit numbers cover 5 of 100 possibilities, so chance alone hits the
2-digit prize 5% of the time. Nothing in the rule changes that.
"""

from __future__ import annotations

import math
from datetime import date
from math import comb
from typing import Any

from .models import Draw

PANEL_YEAR = 1990  # backtest panel: one person born on each day of this year


def digital_root(n: int) -> int:
    while n > 9:
        n = sum(int(c) for c in str(n))
    return n


def _digit_sum(d: date) -> int:
    return sum(int(c) for c in d.strftime("%Y%m%d"))


def thai_weekday(d: date) -> int:
    return (d.weekday() + 1) % 7 + 1  # Monday=0 in Python -> Sunday=1 ... Saturday=7


def core_digits(birth: date, draw: date) -> dict[str, Any]:
    lp = digital_root(_digit_sum(birth))
    wd = thai_weekday(birth)
    bd = digital_root(birth.day)
    dn = digital_root(_digit_sum(draw))
    seq = [lp, wd, bd, dn, (lp + dn) % 10, (wd * bd) % 10, (lp * dn + wd) % 10]
    core: list[int] = []
    for x in seq:
        if x % 10 not in core:
            core.append(x % 10)
    x, k = seq[-1], len(seq)
    while len(core) < 5:
        x = (7 * x + k) % 10
        k += 1
        if x not in core:
            core.append(x)
    return {"life_path": lp, "weekday": wd, "birth_day": bd, "draw_number": dn, "core": core[:5]}


def numbers(birth: date, draw: date) -> dict[str, Any]:
    info = core_digits(birth, draw)
    c = info["core"]
    s = "".join(map(str, c))
    return {
        **info,
        "six": s + str(sum(c) % 10),
        "three": [s[i] + s[(i + 1) % 5] + s[(i + 2) % 5] for i in range(5)],
        "two": [s[i] + s[(i + 1) % 5] for i in range(5)],
    }


def _p_any(m: int, k: int, space: int) -> float:
    """P(at least one of m distinct guesses is among k distinct winning numbers)."""
    return 1 - comb(space - k, m) / comb(space, m)


def score(nums: dict[str, Any], draw: Draw) -> dict[str, Any]:
    two, three = set(nums["two"]), set(nums["three"])
    back, front = set(draw.back3), set(draw.front3)
    out = {
        "last2": {"hit": draw.last2 in two, "p": len(two) / 100},
        "back3": {"hit": bool(three & back), "p": _p_any(len(three), len(back), 1000)},
        "first": {"hit": nums["six"] == draw.first, "p": 1e-6},
    }
    if front:
        out["front3"] = {"hit": bool(three & front), "p": _p_any(len(three), len(front), 1000)}
    return out


def panel_backtest(draws: list[Draw], min_history: int = 24) -> dict[str, Any]:
    """Everyone born on each day of PANEL_YEAR uses their numbers on every past draw.

    People's numbers are correlated within a draw (they share the draw date), so
    the test treats each draw as one observation: the share of the panel that hit.
    Draws are independent, so the mean share is compared with chance via a z-test
    on its empirical standard error.
    """
    panel = [date.fromordinal(o) for o in range(date(PANEL_YEAR, 1, 1).toordinal(), date(PANEL_YEAR + 1, 1, 1).toordinal())]
    targets = draws[min_history:]
    tiers: dict[str, dict[str, list[float]]] = {t: {"share": [], "p": []} for t in ("last2", "back3", "front3", "first")}
    for d in targets:
        dd = date.fromisoformat(d.date)
        scores = [score(numbers(b, dd), d) for b in panel]
        for t in tiers:
            rows = [s[t] for s in scores if t in s]
            if rows:
                tiers[t]["share"].append(sum(r["hit"] for r in rows) / len(rows))
                tiers[t]["p"].append(sum(r["p"] for r in rows) / len(rows))
    out: dict[str, Any] = {
        "panel": f"{len(panel)} birthdays (every day of {PANEL_YEAR})",
        "draws": len(targets),
        "from": targets[0].date if targets else None,
        "to": targets[-1].date if targets else None,
    }
    for t, v in tiers.items():
        n = len(v["share"])
        if not n:
            continue
        mean = sum(v["share"]) / n
        chance = sum(v["p"]) / n
        var = sum((x - mean) ** 2 for x in v["share"]) / max(1, n - 1)
        se = math.sqrt(var / n)
        z = (mean - chance) / se if se > 0 else 0.0
        out[t] = {
            "draws": n,
            "hit_rate": round(mean, 5),
            "chance_rate": round(chance, 5),
            "draws_with_any_hit": sum(1 for x in v["share"] if x > 0),
            "z": round(z, 2) if se > 0 else None,
            "p_value": round(math.erfc(abs(z) / math.sqrt(2)), 4) if se > 0 else None,
        }
    return out
