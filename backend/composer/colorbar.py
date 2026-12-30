"""Seamless transparent-RGBA publication Colorbar compositor (zero gradient seam)."""

from __future__ import annotations

from io import BytesIO

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import cm
from matplotlib.colors import Normalize
from PIL import Image

from backend.composer.background import build_background, is_dark_background
from backend.mesh.isosurface import get_colormap
from backend.models import BackgroundSpec, ColorbarSpec


def render_colorbar_rgba(
    vmin: float,
    vmax: float,
    spec: ColorbarSpec,
    *,
    colormap: str = "RWB",
    target_length_px: int = 1000,
    dpi: int = 300,
    dark_text: bool = True,
) -> Image.Image:
    """Render a transparent-background RGBA colorbar strip with crisp vector-rasterized ticks."""
    cmap = get_colormap(colormap)
    text_color = "#111827" if dark_text else "#F3F4F6"
    orientation = "vertical" if spec.position == "right" else "horizontal"
    length_in = max(3.0, target_length_px / float(dpi))

    if orientation == "vertical":
        fig = plt.figure(figsize=(1.35, length_in), dpi=dpi, facecolor="none")
        ax = fig.add_axes([0.10, 0.14, 0.17, 0.72], facecolor="none")
    else:
        fig = plt.figure(figsize=(length_in, 1.05), dpi=dpi, facecolor="none")
        ax = fig.add_axes([0.14, 0.56, 0.72, 0.22], facecolor="none")

    sm = cm.ScalarMappable(norm=Normalize(vmin=vmin, vmax=vmax), cmap=cmap)
    cb = fig.colorbar(sm, cax=ax, orientation=orientation)
    cb.outline.set_edgecolor(text_color)
    cb.outline.set_linewidth(0.85)

    ticks = np.linspace(vmin, vmax, spec.ticks)
    cb.set_ticks(ticks)
    labels = [f"{v:+.1f}" if abs(v) > 1e-6 else "0.0" for v in ticks]
    if orientation == "vertical":
        cb.set_ticklabels(labels)
        cb.ax.tick_params(colors=text_color, labelsize=8.5, width=0.85, length=3.5)
        cb.set_label(f"{spec.title} ({spec.unit})" if spec.title else spec.unit,
                     color=text_color, fontsize=9.5, fontweight="bold", labelpad=8)
    else:
        cb.set_ticklabels(labels)
        cb.ax.tick_params(colors=text_color, labelsize=8.5, width=0.85, length=3.5)
        cb.set_label(f"{spec.title} ({spec.unit})" if spec.title else spec.unit,
                     color=text_color, fontsize=9.5, fontweight="bold", labelpad=6)

    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, transparent=True, facecolor="none")
    plt.close(fig)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


def compose_publication_image(
    fg_rgba: Image.Image,
    bg_spec: BackgroundSpec,
    cb_spec: ColorbarSpec | None = None,
    *,
    colormap: str = "RWB",
    vmin: float = -18.83,
    vmax: float = 18.83,
    dpi: int = 300,
    make_square: bool = True,
) -> Image.Image:
    """Alpha-composite foreground molecule and optional transparent colorbar onto ONE unified background."""
    # Optional square framing for molecule
    if make_square:
        side = max(fg_rgba.width, fg_rgba.height) + 40
        mol_canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        mol_canvas.paste(fg_rgba, ((side - fg_rgba.width) // 2, (side - fg_rgba.height) // 2), fg_rgba)
    else:
        mol_canvas = fg_rgba

    use_cb = cb_spec is not None and cb_spec.enabled
    if not use_cb:
        bg = build_background(bg_spec, mol_canvas.size)
        return Image.alpha_composite(bg, mol_canvas)

    assert cb_spec is not None
    # Determine canvas dimensions first so background is generated ONCE seamlessly across entire figure
    probe_cb_w = int(round(1.35 * dpi)) if cb_spec.position == "right" else mol_canvas.width
    probe_cb_h = mol_canvas.height if cb_spec.position == "right" else int(round(1.05 * dpi))
    if cb_spec.position == "right":
        total_w = mol_canvas.width + probe_cb_w
        total_h = mol_canvas.height
    else:
        total_w = mol_canvas.width
        total_h = mol_canvas.height + probe_cb_h

    bg = build_background(bg_spec, (total_w, total_h))

    if cb_spec.text_color_mode == "dark":
        dark_text = True
    elif cb_spec.text_color_mode == "light":
        dark_text = False
    else:
        dark_text = not is_dark_background(bg)

    target_len = mol_canvas.height if cb_spec.position == "right" else mol_canvas.width
    cb_rgba = render_colorbar_rgba(
        vmin, vmax, cb_spec,
        colormap=colormap,
        target_length_px=target_len,
        dpi=dpi,
        dark_text=dark_text,
    )
    if cb_spec.position == "right":
        if cb_rgba.height != total_h:
            new_w = max(1, int(round(cb_rgba.width * total_h / cb_rgba.height)))
            cb_rgba = cb_rgba.resize((new_w, total_h), Image.Resampling.LANCZOS)
        if cb_rgba.width != probe_cb_w:
            total_w = mol_canvas.width + cb_rgba.width
            bg = build_background(bg_spec, (total_w, total_h))
        fg_layer = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
        fg_layer.paste(mol_canvas, (0, 0), mol_canvas)
        fg_layer.paste(cb_rgba, (mol_canvas.width, 0), cb_rgba)
    else:
        if cb_rgba.width != total_w:
            new_h = max(1, int(round(cb_rgba.height * total_w / cb_rgba.width)))
            cb_rgba = cb_rgba.resize((total_w, new_h), Image.Resampling.LANCZOS)
        if cb_rgba.height != probe_cb_h:
            total_h = mol_canvas.height + cb_rgba.height
            bg = build_background(bg_spec, (total_w, total_h))
        fg_layer = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
        fg_layer.paste(mol_canvas, (0, 0), mol_canvas)
        fg_layer.paste(cb_rgba, (0, mol_canvas.height), cb_rgba)

    return Image.alpha_composite(bg, fg_layer)
