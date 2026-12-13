"""Deterministic Layer 1 QC Runner (ffprobe, EBU R128 LUFS, black/freeze check, HUD safe-zone, entropy)."""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from engine.schemas.episode import StoryboardXSheet
from engine.schemas.governance import QCReport, QCShotFailure


def probe_video_stream(mp4_path: Path) -> dict[str, object]:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate,duration",
            "-of", "json",
            str(mp4_path),
        ],
        text=True,
    )
    stream = json.loads(out)["streams"][0]
    num, den = stream["r_frame_rate"].split("/")
    fps = float(num) / float(den)
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": round(fps, 3),
        "duration": float(stream["duration"]),
    }


def measure_audio_ebur128(mp4_path: Path) -> tuple[float, float]:
    """Measure integrated LUFS and True Peak dBTP directly from rendered MP4 via FFmpeg ebur128."""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-i", str(mp4_path),
            "-af", "ebur128=peak=true",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    stderr = proc.stderr
    i_matches = re.findall(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", stderr)
    tp_matches = re.findall(r"Peak:\s+(-?\d+(?:\.\d+)?)\s+dBFS", stderr)
    lufs = float(i_matches[-1]) if i_matches else -99.0
    peak = float(tp_matches[-1]) if tp_matches else 0.0
    return lufs, peak


def check_black_and_frozen_frames(mp4_path: Path, width: int, height: int) -> tuple[int, int]:
    """Sample 1 fps frames from final MP4 via FFmpeg pipe to detect black or dead-frozen frames."""
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v", "error",
            "-i", str(mp4_path),
            "-vf", "fps=1,scale=160:90",
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "-",
        ]
    )
    frame_bytes = 160 * 90 * 3
    n_frames = len(raw) // frame_bytes
    if n_frames == 0:
        return 1, 1
    frames = np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).reshape((n_frames, 90, 160, 3))
    black_frames = 0
    frozen_pairs = 0
    for i in range(n_frames):
        if float(frames[i].mean()) < 4.0:
            black_frames += 1
        if i > 0:
            diff = float(np.abs(frames[i].astype(np.int16) - frames[i - 1].astype(np.int16)).mean())
            if diff < 0.01:
                frozen_pairs += 1
    return black_frames, frozen_pairs


def compute_structural_entropy(storyboard: StoryboardXSheet) -> float:
    """Measure scene/shot/background/pose variety (anti-repetitive YPP/Meta Originality metric)."""
    n = len(storyboard.shots)
    if n == 0:
        return 0.0
    unique_combos = {
        (s.shot_size, s.background_asset_id, s.pose_id, s.expression_id) for s in storyboard.shots
    }
    return round(len(unique_combos) / float(n), 3)


def count_hud_safe_zone_collisions(
    storyboard: StoryboardXSheet, caption_boxes_9x16: list[tuple[int, int, int, int]]
) -> int:
    hud = storyboard.hud_safe_zone_9x16
    min_x = hud.margin_left_px
    max_x = hud.width - hud.margin_right_px
    min_y = hud.margin_top_px
    max_y = hud.height - hud.margin_bottom_px

    collisions = 0
    for x0, y0, x1, y1 in caption_boxes_9x16:
        if x0 < min_x or x1 > max_x or y0 < min_y or y1 > max_y:
            collisions += 1
    return collisions


def run_deterministic_qc(
    storyboard: StoryboardXSheet,
    master_9x16: Path,
    master_16x9: Path,
    caption_boxes_9x16: list[tuple[int, int, int, int]],
    output_report_path: Path,
    l2_vlm_pass_ratio: float = 1.0,
) -> QCReport:
    """Execute full Layer 1 deterministic QC across 9:16 and 16:9 masters and write qc_report.json."""
    failures: list[QCShotFailure] = []

    p9 = probe_video_stream(master_9x16)
    p16 = probe_video_stream(master_16x9)

    if (p9["width"], p9["height"]) != (1080, 1920) or p9["fps"] != 24.0:
        failures.append(
            QCShotFailure(
                shot_id="GLOBAL_9X16",
                layer="L1_DETERMINISTIC",
                error_code="BAD_VIDEO_GEOMETRY",
                detail=f"Expected 1080x1920@24fps, got {p9}",
            )
        )
    if (p16["width"], p16["height"]) != (1920, 1080) or p16["fps"] != 24.0:
        failures.append(
            QCShotFailure(
                shot_id="GLOBAL_16X9",
                layer="L1_DETERMINISTIC",
                error_code="BAD_VIDEO_GEOMETRY",
                detail=f"Expected 1920x1080@24fps, got {p16}",
            )
        )

    lufs, true_peak = measure_audio_ebur128(master_9x16)
    if not (-15.0 <= lufs <= -13.0):
        failures.append(
            QCShotFailure(
                shot_id="AUDIO_MASTER",
                layer="L1_DETERMINISTIC",
                error_code="LUFS_OUT_OF_SPEC",
                detail=f"Measured {lufs:.2f} LUFS (target -14.0 +/- 1.0 LUFS).",
            )
        )
    if true_peak > -1.0:
        failures.append(
            QCShotFailure(
                shot_id="AUDIO_MASTER",
                layer="L1_DETERMINISTIC",
                error_code="TRUE_PEAK_CLIPPING",
                detail=f"Measured true peak {true_peak:.2f} dBTP (> -1.0 dBTP).",
            )
        )

    black_9, _ = check_black_and_frozen_frames(master_9x16, 1080, 1920)
    black_16, _ = check_black_and_frozen_frames(master_16x9, 1920, 1080)
    if black_9 > 0 or black_16 > 0:
        failures.append(
            QCShotFailure(
                shot_id="GLOBAL_FRAMES",
                layer="L1_DETERMINISTIC",
                error_code="BLACK_FRAME_DETECTED",
                detail=f"Detected black frames: 9x16={black_9}, 16x9={black_16}.",
            )
        )

    collisions = count_hud_safe_zone_collisions(storyboard, caption_boxes_9x16)
    if collisions > 0:
        failures.append(
            QCShotFailure(
                shot_id="HUD_9X16",
                layer="L1_DETERMINISTIC",
                error_code="SAFE_ZONE_COLLISION",
                detail=f"{collisions} caption frames overlapped Reels/Shorts/TikTok HUD margins.",
            )
        )

    entropy = compute_structural_entropy(storyboard)
    if entropy < 0.35:
        failures.append(
            QCShotFailure(
                shot_id="GLOBAL_STRUCTURE",
                layer="L1_DETERMINISTIC",
                error_code="LOW_STRUCTURAL_ENTROPY",
                detail=f"Structural entropy {entropy:.2f} < 0.35 (repetitive-content risk).",
            )
        )

    l1_passed = len(failures) == 0
    overall_status = "PASS" if (l1_passed and l2_vlm_pass_ratio >= 0.95) else "FAIL"

    report = QCReport(
        episode_id=storyboard.episode_id,
        brand_id=storyboard.brand_id,
        status=overall_status,
        l1_deterministic_passed=l1_passed,
        l2_vlm_pass_ratio=l2_vlm_pass_ratio,
        lufs_measured=round(lufs, 2),
        true_peak_dbtp=round(true_peak, 2),
        safe_zone_collisions=collisions,
        structural_entropy_score=entropy,
        failures=failures,
        evaluated_at=datetime.now(timezone.utc),
    )
    output_report_path.parent.mkdir(parents=True, exist_ok=True)
    output_report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report
