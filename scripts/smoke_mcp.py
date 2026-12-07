"""End-to-end check: list and call every tool.

    .venv/bin/python scripts/smoke_mcp.py                       # spawn the server over stdio, like Claude Desktop
    .venv/bin/python scripts/smoke_mcp.py https://<host>/mcp    # call a hosted server over streamable HTTP
"""

import asyncio
import json
import sys
from pathlib import Path

from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent

CALLS = [
    ("get_draws", {"limit": 2}),
    ("digit_frequency", {"last_n": 100}),
    ("hot_cold_numbers", {"field": "last2", "last_n": 60, "top": 3}),
    ("gap_analysis", {"field": "last2", "number": "07", "top": 3}),
    ("generate_guess", {"strategy": "overdue"}),
    ("generate_guess", {"strategy": "hot", "before": "2026-12-01"}),
    ("evaluate_guesses", {"mode": "backtest", "strategy": "hot", "since": "2024-01-01"}),
    ("evaluate_guesses", {"mode": "published"}),
    ("get_published_guess", {}),
    ("lucky_numbers", {}),
]


async def main() -> int:
    target = sys.argv[1] if len(sys.argv) > 1 else StdioServerParameters(
        command=sys.executable, args=["-m", "lotto_lab.server"], cwd=str(ROOT)
    )
    async with Client(target) as client:
        tools = await client.list_tools()
        print("tools:", ", ".join(t.name for t in tools.tools))
        failures = 0
        for name, args in CALLS:
            res = await client.call_tool(name, args)
            text = res.content[0].text if res.content else ""
            status = "ERROR" if res.is_error else "ok"
            failures += res.is_error
            preview = json.dumps(res.structured_content)[:160] if res.structured_content else text[:160]
            print(f"[{status}] {name}({args}) -> {preview}")
        return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
