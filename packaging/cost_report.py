"""Print a reproducible cost report from Forgehand's cost_last.json.

Usage:
    python packaging/cost_report.py path/to/cost_last.json
    python packaging/cost_report.py path/to/cost_last.json --prompt-price 1 --completion-price 2
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    ap.add_argument("--prompt-price", type=float, default=1.0,
                    help="yuan per 1M prompt tokens")
    ap.add_argument("--completion-price", type=float, default=2.0,
                    help="yuan per 1M completion tokens")
    ap.add_argument("--cached-ratio", type=float, default=0.1,
                    help="cached prompt price as a fraction of prompt price")
    args = ap.parse_args()

    data = json.loads(args.path.read_text(encoding="utf-8"))
    prompt = int(data.get("prompt_tokens", 0))
    completion = int(data.get("completion_tokens", 0))
    cached = int(data.get("cached_tokens", 0))
    total = int(data.get("total_tokens", prompt + completion))
    calls = int(data.get("calls", 0))
    noncached = max(prompt - cached, 0)
    prompt_cost = (noncached * args.prompt_price
                   + cached * args.prompt_price * args.cached_ratio) / 1_000_000
    completion_cost = completion * args.completion_price / 1_000_000
    cost = prompt_cost + completion_cost
    per_million = cost / total * 1_000_000 if total else 0.0
    hit = cached / prompt if prompt else 0.0

    print(f"file: {args.path}")
    print(f"calls: {calls}")
    print(f"prompt_tokens: {prompt:,}")
    print(f"completion_tokens: {completion:,}")
    print(f"cached_tokens: {cached:,}")
    print(f"total_tokens: {total:,}")
    print(f"cache_hit: {hit:.2%}")
    print(f"prompt_cost_yuan: {prompt_cost:.6f}")
    print(f"completion_cost_yuan: {completion_cost:.6f}")
    print(f"cost_yuan: {cost:.6f}")
    print(f"per_million_total_yuan: {per_million:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
