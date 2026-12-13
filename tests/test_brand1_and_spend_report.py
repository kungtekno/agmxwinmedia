"""Tests validating Brand #1 (mxwin_us_01) configs and weekly spend report aggregation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from engine.schemas import (
    BrandConfig,
    CharacterBible,
    EEATPolicy,
    NarrativePack,
    StylePack,
    VaultManifest,
)
from engine.schemas.governance import CostLedgerEntry
from pipelines.analytics.weekly_spend_report import build_weekly_spend_report

BRAND1_DIR = Path(__file__).resolve().parents[1] / "brands" / "mxwin_us_01"


def test_brand_mxwin_us_01_validates_strictly_with_locked_budget() -> None:
    cfg = BrandConfig.model_validate_json((BRAND1_DIR / "brand_config.json").read_text(encoding="utf-8"))
    assert cfg.brand_id == "mxwin_us_01"
    assert cfg.budget.max_episode_usd == 2.0
    assert cfg.budget.max_monthly_usd == 50.0
    assert cfg.publish_mode == "owner_approval"

    StylePack.model_validate_json((BRAND1_DIR / "style_pack.json").read_text(encoding="utf-8"))
    NarrativePack.model_validate_json((BRAND1_DIR / "narrative_pack.json").read_text(encoding="utf-8"))
    EEATPolicy.model_validate_json((BRAND1_DIR / "eeat_policy.json").read_text(encoding="utf-8"))
    bible = CharacterBible.model_validate_json(
        (BRAND1_DIR / "character_bible.json").read_text(encoding="utf-8")
    )
    assert {c.character_id for c in bible.characters} == {"char_marv", "char_vance"}
    VaultManifest.model_validate_json((BRAND1_DIR / "vault_manifest.json").read_text(encoding="utf-8"))


def test_weekly_spend_report_aggregates_7d_window_and_excludes_old_rows(tmp_path: Path) -> None:
    ledger = tmp_path / "cost_ledger.jsonl"
    now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
    rows = [
        CostLedgerEntry(
            ts=now - timedelta(days=1),
            brand_id="mxwin_us_01",
            episode_id="ep_001",
            stage="T0_RESEARCH",
            provider="treg:youtube",
            unit="call",
            quantity=1,
            cost_usd=0.02,
            worker="cloud_agent",
        ),
        CostLedgerEntry(
            ts=now - timedelta(days=1),
            brand_id="mxwin_us_01",
            episode_id="ep_001",
            stage="T4_FULL_RENDER",
            provider="cloud_burst_container",
            unit="job",
            quantity=1,
            cost_usd=0.04,
            worker="cloud_burst_01",
        ),
        CostLedgerEntry(
            ts=now - timedelta(days=12),  # Outside 7-day window!
            brand_id="mxwin_us_01",
            episode_id="ep_old",
            stage="T4_FULL_RENDER",
            provider="tts",
            unit="chars",
            quantity=900,
            cost_usd=0.25,
            worker="mac_mini_01",
        ),
    ]
    ledger.write_text("\n".join(r.model_dump_json() for r in rows) + "\n", encoding="utf-8")

    rep = build_weekly_spend_report([ledger], monthly_cap_usd=50.0, episode_cap_usd=2.0, window_days=7, now=now)
    assert rep["total_calls"] == 2
    assert rep["total_spend_usd"] == 0.06
    assert rep["episodes_counted"] == 1
    assert rep["over_episode_cap_alerts"] == []
    assert rep["spend_by_worker"]["cloud_burst_01"] == 0.04
