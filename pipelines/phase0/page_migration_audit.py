#!/usr/bin/env python3
"""Phase 0: Facebook Page ID->US Migration Auditor (detects audience-signal poisoning)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.schemas.phase0 import PageDailyRow, PageMigrationVerdict  # noqa: E402


def load_page_rows(input_path: str | Path) -> list[PageDailyRow]:
    path = Path(input_path)
    if path.suffix.lower() == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [PageDailyRow.model_validate(item) for item in raw]

    rows: list[PageDailyRow] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for r in reader:
            rows.append(
                PageDailyRow(
                    date=r["date"].strip(),
                    total_impressions=int(r["total_impressions"]),
                    us_tier1_impressions=int(r["us_tier1_impressions"]),
                    id_legacy_impressions=int(r["id_legacy_impressions"]),
                    reels_follower_impressions=int(r["reels_follower_impressions"]),
                    reels_non_follower_impressions=int(r["reels_non_follower_impressions"]),
                    three_sec_hold_rate=float(r["three_sec_hold_rate"]),
                    avg_watch_sec=float(r["avg_watch_sec"]),
                    revenue_usd=float(r["revenue_usd"]),
                    originality_strikes=int(r.get("originality_strikes", 0) or 0),
                )
            )
    return rows


def audit_page_migration(page_id: str, rows: list[PageDailyRow]) -> PageMigrationVerdict:
    """Compute audience-signal poisoning risk and Keep vs. A/B vs. Fork verdict."""
    if not rows:
        raise ValueError("Cannot audit Page migration with zero daily telemetry rows.")

    total_imp = sum(r.total_impressions for r in rows)
    us_imp = sum(r.us_tier1_impressions for r in rows)
    id_imp = sum(r.id_legacy_impressions for r in rows)
    reels_fol = sum(r.reels_follower_impressions for r in rows)
    reels_non = sum(r.reels_non_follower_impressions for r in rows)
    total_rev = sum(r.revenue_usd for r in rows)
    total_strikes = sum(r.originality_strikes for r in rows)

    us_share = round(us_imp / total_imp, 4) if total_imp > 0 else 0.0
    id_share = round(id_imp / total_imp, 4) if total_imp > 0 else 0.0
    reels_total = reels_fol + reels_non
    non_follower_share = round(reels_non / reels_total, 4) if reels_total > 0 else 0.0

    weighted_hold = (
        round(
            sum(r.three_sec_hold_rate * r.total_impressions for r in rows) / total_imp,
            4,
        )
        if total_imp > 0
        else 0.0
    )
    blended_rpm = round((total_rev / total_imp) * 1000.0, 4) if total_imp > 0 else 0.0

    # Audience-signal poisoning score (0.0 = clean US graph, 1.0 = severe legacy ID trap)
    risk = 0.0
    rationale: list[str] = []

    if id_share >= 0.50:
        risk += 0.40
        rationale.append(
            f"High legacy Indonesia impression share ({id_share:.1%}) will suppress initial English US hold rate and dilute RPM."
        )
    elif id_share >= 0.25:
        risk += 0.22
        rationale.append(
            f"Moderate legacy Indonesia impression share ({id_share:.1%}); Reels must be isolated from legacy Feed distribution."
        )

    if non_follower_share < 0.55:
        risk += 0.25
        rationale.append(
            f"Low Reels non-follower discovery ({non_follower_share:.1%} < 55%); algorithm still routes heavily through legacy followers."
        )

    if weighted_hold < 0.55:
        risk += 0.15
        rationale.append(
            f"Weak 3-second hold rate ({weighted_hold:.1%} < 55%), signaling audience-content mismatch."
        )

    if total_strikes > 0:
        risk += 0.35
        rationale.append(
            f"Page carries {total_strikes} originality/monetization strike(s); clean US Page reduces demonetization risk."
        )

    risk = round(min(1.0, risk), 3)

    if total_strikes > 0 or risk >= 0.65:
        rec = "FORK_CLEAN_US_PAGE"
        rationale.append(
            "Verdict: FORK a clean US-seeded Page as primary asset; keep legacy Page only as a controlled secondary mirror."
        )
    elif risk >= 0.30 or us_share < 0.60:
        rec = "RUN_CONTROLLED_14D_AB_TEST"
        rationale.append(
            "Verdict: Run a 14-day controlled A/B test (6 identical US Reels posted to legacy Page Reels-only vs. clean US Page) before committing."
        )
    else:
        rec = "KEEP_WITH_REELS_ISOLATION"
        rationale.append(
            f"Verdict: Legacy Page already achieves {us_share:.1%} US/Tier-1 share and {non_follower_share:.1%} non-follower Reels reach with zero strikes."
        )

    ab_protocol = {
        "duration_days": 14,
        "test_episodes": 6,
        "arm_a": f"Legacy Page ({page_id}) — Reels-only, uncheck 'Share to Feed' to limit ID follower negative signals",
        "arm_b": "Clean US-seeded Page — identical 6 Reels, US prime-time EST schedule",
        "keep_legacy_gate": {
            "min_us_tier1_share": 0.70,
            "min_3s_hold_rate": 0.68,
            "max_originality_flags": 0,
            "arm_a_non_follower_reach_vs_arm_b_ratio": ">= 0.85",
        },
    }

    return PageMigrationVerdict(
        page_id=page_id,
        audit_window_days=len(rows),
        evaluated_at=datetime.now(timezone.utc),
        us_tier1_share=us_share,
        id_legacy_share=id_share,
        reels_non_follower_share=non_follower_share,
        weighted_3s_hold_rate=weighted_hold,
        blended_rpm_usd=blended_rpm,
        total_originality_strikes=total_strikes,
        poisoning_risk_score=risk,
        recommendation=rec,
        rationale=rationale,
        ab_test_protocol=ab_protocol,
        requires_owner_approval=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Phase 0 Facebook Page ID->US Migration Audit")
    parser.add_argument("--page-id", required=True)
    parser.add_argument("--input", required=True, help="Raw 90-day Meta CSV or JSON export")
    parser.add_argument("--output", required=True, help="Output migration_verdict.json path")
    args = parser.parse_args()

    rows = load_page_rows(args.input)
    verdict = audit_page_migration(args.page_id, rows)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(verdict.model_dump_json(indent=2), encoding="utf-8")
    print(verdict.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
