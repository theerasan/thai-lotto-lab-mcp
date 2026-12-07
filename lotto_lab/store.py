"""Storage for draws and published guesses.

Everything lives in two JSON files under ``data/`` that are committed to git:

* ``draws.json``   - every draw result, ascending by date.
* ``guesses.json`` - every published guess, append-only.

Why files in git and not a database: the guess for a draw is generated once,
by the scheduled job, and committed. The commit (timestamp + content hash) is
public proof that the guess existed before the draw, and the website only ever
reads the stored record, so a page view never calls Claude or re-generates
anything. ``GuessStore`` is the single seam to swap for Supabase/Postgres if
the project ever needs one.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .models import Draw

DEFAULT_DATA_DIR = Path(os.environ.get("LOTTO_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as f:
        return json.load(f)


class DrawStore:
    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR):
        self.path = Path(data_dir) / "draws.json"

    def all(self) -> list[Draw]:
        return [Draw.from_dict(d) for d in _read_json(self.path, [])]

    def upsert(self, draws: list[Draw]) -> int:
        """Insert or replace by date. Returns how many dates were new."""
        by_date = {d.date: d for d in self.all()}
        new = sum(1 for d in draws if d.date not in by_date)
        for d in draws:
            by_date[d.date] = d
        _write_json(self.path, [by_date[k].to_dict() for k in sorted(by_date)])
        return new


class GuessStore:
    """Append-only store of published guesses, keyed by the draw they were based on."""

    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR):
        self.path = Path(data_dir) / "guesses.json"

    def all(self) -> list[dict[str, Any]]:
        return _read_json(self.path, [])

    def find(self, based_on_draw: str) -> dict[str, Any] | None:
        return next((g for g in self.all() if g["based_on_draw"] == based_on_draw), None)

    def append(self, record: dict[str, Any]) -> None:
        guesses = self.all()
        if any(g["based_on_draw"] == record["based_on_draw"] for g in guesses):
            raise ValueError(f"guess based on {record['based_on_draw']} already published; guesses are immutable")
        guesses.append(record)
        _write_json(self.path, guesses)

    def set_evaluation(self, based_on_draw: str, result_draw: str, evaluation: dict[str, Any]) -> None:
        """Attach the result once. The guess fields themselves are never rewritten."""
        guesses = self.all()
        for g in guesses:
            if g["based_on_draw"] == based_on_draw:
                if g.get("evaluation"):
                    return
                g["result_draw"] = result_draw
                g["evaluation"] = evaluation
        _write_json(self.path, guesses)


def write_json(path: Path, obj: Any) -> None:
    _write_json(path, obj)
