#!/usr/bin/env python3
"""Studio Model-Sheet Slicer & Border Flood-Fill Alpha Keyer for MXWIN Brand Vault.

Slices Antigravity-generated Turnaround, Expression/Viseme, and Pose/Smear sheets into
clean transparent RGBA sprites (preserving white collars, sclera, teeth, and paper props)
and builds a foreground desk occlusion mask + sprite_catalog.json.
"""

from __future__ import annotations

import json
import shutil
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def _sample_bg_rgb(arr_rgb: np.ndarray) -> np.ndarray:
    """Sample median studio backdrop color from the 4 outer corners of a model sheet."""
    h, w, _ = arr_rgb.shape
    patches = [
        arr_rgb[4:20, 4:20].reshape(-1, 3),
        arr_rgb[4:20, w - 20 : w - 4].reshape(-1, 3),
        arr_rgb[h - 20 : h - 4, 4:20].reshape(-1, 3),
        arr_rgb[h - 20 : h - 4, w - 20 : w - 4].reshape(-1, 3),
    ]
    return np.median(np.vstack(patches), axis=0).astype(np.float32)


def flood_fill_remove_bg(
    crop_img: Image.Image,
    bg_rgb: np.ndarray,
    tolerance: float = 34.0,
    interior_cream_tol: float = 13.0,
) -> Image.Image:
    """Remove exterior studio cream backdrop via border BFS flood-fill without eating white shirts/eyes."""
    rgb = np.array(crop_img.convert("RGB"), dtype=np.float32)
    h, w, _ = rgb.shape
    dist = np.linalg.norm(rgb - bg_rgb[None, None, :], axis=2)

    # Mark pixels eligible for exterior flood-fill (cream backdrop + faint dashed guide lines!)
    # Dashed guide lines on model sheets are light gray-cream around RGB (215..238), never dark ink (<140).
    is_light_guide = (
        (rgb[:, :, 0] > 195)
        & (rgb[:, :, 1] > 190)
        & (rgb[:, :, 2] > 180)
        & (np.max(rgb, axis=2) - np.min(rgb, axis=2) < 28)
    )
    bg_candidate = (dist < tolerance) | is_light_guide

    # BFS from all border pixels
    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        if bg_candidate[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if bg_candidate[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if bg_candidate[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if bg_candidate[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and bg_candidate[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    # Also remove enclosed pockets matching EXACT warm cream backdrop (never paper/collar)
    exact_cream = (dist < 8.0) & (rgb[:, :, 0] - rgb[:, :, 2] >= 7.0)
    enclosed_mask = np.zeros((h, w), dtype=bool)
    enclosed_mask[int(h * 0.45) :, :] = exact_cream[int(h * 0.45) :, :]
    alpha_zero = visited | enclosed_mask

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.where(alpha_zero, 0, 255).astype(np.uint8)

    img_out = Image.fromarray(rgba, mode="RGBA")
    alpha_ch = img_out.split()[3].filter(ImageFilter.GaussianBlur(radius=0.5))
    a_np = np.array(alpha_ch, dtype=np.float32)
    a_np = np.clip((a_np - 45.0) * (255.0 / 210.0), 0, 255).astype(np.uint8)
    img_out.putalpha(Image.fromarray(a_np, mode="L"))
    return img_out


def _find_n_column_bounds(row_rgba: Image.Image, n_cols: int) -> list[tuple[int, int]]:
    """Find exact x-bounds of n_cols sprites in a row using vertical empty-space valleys."""
    alpha = np.array(row_rgba.split()[3]) > 40
    # Ignore bottom 16% (text labels) when finding sprite valleys
    h, w = alpha.shape
    col_density = alpha[: int(h * 0.80), :].sum(axis=0)
    bounds: list[tuple[int, int]] = []
    splits = [0]
    for k in range(1, n_cols):
        approx = int(w * (k / n_cols))
        win_l = max(0, approx - int(w * 0.12))
        win_r = min(w - 1, approx + int(w * 0.12))
        # Pick the minimum-density x coordinate in the valley window
        best_x = win_l + int(np.argmin(col_density[win_l : win_r + 1]))
        splits.append(best_x)
    splits.append(w)
    for k in range(n_cols):
        bounds.append((splits[k], splits[k + 1]))
    return bounds


def _keep_main_components(rgba_img: Image.Image, min_ratio: float = 0.08) -> Image.Image:
    """Keep the main character silhouette (and large smear arcs >= min_ratio), dropping stray edge scraps."""
    arr = np.array(rgba_img, dtype=np.uint8)
    mask = arr[:, :, 3] > 35
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    comp_sizes: dict[int, int] = {}
    cur_label = 0

    for y in range(h):
        for x in range(w):
            if mask[y, x] and labels[y, x] == 0:
                cur_label += 1
                q: deque[tuple[int, int]] = deque([(y, x)])
                labels[y, x] = cur_label
                size = 0
                while q:
                    cy, cx = q.popleft()
                    size += 1
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and labels[ny, nx] == 0:
                            labels[ny, nx] = cur_label
                            q.append((ny, nx))
                comp_sizes[cur_label] = size

    if not comp_sizes:
        return rgba_img
    max_sz = max(comp_sizes.values())
    keep_labels = {lbl for lbl, sz in comp_sizes.items() if sz >= max_sz * min_ratio}
    keep_mask = np.isin(labels, list(keep_labels))
    arr[~keep_mask, 3] = 0
    return Image.fromarray(arr, mode="RGBA")


def _trim_to_main_content(rgba_img: Image.Image, pad: int = 4) -> Image.Image:
    """Drop disconnected border scraps and trim tightly around the main sprite."""
    cleaned = _keep_main_components(rgba_img, min_ratio=0.08)
    alpha = np.array(cleaned.split()[3]) > 35
    ys, xs = np.where(alpha)
    if len(ys) == 0 or len(xs) == 0:
        return cleaned
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(cleaned.height, int(ys.max()) + pad + 1)
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(cleaned.width, int(xs.max()) + pad + 1)
    return cleaned.crop((x0, y0, x1, y1))


def _strip_bottom_text_label(cell_rgba: Image.Image) -> Image.Image:
    """Remove isolated text label row at the bottom of a model-sheet cell."""
    alpha = np.array(cell_rgba.split()[3]) > 40
    row_counts = alpha.sum(axis=1)
    h = len(row_counts)
    scan_start = int(h * 0.78)
    cut_y = h
    in_text = False
    for y in range(h - 1, scan_start, -1):
        if row_counts[y] > 4:
            in_text = True
        elif in_text and row_counts[y] <= 2:
            cut_y = y
            break
    return _trim_to_main_content(cell_rgba.crop((0, 0, cell_rgba.width, cut_y)))


def _create_soft_oval_viseme(crop_img: Image.Image) -> Image.Image:
    """Extract an isolated Preston Blair mouth patch with soft elliptical feathering for seamless facial blending."""
    rgb = crop_img.convert("RGB")
    arr = np.array(rgb, dtype=np.float32)
    h, w, _ = arr.shape
    upper = arr[: int(h * 0.72), :, :]
    dark = (upper[:, :, 0] < 130) & (upper[:, :, 1] < 120) & (upper[:, :, 2] < 120)
    ys, xs = np.where(dark)
    if len(ys) == 0:
        return crop_img.convert("RGBA")

    cy = int((ys.min() + ys.max()) * 0.5)
    cx = int((xs.min() + xs.max()) * 0.5)
    rx = max(24, int((xs.max() - xs.min()) * 0.65) + 12)
    ry = max(16, int((ys.max() - ys.min()) * 0.70) + 10)

    x0, y0 = max(0, cx - rx), max(0, cy - ry)
    x1, y1 = min(w, cx + rx), min(int(h * 0.74), cy + ry)
    patch = rgb.crop((x0, y0, x1, y1)).convert("RGBA")

    pw, ph = patch.size
    mask = Image.new("L", (pw, ph), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((2, 2, pw - 3, ph - 3), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(3.0, min(pw, ph) * 0.12)))
    patch.putalpha(mask)
    return patch


def slice_brand_sheets(
    brand_id: str,
    sheet_paths: dict[str, Path],
    output_dir: Path,
) -> dict[str, Any]:
    """Slice all Loop 1 master sheets for Marv, Agent Vance, and backgrounds into clean RGBA sprites."""
    output_dir.mkdir(parents=True, exist_ok=True)
    catalog: dict[str, Any] = {"brand_id": brand_id, "characters": {}, "backgrounds": {}}

    char_defs = {
        "char_marv": {
            "expr_sheet": sheet_paths["marv_expr"],
            "pose_sheet": sheet_paths["marv_pose"],
            "expr_names": [
                "neutral", "deadpan", "wide_shock", "suspicious",
                "smug", "relieved", "exhausted", "blink",
            ],
            "pose_names": [
                "hands_open_plead", "point_accuse", "double_take_recoil",
                "holding_document", "slumped_defeated", "smear_head_turn_fast",
            ],
            "mouth_rel_on_bust": [0.50, 0.65],
        },
        "char_vance": {
            "expr_sheet": sheet_paths["vance_expr"],
            "pose_sheet": sheet_paths["vance_pose"],
            "expr_names": [
                "neutral", "deadpan", "smug_smirk", "polite_smile",
                "squint_policy", "wide_shock", "annoyed", "blink",
            ],
            "pose_names": [
                "holding_clipboard", "point_fine_print", "lean_in_intense",
                "polite_shrug", "stamp_slam", "smear_head_turn_fast",
            ],
            "mouth_rel_on_bust": [0.50, 0.63],
        },
    }
    viseme_names = ["X", "A", "B", "C", "D", "E", "F", "H"]

    for char_id, cfg in char_defs.items():
        c_dir = output_dir / char_id
        (c_dir / "expressions").mkdir(parents=True, exist_ok=True)
        (c_dir / "visemes").mkdir(parents=True, exist_ok=True)
        (c_dir / "poses").mkdir(parents=True, exist_ok=True)

        char_meta: dict[str, Any] = {
            "expressions": {},
            "visemes": {},
            "poses": {},
            "mouth_rel_on_bust": cfg["mouth_rel_on_bust"],
        }

        # --- Expression & Viseme Sheet ---
        expr_img = Image.open(cfg["expr_sheet"]).convert("RGB")
        ew, eh = expr_img.size
        bg_rgb = _sample_bg_rgb(np.array(expr_img, dtype=np.float32))

        row_bands = [(0.11, 0.445), (0.455, 0.785)]
        for r_idx, (ry0, ry1) in enumerate(row_bands):
            row_crop = expr_img.crop((0, int(ry0 * eh), ew, int(ry1 * eh)))
            row_rgba = flood_fill_remove_bg(row_crop, bg_rgb)
            col_bounds = _find_n_column_bounds(row_rgba, 4)
            for c_idx, (x0, x1) in enumerate(col_bounds):
                ename = cfg["expr_names"][r_idx * 4 + c_idx]
                cell_rgba = row_rgba.crop((x0, 0, x1, row_rgba.height))
                clean = _strip_bottom_text_label(cell_rgba)
                out_p = c_dir / "expressions" / f"{ename}.png"
                clean.save(out_p)
                char_meta["expressions"][ename] = str(out_p.relative_to(output_dir))

        v_col_w = (0.92 * ew) / 8.0
        vx_start = 0.04 * ew
        vy0, vy1 = int(0.81 * eh), int(0.96 * eh)
        for idx, vname in enumerate(viseme_names):
            vx0, vx1 = int(vx_start + idx * v_col_w), int(vx_start + (idx + 1) * v_col_w)
            v_cell = expr_img.crop((vx0, vy0, vx1, vy1))
            v_patch = _create_soft_oval_viseme(v_cell)
            out_v = c_dir / "visemes" / f"{vname}.png"
            v_patch.save(out_v)
            char_meta["visemes"][vname] = str(out_v.relative_to(output_dir))

        # --- Pose & Smear Sheet (valley-split per row!) ---
        pose_img = Image.open(cfg["pose_sheet"]).convert("RGB")
        pw, ph = pose_img.size
        p_bg = _sample_bg_rgb(np.array(pose_img, dtype=np.float32))
        p_rows = [(0.10, 0.54), (0.535, 0.965)]
        for r_idx, (ry0, ry1) in enumerate(p_rows):
            row_crop = pose_img.crop((0, int(ry0 * ph), pw, int(ry1 * ph)))
            row_rgba = flood_fill_remove_bg(row_crop, p_bg)
            col_bounds = _find_n_column_bounds(row_rgba, 3)
            for c_idx, (x0, x1) in enumerate(col_bounds):
                pname = cfg["pose_names"][r_idx * 3 + c_idx]
                cell_rgba = row_rgba.crop((x0, 0, x1, row_rgba.height))
                clean = _strip_bottom_text_label(cell_rgba)
                out_p = c_dir / "poses" / f"{pname}.png"
                clean.save(out_p)
                char_meta["poses"][pname] = str(out_p.relative_to(output_dir))

        catalog["characters"][char_id] = char_meta

    # 2. Prepare Studio Backgrounds + Foreground Desk Mask
    bg_dir = output_dir / "backgrounds"
    bg_dir.mkdir(parents=True, exist_ok=True)

    # Office HR & Policy master + extracted foreground counter desk (bottom 31% with feathered top edge)
    hr_bg = Image.open(sheet_paths["bg_hr_office"]).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    hr_bg_path = bg_dir / "hr_office_bg.png"
    hr_bg.save(hr_bg_path)

    # Build foreground desk occlusion layer strictly over the front counter top & desk props
    fg_arr = np.array(hr_bg, dtype=np.uint8)
    fg_mask = np.zeros((1080, 1920), dtype=np.uint8)
    # Main front wooden counter lip & front body (y=778..1080)
    fg_mask[778:1080, 250:1670] = 255
    # Rotary phone + clipboard rising slightly above y=778 on the right side (x=1090..1525)
    fg_mask[724:780, 1090:1525] = 255
    band = fg_arr[724:780, 1090:1525, :3].astype(np.float32)
    wall_ref = np.array([154.0, 120.0, 88.0], dtype=np.float32)
    is_bg_wood_wall = np.linalg.norm(band - wall_ref, axis=2) < 28.0
    fg_mask[724:768, 1090:1525] = np.where(is_bg_wood_wall[:44, :], 0, 255)
    fg_img = Image.fromarray(fg_arr, mode="RGBA")
    fg_img.putalpha(Image.fromarray(fg_mask, mode="L").filter(ImageFilter.GaussianBlur(radius=0.8)))
    hr_fg_path = bg_dir / "hr_office_fg_desk.png"
    fg_img.save(hr_fg_path)

    # Empty laid-off cubicles cutaway master
    cub_bg = Image.open(sheet_paths["bg_layoff_cubicles"]).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    cub_bg_path = bg_dir / "layoff_cubicles_bg.png"
    cub_bg.save(cub_bg_path)

    catalog["backgrounds"] = {
        "bg/hr_office": {
            "bg": str(hr_bg_path.relative_to(output_dir)),
            "fg": str(hr_fg_path.relative_to(output_dir)),
        },
        "bg/layoff_cubicles": {
            "bg": str(cub_bg_path.relative_to(output_dir)),
            "fg": None,
        },
    }

    cat_path = output_dir / "sprite_catalog.json"
    cat_path.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    return catalog


def build_sprite_qa_sheet(output_dir: Path, catalog: dict[str, Any], qa_png: Path) -> None:
    """Render all sliced transparent sprites over a dark teal checkerboard to verify zero halos/clips."""
    tiles: list[tuple[str, Image.Image]] = []
    for cid, cdata in catalog["characters"].items():
        for name, rel in list(cdata["expressions"].items())[:4]:
            tiles.append((f"{cid}:{name}", Image.open(output_dir / rel).convert("RGBA")))
        for name, rel in list(cdata["poses"].items())[:4]:
            tiles.append((f"{cid}:{name}", Image.open(output_dir / rel).convert("RGBA")))

    cols, rows = 4, 4
    tw, th, pad = 280, 280, 12
    canvas = Image.new("RGBA", (cols * (tw + pad) + pad, rows * (th + pad) + pad), (28, 42, 48, 255))
    # Subtle checkerboard so transparency is immediately visible
    draw = ImageDraw.Draw(canvas)
    for y in range(0, canvas.height, 20):
        for x in range(0, canvas.width, 20):
            if ((x // 20) + (y // 20)) % 2 == 0:
                draw.rectangle((x, y, x + 19, y + 19), fill=(36, 54, 62, 255))

    for idx, (_label, sp) in enumerate(tiles[: cols * rows]):
        r, c = divmod(idx, cols)
        sp_copy = sp.copy()
        sp_copy.thumbnail((tw - 16, th - 16), Image.Resampling.LANCZOS)
        ox = pad + c * (tw + pad) + (tw - sp_copy.width) // 2
        oy = pad + r * (th + pad) + (th - sp_copy.height) // 2
        canvas.alpha_composite(sp_copy, (ox, oy))

    canvas.convert("RGB").save(qa_png)


if __name__ == "__main__":
    artifact_dir = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/73e345dc-cc45-44e3-bc8f-8dc58b01d537"
    )
    repo_root = Path(__file__).resolve().parents[2]
    vault_local = repo_root / "scratch" / "vault_local" / "mxwin_us_01"

    sheets = {
        "marv_expr": artifact_dir / "marv_expression_viseme_sheet_1797150904687.jpg",
        "marv_pose": artifact_dir / "marv_pose_smear_sheet_1797150905025.jpg",
        "vance_expr": artifact_dir / "vance_expression_viseme_sheet_1797153630965.jpg",
        "vance_pose": artifact_dir / "vance_pose_smear_sheet_1797153645084.jpg",
        "bg_hr_office": artifact_dir / "office_counter_bg_master_1797153516297.jpg",
        "bg_layoff_cubicles": artifact_dir / "office_cubicles_empty_bg_master_1797153676113.jpg",
    }
    cat = slice_brand_sheets("mxwin_us_01", sheets, vault_local)
    qa_out = vault_local / "sprite_qa_checkerboard.png"
    build_sprite_qa_sheet(vault_local, cat, qa_out)
    print(json.dumps({"sliced_to": str(vault_local), "qa_sheet": str(qa_out), "characters": list(cat["characters"].keys())}, indent=2))
