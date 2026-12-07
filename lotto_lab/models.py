"""Plain data types shared by the pipeline, the MCP server and the site."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Draw:
    """One Thai Government Lottery draw.

    `front3` is empty for draws before the August 2015 format change; back then
    there were four "last three digits" numbers, which are stored in `back3`.
    """

    date: str  # ISO date of the draw, Bangkok time (YYYY-MM-DD)
    first: str  # 1st prize, 6 digits
    last2: str  # 2-digit prize
    back3: tuple[str, ...]  # last-3-digit prize numbers (2 since 2015, 4 before)
    front3: tuple[str, ...] = ()  # front-3-digit prize numbers (2, since 2015)
    source: str = "glo"  # "glo" (official API) or "archive" (community archive)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["back3"] = list(self.back3)
        d["front3"] = list(self.front3)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Draw":
        return cls(
            date=d["date"],
            first=d["first"],
            last2=d["last2"],
            back3=tuple(d.get("back3", ())),
            front3=tuple(d.get("front3", ())),
            source=d.get("source", "glo"),
        )


@dataclass
class Pick:
    """One strategy's guess for one draw."""

    first: str
    front3: str
    back3: str
    last2: str
    notes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
