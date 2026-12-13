"""Reusable 3-layer parallax TV cartoon background & foreground kits (full 9:16 + 16:9 bleed)."""

from __future__ import annotations

import math

import cairo

from engine.renderer.ink_style import InkStyleContext, hex_to_rgba


def draw_background(
    ctx: cairo.Context,
    ink: InkStyleContext,
    bg_asset_id: str,
    width: int,
    height: int,
    time_sec: float,
    parallax_x: float = 0.0,
) -> None:
    """Render far + mid layers with generous vertical/horizontal bleed for 9:16 & 16:9 cameras."""
    if bg_asset_id == "bg/game_show_wheel":
        _draw_game_show_wheel(ctx, ink, width, height, time_sec, parallax_x)
    elif bg_asset_id == "bg/receipt_spotlight":
        _draw_receipt_spotlight(ctx, ink, width, height, time_sec, parallax_x)
    else:
        _draw_tax_office_bg(ctx, ink, width, height, time_sec, parallax_x)


def draw_foreground(
    ctx: cairo.Context,
    ink: InkStyleContext,
    bg_asset_id: str,
    width: int,
    height: int,
    parallax_x: float = 0.0,
) -> None:
    """Render foreground layer IN FRONT of characters (e.g., service counter desk)."""
    if bg_asset_id != "bg/tax_office_counter":
        return

    ctx.save()
    ctx.translate(parallax_x * 0.55, 0)
    # Desk top surface
    ink.poly(
        ctx,
        [(-400, 775), (width + 400, 775), (width + 400, 835), (-400, 835)],
        fill_rgba=hex_to_rgba("#A98462"),
        stroke_weight="outer",
        key_offset=200,
    )
    # Desk front body extending with full vertical bleed for 9:16
    ink.poly(
        ctx,
        [(-400, 835), (width + 400, 835), (width + 400, height + 700), (-400, height + 700)],
        fill_rgba=hex_to_rgba("#7E5E42"),
        stroke_weight="outer",
        key_offset=210,
    )
    # Crisp cel under-lip shadow
    ctx.set_source_rgba(0, 0, 0, 0.18)
    ctx.rectangle(-400, 835, width + 800, 26)
    ctx.fill()

    # Desk brass nameplate "AUDIT DESK"
    ink.poly(
        ctx,
        [(870, 788), (1050, 788), (1065, 824), (855, 824)],
        fill_rgba=hex_to_rgba("#3D2B1F"),
        stroke_weight="inner",
        key_offset=220,
    )
    ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    ctx.set_font_size(20)
    ctx.set_source_rgba(*hex_to_rgba("#F2C94C"))
    ctx.move_to(898, 813)
    ctx.show_text("AUDIT DESK")
    ctx.restore()


def _draw_tax_office_bg(
    ctx: cairo.Context,
    ink: InkStyleContext,
    w: int,
    h: int,
    time_sec: float,
    parallax_x: float,
) -> None:
    # Full bleed vertical & horizontal wall gradient
    grad = cairo.LinearGradient(0, -500, 0, h + 500)
    grad.add_color_stop_rgb(0.0, 0.90, 0.92, 0.88)
    grad.add_color_stop_rgb(0.58, 0.83, 0.86, 0.81)
    grad.add_color_stop_rgb(1.0, 0.72, 0.75, 0.70)
    ctx.set_source(grad)
    ctx.rectangle(-500, -500, w + 1000, h + 1200)
    ctx.fill()

    ctx.save()
    ctx.translate(parallax_x * 0.25, 0)

    # Overhead fluorescent light glow cones
    for lx in (420, 960, 1500):
        lg = cairo.RadialGradient(lx, 40, 20, lx, 160, 420)
        lg.add_color_stop_rgba(0.0, 1.0, 0.99, 0.92, 0.45)
        lg.add_color_stop_rgba(1.0, 1.0, 0.99, 0.92, 0.0)
        ctx.set_source(lg)
        ctx.rectangle(lx - 420, -200, 840, 720)
        ctx.fill()
        ink.rounded_rect(
            ctx, lx - 140, 18, 280, 24, 6, fill_rgba=(0.97, 0.98, 0.96, 1.0), stroke_weight="inner"
        )

    # Wainscoting lower wall panel & wooden rail
    ctx.set_source_rgba(*hex_to_rgba("#C7CEBF"))
    ctx.rectangle(-400, 620, w + 800, h)
    ctx.fill()
    for px in range(-220, w + 280, 160):
        ink.rounded_rect(
            ctx, px + 14, 650, 132, 220, 6, fill_rgba=hex_to_rgba("#BCC5B3"), stroke_weight="wrinkle"
        )
    ink.poly(
        ctx,
        [(-400, 610), (w + 400, 610), (w + 400, 632), (-400, 632)],
        fill_rgba=hex_to_rgba("#8D735B"),
        stroke_weight="inner",
        key_offset=10,
    )

    # Left frosted office door
    ink.rounded_rect(ctx, 110, 170, 240, 520, 8, fill_rgba=hex_to_rgba("#9B8067"), stroke_weight="outer")
    ink.rounded_rect(ctx, 136, 205, 188, 250, 6, fill_rgba=hex_to_rgba("#DAE6E8"), stroke_weight="inner")
    ctx.set_source_rgba(1, 1, 1, 0.35)
    ctx.move_to(150, 430)
    ctx.line_to(260, 215)
    ctx.line_to(295, 215)
    ctx.line_to(185, 430)
    ctx.close_path()
    ctx.fill()
    ink.ellipse(ctx, 320, 470, 11, 11, fill_rgba=hex_to_rgba("#D4AF37"), stroke_weight="inner", key_offset=20)

    # Center-left bureaucratic poster ("FORM 1040")
    ink.rounded_rect(ctx, 470, 195, 260, 310, 6, fill_rgba=hex_to_rgba("#4A3F35"), stroke_weight="outer")
    ink.rounded_rect(ctx, 486, 211, 228, 278, 3, fill_rgba=hex_to_rgba("#F7F3E8"), stroke_weight="inner")
    ctx.set_source_rgba(*hex_to_rgba("#B83227"))
    ctx.rectangle(498, 225, 204, 42)
    ctx.fill()
    ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    ctx.set_font_size(24)
    ctx.set_source_rgba(1, 1, 1, 1)
    ctx.move_to(522, 254)
    ctx.show_text("FORM 1040")
    ctx.set_source_rgba(*hex_to_rgba("#2B2B2E"))
    ctx.set_font_size(17)
    ctx.move_to(518, 305)
    ctx.show_text("WE ALREADY KNOW")
    ctx.move_to(526, 330)
    ctx.show_text("WHAT YOU OWE.")
    for row in range(4):
        ink.poly(
            ctx,
            [(512, 365 + row * 24), (686 - (row % 2) * 35, 365 + row * 24)],
            stroke_weight="wrinkle",
            closed=False,
            key_offset=30 + row * 3,
        )

    # Wall clock (live ticking second hand)
    ink.ellipse(ctx, 960, 235, 68, 68, fill_rgba=hex_to_rgba("#4B5563"), stroke_weight="outer", key_offset=50)
    ink.ellipse(ctx, 960, 235, 56, 56, fill_rgba=hex_to_rgba("#FAF8F2"), stroke_weight="inner", key_offset=68)
    for tick in range(12):
        ang = tick * math.pi / 6.0
        ink.poly(
            ctx,
            [(960 + 44 * math.cos(ang), 235 + 44 * math.sin(ang)), (960 + 50 * math.cos(ang), 235 + 50 * math.sin(ang))],
            stroke_weight="wrinkle",
            closed=False,
            key_offset=90 + tick,
        )
    sec_ang = -math.pi / 2 + (time_sec % 60.0) * (2 * math.pi / 60.0)
    ink.poly(ctx, [(960, 235), (960 + 26, 220)], stroke_weight="outer", closed=False, key_offset=110)
    ink.poly(ctx, [(960, 235), (960 - 12, 200)], stroke_weight="inner", closed=False, key_offset=112)
    ctx.set_source_rgba(*hex_to_rgba("#D93829"))
    ctx.set_line_width(2.2)
    ctx.move_to(960, 235)
    ctx.line_to(960 + 42 * math.cos(sec_ang), 235 + 42 * math.sin(sec_ang))
    ctx.stroke()

    # Right filing cabinets
    for cx in (1410, 1610):
        ink.rounded_rect(ctx, cx, 260, 175, 470, 6, fill_rgba=hex_to_rgba("#7C888E"), stroke_weight="outer")
        for dr in range(3):
            dy = 282 + dr * 145
            ink.rounded_rect(ctx, cx + 14, dy, 147, 128, 4, fill_rgba=hex_to_rgba("#919EA5"), stroke_weight="inner")
            ink.rounded_rect(ctx, cx + 62, dy + 24, 52, 24, 3, fill_rgba=hex_to_rgba("#F5F2E6"), stroke_weight="wrinkle")
            ink.rounded_rect(ctx, cx + 66, dy + 64, 44, 14, 5, fill_rgba=hex_to_rgba("#4B5358"), stroke_weight="wrinkle")

    ctx.restore()


def _draw_game_show_wheel(
    ctx: cairo.Context,
    ink: InkStyleContext,
    w: int,
    h: int,
    time_sec: float,
    parallax_x: float,
) -> None:
    # Full vertical/horizontal bleed dark satirical game-show stage (no letterbox bars in 9:16!)
    grad = cairo.LinearGradient(0, -600, 0, h + 700)
    grad.add_color_stop_rgb(0.0, 0.08, 0.06, 0.19)
    grad.add_color_stop_rgb(0.65, 0.20, 0.12, 0.36)
    grad.add_color_stop_rgb(1.0, 0.09, 0.05, 0.18)
    ctx.set_source(grad)
    ctx.rectangle(-600, -600, w + 1200, h + 1400)
    ctx.fill()

    cx, cy = w * 0.5 + parallax_x * 0.3, h * 0.48
    ctx.save()
    for i in range(12):
        ang = i * (math.pi / 6.0) + time_sec * 0.28
        ctx.set_source_rgba(1.0, 0.90, 0.45, 0.09)
        ctx.move_to(cx, cy)
        ctx.arc(cx, cy, 1800, ang, ang + 0.16)
        ctx.close_path()
        ctx.fill()
    ctx.restore()

    # Stage floor with full bottom bleed
    ink.poly(
        ctx,
        [(-600, 895), (w + 600, 895), (w + 600, h + 900), (-600, h + 900)],
        fill_rgba=hex_to_rgba("#2B1B42"),
        stroke_weight="outer",
        key_offset=300,
    )

    radius = 330.0
    spin = time_sec * 1.85
    segments = [
        ("PAY $89 FEE", "#E63946"),
        ("AUDIT!", "#F4A261"),
        ("JAIL?", "#2A9D8F"),
        ("TRY AGAIN", "#457B9D"),
        ("LATE FEE", "#E76F51"),
        ("PENALTY", "#9B5DE5"),
        ("UPGRADE+", "#F2B705"),
        ("WRONG!", "#D62828"),
    ]
    n = len(segments)
    step = 2.0 * math.pi / n
    for i, (label, col) in enumerate(segments):
        a0 = spin + i * step
        a1 = a0 + step
        ctx.new_path()
        ctx.move_to(cx, cy)
        ctx.arc(cx, cy, radius, a0, a1)
        ctx.close_path()
        ctx.set_source_rgba(*hex_to_rgba(col))
        ctx.fill_preserve()
        ink.stroke_setup(ctx, "outer")
        ctx.stroke()

        mid_a = (a0 + a1) * 0.5
        ctx.save()
        ctx.translate(cx, cy)
        ctx.rotate(mid_a)
        ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(25)
        ctx.set_source_rgba(1, 1, 1, 1)
        ctx.move_to(108, 9)
        ctx.show_text(label)
        ctx.restore()

    ink.ellipse(ctx, cx, cy, radius + 24, radius + 24, fill_rgba=None, stroke_weight="outer", key_offset=320)
    for b in range(24):
        ang = b * (2 * math.pi / 24)
        bx = cx + (radius + 14) * math.cos(ang)
        by = cy + (radius + 14) * math.sin(ang)
        lit = ((b + int(time_sec * 6)) % 2) == 0
        col = hex_to_rgba("#FFF3B0") if lit else hex_to_rgba("#B58900")
        ink.ellipse(ctx, bx, by, 9, 9, fill_rgba=col, stroke_weight="wrinkle", segments=8, key_offset=350 + b)

    ink.ellipse(ctx, cx, cy, 58, 58, fill_rgba=hex_to_rgba("#18181B"), stroke_weight="outer", key_offset=380)
    ink.ellipse(ctx, cx, cy, 38, 38, fill_rgba=hex_to_rgba("#F2B705"), stroke_weight="inner", key_offset=400)
    wobble = math.sin(time_sec * 24.0) * 8.0
    ink.poly(
        ctx,
        [(cx - 26, cy - radius - 45), (cx + 26, cy - radius - 45), (cx + wobble, cy - radius + 28)],
        fill_rgba=hex_to_rgba("#FF2E63"),
        stroke_weight="outer",
        key_offset=420,
    )


def _draw_receipt_spotlight(
    ctx: cairo.Context,
    ink: InkStyleContext,
    w: int,
    h: int,
    time_sec: float,
    parallax_x: float,
) -> None:
    # Full vertical/horizontal bleed warm spotlight (zero letterbox bars!)
    grad = cairo.RadialGradient(w * 0.5, h * 0.45, 90, w * 0.5, h * 0.5, 1600)
    grad.add_color_stop_rgb(0.0, 0.99, 0.95, 0.85)
    grad.add_color_stop_rgb(1.0, 0.83, 0.74, 0.58)
    ctx.set_source(grad)
    ctx.rectangle(-600, -600, w + 1200, h + 1400)
    ctx.fill()

    cx = w * 0.5 + parallax_x * 0.2
    cy = h * 0.48
    bob = math.sin(time_sec * 4.0) * 6.0
    ctx.save()
    ctx.translate(cx, cy + bob)
    ctx.rotate(-0.025)
    ink.rounded_rect(ctx, -245, -265, 510, 560, 10, fill_rgba=(0, 0, 0, 0.18), stroke_weight=None)
    ink.rounded_rect(ctx, -255, -275, 510, 560, 10, fill_rgba=hex_to_rgba("#FFFDF7"), stroke_weight="outer")

    ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    ctx.set_source_rgba(*hex_to_rgba("#18181B"))
    ctx.set_font_size(34)
    ctx.move_to(-185, -205)
    ctx.show_text("EZ-GUESS TAX PRO")
    ink.poly(ctx, [(-215, -180), (215, -180)], stroke_weight="inner", closed=False, key_offset=500)

    ctx.set_font_size(24)
    rows = [
        ("W-2 Copy & Paste", "$49.00"),
        ("Math IRS Already Did", "$40.00"),
        ("Peace of Mind*", "$0.00"),
    ]
    for idx, (k, v) in enumerate(rows):
        ry = -115 + idx * 62
        ctx.move_to(-205, ry)
        ctx.show_text(k)
        ctx.move_to(115, ry)
        ctx.show_text(v)

    ink.poly(ctx, [(-215, 65), (215, 65)], stroke_weight="outer", closed=False, key_offset=510)
    ctx.set_font_size(40)
    ctx.set_source_rgba(*hex_to_rgba("#D93829"))
    ctx.move_to(-205, 125)
    ctx.show_text("TOTAL:   $89.00")

    # Properly sized red stamp box with generous text padding
    ctx.rotate(-0.10)
    ink.rounded_rect(ctx, -205, 152, 410, 76, 8, fill_rgba=(0.85, 0.22, 0.16, 0.14), stroke_weight="outer")
    ctx.set_font_size(28)
    ctx.set_source_rgba(*hex_to_rgba("#C81E1E"))
    ext = ctx.text_extents("STILL MIGHT AUDIT!")
    ctx.move_to(-ext.width * 0.5, 200)
    ctx.show_text("STILL MIGHT AUDIT!")
    ctx.restore()
