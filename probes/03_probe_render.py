"""Probe 3: VMD 2.0 TachyonInternal AO check, dual-render true transparency,
custom backgrounds, Matplotlib publication Colorbar, and Module 6 ACS 2D SVGs.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import cm
from matplotlib.colors import LinearSegmentedColormap, Normalize
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
LOCAL_PATHS = json.loads((ROOT / "probes" / "local_paths.json").read_text(encoding="utf-8"))
VMD_EXE = Path(LOCAL_PATHS["vmd_exe"])
MW_OUT = ROOT / "probes" / "out" / "02_multiwfn"
OUT_DIR = ROOT / "probes" / "out" / "03_render"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

AU_TO_KCAL = 627.5094740631


def tcl_path(p: Path) -> str:
    return p.resolve().as_posix()


def run_vmd_tcl(tcl_content: str, script_path: Path, timeout: int = 120) -> dict:
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text(tcl_content, encoding="utf-8")
    t0 = time.perf_counter()
    proc = subprocess.run(
        [str(VMD_EXE), "-dispdev", "text", "-e", str(script_path)],
        cwd=str(script_path.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
        timeout=timeout,
    )
    dt = time.perf_counter() - t0
    return {
        "returncode": proc.returncode,
        "elapsed_sec": round(dt, 3),
        "stdout_tail": proc.stdout.strip().splitlines()[-12:],
        "stderr_tail": proc.stderr.strip().splitlines()[-10:],
    }


def difference_matte(white_tga: Path, black_tga: Path) -> tuple[Image.Image, dict]:
    """Recover true RGBA image from pure-white and pure-black background renders."""
    iw = np.asarray(Image.open(white_tga).convert("RGB"), dtype=np.float32)
    ib = np.asarray(Image.open(black_tga).convert("RGB"), dtype=np.float32)
    diff = iw - ib  # background contribution * (1 - alpha)
    alpha = np.clip(1.0 - np.mean(diff, axis=2) / 255.0, 0.0, 1.0)
    # Recover un-premultiplied foreground RGB from the black-background render
    safe_a = np.maximum(alpha[..., None], 1e-6)
    fg = np.where(alpha[..., None] > 1e-4, np.clip(ib / safe_a, 0.0, 255.0), 0.0)
    rgba = np.dstack([fg, alpha * 255.0]).round().astype(np.uint8)

    # Diagnostics
    fg_mask = alpha > 0.99
    opaque_diff = np.abs(diff[fg_mask]) if np.any(fg_mask) else np.array([0.0], dtype=np.float32)
    stats = {
        "shape": list(iw.shape[:2]),
        "opaque_pixels": int(np.sum(fg_mask)),
        "semitransparent_pixels": int(np.sum((alpha > 0.02) & (alpha <= 0.99))),
        "transparent_pixels": int(np.sum(alpha <= 0.02)),
        "opaque_mean_abs_diff": round(float(np.mean(opaque_diff)), 4),
        "opaque_max_abs_diff": round(float(np.max(opaque_diff)), 4),
    }
    return Image.fromarray(rgba, mode="RGBA"), stats


def autocrop_rgba(img: Image.Image, pad: int = 36) -> Image.Image:
    arr = np.asarray(img)
    ys, xs = np.where(arr[..., 3] > 6)
    if len(xs) == 0:
        return img
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(img.width, int(xs.max()) + pad + 1)
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(img.height, int(ys.max()) + pad + 1)
    return img.crop((x0, y0, x1, y1))


def make_gradient_bg(size: tuple[int, int], top_rgb: tuple[int, int, int], bot_rgb: tuple[int, int, int]) -> Image.Image:
    w, h = size
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    top = np.array(top_rgb, dtype=np.float32)[None, None, :]
    bot = np.array(bot_rgb, dtype=np.float32)[None, None, :]
    grad = np.repeat((1.0 - t) * top + t * bot, w, axis=1).round().astype(np.uint8)
    return Image.fromarray(grad, mode="RGB").convert("RGBA")


def composite_on_bg(fg_rgba: Image.Image, bg: Image.Image) -> Image.Image:
    if bg.size != fg_rgba.size:
        bg = bg.resize(fg_rgba.size, Image.Resampling.LANCZOS)
    return Image.alpha_composite(bg.convert("RGBA"), fg_rgba).convert("RGB")


def attach_colorbar(
    img_rgb: Image.Image,
    vmin_kcal: float,
    vmax_kcal: float,
    *,
    cmap_name: str = "rwb",
    dark_bg: bool = False,
    bg_rgb: tuple[int, int, int] = (255, 255, 255),
    title: str = "ESP (kcal/mol)",
) -> Image.Image:
    """Attach a crisp 300 DPI Matplotlib colorbar to the right side of the molecule image."""
    if cmap_name == "rwb":
        # Match VMD 'RWB' color scale: min=red (-, electron-rich), mid=white (0), max=blue (+, electron-poor)
        cmap = LinearSegmentedColormap.from_list("vmd_rwb", ["#d62728", "#ffffff", "#1f77b4"])
    else:
        cmap = cm.get_cmap(cmap_name)

    text_color = "#f2f4f8" if dark_bg else "#111827"
    fig_h_in = max(3.5, img_rgb.height / 300.0)
    cbar_w_in = 1.05
    fig = plt.figure(figsize=(cbar_w_in, fig_h_in), dpi=300)
    fig.patch.set_facecolor(np.array(bg_rgb) / 255.0)
    ax = fig.add_axes([0.14, 0.16, 0.22, 0.68])
    norm = Normalize(vmin=vmin_kcal, vmax=vmax_kcal)
    sm = cm.ScalarMappable(norm=norm, cmap=cmap)
    cb = fig.colorbar(sm, cax=ax)
    cb.outline.set_edgecolor(text_color)
    cb.outline.set_linewidth(0.8)
    cb.ax.tick_params(colors=text_color, labelsize=8, width=0.8, length=3.5)
    ticks = np.linspace(vmin_kcal, vmax_kcal, 5)
    cb.set_ticks(ticks)
    cb.set_ticklabels([f"{v:+.1f}" if abs(v) > 1e-6 else "0.0" for v in ticks])
    cb.set_label(title, color=text_color, fontsize=9, fontweight="bold", labelpad=8)

    tmp_cb = OUT_DIR / ("_tmp_cb_dark.png" if dark_bg else "_tmp_cb_white.png")
    fig.savefig(tmp_cb, dpi=300, facecolor=fig.get_facecolor())
    plt.close(fig)

    cb_img = Image.open(tmp_cb).convert("RGB")
    tmp_cb.unlink(missing_ok=True)
    # Match exact height
    if cb_img.height != img_rgb.height:
        cb_w = int(round(cb_img.width * img_rgb.height / cb_img.height))
        cb_img = cb_img.resize((cb_w, img_rgb.height), Image.Resampling.LANCZOS)

    pad_right = 20
    canvas = Image.new("RGB", (img_rgb.width + cb_img.width + pad_right, img_rgb.height), bg_rgb)
    canvas.paste(img_rgb, (0, 0))
    canvas.paste(cb_img, (img_rgb.width + 4, 0))
    return canvas


def run_ao_experiment(ben_pdb: Path) -> dict:
    """Measure opaque foreground pixel shift between white and black backgrounds for AO ON vs OFF."""
    results = {}
    for ao_mode in ["on", "off"]:
        w_tga = OUT_DIR / f"ao_{ao_mode}_white.tga"
        b_tga = OUT_DIR / f"ao_{ao_mode}_black.tga"
        tcl = f"""
display projection Orthographic
display resize 600 600
display depthcue off
display rendermode Normal
display ambientocclusion {ao_mode}
display shadows off
axes location off
stage location off
light 0 on
light 1 on
light 2 off
light 3 off
mol new {{{tcl_path(ben_pdb)}}} type pdb waitfor all
mol delrep 0 top
mol representation CPK 1.0 0.35 32 32
mol color Name
mol material AOShiny
mol addrep top
display resetview
rotate x by 55
rotate y by 25
scale by 1.25
render aasamples TachyonInternal 4
render aosamples TachyonInternal 8
color Display Background white
render TachyonInternal {{{tcl_path(w_tga)}}}
color Display Background black
render TachyonInternal {{{tcl_path(b_tga)}}}
quit
"""
        run_info = run_vmd_tcl(tcl, OUT_DIR / f"_ao_{ao_mode}.tcl")
        iw = np.asarray(Image.open(w_tga).convert("RGB"), dtype=np.float32)
        ib = np.asarray(Image.open(b_tga).convert("RGB"), dtype=np.float32)
        diff = np.abs(iw - ib)
        # Interior opaque pixels: not pure background in white or black, eroded away from edges
        bg_b = np.max(ib, axis=2) < 8
        bg_w = np.min(iw, axis=2) > 247
        fg = ~(bg_b & bg_w)
        # Simple 2px erosion by shifting to exclude anti-aliased silhouette edge
        interior = fg.copy()
        for dy, dx in [(-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1), (-1, 1), (1, -1)]:
            interior &= np.roll(np.roll(fg, dy, axis=0), dx, axis=1)
        int_diff = diff[interior] if np.any(interior) else np.array([0.0], dtype=np.float32)
        results[f"ao_{ao_mode}"] = {
            "vmd": run_info,
            "interior_pixels": int(np.sum(interior)),
            "mean_abs_diff_rgb": round(float(np.mean(int_diff)), 4),
            "p95_abs_diff_rgb": round(float(np.percentile(int_diff, 95)), 4),
            "max_abs_diff_rgb": round(float(np.max(int_diff)), 4),
        }
    return results


def render_homo_scene(ben_pdb: Path, homo_cub: Path, ao_mode: str) -> dict:
    w_tga = OUT_DIR / "homo_white.tga"
    b_tga = OUT_DIR / "homo_black.tga"
    tcl = f"""
display projection Orthographic
display resize 1200 1200
display depthcue off
display ambientocclusion {ao_mode}
display shadows off
axes location off
stage location off
light 0 on
light 1 on
light 2 off
light 3 off
color change rgb 0 0.14 0.45 0.85
color change rgb 3 0.90 0.42 0.10
mol new {{{tcl_path(ben_pdb)}}} type pdb waitfor all
mol addfile {{{tcl_path(homo_cub)}}} type cube waitfor all
mol delrep 0 top
# CPK skeleton
mol representation CPK 0.8 0.30 32 32
mol color Name
mol material Opaque
mol addrep top
# Positive lobe
mol representation Isosurface 0.04 0 0 0 1 1
mol color ColorID 0
mol material Translucent
mol addrep top
# Negative lobe
mol representation Isosurface -0.04 0 0 0 1 1
mol color ColorID 3
mol material Translucent
mol addrep top
display resetview
rotate x by 55
rotate y by 25
scale by 1.35
render aasamples TachyonInternal 12
render aosamples TachyonInternal 12
color Display Background white
render TachyonInternal {{{tcl_path(w_tga)}}}
color Display Background black
render TachyonInternal {{{tcl_path(b_tga)}}}
quit
"""
    vmd_info = run_vmd_tcl(tcl, OUT_DIR / "_scene_homo.tcl", timeout=180)
    rgba_raw, matte_stats = difference_matte(w_tga, b_tga)
    rgba_crop = autocrop_rgba(rgba_raw, pad=44)
    # Place on square canvas for balanced look
    side = max(rgba_crop.width, rgba_crop.height) + 40
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(rgba_crop, ((side - rgba_crop.width) // 2, (side - rgba_crop.height) // 2), rgba_crop)

    out_rgba = OUT_DIR / "homo_transparent.png"
    square.save(out_rgba)

    bg_grad = make_gradient_bg(square.size, (16, 30, 58), (42, 68, 108))
    out_grad = OUT_DIR / "homo_custom_gradient.png"
    composite_on_bg(square, bg_grad).save(out_grad)

    return {
        "ao_mode_used": ao_mode,
        "vmd": vmd_info,
        "matte_stats": matte_stats,
        "outputs": [str(out_rgba), str(out_grad)],
    }


def render_esp_scene(dens_cub: Path, esp_cub: Path, ao_mode: str) -> dict:
    w_tga = OUT_DIR / "esp_white.tga"
    b_tga = OUT_DIR / "esp_black.tga"
    vmin_au, vmax_au = -0.030, 0.030
    vmin_kcal, vmax_kcal = vmin_au * AU_TO_KCAL, vmax_au * AU_TO_KCAL

    tcl = f"""
display projection Orthographic
display resize 1200 1200
display depthcue off
display ambientocclusion {ao_mode}
display shadows off
axes location off
stage location off
light 0 on
light 1 on
light 2 off
light 3 off
color scale method RWB
mol new {{{tcl_path(dens_cub)}}} type cube waitfor all
mol addfile {{{tcl_path(esp_cub)}}} type cube waitfor all
mol delrep 0 top
# Subtle inner skeleton
mol representation CPK 0.7 0.25 28 28
mol color Name
mol material Opaque
mol addrep top
# Density isosurface (vol 0) colored by ESP (vol 1)
mol representation Isosurface 0.001 0 0 0 1 1
mol color Volume 1
mol material Glossy
mol addrep top
mol scaleminmax top 1 {vmin_au} {vmax_au}
display resetview
rotate x by 52
rotate y by 22
scale by 1.35
render aasamples TachyonInternal 12
render aosamples TachyonInternal 12
color Display Background white
render TachyonInternal {{{tcl_path(w_tga)}}}
color Display Background black
render TachyonInternal {{{tcl_path(b_tga)}}}
quit
"""
    vmd_info = run_vmd_tcl(tcl, OUT_DIR / "_scene_esp.tcl", timeout=180)
    rgba_raw, matte_stats = difference_matte(w_tga, b_tga)
    rgba_crop = autocrop_rgba(rgba_raw, pad=40)
    side = max(rgba_crop.width, rgba_crop.height) + 40
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(rgba_crop, ((side - rgba_crop.width) // 2, (side - rgba_crop.height) // 2), rgba_crop)

    # White publication figure + black-text colorbar
    white_bg = Image.new("RGBA", square.size, (255, 255, 255, 255))
    esp_white_rgb = composite_on_bg(square, white_bg)
    esp_pub_white = attach_colorbar(
        esp_white_rgb, vmin_kcal, vmax_kcal, cmap_name="rwb", dark_bg=False, bg_rgb=(255, 255, 255)
    )
    out_white = OUT_DIR / "esp_publication_white.png"
    esp_pub_white.save(out_white, dpi=(300, 300))

    # Dark gradient custom background + auto-inverted white-text colorbar
    dark_top, dark_bot = (15, 23, 42), (30, 50, 82)
    dark_bg = make_gradient_bg(square.size, dark_top, dark_bot)
    esp_dark_rgb = composite_on_bg(square, dark_bg)
    esp_pub_dark = attach_colorbar(
        esp_dark_rgb, vmin_kcal, vmax_kcal, cmap_name="rwb", dark_bg=True, bg_rgb=(22, 36, 62)
    )
    out_dark = OUT_DIR / "esp_publication_dark.png"
    esp_pub_dark.save(out_dark, dpi=(300, 300))

    return {
        "ao_mode_used": ao_mode,
        "vmd": vmd_info,
        "range_au": [vmin_au, vmax_au],
        "range_kcal": [round(vmin_kcal, 2), round(vmax_kcal, 2)],
        "matte_stats": matte_stats,
        "outputs": [str(out_white), str(out_dark)],
    }


def _extract_sticks(line_data: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mask = np.abs(line_data[:, 1]) > 1e-12
    return line_data[mask, 0], line_data[mask, 1]


def render_acs_svg(
    curve_path: Path,
    line_path: Path,
    out_svg: Path,
    *,
    xlabel: str,
    ylabel: str,
    ylabel_right: str | None = None,
    invert_x: bool = False,
    title: str | None = None,
    line_color: str = "#1f4e79",
    stick_color: str = "#c0392b",
    vline_x: float | None = None,
) -> dict:
    """Render ACS single-column (8.3 cm wide) publication SVG from Multiwfn curve & stick .txt."""
    curve = np.loadtxt(curve_path)
    sticks = np.loadtxt(line_path)
    sx, sy = _extract_sticks(sticks)

    # ACS single column = 8.3 cm (~3.268 in)
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": 8,
        "axes.linewidth": 0.8,
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.top": True,
        "ytick.right": ylabel_right is None,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
    })
    fig, ax = plt.subplots(figsize=(8.3 / 2.54, 6.2 / 2.54), dpi=300)
    ax.plot(curve[:, 0], curve[:, 1], color=line_color, lw=1.25, label="Broadened")
    ax.fill_between(curve[:, 0], curve[:, 1], color=line_color, alpha=0.10)
    ax.set_xlabel(xlabel, fontsize=8.5, fontweight="bold")
    ax.set_ylabel(ylabel, fontsize=8.5, fontweight="bold", color=line_color)
    ax.set_xlim(float(curve[:, 0].min()), float(curve[:, 0].max()))
    ymax = float(curve[:, 1].max())
    ax.set_ylim(0.0, ymax * 1.12 if ymax > 0 else 1.0)
    if invert_x:
        ax.invert_xaxis()

    if len(sx) > 0:
        if ylabel_right:
            ax2 = ax.twinx()
            ax2.vlines(sx, 0, sy, color=stick_color, lw=0.85, alpha=0.85)
            ax2.set_ylabel(ylabel_right, fontsize=8.5, fontweight="bold", color=stick_color)
            ax2.set_ylim(0.0, float(sy.max()) * 1.25)
            ax2.tick_params(axis="y", direction="in", colors=stick_color, labelsize=7.5)
            ax.tick_params(axis="y", colors=line_color, labelsize=7.5)
        else:
            # Restrict sticks to curve x range
            xmin, xmax = float(curve[:, 0].min()), float(curve[:, 0].max())
            in_rng = (sx >= xmin) & (sx <= xmax)
            if np.any(in_rng):
                s_scale = ymax * 0.65 / max(float(sy[in_rng].max()), 1e-9)
                ax.vlines(sx[in_rng], 0, sy[in_rng] * s_scale, color=stick_color, lw=0.65, alpha=0.75)

    if vline_x is not None:
        ax.axvline(vline_x, color="#6b7280", ls="--", lw=0.9, label="HOMO")
        ax.legend(frameon=False, fontsize=7, loc="upper right")

    if title:
        ax.set_title(title, fontsize=9, fontweight="bold", pad=5)

    fig.tight_layout(pad=0.6)
    fig.savefig(out_svg, format="svg")
    plt.close(fig)
    return {"output": str(out_svg), "size_bytes": out_svg.stat().st_size}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ben_pdb = MW_OUT / "2a_module1_homo" / "ben.pdb"
    homo_cub = MW_OUT / "2a_module1_homo" / "MOvalue.cub"
    dens_cub = MW_OUT / "2b_cubegen" / "density_cg.cub"
    esp_cub = MW_OUT / "2b_cubegen" / "esp_cg.cub"
    for p in (ben_pdb, homo_cub, dens_cub, esp_cub):
        assert p.exists(), f"Missing prerequisite: {p}"

    report: dict = {}

    # 1. AO background-coupling check
    ao_res = run_ao_experiment(ben_pdb)
    report["ao_check"] = ao_res
    print(f"[AO ON ] mean_diff={ao_res['ao_on']['mean_abs_diff_rgb']} p95={ao_res['ao_on']['p95_abs_diff_rgb']} max={ao_res['ao_on']['max_abs_diff_rgb']}")
    print(f"[AO OFF] mean_diff={ao_res['ao_off']['mean_abs_diff_rgb']} p95={ao_res['ao_off']['p95_abs_diff_rgb']} max={ao_res['ao_off']['max_abs_diff_rgb']}")

    # Pick AO mode cleanly: use 'on' only if opaque foreground shift is negligible (< 1.5/255 mean & < 8 p95)
    use_ao = "on" if (
        ao_res["ao_on"]["mean_abs_diff_rgb"] < 1.5 and ao_res["ao_on"]["p95_abs_diff_rgb"] < 8.0
    ) else "off"
    report["selected_ao_mode"] = use_ao
    print(f"[AO DECISION] Using display ambientocclusion {use_ao}")

    # 2. Scene A: HOMO
    report["scene_homo"] = render_homo_scene(ben_pdb, homo_cub, use_ao)
    print(f"[HOMO] rc={report['scene_homo']['vmd']['returncode']} time={report['scene_homo']['vmd']['elapsed_sec']}s matte={report['scene_homo']['matte_stats']}")

    # 3. Scene B: ESP + Colorbar (white & dark)
    report["scene_esp"] = render_esp_scene(dens_cub, esp_cub, use_ao)
    print(f"[ESP ] rc={report['scene_esp']['vmd']['returncode']} time={report['scene_esp']['vmd']['elapsed_sec']}s matte={report['scene_esp']['matte_stats']}")

    # 4. Module 6 ACS single-column SVGs
    report["svg_uvvis"] = render_acs_svg(
        MW_OUT / "2c_module6_uvvis_stdin" / "spectrum_curve.txt",
        MW_OUT / "2c_module6_uvvis_stdin" / "spectrum_line.txt",
        OUT_DIR / "uvvis_acs.svg",
        xlabel="Wavelength (nm)",
        ylabel="ε (L mol⁻¹ cm⁻¹)",
        ylabel_right="Oscillator Strength (f)",
        title="UV-Vis (tdaweisuan 10)",
    )
    report["svg_ir"] = render_acs_svg(
        MW_OUT / "2d_module6_ir" / "spectrum_curve.txt",
        MW_OUT / "2d_module6_ir" / "spectrum_line.txt",
        OUT_DIR / "ir_acs.svg",
        xlabel="Wavenumber (cm⁻¹)",
        ylabel="Molar Absorptivity",
        ylabel_right="IR Intensity (km mol⁻¹)",
        invert_x=True,
        title="IR (yixianan)",
        line_color="#1b4332",
        stick_color="#d97706",
    )
    report["svg_tdos"] = render_acs_svg(
        MW_OUT / "2d_module6_dos" / "DOS_curve.txt",
        MW_OUT / "2d_module6_dos" / "DOS_line.txt",
        OUT_DIR / "tdos_acs.svg",
        xlabel="Energy (a.u.)",
        ylabel="TDOS (a.u.⁻¹)",
        vline_x=-0.30798,
        title="TDOS (Benzene)",
        line_color="#4c1d95",
        stick_color="#64748b",
    )
    print("[SVG ] Generated uvvis_acs.svg, ir_acs.svg, tdos_acs.svg")

    (OUT_DIR / "render_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
