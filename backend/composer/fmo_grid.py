"""Frontier Molecular Orbital (FMO) multi-panel publication figure composer."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.composer.background import build_background, is_dark_background
from backend.models import BackgroundSpec


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = ("arialbd.ttf", "DejaVuSans-Bold.ttf", "arial.ttf") if bold else ("arial.ttf", "DejaVuSans.ttf")
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def shared_crop_rgba_panels(images: list[Image.Image], pad: int = 24) -> list[Image.Image]:
    """Crop every RGBA panel to the UNION non-transparent bounding box so scale stays identical."""
    if not images:
        return []
    w, h = images[0].size
    x0, y0, x1, y1 = w, h, 0, 0
    found = False
    for img in images:
        arr = np.asarray(img.convert("RGBA"))
        ys, xs = np.where(arr[..., 3] > 6)
        if len(xs) == 0:
            continue
        found = True
        x0 = min(x0, int(xs.min()))
        y0 = min(y0, int(ys.min()))
        x1 = max(x1, int(xs.max()) + 1)
        y1 = max(y1, int(ys.max()) + 1)

    if not found:
        return [img.convert("RGBA") for img in images]

    cx0 = max(0, x0 - pad)
    cy0 = max(0, y0 - pad)
    cx1 = min(w, x1 + pad)
    cy1 = min(h, y1 + pad)
    return [img.convert("RGBA").crop((cx0, cy0, cx1, cy1)) for img in images]


def _fit_panel_to_box(img: Image.Image, box_w: int, box_h: int) -> Image.Image:
    scale = min(box_w / max(img.width, 1), box_h / max(img.height, 1))
    nw = max(1, int(round(img.width * scale)))
    nh = max(1, int(round(img.height * scale)))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    canvas.paste(resized, ((box_w - nw) // 2, (box_h - nh) // 2), resized)
    return canvas


def _panel_caption(panel: dict[str, Any]) -> str:
    label = str(panel.get("label", "MO"))
    e = panel.get("energy_ev")
    if isinstance(e, (int, float)):
        return f"{label} ({e:+.2f} eV)"
    return label


def _draw_double_arrow_v(
    draw: ImageDraw.ImageDraw,
    x: float,
    y_top: float,
    y_bot: float,
    color: tuple[int, int, int, int],
    head: float = 10.0,
    width: int = 3,
) -> None:
    draw.line([(x, y_top + head * 0.5), (x, y_bot - head * 0.5)], fill=color, width=width)
    draw.polygon([(x, y_top), (x - head * 0.65, y_top + head), (x + head * 0.65, y_top + head)], fill=color)
    draw.polygon([(x, y_bot), (x - head * 0.65, y_bot - head), (x + head * 0.65, y_bot - head)], fill=color)


def _draw_double_arrow_h(
    draw: ImageDraw.ImageDraw,
    x_left: float,
    x_right: float,
    y: float,
    color: tuple[int, int, int, int],
    head: float = 10.0,
    width: int = 3,
) -> None:
    draw.line([(x_left + head * 0.5, y), (x_right - head * 0.5, y)], fill=color, width=width)
    draw.polygon([(x_left, y), (x_left + head, y - head * 0.65), (x_left + head, y + head * 0.65)], fill=color)
    draw.polygon([(x_right, y), (x_right - head, y - head * 0.65), (x_right - head, y + head * 0.65)], fill=color)


def compose_fmo_grid(
    panels: list[dict[str, Any]],
    bg_spec: BackgroundSpec,
    *,
    gap_ev: float | None = None,
    layout: Literal["2x2", "ladder"] = "2x2",
    dpi: int = 300,
    title: str | None = None,
) -> Image.Image:
    """Compose frontier molecular orbitals into a unified-scale publication figure."""
    if not panels:
        raise ValueError("compose_fmo_grid requires at least one orbital panel")

    cropped = shared_crop_rgba_panels([p["image"] for p in panels], pad=24)
    cw, ch = cropped[0].size
    cell_size = max(420, min(680, max(cw, ch)))
    aspect = cw / max(ch, 1)
    if aspect >= 1.0:
        box_w = cell_size
        box_h = max(260, int(round(cell_size / aspect)))
    else:
        box_h = cell_size
        box_w = max(260, int(round(cell_size * aspect)))

    fitted = [_fit_panel_to_box(img, box_w, box_h) for img in cropped]
    enriched = [{**p, "fitted": fit} for p, fit in zip(panels, fitted)]

    margin = 40
    caption_h = 46
    title_h = 54 if title else 0
    font_cap = _load_font(24, bold=True)
    font_gap = _load_font(22, bold=True)
    font_title = _load_font(28, bold=True)

    if layout == "2x2" and len(enriched) >= 4:
        # Order: top row = [LUMO, LUMO+1], bottom row = [HOMO, HOMO-1]
        by_label = {str(p["label"]).upper(): p for p in enriched}
        if {"HOMO-1", "HOMO", "LUMO", "LUMO+1"}.issubset(by_label):
            top_row = [by_label["LUMO"], by_label["LUMO+1"]]
            bot_row = [by_label["HOMO"], by_label["HOMO-1"]]
        else:
            half = len(enriched) // 2
            bot_row = enriched[:half]
            top_row = enriched[half : half + 2]

        col_gap = 44
        row_gap = 92  # Dedicated band for ΔE vertical arrow
        total_w = margin * 2 + box_w * 2 + col_gap
        total_h = margin * 2 + title_h + (box_h + caption_h) * 2 + row_gap

        bg = build_background(bg_spec, (total_w, total_h))
        dark = is_dark_background(bg)
        text_col = (241, 245, 249, 255) if dark else (15, 23, 42, 255)
        accent_col = (96, 165, 250, 255) if dark else (31, 78, 121, 255)
        badge_bg = (15, 23, 42, 220) if dark else (255, 255, 255, 235)
        border_col = (71, 85, 105, 180) if dark else (203, 213, 225, 220)

        layer = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        if title:
            draw.text((total_w / 2, margin + title_h * 0.4), title, font=font_title, fill=text_col, anchor="mm")

        y_top = margin + title_h
        y_bot = y_top + box_h + caption_h + row_gap

        for row_idx, (row, ry) in enumerate([(top_row, y_top), (bot_row, y_bot)]):
            for col_idx, item in enumerate(row):
                px = margin + col_idx * (box_w + col_gap)
                layer.paste(item["fitted"], (px, ry), item["fitted"])
                draw.rounded_rectangle([px - 4, ry - 4, px + box_w + 4, ry + box_h + 4], radius=10, outline=border_col, width=2)
                draw.text(
                    (px + box_w / 2, ry + box_h + caption_h * 0.52),
                    _panel_caption(item),
                    font=font_cap,
                    fill=text_col,
                    anchor="mm",
                )

        if gap_ev is not None:
            arrow_x = margin + box_w * 0.5
            ay_top = y_top + box_h + caption_h + 4
            ay_bot = y_bot - 8
            _draw_double_arrow_v(draw, arrow_x, ay_top, ay_bot, accent_col, head=11, width=3)
            gap_text = f"ΔE = {gap_ev:.2f} eV"
            tb = draw.textbbox((0, 0), gap_text, font=font_gap)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            bx0 = arrow_x + 16
            by_mid = 0.5 * (ay_top + ay_bot)
            draw.rounded_rectangle(
                [bx0 - 10, by_mid - th * 0.5 - 8, bx0 + tw + 10, by_mid + th * 0.5 + 8],
                radius=8,
                fill=badge_bg,
                outline=accent_col,
                width=2,
            )
            draw.text((bx0 + tw * 0.5, by_mid), gap_text, font=font_gap, fill=accent_col, anchor="mm")

        return Image.alpha_composite(bg, layer)

    # Horizontal ladder layout (also handles 2, 3, 5, 6 panels cleanly)
    n = len(enriched)
    col_gap = 28
    divider_w = 96 if gap_ev is not None and n >= 2 else 0
    gap_after = max(0, n // 2 - 1)
    for i, item in enumerate(enriched[:-1]):
        if str(item["label"]).upper() == "HOMO" and str(enriched[i + 1]["label"]).upper() == "LUMO":
            gap_after = i
            break

    total_w = margin * 2 + box_w * n + col_gap * (n - 1) + divider_w
    total_h = margin * 2 + title_h + box_h + caption_h + 16
    bg = build_background(bg_spec, (total_w, total_h))
    dark = is_dark_background(bg)
    text_col = (241, 245, 249, 255) if dark else (15, 23, 42, 255)
    accent_col = (96, 165, 250, 255) if dark else (31, 78, 121, 255)
    badge_bg = (15, 23, 42, 220) if dark else (255, 255, 255, 235)
    border_col = (71, 85, 105, 180) if dark else (203, 213, 225, 220)

    layer = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    if title:
        draw.text((total_w / 2, margin + title_h * 0.4), title, font=font_title, fill=text_col, anchor="mm")

    y0 = margin + title_h
    cur_x = margin
    for idx, item in enumerate(enriched):
        layer.paste(item["fitted"], (cur_x, y0), item["fitted"])
        draw.rounded_rectangle([cur_x - 4, y0 - 4, cur_x + box_w + 4, y0 + box_h + 4], radius=10, outline=border_col, width=2)
        draw.text(
            (cur_x + box_w / 2, y0 + box_h + caption_h * 0.56),
            _panel_caption(item),
            font=font_cap,
            fill=text_col,
            anchor="mm",
        )
        cur_x += box_w
        if idx == gap_after and divider_w > 0 and gap_ev is not None:
            mid_x = cur_x + (col_gap + divider_w) * 0.5
            mid_y = y0 + box_h * 0.5
            _draw_double_arrow_h(draw, cur_x + 12, cur_x + col_gap + divider_w - 12, mid_y, accent_col, head=10, width=3)
            gap_text = f"ΔE = {gap_ev:.2f} eV"
            tb = draw.textbbox((0, 0), gap_text, font=font_gap)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            draw.rounded_rectangle(
                [mid_x - tw * 0.5 - 10, mid_y - th - 26, mid_x + tw * 0.5 + 10, mid_y - 12],
                radius=8,
                fill=badge_bg,
                outline=accent_col,
                width=2,
            )
            draw.text((mid_x, mid_y - th * 0.5 - 19), gap_text, font=font_gap, fill=accent_col, anchor="mm")
            cur_x += col_gap + divider_w
        elif idx < n - 1:
            cur_x += col_gap

    return Image.alpha_composite(bg, layer)
