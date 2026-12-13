"""Tests for Phase 0 Page ID->US Migration Auditor and Golden Niche / RPM Unit-Economics Analyzer."""

from __future__ import annotations

from pathlib import Path

from engine.schemas.phase0 import CompetitorVideoRow, PageDailyRow
from pipelines.phase0.niche_analyzer import analyze_golden_niches, load_competitor_rows
from pipelines.phase0.page_migration_audit import audit_page_migration, load_page_rows


def test_page_migration_auditor_flags_high_id_poisoning_for_fork(tmp_path: Path) -> None:
    csv_path = tmp_path / "meta_90d.csv"
    csv_path.write_text(
        "date,total_impressions,us_tier1_impressions,id_legacy_impressions,reels_follower_impressions,"
        "reels_non_follower_impressions,three_sec_hold_rate,avg_watch_sec,revenue_usd,originality_strikes\n"
        "2026-12-01,10000,1200,8200,6500,3500,0.42,4.1,0.40,0\n"
        "2026-12-02,12000,1500,9800,7200,4800,0.45,4.3,0.52,0\n",
        encoding="utf-8",
    )
    rows = load_page_rows(csv_path)
    verdict = audit_page_migration("fb_page_legacy_01", rows)

    assert verdict.recommendation == "FORK_CLEAN_US_PAGE"
    assert verdict.poisoning_risk_score >= 0.65
    assert verdict.id_legacy_share > 0.75
    assert verdict.requires_owner_approval is True


def test_page_migration_auditor_recommends_keep_for_clean_us_graph() -> None:
    rows = [
        PageDailyRow(
            date="2026-12-01",
            total_impressions=50000,
            us_tier1_impressions=41000,
            id_legacy_impressions=2000,
            reels_follower_impressions=10000,
            reels_non_follower_impressions=40000,
            three_sec_hold_rate=0.74,
            avg_watch_sec=19.5,
            revenue_usd=18.5,
            originality_strikes=0,
        )
    ]
    verdict = audit_page_migration("fb_page_clean_us", rows)
    assert verdict.recommendation == "KEEP_WITH_REELS_ISOLATION"
    assert verdict.poisoning_risk_score < 0.30


def test_niche_analyzer_ranks_high_outlier_high_rpm_low_saturation_niche(tmp_path: Path) -> None:
    csv_path = tmp_path / "treg_competitors.csv"
    csv_path.write_text(
        "niche_cluster,channel_id,video_id,aspect_format,views_7d,channel_median_views,"
        "weekly_uploads_channel,has_sponsor_or_affiliate,estimated_us_rpm_usd,top_comment_friction\n"
        "us_finance_satire,ch1,v1,9:16,420000,80000,2.0,true,0.18,Paying $89 to file a W-2\n"
        "us_finance_satire,ch2,v2,16:9,290000,60000,1.5,true,11.50,Hidden bank overdraft tricks\n"
        "generic_slop_facts,ch3,v3,9:16,15000,20000,14.0,false,0.04,\n"
        "generic_slop_facts,ch4,v4,9:16,12000,18000,14.0,false,0.04,\n"
        "generic_slop_facts,ch5,v5,16:9,8000,15000,14.0,false,1.80,\n",
        encoding="utf-8",
    )
    rows = load_competitor_rows(csv_path)
    matrix = analyze_golden_niches(
        rows,
        target_monthly_usd=5000.0,
        max_episode_cost_usd=5.0,
        planned_episodes_per_month=20,
    )

    assert matrix.recommended_niche == "us_finance_satire"
    top = matrix.ranked_niches[0]
    assert top.median_outlier_score > 4.5
    assert top.avg_rpm_16x9_usd == 11.50
    assert top.avg_rpm_9x16_usd == 0.18
    # Break-even views for $5 episode at $11.50 RPM (16:9) vs $0.18 RPM (9:16)
    assert matrix.unit_economics.break_even_views_per_16x9_episode < 500
    assert matrix.unit_economics.break_even_views_per_9x16_episode > 25000
