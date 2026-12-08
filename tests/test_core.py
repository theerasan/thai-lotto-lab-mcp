import json
import random
from pathlib import Path

import pytest

from lotto_lab import evaluate, pipeline, sources, strategies
from lotto_lab.models import Draw
from lotto_lab.store import DrawStore, GuessStore


def fake_history(n=80, seed=1):
    rng = random.Random(seed)
    out = []
    y, m, d = 2020, 1, 1
    for _ in range(n):
        out.append(
            Draw(
                date=f"{y:04d}-{m:02d}-{d:02d}",
                first=f"{rng.randrange(10**6):06d}",
                last2=f"{rng.randrange(100):02d}",
                back3=(f"{rng.randrange(1000):03d}", f"{rng.randrange(1000):03d}"),
                front3=(f"{rng.randrange(1000):03d}", f"{rng.randrange(1000):03d}"),
            )
        )
        if d == 1:
            d = 16
        else:
            d, m = 1, m + 1
            if m == 13:
                m, y = 1, y + 1
    return out


def test_parse_archive_old_and_new_formats():
    old = "url\nFIRST 364222\nTHREE 229 619 756 996\nTWO 97\n"
    d = sources.parse_archive("2010-03-16", old)
    assert d.back3 == ("229", "619", "756", "996") and d.front3 == ()
    new = "url\nFIRST 645654\nTHREE_FIRST 938 101\nTHREE_LAST 106 782\nTWO 06\n"
    d = sources.parse_archive("2026-11-16", new)
    assert d.front3 == ("938", "101") and d.back3 == ("106", "782") and d.last2 == "06"


def test_validate_rejects_bad_draw():
    with pytest.raises(sources.SourceError):
        sources.validate(Draw(date="2026-01-01", first="12345", last2="01", back3=("123",)))


@pytest.mark.parametrize("name", strategies.STRATEGIES)
def test_strategies_deterministic_and_well_formed(name):
    h = fake_history()
    a, b = strategies.generate(h, name), strategies.generate(h, name)
    assert a.to_dict() == b.to_dict()
    assert len(a.first) == 6 and len(a.last2) == 2 and len(a.back3) == 3 and len(a.front3) == 3


def test_score_and_baseline():
    d = Draw(date="2026-12-01", first="272375", last2="83", back3=("417", "792"), front3=("276", "866"))
    s = evaluate.score({"first": "272000", "last2": "83", "back3": "792", "front3": "111"}, d)
    assert s["last2"]["hit"] and s["back3"]["hit"] and not s["front3"]["hit"]
    assert s["back3"]["p"] == pytest.approx(0.002)
    assert s["digits"]["matches"] == 3


def test_random_guessing_stays_near_chance():
    """A long run of random guesses should sit inside the chance band: sanity check of the maths."""
    h = fake_history(600, seed=7)
    scores = [evaluate.score(strategies.generate(h[:i], "random"), h[i]) for i in range(24, len(h))]
    s = evaluate.summarize(scores)
    assert s["last2"]["p_value"] > 0.001
    assert abs(s["digits"]["mean_matches"] - 0.6) < 0.1


def test_p_value_extremes():
    ps = [0.01] * 100
    assert evaluate.two_sided_p(1, ps) == pytest.approx(1.0)
    assert evaluate.two_sided_p(8, ps) < 0.001


def test_publish_is_idempotent_and_never_calls_claude_twice(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "explain", lambda rec, stats: calls.append(1) or {"text": "x", "model": "m", "generated_at": "t"})
    ds, gs = DrawStore(tmp_path), GuessStore(tmp_path)
    h = fake_history()
    ds.upsert(h[:-1])
    first = pipeline.publish_next(ds.all(), gs)
    assert first and len(calls) == 1
    assert pipeline.publish_next(ds.all(), gs) is None  # second run: no new guess, no Claude call
    assert len(calls) == 1
    # result arrives -> guess scored, then exactly one new guess
    ds.upsert(h[-1:])
    first["published_at"] = "2000-01-01T00:00:00+00:00"
    data = gs.all()
    data[0]["published_at"] = first["published_at"]
    (tmp_path / "guesses.json").write_text(json.dumps(data))
    assert pipeline.evaluate_open(ds.all(), gs) == 1
    assert gs.all()[0]["evaluation"]["published_before_draw"] is True
    assert pipeline.publish_next(ds.all(), gs) is not None
    assert len(calls) == 2 and len(gs.all()) == 2


def test_guess_store_refuses_overwrite(tmp_path):
    gs = GuessStore(tmp_path)
    gs.append({"based_on_draw": "2026-12-01"})
    with pytest.raises(ValueError):
        gs.append({"based_on_draw": "2026-12-01"})


def test_next_draw_estimate():
    none = {"moved": {}, "cancelled": set()}
    assert pipeline.next_draw_estimate("2026-11-16", none) == "2026-12-01"
    assert pipeline.next_draw_estimate("2026-12-01", none) == "2026-12-16"
    assert pipeline.next_draw_estimate("2026-12-16", none) == "2027-01-02"  # New Year rule
    assert pipeline.next_draw_estimate("2027-01-02", none) == "2027-01-17"  # Teachers' Day rule
    assert pipeline.next_draw_estimate("2026-05-02", none) == "2026-05-16"


def test_next_draw_estimate_postponed_and_cancelled():
    s = {"moved": {"2026-12-16": "2026-12-17"}, "cancelled": set()}
    assert pipeline.next_draw_estimate("2026-12-01", s) == "2026-12-17"
    assert pipeline.next_draw_estimate("2026-12-17", s) == "2027-01-02"
    s = {"moved": {}, "cancelled": {"2020-04-01", "2020-04-16"}}  # COVID-style skipped rounds
    assert pipeline.next_draw_estimate("2020-03-16", s) == "2020-05-01"


def test_schedule_file_matches_announced_changes():
    s = pipeline.load_schedule()
    assert pipeline.next_draw_estimate("2026-12-01", s) == "2026-12-17"


def test_lucky_numbers_are_deterministic_and_counted():
    from lotto_lab.lucky import lucky_numbers

    h = fake_history(80, seed=3)
    a, b = lucky_numbers(h), lucky_numbers(h)
    assert a == b
    assert len(a["digits"]) == len(a["three"]) == len(a["two"]) == 5
    counts = [x["count"] for x in a["two"]]
    assert counts == sorted(counts, reverse=True)
    assert len({x["number"] for x in a["two"]}) == 5


def test_lucky_history_scores_exact_and_any_order():
    from lotto_lab.lucky import lucky_history, score_lucky

    draws = [
        Draw(date=f"2020-{m:02d}-{d:02d}", first=f"{(m * 31 + d) * 7919 % 1000000:06d}",
             last2=f"{(m * 7 + d) % 100:02d}", back3=(f"{(m * 13 + d) % 1000:03d}", f"{(m * 17 + d * 3) % 1000:03d}"),
             front3=(), source="test")
        for m in range(1, 13) for d in (1, 16)
    ] * 3
    draws = [Draw(**{**x.to_dict(), "date": f"{2000 + i // 24}-{(i // 2) % 12 + 1:02d}-{1 if i % 2 == 0 else 16:02d}",
                     "front3": tuple(x.front3), "back3": tuple(x.back3)}) for i, x in enumerate(draws)]
    rec = {"two": [{"number": "06"}, {"number": "48"}], "three": [{"number": "123"}, {"number": "555"}], "digits": [{"digit": "1"}]}
    target = Draw(date="2030-01-01", first="111222", last2="60", back3=("312", "999"), front3=("555", "000"), source="test")
    s = score_lucky(rec, target)
    assert s["two_marks"] == {"06": "any"} and s["two_any"] and not s["two_exact"]
    assert s["three_marks"] == {"123": "any", "555": "exact"} and s["three_exact"]
    assert s["digit_hits"] == [True, True, True, False, False, False]
    assert s["chance"]["two_exact"] == 0.02 and s["chance"]["two_any"] == 0.04

    h = lucky_history(draws)
    assert h["draws"] == len(draws) - 60
    assert all(r["date"] > r["based_on_draw"] for r in h["rounds"])
    assert h == lucky_history(draws)  # deterministic


def test_prizes_are_checked_and_written_one_draw_per_line(tmp_path):
    from lotto_lab.store import write_json_by_key

    good = {"near1": ["272376", "272374"], "second": ["000001"], "third": ["000002"], "fourth": ["000003"], "fifth": ["000004"]}
    out = sources._check_prizes("2026-12-01", dict(good))
    assert out["near1"] == ["272374", "272376"]
    with pytest.raises(sources.SourceError):
        sources._check_prizes("2026-12-01", {**good, "fifth": ["12345"]})
    with pytest.raises(sources.SourceError):
        sources._check_prizes("2026-12-01", {k: v for k, v in good.items() if k != "third"})

    data = {"2026-11-16": {"near1": ["1"], "source": "glo"}, "2026-12-01": {"near1": ["2"], "price": None}}
    path = tmp_path / "prizes.json"
    write_json_by_key(path, data)
    assert json.loads(path.read_text()) == data
    assert len(path.read_text().splitlines()) == 4


def test_round_points_and_random_comparison():
    from lotto_lab.lucky import beats_random, points

    d = Draw(date="2026-11-16", first="645654", last2="06", back3=("106", "782"), front3=("101", "938"), source="test")
    p = points({"6", "7", "0", "8", "2"}, ["602", "408", "171", "041", "740"], ["48", "06", "85", "64", "77"], d)
    assert p == {"digits": 10, "two": 40, "three": 0, "total": 50}
    assert points(set(), ["601"], ["60"], d) == {"digits": 0, "two": 20, "three": 15, "total": 35}  # reversed + tod
    assert points(set("0123456789"), ["938"], ["06"], d)["total"] == 100
    b = beats_random(50, d)
    assert 0.9 < b <= 1 and b == beats_random(50, d)  # high score beats most random tickets; deterministic
    assert beats_random(0, d) < 0.2
