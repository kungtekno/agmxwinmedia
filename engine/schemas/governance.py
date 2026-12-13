"""Governance, Provenance, QC, Cost Ledger, Owner Approval, and Drive Archive schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProvenanceAsset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str
    asset_type: Literal["voice", "music", "sfx", "svg_bank", "bg_layer", "font", "script"]
    provider: str
    license_id: str = Field(..., min_length=3)
    sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    is_third_party_voice_clone: bool = False


class ProvenanceManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str
    brand_id: str
    synthetic_disclosure_required: bool = True
    clean_room_verified: bool = True
    assets: list[ProvenanceAsset] = Field(..., min_length=1)
    master_9x16_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    master_16x9_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class QCShotFailure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shot_id: str
    layer: Literal["L1_DETERMINISTIC", "L2_VLM"]
    error_code: str
    detail: str


class QCReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str
    brand_id: str
    status: Literal["PASS", "FAIL"]
    l1_deterministic_passed: bool
    l2_vlm_pass_ratio: float = Field(..., ge=0.0, le=1.0)
    lufs_measured: float
    true_peak_dbtp: float
    safe_zone_collisions: int = Field(..., ge=0)
    structural_entropy_score: float = Field(..., ge=0.0, le=1.0)
    failures: list[QCShotFailure] = Field(default_factory=list)
    evaluated_at: datetime


class QCSignature(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str
    brand_id: str
    qc_report_sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    master_9x16_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    master_16x9_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    issued_at: datetime
    signer_agent: Literal["qc_gatekeeper"] = "qc_gatekeeper"
    hmac_sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")


class CostLedgerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts: datetime
    brand_id: str
    episode_id: str
    stage: str
    provider: str
    unit: str
    quantity: float = Field(..., ge=0.0)
    cost_usd: float = Field(..., ge=0.0)
    worker: str


class OwnerApprovalToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: Literal[
        "page_migration_decision",
        "brand_vault_lock",
        "calibration_publish",
        "budget_cap_change",
        "qc_escalation_override",
        "core_config_mutation",
        "monetization_deal",
    ]
    payload_sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    issued_at: datetime
    expires_at: datetime
    approved_by: str = "owner"
    note: str = ""
    hmac_sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")


class DriveArchiveEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_path: str
    remote_path: str
    drive_file_id: str
    local_sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    remote_sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(..., ge=0)


class DriveArchiveReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str
    brand_id: str
    archived_at: datetime
    entries: list[DriveArchiveEntry] = Field(..., min_length=1)
