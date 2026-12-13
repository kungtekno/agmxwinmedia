"""Grease-Pencil-inspired deterministic ink, line-boil, and cel-shading helpers using PyCairo."""

from __future__ import annotations

import hashlib
import math
from typing import Sequence

import cairo


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    h = hex_color.lstrip("#")
    if len(h) == 6:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return (r / 255.0, g / 255.0, b / 255.0, alpha)
    raise ValueError(f"Invalid hex color: {hex_color}")


def darken_hex(hex_color: str, factor: float = 0.78, alpha: float = 1.0) -> tuple[float, float, float, float]:
    r, g, b, _ = hex_to_rgba(hex_color, 1.0)
    return (r * factor, g * factor, b * factor, alpha)


def lighten_hex(hex_color: str, factor: float = 1.18, alpha: float = 1.0) -> tuple[float, float, float, float]:
    r, g, b, _ = hex_to_rgba(hex_color, 1.0)
    return (min(1.0, r * factor), min(1.0, g * factor), min(1.0, b * factor), alpha)


class InkStyleContext:
    """Deterministic Grease-Pencil ink & cel-shading helper driven by style_pack.json."""

    def __init__(
        self,
        episode_seed: str,
        frame_idx: int,
        outer_px: float = 3.5,
        inner_px: float = 1.8,
        wrinkle_px: float = 1.0,
        boil_enabled: bool = True,
        boil_cadence: int = 2,
        boil_amp_px: float = 0.75,
        ink_hex: str = "#18181B",
        shadow_opacity: float = 0.22,
    ) -> None:
        self.episode_seed = episode_seed
        self.frame_idx = frame_idx
        self.boil_step = frame_idx // max(1, boil_cadence)
        self.outer_px = outer_px
        self.inner_px = inner_px
        self.wrinkle_px = wrinkle_px
        self.boil_enabled = boil_enabled
        self.boil_amp_px = boil_amp_px
        self.ink_rgba = hex_to_rgba(ink_hex, 1.0)
        self.shadow_opacity = shadow_opacity

    def _jitter(self, key: int, x: float, y: float) -> tuple[float, float]:
        if not self.boil_enabled or self.boil_amp_px <= 0.0:
            return (x, y)
        # Fast deterministic pseudo-Perlin jitter stepped on 2s
        raw = f"{self.episode_seed}:{self.boil_step}:{key}:{int(x * 2)}:{int(y * 2)}".encode("ascii")
        digest = hashlib.blake2b(raw, digest_size=4).digest()
        ux = (digest[0] / 255.0) * 2.0 - 1.0
        uy = (digest[1] / 255.0) * 2.0 - 1.0
        return (x + ux * self.boil_amp_px, y + uy * self.boil_amp_px)

    def stroke_setup(self, ctx: cairo.Context, weight: str = "outer", scale: float = 1.0) -> None:
        px = {
            "outer": self.outer_px,
            "inner": self.inner_px,
            "wrinkle": self.wrinkle_px,
        }.get(weight, self.outer_px)
        ctx.set_source_rgba(*self.ink_rgba)
        ctx.set_line_width(px * scale)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)

    def poly(
        self,
        ctx: cairo.Context,
        points: Sequence[tuple[float, float]],
        fill_rgba: tuple[float, float, float, float] | None = None,
        stroke_weight: str | None = "outer",
        closed: bool = True,
        key_offset: int = 0,
        stroke_scale: float = 1.0,
    ) -> None:
        """Draw a Grease-Pencil subdivided polygon with deterministic 2s line boil."""
        if len(points) < 2:
            return
        pts = [self._jitter(key_offset + i, p[0], p[1]) for i, p in enumerate(points)]
        ctx.new_path()
        ctx.move_to(pts[0][0], pts[0][1])
        for i in range(1, len(pts)):
            ctx.line_to(pts[i][0], pts[i][1])
        if closed:
            ctx.close_path()

        if fill_rgba is not None:
            ctx.set_source_rgba(*fill_rgba)
            if stroke_weight is not None:
                ctx.fill_preserve()
            else:
                ctx.fill()
        if stroke_weight is not None:
            self.stroke_setup(ctx, stroke_weight, scale=stroke_scale)
            ctx.stroke()

    def smooth_closed(
        self,
        ctx: cairo.Context,
        points: Sequence[tuple[float, float]],
        fill_rgba: tuple[float, float, float, float] | None = None,
        stroke_weight: str | None = "outer",
        key_offset: int = 0,
        stroke_scale: float = 1.0,
    ) -> None:
        """Draw a smooth closed Catmull-Rom / quadratic-midpoints cartoon shape with line boil."""
        n = len(points)
        if n < 3:
            return
        pts = [self._jitter(key_offset + i, p[0], p[1]) for i, p in enumerate(points)]
        ctx.new_path()
        mid_last = ((pts[-1][0] + pts[0][0]) * 0.5, (pts[-1][1] + pts[0][1]) * 0.5)
        ctx.move_to(mid_last[0], mid_last[1])
        for i in range(n):
            p_curr = pts[i]
            p_next = pts[(i + 1) % n]
            mid = ((p_curr[0] + p_next[0]) * 0.5, (p_curr[1] + p_next[1]) * 0.5)
            # Quadratic Bezier via cubic control points
            cx1 = (mid_last[0] + 2.0 * p_curr[0]) / 3.0
            cy1 = (mid_last[1] + 2.0 * p_curr[1]) / 3.0
            cx2 = (mid[0] + 2.0 * p_curr[0]) / 3.0
            cy2 = (mid[1] + 2.0 * p_curr[1]) / 3.0
            ctx.curve_to(cx1, cy1, cx2, cy2, mid[0], mid[1])
            mid_last = mid
        ctx.close_path()

        if fill_rgba is not None:
            ctx.set_source_rgba(*fill_rgba)
            if stroke_weight is not None:
                ctx.fill_preserve()
            else:
                ctx.fill()
        if stroke_weight is not None:
            self.stroke_setup(ctx, stroke_weight, scale=stroke_scale)
            ctx.stroke()

    def ellipse(
        self,
        ctx: cairo.Context,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        fill_rgba: tuple[float, float, float, float] | None = None,
        stroke_weight: str | None = "outer",
        segments: int = 16,
        key_offset: int = 0,
        stroke_scale: float = 1.0,
    ) -> None:
        pts = [
            (
                cx + rx * math.cos(2.0 * math.pi * i / segments),
                cy + ry * math.sin(2.0 * math.pi * i / segments),
            )
            for i in range(segments)
        ]
        self.smooth_closed(
            ctx,
            pts,
            fill_rgba=fill_rgba,
            stroke_weight=stroke_weight,
            key_offset=key_offset,
            stroke_scale=stroke_scale,
        )

    def stroke_curve(
        self,
        ctx: cairo.Context,
        p0: tuple[float, float],
        p1: tuple[float, float],
        p2: tuple[float, float],
        weight: str = "inner",
        key_offset: int = 0,
        stroke_scale: float = 1.0,
    ) -> None:
        j0 = self._jitter(key_offset, *p0)
        j1 = self._jitter(key_offset + 1, *p1)
        j2 = self._jitter(key_offset + 2, *p2)
        ctx.new_path()
        ctx.move_to(*j0)
        cx1 = (j0[0] + 2.0 * j1[0]) / 3.0
        cy1 = (j0[1] + 2.0 * j1[1]) / 3.0
        cx2 = (j2[0] + 2.0 * j1[0]) / 3.0
        cy2 = (j2[1] + 2.0 * j1[1]) / 3.0
        ctx.curve_to(cx1, cy1, cx2, cy2, j2[0], j2[1])
        self.stroke_setup(ctx, weight, scale=stroke_scale)
        ctx.stroke()

    def rounded_rect(
        self,
        ctx: cairo.Context,
        x: float,
        y: float,
        w: float,
        h: float,
        r: float,
        fill_rgba: tuple[float, float, float, float] | None = None,
        stroke_weight: str | None = "outer",
        stroke_scale: float = 1.0,
    ) -> None:
        r = min(r, w * 0.5, h * 0.5)
        ctx.new_path()
        ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        ctx.close_path()
        if fill_rgba is not None:
            ctx.set_source_rgba(*fill_rgba)
            if stroke_weight is not None:
                ctx.fill_preserve()
            else:
                ctx.fill()
        if stroke_weight is not None:
            self.stroke_setup(ctx, stroke_weight, scale=stroke_scale)
            ctx.stroke()
