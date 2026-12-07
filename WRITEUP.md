# Portfolio write-up: Thai Lotto Lab

Draft text for the "AI Projects" section of theerasan.github.io. Edit freely.

---

### Thai Lotto Lab: an MCP server that admits it can't predict the lottery

**Stack:** Python · MCP (official Python SDK) · Claude API · GitHub Actions · GitHub Pages · vanilla JS/SVG

In Thailand, lottery number tips are everywhere: "hot" numbers, "overdue" numbers, dream books. I built a system that takes those strategies seriously enough to test them in public. Before each draw it publishes a guess and timestamps it. After the draw it scores the guess against the exact rate you'd get by pure chance.

* **Data pipeline.** 476 draws since 2006, pulled from the Government Lottery Office's own (undocumented) results API. A community archive fills the pre-2010 gap. Every draw is validated, tagged with its source, and cross-checked (40/40 match). A scheduled job fetches each new draw.
* **MCP server.** Seven read-only tools (`get_draws`, `digit_frequency`, `hot_cold_numbers`, `gap_analysis`, `generate_guess`, `evaluate_guesses`, `get_published_guess`) let Claude Desktop or Claude Code answer questions such as "is 06 really hot?" from real data. Every result carries its chance baseline, so the model has the numbers it needs to give an honest answer.
* **Publish once, prove it.** Each guess is generated once per draw and committed to git with a SHA-256 hash. The commit is the proof that it existed before the draw. The website is static and never calls an API on page view.
* **LLM integration.** Claude writes a short plain-language explanation of each guess, once, under a system prompt that forbids "lucky" framing and requires the odds to be stated.
* **Honest evaluation.** A walk-forward backtest over 452 draws: exact Poisson-binomial p-values, a Bonferroni correction across 15 tests, and 95% chance bands. The result: every strategy lands inside the band (e.g. "hot" scored 5 two-digit hits against 4.5 expected). The interesting deliverable is the measurement, not a winning system.

**What it shows:** designing tools for an LLM so that it answers truthfully by default, building a reliable data pipeline on top of an unofficial source, and choosing an evaluation that can say "no effect".

Links: live site · source · (add after publishing)
