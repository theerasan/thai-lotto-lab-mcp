"""The scheduled job: fetch results, score open guesses, publish the next guess, rebuild site data.

    python -m lotto_lab.pipeline run          # what the cron job runs
    python -m lotto_lab.pipeline backfill     # one-off: load history since 2006
    python -m lotto_lab.pipeline build-site   # only regenerate site/data/*.json

Publishing is idempotent: a guess is keyed by the last draw it was based on, so
re-running the job (or reloading the website) never creates a second guess and
never calls Claude again for the same draw.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import time

import httpx
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import analysis, sources, strategies
from .lucky import lucky_history, lucky_numbers
from .evaluate import cumulative, score, summarize
from .explain import explain
from .models import Draw
from .store import DEFAULT_DATA_DIR, DrawStore, GuessStore, read_data_file, write_json, write_json_by_key

log = logging.getLogger("lotto_lab")

BANGKOK = timezone(timedelta(hours=7))
DRAW_HOUR = 14  # draws start around 14:30 Bangkok time; a guess must exist before 14:00
HEADLINE = "hot"
BACKTEST_MIN_HISTORY = 24
SITE_DATA = Path(os.environ.get("LOTTO_SITE_DATA", Path(__file__).resolve().parent.parent / "site" / "data"))


def load_schedule(data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, Any]:
    """One-off draw-date changes announced by GLO (data/schedule.json)."""
    s = read_data_file("schedule.json", data_dir, default=None) or {}
    return {"moved": dict(s.get("moved") or {}), "cancelled": set(s.get("cancelled") or [])}


def _nominal_after(d: date) -> date:
    """Next 1st/16th strictly after `d`."""
    if d.day < 16:
        return date(d.year, d.month, 16)
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(y, m, 1)


def _yearly_rule(nominal: date) -> date:
    """Standing GLO rules: 1 Jan -> 2 Jan (New Year), 16 Jan -> 17 Jan (Teachers' Day, permanent from 2026)."""
    if nominal.month == 1 and nominal.day == 1:
        return nominal.replace(day=2)
    if nominal.month == 1 and nominal.day == 16 and nominal.year >= 2026:
        return nominal.replace(day=17)
    return nominal


def next_draw_estimate(last: str, schedule: dict[str, Any] | None = None) -> str:
    """Next draw after `last`: the 1st or 16th, adjusted by yearly rules and data/schedule.json.

    `schedule["moved"]` maps a scheduled date to its actual date (keyed by the nominal
    1st/16th or by the rule-adjusted date); `schedule["cancelled"]` lists dates with no draw.
    """
    if schedule is None:
        schedule = load_schedule()
    moved, cancelled = schedule.get("moved", {}), set(schedule.get("cancelled", ()))
    last_d = date.fromisoformat(last)
    nominal = last_d
    for _ in range(24):  # a year of rounds is plenty; guards against a bad schedule file
        nominal = _nominal_after(nominal)
        actual = _yearly_rule(nominal)
        target = moved.get(nominal.isoformat()) or moved.get(actual.isoformat()) or actual.isoformat()
        if nominal.isoformat() in cancelled or actual.isoformat() in cancelled or target in cancelled:
            continue
        if target > last:  # e.g. last draw was itself a postponed one
            return target
    raise RuntimeError(f"no draw found within a year after {last}; check data/schedule.json")


def draw_cutoff(iso: str) -> datetime:
    d = date.fromisoformat(iso)
    return datetime(d.year, d.month, d.day, DRAW_HOUR, 0, tzinfo=BANGKOK)


def fetch_new(draw_store: DrawStore) -> list[Draw]:
    """Fetch the latest official result, plus any scheduled dates missed since the last stored draw."""
    have = {d.date for d in draw_store.all()}
    moved_to = {date.fromisoformat(v) for v in load_schedule(draw_store.path.parent)["moved"].values()}
    found: list[Draw] = []
    with sources.client() as c:
        latest = sources.fetch_glo_latest(c)
        found.append(latest)
        stored = sorted(have)
        if stored:
            cursor = date.fromisoformat(stored[-1])
            while cursor < date.fromisoformat(latest.date) - timedelta(days=1):
                cursor += timedelta(days=1)
                if cursor.isoformat() in have or (cursor.day not in (1, 2, 16, 17, 30, 31) and cursor not in moved_to):
                    continue
                d = sources.fetch_glo(cursor, c)
                if d:
                    found.append(d)
                time.sleep(0.2)
    new = draw_store.upsert(found)
    log.info("latest official draw %s (%d new)", latest.date, new)
    return found


def evaluate_open(draws: list[Draw], guess_store: GuessStore) -> int:
    done = 0
    for g in guess_store.all():
        if g.get("evaluation"):
            continue
        after = [d for d in draws if d.date > g["based_on_draw"]]
        if not after:
            continue
        result = after[0]
        published = datetime.fromisoformat(g["published_at"])
        ev = {
            "result": result.to_dict(),
            "published_before_draw": published < draw_cutoff(result.date),
            "strategies": {name: score(pick, result) for name, pick in g["strategies"].items()},
            "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        guess_store.set_evaluation(g["based_on_draw"], result.date, ev)
        done += 1
        log.info("scored guess based on %s against %s", g["based_on_draw"], result.date)
    return done


def _hash(record: dict[str, Any]) -> str:
    core = {k: record[k] for k in ("based_on_draw", "target_draw_estimate", "published_at", "strategies")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def stats_for_explainer(draws: list[Draw]) -> dict[str, Any]:
    return {
        "last2_hot_cold_last60": analysis.hot_cold(draws, "last2", 60, top=5),
        "last2_most_overdue": analysis.gap_analysis(draws, "last2", top=5)["most_overdue"],
        "first_prize_digit_uniformity_p_values": [
            p["p_value"] for p in analysis.digit_frequency(draws)["positions"]
        ],
    }


def publish_next(draws: list[Draw], guess_store: GuessStore, with_explanation: bool = True) -> dict[str, Any] | None:
    """Create the guess for the draw after the latest result, once. Returns None if it already exists."""
    if not draws:
        raise RuntimeError("no draws stored; run backfill first")
    latest = draws[-1]
    if guess_store.find(latest.date):
        log.info("guess based on %s already published; nothing to do (Claude not called)", latest.date)
        return None
    record: dict[str, Any] = {
        "based_on_draw": latest.date,
        "target_draw_estimate": next_draw_estimate(latest.date),
        "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "headline_strategy": HEADLINE,
        "strategies": {name: strategies.generate(draws, name).to_dict() for name in strategies.STRATEGIES},
    }
    record["sha256"] = _hash(record)
    record["explanation"] = explain(record, stats_for_explainer(draws)) if with_explanation else None
    record["result_draw"] = None
    record["evaluation"] = None
    guess_store.append(record)
    log.info("published guess for %s (sha256 %s…)", record["target_draw_estimate"], record["sha256"][:12])
    return record


def publish_lucky(draws: list[Draw], data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, Any] | None:
    """Append the lucky-number set for the next draw once (append-only, like guesses)."""
    path = Path(data_dir) / "lucky.json"
    existing = json.loads(path.read_text()) if path.exists() else []
    if any(x["based_on_draw"] == draws[-1].date for x in existing):
        return None
    rec = lucky_numbers(draws)
    rec["target_draw_estimate"] = next_draw_estimate(draws[-1].date)
    rec["published_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    existing.append(rec)
    write_json(path, existing)
    log.info("published lucky numbers for %s", rec["target_draw_estimate"])
    return rec


def backtest(draws: list[Draw]) -> dict[str, Any]:
    """Walk-forward test: for each past draw, guess using only earlier draws, then score.

    These guesses were *not* published before the draws; they show how each
    strategy would have done. Live, pre-published guesses are in guesses.json.
    """
    out: dict[str, Any] = {"generated_from": draws[-1].date if draws else None, "strategies": {}}
    targets = list(range(BACKTEST_MIN_HISTORY, len(draws)))
    dates = [draws[i].date for i in targets]
    for name in strategies.STRATEGIES:
        scores = [score(strategies.generate(draws[:i], name), draws[i]) for i in targets]
        out["strategies"][name] = {
            "description": strategies.DESCRIPTIONS[name],
            "summary": summarize(scores),
            "cumulative": {"last2": cumulative(scores, dates, "last2")},
        }
    out["from"] = dates[0] if dates else None
    out["to"] = dates[-1] if dates else None
    out["tests"] = len(strategies.STRATEGIES) * 3  # last2, back3, front3 p-values
    return out


def live_summary(guesses: list[dict[str, Any]]) -> dict[str, Any]:
    evaluated = [g for g in guesses if g.get("evaluation") and g["evaluation"]["published_before_draw"]]
    out = {}
    for name in strategies.STRATEGIES:
        scores = [g["evaluation"]["strategies"][name] for g in evaluated if name in g["evaluation"]["strategies"]]
        dates = [g["result_draw"] for g in evaluated]
        out[name] = {"summary": summarize(scores), "cumulative": {t: cumulative(scores, dates, t) for t in ("last2", "back3")}}
    return {"draws": len(evaluated), "strategies": out}


SCORE_WINDOW_MONTHS = 3


def build_site(data_dir: Path = DEFAULT_DATA_DIR, site_data: Path = SITE_DATA) -> None:
    draws = DrawStore(data_dir).all()
    guesses = GuessStore(data_dir).all()
    site_data.mkdir(parents=True, exist_ok=True)
    write_json(site_data / "guesses.json", guesses)
    for name in ("backtest.json", "lucky.json"):
        if (Path(data_dir) / name).exists():
            shutil.copyfile(Path(data_dir) / name, site_data / name)
    lucky_path = Path(data_dir) / "lucky.json"
    published = json.loads(lucky_path.read_text()) if lucky_path.exists() else []
    prizes_path = Path(data_dir) / "prizes.json"
    all_prizes = json.loads(prizes_path.read_text()) if prizes_path.exists() else {}
    history = lucky_history(draws, published)
    for r in history["rounds"]:  # the near-1st prizes sit with the main result
        r["result"]["near1"] = (all_prizes.get(r["date"]) or {}).get("near1", [])
    write_json(site_data / "lucky_history.json", history)
    # Average score over the last SCORE_WINDOW_MONTHS of rounds (shown on the next-round page).
    lucky_score = None
    if history["rounds"]:
        last = date.fromisoformat(history["rounds"][-1]["date"])
        y, m = divmod(last.year * 12 + last.month - 1 - SCORE_WINDOW_MONTHS, 12)
        cutoff = date(y, m + 1, min(last.day, 28)).isoformat()
        year = [r for r in history["rounds"] if r["date"] > cutoff]
        lucky_score = {
            "mean": round(sum(r["points"]["total"] for r in year) / len(year), 1),
            "beats_mean": round(sum(r["beats"] for r in year) / len(year), 3),
            "beat_half": sum(r["beats"] > 0.5 for r in year),
            "rounds": len(year),
            "from": year[0]["date"],
            "to": year[-1]["date"],
            "months": SCORE_WINDOW_MONTHS,
        }
    # One file per draw for the ticket checker and "see all prizes": the main result
    # (1st, front/back 3, last 2) plus the full prize list where we have it.
    out = site_data / "prizes"
    out.mkdir(exist_ok=True)
    for d in draws:
        main = {"first": d.first, "front3": list(d.front3), "back3": list(d.back3), "last2": d.last2}
        write_json(out / f"{d.date}.json", {**main, **(all_prizes.get(d.date) or {})})
    write_json(site_data / "rounds.json", [d.date for d in reversed(draws)])
    write_json(
        site_data / "meta.json",
        {
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "draws": len(draws),
            "first_draw": draws[0].date if draws else None,
            "latest_draw": draws[-1].to_dict() if draws else None,
            # Recomputed on every build, so a postponement announced after a guess was
            # published still shows the right date (the hashed target_draw_estimate is left as published).
            "next_draw": next_draw_estimate(draws[-1].date, load_schedule(data_dir)) if draws else None,
            "recent_draws": [d.to_dict() for d in draws[-12:]][::-1],
            "sources": dict(Counter(d.source for d in draws)),
            "live": live_summary(guesses),
            "strategies": strategies.DESCRIPTIONS,
            "headline": HEADLINE,
            "lucky_score": lucky_score,
        },
    )
    log.info("site data written to %s", site_data)


def backfill(data_dir: Path = DEFAULT_DATA_DIR) -> None:
    store = DrawStore(data_dir)
    have = {d.date for d in store.all()}
    batch: list[Draw] = []
    with sources.client() as c:
        for iso in sources.archive_dates(c):
            if iso in have:
                continue
            d = sources.fetch_glo(date.fromisoformat(iso), c) or sources.fetch_archive(iso, c)
            batch.append(d)
            if len(batch) >= 25:
                store.upsert(batch)
                batch = []
            time.sleep(0.25)
    store.upsert(batch)


def fill_prizes(draws: list[Draw], data_dir: Path = DEFAULT_DATA_DIR, limit: int | None = None) -> int:
    """Fetch every lower prize (near-1st to 5th) for draws that don't have them yet."""
    path = Path(data_dir) / "prizes.json"
    have: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {}
    todo = [d.date for d in reversed(draws) if d.date not in have][:limit]
    done = 0
    with sources.client() as c:
        for i, iso in enumerate(todo, 1):
            try:
                have[iso] = sources.fetch_prizes(iso, c)
                done += 1
            except (sources.SourceError, httpx.HTTPError, KeyError, ValueError) as e:
                log.warning("prizes for %s: %s", iso, e)
            if i % 25 == 0:
                write_json_by_key(path, dict(sorted(have.items())))
            time.sleep(0.25)
    if done:
        write_json_by_key(path, dict(sorted(have.items())))
    log.info("prizes: %d fetched, %d stored", done, len(have))
    return done


def run(data_dir: Path = DEFAULT_DATA_DIR, with_explanation: bool = True) -> None:
    ds, gs = DrawStore(data_dir), GuessStore(data_dir)
    fetch_new(ds)
    draws = ds.all()
    evaluate_open(draws, gs)
    publish_next(draws, gs, with_explanation)
    publish_lucky(draws, data_dir)
    fill_prizes(draws, data_dir, limit=10)
    write_json(Path(data_dir) / "backtest.json", backtest(draws))
    build_site(data_dir)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="lotto-lab")
    p.add_argument("command", choices=["run", "backfill", "backtest", "build-site", "publish", "lucky", "prizes"])
    p.add_argument("--no-explain", action="store_true", help="publish without calling Claude")
    a = p.parse_args(argv)
    if a.command == "run":
        run(with_explanation=not a.no_explain)
    elif a.command == "backfill":
        backfill()
    elif a.command == "backtest":
        draws = DrawStore().all()
        write_json(DEFAULT_DATA_DIR / "backtest.json", backtest(draws))
    elif a.command == "publish":
        publish_next(DrawStore().all(), GuessStore(), with_explanation=not a.no_explain)
    elif a.command == "lucky":
        publish_lucky(DrawStore().all())
    elif a.command == "prizes":
        fill_prizes(DrawStore().all())
    else:
        build_site()


if __name__ == "__main__":
    main()
