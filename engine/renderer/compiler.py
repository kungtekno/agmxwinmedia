"""Stateless 2D Animation Compiler — renders 24fps 16:9 and 9:16 directly piped into FFmpeg."""

from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cairo
import numpy as np
from PIL import Image

from engine.renderer.backgrounds import draw_background, draw_foreground
from engine.renderer.characters import draw_character
from engine.renderer.ink_style import InkStyleContext
from engine.schemas.brand import StylePack
from engine.schemas.episode import ApprovedScript, ShotSpec, StoryboardXSheet


@dataclass(frozen=True)
class RenderOutput:
    video_path: Path
    contact_sheet_path: Path
    frame_count: int
    width: int
    height: int
    fps: int
    caption_boxes: list[tuple[int, int, int, int]]


def _paced_caption_lines(
    dialogue: str, local_t: float, shot_dur: float, aspect: str
) -> list[str]:
    """Split dialogue into crisp time-paced 1-2 line chunks so text is NEVER truncated."""
    words = dialogue.split()
    if not words:
        return []
    words_per_chunk = 7 if aspect == "9:16" else 14
    chunks = [
        " ".join(words[i : i + words_per_chunk])
        for i in range(0, len(words), words_per_chunk)
    ]
    progress = min(0.999, max(0.0, local_t / max(0.01, shot_dur)))
    chunk_text = chunks[int(progress * len(chunks))]

    max_chars = 22 if aspect == "9:16" else 48
    lines: list[str] = []
    cur = ""
    for w in chunk_text.split():
        if len(cur) + len(w) + (1 if cur else 0) <= max_chars:
            cur = f"{cur} {w}".strip()
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _draw_safe_caption_and_citation(
    ctx: cairo.Context,
    w: int,
    h: int,
    aspect: str,
    lines: list[str],
    citation_text: str | None,
    hud_margins: tuple[int, int, int, int],
    scale_factor: float = 1.0,
) -> tuple[int, int, int, int] | None:
    """Draw crisp outlined subtitle & E-E-A-T micro-citation strictly inside HUD safe-zone."""
    m_top, m_bottom, m_right, m_left = (int(v * scale_factor) for v in hud_margins)
    caption_bbox: tuple[int, int, int, int] | None = None

    # Micro-citation badge placed cleanly at top safe margin (clear of poster art)
    if citation_text:
        ctx.save()
        ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        font_sz = int((22 if aspect == "9:16" else 20) * scale_factor)
        ctx.set_font_size(font_sz)
        ext = ctx.text_extents(citation_text)
        bx = m_left + int(14 * scale_factor) if aspect == "9:16" else int(56 * scale_factor)
        by = m_top + int(10 * scale_factor) if aspect == "9:16" else int(38 * scale_factor)
        bw = ext.width + int(28 * scale_factor)
        bh = font_sz + int(18 * scale_factor)
        ctx.set_source_rgba(0.09, 0.09, 0.11, 0.82)
        ctx.rectangle(bx, by, bw, bh)
        ctx.fill()
        ctx.set_source_rgba(0.95, 0.72, 0.02, 1.0)
        ctx.rectangle(bx, by, max(3, int(6 * scale_factor)), bh)
        ctx.fill()
        ctx.set_source_rgba(0.98, 0.98, 0.96, 1.0)
        ctx.move_to(bx + int(16 * scale_factor), by + font_sz + int(6 * scale_factor))
        ctx.show_text(citation_text)
        ctx.restore()

    if not lines:
        return None

    ctx.save()
    ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    font_sz = int((44 if aspect == "9:16" else 42) * scale_factor)
    ctx.set_font_size(font_sz)

    safe_w = (w - m_left - m_right) if aspect == "9:16" else (w - int(220 * scale_factor))
    line_h = int(font_sz * 1.28)
    total_h = len(lines) * line_h + int(24 * scale_factor)

    safe_center_x = (m_left + (w - m_right)) * 0.5 if aspect == "9:16" else w * 0.5
    if aspect == "9:16":
        box_bottom = h - m_bottom - int(22 * scale_factor)
        box_top = box_bottom - total_h
    else:
        box_bottom = h - int(44 * scale_factor)
        box_top = box_bottom - total_h

    max_line_w = max(ctx.text_extents(ln).width for ln in lines)
    box_w = min(safe_w - int(16 * scale_factor), max_line_w + int(44 * scale_factor))
    box_left = int(safe_center_x - box_w * 0.5)
    box_right = int(box_left + box_w)

    ctx.set_source_rgba(0.08, 0.08, 0.10, 0.78)
    ctx.rectangle(box_left, box_top, box_w, total_h)
    ctx.fill()

    for idx, line in enumerate(lines):
        ext = ctx.text_extents(line)
        tx = safe_center_x - ext.width * 0.5
        ty = box_top + int(14 * scale_factor) + (idx + 1) * font_sz + idx * (line_h - font_sz)
        ctx.move_to(tx, ty)
        ctx.text_path(line)
        ctx.set_source_rgba(0.07, 0.07, 0.09, 1.0)
        ctx.set_line_width(7.0 * scale_factor)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.stroke_preserve()
        ctx.set_source_rgba(1.0, 0.97, 0.86, 1.0)
        ctx.fill()

    ctx.restore()
    caption_bbox = (box_left, int(box_top), box_right, int(box_bottom))
    return caption_bbox


def _compute_camera_transform(
    shot: ShotSpec,
    aspect: str,
    local_t: float,
    shot_dur: float,
) -> tuple[float, float, float]:
    """Single-source dual-camera framing (16:9 two-shots vs 9:16 dynamic speaker re-blocking)."""
    progress = min(1.0, max(0.0, local_t / max(0.001, shot_dur)))

    if aspect == "16:9":
        if shot.shot_size in ("wide", "two_shot", "cutaway"):
            return (960.0, 540.0, 1.0 + 0.03 * progress)
        if shot.shot_size in ("medium", "medium_closeup"):
            target_x = 640.0 if shot.actor_id == "char_vance" else 1280.0
            return (target_x, 515.0, 1.24 + 0.05 * progress)
        if shot.shot_size == "closeup":
            target_x = 590.0 if shot.actor_id == "char_vance" else 1330.0
            return (target_x, 485.0, 1.48 + 0.06 * progress)
        target_x = 575.0 if shot.actor_id == "char_vance" else 1345.0
        return (target_x, 465.0, 1.85 + 0.12 * progress)

    if shot.framing_9x16_mode == "cutaway_full" or shot.shot_size == "cutaway":
        return (960.0, 520.0, 0.72 + 0.04 * progress)

    if shot.framing_9x16_mode == "focus_speaker":
        target_x = 580.0 if shot.actor_id == "char_vance" else 1340.0
    elif shot.framing_9x16_mode == "focus_reactor":
        target_x = 1340.0 if shot.actor_id == "char_vance" else 580.0
    else:
        target_x = 580.0 + (1340.0 - 580.0) * progress

    if shot.shot_size == "ecu":
        return (target_x, 465.0, 1.50 + 0.12 * progress)
    if shot.shot_size in ("closeup", "medium_closeup"):
        return (target_x, 505.0, 1.22 + 0.06 * progress)
    return (target_x, 535.0, 1.05 + 0.04 * progress)


def _blink_state_for_frame(actor_id: str, frame_idx: int, expression_id: str) -> str:
    if expression_id == "wide_shock":
        return "open"
    period = 84 if actor_id == "char_vance" else 74
    offset = 22 if actor_id == "char_vance" else 41
    phase = (frame_idx + offset) % period
    if phase in (0, 3):
        return "half"
    if phase in (1, 2):
        return "closed"
    return "open"


def render_episode_aspect(
    storyboard: StoryboardXSheet,
    script: ApprovedScript,
    style_pack: StylePack,
    audio_visemes: dict[str, Any],
    master_audio_wav: Path,
    output_mp4: Path,
    contact_sheet_png: Path,
    aspect: str = "9:16",
    animatic_mode: bool = False,
) -> RenderOutput:
    """Deterministically render frames and pipe BGRA straight into FFmpeg (zero temp PNGs)."""
    base_fps = storyboard.fps
    fps = 8 if animatic_mode else base_fps
    scale_factor = 0.5 if animatic_mode else 1.0

    base_w, base_h = (1080, 1920) if aspect == "9:16" else (1920, 1080)
    width, height = int(base_w * scale_factor), int(base_h * scale_factor)
    total_sec = max(s.end_sec for s in storyboard.shots)
    total_frames = int(math.ceil(total_sec * fps))

    beat_dialogue = {b.beat_id: b.dialogue for b in script.beats}
    viseme_frames: list[dict[str, str]] = audio_visemes.get("frames", [])

    hud = storyboard.hud_safe_zone_9x16
    hud_margins = (hud.margin_top_px, hud.margin_bottom_px, hud.margin_right_px, hud.margin_left_px)

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    contact_sheet_png.parent.mkdir(parents=True, exist_ok=True)

    # Native C-speed FFmpeg analog grain filter (5x faster than Python NumPy per-frame grain!)
    vf_args = (
        ["-vf", "noise=alls=3:allf=t"]
        if (not animatic_mode and style_pack.shading.paper_grain_opacity > 0)
        else []
    )
    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-loglevel", "error",
        "-f", "rawvideo",
        "-pix_fmt", "bgra",
        "-s", f"{width}x{height}",
        "-r", str(fps),
        "-i", "-",
        "-i", str(master_audio_wav),
        "-map", "0:v:0",
        "-map", "1:a:0",
        *vf_args,
        "-c:v", "libx264",
        "-preset", "veryfast" if not animatic_mode else "ultrafast",
        "-crf", "20" if not animatic_mode else "26",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(output_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    ctx = cairo.Context(surface)

    sample_indices = {
        int(((s.start_sec + s.end_sec) * 0.5) * fps): s.shot_id for s in storyboard.shots
    }
    sampled_images: list[tuple[str, Image.Image]] = []
    caption_boxes: list[tuple[int, int, int, int]] = []

    actor_state = {
        "char_vance": {"pose": "stand_neutral", "expr": "smug_smirk"},
        "char_marv": {"pose": "stand_neutral", "expr": "neutral"},
    }

    try:
        for f_idx in range(total_frames):
            t_sec = f_idx / float(fps)
            base_f_idx = int(t_sec * base_fps)

            shot = storyboard.shots[-1]
            for s in storyboard.shots:
                if s.start_sec <= t_sec < s.end_sec:
                    shot = s
                    break

            local_t = t_sec - shot.start_sec
            shot_dur = shot.end_sec - shot.start_sec
            local_base_frame = int(local_t * base_fps)

            if shot.actor_id in actor_state:
                if shot.pose_id:
                    actor_state[shot.actor_id]["pose"] = shot.pose_id
                if shot.expression_id:
                    actor_state[shot.actor_id]["expr"] = shot.expression_id
            if shot.actor_id == "char_vance" and shot.beat_id == "b3_twist_rule":
                actor_state["char_marv"]["expr"] = "wide_shock"
                actor_state["char_marv"]["pose"] = "double_take_recoil"
            elif shot.actor_id == "char_marv" and shot.beat_id == "b4_comedy_pause":
                actor_state["char_vance"]["expr"] = "smug_smirk"

            ink = InkStyleContext(
                episode_seed=storyboard.episode_id,
                frame_idx=base_f_idx,
                outer_px=style_pack.stroke.outer_silhouette_px,
                inner_px=style_pack.stroke.inner_detail_px,
                wrinkle_px=style_pack.stroke.wrinkle_crease_px,
                boil_enabled=(not animatic_mode) and style_pack.line_boil.enabled,
                boil_cadence=style_pack.line_boil.cadence_frames,
                boil_amp_px=style_pack.line_boil.amplitude_px,
                ink_hex=style_pack.palette_hex.get("ink_primary", "#18181B"),
                shadow_opacity=style_pack.shading.shadow_opacity,
            )

            cam_x, cam_y, zoom = _compute_camera_transform(shot, aspect, local_t, shot_dur)
            base_scale = height / 1080.0
            eff_scale = base_scale * zoom
            parallax_x = (960.0 - cam_x) * 0.15

            ctx.save()
            ctx.set_source_rgb(0.08, 0.08, 0.10)
            ctx.rectangle(0, 0, width, height)
            ctx.fill()

            canvas_cx = width * 0.5
            canvas_cy = height * (0.44 if aspect == "9:16" else 0.50)
            ctx.translate(canvas_cx, canvas_cy)
            ctx.scale(eff_scale, eff_scale)
            ctx.translate(-cam_x, -cam_y)

            # 1. Far + Mid Background
            draw_background(
                ctx=ctx,
                ink=ink,
                bg_asset_id=shot.background_asset_id,
                width=1920,
                height=1080,
                time_sec=t_sec,
                parallax_x=parallax_x,
            )

            # 2. Characters standing behind desk
            if shot.shot_size != "cutaway":
                v_map = viseme_frames[base_f_idx] if base_f_idx < len(viseme_frames) else {}
                for actor_id, base_x, facing in (
                    ("char_vance", 560.0, 1),
                    ("char_marv", 1360.0, -1),
                ):
                    vis = v_map.get(actor_id, "X") if not animatic_mode else "X"
                    is_active = shot.actor_id == actor_id
                    smear_now = (
                        (not animatic_mode)
                        and is_active
                        and bool(shot.smear_transition)
                        and local_base_frame in (0, 1)
                    )
                    squash_x, squash_y = 1.0, 1.0
                    if is_active and not animatic_mode and local_base_frame in (2, 3):
                        squash_x, squash_y = 0.96, style_pack.timing.overshoot_ratio
                    elif is_active and not animatic_mode and local_base_frame == 4:
                        squash_x, squash_y = 1.02, 0.98

                    nod = 0.0
                    if is_active and vis != "X" and not animatic_mode:
                        nod = math.sin(base_f_idx * 0.55) * 2.4

                    blink = _blink_state_for_frame(
                        actor_id, base_f_idx, actor_state[actor_id]["expr"]
                    )
                    draw_character(
                        ctx=ctx,
                        ink=ink,
                        actor_id=actor_id,
                        x=base_x,
                        y=800.0,
                        scale=1.08,
                        facing=facing,
                        pose_id=actor_state[actor_id]["pose"],
                        expression_id=actor_state[actor_id]["expr"],
                        viseme=vis,
                        blink_state=blink,
                        smear_active=smear_now,
                        squash_x=squash_x,
                        squash_y=squash_y,
                        head_nod_deg=nod,
                    )

            # 3. Foreground counter desk IN FRONT of characters
            draw_foreground(
                ctx=ctx,
                ink=ink,
                bg_asset_id=shot.background_asset_id,
                width=1920,
                height=1080,
                parallax_x=parallax_x,
            )

            ctx.restore()

            # 4. Screen-space time-paced HUD Safe-Zone Captions & E-E-A-T Citations
            dialogue = beat_dialogue.get(shot.beat_id, "")
            paced_lines = _paced_caption_lines(dialogue, local_t, shot_dur, aspect)
            bbox = _draw_safe_caption_and_citation(
                ctx=ctx,
                w=width,
                h=height,
                aspect=aspect,
                lines=paced_lines,
                citation_text=shot.citation_overlay,
                hud_margins=hud_margins,
                scale_factor=scale_factor,
            )
            if bbox is not None:
                caption_boxes.append(bbox)

            if animatic_mode:
                ctx.save()
                ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                ctx.set_font_size(16)
                ctx.set_source_rgba(0.95, 0.25, 0.20, 0.9)
                ctx.move_to(20, 32)
                ctx.show_text(f"ANIMATIC | {shot.shot_id} | {t_sec:05.2f}s")
                ctx.restore()

            surface.flush()
            raw_bytes = bytes(surface.get_data())
            proc.stdin.write(raw_bytes)

            if f_idx in sample_indices:
                arr_view = np.frombuffer(raw_bytes, dtype=np.uint8).reshape((height, width, 4))
                rgb_arr = arr_view[:, :, [2, 1, 0]]
                sampled_images.append((sample_indices[f_idx], Image.fromarray(rgb_arr)))
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg pipe exited with status {ret} while rendering {output_mp4}")

    _build_contact_sheet(sampled_images, contact_sheet_png, aspect)
    return RenderOutput(
        video_path=output_mp4,
        contact_sheet_path=contact_sheet_png,
        frame_count=total_frames,
        width=width,
        height=height,
        fps=fps,
        caption_boxes=caption_boxes,
    )


def _build_contact_sheet(
    samples: list[tuple[str, Image.Image]], output_png: Path, aspect: str
) -> None:
    if not samples:
        return
    cols = 3 if len(samples) >= 3 else len(samples)
    rows = math.ceil(len(samples) / cols)
    thumb_w, thumb_h = (360, 640) if aspect == "9:16" else (480, 270)
    pad = 16
    sheet = Image.new("RGB", (cols * (thumb_w + pad) + pad, rows * (thumb_h + pad) + pad), (20, 20, 24))
    for idx, (_shot_id, img) in enumerate(samples):
        r, c = divmod(idx, cols)
        resized = img.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        sheet.paste(resized, (pad + c * (thumb_w + pad), pad + r * (thumb_h + pad)))
    sheet.save(output_png)
