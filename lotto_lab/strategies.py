"""Guess strategies.

Every strategy is a deterministic function of (past draws, strategy name):
the random generator is seeded from the date of the last known draw, so anyone
can re-run a published guess and get the same numbers. A strategy only ever
sees draws *before* the one it guesses, which is what makes the backtest fair.

None of these can beat chance. They exist so that the evaluation has
something popular-sounding to measure ("hot numbers", "overdue numbers").
"""

from __future__ import annotations

import hashlib
import random
from collections import Counter
from typing import Callable

from .analysis import gaps, number_counts, numbers
from .models import Draw, Pick

WINDOW = 60  # ~2.5 years of draws

DESCRIPTIONS = {
    "random": "Uniform random digits. This is the chance baseline in action.",
    "hot": f"Most frequent digit per position and most frequent 2/3-digit numbers over the last {WINDOW} draws.",
    "cold": f"Least frequent digit per position and least frequent 2/3-digit numbers over the last {WINDOW} draws.",
    "overdue": "The numbers that have gone the longest without appearing (the gambler's fallacy, made explicit).",
    "weighted": f"Random, but each number weighted by how often it appeared in the last {WINDOW} draws.",
}
STRATEGIES = tuple(DESCRIPTIONS)


def _rng(strategy: str, history: list[Draw]) -> random.Random:
    anchor = history[-1].date if history else "genesis"
    seed = hashlib.sha256(f"{strategy}|{anchor}".encode()).hexdigest()
    return random.Random(int(seed[:16], 16))


def _space(width: int) -> list[str]:
    return [f"{i:0{width}d}" for i in range(10**width)]


def _choose_by_count(counts: Counter, width: int, rng: random.Random, mode: str) -> tuple[str, int]:
    space = _space(width)
    if mode == "weighted":
        weights = [counts.get(n, 0) + 1 for n in space]
        n = rng.choices(space, weights=weights, k=1)[0]
        return n, counts.get(n, 0)
    target = (max if mode == "hot" else min)(counts.get(n, 0) for n in space)
    ties = [n for n in space if counts.get(n, 0) == target]
    return rng.choice(ties), target


def _first_by_digits(window: list[Draw], rng: random.Random, mode: str) -> tuple[str, list[int]]:
    digits, used = [], []
    for pos in range(6):
        c = Counter(d.first[pos] for d in window)
        d, cnt = _choose_by_count(c, 1, rng, mode)
        digits.append(d)
        used.append(cnt)
    return "".join(digits), used


def _count_based(history: list[Draw], mode: str, rng: random.Random) -> Pick:
    win = history[-WINDOW:]
    first, digit_counts = _first_by_digits(win, rng, mode)
    notes: dict = {"window_draws": len(win), "first_digit_counts": digit_counts}
    picks = {}
    for field, width in (("last2", 2), ("back3", 3), ("front3", 3)):
        relevant = [d for d in win if numbers(d, field)]
        n, cnt = _choose_by_count(number_counts(relevant, field), width, rng, mode)
        picks[field] = n
        notes[f"{field}_count_in_window"] = cnt
    return Pick(first=first, notes=notes, **picks)


def _random(history: list[Draw], rng: random.Random) -> Pick:
    return Pick(
        first=f"{rng.randrange(10**6):06d}",
        last2=f"{rng.randrange(100):02d}",
        back3=f"{rng.randrange(1000):03d}",
        front3=f"{rng.randrange(1000):03d}",
    )


def _overdue(history: list[Draw], rng: random.Random) -> Pick:
    picks, notes = {}, {}
    for field in ("last2", "back3", "front3"):
        g = gaps(history, field)
        never = [n for n, v in g.items() if v is None]
        if never:
            n, since = rng.choice(never), None
        else:
            worst = max(g.values())
            n, since = rng.choice([k for k, v in g.items() if v == worst]), worst
        picks[field] = n
        notes[f"{field}_draws_since"] = since
    # 1st prize: per position, the digit unseen in that position for the longest.
    first = []
    for pos in range(6):
        last_seen = {str(i): -1 for i in range(10)}
        for i, d in enumerate(history):
            last_seen[d.first[pos]] = i
        oldest = min(last_seen.values())
        first.append(rng.choice([k for k, v in last_seen.items() if v == oldest]))
    return Pick(first="".join(first), notes=notes, **picks)


_IMPL: dict[str, Callable[[list[Draw], random.Random], Pick]] = {
    "random": _random,
    "hot": lambda h, r: _count_based(h, "hot", r),
    "cold": lambda h, r: _count_based(h, "cold", r),
    "weighted": lambda h, r: _count_based(h, "weighted", r),
    "overdue": _overdue,
}


def generate(history: list[Draw], strategy: str) -> Pick:
    if strategy not in _IMPL:
        raise ValueError(f"unknown strategy {strategy!r}; choose one of {', '.join(STRATEGIES)}")
    if not history:
        raise ValueError("need at least one past draw")
    return _IMPL[strategy](history, _rng(strategy, history))
