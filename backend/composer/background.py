"""Five-mode background generator & luminance detector for auto dark/light colorbar text."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from backend.models import BackgroundSpec


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _fit_image(img: Image.Image, target_size: tuple[int, int], fit: str) -> Image.Image:
    tw, th = target_size
    if fit == "stretch":
        return img.resize((tw, th), Image.Resampling.LANCZOS)
    sw, sh = img.size
    if fit == "cover":
        scale = max(tw / sw, th / sh)
        nw, nh = max(tw, int(round(sw * scale))), max(th, int(round(sh * scale)))
        resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw - tw) // 2
        top = (nh - th) // 2
        return resized.crop((left, top, left + tw, top + th))
    # contain
    scale = min(tw / sw, th / sh)
    nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 255))
    canvas.paste(resized, ((tw - nw) // 2, (th - nh) // 2))
    return canvas


def build_background(spec: BackgroundSpec, size: tuple[int, int]) -> Image.Image:
    """Create RGBA background canvas of exact `size` = (width, height)."""
    w, h = size
    if spec.mode == "transparent":
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if spec.mode == "white":
        return Image.new("RGBA", (w, h), (255, 255, 255, 255))
    if spec.mode == "solid":
        rgb = hex_to_rgb(spec.solid_color or "#FFFFFF")
        return Image.new("RGBA", (w, h), (*rgb, 255))
    if spec.mode == "gradient":
        if spec.gradient is None:
            raise ValueError("Background mode 'gradient' requires 'gradient' config.")
        c0 = np.array(hex_to_rgb(spec.gradient.start_color), dtype=np.float32)
        c1 = np.array(hex_to_rgb(spec.gradient.end_color), dtype=np.float32)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        if spec.gradient.type == "radial":
            dx = (xx - (w - 1) * 0.5) / max(w * 0.5, 1.0)
            dy = (yy - (h - 1) * 0.5) / max(h * 0.5, 1.0)
            t = np.clip(np.sqrt(dx * dx + dy * dy) / math.sqrt(2.0), 0.0, 1.0)
        else:
            rad = math.radians(spec.gradient.angle_deg)
            ux = math.sin(rad)
            uy = -math.cos(rad)
            nx = xx / max(w - 1, 1) - 0.5
            ny = yy / max(h - 1, 1) - 0.5
            proj = nx * ux + ny * uy
            pmin, pmax = float(proj.min()), float(proj.max())
            t = np.clip((proj - pmin) / max(pmax - pmin, 1e-6), 0.0, 1.0)
        rgb = (1.0 - t[..., None]) * c0[None, None, :] + t[..., None] * c1[None, None, :]
        alpha = np.full((h, w, 1), 255, dtype=np.uint8)
        arr = np.concatenate([np.clip(rgb, 0, 255).round().astype(np.uint8), alpha], axis=2)
        return Image.fromarray(arr, mode="RGBA")
    if spec.mode == "image":
        if spec.image is None:
            raise ValueError("Background mode 'image' requires 'image' config.")
        p = Path(spec.image.path)
        if not p.is_file():
            raise FileNotFoundError(f"Background image not found: {p}")
        bg = Image.open(p).convert("RGBA")
        bg = _fit_image(bg, (w, h), spec.image.fit)
        if spec.image.blur_px > 0:
            bg = bg.filter(ImageFilter.GaussianBlur(radius=spec.image.blur_px))
        if abs(spec.image.brightness - 1.0) > 1e-3:
            rgb_part = ImageEnhance.Brightness(bg.convert("RGB")).enhance(spec.image.brightness)
            rgb_part.putalpha(bg.getchannel("A"))
            bg = rgb_part
        return bg
    raise ValueError(f"Unsupported background mode: {spec.mode}")


def is_dark_background(bg_rgba: Image.Image) -> bool:
    """Return True if mean perceived luminance of opaque/visible background pixels < 0.5."""
    arr = np.asarray(bg_rgba, dtype=np.float32)
    alpha = arr[..., 3]
    if float(np.mean(alpha)) < 16.0:
        # Transparent background defaults to dark-text (paper embedding)
        return False
    lum = (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]) / 255.0
    return float(np.mean(lum)) < 0.5
