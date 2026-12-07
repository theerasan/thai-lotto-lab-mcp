"""MCP server for Thai Lotto Lab.

Run over stdio (Claude Desktop / Claude Code):

    python -m lotto_lab.server

Every tool is read-only and works from the local data/ directory, so the server
needs no network or API key. Tool results carry the chance baseline next to
every statistic, so the model calling them has what it needs to answer honestly.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from . import analysis, strategies
from .lucky import lucky_numbers as build_lucky
from .evaluate import score, summarize
from .models import Draw
from .pipeline import backtest as run_backtest
from .pipeline import next_draw_estimate
from .store import DrawStore, GuessStore, read_data_file

DISCLAIMER = (
    "Thai Government Lottery draws are independent and uniformly random. Past results do not change the "
    "odds of any number in a future draw, and no strategy can beat chance. Treat every statistic as a "
    "description of the past, not a prediction."
)

mcp = MCPServer(
    name="thai-lotto-lab",
    title="Thai Lotto Lab",
    version="0.1.0",
    instructions=(
        "Tools for exploring Thai Government Lottery results since 2006 (official GLO data). "
        + DISCLAIMER
        + " When you report a guess or a statistic to the user, always state the chance baseline next to it, "
        "and never describe numbers as lucky, due or likely. Do not encourage gambling."
    ),
)

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

FieldName = Literal["last2", "back3", "front3"]
StrategyName = Literal["random", "hot", "cold", "overdue", "weighted"]


def _draws() -> list[Draw]:
    draws = DrawStore().all()
    if not draws:
        raise RuntimeError("No draws stored yet. Run `python -m lotto_lab.pipeline backfill` first.")
    return draws


def _before(draws: list[Draw], before: str | None) -> list[Draw]:
    return [d for d in draws if d.date < before] if before else draws


@mcp.tool(annotations=READ_ONLY)
def get_draws(
    limit: Annotated[int, Field(ge=1, le=500, description="How many draws to return, newest first.")] = 10,
    since: Annotated[str | None, Field(description="Only draws on or after this ISO date (YYYY-MM-DD).")] = None,
    until: Annotated[str | None, Field(description="Only draws on or before this ISO date.")] = None,
) -> dict[str, Any]:
    """List Thai Government Lottery results (1st prize, front 3, back 3, last 2), newest first.

    Draws happen on the 1st and 16th of each month (a few move, e.g. to 2 May or 17 Jan).
    Draws before August 2015 have no front-3 prize and four back-3 numbers.
    """
    draws = _draws()
    rows = [d for d in draws if (not since or d.date >= since) and (not until or d.date <= until)]
    return {
        "total_stored": len(draws),
        "first_stored": draws[0].date,
        "latest_stored": draws[-1].date,
        "draws": [d.to_dict() for d in rows[::-1][:limit]],
    }


@mcp.tool(annotations=READ_ONLY)
def digit_frequency(
    last_n: Annotated[int | None, Field(ge=10, description="Only the most recent N draws; omit for all.")] = None,
) -> dict[str, Any]:
    """Count of each digit 0-9 in each position of the 1st prize, with a chi-square test against uniform.

    A p_value above 0.05 means the counts are consistent with a fair, uniform draw.
    """
    out = analysis.digit_frequency(_draws(), last_n)
    out["note"] = DISCLAIMER
    return out


@mcp.tool(annotations=READ_ONLY)
def hot_cold_numbers(
    field: Annotated[FieldName, Field(description="Which prize: last2 (00-99), back3 or front3 (000-999).")] = "last2",
    last_n: Annotated[int, Field(ge=10, le=1000, description="Window of recent draws to count over.")] = 60,
    top: Annotated[int, Field(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    """Most ('hot') and least ('cold') frequent numbers for a prize over recent draws.

    Compare each count with expected_count_per_number: deviations of this size are what randomness produces.
    """
    out = analysis.hot_cold(_draws(), field, last_n, top)
    out["note"] = DISCLAIMER
    return out


@mcp.tool(annotations=READ_ONLY)
def gap_analysis(
    field: Annotated[FieldName, Field(description="Which prize to analyse.")] = "last2",
    number: Annotated[str | None, Field(description="Optional number to look up, e.g. '07' or '415'.")] = None,
    top: Annotated[int, Field(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    """Draws since each number last appeared, and the most 'overdue' numbers.

    A long gap does not make a number more likely next time (the gambler's fallacy).
    """
    out = analysis.gap_analysis(_draws(), field, number, top)
    out["note"] = DISCLAIMER
    return out


@mcp.tool(annotations=READ_ONLY)
def generate_guess(
    strategy: Annotated[StrategyName, Field(description="random | hot | cold | overdue | weighted")] = "hot",
    before: Annotated[
        str | None,
        Field(description="Guess as if standing before this ISO date (uses only earlier draws). Omit for the next draw."),
    ] = None,
) -> dict[str, Any]:
    """Generate a deterministic guess (1st prize, front 3, back 3, last 2) with the given strategy.

    Same inputs always give the same numbers. This is a demo of the method, not a tip:
    every strategy has exactly the chance odds.
    """
    history = _before(_draws(), before)
    pick = strategies.generate(history, strategy)
    return {
        "strategy": strategy,
        "how_it_works": strategies.DESCRIPTIONS[strategy],
        "based_on_draws_through": history[-1].date,
        "for_draw": before or next_draw_estimate(history[-1].date),
        "guess": pick.to_dict(),
        "chance_of_hitting": {"last2": "1 in 100", "back3": "about 2 in 1,000", "front3": "about 2 in 1,000", "first": "1 in 1,000,000"},
        "note": DISCLAIMER,
    }


@mcp.tool(annotations=READ_ONLY)
def evaluate_guesses(
    mode: Annotated[
        Literal["published", "backtest"],
        Field(description="published: live guesses made before each draw. backtest: walk-forward over history."),
    ] = "published",
    strategy: Annotated[StrategyName | None, Field(description="Limit to one strategy; omit for all.")] = None,
    since: Annotated[str | None, Field(description="Backtest only: only score draws on or after this ISO date.")] = None,
) -> dict[str, Any]:
    """Hit rates per prize tier versus the rate pure chance predicts, with exact p-values.

    p_value is the two-sided probability of a result at least this far from chance if guesses were random.
    With many strategies and tiers, a few p-values under 0.05 are expected by chance alone.
    """
    names = [strategy] if strategy else list(strategies.STRATEGIES)
    if mode == "published":
        guesses = [g for g in GuessStore().all() if g.get("evaluation")]
        out = {}
        for n in names:
            scores = [g["evaluation"]["strategies"][n] for g in guesses if g["evaluation"]["published_before_draw"]]
            out[n] = summarize(scores)
        return {"mode": mode, "evaluated_guesses": len(guesses), "strategies": out, "note": DISCLAIMER}
    draws = _draws()
    if since:
        bt_targets = [i for i, d in enumerate(draws) if d.date >= since and i >= 1]
        out = {
            n: summarize([score(strategies.generate(draws[:i], n), draws[i]) for i in bt_targets]) for n in names
        }
        return {"mode": mode, "from": since, "strategies": out, "note": DISCLAIMER}
    bt = read_data_file("backtest.json")
    if not bt or bt.get("generated_from") != draws[-1].date:
        bt = run_backtest(draws)
    return {
        "mode": mode,
        "from": bt["from"],
        "to": bt["to"],
        "strategies": {n: bt["strategies"][n]["summary"] for n in names},
        "note": DISCLAIMER,
    }


@mcp.tool(annotations=READ_ONLY)
def lucky_numbers(
    before: Annotated[
        str | None,
        Field(description="Build the set as if standing before this ISO date. Omit for the next draw."),
    ] = None,
) -> dict[str, Any]:
    """The site's 'lucky number' showcase: five 1st-prize digits, five 3-digit and five 2-digit numbers
    seen most often in the last 60 draws, with the counts behind each.

    This is the Hot strategy presented as a set. It is for fun: these numbers have exactly the same
    odds as any others (five 2-digit numbers match the 2-digit prize 5 times in 100).
    """
    history = _before(_draws(), before)
    out = build_lucky(history)
    out["for_draw"] = before or next_draw_estimate(history[-1].date)
    out["note"] = DISCLAIMER
    return out


@mcp.tool(annotations=READ_ONLY)
def get_published_guess(
    based_on_draw: Annotated[str | None, Field(description="ISO date of the draw the guess was based on; omit for the latest.")] = None,
) -> dict[str, Any]:
    """The guess the scheduled job published (with timestamp and SHA-256), and its score once the draw happened."""
    guesses = GuessStore().all()
    if not guesses:
        return {"guess": None, "message": "No guess published yet."}
    g = next((x for x in guesses if x["based_on_draw"] == based_on_draw), None) if based_on_draw else guesses[-1]
    return {"guess": g, "note": DISCLAIMER}


@mcp.resource("lotto://disclaimer", name="disclaimer", mime_type="text/plain")
def disclaimer() -> str:
    """Why nothing here can predict the lottery."""
    return DISCLAIMER


def main() -> None:
    """stdio by default; streamable HTTP when PORT is set (Cloud Run) or --http is passed."""
    import argparse
    import os

    p = argparse.ArgumentParser(prog="thai-lotto-lab-mcp")
    p.add_argument("--http", action="store_true", help="serve MCP over streamable HTTP at /mcp")
    p.add_argument("--host", default=os.environ.get("HOST"))
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    a = p.parse_args()
    if a.http or "PORT" in os.environ:
        mcp.run(
            "streamable-http",
            host=a.host or ("0.0.0.0" if "PORT" in os.environ else "127.0.0.1"),
            port=a.port,
            stateless_http=True,
            json_response=True,
        )
    else:
        mcp.run()


if __name__ == "__main__":
    main()
