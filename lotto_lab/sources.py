"""Where draw results come from.

Primary: the Government Lottery Office (GLO) results API that powers
https://www.glo.or.th (the operator itself). It is not a documented public API,
so the response shape could change without notice; every parsed draw is
validated before it is stored.

Fallback / calendar: the community archive https://github.com/vicha-w/thai-lotto-archive
(results scraped from Sanook News since 2006-12-30). It is used for the list of
past draw dates (draws are not always on the 1st and 16th: 17 Jan, 2 May and
30 Dec happen) and, only when GLO has no record for a date, for the numbers.
Such draws are tagged ``source="archive"``.
"""

from __future__ import annotations

import re
from datetime import date

import httpx

from .models import Draw

GLO_BY_DATE = "https://www.glo.or.th/api/checking/getLotteryResult"
GLO_LATEST = "https://www.glo.or.th/api/lottery/getLatestLottery"
ARCHIVE_LIST = "https://api.github.com/repos/vicha-w/thai-lotto-archive/contents/lottonumbers"
ARCHIVE_RAW = "https://raw.githubusercontent.com/vicha-w/thai-lotto-archive/master/lottonumbers/{d}.txt"

USER_AGENT = "thai-lotto-lab/0.1 (+https://github.com/theerasan/thai-lotto-lab-mcp)"

_SIX = re.compile(r"^\d{6}$")
_THREE = re.compile(r"^\d{3}$")
_TWO = re.compile(r"^\d{2}$")


class SourceError(RuntimeError):
    pass


def _client() -> httpx.Client:
    return httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=True)


def validate(d: Draw) -> Draw:
    """Reject anything that is not shaped like a real result."""
    date.fromisoformat(d.date)
    if not _SIX.match(d.first):
        raise SourceError(f"{d.date}: bad first prize {d.first!r}")
    if not _TWO.match(d.last2):
        raise SourceError(f"{d.date}: bad last2 {d.last2!r}")
    if not d.back3 or not all(_THREE.match(x) for x in d.back3):
        raise SourceError(f"{d.date}: bad back3 {d.back3!r}")
    if not all(_THREE.match(x) for x in d.front3):
        raise SourceError(f"{d.date}: bad front3 {d.front3!r}")
    return d


def _parse_glo(result: dict) -> Draw:
    data = result["data"]

    def values(key: str) -> list[str]:
        return [n["value"] for n in (data.get(key) or {}).get("number", [])]

    first = values("first")
    last2 = values("last2")
    if not first or not last2:
        raise SourceError(f"GLO result for {result.get('date')} has no first/last2 yet")
    return validate(
        Draw(
            date=result["date"],
            first=first[0],
            last2=last2[0],
            back3=tuple(values("last3b")),
            front3=tuple(values("last3f")),
            source="glo",
        )
    )


def fetch_glo(day: date, client: httpx.Client | None = None) -> Draw | None:
    """Official result for one date, or None when GLO has no draw on it."""
    own = client is None
    client = client or _client()
    try:
        r = client.post(
            GLO_BY_DATE,
            json={"date": f"{day.day:02d}", "month": f"{day.month:02d}", "year": str(day.year)},
        )
        r.raise_for_status()
        body = r.json()
        result = (body.get("response") or {}).get("result")
        if not result:
            return None
        return _parse_glo(result)
    finally:
        if own:
            client.close()


def fetch_glo_latest(client: httpx.Client | None = None) -> Draw:
    own = client is None
    client = client or _client()
    try:
        r = client.post(GLO_LATEST, json={})
        r.raise_for_status()
        return _parse_glo(r.json()["response"])
    finally:
        if own:
            client.close()


def archive_dates(client: httpx.Client | None = None) -> list[str]:
    """Every draw date the community archive knows about (ISO strings, ascending)."""
    own = client is None
    client = client or _client()
    try:
        r = client.get(ARCHIVE_LIST)
        r.raise_for_status()
        names = [item["name"] for item in r.json()]
        return sorted(n.removesuffix(".txt") for n in names if re.match(r"^\d{4}-\d{2}-\d{2}\.txt$", n))
    finally:
        if own:
            client.close()


def parse_archive(iso: str, text: str) -> Draw:
    fields: dict[str, list[str]] = {}
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0].isupper():
            fields[parts[0]] = parts[1:]
    back3 = fields.get("THREE_LAST") or fields.get("THREE") or []
    return validate(
        Draw(
            date=iso,
            first=fields["FIRST"][0],
            last2=fields["TWO"][0],
            back3=tuple(back3),
            front3=tuple(fields.get("THREE_FIRST", [])),
            source="archive",
        )
    )


def fetch_archive(iso: str, client: httpx.Client | None = None) -> Draw:
    own = client is None
    client = client or _client()
    try:
        r = client.get(ARCHIVE_RAW.format(d=iso))
        r.raise_for_status()
        return parse_archive(iso, r.text)
    finally:
        if own:
            client.close()


def client() -> httpx.Client:
    return _client()


# --- Every prize of a draw (for the "see all prizes" view) ------------------

PRIZE_KEYS = ("near1", "second", "third", "fourth", "fifth")
_ARCHIVE_PRIZE = {"NEAR_FIRST": "near1", "SECOND": "second", "THIRD": "third", "FOURTH": "fourth", "FIFTH": "fifth"}


def _check_prizes(iso: str, prizes: dict) -> dict:
    for key in PRIZE_KEYS:
        nums = prizes.get(key) or []
        if not nums or not all(_SIX.match(n) for n in nums):
            raise SourceError(f"{iso}: bad {key} prize list")
        prizes[key] = sorted(nums)
    return prizes


def fetch_prizes(iso: str, client: httpx.Client | None = None) -> dict:
    """All lower prizes of one draw: GLO when it has the date, else the community archive.

    Returns {"near1": [...], "second": [...], ..., "fifth": [...], "price": {...} | None, "source": ...}.
    """
    own = client is None
    client = client or _client()
    try:
        day = date.fromisoformat(iso)
        r = client.post(GLO_BY_DATE, json={"date": f"{day.day:02d}", "month": f"{day.month:02d}", "year": str(day.year)})
        r.raise_for_status()
        result = (r.json().get("response") or {}).get("result")
        data = (result or {}).get("data") or {}
        if all((data.get(k) or {}).get("number") for k in PRIZE_KEYS):
            out = {k: [n["value"] for n in data[k]["number"]] for k in PRIZE_KEYS}
            price = {k: int(float(v["price"])) for k, v in data.items() if isinstance(v, dict) and v.get("price")}
            try:
                return {**_check_prizes(iso, out), "price": price, "source": "glo"}
            except SourceError:
                pass  # malformed official list: fall back to the archive below
        r = client.get(ARCHIVE_RAW.format(d=iso))
        r.raise_for_status()
        out: dict = {}
        for line in r.text.splitlines():
            parts = line.split()
            if parts and parts[0] in _ARCHIVE_PRIZE:
                out[_ARCHIVE_PRIZE[parts[0]]] = parts[1:]
        return {**_check_prizes(iso, out), "price": None, "source": "archive"}
    finally:
        if own:
            client.close()
