"""Pins the numerology rule. site/numerology.js must give exactly these outputs too
(checked by importing site/numerology.js in a browser and comparing)."""

from datetime import date

import pytest

from lotto_lab.models import Draw
from lotto_lab.numerology import numbers, score, thai_weekday

VECTORS = [
    ("1990-02-04", "2026-12-16", "714293", ["714", "142", "429", "297", "971"], ["71", "14", "42", "29", "97"]),
    ("1985-07-21", "2026-12-16", "613280", ["613", "132", "328", "286", "861"], ["61", "13", "32", "28", "86"]),
    ("2000-01-01", "2027-01-01", "471833", ["471", "718", "183", "834", "347"], ["47", "71", "18", "83", "34"]),
    ("1999-12-31", "2026-05-02", "864075", ["864", "640", "407", "078", "786"], ["86", "64", "40", "07", "78"]),
]


@pytest.mark.parametrize("birth,draw,six,three,two", VECTORS)
def test_vectors(birth, draw, six, three, two):
    n = numbers(date.fromisoformat(birth), date.fromisoformat(draw))
    assert (n["six"], n["three"], n["two"]) == (six, three, two)


def test_thai_weekday():
    assert thai_weekday(date(1990, 2, 4)) == 1  # Sunday
    assert thai_weekday(date(2000, 1, 1)) == 7  # Saturday


def test_five_distinct_two_digit_numbers_mean_five_percent_chance():
    n = numbers(date(1990, 2, 4), date(2026, 12, 16))
    d = Draw(date="2026-12-16", first="000000", last2="71", back3=("714", "555"), front3=("111", "222"))
    s = score(n, d)
    assert s["last2"] == {"hit": True, "p": 0.05}
    assert s["back3"]["hit"] and s["back3"]["p"] == pytest.approx(1 - (998 * 997 * 996 * 995 * 994) / (1000 * 999 * 998 * 997 * 996))
    assert not s["front3"]["hit"]
