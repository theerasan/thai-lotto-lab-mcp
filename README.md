# Thai Lotto Lab (MCP)

An MCP server and a small public website built around the Thai Government Lottery. Before every draw it publishes a guess from five strategies. After the draw it scores each guess and compares the score with what **pure chance** predicts.

> **This is not a prediction system.** Thai lottery draws are independent and uniformly random. No strategy, including every one in this repo, can do better than chance. The project exists to show data engineering, MCP tool design, LLM integration and, above all, an honest evaluation that measures a "prediction" against its random baseline. Please don't use it to gamble.

## What it does

| Part | What | Where |
|---|---|---|
| Data | 476 draws, 30 Dec 2006 → today: 1st prize, front 3, back 3, last 2 | `data/draws.json` |
| MCP server | 7 read-only tools for Claude Desktop / Claude Code | `lotto_lab/server.py` |
| Strategies | `random`, `hot`, `cold`, `overdue`, `weighted`: deterministic, seeded, use only past draws | `lotto_lab/strategies.py` |
| Evaluation | per-tier hit rates, exact chance rates, exact Poisson-binomial p-values, 95% chance bands | `lotto_lab/evaluate.py` |
| Job | fetch result → score open guess → publish next guess once → rebuild site data | `lotto_lab/pipeline.py`, `.github/workflows/update.yml` |
| Claude | optional one-time, plain-language explanation of each guess | `lotto_lab/explain.py` |
| Website | next guess with timestamp + SHA-256, live record, full-history backtest, charts | `site/` (static, GitHub Pages) |

## Architecture

```
                 GLO results API (official)        vicha-w/thai-lotto-archive (pre-2010 + gaps)
                              \                      /
  GitHub Actions cron  ──►  pipeline.run ──────────────────────────────────────────┐
  (16:30 & 19:30 BKK)        1. fetch new draw → data/draws.json                    │
                             2. score the open guess against it                     │
                             3. publish next guess ONCE → data/guesses.json         │  git commit
                                  └─ Claude API (optional, once per guess)          │  = public timestamp
                             4. walk-forward backtest → data/backtest.json          │
                             5. build site/data/*.json ──► GitHub Pages (static) ◄──┘
                                                               │
  Claude Desktop / Claude Code ◄── stdio ── MCP server (reads data/ locally; no network, no key)
```

**Why JSON in git and not a database (Supabase etc.)?** Each guess is generated once, by the scheduled job, and committed. The commit shows that the guess existed before the draw, and nobody, including the author, can quietly edit it afterwards. The website is static and only reads the stored record, so a page view never calls Claude and never generates anything. The free tiers of GitHub Actions and Pages cover the whole thing. `lotto_lab/store.py` is the only module that touches storage, so swapping in Supabase/Postgres means rewriting that one class (`GuessStore` is append-only by design).

**Idempotency.** A guess is keyed by the last draw it was based on. Running the job again, by hand or on the cron's second daily run, logs `already published; nothing to do (Claude not called)`. `GuessStore.append` refuses to overwrite, and an evaluation is attached once and never changed.

**Proof of "before the draw".** Every guess stores `published_at` (UTC), a SHA-256 of its contents and, through git, the commit that added it. A guess only counts in the live record if it was published before 14:00 Bangkok time on draw day (draws start around 14:30).

## Data source and how reliable it is

* **Primary: the Government Lottery Office (GLO) itself.** The JSON endpoints behind https://www.glo.or.th (`/api/checking/getLotteryResult`, `/api/lottery/getLatestLottery`) return the official result for a date. They are undocumented: GLO does not publish them as an API, they could change or start rate-limiting without notice, and they have no records before roughly 2010. Every parsed draw is validated (6/3/2 digits, ISO date) before it is stored.
* **Fallback: [vicha-w/thai-lotto-archive](https://github.com/vicha-w/thai-lotto-archive)**, a community archive scraped from Sanook News since 2006, which also gives the list of past draw dates (draws are not always on the 1st/16th: 2 May, 17 Jan, 30 Dec, plus COVID-era changes in 2020). It is used only when GLO has no record: 76 draws in 2006–2010, plus 2020-05-16 and 2026-01-16. Each draw stores `source: "glo" | "archive"`. The archive has no license file, so it is used as a source of facts (results) and is credited.
* **Cross-check:** 40 random GLO draws were compared with the archive: 0 mismatches.
* **Format change:** before August 2015 there was no front-3 prize, and four "last 3 digits" numbers were drawn. Those are stored as `back3` with 4 values, and the chance rate is computed per draw (4/1000 instead of 2/1000).

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q                        # 13 tests
.venv/bin/python scripts/smoke_mcp.py                # starts the MCP server over stdio and calls every tool
.venv/bin/python -m lotto_lab.pipeline run --no-explain   # fetch, score, publish, build site/data
python3 -m http.server -d site 8000                  # open http://localhost:8000
```

`data/draws.json` is already filled. `python -m lotto_lab.pipeline backfill` rebuilds it (≈ 3 minutes, rate-limited).

## MCP tools

| Tool | Answers |
|---|---|
| `get_draws(limit, since, until)` | Results, newest first |
| `digit_frequency(last_n)` | Digit counts per position of the 1st prize + chi-square test vs uniform |
| `hot_cold_numbers(field, last_n, top)` | Most/least frequent last2 / back3 / front3, with the expected count per number |
| `gap_analysis(field, number, top)` | Draws since each number last appeared; the most "overdue" |
| `generate_guess(strategy, before)` | A deterministic guess, optionally "as of" a past date |
| `evaluate_guesses(mode, strategy, since)` | Hit rates vs chance with p-values, for published guesses or a walk-forward backtest |
| `get_published_guess(based_on_draw)` | The stored guess, its hash, and its score once the draw happened |

All tools are annotated read-only. Every result carries the chance baseline and a disclaimer, and the server's `instructions` tell the model to state the baseline and never call a number lucky or due.

### Hosted server (no install)

A public, read-only instance runs on Google Cloud Run:

```
https://thai-lotto-lab-mcp-993354460027.asia-southeast1.run.app/mcp
```

* **claude.ai / Claude desktop app:** Settings → Connectors → Add custom connector → paste the URL above.
* **Claude Code:** `claude mcp add --transport http thai-lotto-lab https://thai-lotto-lab-mcp-993354460027.asia-southeast1.run.app/mcp`

The hosted server reads `data/*.json` from this repo's `main` branch and refreshes it every 15 minutes, so each new result and guess the scheduled job commits shows up without a redeploy. It runs stateless with JSON responses, scales to zero, and is capped at 3 instances. To deploy your own: `gcloud run deploy --source . --allow-unauthenticated`. The `Dockerfile` points `LOTTO_DATA_URL` at the repo, and the server switches to streamable HTTP when `PORT` is set. Locally: `python -m lotto_lab.server --http`.

### Use with Claude Code (local)

The repo ships a project-scoped `.mcp.json`. Open Claude Code in this folder, approve the `thai-lotto-lab` server, and ask away. Or register it yourself:

```bash
claude mcp add thai-lotto-lab -- "$PWD/.venv/bin/python" -m lotto_lab.server
```

### Use with Claude Desktop (local)

Add to `claude_desktop_config.json` (Settings → Developer → Edit Config), then restart Claude Desktop:

```json
{
  "mcpServers": {
    "thai-lotto-lab": {
      "command": "/absolute/path/to/thai-lotto-lab-mcp/.venv/bin/python",
      "args": ["-m", "lotto_lab.server"],
      "cwd": "/absolute/path/to/thai-lotto-lab-mcp"
    }
  }
}
```

### Example use case

> **You:** My aunt says 06 is "hot" this year so she'll buy it for the 16th. Is she onto something?

Claude calls `hot_cold_numbers(field="last2", last_n=60)`, `gap_analysis(field="last2")` and `evaluate_guesses(mode="backtest", strategy="hot")`. Real tool output on data up to 1 Dec 2026:

* `06` came up 4 times as the 2-digit prize in the last 60 draws, against an expected 0.6 per number. With 100 numbers and 60 draws, pure chance gives some number 3+ hits about 90% of the time and 4+ hits about 29% of the time (Poisson approximation).
* `13` has **never** been the 2-digit prize in 476 draws. That sounds remarkable, but the chance that at least one of 100 numbers is still unseen after 476 draws is about 57%.
* Backtest over 452 draws: the `hot` strategy hit the 2-digit prize 5 times against 4.5 expected (p = 0.81). `cold` hit 7, `weighted` 3. All five strategies sit inside the 95% chance band.

So a well-grounded answer is: 06 has the same 1-in-100 chance as every other number on the 16th, and the data shows this directly.

## Running the hosted version

1. Push to a public GitHub repo and enable **Settings → Pages → Source: GitHub Actions**.
2. Optional: add an `ANTHROPIC_API_KEY` repository secret for Claude's one-time explanations (model `claude-opus-5-5`, low effort, ≈ one short call per draw, so ~24 calls a year). Without it, guesses are published without an explanation.
3. The workflow runs daily at 16:30 and 19:30 Bangkok time (and on demand). Re-runs are harmless.

## Statistics, briefly

* For tier *t*, a random guess hits with known probability *p* (last2 = 1/100; back3/front3 = k/1000 where k is the number of distinct prize numbers that draw; 1st prize = 10⁻⁶). The expected number of hits over *n* draws is Σp, and the distribution is Poisson-binomial. p-values are exact and two-sided.
* Digit matches on the 1st prize follow Binomial(6, 0.1): mean 0.6 per draw.
* 5 strategies × 3 tiers = 15 tests, so the site reports the smallest p-value against a Bonferroni threshold of 0.05/15.
* The backtest is walk-forward: the guess for draw *i* only sees draws before *i*, and is seeded from the date of draw *i − 1*. It was not published in advance, so the site keeps it separate from the live record.

## Not affiliated

Not affiliated with the Government Lottery Office of Thailand. Lottery participation is restricted to adults.
