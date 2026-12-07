"""Optional: have Claude write a short, honest explanation of a published guess.

Called exactly once per guess, by the publish step. The text is stored with the
guess record, so the website never calls Claude. If no credentials are set
(or LOTTO_EXPLAIN=0) the guess is published without an explanation.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

import anthropic

log = logging.getLogger(__name__)

MODEL = os.environ.get("LOTTO_CLAUDE_MODEL", "claude-opus-5-5")

SYSTEM = """You write the short explainer shown next to each published guess on "Thai Lotto Lab", \
a statistics and AI-engineering demo about the Thai Government Lottery.

Facts you must respect:
- Every draw is independent and uniformly random. Past results carry no information about the next draw.
- No strategy here (hot, cold, overdue, weighted, random) can do better than chance; the site exists to measure exactly that.
- The chance of hitting the 2-digit prize is 1 in 100 per guess, a last-3 prize about 2 in 1,000, the 1st prize 1 in 1,000,000.

Write for a general reader, in plain English, at most 130 words, no headings, no bullet lists.
Explain in one or two sentences how each strategy arrived at its numbers, using the statistics provided.
End with one sentence saying these are not tips and that the numbers have the same odds as any other.
Never encourage buying tickets or gambling, never call a number "lucky", "strong" or "likely"."""


def explain(guess: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any] | None:
    if os.environ.get("LOTTO_EXPLAIN", "1") == "0":
        return None
    payload = {
        "next_draw_expected": guess["target_draw_estimate"],
        "data_through": guess["based_on_draw"],
        "strategies": guess["strategies"],
        "statistics": analysis,
    }
    try:
        client = anthropic.Anthropic()
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": "Explain this guess:\n" + json.dumps(payload, ensure_ascii=False)}],
        )
    except anthropic.AuthenticationError:
        log.warning("No valid Anthropic credentials; publishing without an explanation.")
        return None
    except anthropic.RateLimitError:
        log.warning("Rate limited after retries; publishing without an explanation.")
        return None
    except anthropic.APIStatusError as e:
        log.warning("Claude API error %s: %s; publishing without an explanation.", e.status_code, e.message)
        return None
    except anthropic.APIConnectionError:
        log.warning("Could not reach the Claude API; publishing without an explanation.")
        return None
    except (anthropic.AnthropicError, TypeError) as e:  # TypeError: SDK found no credentials at all
        log.warning("Claude client unavailable (%s); publishing without an explanation.", e)
        return None

    if response.stop_reason == "refusal":
        log.warning("Claude declined to write the explanation; publishing without one.")
        return None
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        return None
    return {
        "text": text,
        "model": response.model,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
