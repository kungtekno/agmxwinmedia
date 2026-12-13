"""Brand, Style Pack, Narrative Pack, E-E-A-T Policy, Character Bible, and Vault Manifest schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BudgetLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_episode_usd: float = Field(..., gt=0, description="Hard cost cap per episode in USD.")
    max_monthly_usd: float = Field(..., gt=0, description="Hard monthly spend cap in USD.")


class MonetizationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_channels: list[Literal["facebook", "instagram", "youtube", "tiktok"]] = Field(
        ..., min_length=1
    )
    vertical_role: str = Field(..., min_length=5)
    horizontal_role: str = Field(..., min_length=5)
    additional_streams: list[str] = Field(default_factory=list)
    target_monthly_usd: float = Field(..., gt=0)
    target_horizon_months: int = Field(..., ge=1)


class BrandConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand_id: str = Field(..., pattern=r"^[a-z0-9_]+$")
    display_name: str = Field(..., min_length=2)
    target_market: Literal["US", "US_TIER1"] = "US"
    language: str = "en-US"
    publish_mode: Literal["owner_approval", "autonomous"] = "owner_approval"
    calibration_episodes_required: int = Field(default=12, ge=10)
    style_pack_ref: str
    narrative_pack_ref: str
    eeat_policy_ref: str
    character_bible_ref: str
    vault_manifest_ref: str
    budget: BudgetLimits
    monetization: MonetizationConfig


class StrokeHierarchy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outer_silhouette_px: float = Field(..., gt=0)
    inner_detail_px: float = Field(..., gt=0)
    wrinkle_crease_px: float = Field(..., gt=0)
    corner_join: Literal["round", "miter", "bevel"] = "round"
    pressure_taper: float = Field(..., ge=0.0, le=1.0)


class LineBoilShader(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    cadence_frames: int = Field(default=2, ge=1, le=6)
    amplitude_px: float = Field(default=0.75, ge=0.0, le=3.0)
    noise_frequency: float = Field(default=0.12, gt=0.0)
    deterministic_seed_mode: Literal["episode_frame"] = "episode_frame"


class ShadingProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["flat_cel", "cel_one_step", "retro_halftone"] = "cel_one_step"
    shadow_offset_px: tuple[float, float] = (4.0, 4.0)
    shadow_opacity: float = Field(default=0.22, ge=0.0, le=1.0)
    paper_grain_opacity: float = Field(default=0.04, ge=0.0, le=0.3)


class TimingGrammar(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fps: Literal[24] = 24
    default_cadence: Literal["on_1s", "on_2s", "on_3s"] = "on_2s"
    viseme_lead_frames: int = Field(default=2, ge=1, le=3)
    blink_interval_sec: tuple[float, float] = (2.8, 5.2)
    comedy_pause_sec: tuple[float, float] = (0.3, 0.6)
    overshoot_ratio: float = Field(default=1.08, ge=1.0, le=1.25)


class StylePack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style_pack_id: str = Field(..., pattern=r"^[a-z0-9_]+$")
    version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    clean_room_statement: str = Field(..., min_length=20)
    stroke: StrokeHierarchy
    line_boil: LineBoilShader
    shading: ShadingProfile
    timing: TimingGrammar
    palette_hex: dict[str, str] = Field(..., min_length=4)
    delta_e_tolerance: float = Field(default=3.5, gt=0.0, le=10.0)


class NarrativeBeatRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_id: str = Field(..., pattern=r"^[a-z0-9_]+$")
    role: str
    required_logic_link: Literal[
        "IN_MEDIA_RES",
        "THEREFORE",
        "BUT",
        "TIMING_BEAT",
        "VISUAL_METAPHOR",
        "PRIMARY_RECEIPT",
        "SUBVERSION_CALLBACK",
        "TAKEAWAY",
    ]
    target_duration_sec: tuple[float, float]
    shot_guidance: str


class NarrativePack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    narrative_pack_id: str = Field(..., pattern=r"^[a-z0-9_]+$")
    niche: str
    framework_name: str
    max_visual_interrupt_sec_9x16: float = Field(default=3.5, gt=0.5, le=6.0)
    max_visual_interrupt_sec_16x9: float = Field(default=7.0, gt=1.0, le=12.0)
    require_but_therefore_causality: bool = True
    require_animatic_silent_watch_test: bool = True
    require_animatic_audio_only_test: bool = True
    beats: list[NarrativeBeatRule] = Field(..., min_length=4)


class EEATPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: str
    min_evidence_cards_per_episode: int = Field(default=2, ge=1)
    require_source_id_on_factual_claims: bool = True
    require_onscreen_citation_for_stats: bool = True
    require_hook_payoff_fulfillment: bool = True
    banned_ai_cliches: list[str] = Field(..., min_length=5)
    clean_room_ip_denylist: list[str] = Field(..., min_length=5)
    min_structural_entropy_score: float = Field(default=0.35, ge=0.1, le=1.0)


class CharacterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_id: str = Field(..., pattern=r"^[a-z0-9_]+$")
    display_name: str
    archetype_worldview: str
    voice_provider: str
    voice_seed_id: str
    voice_license_id: str
    head_to_body_ratio: float = Field(..., gt=0.1, le=0.6)
    canonical_angles: list[
        Literal["front", "3/4_left", "3/4_right", "profile_left", "profile_right"]
    ] = Field(..., min_length=5)
    viseme_set: list[str] = Field(..., min_length=9)
    expression_set: list[str] = Field(..., min_length=6)
    pose_bank_ids: list[str] = Field(..., min_length=8)
    smear_frame_ids: list[str] = Field(..., min_length=2)
    signature_palette_hex: dict[str, str] = Field(..., min_length=3)


class CharacterBible(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand_id: str
    version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    characters: list[CharacterSpec] = Field(..., min_length=1)


class VaultAssetEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(..., pattern=r"^[a-z0-9_./-]+$")
    category: Literal["turnaround", "svg_bank", "audio_voice", "music", "sfx", "bg_layer", "font"]
    drive_file_id: str = Field(..., min_length=4)
    relative_path: str
    sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    license_id: str = Field(..., min_length=3)
    license_proof_ref: str
    size_bytes: int = Field(..., ge=0)


class VaultManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brand_id: str
    vault_version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    drive_root: str
    assets: list[VaultAssetEntry] = Field(default_factory=list)
