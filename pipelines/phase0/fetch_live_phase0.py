#!/usr/bin/env python3
"""Fetch raw live Phase 0 datasets via treg.to (FB Page 61561110190749 + 5 US 2D animation niches)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from pipelines.treg_client import TregClient  # noqa: E402

OUT_DIR = REPO_ROOT / "scratch" / "phase0"
OUT_DIR.mkdir(parents=True, exist_ok=True)
LEDGER = REPO_ROOT / "ledger" / "phase0_cost_ledger.jsonl"

FB_PAGE_URL = "https://www.facebook.com/profile.php?id=61561110190749"

NICHE_QUERIES = {
    "us_finance_tax_satire": {
        "yt": "animated personal finance comedy taxes credit card fees",
        "tt": "tax season comedy animation finance",
    },
    "us_workplace_corporate_comedy": {
        "yt": "corporate office comedy animation skit HR meeting",
        "tt": "corporate humor animation office skit",
    },
    "us_adult_animated_sitcom": {
        "yt": "adult animated comedy short skit relatable everyday life",
        "tt": "animated comedy skit cartoon funny",
    },
    "us_history_scandals_animated": {
        "yt": "animated history documentary corporate scandal explained",
        "tt": "weird history animation story explained",
    },
    "us_tech_ai_consumer_explainer": {
        "yt": "animated tech explainer AI scam hidden trap big tech",
        "tt": "tech animation explained AI consumer",
    },
}

REDDIT_SUBS = ["mildlyinfuriating", "personalfinance", "jobs", "technology"]


def main() -> int:
    client = TregClient()
    bal_before = client.balance().get("balance_usd")
    results: dict[str, object] = {"balance_before_usd": bal_before, "fb_page": {}, "niches": {}, "reddit": {}}

    # 1. Live public audit of Facebook Page 61561110190749
    for key, ep in (
        ("profile", "treg.facebook.user.profile"),
        ("posts", "treg.facebook.user.posts"),
    ):
        try:
            r = client.call(
                endpoint_id=ep,
                method="POST",
                params={"url": FB_PAGE_URL},
                estimated_cost_usd=0.002,
                max_cost_usd=0.05,
                cost_ledger_path=LEDGER,
                episode_id="phase0_fb_audit",
            )
            results["fb_page"][key] = r  # type: ignore[index]
        except Exception as exc:
            results["fb_page"][f"{key}_error"] = str(exc)  # type: ignore[index]

    # 2. Live US competitor & demand discovery across 5 animation-friendly niches
    for niche, qs in NICHE_QUERIES.items():
        n_res: dict[str, object] = {}
        try:
            n_res["youtube"] = client.call(
                endpoint_id="treg.youtube.search.videos",
                method="POST",
                params={"q": qs["yt"]},
                estimated_cost_usd=0.002,
                max_cost_usd=0.05,
                cost_ledger_path=LEDGER,
                episode_id="phase0_niche_research",
            )
        except Exception as exc:
            n_res["youtube_error"] = str(exc)

        try:
            n_res["tiktok"] = client.call(
                endpoint_id="treg.tiktok.search.videos",
                method="POST",
                params={"q": qs["tt"]},
                estimated_cost_usd=0.002,
                max_cost_usd=0.05,
                cost_ledger_path=LEDGER,
                episode_id="phase0_niche_research",
            )
        except Exception as exc:
            n_res["tiktok_error"] = str(exc)

        results["niches"][niche] = n_res  # type: ignore[index]

    # 3. Live US cultural friction mining from Reddit (for E-E-A-T evidence cards)
    for sub in REDDIT_SUBS:
        try:
            results["reddit"][sub] = client.call(  # type: ignore[index]
                endpoint_id="treg.reddit.subreddit.posts",
                method="POST",
                params={"subreddit": sub},
                estimated_cost_usd=0.002,
                max_cost_usd=0.05,
                cost_ledger_path=LEDGER,
                episode_id="phase0_niche_research",
            )
        except Exception as exc:
            results["reddit"][f"{sub}_error"] = str(exc)  # type: ignore[index]

    bal_after = client.balance().get("balance_usd")
    results["balance_after_usd"] = bal_after
    results["total_spent_usd"] = round((bal_before or 0.0) - (bal_after or 0.0), 6)

    raw_out = OUT_DIR / "phase0_live_raw.json"
    raw_out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")

    # Compact status printout
    summary = {
        "saved_to": str(raw_out),
        "balance_before_usd": bal_before,
        "balance_after_usd": bal_after,
        "total_spent_usd": results["total_spent_usd"],
        "fb_keys": list(results["fb_page"].keys()),  # type: ignore[union-attr]
        "niches_fetched": list(results["niches"].keys()),  # type: ignore[union-attr]
        "reddit_fetched": list(results["reddit"].keys()),  # type: ignore[union-attr]
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
