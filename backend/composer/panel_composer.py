"""Publication multi-panel figure composer (a)/(b)/(c)/(d) grid exporter."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
import numpy as np
from PIL import Image

from backend.models import PanelComposeRequest

JOURNAL_WIDTH_CM: dict[str, float] = {
    "acs_single": 8.3,
    "acs_double": 17.5,
    "nature_double": 18.3,
    "rsc_double": 17.1,
}


def _resolve_raster_path(p: Path) -> Path:
    if p.suffix.lower() == ".svg":
        png_cand = p.with_suffix(".png")
        if png_cand.is_file():
            return png_cand
        raise ValueError(
            f"拼版暂不支持无配套 PNG 的纯 SVG 文件：{p.name}，请导出 PNG/TIFF 或使用 WaveStudio 2D 图的「+ 拼版」按钮。"
        )
    if not p.is_file():
        raise ValueError(f"找不到子图文件：{p}")
    return p


def _choose_grid(layout: str, count: int) -> tuple[int, int]:
    if layout != "auto":
        r_s, c_s = layout.lower().split("x")
        return int(r_s), int(c_s)
    if count <= 1:
        return 1, 1
    if count == 2:
        return 1, 2
    if count == 3:
        return 1, 3
    if count == 4:
        return 2, 2
    if count <= 6:
        return 2, 3
    if count <= 9:
        return 3, 3
    return 3, 4


def _format_panel_label(index: int, style: str, custom: str | None) -> str:
    if custom is not None and custom.strip() != "":
        return custom.strip()
    if style == "none":
        return ""
    lower = chr(97 + (index % 26))
    upper = chr(65 + (index % 26))
    return {
        "(a)": f"({lower})",
        "a": lower,
        "A": upper,
        "(A)": f"({upper})",
    }.get(style, f"({lower})")


def _hex_rgb_tuple(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def compose_figure_panels(req: PanelComposeRequest, run_dir: Path) -> dict[str, Any]:
    """Compose multiple scientific figures into an aligned publication-grade multi-panel grid."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    bg_rgb = _hex_rgb_tuple(req.background_color)
    bg_hex = req.background_color
    loaded: list[tuple[np.ndarray, str, str | None]] = []

    for idx, item in enumerate(req.items):
        resolved = _resolve_raster_path(Path(item.path))
        img = Image.open(resolved).convert("RGBA")
        canvas = Image.new("RGBA", img.size, (*bg_rgb, 255))
        canvas.alpha_composite(img)
        rgb_arr = np.asarray(canvas.convert("RGB"), dtype=np.uint8)
        lbl = _format_panel_label(idx, req.label_style, item.label)
        cap = item.caption.strip() if (item.caption and item.caption.strip()) else None
        loaded.append((rgb_arr, lbl, cap))

    rows, cols = _choose_grid(req.layout, len(loaded))
    while rows * cols < len(loaded):
        rows += 1

    width_cm = JOURNAL_WIDTH_CM.get(req.journal_preset, 17.5)
    pad_frac = max(0.015, min(0.14, req.padding_px / 650.0))
    has_outside = req.label_position == "top_left_outside" and any(lbl for _, lbl, _ in loaded)
    has_caps = any(cap for _, _, cap in loaded)
    has_title = bool(req.title and req.title.strip())

    # Estimate per-row height from max aspect ratio (h / w) of panels in that row
    cell_w_cm = width_cm * (1.0 - pad_frac * (cols + 1)) / cols
    row_ratios: list[float] = []
    for r in range(rows):
        max_ar = 0.65
        for c in range(cols):
            k = r * cols + c
            if k < len(loaded):
                h_px, w_px = loaded[k][0].shape[:2]
                max_ar = max(max_ar, min(1.85, h_px / max(w_px, 1)))
        row_ratios.append(max_ar)

    height_cm = max(5.5, sum(cell_w_cm * ar for ar in row_ratios) + (1.4 if has_title else 0.6) + (0.9 * rows if (has_outside or has_caps) else 0.4))
    wspace = max(0.06, min(0.28, pad_frac * cols * 1.4))
    hspace = max(0.14 if (has_outside or has_caps) else 0.08, min(0.42, pad_frac * rows * 1.6 + (0.14 if (has_outside or has_caps) else 0.0)))

    top_margin = 0.88 if has_title else (0.93 if has_outside else 0.97)
    bot_margin = 0.08 if has_caps else 0.03
    left_margin = 0.025
    right_margin = 0.975

    font_size = 9.5 if width_cm >= 15 else 8.0

    with plt.rc_context({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": font_size,
        "svg.fonttype": "none",
    }):
        fig = plt.figure(figsize=(width_cm / 2.54, height_cm / 2.54), dpi=req.dpi)
        fig.patch.set_facecolor(bg_hex)
        gs = GridSpec(
            rows,
            cols,
            figure=fig,
            height_ratios=row_ratios,
            left=left_margin,
            right=right_margin,
            top=top_margin,
            bottom=bot_margin,
            wspace=wspace,
            hspace=hspace,
        )

        for k in range(rows * cols):
            r, c = divmod(k, cols)
            ax = fig.add_subplot(gs[r, c])
            ax.set_facecolor(bg_hex)
            if k >= len(loaded):
                ax.axis("off")
                continue
            arr, lbl, cap = loaded[k]
            ax.imshow(arr, interpolation="lanczos")
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_visible(False)

            if lbl:
                if req.label_position == "top_left_outside":
                    ax.text(
                        0.0,
                        1.03,
                        lbl,
                        transform=ax.transAxes,
                        ha="left",
                        va="bottom",
                        fontsize=font_size + 1.5,
                        fontweight="bold",
                        color="#0F172A",
                    )
                else:
                    ax.text(
                        0.025,
                        0.965,
                        lbl,
                        transform=ax.transAxes,
                        ha="left",
                        va="top",
                        fontsize=font_size + 1.5,
                        fontweight="bold",
                        color="#0F172A",
                        bbox=dict(boxstyle="round,pad=0.16", facecolor="white", edgecolor="none", alpha=0.82),
                    )
            if cap:
                ax.text(
                    0.5,
                    -0.04,
                    cap,
                    transform=ax.transAxes,
                    ha="center",
                    va="top",
                    fontsize=max(7.0, font_size - 0.8),
                    color="#334155",
                )

        if has_title and req.title:
            fig.suptitle(req.title.strip(), fontsize=font_size + 2.2, fontweight="bold", y=0.975, color="#0F172A")

        png_path = run_dir / "composed_panel.png"
        pdf_path = run_dir / "composed_panel.pdf"
        svg_path = run_dir / "composed_panel.svg"
        fig.savefig(png_path, format="png", dpi=req.dpi, facecolor=bg_hex)
        fig.savefig(pdf_path, format="pdf", facecolor=bg_hex)
        fig.savefig(svg_path, format="svg", facecolor=bg_hex)
        plt.close(fig)

    return {
        "run_id": run_dir.name,
        "output_dir": str(run_dir),
        "artifacts": {
            "png": str(png_path),
            "pdf": str(pdf_path),
            "svg": str(svg_path),
        },
        "rows": rows,
        "cols": cols,
        "count": len(loaded),
    }
