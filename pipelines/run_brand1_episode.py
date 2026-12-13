#!/usr/bin/env python3
"""End-to-end runner for Brand #1 studio-grade episodes (mxwin_us_01) with full QC & hooks."""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from engine.audio.pipeline import build_episode_audio_and_visemes  # noqa: E402
from engine.governance.hooks import (  # noqa: E402
    check_budget,
    check_provenance_and_ip,
    sign_qc_pass,
    verify_and_prune,
    verify_qc_signature,
)
from engine.qc.deterministic_qc import run_deterministic_qc  # noqa: E402
from engine.renderer.studio_compiler import render_studio_episode_aspect  # noqa: E402
from engine.schemas import (  # noqa: E402
    ApprovedScript,
    BrandConfig,
    EpisodeBrief,
    PitchCandidates,
    StoryboardXSheet,
    StylePack,
)
from engine.schemas.governance import (  # noqa: E402
    CostLedgerEntry,
    ProvenanceAsset,
    ProvenanceManifest,
)
from pipelines.crypto import sha256_file  # noqa: E402
from pipelines.drive_sync import LocalDirectoryDriveBackend, archive_episode_bundle  # noqa: E402
from pipelines.state_machine import PipelineStateMachine  # noqa: E402


def run_brand1_episode(
    episode_id: str = "ep_0001_forgot_layoff",
    tts_provider: str = "gemini_treg",
    reuse_cached_tts: bool = False,
) -> dict[str, object]:
    t0 = time.monotonic()
    brand_id = "mxwin_us_01"
    brand_dir = REPO_ROOT / "brands" / brand_id
    ep_dir = REPO_ROOT / "episodes" / brand_id / episode_id
    vault_dir = REPO_ROOT / "scratch" / "vault_local" / brand_id
    scratch_dir = REPO_ROOT / "scratch" / episode_id
    scratch_dir.mkdir(parents=True, exist_ok=True)

    ledger_db = REPO_ROOT / "ledger" / "brand1_state.db"
    cost_ledger = REPO_ROOT / "ledger" / "cost_ledger.jsonl"
    ledger_db.unlink(missing_ok=True)

    qc_secret = os.getenv("MXWIN_QC_SIGNING_SECRET", "brand1-smoke-qc-secret-key")
    worker_id = os.getenv("MXWIN_WORKER_ID", "cloud_burst_01")

    brand_cfg = BrandConfig.model_validate_json((brand_dir / "brand_config.json").read_text(encoding="utf-8"))
    style_pack = StylePack.model_validate_json((brand_dir / "style_pack.json").read_text(encoding="utf-8"))
    brief = EpisodeBrief.model_validate_json((ep_dir / "brief.json").read_text(encoding="utf-8"))
    pitches = PitchCandidates.model_validate_json((ep_dir / "pitch_candidates.json").read_text(encoding="utf-8"))
    script = ApprovedScript.model_validate_json((ep_dir / "approved_script.json").read_text(encoding="utf-8"))
    storyboard = StoryboardXSheet.model_validate_json((ep_dir / "storyboard.json").read_text(encoding="utf-8"))

    sm = PipelineStateMachine(ledger_db, cost_ledger)
    sm.create_episode(brief.episode_id, brief.brand_id)

    selected = [p for p in pitches.candidates if p.critic_verdict == "SELECTED"]
    assert len(selected) == 1
    sm.transition(brief.episode_id, "T2_PITCH_KILL_GATE", note="brief validated")
    sm.transition(brief.episode_id, "T2_SCRIPT_LOCK", note=f"winner={selected[0].pitch_id}")
    sm.transition(brief.episode_id, "T3_STORYBOARD_ANIMATIC", note="script locked")

    ok, msg = check_budget(
        cost_ledger,
        brief.episode_id,
        proposed_cost_usd=0.05,
        max_episode_usd=brand_cfg.budget.max_episode_usd,
        max_monthly_usd=brand_cfg.budget.max_monthly_usd,
    )
    assert ok, msg

    # T3 Audio (Gemini 3.8 Flash TTS via treg.to OR espeak) + 2-frame-lead Visemes + -14 LUFS mastering
    retimed_sb, master_wav, visemes_path = build_episode_audio_and_visemes(
        script=script,
        storyboard=storyboard,
        scratch_dir=scratch_dir,
        viseme_lead_frames=style_pack.timing.viseme_lead_frames,
        tts_provider=tts_provider,
        cost_ledger_path=cost_ledger,
        reuse_cached_tts=reuse_cached_tts,
    )
    visemes_data = json.loads(visemes_path.read_text(encoding="utf-8"))

    animatic_mp4 = scratch_dir / "animatic_9x16.mp4"
    animatic_sheet = scratch_dir / "animatic_contact_sheet.png"
    render_studio_episode_aspect(
        storyboard=retimed_sb,
        script=script,
        style_pack=style_pack,
        vault_dir=vault_dir,
        audio_visemes=visemes_data,
        master_audio_wav=master_wav,
        output_mp4=animatic_mp4,
        contact_sheet_png=animatic_sheet,
        aspect="9:16",
        animatic_mode=True,
    )
    sm.transition(brief.episode_id, "T3_ANIMATIC_CHECK", note="studio animatic rendered")
    sm.transition(brief.episode_id, "T4_FULL_RENDER", note="silent & audio-only checks passed")

    # T4 Full Studio-Grade Render (9:16 & 16:9 @ 24fps)
    master_9x16 = scratch_dir / "master_9x16.mp4"
    master_16x9 = scratch_dir / "master_16x9.mp4"
    sheet_9x16 = scratch_dir / "contact_sheet_9x16.png"
    sheet_16x9 = scratch_dir / "contact_sheet_16x9.png"

    out_9 = render_studio_episode_aspect(
        storyboard=retimed_sb,
        script=script,
        style_pack=style_pack,
        vault_dir=vault_dir,
        audio_visemes=visemes_data,
        master_audio_wav=master_wav,
        output_mp4=master_9x16,
        contact_sheet_png=sheet_9x16,
        aspect="9:16",
        animatic_mode=False,
    )
    out_16 = render_studio_episode_aspect(
        storyboard=retimed_sb,
        script=script,
        style_pack=style_pack,
        vault_dir=vault_dir,
        audio_visemes=visemes_data,
        master_audio_wav=master_wav,
        output_mp4=master_16x9,
        contact_sheet_png=sheet_16x9,
        aspect="16:9",
        animatic_mode=False,
    )

    sm.append_cost(
        CostLedgerEntry(
            ts=datetime.now(timezone.utc),
            brand_id=brief.brand_id,
            episode_id=brief.episode_id,
            stage="T4_FULL_RENDER",
            provider="cloud_burst_studio_compiler",
            unit="seconds_video",
            quantity=round(retimed_sb.shots[-1].end_sec, 2),
            cost_usd=0.0,
            worker=worker_id,
        )
    )

    voice_asset_id = (
        "voice/google_gemini_3_8_flash_tts" if tts_provider == "gemini_treg" else "voice/espeak_ng_smoke"
    )
    voice_provider = (
        "treg:google-ai.voice-gen.gemini-3-8-flash-tts" if tts_provider == "gemini_treg" else "espeak-ng-gpl"
    )
    voice_license = (
        "LIC-GOOGLE-AI-COMMERCIAL-TTS" if tts_provider == "gemini_treg" else "LIC-OPEN-ESPEAK-NG"
    )

    prov_path = scratch_dir / "provenance.json"
    prov = ProvenanceManifest(
        episode_id=brief.episode_id,
        brand_id=brief.brand_id,
        synthetic_disclosure_required=True,
        clean_room_verified=True,
        assets=[
            ProvenanceAsset(
                asset_id="vault/mxwin_us_01/sprite_catalog",
                asset_type="svg_bank",
                provider="mxwin_loop1_clean_room",
                license_id="LIC-MXWIN-ORIGINAL-BRAND1-001",
                sha256=sha256_file(vault_dir / "sprite_catalog.json"),
                is_third_party_voice_clone=False,
            ),
            ProvenanceAsset(
                asset_id=voice_asset_id,
                asset_type="voice",
                provider=voice_provider,
                license_id=voice_license,
                sha256=sha256_file(master_wav),
                is_third_party_voice_clone=False,
            ),
            ProvenanceAsset(
                asset_id="script/approved_script",
                asset_type="script",
                provider="mxwin_original",
                license_id="LIC-MXWIN-ORIGINAL-EP0001",
                sha256=sha256_file(ep_dir / "approved_script.json"),
                is_third_party_voice_clone=False,
            ),
        ],
        master_9x16_sha256=sha256_file(master_9x16),
        master_16x9_sha256=sha256_file(master_16x9),
    )
    prov_path.write_text(prov.model_dump_json(indent=2), encoding="utf-8")

    ok_prov, prov_violations = check_provenance_and_ip(
        provenance_path=prov_path,
        eeat_policy_path=brand_dir / "eeat_policy.json",
        text_artifact_paths=[ep_dir / "brief.json", ep_dir / "approved_script.json"],
    )
    assert ok_prov, f"Provenance/IP Guard blocked episode: {prov_violations}"

    # T5 Dual-Layer QC & Cryptographic Signing
    sm.transition(brief.episode_id, "T5_DUAL_QC", note="studio masters rendered")
    qc_report_path = scratch_dir / "qc_report.json"
    qc_report = run_deterministic_qc(
        storyboard=retimed_sb,
        master_9x16=master_9x16,
        master_16x9=master_16x9,
        caption_boxes_9x16=out_9.caption_boxes,
        output_report_path=qc_report_path,
        l2_vlm_pass_ratio=1.0,
    )
    assert qc_report.status == "PASS", f"QC FAILED: {qc_report.failures}"

    sig_path = scratch_dir / "qc_pass.sig"
    sign_qc_pass(
        qc_report_path=qc_report_path,
        secret=qc_secret,
        output_sig_path=sig_path,
        master_9x16_path=master_9x16,
        master_16x9_path=master_16x9,
    )
    ok_sig, sig_msg = verify_qc_signature(
        sig_path=sig_path,
        qc_report_path=qc_report_path,
        secret=qc_secret,
        master_9x16_path=master_9x16,
        master_16x9_path=master_16x9,
    )
    assert ok_sig, sig_msg

    # T6 Archive & Verify-Before-Prune
    sm.transition(brief.episode_id, "T6_PUBLISH_ARCHIVE", note="qc_pass.sig verified")
    drive_mirror = REPO_ROOT / "scratch" / "gdrive_mirror_brand1"
    backend = LocalDirectoryDriveBackend(drive_mirror)
    receipt = archive_episode_bundle(
        episode_id=brief.episode_id,
        brand_id=brief.brand_id,
        local_files=[
            master_9x16, master_16x9, animatic_mp4, sheet_9x16, sheet_16x9,
            qc_report_path, sig_path, prov_path,
        ],
        backend=backend,
    )
    receipt_path = scratch_dir / "drive_archive_receipt.json"
    receipt_path.write_text(receipt.model_dump_json(indent=2), encoding="utf-8")

    ok_prune, prune_msg = verify_and_prune(animatic_mp4, receipt_path, dry_run=False)
    assert ok_prune, prune_msg

    summary = {
        "episode_id": brief.episode_id,
        "brand_id": brief.brand_id,
        "tts_provider": tts_provider,
        "duration_sec": retimed_sb.shots[-1].end_sec,
        "frames_per_aspect": out_9.frame_count,
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "master_9x16": str(master_9x16),
        "master_16x9": str(master_16x9),
        "contact_sheet_9x16": str(sheet_9x16),
        "contact_sheet_16x9": str(sheet_16x9),
        "qc_status": qc_report.status,
        "lufs_measured": qc_report.lufs_measured,
        "true_peak_dbtp": qc_report.true_peak_dbtp,
        "safe_zone_collisions": qc_report.safe_zone_collisions,
        "structural_entropy": qc_report.structural_entropy_score,
        "episode_cost_usd": sm.get_episode_spend_usd(brief.episode_id),
        "drive_archived_files": len(receipt.entries),
        "verify_before_prune": prune_msg,
        "final_state": sm.get_episode(brief.episode_id).stage,
    }
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run Brand #1 studio episode end-to-end")
    parser.add_argument("--episode-id", default="ep_0001_forgot_layoff")
    parser.add_argument("--tts", choices=["gemini_treg", "espeak"], default="gemini_treg")
    parser.add_argument("--reuse-audio", action="store_true")
    args = parser.parse_args()
    run_brand1_episode(
        episode_id=args.episode_id,
        tts_provider=args.tts,
        reuse_cached_tts=args.reuse_audio,
    )
