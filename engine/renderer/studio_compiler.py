"""Studio-Grade 2D Sprite Composite Compiler (Partial-Replacement Animation -> FFmpeg Pipe).

Composites Loop 1 sliced transparent RGBA poses, expression busts, Preston Blair viseme mouths,
smear frames, and layered HD backgrounds + foreground desk occlusion at 24fps into 9:16 & 16:9.
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cairo
import numpy as np
from PIL import Image, ImageFilter

from engine.renderer.compiler import (
    RenderOutput,
    _draw_safe_caption_and_citation,
    _paced_caption_lines,
)
from engine.schemas.brand import StylePack
from engine.schemas.episode import ApprovedScript, ShotSpec, StoryboardXSheet


class StudioSpriteBank:
    """Loads sliced Loop 1 Brand Vault sprites into memory for ultra-fast deterministic compositing."""

    def __init__(self, vault_dir: Path) -> None:
        self.vault_dir = vault_dir
        self.catalog = json.loads((vault_dir / "sprite_catalog.json").read_text(encoding="utf-8"))
        self.chars: dict[str, dict[str, Any]] = {}
        self.bgs: dict[str, dict[str, Image.Image | None]] = {}

        for cid, cdata in self.catalog["characters"].items():
            self.chars[cid] = {
                "expressions": {
                    k: Image.open(vault_dir / rel).convert("RGBA")
                    for k, rel in cdata["expressions"].items()
                },
                "visemes": {
                    k: Image.open(vault_dir / rel).convert("RGBA")
                    for k, rel in cdata["visemes"].items()
                },
                "poses": {
                    k: Image.open(vault_dir / rel).convert("RGBA")
                    for k, rel in cdata["poses"].items()
                },
                "mouth_rel": cdata.get("mouth_rel_on_bust", [0.50, 0.64]),
            }

        for bg_id, bdata in self.catalog["backgrounds"].items():
            bg_img = Image.open(vault_dir / bdata["bg"]).convert("RGBA")
            fg_img = (
                Image.open(vault_dir / bdata["fg"]).convert("RGBA")
                if bdata.get("fg")
                else None
            )
            self.bgs[bg_id] = {"bg": bg_img, "fg": fg_img}

    def get_character_sprite(
        self,
        actor_id: str,
        use_bust: bool,
        pose_id: str | None,
        expression_id: str | None,
        viseme: str,
        blink_now: bool,
        smear_now: bool,
    ) -> Image.Image:
        cdata = self.chars[actor_id]
        if smear_now and "smear_head_turn_fast" in cdata["poses"]:
            return cdata["poses"]["smear_head_turn_fast"]

        if use_bust:
            expr_key = "blink" if (blink_now and "blink" in cdata["expressions"]) else (expression_id or "neutral")
            base = cdata["expressions"].get(expr_key) or cdata["expressions"]["neutral"]
            if viseme != "X" and viseme in cdata["visemes"]:
                composed = base.copy()
                v_img = cdata["visemes"][viseme]
                mx = int(composed.width * cdata["mouth_rel"][0])
                my = int(composed.height * cdata["mouth_rel"][1])
                # Scale viseme proportionally to bust width (~26% of head width)
                target_w = max(28, int(composed.width * 0.25))
                scale = target_w / max(1, v_img.width)
                target_h = max(18, int(v_img.height * scale))
                v_scaled = v_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                composed.alpha_composite(v_scaled, (mx - target_w // 2, my - target_h // 2))
                return composed
            return base

        # Full/upper-body curated acting pose
        p_key = pose_id or next(iter(cdata["poses"]))
        return cdata["poses"].get(p_key) or next(iter(cdata["poses"].values()))


def _paste_scaled_rgba(
    canvas: Image.Image,
    sprite: Image.Image,
    anchor_x: int,
    anchor_y_bottom: int,
    target_height: int,
    flip_x: bool = False,
    squash_x: float = 1.0,
    squash_y: float = 1.0,
    jitter_xy: tuple[int, int] = (0, 0),
) -> None:
    """Composite an RGBA sprite anchored at bottom-center (anchor_x, anchor_y_bottom)."""
    w, h = sprite.size
    scale = target_height / max(1, h)
    new_w = max(4, int(w * scale * squash_x))
    new_h = max(4, int(h * scale * squash_y))
    sp = sprite.resize((new_w, new_h), Image.Resampling.LANCZOS)
    if flip_x:
        sp = sp.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    dx = anchor_x - new_w // 2 + jitter_xy[0]
    dy = anchor_y_bottom - new_h + jitter_xy[1]

    # Safely clip paste coordinates if sprite extends slightly outside stage bounds
    src_x0 = max(0, -dx)
    src_y0 = max(0, -dy)
    dst_x0 = max(0, dx)
    dst_y0 = max(0, dy)
    copy_w = min(new_w - src_x0, canvas.width - dst_x0)
    copy_h = min(new_h - src_y0, canvas.height - dst_y0)
    if copy_w <= 0 or copy_h <= 0:
        return
    if src_x0 > 0 or src_y0 > 0 or copy_w < new_w or copy_h < new_h:
        sp = sp.crop((src_x0, src_y0, src_x0 + copy_w, src_y0 + copy_h))
    canvas.alpha_composite(sp, (dst_x0, dst_y0))


def _camera_crop_and_scale(
    stage_16x9: Image.Image,
    shot: ShotSpec,
    aspect: str,
    local_t: float,
    shot_dur: float,
    out_w: int,
    out_h: int,
) -> Image.Image:
    """Single-source dual-camera framing from 1920x1080 studio master stage (zero letterbox bars!)."""
    progress = min(1.0, max(0.0, local_t / max(0.01, shot_dur)))
    sw, sh = stage_16x9.size  # 1920 x 1080

    if aspect == "16:9":
        if shot.shot_size in ("wide", "two_shot", "cutaway"):
            zoom = 1.0 + 0.04 * progress
            cx, cy = sw * 0.5, sh * 0.5
        elif shot.shot_size in ("medium", "medium_closeup"):
            zoom = 1.18 + 0.05 * progress
            cx = (680.0 if shot.actor_id == "char_vance" else 1240.0)
            cy = 485.0
        elif shot.shot_size == "closeup":
            zoom = 1.42 + 0.06 * progress
            cx = (640.0 if shot.actor_id == "char_vance" else 1280.0)
            cy = 460.0
        else:  # ecu
            zoom = 1.72 + 0.10 * progress
            cx = (640.0 if shot.actor_id == "char_vance" else 1280.0)
            cy = 445.0

        cw, ch = sw / zoom, sh / zoom
        x0 = max(0.0, min(sw - cw, cx - cw * 0.5))
        y0 = max(0.0, min(sh - ch, cy - ch * 0.5))
        cropped = stage_16x9.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch)))
        return cropped.resize((out_w, out_h), Image.Resampling.LANCZOS)

    # 9:16 framing (out_w=1080, out_h=1920):
    # For cutaways, compose a clean full-bleed blurred backdrop + sharp centered 16:9 cutaway window
    # (gives crisp full readability of wide banner + cubicles with ZERO black bars!)
    if shot.shot_size == "cutaway" or shot.framing_9x16_mode == "cutaway_full":
        # Full-bleed atmospheric backdrop from zoomed center of the same studio art
        bg_crop_w = int(sh * (9.0 / 16.0))
        bx0 = (sw - bg_crop_w) // 2
        backdrop = stage_16x9.crop((bx0, 0, bx0 + bg_crop_w, sh)).resize((out_w, out_h), Image.Resampling.BILINEAR)
        backdrop = backdrop.filter(ImageFilter.GaussianBlur(radius=14))
        # Slight darken for crisp focal pop
        dark_overlay = Image.new("RGBA", (out_w, out_h), (18, 18, 24, 95))
        backdrop.alpha_composite(dark_overlay)

        # Sharp zoomed panoramic frame centered in the upper-middle safe zone
        zoom = 1.04 + 0.06 * progress
        cw = int(sw / zoom)
        ch = int(sh / zoom)
        cx0 = (sw - cw) // 2
        cy0 = (sh - ch) // 2
        panel = stage_16x9.crop((cx0, cy0, cx0 + cw, cy0 + ch))
        panel_h = int(out_w * (9.0 / 16.0) * 1.18)
        panel_w = int(panel_h * (16.0 / 9.0))
        panel_resized = panel.resize((panel_w, panel_h), Image.Resampling.LANCZOS)
        # Center crop width to out_w so it fills edge-to-edge horizontally
        px0 = (panel_w - out_w) // 2
        panel_edge = panel_resized.crop((px0, 0, px0 + out_w, panel_h))
        backdrop.paste(panel_edge, (0, int(out_h * 0.23)))
        return backdrop

    # Dynamic 9:16 speaker/reactor re-blocking straight from the 1920x1080 studio stage!
    if shot.framing_9x16_mode == "focus_speaker":
        target_x = 640.0 if shot.actor_id == "char_vance" else 1280.0
    elif shot.framing_9x16_mode == "focus_reactor":
        target_x = 1280.0 if shot.actor_id == "char_vance" else 640.0
    else:
        target_x = 640.0 + (1280.0 - 640.0) * progress

    if shot.shot_size == "ecu":
        zoom = 1.35 + 0.08 * progress
    elif shot.shot_size in ("closeup", "medium_closeup"):
        zoom = 1.15 + 0.05 * progress
    else:
        zoom = 1.02 + 0.04 * progress

    ch = sh / zoom
    cw = ch * (9.0 / 16.0)
    x0 = max(0.0, min(sw - cw, target_x - cw * 0.5))
    # Bias slightly upward so character head sits cleanly inside 9:16 HUD safe-zone
    y0 = max(0.0, min(sh - ch, (sh * 0.48) - ch * 0.5))
    cropped = stage_16x9.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch)))
    return cropped.resize((out_w, out_h), Image.Resampling.LANCZOS)


def _deterministic_boil_jitter(seed: str, frame_idx: int, cadence: int = 2, amp: int = 1) -> tuple[int, int]:
    step = frame_idx // max(1, cadence)
    digest = hashlib.blake2b(f"{seed}:{step}".encode("ascii"), digest_size=2).digest()
    jx = (digest[0] % (2 * amp + 1)) - amp
    jy = (digest[1] % (2 * amp + 1)) - amp
    return (jx, jy)


def render_studio_episode_aspect(
    storyboard: StoryboardXSheet,
    script: ApprovedScript,
    style_pack: StylePack,
    vault_dir: Path,
    audio_visemes: dict[str, Any],
    master_audio_wav: Path,
    output_mp4: Path,
    contact_sheet_png: Path,
    aspect: str = "9:16",
    animatic_mode: bool = False,
) -> RenderOutput:
    """Render 24fps studio-grade episode using Loop 1 sliced sprites piped directly into FFmpeg."""
    bank = StudioSpriteBank(vault_dir)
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

    vf_args = (
        ["-vf", "noise=alls=3:allf=t"]
        if (not animatic_mode and style_pack.shading.paper_grain_opacity > 0)
        else []
    )
    ffmpeg_cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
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
        "-crf", "19" if not animatic_mode else "26",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(output_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    sample_indices = {
        int(((s.start_sec + s.end_sec) * 0.5) * fps): s.shot_id for s in storyboard.shots
    }
    sampled_images: list[tuple[str, Image.Image]] = []
    caption_boxes: list[tuple[int, int, int, int]] = []

    actor_state = {
        "char_vance": {"pose": "holding_clipboard", "expr": "polite_smile"},
        "char_marv": {"pose": "holding_document", "expr": "neutral"},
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

            # Build 1920x1080 studio master stage for this frame
            bg_entry = bank.bgs.get(shot.background_asset_id) or next(iter(bank.bgs.values()))
            stage = bg_entry["bg"].copy()

            if shot.shot_size != "cutaway":
                v_map = viseme_frames[base_f_idx] if base_f_idx < len(viseme_frames) else {}
                use_bust_for_active = shot.shot_size in ("closeup", "ecu")

                for actor_id, base_x, flip_x in (
                    ("char_vance", 640, False),
                    ("char_marv", 1280, False),
                ):
                    is_active = shot.actor_id == actor_id
                    vis = v_map.get(actor_id, "X") if not animatic_mode else "X"
                    smear_now = (
                        (not animatic_mode)
                        and is_active
                        and bool(shot.smear_transition)
                        and local_base_frame in (0, 1)
                    )
                    # Natural blink on non-shocked frames
                    period = 82 if actor_id == "char_vance" else 72
                    blink_now = (
                        (not animatic_mode)
                        and actor_state[actor_id]["expr"] != "wide_shock"
                        and ((base_f_idx + (19 if actor_id == "char_vance" else 37)) % period in (0, 1, 2))
                    )
                    use_bust = use_bust_for_active and is_active and (not smear_now)

                    sprite = bank.get_character_sprite(
                        actor_id=actor_id,
                        use_bust=use_bust,
                        pose_id=actor_state[actor_id]["pose"],
                        expression_id=actor_state[actor_id]["expr"],
                        viseme=vis,
                        blink_now=blink_now,
                        smear_now=smear_now,
                    )

                    # Classic overshoot + subtle speaking energy bounce (on 2s!)
                    sx, sy = 1.0, 1.0
                    if is_active and not animatic_mode:
                        if local_base_frame in (2, 3):
                            sx, sy = 0.97, 1.05
                        elif local_base_frame == 4:
                            sx, sy = 1.02, 0.99
                        elif vis != "X":
                            # Subtle 2s vocal emphasis pulse
                            pulse = math.sin((base_f_idx // 2) * 1.1) * 0.015
                            sx, sy = 1.0 - pulse * 0.5, 1.0 + pulse

                    jit = (
                        _deterministic_boil_jitter(f"{storyboard.episode_id}:{actor_id}", base_f_idx, cadence=2, amp=1)
                        if not animatic_mode
                        else (0, 0)
                    )

                    # Anchor cleanly behind the HR & POLICY desk (y=778 top edge)
                    if use_bust:
                        target_h = 560
                        anchor_y = 875
                    else:
                        if actor_id == "char_vance":
                            target_h = 510 if actor_state[actor_id]["pose"] == "polite_shrug" else 565
                            anchor_y = 855
                        else:
                            target_h = 840
                            anchor_y = 1140

                    _paste_scaled_rgba(
                        canvas=stage,
                        sprite=sprite,
                        anchor_x=base_x,
                        anchor_y_bottom=anchor_y,
                        target_height=target_h,
                        flip_x=flip_x,
                        squash_x=sx,
                        squash_y=sy,
                        jitter_xy=jit,
                    )

                # Composite foreground HR & POLICY desk cleanly IN FRONT of both characters!
                if bg_entry.get("fg") is not None:
                    stage.alpha_composite(bg_entry["fg"])  # type: ignore[arg-type]

            # Virtual camera crop & scale to target aspect (9:16 or 16:9)
            frame_rgba = _camera_crop_and_scale(stage, shot, aspect, local_t, shot_dur, width, height)

            # Overlay crisp HUD safe-zone captions & E-E-A-T citation via PyCairo
            # Convert RGBA PIL -> BGRA buffer for Cairo ImageSurface
            arr_rgba = np.array(frame_rgba, dtype=np.uint8)
            arr_bgra = np.ascontiguousarray(arr_rgba[:, :, [2, 1, 0, 3]])
            surface = cairo.ImageSurface.create_for_data(
                arr_bgra, cairo.FORMAT_ARGB32, width, height, width * 4
            )
            ctx = cairo.Context(surface)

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

            surface.flush()
            raw_bytes = arr_bgra.tobytes()
            proc.stdin.write(raw_bytes)

            if f_idx in sample_indices:
                rgb_view = arr_bgra[:, :, [2, 1, 0]]
                sampled_images.append((sample_indices[f_idx], Image.fromarray(rgb_view)))
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg pipe exited with status {ret} while rendering {output_mp4}")

    from engine.renderer.compiler import _build_contact_sheet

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
