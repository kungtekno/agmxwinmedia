"""Episode pipeline artifact schemas: Brief, Intent Contract, Pitches, Script, and Storyboard/X-Sheet."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EvidenceCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., pattern=r"^[a-z0-9_]+$")
    source_type: Literal["primary_data", "official_filing", "news_primary", "us_community_friction"]
    source_url: str = Field(..., min_length=8)
    captured_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    specific_fact_or_observation: str = Field(..., min_length=15)
    citation_label: str = Field(..., min_length=3, max_length=48)


class ViewerIntentContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    viewer_state_before: str = Field(..., min_length=15)
    core_promise_0_3s: str = Field(..., min_length=15)
    emotional_or_cognitive_shift: str = Field(..., min_length=15)
    payoff_proof: str = Field(..., min_length=15)
    share_trigger: str = Field(..., min_length=15)
    comment_trigger: str = Field(..., min_length=15)


class EpisodeBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str = Field(..., pattern=r"^[a-z0-9_-]+$")
    brand_id: str
    niche_cluster: str
    outlier_score_ref: float = Field(..., gt=0.0)
    target_formats: list[Literal["9:16", "16:9"]] = Field(..., min_length=1)
    target_duration_sec: int = Field(..., ge=20, le=900)
    intent_contract: ViewerIntentContract
    evidence_cards: list[EvidenceCard] = Field(..., min_length=2)


class PitchCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pitch_id: str
    angle_summary: str = Field(..., min_length=20)
    hook_0_3s: str = Field(..., min_length=10)
    escalation_chain: list[str] = Field(..., min_length=2)
    payoff_line: str = Field(..., min_length=10)
    critic_verdict: Literal["PENDING", "SELECTED", "KILLED"] = "PENDING"
    critic_reason: str = ""


class PitchCandidates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str
    candidates: list[PitchCandidate] = Field(..., min_length=3, max_length=5)

    @model_validator(mode="after")
    def verify_at_most_one_winner(self) -> "PitchCandidates":
        winners = [c for c in self.candidates if c.critic_verdict == "SELECTED"]
        if len(winners) > 1:
            raise ValueError("Kill-Gate allows at most 1 SELECTED pitch candidate.")
        return self


class ScriptBeat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    beat_id: str = Field(..., pattern=r"^[a-z0-9_]+$")
    slot_id: str
    logic_link: Literal[
        "IN_MEDIA_RES",
        "THEREFORE",
        "BUT",
        "TIMING_BEAT",
        "VISUAL_METAPHOR",
        "PRIMARY_RECEIPT",
        "SUBVERSION_CALLBACK",
        "TAKEAWAY",
    ]
    speaker_id: str | None = None
    dialogue: str = ""
    has_factual_claim: bool = False
    source_ids: list[str] = Field(default_factory=list)
    pause_after_sec: float = Field(default=0.0, ge=0.0, le=3.0)

    @model_validator(mode="after")
    def enforce_source_on_factual_claim(self) -> "ScriptBeat":
        if self.has_factual_claim and not self.source_ids:
            raise ValueError(
                f"Beat '{self.beat_id}' contains a factual claim without any linked source_id."
            )
        return self


class ApprovedScript(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str
    brand_id: str
    winning_pitch_id: str
    narrative_pack_id: str
    beats: list[ScriptBeat] = Field(..., min_length=4)
    critic_approved: bool = True


class HudSafeZone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = 1080
    height: int = 1920
    margin_top_px: int = Field(default=260, ge=240)
    margin_bottom_px: int = Field(default=420, ge=380)
    margin_right_px: int = Field(default=180, ge=150)
    margin_left_px: int = Field(default=60, ge=40)


class ShotSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shot_id: str = Field(..., pattern=r"^[a-z0-9_]+$")
    beat_id: str
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    shot_size: Literal["wide", "two_shot", "medium", "medium_closeup", "closeup", "ecu", "cutaway"]
    framing_9x16_mode: Literal["focus_speaker", "focus_reactor", "pan_between", "cutaway_full"]
    acting_verb: Literal["speak", "react", "enter", "literalize", "camera"]
    actor_id: str | None = None
    pose_id: str | None = None
    expression_id: str | None = None
    smear_transition: str | None = None
    background_asset_id: str
    sfx_asset_ids: list[str] = Field(default_factory=list)
    citation_overlay: str | None = None

    @model_validator(mode="after")
    def verify_shot_timing(self) -> "ShotSpec":
        if self.end_sec <= self.start_sec:
            raise ValueError(f"Shot '{self.shot_id}' end_sec must be greater than start_sec.")
        return self


class StoryboardXSheet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str
    brand_id: str
    fps: Literal[24] = 24
    hud_safe_zone_9x16: HudSafeZone = Field(default_factory=HudSafeZone)
    animatic_silent_watch_passed: bool = False
    animatic_audio_only_passed: bool = False
    shots: list[ShotSpec] = Field(..., min_length=3)
