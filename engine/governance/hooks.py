"""Core non-bypassable governance hook implementations for MXWIN Media."""

from __future__ import annotations

import fnmatch
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from engine.schemas.brand import EEATPolicy
from engine.schemas.governance import (
    DriveArchiveReceipt,
    OwnerApprovalToken,
    ProvenanceManifest,
    QCReport,
    QCSignature,
)
from pipelines.crypto import (
    compute_hmac_sha256,
    sha256_canonical_json,
    sha256_file,
    verify_hmac_sha256,
)

INVALID_LICENSE_PLACEHOLDERS = {"", "todo", "tbd", "none", "null", "unknown", "missing", "n/a"}

PROTECTED_CORE_PATTERNS = (
    "AGENTS.md",
    ".agents/hooks/*",
    "engine/governance/*",
    "brands/*/brand_config.json",
    "brands/*/style_pack.json",
    "brands/*/narrative_pack*.json",
    "brands/*/eeat_policy.json",
    "brands/*/character_bible.json",
    "brands/*/vault_manifest.json",
)


# ---------------------------------------------------------------------------
# 1. Budget Guard
# ---------------------------------------------------------------------------
def check_budget(
    cost_ledger_path: str | Path,
    episode_id: str,
    proposed_cost_usd: float,
    max_episode_usd: float,
    max_monthly_usd: float,
    year_month: str | None = None,
) -> tuple[bool, str]:
    """Block paid API/render calls exceeding episode or monthly USD caps."""
    if proposed_cost_usd < 0:
        return False, f"BLOCKED: proposed_cost_usd cannot be negative ({proposed_cost_usd})."

    ledger_path = Path(cost_ledger_path)
    target_ym = year_month or datetime.now(timezone.utc).strftime("%Y-%m")
    episode_spend = 0.0
    monthly_spend = 0.0

    if ledger_path.exists():
        with ledger_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                cost = float(row.get("cost_usd", 0.0))
                if row.get("episode_id") == episode_id:
                    episode_spend += cost
                if str(row.get("ts", "")).startswith(target_ym):
                    monthly_spend += cost

    projected_episode = round(episode_spend + proposed_cost_usd, 6)
    projected_monthly = round(monthly_spend + proposed_cost_usd, 6)

    if projected_episode > max_episode_usd:
        return (
            False,
            f"BLOCKED_EPISODE_BUDGET: episode '{episode_id}' projected spend "
            f"${projected_episode:.4f} exceeds cap ${max_episode_usd:.2f}.",
        )
    if projected_monthly > max_monthly_usd:
        return (
            False,
            f"BLOCKED_MONTHLY_BUDGET: month '{target_ym}' projected spend "
            f"${projected_monthly:.4f} exceeds cap ${max_monthly_usd:.2f}.",
        )
    return (
        True,
        f"ALLOWED: episode=${projected_episode:.4f}/${max_episode_usd:.2f}, "
        f"month({target_ym})=${projected_monthly:.4f}/${max_monthly_usd:.2f}.",
    )


# ---------------------------------------------------------------------------
# 2. Provenance & Clean-Room IP Guard
# ---------------------------------------------------------------------------
def check_provenance_and_ip(
    provenance_path: str | Path,
    eeat_policy_path: str | Path,
    text_artifact_paths: list[str | Path] | None = None,
    enforce_cliche_check: bool = True,
) -> tuple[bool, list[str]]:
    """Block missing licenses, third-party voice clones, or clean-room IP violations."""
    violations: list[str] = []

    prov_file = Path(provenance_path)
    policy_file = Path(eeat_policy_path)
    if not prov_file.exists():
        return False, [f"BLOCKED_PROVENANCE_MISSING: {prov_file}"]
    if not policy_file.exists():
        return False, [f"BLOCKED_POLICY_MISSING: {policy_file}"]

    try:
        manifest = ProvenanceManifest.model_validate_json(prov_file.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, [f"BLOCKED_PROVENANCE_SCHEMA: {exc}"]

    try:
        policy = EEATPolicy.model_validate_json(policy_file.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, [f"BLOCKED_POLICY_SCHEMA: {exc}"]

    if not manifest.clean_room_verified:
        violations.append("BLOCKED_CLEAN_ROOM_UNVERIFIED: clean_room_verified must be true.")

    for asset in manifest.assets:
        if asset.license_id.strip().lower() in INVALID_LICENSE_PLACEHOLDERS:
            violations.append(
                f"BLOCKED_MISSING_LICENSE: asset '{asset.asset_id}' has invalid license_id '{asset.license_id}'."
            )
        if asset.is_third_party_voice_clone:
            violations.append(
                f"BLOCKED_VOICE_CLONE: asset '{asset.asset_id}' flagged as third-party voice clone."
            )

    for artifact in text_artifact_paths or []:
        art_path = Path(artifact)
        if not art_path.exists():
            violations.append(f"BLOCKED_TEXT_ARTIFACT_MISSING: {art_path}")
            continue
        content = art_path.read_text(encoding="utf-8").lower()
        for banned_ip in policy.clean_room_ip_denylist:
            pattern = r"\b" + re.escape(banned_ip.lower()) + r"\b"
            if re.search(pattern, content):
                violations.append(
                    f"BLOCKED_CLEAN_ROOM_IP: '{banned_ip}' found in {art_path.name}."
                )
        if enforce_cliche_check:
            for cliche in policy.banned_ai_cliches:
                if cliche.lower() in content:
                    violations.append(
                        f"BLOCKED_AI_CLICHE: '{cliche}' found in {art_path.name}."
                    )

    return len(violations) == 0, violations


# ---------------------------------------------------------------------------
# 3. QC Cryptographic Signature Guard
# ---------------------------------------------------------------------------
def _qc_signature_message(
    episode_id: str,
    brand_id: str,
    qc_report_sha256: str,
    master_9x16_sha256: str | None,
    master_16x9_sha256: str | None,
    issued_at_iso: str,
) -> str:
    return "|".join(
        [
            "MXWIN_QC_PASS_V1",
            episode_id,
            brand_id,
            qc_report_sha256,
            master_9x16_sha256 or "NONE",
            master_16x9_sha256 or "NONE",
            issued_at_iso,
        ]
    )


def sign_qc_pass(
    qc_report_path: str | Path,
    secret: str,
    output_sig_path: str | Path,
    master_9x16_path: str | Path | None = None,
    master_16x9_path: str | Path | None = None,
) -> QCSignature:
    """Issue cryptographic qc_pass.sig ONLY if QCReport strictly satisfies all thresholds."""
    report_file = Path(qc_report_path)
    report = QCReport.model_validate_json(report_file.read_text(encoding="utf-8"))

    if report.status != "PASS":
        raise ValueError(f"Refusing to sign QC report with status={report.status}.")
    if not report.l1_deterministic_passed:
        raise ValueError("Refusing to sign QC report: L1 deterministic checks failed.")
    if report.l2_vlm_pass_ratio < 0.95:
        raise ValueError(
            f"Refusing to sign QC report: L2 VLM pass ratio {report.l2_vlm_pass_ratio:.2f} < 0.95."
        )
    if report.safe_zone_collisions > 0:
        raise ValueError(
            f"Refusing to sign QC report: {report.safe_zone_collisions} HUD safe-zone collisions."
        )
    if not (-15.0 <= report.lufs_measured <= -13.0) or report.true_peak_dbtp > -1.0:
        raise ValueError(
            f"Refusing to sign QC report: audio out of spec "
            f"(LUFS={report.lufs_measured}, peak={report.true_peak_dbtp})."
        )
    if master_9x16_path is None and master_16x9_path is None:
        raise ValueError("At least one master MP4 path (9:16 or 16:9) is required for QC signing.")

    hash_9x16 = sha256_file(master_9x16_path) if master_9x16_path else None
    hash_16x9 = sha256_file(master_16x9_path) if master_16x9_path else None
    report_hash = sha256_file(report_file)
    issued_at = datetime.now(timezone.utc)
    msg = _qc_signature_message(
        report.episode_id,
        report.brand_id,
        report_hash,
        hash_9x16,
        hash_16x9,
        issued_at.isoformat(),
    )
    sig = QCSignature(
        episode_id=report.episode_id,
        brand_id=report.brand_id,
        qc_report_sha256=report_hash,
        master_9x16_sha256=hash_9x16,
        master_16x9_sha256=hash_16x9,
        issued_at=issued_at,
        hmac_sha256=compute_hmac_sha256(secret, msg),
    )
    out = Path(output_sig_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(sig.model_dump_json(indent=2), encoding="utf-8")
    return sig


def verify_qc_signature(
    sig_path: str | Path,
    qc_report_path: str | Path,
    secret: str,
    master_9x16_path: str | Path | None = None,
    master_16x9_path: str | Path | None = None,
) -> tuple[bool, str]:
    """Block publishing if qc_pass.sig is missing, forged, or MP4 binaries were modified post-QC."""
    s_file = Path(sig_path)
    r_file = Path(qc_report_path)
    if not s_file.exists():
        return False, f"BLOCKED_MISSING_QC_SIG: {s_file} does not exist."
    if not r_file.exists():
        return False, f"BLOCKED_MISSING_QC_REPORT: {r_file} does not exist."

    try:
        sig = QCSignature.model_validate_json(s_file.read_text(encoding="utf-8"))
        report = QCReport.model_validate_json(r_file.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"BLOCKED_INVALID_QC_ARTIFACT: {exc}"

    if report.status != "PASS":
        return False, f"BLOCKED_QC_NOT_PASSED: qc_report status is {report.status}."

    actual_report_hash = sha256_file(r_file)
    if actual_report_hash != sig.qc_report_sha256:
        return False, "BLOCKED_QC_REPORT_TAMPERED: qc_report SHA-256 does not match signature."

    msg = _qc_signature_message(
        sig.episode_id,
        sig.brand_id,
        sig.qc_report_sha256,
        sig.master_9x16_sha256,
        sig.master_16x9_sha256,
        sig.issued_at.isoformat(),
    )
    if not verify_hmac_sha256(secret, msg, sig.hmac_sha256):
        return False, "BLOCKED_INVALID_HMAC: qc_pass.sig signature verification failed."

    if sig.master_9x16_sha256:
        if not master_9x16_path or not Path(master_9x16_path).exists():
            return False, "BLOCKED_MISSING_9X16_MASTER: signed 9:16 video not provided."
        if sha256_file(master_9x16_path) != sig.master_9x16_sha256:
            return False, "BLOCKED_9X16_BINARY_TAMPERED: 9:16 MP4 SHA-256 differs from QC-signed file."

    if sig.master_16x9_sha256:
        if not master_16x9_path or not Path(master_16x9_path).exists():
            return False, "BLOCKED_MISSING_16X9_MASTER: signed 16:9 video not provided."
        if sha256_file(master_16x9_path) != sig.master_16x9_sha256:
            return False, "BLOCKED_16X9_BINARY_TAMPERED: 16:9 MP4 SHA-256 differs from QC-signed file."

    return True, f"ALLOWED: valid QC signature verified for episode '{sig.episode_id}'."


# ---------------------------------------------------------------------------
# 4. Owner Approval Gate
# ---------------------------------------------------------------------------
def _approval_message(
    action_type: str,
    payload_sha256: str,
    issued_at_iso: str,
    expires_at_iso: str,
    approved_by: str,
) -> str:
    return "|".join(
        [
            "MXWIN_OWNER_APPROVAL_V1",
            action_type,
            payload_sha256,
            issued_at_iso,
            expires_at_iso,
            approved_by,
        ]
    )


def issue_owner_approval(
    action_type: str,
    payload: Any,
    secret: str,
    ttl_hours: int = 24,
    note: str = "",
    approved_by: str = "owner",
    output_path: str | Path | None = None,
) -> OwnerApprovalToken:
    """Create a signed, time-bounded owner approval token bound to a specific payload hash."""
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=ttl_hours)
    payload_hash = sha256_canonical_json(payload)
    msg = _approval_message(
        action_type, payload_hash, now.isoformat(), expires.isoformat(), approved_by
    )
    token = OwnerApprovalToken(
        action_type=action_type,  # type: ignore[arg-type]
        payload_sha256=payload_hash,
        issued_at=now,
        expires_at=expires,
        approved_by=approved_by,
        note=note,
        hmac_sha256=compute_hmac_sha256(secret, msg),
    )
    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(token.model_dump_json(indent=2), encoding="utf-8")
    return token


def verify_owner_approval(
    token_path: str | Path | None,
    expected_action_type: str,
    payload: Any,
    secret: str,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """Block irreversible actions lacking a valid, unexpired, payload-matched owner token."""
    if token_path is None or not Path(token_path).exists():
        return False, f"BLOCKED_NO_OWNER_APPROVAL: missing approval token for '{expected_action_type}'."

    try:
        token = OwnerApprovalToken.model_validate_json(Path(token_path).read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"BLOCKED_INVALID_APPROVAL_TOKEN: {exc}"

    if token.action_type != expected_action_type:
        return (
            False,
            f"BLOCKED_ACTION_MISMATCH: token is for '{token.action_type}', "
            f"expected '{expected_action_type}'.",
        )

    expected_hash = sha256_canonical_json(payload)
    if token.payload_sha256 != expected_hash:
        return False, "BLOCKED_PAYLOAD_MISMATCH: approval token does not match requested payload."

    check_time = now or datetime.now(timezone.utc)
    if check_time > token.expires_at:
        return False, f"BLOCKED_APPROVAL_EXPIRED: token expired at {token.expires_at.isoformat()}."

    msg = _approval_message(
        token.action_type,
        token.payload_sha256,
        token.issued_at.isoformat(),
        token.expires_at.isoformat(),
        token.approved_by,
    )
    if not verify_hmac_sha256(secret, msg, token.hmac_sha256):
        return False, "BLOCKED_APPROVAL_BAD_HMAC: owner approval signature is invalid."

    return True, f"ALLOWED: owner approval verified for '{expected_action_type}'."


# ---------------------------------------------------------------------------
# 5. Verify-Before-Prune Guard
# ---------------------------------------------------------------------------
def verify_and_prune(
    local_file_path: str | Path,
    receipt_path: str | Path,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Block local/cloud scratch deletion until remote Google Drive SHA-256 matches local file."""
    target = Path(local_file_path)
    receipt_file = Path(receipt_path)
    if not target.exists():
        return False, f"BLOCKED_TARGET_MISSING: {target} does not exist."
    if not receipt_file.exists():
        return False, f"BLOCKED_NO_DRIVE_RECEIPT: {receipt_file} does not exist."

    try:
        receipt = DriveArchiveReceipt.model_validate_json(
            receipt_file.read_text(encoding="utf-8")
        )
    except Exception as exc:
        return False, f"BLOCKED_INVALID_DRIVE_RECEIPT: {exc}"

    resolved_target = str(target.resolve())
    matched = None
    for entry in receipt.entries:
        if Path(entry.local_path).resolve() == Path(resolved_target) or entry.local_path == str(target):
            matched = entry
            break

    if matched is None:
        return False, f"BLOCKED_NOT_IN_RECEIPT: '{target}' has not been archived to Google Drive."

    actual_local_hash = sha256_file(target)
    if actual_local_hash != matched.local_sha256:
        return (
            False,
            "BLOCKED_LOCAL_CHANGED_SINCE_ARCHIVE: local file SHA-256 no longer matches archived hash.",
        )

    if matched.remote_sha256 != actual_local_hash:
        return (
            False,
            f"BLOCKED_REMOTE_HASH_MISMATCH: Drive SHA-256 ({matched.remote_sha256}) != "
            f"local SHA-256 ({actual_local_hash}).",
        )

    if not dry_run:
        target.unlink()
        return True, f"PRUNED: verified Drive SHA-256 ({matched.drive_file_id}) and deleted {target.name}."
    return True, f"ALLOWED_DRY_RUN: verified Drive SHA-256 ({matched.drive_file_id}) for {target.name}."


# ---------------------------------------------------------------------------
# 6. Anti-Mutation Guard
# ---------------------------------------------------------------------------
def _normalize_repo_rel_path(rel_path: str) -> str:
    normalized = rel_path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def is_protected_core_path(rel_path: str) -> bool:
    normalized = _normalize_repo_rel_path(rel_path)
    return any(fnmatch.fnmatch(normalized, pat) for pat in PROTECTED_CORE_PATTERNS)


def check_mutation_allowed(
    relative_target_paths: list[str],
    approval_token_path: str | Path | None,
    secret: str,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """Block unauthorized agent edits to AGENTS.md, hooks, or core brand configuration files."""
    protected_hits = sorted(
        {_normalize_repo_rel_path(p) for p in relative_target_paths if is_protected_core_path(p)}
    )
    if not protected_hits:
        return True, "ALLOWED: no protected core governance or brand files targeted."

    payload = {"protected_paths": protected_hits}
    ok, reason = verify_owner_approval(
        token_path=approval_token_path,
        expected_action_type="core_config_mutation",
        payload=payload,
        secret=secret,
        now=now,
    )
    if not ok:
        return (
            False,
            f"BLOCKED_CORE_MUTATION ({', '.join(protected_hits)}): {reason}",
        )
    return True, f"ALLOWED_CORE_MUTATION: owner-approved edit to {', '.join(protected_hits)}."
