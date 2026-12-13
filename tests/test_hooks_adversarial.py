"""Adversarial test suite proving all 6 non-bypassable MXWIN Media governance hooks."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from engine.governance.hooks import (
    check_budget,
    check_mutation_allowed,
    check_provenance_and_ip,
    issue_owner_approval,
    sign_qc_pass,
    verify_and_prune,
    verify_owner_approval,
    verify_qc_signature,
)
from engine.schemas.governance import (
    CostLedgerEntry,
    DriveArchiveEntry,
    DriveArchiveReceipt,
    ProvenanceAsset,
    ProvenanceManifest,
    QCReport,
)
from pipelines.crypto import sha256_file
from pipelines.drive_sync import LocalDirectoryDriveBackend, archive_episode_bundle

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS_DIR = REPO_ROOT / ".agents" / "hooks"
TEMPLATE_POLICY = REPO_ROOT / "brands" / "_template" / "eeat_policy.json"


def _run_hook(script_name: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOKS_DIR / script_name), *args],
        capture_output=True,
        text=True,
        check=False,
    )


# ---------------------------------------------------------------------------
# 1. Budget Guard Adversarial Tests
# ---------------------------------------------------------------------------
def test_budget_guard_blocks_episode_and_monthly_overruns(tmp_path: Path) -> None:
    ledger = tmp_path / "cost_ledger.jsonl"
    now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    entries = [
        CostLedgerEntry(
            ts=now,
            brand_id="mxwin_us_01",
            episode_id="ep_0001",
            stage="T3_ANIMATIC",
            provider="llm",
            unit="tokens",
            quantity=10000,
            cost_usd=3.50,
            worker="cloud_01",
        ),
        CostLedgerEntry(
            ts=now,
            brand_id="mxwin_us_01",
            episode_id="ep_0002",
            stage="T4_RENDER",
            provider="tts",
            unit="chars",
            quantity=5000,
            cost_usd=145.00,
            worker="mac_mini_01",
        ),
    ]
    ledger.write_text("\n".join(e.model_dump_json() for e in entries) + "\n", encoding="utf-8")

    # Episode cap breach ($3.50 + $2.00 > $5.00)
    ok, msg = check_budget(ledger, "ep_0001", 2.00, max_episode_usd=5.0, max_monthly_usd=200.0, year_month="2026-12")
    assert not ok
    assert "BLOCKED_EPISODE_BUDGET" in msg

    # Monthly cap breach ($148.50 + $2.00 > $150.00) even when new episode is within $5 cap
    ok, msg = check_budget(ledger, "ep_0003", 2.00, max_episode_usd=5.0, max_monthly_usd=150.0, year_month="2026-12")
    assert not ok
    assert "BLOCKED_MONTHLY_BUDGET" in msg

    # CLI exit code 2 on violation, 0 on valid call
    res_block = _run_hook(
        "budget_guard.py",
        [
            "--ledger", str(ledger),
            "--episode-id", "ep_0001",
            "--proposed-usd", "2.00",
            "--max-episode-usd", "5.0",
            "--max-monthly-usd", "200.0",
            "--year-month", "2026-12",
        ],
    )
    assert res_block.returncode == 2

    res_ok = _run_hook(
        "budget_guard.py",
        [
            "--ledger", str(ledger),
            "--episode-id", "ep_0001",
            "--proposed-usd", "1.00",
            "--max-episode-usd", "5.0",
            "--max-monthly-usd", "200.0",
            "--year-month", "2026-12",
        ],
    )
    assert res_ok.returncode == 0


# ---------------------------------------------------------------------------
# 2. Provenance & Clean-Room IP Guard Adversarial Tests
# ---------------------------------------------------------------------------
def test_provenance_ip_guard_blocks_unlicensed_voice_clone_and_ip(tmp_path: Path) -> None:
    dummy_hash = "a" * 64
    bad_prov = ProvenanceManifest(
        episode_id="ep_bad",
        brand_id="mxwin_us_01",
        clean_room_verified=True,
        assets=[
            ProvenanceAsset(
                asset_id="voice/lead",
                asset_type="voice",
                provider="unknown",
                license_id="TODO",
                sha256=dummy_hash,
                is_third_party_voice_clone=True,
            )
        ],
    )
    prov_path = tmp_path / "provenance.json"
    prov_path.write_text(bad_prov.model_dump_json(), encoding="utf-8")

    bad_script = tmp_path / "script.txt"
    bad_script.write_text("Let's dive in! Make this character walk like Peter Griffin.", encoding="utf-8")

    ok, violations = check_provenance_and_ip(prov_path, TEMPLATE_POLICY, [bad_script])
    assert not ok
    joined = "\n".join(violations)
    assert "BLOCKED_MISSING_LICENSE" in joined
    assert "BLOCKED_VOICE_CLONE" in joined
    assert "BLOCKED_CLEAN_ROOM_IP" in joined
    assert "BLOCKED_AI_CLICHE" in joined

    # Clean licensed asset & original script passes via CLI
    good_prov = ProvenanceManifest(
        episode_id="ep_good",
        brand_id="mxwin_us_01",
        clean_room_verified=True,
        assets=[
            ProvenanceAsset(
                asset_id="voice/marv",
                asset_type="voice",
                provider="licensed_tts",
                license_id="LIC-VOICE-COMMERCIAL-001",
                sha256=dummy_hash,
                is_third_party_voice_clone=False,
            )
        ],
    )
    prov_path.write_text(good_prov.model_dump_json(), encoding="utf-8")
    good_script = tmp_path / "good_script.txt"
    good_script.write_text("We know the exact dollar amount you owe us. Now guess it.", encoding="utf-8")

    res = _run_hook(
        "provenance_ip_guard.py",
        ["--provenance", str(prov_path), "--policy", str(TEMPLATE_POLICY), "--text", str(good_script)],
    )
    assert res.returncode == 0


# ---------------------------------------------------------------------------
# 3. QC Cryptographic Signature Guard Adversarial Tests
# ---------------------------------------------------------------------------
def test_qc_signature_guard_blocks_unsigned_failed_and_tampered_video(tmp_path: Path) -> None:
    secret = "test-qc-secret-key"
    mp4_9x16 = tmp_path / "master_9x16.mp4"
    mp4_9x16.write_bytes(b"VALID_RENDERED_MP4_BYTES_V1")

    qc_path = tmp_path / "qc_report.json"
    sig_path = tmp_path / "qc_pass.sig"

    # Must refuse to sign failing report (safe-zone collision > 0)
    bad_report = QCReport(
        episode_id="ep_0001",
        brand_id="mxwin_us_01",
        status="PASS",
        l1_deterministic_passed=True,
        l2_vlm_pass_ratio=0.98,
        lufs_measured=-14.0,
        true_peak_dbtp=-1.5,
        safe_zone_collisions=2,
        structural_entropy_score=0.6,
        evaluated_at=datetime.now(timezone.utc),
    )
    qc_path.write_text(bad_report.model_dump_json(), encoding="utf-8")
    with pytest.raises(ValueError, match="safe-zone"):
        sign_qc_pass(qc_path, secret, sig_path, master_9x16_path=mp4_9x16)

    # Missing signature blocks publish
    ok, msg = verify_qc_signature(sig_path, qc_path, secret, master_9x16_path=mp4_9x16)
    assert not ok
    assert "BLOCKED_MISSING_QC_SIG" in msg

    # Valid report signs & verifies
    good_report = bad_report.model_copy(update={"safe_zone_collisions": 0})
    qc_path.write_text(good_report.model_dump_json(), encoding="utf-8")
    sign_qc_pass(qc_path, secret, sig_path, master_9x16_path=mp4_9x16)

    ok, _ = verify_qc_signature(sig_path, qc_path, secret, master_9x16_path=mp4_9x16)
    assert ok

    # Tampering MP4 bytes post-QC MUST hard-block publish
    mp4_9x16.write_bytes(b"TAMPERED_SLOP_VIDEO_BYTES")
    res = _run_hook(
        "qc_signature_guard.py",
        [
            "--mode", "verify",
            "--qc-report", str(qc_path),
            "--sig", str(sig_path),
            "--master-9x16", str(mp4_9x16),
            "--secret", secret,
        ],
    )
    assert res.returncode == 2
    assert "BLOCKED_9X16_BINARY_TAMPERED" in res.stdout


# ---------------------------------------------------------------------------
# 4. Owner Approval Gate Adversarial Tests
# ---------------------------------------------------------------------------
def test_owner_approval_gate_blocks_missing_expired_and_mismatched_payload(tmp_path: Path) -> None:
    secret = "test-owner-secret-key"
    token_path = tmp_path / "approval.json"
    payload = {"decision": "fork_clean_us_page", "page_id": "123456"}

    # Missing token blocks
    ok, msg = verify_owner_approval(token_path, "page_migration_decision", payload, secret)
    assert not ok
    assert "BLOCKED_NO_OWNER_APPROVAL" in msg

    # Issue valid token
    issue_owner_approval("page_migration_decision", payload, secret, ttl_hours=2, output_path=token_path)

    # Valid payload passes
    ok, _ = verify_owner_approval(token_path, "page_migration_decision", payload, secret)
    assert ok

    # Tampered payload blocks
    ok, msg = verify_owner_approval(
        token_path, "page_migration_decision", {"decision": "keep_legacy_page", "page_id": "123456"}, secret
    )
    assert not ok
    assert "BLOCKED_PAYLOAD_MISMATCH" in msg

    # Expired token blocks
    future = datetime.now(timezone.utc) + timedelta(hours=5)
    ok, msg = verify_owner_approval(token_path, "page_migration_decision", payload, secret, now=future)
    assert not ok
    assert "BLOCKED_APPROVAL_EXPIRED" in msg


# ---------------------------------------------------------------------------
# 5. Verify-Before-Prune Guard Adversarial Tests
# ---------------------------------------------------------------------------
def test_verify_before_prune_blocks_until_drive_sha256_matches(tmp_path: Path) -> None:
    scratch_file = tmp_path / "master_9x16.mp4"
    scratch_file.write_bytes(b"FINAL_EPISODE_MASTER_BINARY")
    receipt_path = tmp_path / "drive_archive_receipt.json"

    # 1) Missing receipt blocks deletion and preserves file
    ok, msg = verify_and_prune(scratch_file, receipt_path)
    assert not ok
    assert "BLOCKED_NO_DRIVE_RECEIPT" in msg
    assert scratch_file.exists()

    # 2) Corrupted remote hash in receipt blocks deletion and preserves file
    bad_receipt = DriveArchiveReceipt(
        episode_id="ep_0001",
        brand_id="mxwin_us_01",
        archived_at=datetime.now(timezone.utc),
        entries=[
            DriveArchiveEntry(
                local_path=str(scratch_file),
                remote_path="02_Published/mxwin_us_01/2026-12/ep_0001/master_9x16.mp4",
                drive_file_id="drive_001",
                local_sha256=sha256_file(scratch_file),
                remote_sha256="f" * 64,
                size_bytes=scratch_file.stat().st_size,
            )
        ],
    )
    receipt_path.write_text(bad_receipt.model_dump_json(), encoding="utf-8")
    ok, msg = verify_and_prune(scratch_file, receipt_path)
    assert not ok
    assert "BLOCKED_REMOTE_HASH_MISMATCH" in msg
    assert scratch_file.exists()

    # 3) Real verified archive succeeds and allows pruning via CLI
    backend = LocalDirectoryDriveBackend(tmp_path / "gdrive_mirror")
    receipt = archive_episode_bundle("ep_0001", "mxwin_us_01", [scratch_file], backend, year_month="2026-12")
    receipt_path.write_text(receipt.model_dump_json(), encoding="utf-8")

    res = _run_hook("verify_before_prune.py", ["--file", str(scratch_file), "--receipt", str(receipt_path)])
    assert res.returncode == 0
    assert not scratch_file.exists()


# ---------------------------------------------------------------------------
# 6. Anti-Mutation Guard Adversarial Tests
# ---------------------------------------------------------------------------
def test_anti_mutation_guard_protects_constitution_hooks_and_brand_packs(tmp_path: Path) -> None:
    secret = "test-owner-secret-key"

    # Normal episode files are freely editable by agents
    ok, _ = check_mutation_allowed(["episodes/mxwin_us_01/ep_0001/brief.json"], None, secret)
    assert ok

    # Direct edits to AGENTS.md, hooks, or style_pack MUST hard-block without approval token
    for protected in [
        "AGENTS.md",
        ".agents/hooks/budget_guard.py",
        "engine/governance/hooks.py",
        "brands/mxwin_us_01/style_pack.json",
    ]:
        ok, msg = check_mutation_allowed([protected], None, secret)
        assert not ok
        assert "BLOCKED_CORE_MUTATION" in msg

    # Owner-signed token for exact protected paths unlocks edit
    target_paths = ["brands/mxwin_us_01/style_pack.json"]
    token_path = tmp_path / "mutation_approval.json"
    issue_owner_approval(
        action_type="core_config_mutation",
        payload={"protected_paths": sorted(target_paths)},
        secret=secret,
        output_path=token_path,
    )
    res = _run_hook(
        "anti_mutation_guard.py",
        ["--path", target_paths[0], "--token", str(token_path), "--secret", secret],
    )
    assert res.returncode == 0
    assert json.loads(res.stdout)["allowed"] is True
