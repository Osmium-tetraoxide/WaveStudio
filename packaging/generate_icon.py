"""Generate crisp WaveStudio application icon (PNG + multi-size Windows ICO)."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "apps" / "desktop" / "build"


def _draw_thick_curve(
    draw: ImageDraw.ImageDraw, pts: list[tuple[float, float]], fill: tuple[int, int, int, int], width: int
) -> None:
    r = width / 2.0
    for i in range(len(pts) - 1):
        draw.line([pts[i], pts[i + 1]], fill=fill, width=width)
    for x, y in pts:
        draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def generate() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    size = 1024  # 4x supersample for buttery antialiasing
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    pad = 48
    badge = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(badge)
    for y in range(size):
        t = y / (size - 1)
        r = int(round(10 + (26 - 10) * t))
        g = int(round(20 + (54 - 20) * t))
        b = int(round(42 + (104 - 42) * t))
        bdraw.line([(0, y), (size, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=216, fill=255)
    img.paste(badge, (0, 0), mask)

    rim = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(rim).rounded_rectangle(
        [pad + 6, pad + 6, size - pad - 6, size - pad - 6],
        radius=210,
        outline=(125, 211, 252, 130),
        width=12,
    )
    img = Image.alpha_composite(img, rim)

    cx, cy = size // 2, size // 2

    # Lobes (+ blue, - warm orange) composited separately for clean speculars
    blue_lobe = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(blue_lobe).ellipse([cx - 340, cy - 230, cx - 16, cy + 94], fill=(37, 136, 224, 235))
    img = Image.alpha_composite(img, blue_lobe)

    blue_spec = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(blue_spec).ellipse([cx - 278, cy - 186, cx - 148, cy - 78], fill=(186, 230, 253, 135))
    img = Image.alpha_composite(img, blue_spec)

    orange_lobe = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(orange_lobe).ellipse([cx + 16, cy - 94, cx + 340, cy + 230], fill=(234, 106, 30, 235))
    img = Image.alpha_composite(img, orange_lobe)

    orange_spec = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(orange_spec).ellipse([cx + 88, cy - 46, cx + 218, cy + 62], fill=(254, 215, 170, 125))
    img = Image.alpha_composite(img, orange_spec)

    # Tilted orbital ring
    ring_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(ring_layer).ellipse([cx - 378, cy - 148, cx + 378, cy + 148], outline=(186, 230, 253, 215), width=26)
    img = Image.alpha_composite(img, ring_layer.rotate(26, resample=Image.Resampling.BICUBIC, center=(cx, cy)))

    # Smooth wavefunction sine curve with round caps
    wave_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    wdraw = ImageDraw.Draw(wave_layer)
    pts = []
    for i in range(220):
        u = i / 219.0
        x = cx - 350 + 700 * u
        env = math.sin(math.pi * u) ** 0.72
        y = cy - 165 * env * math.sin(2.0 * math.pi * u)
        pts.append((x, y))
    _draw_thick_curve(wdraw, pts, (255, 255, 255, 250), width=32)
    img = Image.alpha_composite(img, wave_layer)

    # Central nucleus node
    node_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(node_layer).ellipse(
        [cx - 46, cy - 46, cx + 46, cy + 46],
        fill=(255, 255, 255, 255),
        outline=(29, 78, 216, 235),
        width=12,
    )
    img = Image.alpha_composite(img, node_layer)

    png_256 = img.resize((256, 256), Image.Resampling.LANCZOS)
    png_path = OUT_DIR / "icon.png"
    ico_path = OUT_DIR / "icon.ico"
    png_256.save(png_path, format="PNG")
    png_256.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated: {png_path} ({png_path.stat().st_size} B)")
    print(f"Generated: {ico_path} ({ico_path.stat().st_size} B)")


if __name__ == "__main__":
    generate()
