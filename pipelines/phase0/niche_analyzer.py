#!/usr/bin/env python3
"""Phase 0: Golden Niche Supply-Demand & 9:16 vs 16:9 US RPM Unit-Economics Analyzer (treg raw ingest)."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.schemas.phase0 import (  # noqa: E402
    CompetitorVideoRow,
    GoldenNicheMatrix,
    NicheScoreRow,
    UnitEconomicsProjection,
)


def load_competitor_rows(input_path: str | Path) -> list[CompetitorVideoRow]:
    path = Path(input_path)
    if path.suffix.lower() == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [CompetitorVideoRow.model_validate(item) for item in raw]

    rows: list[CompetitorVideoRow] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for r in reader:
            rows.append(
                CompetitorVideoRow(
                    niche_cluster=r["niche_cluster"].strip(),
                    channel_id=r["channel_id"].strip(),
                    video_id=r["video_id"].strip(),
                    aspect_format=r["aspect_format"].strip(),  # type: ignore[arg-type]
                    views_7d=int(r["views_7d"]),
                    channel_median_views=int(r["channel_median_views"]),
                    weekly_uploads_channel=float(r["weekly_uploads_channel"]),
                    has_sponsor_or_affiliate=str(r.get("has_sponsor_or_affiliate", "false")).strip().lower()
                    in {"1", "true", "yes"},
                    estimated_us_rpm_usd=float(r["estimated_us_rpm_usd"]),
                    top_comment_friction=r.get("top_comment_friction", "").strip(),
                )
            )
    return rows


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil(pct * len(ordered))) - 1))
    return ordered[idx]


def analyze_golden_niches(
    rows: list[CompetitorVideoRow],
    target_monthly_usd: float = 5000.0,
    max_episode_cost_usd: float = 5.0,
    planned_episodes_per_month: int = 20,
    source_tool: str = "treg",
) -> GoldenNicheMatrix:
    """Rank US niches by demand outlier ratio, low supply saturation, sponsor density, and RPM."""
    if not rows:
        raise ValueError("Cannot analyze Golden Niches with zero competitor rows.")

    grouped: dict[str, list[CompetitorVideoRow]] = defaultdict(list)
    for row in rows:
        grouped[row.niche_cluster].append(row)

    scored: list[NicheScoreRow] = []
    for cluster, items in grouped.items():
        outliers = [it.views_7d / float(it.channel_median_views) for it in items]
        med_outlier = round(statistics.median(outliers), 3)
        p90_outlier = round(_percentile(outliers, 0.90), 3)

        creators = {it.channel_id for it in items}
        avg_weekly = statistics.mean(it.weekly_uploads_channel for it in items)
        # Higher creator count * upload cadence = higher supply saturation
        saturation = round(math.log1p(len(creators) * avg_weekly), 3)

        sponsor_density = round(
            sum(1 for it in items if it.has_sponsor_or_affiliate) / float(len(items)), 3
        )

        rpm_9_list = [it.estimated_us_rpm_usd for it in items if it.aspect_format == "9:16"]
        rpm_16_list = [it.estimated_us_rpm_usd for it in items if it.aspect_format == "16:9"]
        rpm_9 = round(statistics.mean(rpm_9_list), 3) if rpm_9_list else 0.12
        rpm_16 = round(statistics.mean(rpm_16_list), 3) if rpm_16_list else 6.00

        # Demand / Supply * Monetization quality
        monetization_mult = 1.0 + math.log1p(rpm_16) * 0.45 + rpm_9 * 1.5 + sponsor_density * 1.2
        opp_score = round(((med_outlier * 0.6 + p90_outlier * 0.4) * monetization_mult) / max(0.5, saturation), 3)

        frictions = [it.top_comment_friction for it in items if it.top_comment_friction][:5]
        scored.append(
            NicheScoreRow(
                niche_cluster=cluster,
                sample_videos=len(items),
                unique_creators=len(creators),
                median_outlier_score=med_outlier,
                p90_outlier_score=p90_outlier,
                supply_saturation_index=saturation,
                sponsor_density=sponsor_density,
                avg_rpm_9x16_usd=rpm_9,
                avg_rpm_16x9_usd=rpm_16,
                opportunity_score=opp_score,
                sample_frictions=frictions,
            )
        )

    scored.sort(key=lambda r: r.opportunity_score, reverse=True)
    top = scored[0]

    monthly_cost = round(max_episode_cost_usd * planned_episodes_per_month, 2)
    gross_needed = target_monthly_usd + monthly_cost

    views_9_only = int(math.ceil((gross_needed / max(0.01, top.avg_rpm_9x16_usd)) * 1000.0))
    views_16_only = int(math.ceil((gross_needed / max(0.10, top.avg_rpm_16x9_usd)) * 1000.0))
    be_9 = int(math.ceil((max_episode_cost_usd / max(0.01, top.avg_rpm_9x16_usd)) * 1000.0))
    be_16 = int(math.ceil((max_episode_cost_usd / max(0.10, top.avg_rpm_16x9_usd)) * 1000.0))

    econ = UnitEconomicsProjection(
        target_monthly_usd=target_monthly_usd,
        max_episode_cost_usd=max_episode_cost_usd,
        planned_episodes_per_month=planned_episodes_per_month,
        monthly_production_cost_usd=monthly_cost,
        rpm_9x16_usd=top.avg_rpm_9x16_usd,
        rpm_16x9_usd=top.avg_rpm_16x9_usd,
        views_needed_9x16_only=views_9_only,
        views_needed_16x9_only=views_16_only,
        break_even_views_per_9x16_episode=be_9,
        break_even_views_per_16x9_episode=be_16,
    )

    return GoldenNicheMatrix(
        evaluated_at=datetime.now(timezone.utc),
        source_tool=source_tool,
        ranked_niches=scored,
        recommended_niche=top.niche_cluster,
        unit_economics=econ,
        requires_owner_approval=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Phase 0 Golden Niche & RPM Analyzer")
    parser.add_argument("--input", required=True, help="Raw treg competitor CSV or JSON export")
    parser.add_argument("--output", required=True, help="Output niche_matrix.json path")
    parser.add_argument("--target-monthly-usd", type=float, default=5000.0)
    parser.add_argument("--max-episode-usd", type=float, default=5.0)
    parser.add_argument("--episodes-per-month", type=int, default=20)
    args = parser.parse_args()

    rows = load_competitor_rows(args.input)
    matrix = analyze_golden_niches(
        rows=rows,
        target_monthly_usd=args.target_monthly_usd,
        max_episode_cost_usd=args.max_episode_usd,
        planned_episodes_per_month=args.episodes_per_month,
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(matrix.model_dump_json(indent=2), encoding="utf-8")
    print(matrix.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
