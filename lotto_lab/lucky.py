"""The "lucky number" showcase: the Hot strategy's picks for the next draw, as a set.

Built only from past draws (the last WINDOW of them):

* digits - the five digits seen most often across all six positions of the 1st prize
* three  - the five 3-digit prize numbers (front 3 and back 3) seen most often
* two    - the five 2-digit prize numbers seen most often

Ties go to the number seen most recently, then the smaller number, so the set
is fully deterministic. Each number carries the counts behind it, for the
description shown under the tickets.

This is a presentation of the Hot strategy, which the backtest shows does no
better than chance. Five different 2-digit numbers match the 2-digit prize
5 times in 100, like any five numbers.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from .models import Draw

WINDOW = 60


def _ranked(counter: Counter, last_seen: dict[str, int], top: int) -> list[str]:
    return sorted(counter, key=lambda n: (-counter[n], -last_seen.get(n, -1), n))[:top]


def lucky_numbers(history: list[Draw], top: int = 5) -> dict[str, Any]:
    if not history:
        raise ValueError("need at least one past draw")
    win = history[-WINDOW:]
    digit_c: Counter = Counter()
    three_c: Counter = Counter()
    two_c: Counter = Counter()
    seen_digit: dict[str, int] = {}
    seen_three: dict[str, int] = {}
    seen_two: dict[str, int] = {}
    last_date: dict[str, str] = {}
    for i, d in enumerate(win):
        for ch in d.first:
            digit_c[ch] += 1
            seen_digit[ch] = i
        for n in set(d.front3) | set(d.back3):
            three_c[n] += 1
            seen_three[n] = i
            last_date["3:" + n] = d.date
        two_c[d.last2] += 1
        seen_two[d.last2] = i
        last_date["2:" + d.last2] = d.date

    digits = _ranked(digit_c, seen_digit, top)
    three = _ranked(three_c, seen_three, top)
    two = _ranked(two_c, seen_two, top)
    three_slots = sum(len(set(d.front3) | set(d.back3)) for d in win)
    return {
        "based_on_draw": history[-1].date,
        "window_draws": len(win),
        "window_from": win[0].date,
        "digits": [{"digit": x, "count": digit_c[x]} for x in digits],
        "digits_expected_count": round(len(win) * 6 / 10, 1),
        "three": [{"number": x, "count": three_c[x], "last_seen": last_date["3:" + x]} for x in three],
        "three_expected_count": round(three_slots / 1000, 2),
        "two": [{"number": x, "count": two_c[x], "last_seen": last_date["2:" + x]} for x in two],
        "two_expected_count": round(len(win) / 100, 2),
        "odds": {
            "two": f"{len(two)} in 100 that one of these {len(two)} matches the 2-digit prize",
            "three": f"about {len(three) * 2} in 1,000 per 3-digit prize group",
            "note": "Same odds as any other numbers. Draws are independent and random.",
        },
    }


# --- Scoring past rounds ----------------------------------------------------
#
# For every past draw we rebuild the tickets from the draws *before* it (the same
# rule the next-round tickets use), then check them against the result. Nothing
# is chosen after seeing a result. Two kinds of credit:
#
# * exact     - the number matches in order (2 digits: the last-2 prize;
#               3 digits: any front-3 / back-3 prize number)
# * any order - the same digits in a different order (e.g. 06 vs 60, or
#               "tod" for 3 digits: 123 vs 312)
#
# Each kind comes with its exact chance for that round, so the totals can be
# compared with luck.


def _sorted_key(n: str) -> str:
    return "".join(sorted(n))


def _perm_count(key: str) -> int:
    """How many distinct 3-digit numbers share these digits (1, 3 or 6)."""
    return len({a + b + c for a in key for b in key for c in key if sorted(a + b + c) == sorted(key)})


def score_lucky(rec: dict[str, Any], draw: Draw) -> dict[str, Any]:
    two = [x["number"] for x in rec["two"]]
    three = [x["number"] for x in rec["three"]]
    digits = {x["digit"] for x in rec["digits"]}
    prizes3 = list(draw.front3) + list(draw.back3)
    prize_keys = {_sorted_key(p) for p in prizes3}

    two_marks = {}
    for n in two:
        if n == draw.last2:
            two_marks[n] = "exact"
        elif n[::-1] == draw.last2:
            two_marks[n] = "any"
    three_marks = {}
    for n in three:
        if n in prizes3:
            three_marks[n] = "exact"
        elif _sorted_key(n) in prize_keys:
            three_marks[n] = "any"

    # Chance that a random draw gives at least one hit of each kind, for these picks.
    two_any_set = set(two) | {n[::-1] for n in two}
    keys = {_sorted_key(n) for n in three}
    q_three_any = sum(_perm_count(k) for k in keys) / 1000
    k = len(prizes3)
    return {
        "two_marks": two_marks,
        "three_marks": three_marks,
        "digit_hits": [ch in digits for ch in draw.first],
        "two_exact": "exact" in two_marks.values(),
        "two_any": bool(two_marks),
        "three_exact": "exact" in three_marks.values(),
        "three_any": bool(three_marks),
        "chance": {
            "two_exact": round(len(set(two)) / 100, 4),
            "two_any": round(len(two_any_set) / 100, 4),
            "three_exact": round(1 - (1 - len(set(three)) / 1000) ** k, 4),
            "three_any": round(1 - (1 - q_three_any) ** k, 4),
            "digit_mean": round(6 * len(digits) / 10, 2),
        },
    }


# --- A score out of 100 for one round -----------------------------------------
#
#   1st-prize digits: 5 points for each of the 6 digits that is on the lucky ticket (max 30)
#   2 digits:         exact 40, reversed 20
#   3 digits:         exact 30, any order 15
#
# The same rule scores RANDOM_TICKETS random tickets on the same draw, so each round
# also says what share of random tickets it beat. Luck alone averages about 50%.

POINTS = {"digit": 5, "two_exact": 40, "two_any": 20, "three_exact": 30, "three_any": 15}
RANDOM_TICKETS = 1000


def points(digits: set[str], three: list[str], two: list[str], draw: Draw) -> dict[str, int]:
    dig = sum(ch in digits for ch in draw.first) * POINTS["digit"]
    if draw.last2 in two:
        two_p = POINTS["two_exact"]
    elif draw.last2[::-1] in two:
        two_p = POINTS["two_any"]
    else:
        two_p = 0
    prizes3 = set(draw.front3) | set(draw.back3)
    if prizes3 & set(three):
        three_p = POINTS["three_exact"]
    elif {_sorted_key(p) for p in prizes3} & {_sorted_key(n) for n in three}:
        three_p = POINTS["three_any"]
    else:
        three_p = 0
    return {"digits": dig, "two": two_p, "three": three_p, "total": dig + two_p + three_p}


def beats_random(total: int, draw: Draw, n_digits: int = 5, n: int = 5) -> float:
    """Share of random tickets (same shape) this score beats on this draw; ties count half."""
    import random

    rng = random.Random(f"lucky-score|{draw.date}")
    digits10 = "0123456789"
    lower = ties = 0
    for _ in range(RANDOM_TICKETS):
        d = set(rng.sample(digits10, n_digits))
        three = [f"{x:03d}" for x in rng.sample(range(1000), n)]
        two = [f"{x:02d}" for x in rng.sample(range(100), n)]
        other = points(d, three, two, draw)["total"]
        lower += other < total
        ties += other == total
    return round((lower + ties / 2) / RANDOM_TICKETS, 3)


def lucky_history(draws: list[Draw], published: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Score the tickets for every past draw that has a full window of earlier draws."""
    from .evaluate import two_sided_p

    pub = {p["based_on_draw"]: p for p in (published or [])}
    rounds = []
    for i in range(WINDOW, len(draws)):
        rec = lucky_numbers(draws[:i])
        d = draws[i]
        s = score_lucky(rec, d)
        p = pub.get(draws[i - 1].date)
        pts = points({x["digit"] for x in rec["digits"]}, [x["number"] for x in rec["three"]], [x["number"] for x in rec["two"]], d)
        rounds.append({
            "points": pts,
            "beats": beats_random(pts["total"], d, len(rec["digits"]), len(rec["two"])),
            "date": d.date,
            "based_on_draw": draws[i - 1].date,
            "published_at": p["published_at"] if p else None,
            "result": {"first": d.first, "last2": d.last2, "front3": list(d.front3), "back3": list(d.back3)},
            "digits": "".join(x["digit"] for x in rec["digits"]),
            "digit_counts": [x["count"] for x in rec["digits"]],
            "three": [x["number"] for x in rec["three"]],
            "two": [x["number"] for x in rec["two"]],
            **s,
        })
    summary = {}
    for key in ("two_exact", "two_any", "three_exact", "three_any"):
        hits = sum(r[key] for r in rounds)
        ps = [r["chance"][key] for r in rounds]
        summary[key] = {"hits": hits, "expected": round(sum(ps), 2), "p_value": round(two_sided_p(hits, ps), 4)}
    n = len(rounds)
    summary["digits"] = {
        "mean": round(sum(sum(r["digit_hits"]) for r in rounds) / n, 3) if n else None,
        "expected": round(sum(r["chance"]["digit_mean"] for r in rounds) / n, 3) if n else None,
    }
    if n:
        summary["score"] = {
            "mean": round(sum(r["points"]["total"] for r in rounds) / n, 1),
            "beats_mean": round(sum(r["beats"] for r in rounds) / n, 3),
            "beat_half": sum(r["beats"] > 0.5 for r in rounds),
        }
    return {"rounds": rounds, "summary": summary, "draws": n,
            "from": rounds[0]["date"] if rounds else None, "to": rounds[-1]["date"] if rounds else None}
