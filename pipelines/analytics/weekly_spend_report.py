#!/usr/bin/env python3
"""Weekly Spend & Cloud-Burst vs. Mac-mini Cost Report generator from cost_ledger.jsonl."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def build_weekly_spend_report(
    ledger_paths: list[str | Path],
    monthly_cap_usd: float = 50.0,
    episode_cap_usd: float = 2.0,
    window_days: int = 7,
    now: datetime | None = None,
) -> dict[str, Any]:
    ref_now = now or datetime.now(timezone.utc)
    cutoff = ref_now - timedelta(days=window_days)

    by_provider: dict[str, float] = defaultdict(float)
    by_episode: dict[str, float] = defaultdict(float)
    by_worker: dict[str, float] = defaultdict(float)
    by_stage: dict[str, float] = defaultdict(float)
    total_usd = 0.0
    call_count = 0

    for lp in ledger_paths:
        path = Path(lp)
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                ts_raw = str(row.get("ts", "")).replace("Z", "+00:00")
                try:
                    ts = datetime.fromisoformat(ts_raw)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if ts < cutoff:
                    continue

                cost = float(row.get("cost_usd", 0.0))
                total_usd += cost
                call_count += 1
                by_provider[str(row.get("provider", "unknown"))] += cost
                by_episode[str(row.get("episode_id", "unknown"))] += cost
                by_worker[str(row.get("worker", "unknown"))] += cost
                by_stage[str(row.get("stage", "unknown"))] += cost

    total_usd = round(total_usd, 6)
    projected_30d = round((total_usd / max(1, window_days)) * 30.0, 2)
    cap_pct = round((projected_30d / max(0.01, monthly_cap_usd)) * 100.0, 1)
    episode_count = len(by_episode)
    avg_per_episode = round(total_usd / episode_count, 4) if episode_count else 0.0
    over_cap_episodes = [ep for ep, usd in by_episode.items() if usd > episode_cap_usd]

    return {
        "generated_at": ref_now.isoformat(),
        "window_days": window_days,
        "total_calls": call_count,
        "total_spend_usd": total_usd,
        "episodes_counted": episode_count,
        "avg_spend_per_episode_usd": avg_per_episode,
        "projected_30d_spend_usd": projected_30d,
        "monthly_cap_usd": monthly_cap_usd,
        "projected_cap_utilization_pct": cap_pct,
        "over_episode_cap_alerts": over_cap_episodes,
        "spend_by_worker": {k: round(v, 6) for k, v in sorted(by_worker.items(), key=lambda x: -x[1])},
        "spend_by_stage": {k: round(v, 6) for k, v in sorted(by_stage.items(), key=lambda x: -x[1])},
        "spend_by_provider": {k: round(v, 6) for k, v in sorted(by_provider.items(), key=lambda x: -x[1])},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Weekly Spend Report")
    parser.add_argument(
        "--ledger",
        action="append",
        default=[],
        help="Path(s) to cost_ledger.jsonl files",
    )
    parser.add_argument("--monthly-cap-usd", type=float, default=50.0)
    parser.add_argument("--episode-cap-usd", type=float, default=2.0)
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()

    ledgers = args.ledger or [
        str(REPO_ROOT / "ledger" / "cost_ledger.jsonl"),
        str(REPO_ROOT / "ledger" / "phase0_cost_ledger.jsonl"),
    ]
    report = build_weekly_spend_report(
        ledger_paths=ledgers,
        monthly_cap_usd=args.monthly_cap_usd,
        episode_cap_usd=args.episode_cap_usd,
        window_days=args.days,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
