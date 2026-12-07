"""Score guesses against results and against the chance baseline.

For each prize tier we know the exact probability that a *random* guess hits,
so every observed hit count can be compared with what pure chance predicts.

Tiers per guess and draw:

* ``last2``      - the 2-digit guess equals the 2-digit prize. P = 1/100.
* ``back3``      - the 3-digit guess is one of the last-3 prizes. P = k/1000 (k = 2, or 4 before 2015).
* ``front3``     - the 3-digit guess is one of the front-3 prizes (since 2015). P = k/1000.
* ``first``      - the 6-digit guess equals the 1st prize. P = 1/1,000,000.
* ``digits``     - how many of the 6 positions match the 1st prize. Binomial(6, 0.1), mean 0.6.
"""

from __future__ import annotations

import math
from typing import Any

from .models import Draw, Pick

TIERS = ("last2", "back3", "front3", "first")


def score(pick: Pick | dict[str, Any], draw: Draw) -> dict[str, Any]:
    p = pick if isinstance(pick, dict) else pick.to_dict()
    back = set(draw.back3)
    front = set(draw.front3)
    out: dict[str, Any] = {
        "last2": {"hit": p["last2"] == draw.last2, "p": 0.01},
        "back3": {"hit": p["back3"] in back, "p": len(back) / 1000},
        "first": {"hit": p["first"] == draw.first, "p": 1e-6},
        "digits": {"matches": sum(a == b for a, b in zip(p["first"], draw.first)), "expected": 0.6},
    }
    if front:
        out["front3"] = {"hit": p["front3"] in front, "p": len(front) / 1000}
    return out


def poisson_binomial_pmf(ps: list[float]) -> list[float]:
    pmf = [1.0]
    for p in ps:
        nxt = [0.0] * (len(pmf) + 1)
        for k, v in enumerate(pmf):
            nxt[k] += v * (1 - p)
            nxt[k + 1] += v * p
        pmf = nxt
    return pmf


def two_sided_p(observed: int, ps: list[float]) -> float:
    """Exact two-sided p-value: P(outcomes at least as unlikely as `observed`) under chance."""
    if not ps:
        return 1.0
    if len(ps) > 2000:  # normal approximation for very long series
        mu = sum(ps)
        sd = math.sqrt(sum(p * (1 - p) for p in ps)) or 1.0
        z = abs(observed - mu) / sd
        return math.erfc(z / math.sqrt(2))
    pmf = poisson_binomial_pmf(ps)
    p_obs = pmf[observed]
    return min(1.0, sum(v for v in pmf if v <= p_obs * (1 + 1e-9)))


def summarize(scores: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate a list of per-draw scores into observed vs expected per tier."""
    out: dict[str, Any] = {"draws": len(scores)}
    for tier in TIERS:
        rows = [s[tier] for s in scores if tier in s]
        hits = sum(1 for r in rows if r["hit"])
        ps = [r["p"] for r in rows]
        expected = sum(ps)
        var = sum(p * (1 - p) for p in ps)
        out[tier] = {
            "n": len(rows),
            "hits": hits,
            "hit_rate": round(hits / len(rows), 5) if rows else None,
            "expected_hits": round(expected, 3),
            "chance_rate": round(expected / len(rows), 5) if rows else None,
            "sd": round(math.sqrt(var), 3),
            "p_value": round(two_sided_p(hits, ps), 4) if rows and tier != "first" else None,
        }
    m = [s["digits"]["matches"] for s in scores]
    n = len(m)
    out["digits"] = {
        "n": n,
        "mean_matches": round(sum(m) / n, 4) if n else None,
        "chance_mean": 0.6,
        "chance_sd_of_mean": round(math.sqrt(6 * 0.1 * 0.9 / n), 4) if n else None,
        "distribution": {str(k): m.count(k) for k in range(7)},
        "chance_distribution": {
            str(k): round(n * math.comb(6, k) * 0.1**k * 0.9 ** (6 - k), 2) for k in range(7)
        },
    }
    return out


def cumulative(scores: list[dict[str, Any]], dates: list[str], tier: str) -> list[dict[str, Any]]:
    """Running observed hits vs expected hits and a 95% band, for charts."""
    series, hits, exp, var = [], 0, 0.0, 0.0
    for s, d in zip(scores, dates):
        if tier not in s:
            continue
        r = s[tier]
        hits += 1 if r["hit"] else 0
        exp += r["p"]
        var += r["p"] * (1 - r["p"])
        sd = math.sqrt(var)
        series.append(
            {"date": d, "hits": hits, "expected": round(exp, 3), "lo": round(max(0.0, exp - 1.96 * sd), 3), "hi": round(exp + 1.96 * sd, 3)}
        )
    return series
