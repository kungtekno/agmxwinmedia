"""Pydantic v2 schemas for Phase 0: Page ID->US Migration Audit, Golden Niche Matrix, and Unit Economics."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PageDailyRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    total_impressions: int = Field(..., ge=0)
    us_tier1_impressions: int = Field(..., ge=0)
    id_legacy_impressions: int = Field(..., ge=0)
    reels_follower_impressions: int = Field(..., ge=0)
    reels_non_follower_impressions: int = Field(..., ge=0)
    three_sec_hold_rate: float = Field(..., ge=0.0, le=1.0)
    avg_watch_sec: float = Field(..., ge=0.0)
    revenue_usd: float = Field(..., ge=0.0)
    originality_strikes: int = Field(default=0, ge=0)


class PageMigrationVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_id: str
    audit_window_days: int = Field(..., ge=1)
    evaluated_at: datetime
    us_tier1_share: float = Field(..., ge=0.0, le=1.0)
    id_legacy_share: float = Field(..., ge=0.0, le=1.0)
    reels_non_follower_share: float = Field(..., ge=0.0, le=1.0)
    weighted_3s_hold_rate: float = Field(..., ge=0.0, le=1.0)
    blended_rpm_usd: float = Field(..., ge=0.0)
    total_originality_strikes: int = Field(..., ge=0)
    poisoning_risk_score: float = Field(..., ge=0.0, le=1.0)
    recommendation: Literal[
        "KEEP_WITH_REELS_ISOLATION",
        "RUN_CONTROLLED_14D_AB_TEST",
        "FORK_CLEAN_US_PAGE",
    ]
    rationale: list[str] = Field(..., min_length=1)
    ab_test_protocol: dict[str, object]
    requires_owner_approval: bool = True


class CompetitorVideoRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    niche_cluster: str
    channel_id: str
    video_id: str
    aspect_format: Literal["9:16", "16:9"]
    views_7d: int = Field(..., ge=0)
    channel_median_views: int = Field(..., ge=1)
    weekly_uploads_channel: float = Field(..., gt=0.0)
    has_sponsor_or_affiliate: bool = False
    estimated_us_rpm_usd: float = Field(..., ge=0.0)
    top_comment_friction: str = ""


class NicheScoreRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    niche_cluster: str
    sample_videos: int
    unique_creators: int
    median_outlier_score: float
    p90_outlier_score: float
    supply_saturation_index: float
    sponsor_density: float
    avg_rpm_9x16_usd: float
    avg_rpm_16x9_usd: float
    opportunity_score: float
    sample_frictions: list[str] = Field(default_factory=list)


class UnitEconomicsProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_monthly_usd: float
    max_episode_cost_usd: float
    planned_episodes_per_month: int
    monthly_production_cost_usd: float
    rpm_9x16_usd: float
    rpm_16x9_usd: float
    views_needed_9x16_only: int
    views_needed_16x9_only: int
    break_even_views_per_9x16_episode: int
    break_even_views_per_16x9_episode: int


class GoldenNicheMatrix(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluated_at: datetime
    source_tool: str = "treg"
    ranked_niches: list[NicheScoreRow] = Field(..., min_length=1)
    recommended_niche: str
    unit_economics: UnitEconomicsProjection
    requires_owner_approval: bool = True
