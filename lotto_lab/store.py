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


def _write_json(path: Path, obj: Any, text: str | None = None) -> None:
    if os.environ.get("LOTTO_DATA_URL"):
        raise RuntimeError("data is read-only in remote mode (LOTTO_DATA_URL is set)")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        if text is not None:
            f.write(text)
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


# Read-only remote mode for the hosted MCP server: when LOTTO_DATA_URL is set
# (e.g. https://raw.githubusercontent.com/<owner>/<repo>/main/data), files are
# read over HTTP and cached for LOTTO_DATA_TTL seconds, so the hosted server
# picks up each new draw/guess the scheduled job commits, without a redeploy.
REMOTE_URL = os.environ.get("LOTTO_DATA_URL", "").rstrip("/")
REMOTE_TTL = float(os.environ.get("LOTTO_DATA_TTL", "900"))
_cache: dict[str, tuple[float, Any]] = {}


def _read_remote(name: str, default: Any) -> Any:
    import time

    import httpx

    now = time.monotonic()
    hit = _cache.get(name)
    if hit and now - hit[0] < REMOTE_TTL:
        return hit[1]
    try:
        r = httpx.get(f"{REMOTE_URL}/{name}", timeout=20, follow_redirects=True)
        if r.status_code == 404:
            value = default
        else:
            r.raise_for_status()
            value = r.json()
    except (httpx.HTTPError, ValueError):
        if hit:  # serve stale data rather than fail
            return hit[1]
        raise
    _cache[name] = (now, value)
    return value


def _read_json(path: Path, default: Any) -> Any:
    if REMOTE_URL:
        return _read_remote(path.name, default)
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def read_data_file(name: str, data_dir: Path = DEFAULT_DATA_DIR, default: Any = None) -> Any:
    return _read_json(Path(data_dir) / name, default)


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


def write_json_by_key(path: Path, obj: dict[str, Any]) -> None:
    """A dict written one key per line (compact values): small files, readable diffs."""
    sep = (",", ":")
    body = ",\n".join(f"{json.dumps(k)}:{json.dumps(v, separators=sep, ensure_ascii=False)}" for k, v in obj.items())
    _write_json(path, obj, "{\n" + body + "\n}\n")
