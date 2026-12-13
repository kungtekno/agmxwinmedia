"""Clean-room modular 2D TV cartoon character bank (Partial-Replacement Animation, ZERO rigging).

Every body pose is a curated whole-pose vector drawing; facial sockets swap Preston Blair
visemes (X, A-H) and expression sets cleanly; rapid transitions inject smear-frame arcs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cairo

from engine.renderer.ink_style import InkStyleContext, darken_hex, hex_to_rgba, lighten_hex


@dataclass(frozen=True)
class CharacterPalette:
    skin: str
    hair: str
    top: str
    collar: str
    accent: str
    pants: str
    has_glasses: bool
    build: str  # "tall_angular" | "compact_round"


CHARACTER_PALETTES: dict[str, CharacterPalette] = {
    "char_vance": CharacterPalette(
        skin="#F0C7A8",
        hair="#2D2926",
        top="#38414C",
        collar="#F8FAFC",
        accent="#556B2F",
        pants="#23272D",
        has_glasses=True,
        build="tall_angular",
    ),
    "char_marv": CharacterPalette(
        skin="#E8B89A",
        hair="#5C3A24",
        top="#2E5EAA",
        collar="#F4EFE6",
        accent="#D93829",
        pants="#36393F",
        has_glasses=False,
        build="compact_round",
    ),
}


def draw_character(
    ctx: cairo.Context,
    ink: InkStyleContext,
    actor_id: str,
    x: float,
    y: float,
    scale: float = 1.0,
    facing: int = 1,  # 1 = right, -1 = left
    pose_id: str = "stand_neutral",
    expression_id: str = "neutral",
    viseme: str = "X",
    blink_state: str = "open",  # "open" | "half" | "closed"
    smear_active: bool = False,
    squash_x: float = 1.0,
    squash_y: float = 1.0,
    head_nod_deg: float = 0.0,
) -> None:
    """Render a complete clean-room cartoon character at anchor (x, y) (waist/counter base)."""
    pal = CHARACTER_PALETTES.get(actor_id, CHARACTER_PALETTES["char_marv"])

    ctx.save()
    ctx.translate(x, y)
    ctx.scale(facing * scale * squash_x, scale * squash_y)

    # Smear ghost arcs on fast pose/head snap transitions
    if smear_active:
        ctx.save()
        ctx.translate(-22, -4)
        ctx.set_source_rgba(*hex_to_rgba(pal.top, 0.28))
        ctx.arc(0, -185, 86, 0, 2 * math.pi)
        ctx.fill()
        ctx.set_source_rgba(*hex_to_rgba(pal.skin, 0.32))
        ctx.arc(0, -345, 72, 0, 2 * math.pi)
        ctx.fill()
        # Speed arcs
        for sy in (-380, -330, -240, -165):
            ink.stroke_curve(ctx, (-125, sy), (-65, sy - 10), (-15, sy - 4), weight="inner", key_offset=900 + abs(sy))
        ctx.restore()

    # 1. Body Pose Bank (Whole curated replacement drawings — zero skeletal bones!)
    head_offset_x, head_offset_y = _draw_body_pose(ctx, ink, pal, pose_id)

    # 2. Head & Facial Replacement Sockets
    ctx.save()
    ctx.translate(head_offset_x, head_offset_y)
    ctx.rotate(math.radians(head_nod_deg))
    _draw_head_and_face(
        ctx=ctx,
        ink=ink,
        pal=pal,
        expression_id=expression_id,
        viseme=viseme,
        blink_state=blink_state,
        smear_active=smear_active,
    )
    ctx.restore()

    ctx.restore()


def _draw_body_pose(
    ctx: cairo.Context,
    ink: InkStyleContext,
    pal: CharacterPalette,
    pose_id: str,
) -> tuple[float, float]:
    """Draw a complete curated body + arms + hands pose; returns (head_x, head_y) socket anchor."""
    top_fill = hex_to_rgba(pal.top)
    top_shadow = darken_hex(pal.top, 0.78)
    skin_fill = hex_to_rgba(pal.skin)
    skin_shadow = darken_hex(pal.skin, 0.84)
    collar_fill = hex_to_rgba(pal.collar)
    accent_fill = hex_to_rgba(pal.accent)

    is_tall = pal.build == "tall_angular"
    torso_w = 88.0 if is_tall else 96.0
    torso_h = 245.0 if is_tall else 220.0
    lean_x = 0.0
    drop_y = 0.0

    if pose_id == "lean_in_intense":
        lean_x = 24.0
        drop_y = 14.0
    elif pose_id == "double_take_recoil":
        lean_x = -26.0
        drop_y = 6.0
    elif pose_id == "slumped_defeated":
        lean_x = -8.0
        drop_y = 26.0

    # Back arm (drawn behind torso for clean depth)
    if pose_id == "hands_open_plead":
        # Raised open pleading back arm
        ink.smooth_closed(
            ctx,
            [
                (torso_w * 0.45 + lean_x, -torso_h + 45 + drop_y),
                (torso_w + 55 + lean_x, -torso_h + 10 + drop_y),
                (torso_w + 88 + lean_x, -torso_h - 35 + drop_y),
                (torso_w + 60 + lean_x, -torso_h - 50 + drop_y),
                (torso_w + 25 + lean_x, -torso_h + 4 + drop_y),
            ],
            fill_rgba=top_shadow,
            stroke_weight="outer",
            key_offset=1100,
        )
        _draw_cartoon_hand(ctx, ink, torso_w + 82 + lean_x, -torso_h - 48 + drop_y, skin_fill, skin_shadow, gesture="open_up", key_offset=1120)
    elif pose_id == "point_accuse":
        # Extended pointing arm toward viewer/other character
        ink.smooth_closed(
            ctx,
            [
                (torso_w * 0.4 + lean_x, -torso_h + 48 + drop_y),
                (torso_w + 88 + lean_x, -torso_h + 36 + drop_y),
                (torso_w + 90 + lean_x, -torso_h + 74 + drop_y),
                (torso_w * 0.35 + lean_x, -torso_h + 92 + drop_y),
            ],
            fill_rgba=top_shadow,
            stroke_weight="outer",
            key_offset=1130,
        )
        _draw_cartoon_hand(ctx, ink, torso_w + 102 + lean_x, -torso_h + 52 + drop_y, skin_fill, skin_shadow, gesture="point", key_offset=1150)

    # Torso silhouette extending cleanly below counter top (desk draws in front!)
    torso_pts = [
        (-torso_w + lean_x * 0.3, 90),
        (-torso_w * 0.94 + lean_x * 0.85, -torso_h * 0.52 + drop_y),
        (-torso_w * 0.78 + lean_x, -torso_h + 12 + drop_y),
        (0 + lean_x, -torso_h - 4 + drop_y),
        (torso_w * 0.82 + lean_x, -torso_h + 14 + drop_y),
        (torso_w * 0.98 + lean_x * 0.75, -torso_h * 0.48 + drop_y),
        (torso_w * 0.92 + lean_x * 0.3, 90),
    ]
    ink.smooth_closed(ctx, torso_pts, fill_rgba=top_fill, stroke_weight="outer", key_offset=1200)

    # 1-Step Cel Shadow along back side of torso
    shadow_pts = [
        (-torso_w + lean_x * 0.3, 85),
        (-torso_w * 0.94 + lean_x * 0.85, -torso_h * 0.52 + drop_y),
        (-torso_w * 0.78 + lean_x, -torso_h + 14 + drop_y),
        (-torso_w * 0.32 + lean_x, -torso_h + 18 + drop_y),
        (-torso_w * 0.42 + lean_x * 0.6, 85),
    ]
    ink.smooth_closed(ctx, shadow_pts, fill_rgba=top_shadow, stroke_weight=None, key_offset=1220)

    # Collar, Tie / Sweater V-Neck Detail
    neck_x = lean_x + 4
    neck_y = -torso_h + drop_y
    if is_tall:
        ink.poly(
            ctx,
            [(neck_x - 28, neck_y + 4), (neck_x + 34, neck_y + 4), (neck_x + 12, neck_y + 108)],
            fill_rgba=collar_fill,
            stroke_weight="inner",
            key_offset=1240,
        )
        ink.poly(
            ctx,
            [
                (neck_x + 4, neck_y + 18),
                (neck_x + 18, neck_y + 18),
                (neck_x + 24, neck_y + 92),
                (neck_x + 12, neck_y + 114),
                (neck_x + 0, neck_y + 92),
            ],
            fill_rgba=accent_fill,
            stroke_weight="inner",
            key_offset=1250,
        )
        ink.poly(
            ctx,
            [(neck_x - 32, neck_y + 8), (neck_x - 54, neck_y + 62), (neck_x - 20, neck_y + 82), (neck_x + 4, neck_y + 112)],
            fill_rgba=darken_hex(pal.top, 0.88),
            stroke_weight="inner",
            key_offset=1260,
        )
        ink.poly(
            ctx,
            [(neck_x + 36, neck_y + 8), (neck_x + 58, neck_y + 58), (neck_x + 28, neck_y + 78), (neck_x + 14, neck_y + 110)],
            fill_rgba=lighten_hex(pal.top, 1.08),
            stroke_weight="inner",
            key_offset=1270,
        )
    else:
        ink.smooth_closed(
            ctx,
            [
                (neck_x - 38, neck_y + 6),
                (neck_x, neck_y + 34),
                (neck_x + 40, neck_y + 6),
                (neck_x + 28, neck_y - 10),
                (neck_x - 26, neck_y - 10),
            ],
            fill_rgba=collar_fill,
            stroke_weight="inner",
            key_offset=1280,
        )
        ink.stroke_curve(
            ctx,
            (neck_x - 36, neck_y + 14),
            (neck_x, neck_y + 42),
            (neck_x + 38, neck_y + 14),
            weight="inner",
            key_offset=1290,
        )
        ink.stroke_curve(ctx, (-30 + lean_x, -110 + drop_y), (10 + lean_x, -98 + drop_y), (42 + lean_x, -115 + drop_y), weight="wrinkle", key_offset=1295)

    # Neck column with jaw shadow
    ink.rounded_rect(
        ctx, neck_x - 24, neck_y - 44, 48, 56, 14, fill_rgba=skin_fill, stroke_weight="outer"
    )
    ctx.set_source_rgba(*skin_shadow)
    ctx.rectangle(neck_x - 22, neck_y - 42, 44, 22)
    ctx.fill()

    # Foreground arm + prop per curated pose (non-intersecting clean cartoon sleeves)
    if pose_id == "hold_secret_folder":
        ink.poly(
            ctx,
            [
                (-torso_w * 0.72 + lean_x, -torso_h + 45 + drop_y),
                (-torso_w * 0.88 + lean_x, -92 + drop_y),
                (30 + lean_x, -104 + drop_y),
                (34 + lean_x, -140 + drop_y),
                (-46 + lean_x, -132 + drop_y),
                (-torso_w * 0.36 + lean_x, -torso_h + 52 + drop_y),
            ],
            fill_rgba=top_fill,
            stroke_weight="outer",
            key_offset=1300,
        )
        fx, fy = 24 + lean_x, -215 + drop_y
        ink.rounded_rect(ctx, fx, fy, 118, 148, 6, fill_rgba=hex_to_rgba("#E8C872"), stroke_weight="outer")
        ink.rounded_rect(ctx, fx + 12, fy - 14, 48, 18, 4, fill_rgba=hex_to_rgba("#DFB958"), stroke_weight="inner")
        ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(14)
        ctx.set_source_rgba(*hex_to_rgba("#B83227"))
        ctx.move_to(fx + 14, fy + 48)
        ctx.show_text("EXACT")
        ctx.move_to(fx + 14, fy + 68)
        ctx.show_text("AMOUNT")
        ctx.set_font_size(18)
        ctx.set_source_rgba(*hex_to_rgba("#18181B"))
        ctx.move_to(fx + 14, fy + 102)
        ctx.show_text("$?.??")
        _draw_cartoon_hand(ctx, ink, fx + 18, fy + 105, skin_fill, skin_shadow, gesture="grip", key_offset=1330)

    elif pose_id == "hands_open_plead":
        # Clean non-crossing curved sleeve bending forward/up
        ink.poly(
            ctx,
            [
                (-torso_w * 0.78 + lean_x, -torso_h + 42 + drop_y),
                (-torso_w * 1.02 + lean_x, -106 + drop_y),
                (-28 + lean_x, -110 + drop_y),
                (-16 + lean_x, -148 + drop_y),
                (-62 + lean_x, -142 + drop_y),
                (-torso_w * 0.42 + lean_x, -torso_h + 56 + drop_y),
            ],
            fill_rgba=top_fill,
            stroke_weight="outer",
            key_offset=1350,
        )
        _draw_cartoon_hand(ctx, ink, -4 + lean_x, -144 + drop_y, skin_fill, skin_shadow, gesture="open_up", key_offset=1370)

    elif pose_id == "double_take_recoil":
        # Clean shocked hands raised near chest/jaw
        ink.poly(
            ctx,
            [
                (-torso_w * 0.78 + lean_x, -torso_h + 46 + drop_y),
                (-torso_w * 1.04 + lean_x, -108 + drop_y),
                (-18 + lean_x, -124 + drop_y),
                (-6 + lean_x, -162 + drop_y),
                (-60 + lean_x, -148 + drop_y),
                (-torso_w * 0.42 + lean_x, -torso_h + 60 + drop_y),
            ],
            fill_rgba=top_fill,
            stroke_weight="outer",
            key_offset=1390,
        )
        _draw_cartoon_hand(ctx, ink, 8 + lean_x, -162 + drop_y, skin_fill, skin_shadow, gesture="shock_splay", key_offset=1410)

    elif pose_id == "lean_in_intense":
        ink.poly(
            ctx,
            [
                (-torso_w * 0.65 + lean_x, -torso_h + 46 + drop_y),
                (-torso_w * 0.80 + lean_x, -74 + drop_y),
                (58 + lean_x, -52 + drop_y),
                (64 + lean_x, -84 + drop_y),
                (-30 + lean_x, -98 + drop_y),
                (-torso_w * 0.25 + lean_x, -torso_h + 60 + drop_y),
            ],
            fill_rgba=top_fill,
            stroke_weight="outer",
            key_offset=1430,
        )
        _draw_cartoon_hand(ctx, ink, 68 + lean_x, -66 + drop_y, skin_fill, skin_shadow, gesture="clasped", key_offset=1450)

    else:
        ink.poly(
            ctx,
            [
                (-torso_w * 0.74 + lean_x, -torso_h + 44 + drop_y),
                (-torso_w * 0.92 + lean_x, -108 + drop_y),
                (-torso_w * 0.78 + lean_x, 60 + drop_y),
                (-torso_w * 0.42 + lean_x, 60 + drop_y),
                (-torso_w * 0.50 + lean_x, -104 + drop_y),
                (-torso_w * 0.38 + lean_x, -torso_h + 56 + drop_y),
            ],
            fill_rgba=top_fill,
            stroke_weight="outer",
            key_offset=1470,
        )

    return (neck_x + 4, neck_y - 102)


def _draw_cartoon_hand(
    ctx: cairo.Context,
    ink: InkStyleContext,
    hx: float,
    hy: float,
    fill: tuple[float, float, float, float],
    shadow: tuple[float, float, float, float],
    gesture: str,
    key_offset: int,
) -> None:
    ctx.save()
    ctx.translate(hx, hy)
    if gesture == "point":
        ink.smooth_closed(
            ctx,
            [(-18, -12), (48, -14), (52, 0), (14, 4), (18, 22), (-16, 20)],
            fill_rgba=fill,
            stroke_weight="outer",
            key_offset=key_offset,
        )
        ink.stroke_curve(ctx, (2, 4), (10, 10), (16, 8), weight="wrinkle", key_offset=key_offset + 8)
    elif gesture == "open_up":
        ink.smooth_closed(
            ctx,
            [(-18, 12), (-26, -12), (-8, -28), (12, -26), (26, -12), (20, 14)],
            fill_rgba=fill,
            stroke_weight="outer",
            key_offset=key_offset,
        )
        ink.stroke_curve(ctx, (-12, -22), (-10, -4), (-8, 2), weight="wrinkle", key_offset=key_offset + 8)
        ink.stroke_curve(ctx, (6, -22), (6, -4), (4, 2), weight="wrinkle", key_offset=key_offset + 12)
    elif gesture == "shock_splay":
        ink.smooth_closed(
            ctx,
            [(-20, 16), (-32, -16), (-14, -34), (4, -36), (24, -24), (28, 6), (10, 20)],
            fill_rgba=fill,
            stroke_weight="outer",
            key_offset=key_offset,
        )
    else:
        ink.ellipse(ctx, 0, 0, 22, 18, fill_rgba=fill, stroke_weight="outer", segments=12, key_offset=key_offset)
        ink.ellipse(ctx, -4, 4, 14, 10, fill_rgba=shadow, stroke_weight=None, segments=10, key_offset=key_offset + 14)
    ctx.restore()


def _draw_head_and_face(
    ctx: cairo.Context,
    ink: InkStyleContext,
    pal: CharacterPalette,
    expression_id: str,
    viseme: str,
    blink_state: str,
    smear_active: bool,
) -> None:
    skin = hex_to_rgba(pal.skin)
    skin_shadow = darken_hex(pal.skin, 0.85)
    hair = hex_to_rgba(pal.hair)
    hair_hi = lighten_hex(pal.hair, 1.32, 0.55)

    is_tall = pal.build == "tall_angular"

    # Sculpted TV cartoon head contour (3/4 view facing +x)
    if is_tall:
        head_pts = [
            (-54, -76),
            (0, -96),
            (54, -76),
            (62, -20),
            (56, 44),
            (28, 78),
            (-18, 76),
            (-52, 46),
            (-60, -18),
        ]
    else:
        head_pts = [
            (-60, -68),
            (0, -88),
            (58, -68),
            (68, -10),
            (62, 48),
            (26, 76),
            (-24, 74),
            (-60, 44),
            (-68, -12),
        ]

    # Ear (back side)
    ink.ellipse(ctx, -58, 2, 15, 21, fill_rgba=skin, stroke_weight="outer", segments=12, key_offset=1500)
    ink.stroke_curve(ctx, (-62, -6), (-54, 0), (-60, 10), weight="wrinkle", key_offset=1515)

    # Main head fill + outer ink
    ink.smooth_closed(ctx, head_pts, fill_rgba=skin, stroke_weight="outer", key_offset=1520)

    # 1-step cel shadow along back cheek & jaw
    ink.smooth_closed(
        ctx,
        [(-54, -46), (-26, -42), (-32, 42), (12, 68), (-24, 72), (-54, 42)],
        fill_rgba=skin_shadow,
        stroke_weight=None,
        key_offset=1540,
    )

    # Hair silhouette (distinct per character)
    if is_tall:
        # Slicked parted bureaucrat hair
        hair_pts = [
            (-62, -16),
            (-66, -68),
            (-28, -102),
            (32, -104),
            (66, -74),
            (58, -46),
            (20, -64),
            (-26, -54),
            (-48, -22),
        ]
        ink.smooth_closed(ctx, hair_pts, fill_rgba=hair, stroke_weight="outer", key_offset=1560)
        ink.stroke_curve(ctx, (-30, -86), (12, -92), (42, -76), weight="inner", key_offset=1580)
    else:
        # Messy relatable tufts
        hair_pts = [
            (-66, -8),
            (-76, -56),
            (-42, -98),
            (-8, -108),
            (18, -96),
            (52, -102),
            (72, -64),
            (56, -44),
            (24, -64),
            (-16, -58),
            (-48, -30),
        ]
        ink.smooth_closed(ctx, hair_pts, fill_rgba=hair, stroke_weight="outer", key_offset=1560)
        ctx.set_source_rgba(*hair_hi)
        ctx.arc(-6, -80, 16, 0, math.pi)
        ctx.fill()

    # Eyes & Brows (Replacement Expression Socket)
    _draw_eyes_and_brows(ctx, ink, pal, expression_id, blink_state, smear_active)

    # Sculpted Cartoon Nose (overlaps far eye slightly in classic 3/4 TV style)
    if is_tall:
        ink.smooth_closed(
            ctx,
            [(22, -18), (54, 8), (48, 22), (18, 20)],
            fill_rgba=skin,
            stroke_weight="inner",
            key_offset=1620,
        )
    else:
        ink.smooth_closed(
            ctx,
            [(20, -10), (50, 2), (46, 20), (16, 18)],
            fill_rgba=skin,
            stroke_weight="inner",
            key_offset=1620,
        )

    # Preston Blair Viseme Mouth Socket
    _draw_viseme_mouth(ctx, ink, viseme, expression_id)


def _draw_eyes_and_brows(
    ctx: cairo.Context,
    ink: InkStyleContext,
    pal: CharacterPalette,
    expression_id: str,
    blink_state: str,
    smear_active: bool,
) -> None:
    eye_positions = [(4, -18), (42, -18)]
    rx, ry = (16.5, 20.0) if expression_id == "wide_shock" else (14.5, 17.5)

    for idx, (ex, ey) in enumerate(eye_positions):
        if blink_state == "closed":
            ink.stroke_curve(ctx, (ex - rx, ey + 2), (ex, ey + 8), (ex + rx, ey + 2), weight="inner", key_offset=1650 + idx * 10)
            continue

        # Sclera
        ink.ellipse(ctx, ex, ey, rx, ry, fill_rgba=(0.99, 0.99, 0.98, 1.0), stroke_weight="inner", segments=14, key_offset=1660 + idx * 20)

        # Pupil (smaller pinhole pupil on shock!)
        pr = 3.2 if expression_id == "wide_shock" else 4.6
        px_off = 4.0 if not smear_active else 8.0
        ink.ellipse(ctx, ex + px_off, ey + 1.0, pr, pr, fill_rgba=(0.08, 0.08, 0.1, 1.0), stroke_weight=None, segments=10, key_offset=1700 + idx * 12)
        # Eye sparkle
        ctx.set_source_rgba(1, 1, 1, 0.95)
        ctx.arc(ex + px_off + 1.5, ey - 1.2, 1.5, 0, 2 * math.pi)
        ctx.fill()

        # Half-lids for deadpan / smug / half-blink
        lid_ratio = 0.0
        if blink_state == "half":
            lid_ratio = 0.55
        elif expression_id in ("deadpan_half_lidded", "smug_smirk", "exhausted"):
            lid_ratio = 0.44
        elif expression_id == "squint_suspicious":
            lid_ratio = 0.52

        if lid_ratio > 0:
            lid_y = ey - ry + (2 * ry * lid_ratio)
            ink.poly(
                ctx,
                [(ex - rx - 1, ey - ry - 2), (ex + rx + 1, ey - ry - 2), (ex + rx + 1, lid_y), (ex - rx - 1, lid_y)],
                fill_rgba=hex_to_rgba(pal.skin),
                stroke_weight=None,
                key_offset=1730 + idx * 8,
            )
            ink.poly(ctx, [(ex - rx, lid_y), (ex + rx, lid_y)], stroke_weight="inner", closed=False, key_offset=1750 + idx * 4)

        # Tired under-eye line for Marv or exhausted
        if pal.build == "compact_round" or expression_id == "exhausted":
            ink.stroke_curve(ctx, (ex - 9, ey + ry + 5), (ex, ey + ry + 8), (ex + 9, ey + ry + 5), weight="wrinkle", key_offset=1770 + idx * 5)

    # Glasses for Agent Vance (sharp rectangular frames + diagonal shine)
    if pal.has_glasses:
        for idx, (ex, ey) in enumerate(eye_positions):
            ink.rounded_rect(ctx, ex - 19, ey - 18, 38, 34, 4, fill_rgba=(0.85, 0.95, 1.0, 0.14), stroke_weight="inner")
            ctx.set_source_rgba(1, 1, 1, 0.45)
            ctx.set_line_width(2.0)
            ctx.move_to(ex - 12, ey - 10)
            ctx.line_to(ex - 2, ey - 14)
            ctx.stroke()
        ink.poly(ctx, [(23, -20), (24, -20)], stroke_weight="inner", closed=False, key_offset=1790)

    # Eyebrows (huge emotional carrier!)
    brow_y = -44
    if expression_id == "wide_shock":
        ink.stroke_curve(ctx, (-12, brow_y - 10), (4, brow_y - 22), (20, brow_y - 12), weight="outer", key_offset=1800)
        ink.stroke_curve(ctx, (26, brow_y - 12), (42, brow_y - 22), (56, brow_y - 10), weight="outer", key_offset=1810)
    elif expression_id == "smug_smirk":
        ink.stroke_curve(ctx, (-12, brow_y - 4), (4, brow_y - 14), (20, brow_y - 2), weight="outer", key_offset=1800)
        ink.stroke_curve(ctx, (26, brow_y + 2), (42, brow_y - 2), (56, brow_y + 4), weight="outer", key_offset=1810)
    elif expression_id == "squint_suspicious":
        ink.stroke_curve(ctx, (-12, brow_y - 2), (4, brow_y + 4), (20, brow_y + 8), weight="outer", key_offset=1800)
        ink.stroke_curve(ctx, (26, brow_y + 8), (42, brow_y + 2), (56, brow_y - 4), weight="outer", key_offset=1810)
    elif expression_id == "relieved_happy":
        ink.stroke_curve(ctx, (-12, brow_y - 2), (4, brow_y - 12), (20, brow_y - 4), weight="outer", key_offset=1800)
        ink.stroke_curve(ctx, (26, brow_y - 4), (42, brow_y - 12), (56, brow_y - 2), weight="outer", key_offset=1810)
    else:
        # Flat deadpan / neutral brows
        ink.stroke_curve(ctx, (-12, brow_y + 2), (4, brow_y + 1), (20, brow_y + 2), weight="outer", key_offset=1800)
        ink.stroke_curve(ctx, (26, brow_y + 2), (42, brow_y + 1), (56, brow_y + 2), weight="outer", key_offset=1810)


def _draw_viseme_mouth(
    ctx: cairo.Context,
    ink: InkStyleContext,
    viseme: str,
    expression_id: str,
) -> None:
    """Preston Blair Viseme replacement mouth bank (X=closed, A-H=phoneme shapes)."""
    mx, my = 20.0, 44.0
    cavity = hex_to_rgba("#5A1A1E")
    tongue = hex_to_rgba("#D96B6B")
    teeth = (0.98, 0.98, 0.96, 1.0)

    v = viseme.upper()
    if v == "X":
        # Closed mouth shaped by emotional expression
        if expression_id in ("smug_smirk", "relieved_happy"):
            ink.stroke_curve(ctx, (mx - 20, my + 2), (mx + 4, my + 10), (mx + 26, my - 6), weight="inner", key_offset=1850)
        elif expression_id == "wide_shock":
            ink.ellipse(ctx, mx + 2, my + 2, 13, 16, fill_rgba=cavity, stroke_weight="inner", segments=12, key_offset=1850)
        elif expression_id in ("deadpan_half_lidded", "exhausted", "squint_suspicious"):
            ink.stroke_curve(ctx, (mx - 18, my + 2), (mx + 2, my + 1), (mx + 20, my + 4), weight="inner", key_offset=1850)
        else:
            ink.stroke_curve(ctx, (mx - 16, my), (mx + 2, my + 4), (mx + 18, my), weight="inner", key_offset=1850)
        return

    if v in ("A", "D"):
        # Wide open vowel (ah / ai) with teeth strip & tongue
        ry = 18.0 if v == "D" else 13.5
        rx = 22.0 if v == "D" else 19.0
        ink.ellipse(ctx, mx + 2, my + 2, rx, ry, fill_rgba=cavity, stroke_weight="inner", segments=14, key_offset=1860)
        ink.rounded_rect(ctx, mx - rx + 6, my - ry + 3, (rx - 4) * 1.8, 7, 2, fill_rgba=teeth, stroke_weight=None)
        ink.ellipse(ctx, mx + 2, my + ry - 5, rx * 0.62, 5.5, fill_rgba=tongue, stroke_weight=None, segments=10, key_offset=1875)
        # Re-stroke outline crisply
        ink.ellipse(ctx, mx + 2, my + 2, rx, ry, fill_rgba=None, stroke_weight="inner", segments=14, key_offset=1860)
    elif v in ("B", "C"):
        # Teeth / eh / smile consonant shape
        ink.rounded_rect(ctx, mx - 18, my - 7, 38, 16, 6, fill_rgba=teeth, stroke_weight="inner")
        ink.poly(ctx, [(mx - 16, my + 1), (mx + 18, my + 1)], stroke_weight="wrinkle", closed=False, key_offset=1890)
    elif v in ("E", "H"):
        # Rounded O / OO shape
        r = 12.5 if v == "E" else 8.5
        ink.ellipse(ctx, mx + 4, my + 2, r, r * 1.15, fill_rgba=cavity, stroke_weight="inner", segments=12, key_offset=1895)
    elif v in ("F", "G"):
        # Upper teeth biting lower lip (f / v)
        ink.rounded_rect(ctx, mx - 16, my - 5, 34, 10, 4, fill_rgba=teeth, stroke_weight="inner")
        ink.stroke_curve(ctx, (mx - 15, my + 7), (mx + 2, my + 10), (mx + 17, my + 6), weight="inner", key_offset=1910)
    else:
        ink.ellipse(ctx, mx + 2, my + 2, 14, 10, fill_rgba=cavity, stroke_weight="inner", segments=12, key_offset=1920)
