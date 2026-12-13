"""Tests for brand template schemas, episode contracts, SQLite state machine, and LRU Drive cache."""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from engine.schemas import (
    ApprovedScript,
    BrandConfig,
    CharacterBible,
    EEATPolicy,
    EpisodeBrief,
    EvidenceCard,
    NarrativePack,
    PitchCandidate,
    PitchCandidates,
    ScriptBeat,
    ShotSpec,
    StoryboardXSheet,
    StylePack,
    VaultAssetEntry,
    VaultManifest,
    ViewerIntentContract,
)
from engine.schemas.governance import CostLedgerEntry
from pipelines.crypto import sha256_file
from pipelines.drive_sync import LocalDirectoryDriveBackend, LRUCacheManager
from pipelines.state_machine import PipelineStateMachine, StateTransitionError

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "brands" / "_template"


def test_brand_template_json_files_validate_against_schemas() -> None:
    BrandConfig.model_validate_json((TEMPLATE_DIR / "brand_config.json").read_text(encoding="utf-8"))
    StylePack.model_validate_json((TEMPLATE_DIR / "style_pack.json").read_text(encoding="utf-8"))
    NarrativePack.model_validate_json(
        (TEMPLATE_DIR / "narrative_pack_comedy_us.json").read_text(encoding="utf-8")
    )
    NarrativePack.model_validate_json(
        (TEMPLATE_DIR / "narrative_pack_explainer_us.json").read_text(encoding="utf-8")
    )
    EEATPolicy.model_validate_json((TEMPLATE_DIR / "eeat_policy.json").read_text(encoding="utf-8"))
    CharacterBible.model_validate_json(
        (TEMPLATE_DIR / "character_bible.json").read_text(encoding="utf-8")
    )
    VaultManifest.model_validate_json(
        (TEMPLATE_DIR / "vault_manifest.json").read_text(encoding="utf-8")
    )


def test_episode_schemas_enforce_kill_gate_and_eeat_sources() -> None:
    brief = EpisodeBrief(
        episode_id="ep_0001",
        brand_id="mxwin_us_template",
        niche_cluster="us_tax_satire",
        outlier_score_ref=4.2,
        target_formats=["9:16", "16:9"],
        target_duration_sec=38,
        intent_contract=ViewerIntentContract(
            viewer_state_before="Scrolling frustrated during US tax filing season.",
            core_promise_0_3s="Reveal the absurd game behind filing taxes the IRS already calculates.",
            emotional_or_cognitive_shift="Laugh-out-loud recognition of shared bureaucratic absurdity.",
            payoff_proof="Final punchline exposes the $89 fee loop with a sharp callback.",
            share_trigger="Send to friends complaining about tax prep software fees.",
            comment_trigger="Viewers share how much they paid to file simple W-2 returns.",
        ),
        evidence_cards=[
            EvidenceCard(
                source_id="src_irs_01",
                source_type="official_filing",
                source_url="https://www.irs.gov/filing",
                captured_date="2026-12-12",
                specific_fact_or_observation="Employers submit W-2 income reports directly to the IRS.",
                citation_label="IRS W-2 Filing Rules 2026",
            ),
            EvidenceCard(
                source_id="src_reddit_02",
                source_type="us_community_friction",
                source_url="https://reddit.com/r/mildlyinfuriating/example",
                captured_date="2026-12-11",
                specific_fact_or_observation="Users pay $89 upgrades just to file basic forms.",
                citation_label="US Taxpayer Friction Thread",
            ),
        ],
    )
    assert brief.episode_id == "ep_0001"

    # Kill-Gate must reject > 1 SELECTED pitch
    with pytest.raises(ValueError, match="at most 1 SELECTED"):
        PitchCandidates(
            episode_id="ep_0001",
            candidates=[
                PitchCandidate(
                    pitch_id=f"p{i}",
                    angle_summary="Distinct comedic premise angle with real US friction.",
                    hook_0_3s="We know what you owe.",
                    escalation_chain=["Therefore you ask for the bill", "But you must guess"],
                    payoff_line="Pay $89 to spin the wheel.",
                    critic_verdict="SELECTED" if i < 2 else "KILLED",
                )
                for i in range(3)
            ],
        )

    # Factual claim without source_id MUST fail validation
    with pytest.raises(ValueError, match="without any linked source_id"):
        ScriptBeat(
            beat_id="b1",
            slot_id="hook_premise",
            logic_link="IN_MEDIA_RES",
            dialogue="92% of Americans overpay every April.",
            has_factual_claim=True,
            source_ids=[],
        )

    # Valid StoryboardXSheet
    sb = StoryboardXSheet(
        episode_id="ep_0001",
        brand_id="mxwin_us_template",
        shots=[
            ShotSpec(
                shot_id=f"shot_0{i}",
                beat_id=f"b{i}",
                start_sec=float(i * 3),
                end_sec=float((i + 1) * 3),
                shot_size="closeup",
                framing_9x16_mode="focus_speaker",
                acting_verb="speak",
                actor_id="char_skeptic",
                pose_id="point_accuse",
                expression_id="deadpan_half_lidded",
                background_asset_id="bg/office_counter_day",
            )
            for i in range(3)
        ],
    )
    assert sb.hud_safe_zone_9x16.margin_bottom_px == 420


def test_state_machine_enforces_dag_and_2x_retry_circuit_breaker(tmp_path: Path) -> None:
    sm = PipelineStateMachine(tmp_path / "pipeline_state.db", tmp_path / "cost_ledger.jsonl")
    ep = sm.create_episode("ep_0001", "mxwin_us_template")
    assert ep.stage == "T1_RESEARCH_INTENT"

    # Illegal jump directly to publish MUST raise
    with pytest.raises(StateTransitionError, match="Illegal transition"):
        sm.transition("ep_0001", "T6_PUBLISH_ARCHIVE")

    # Valid progression to T5_DUAL_QC
    for stage in [
        "T2_PITCH_KILL_GATE",
        "T2_SCRIPT_LOCK",
        "T3_STORYBOARD_ANIMATIC",
        "T3_ANIMATIC_CHECK",
        "T4_FULL_RENDER",
        "T5_DUAL_QC",
    ]:
        sm.transition("ep_0001", stage)

    # Retry 1 and Retry 2 stay in production loop
    r1 = sm.record_failure_and_retry("ep_0001", "shot_02 safe-zone collision", retry_target_stage="T4_FULL_RENDER")
    assert r1.stage == "T4_FULL_RENDER"
    assert r1.retry_count == 1

    r2 = sm.record_failure_and_retry("ep_0001", "shot_02 lip-sync drift", retry_target_stage="T4_FULL_RENDER")
    assert r2.stage == "T4_FULL_RENDER"
    assert r2.retry_count == 2

    # 3rd failure MUST trip circuit breaker -> ESCALATED_OWNER
    r3 = sm.record_failure_and_retry("ep_0001", "shot_02 VLM identity drift")
    assert r3.stage == "ESCALATED_OWNER"
    assert "Circuit breaker tripped" in (r3.escalation_reason or "")

    # Locked escalated episode cannot transition automatically
    with pytest.raises(StateTransitionError, match="ESCALATED_OWNER"):
        sm.transition("ep_0001", "T5_DUAL_QC")

    # Cost ledger sums accurately
    sm.append_cost(
        CostLedgerEntry(
            ts=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
            brand_id="mxwin_us_template",
            episode_id="ep_0001",
            stage="T4_FULL_RENDER",
            provider="tts",
            unit="chars",
            quantity=500,
            cost_usd=0.25,
            worker="mac_mini_01",
        )
    )
    assert sm.get_episode_spend_usd("ep_0001") == 0.25
    assert sm.get_monthly_spend_usd("2026-12") == 0.25


def test_lru_cache_pulls_from_drive_vault_and_evicts_oldest(tmp_path: Path) -> None:
    backend = LocalDirectoryDriveBackend(tmp_path / "gdrive")
    src_a = tmp_path / "a.bin"
    src_b = tmp_path / "b.bin"
    src_a.write_bytes(b"A" * 600)
    src_b.write_bytes(b"B" * 600)

    backend.upload_file(src_a, "01_Brand_Vault/brand_x/sfx/a.bin")
    backend.upload_file(src_b, "01_Brand_Vault/brand_x/sfx/b.bin")

    manifest_a = VaultManifest(
        brand_id="brand_x",
        vault_version="1.0.0",
        drive_root="gdrive:MXWIN_Media/01_Brand_Vault/brand_x",
        assets=[
            VaultAssetEntry(
                asset_id="sfx/a",
                category="sfx",
                drive_file_id="id_a",
                relative_path="sfx/a.bin",
                sha256=sha256_file(src_a),
                license_id="LIC-SFX-01",
                license_proof_ref="receipt.pdf",
                size_bytes=600,
            )
        ],
    )
    manifest_b = VaultManifest(
        brand_id="brand_x",
        vault_version="1.0.0",
        drive_root="gdrive:MXWIN_Media/01_Brand_Vault/brand_x",
        assets=[
            VaultAssetEntry(
                asset_id="sfx/b",
                category="sfx",
                drive_file_id="id_b",
                relative_path="sfx/b.bin",
                sha256=sha256_file(src_b),
                license_id="LIC-SFX-02",
                license_proof_ref="receipt.pdf",
                size_bytes=600,
            )
        ],
    )

    # Max cache 900 bytes -> pulling B (600B) after A (600B) must evict A
    cache = LRUCacheManager(tmp_path / "lru_cache", max_bytes=900)
    res_a = cache.ensure_vault_assets(manifest_a, backend)
    assert res_a["sfx/a"].exists()
    # Make A explicitly older in atime/mtime
    old_ts = time.time() - 3600
    os.utime(res_a["sfx/a"], (old_ts, old_ts))

    res_b = cache.ensure_vault_assets(manifest_b, backend)
    assert res_b["sfx/b"].exists()
    assert not res_a["sfx/a"].exists()
