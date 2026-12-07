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
    assert pipeline.next_draw_estimate("2026-12-01") == "2026-12-16"
    assert pipeline.next_draw_estimate("2026-12-16") == "2027-01-01"
    assert pipeline.next_draw_estimate("2026-05-02") == "2026-05-16"
