#!/usr/bin/env python3
"""Non-bypassable CLI hook: Budget Guard."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.governance.hooks import check_budget  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Media Budget Guard Hook")
    parser.add_argument("--ledger", required=True, help="Path to cost_ledger.jsonl")
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--proposed-usd", type=float, required=True)
    parser.add_argument(
        "--max-episode-usd",
        type=float,
        default=float(os.getenv("MXWIN_MAX_EPISODE_USD", "5.0")),
    )
    parser.add_argument(
        "--max-monthly-usd",
        type=float,
        default=float(os.getenv("MXWIN_MAX_MONTHLY_USD", "150.0")),
    )
    parser.add_argument("--year-month", default=None)
    args = parser.parse_args()

    ok, msg = check_budget(
        cost_ledger_path=args.ledger,
        episode_id=args.episode_id,
        proposed_cost_usd=args.proposed_usd,
        max_episode_usd=args.max_episode_usd,
        max_monthly_usd=args.max_monthly_usd,
        year_month=args.year_month,
    )
    print(json.dumps({"hook": "budget_guard", "allowed": ok, "message": msg}))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
