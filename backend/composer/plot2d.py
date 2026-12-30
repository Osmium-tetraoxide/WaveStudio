"""Single-source Matplotlib 2D publication vector renderer (ACS / Nature / RSC presets)."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import find_peaks

from backend.mesh.isosurface import get_colormap
from backend.models import Plot2DSettings
from backend.workflows.parsers import parse_pdb_atoms_and_bonds, parse_tmat_txt, parse_xy_txt

AU_TO_EV = 27.211386245988
EV_TO_CM1 = 8065.54429
NM_EV_FACTOR = 1239.841984

# Column widths in cm (single & double column standards)
JOURNAL_PRESETS: dict[str, dict[str, float | str]] = {
    "acs_single": {"width_cm": 8.3, "height_cm": 6.2, "font": "Arial", "font_size": 8.0, "lw": 1.2},
    "acs_double": {"width_cm": 17.5, "height_cm": 8.2, "font": "Arial", "font_size": 9.0, "lw": 1.4},
    "nature_single": {"width_cm": 8.9, "height_cm": 6.4, "font": "Arial", "font_size": 7.5, "lw": 1.1},
    "nature_double": {"width_cm": 18.3, "height_cm": 8.5, "font": "Arial", "font_size": 8.5, "lw": 1.3},
    "rsc_single": {"width_cm": 8.3, "height_cm": 6.2, "font": "Arial", "font_size": 8.0, "lw": 1.2},
    "rsc_double": {"width_cm": 17.1, "height_cm": 8.0, "font": "Arial", "font_size": 9.0, "lw": 1.35},
}


def _axis_labels_mathtext(kind: str, x_unit: str) -> tuple[str, str, str | None, bool]:
    """Use Matplotlib mathtext for superscript minus so Windows Arial emits ZERO glyph warnings."""
    if kind == "uvvis":
        return (
            "Wavelength (nm)" if x_unit == "nm" else "Excitation Energy (eV)",
            r"$\varepsilon$ (L mol$^{-1}$ cm$^{-1}$)",
            r"Oscillator Strength ($f$)",
            False,
        )
    if kind == "ecd":
        return (
            "Wavelength (nm)" if x_unit == "nm" else "Excitation Energy (eV)",
            r"$\Delta\varepsilon$ (L mol$^{-1}$ cm$^{-1}$)",
            r"Rotatory Strength (10$^{-40}$ cgs)",
            False,
        )
    if kind == "ir":
        return (
            r"Wavenumber (cm$^{-1}$)",
            "Molar Absorptivity",
            r"IR Intensity (km mol$^{-1}$)",
            True,
        )
    if kind == "nci_scatter":
        return (
            r"$\mathrm{sign}(\lambda_2)\rho$ (a.u.)",
            "RDG / δg (a.u.)",
            None,
            False,
        )
    if kind == "cohp":
        return (
            "Energy (eV)",
            r"$-$pCOHP",
            None,
            False,
        )
    if kind == "dos_cohp":
        return (
            "Energy (eV)",
            r"DOS (eV$^{-1}$)",
            None,
            False,
        )
    return (
        f"Energy ({x_unit})",
        r"TDOS (a.u.$^{-1}$)" if x_unit == "a.u." else r"TDOS (eV$^{-1}$)",
        None,
        False,
    )


PDOS_PALETTE = ["#DC2626", "#2563EB", "#059669", "#D97706", "#7C3AED", "#DB2777", "#0891B2", "#65A30D"]


def _draw_dos_panel(
    ax: plt.Axes,
    arr: np.ndarray,
    plot_2d: Plot2DSettings,
    *,
    ef_raw: float | None,
    lw: float,
    font_size: float,
    show_xlabel: bool = True,
) -> tuple[float, float]:
    """Draw TDOS + optional PDOS / OPDOS / Fermi / d-band center onto a Matplotlib Axes."""
    x_raw = arr[:, 0]
    tdos = arr[:, 1]
    shift = ef_raw if (plot_2d.shift_to_fermi and ef_raw is not None) else 0.0
    x = x_raw - shift
    ef_line = (ef_raw - shift) if ef_raw is not None else None

    if plot_2d.x_range:
        lo_x, hi_x = min(float(plot_2d.x_range[0]), float(plot_2d.x_range[1])), max(
            float(plot_2d.x_range[0]), float(plot_2d.x_range[1])
        )
    else:
        lo_x, hi_x = float(x.min()), float(x.max())

    ax.plot(x, tdos, color=plot_2d.line_color, lw=lw, label="TDOS", zorder=4)
    if plot_2d.show_fill:
        ax.fill_between(x, 0.0, tdos, color=plot_2d.line_color, alpha=0.08, zorder=1)

    has_multi = arr.shape[1] >= 4
    in_view = (x >= lo_x) & (x <= hi_x)
    y_max = float(np.max(tdos[in_view])) if np.any(in_view) else float(np.max(tdos))

    if has_multi:
        labels = plot_2d.pdos_labels or [f"Frag {i + 1}" for i in range(arr.shape[1] - 3)]
        for i in range(arr.shape[1] - 3):
            y_p = arr[:, 3 + i]
            if float(np.max(np.abs(y_p))) < 1e-8:
                continue
            col = PDOS_PALETTE[i % len(PDOS_PALETTE)]
            lbl = labels[i] if i < len(labels) else f"Frag {i + 1}"
            ax.plot(x, y_p, color=col, lw=max(0.9, lw * 0.85), label=lbl, zorder=3)
            if plot_2d.show_fill:
                ax.fill_between(x, 0.0, y_p, color=col, alpha=0.14, zorder=2)

    ax.set_xlim(lo_x, hi_x)
    ax.set_ylim(0.0, y_max * 1.18 if y_max > 0 else 1.0)
    unit_lbl = "eV" if plot_2d.x_unit == "eV" or plot_2d.kind == "dos_cohp" else plot_2d.x_unit
    ax.set_ylabel(r"DOS (eV$^{-1}$)" if unit_lbl == "eV" else r"DOS (a.u.$^{-1}$)", fontweight="bold")
    if show_xlabel:
        ax.set_xlabel(
            (r"$E - E_{\mathrm{F}}$ (" + unit_lbl + ")") if plot_2d.shift_to_fermi and ef_raw is not None else f"Energy ({unit_lbl})",
            fontweight="bold",
        )

    if plot_2d.show_opdos and has_multi:
        opdos = arr[:, 2]
        if float(np.max(np.abs(opdos))) > 1e-8:
            ax2 = ax.twinx()
            ax2.plot(x, opdos, color="#7C3AED", ls="--", lw=max(0.85, lw * 0.78), label="OPDOS", zorder=3)
            ax2.axhline(0.0, color="#9CA3AF", ls=":", lw=0.6)
            o_in = opdos[in_view] if np.any(in_view) else opdos
            omax = max(float(np.max(np.abs(o_in))), 1e-6) * 1.35
            ax2.set_ylim(-omax, omax)
            ax2.set_ylabel("OPDOS", fontweight="bold", color="#7C3AED")
            ax2.tick_params(axis="y", direction="in", colors="#7C3AED")

    if plot_2d.show_homo_line and ef_line is not None and lo_x <= ef_line <= hi_x:
        ax.axvline(ef_line, color="#374151", ls="--", lw=0.95, label=r"$E_{\mathrm{F}}$ / HOMO", zorder=5)

    if plot_2d.d_band_center is not None:
        dc = float(plot_2d.d_band_center) - shift
        if lo_x <= dc <= hi_x:
            ax.axvline(dc, color="#B91C1C", ls="-.", lw=1.1, zorder=5)
            ax.annotate(
                rf"$\varepsilon_d = {dc:.2f}$ {unit_lbl}",
                xy=(dc, ax.get_ylim()[1] * 0.90),
                xytext=(4, 0),
                textcoords="offset points",
                fontsize=max(5.8, font_size - 1.0),
                fontweight="bold",
                color="#B91C1C",
                va="top",
                ha="left",
                bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#FCA5A5", alpha=0.88),
            )

    ax.legend(frameon=False, fontsize=max(5.5, font_size - 1.1), loc="upper left", ncol=2 if has_multi else 1)
    return lo_x, hi_x


def _draw_cohp_panel(
    ax: plt.Axes,
    cohp_path: Path,
    plot_2d: Plot2DSettings,
    *,
    ef_ev: float | None,
    lw: float,
    font_size: float,
    x_limits: tuple[float, float] | None = None,
) -> None:
    """Draw -pCOHP curve with blue bonding (>0) and crimson antibonding (<0) shading + ICOHP badge."""
    arr = parse_xy_txt(cohp_path)
    x_raw, neg_cohp = arr[:, 0], arr[:, 1]
    shift = ef_ev if (plot_2d.shift_to_fermi and ef_ev is not None) else 0.0
    x = x_raw - shift
    ef_line = (ef_ev - shift) if ef_ev is not None else None

    if x_limits is not None:
        lo_x, hi_x = x_limits
    elif plot_2d.x_range:
        lo_x, hi_x = min(float(plot_2d.x_range[0]), float(plot_2d.x_range[1])), max(
            float(plot_2d.x_range[0]), float(plot_2d.x_range[1])
        )
    else:
        lo_x, hi_x = float(x.min()), float(x.max())

    in_view = (x >= lo_x) & (x <= hi_x)
    yv = neg_cohp[in_view] if np.any(in_view) else neg_cohp
    abs_max = max(float(np.percentile(np.abs(yv), 98)) * 1.25, float(np.max(np.abs(yv))) * 0.25, 1e-4)
    # Guard against huge unoccupied antibonding spikes squashing occupied region
    abs_cap = min(max(float(np.max(np.abs(yv))) * 1.1, 1e-4), abs_max * 2.4)

    ax.plot(x, neg_cohp, color="#1E293B", lw=max(0.95, lw * 0.9), zorder=4)
    ax.fill_between(x, 0.0, neg_cohp, where=(neg_cohp >= 0), interpolate=True, color="#2563EB", alpha=0.25, label="Bonding")
    ax.fill_between(x, 0.0, neg_cohp, where=(neg_cohp < 0), interpolate=True, color="#DC2626", alpha=0.25, label="Antibonding")
    ax.axhline(0.0, color="#475569", lw=0.75, zorder=3)
    if plot_2d.show_homo_line and ef_line is not None and lo_x <= ef_line <= hi_x:
        ax.axvline(ef_line, color="#374151", ls="--", lw=0.95, zorder=5)

    ax.set_xlim(lo_x, hi_x)
    ax.set_ylim(-abs_cap, abs_cap)
    ax.set_ylabel(r"$-$pCOHP", fontweight="bold")
    ax.set_xlabel(
        r"$E - E_{\mathrm{F}}$ (eV)" if plot_2d.shift_to_fermi and ef_ev is not None else "Energy (eV)",
        fontweight="bold",
    )
    ax.legend(frameon=False, fontsize=max(5.5, font_size - 1.1), loc="upper left")
    if plot_2d.icohp_ev is not None:
        ax.text(
            0.98,
            0.92,
            f"ICOHP = {plot_2d.icohp_ev:.2f} eV",
            transform=ax.transAxes,
            ha="right",
            va="top",
            fontsize=max(5.8, font_size - 0.8),
            fontweight="bold",
            color="#1E3A8A",
            bbox=dict(boxstyle="round,pad=0.22", facecolor="white", edgecolor="#BFDBFE", alpha=0.9),
        )


def parse_experimental_xy(path: Path) -> np.ndarray:
    """Parse experimental 2-column CSV/TXT spectrum data, skipping headers & comments."""
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raw = path.read_text(encoding="latin-1")

    rows: list[tuple[float, float]] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "%", ";", "//")):
            continue
        parts = [p for p in re.split(r"[,;\t\s]+", s) if p]
        if len(parts) < 2:
            continue
        try:
            x_val, y_val = float(parts[0]), float(parts[1])
        except ValueError:
            continue
        if np.isfinite(x_val) and np.isfinite(y_val):
            rows.append((x_val, y_val))

    if len(rows) < 2:
        raise ValueError(f"实验光谱文件至少需要 2 组有效数值坐标: {path.name}")
    arr = np.asarray(rows, dtype=np.float64)
    order = np.argsort(arr[:, 0])
    return arr[order]


def broaden_sticks(
    sticks: np.ndarray,
    kind: str,
    broadening: str,
    fwhm: float,
    x_unit: str,
    x_range: tuple[float, float] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Re-broaden discrete transition/vibrational/MO sticks in NumPy (Gaussian or Lorentzian)."""
    pts = np.asarray(sticks, dtype=np.float64).reshape(-1, 2)
    mask = np.abs(pts[:, 1]) > 1e-12
    sx_raw, sy = pts[mask, 0], pts[mask, 1]
    if len(sx_raw) == 0:
        raise ValueError("No non-zero transition sticks available for re-broadening.")

    n_grid = 1500
    fwhm = max(float(fwhm), 1e-6)

    if kind in {"uvvis", "ecd"}:
        # Multiwfn spectrum_line.txt stores X in nm (positive).
        lam = np.maximum(sx_raw, 1.0)
        nu_i = 1.0e7 / lam  # cm^-1
        fwhm_cm1 = max(fwhm * EV_TO_CM1, 1.0)

        if x_unit == "eV":
            sx = NM_EV_FACTOR / lam
            span = max(float(sx.max() - sx.min()), fwhm * 4.0)
            xmin = float(x_range[0]) if x_range else max(0.05, float(sx.min()) - max(fwhm * 2.5, 0.25 * span))
            xmax = float(x_range[1]) if x_range else float(sx.max()) + max(fwhm * 2.5, 0.25 * span)
            x = np.linspace(min(xmin, xmax), max(xmin, xmax), n_grid)
            nu = x * EV_TO_CM1
        else:
            sx = lam
            pad = max(40.0, float(sx.max() - sx.min()) * 0.25)
            xmin = float(x_range[0]) if x_range else max(10.0, float(sx.min()) - pad)
            xmax = float(x_range[1]) if x_range else float(sx.max()) + pad
            x = np.linspace(min(xmin, xmax), max(xmin, xmax), n_grid)
            nu = 1.0e7 / np.maximum(x, 1.0)

        diff = nu[:, None] - nu_i[None, :]
        if broadening == "lorentzian":
            gamma = fwhm_cm1 * 0.5
            if kind == "uvvis":
                shape = (1.0 / (np.sqrt(np.pi) * gamma)) * (gamma**2 / (diff**2 + gamma**2))
                y = np.sum(1.3062974e8 * sy[None, :] * shape, axis=1)
            else:
                shape = (gamma / (np.pi * (diff**2 + gamma**2)))
                y = np.sum(0.043535 * nu_i[None, :] * sy[None, :] * shape, axis=1)
        else:
            sigma = fwhm_cm1 / (2.0 * np.sqrt(np.log(2.0)))
            gauss = np.exp(-((diff / sigma) ** 2))
            if kind == "uvvis":
                y = np.sum((1.3062974e8 * sy[None, :] / sigma) * gauss, axis=1)
            else:
                # Standard Harada-Nakanishi ECD Gaussian (cgs -> Δε)
                y = np.sum((0.024564 * nu_i[None, :] * sy[None, :] / sigma) * gauss, axis=1)
        return x, y, sx, sy

    if kind == "ir":
        sx = sx_raw
        pad = max(120.0, fwhm * 10.0)
        xmin = float(x_range[0]) if x_range else max(0.0, float(sx.min()) - pad)
        xmax = float(x_range[1]) if x_range else float(sx.max()) + pad
        x = np.linspace(min(xmin, xmax), max(xmin, xmax), n_grid)
        diff = x[:, None] - sx[None, :]
        if broadening == "lorentzian":
            gamma = fwhm * 0.5
            prof = (gamma / (np.pi * (diff**2 + gamma**2))) * 43.43
        else:
            sigma = fwhm / (2.0 * np.sqrt(2.0 * np.log(2.0)))
            prof = (1.0 / (sigma * np.sqrt(2.0 * np.pi))) * np.exp(-0.5 * (diff / sigma) ** 2) * 43.43
        y = np.sum(sy[None, :] * prof, axis=1)
        return x, y, sx, sy

    # tdos: DOS_line.txt is in a.u.
    sx = sx_raw * AU_TO_EV if x_unit == "eV" else sx_raw
    pad = max(fwhm * 4.0, (float(sx.max() - sx.min()) * 0.12) if len(sx) > 1 else 0.5)
    xmin = float(x_range[0]) if x_range else float(sx.min()) - pad
    xmax = float(x_range[1]) if x_range else float(sx.max()) + pad
    x = np.linspace(min(xmin, xmax), max(xmin, xmax), n_grid)
    diff = x[:, None] - sx[None, :]
    if broadening == "lorentzian":
        gamma = fwhm * 0.5
        prof = gamma / (np.pi * (diff**2 + gamma**2))
    else:
        sigma = fwhm / (2.0 * np.sqrt(2.0 * np.log(2.0)))
        prof = (1.0 / (sigma * np.sqrt(2.0 * np.pi))) * np.exp(-0.5 * (diff / sigma) ** 2)
    y = np.sum(sy[None, :] * prof, axis=1)
    return x, y, sx, sy


def _peak_label_text(xv: float, kind: str, x_unit: str) -> str:
    if kind in {"uvvis", "ecd"}:
        return f"{xv:.1f} nm" if x_unit == "nm" else f"{xv:.2f} eV"
    if kind == "ir":
        return f"{xv:.0f}"
    return f"{xv:.2f}"


def render_plot2d_bytes(
    curve_path: str | Path,
    plot_2d: Plot2DSettings,
    *,
    line_path: str | Path | None = None,
    title: str | None = None,
    homo_energy: float | None = None,
    fmt: str = "svg",
    dpi: int = 300,
) -> bytes:
    """Render publication-grade 2D spectrum/DOS curve or NCI/IGMH scatter plot to SVG, PDF, or PNG bytes."""
    preset = JOURNAL_PRESETS[plot_2d.journal_preset]
    if plot_2d.kind == "nci_scatter":
        data = np.loadtxt(Path(curve_path), dtype=np.float64)
        if data.ndim == 1:
            data = data.reshape(1, -1)
        if data.shape[1] >= 5:
            xs, ys = data[:, 3], data[:, 4]
        else:
            xs, ys = data[:, 0], data[:, 1]
        lo_x, hi_x = (float(plot_2d.x_range[0]), float(plot_2d.x_range[1])) if plot_2d.x_range else (-0.05, 0.05)
        is_rdg = bool(np.percentile(ys, 95) > 0.3) if len(ys) > 0 else True
        hi_y = 2.0 if is_rdg else max(0.08, min(0.5, float(np.percentile(ys, 99.5)) * 1.15))
        mask = (xs >= min(lo_x, hi_x)) & (xs <= max(lo_x, hi_x)) & (ys >= 0.0) & (ys <= hi_y)
        xs, ys = xs[mask], ys[mask]
        if len(xs) > 45000:
            step = max(1, len(xs) // 45000)
            xs, ys = xs[::step], ys[::step]

        rc_backup = plt.rcParams.copy()
        try:
            plt.rcParams.update({
                "font.family": "sans-serif",
                "font.sans-serif": [str(preset["font"]), "DejaVu Sans"],
                "font.size": float(preset["font_size"]),
                "mathtext.default": "regular",
                "axes.linewidth": 0.8,
                "xtick.direction": "in",
                "ytick.direction": "in",
                "xtick.top": True,
                "ytick.right": True,
            })
            fig, ax = plt.subplots(
                figsize=(float(preset["width_cm"]) / 2.54, float(preset["height_cm"]) / 2.54),
                dpi=dpi,
            )
            cmap = get_colormap("BGR")
            ax.scatter(
                xs, ys, c=xs, cmap=cmap, vmin=-0.035, vmax=0.020,
                s=1.2, alpha=0.85, edgecolors="none", rasterized=(fmt == "pdf" or len(xs) > 12000),
            )
            ax.axvline(0.0, color="#6B7280", ls="--", lw=0.6, alpha=0.7)
            ax.set_xlim(min(lo_x, hi_x), max(lo_x, hi_x))
            ax.set_ylim(0.0, hi_y)
            ax.set_xlabel(r"$\mathrm{sign}(\lambda_2)\rho$ (a.u.)", fontweight="bold")
            ax.set_ylabel("RDG" if is_rdg else r"$\delta g^{\mathrm{inter}}$ (a.u.)", fontweight="bold")
            if title:
                ax.set_title(title, fontsize=float(preset["font_size"]) + 0.8, fontweight="bold", pad=5)
            fig.tight_layout(pad=0.6)
            buf = BytesIO()
            fig.savefig(buf, format=fmt, dpi=dpi)
            plt.close(fig)
            return buf.getvalue()
        finally:
            plt.rcParams.update(rc_backup)

    # 2D Real-Space Plane Filled Contour Map (Menu 4 plane.txt)
    if plot_2d.kind == "plane2d":
        arr = np.loadtxt(Path(curve_path), dtype=np.float64)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        rc_backup = plt.rcParams.copy()
        try:
            plt.rcParams.update({
                "font.family": "sans-serif",
                "font.sans-serif": [str(preset["font"]), "DejaVu Sans"],
                "font.size": float(preset["font_size"]),
                "mathtext.default": "regular",
                "axes.linewidth": 0.8,
                "xtick.direction": "out",
                "ytick.direction": "out",
            })
            if arr.shape[1] >= 6:
                u_flat, v_flat, z_flat = arr[:, 3], arr[:, 4], arr[:, 5]
                nx = len(np.unique(np.round(u_flat, 4)))
                ny = len(z_flat) // max(nx, 1)
                U = u_flat[: nx * ny].reshape(nx, ny)
                V = v_flat[: nx * ny].reshape(nx, ny)
                Z = z_flat[: nx * ny].reshape(nx, ny)
                p00 = arr[0, :3]
                pu = arr[ny, :3] - p00 if ny < len(arr) else np.array([1.0, 0.0, 0.0])
                pv = arr[1, :3] - p00 if len(arr) > 1 else np.array([0.0, 1.0, 0.0])
                eu = pu / (np.linalg.norm(pu) or 1.0)
                pv_orth = pv - np.dot(pv, eu) * eu
                ev = pv_orth / (np.linalg.norm(pv_orth) or 1.0)
                en = np.cross(eu, ev)
                u0, v0 = float(u_flat[0]), float(v_flat[0])
            elif arr.shape[1] == 4:
                stds = [float(np.std(arr[:, c])) for c in range(3)]
                const_axis = int(np.argmin(stds))
                u_axis, v_axis = [c for c in range(3) if c != const_axis]
                u_flat, v_flat, z_flat = arr[:, u_axis], arr[:, v_axis], arr[:, 3]
                nx = len(np.unique(np.round(u_flat, 4)))
                ny = len(z_flat) // max(nx, 1)
                U = u_flat[: nx * ny].reshape(nx, ny)
                V = v_flat[: nx * ny].reshape(nx, ny)
                Z = z_flat[: nx * ny].reshape(nx, ny)
                p00 = arr[0, :3]
                eu = np.zeros(3, dtype=np.float64); eu[u_axis] = 1.0
                ev = np.zeros(3, dtype=np.float64); ev[v_axis] = 1.0
                en = np.zeros(3, dtype=np.float64); en[const_axis] = 1.0
                u0, v0 = float(u_flat[0]), float(v_flat[0])
            else:
                raise ValueError("plane.txt 格式需包含 4 列（X, Y, Z, Value）或 6 列（X, Y, Z, U, V, Value）。")

            func = (plot_2d.plane_func or "elf").lower()
            if func in {"elf", "lol"}:
                Z_plot = np.clip(Z, 0.0, 1.0)
                vmin, vmax = 0.0, 1.0
                cmap_name = plot_2d.plane_colormap or "jet"
                cbar_label = func.upper()
                diverging = False
            elif func == "rho":
                Z_plot = np.log10(np.clip(Z, 1e-6, None))
                vmin, vmax = float(np.percentile(Z_plot, 2)), float(np.percentile(Z_plot, 99.5))
                if vmax <= vmin:
                    vmax = vmin + 1.0
                cmap_name = plot_2d.plane_colormap if plot_2d.plane_colormap not in {"jet", "RdBu_r"} else "viridis"
                cbar_label = r"$\log_{10}\rho$ (a.u.)"
                diverging = False
            else:
                Z_plot = Z
                abs_p = float(np.percentile(np.abs(Z_plot), 97))
                bound = max(abs_p, 1e-4)
                vmin, vmax = -bound, bound
                cmap_name = plot_2d.plane_colormap or "RdBu_r"
                lbl_map = {
                    "laplacian": r"$\nabla^2\rho$ (a.u.)",
                    "diff_rho": r"$\Delta\rho$ (a.u.)",
                    "esp": "ESP (a.u.)",
                    "spin": r"$\rho_s$ (a.u.)",
                }
                cbar_label = lbl_map.get(func, func)
                diverging = True

            w_in = max(float(preset["width_cm"]) / 2.54, 3.6)
            h_in = max(float(preset["height_cm"]) / 2.54, 3.1)
            fig, ax = plt.subplots(figsize=(w_in, h_in), dpi=dpi)
            levels = np.linspace(vmin, vmax, 41)
            cf = ax.contourf(U, V, Z_plot, levels=levels, cmap=cmap_name, extend="both")

            if plot_2d.plane_show_contours:
                if diverging:
                    pos_lv = np.linspace(vmax * 0.08, vmax, 6)
                    neg_lv = np.linspace(-vmax, -vmax * 0.08, 6)
                    ax.contour(U, V, Z_plot, levels=pos_lv, colors="#0F172A", linewidths=0.45, linestyles="solid", alpha=0.65)
                    ax.contour(U, V, Z_plot, levels=neg_lv, colors="#0F172A", linewidths=0.45, linestyles="dashed", alpha=0.65)
                else:
                    c_lv = np.linspace(vmin, vmax, 11)
                    ax.contour(U, V, Z_plot, levels=c_lv, colors="#0F172A", linewidths=0.35, alpha=0.55)

            if plot_2d.plane_show_atoms and plot_2d.plane_pdb_path and Path(plot_2d.plane_pdb_path).is_file():
                topo = parse_pdb_atoms_and_bonds(Path(plot_2d.plane_pdb_path))
                in_plane: dict[int, tuple[float, float, str]] = {}
                for atom in topo["atoms"]:
                    r = np.array([float(atom["x"]), float(atom["y"]), float(atom["z"])], dtype=np.float64)
                    d = abs(float(np.dot(r - p00, en)))
                    if d <= 0.65:
                        au = u0 + float(np.dot(r - p00, eu))
                        av = v0 + float(np.dot(r - p00, ev))
                        if U.min() <= au <= U.max() and V.min() <= av <= V.max():
                            in_plane[int(atom["index"])] = (au, av, str(atom["element"]))
                for bond in topo["bonds"]:
                    if bond["a"] in in_plane and bond["b"] in in_plane:
                        x1, y1, _ = in_plane[bond["a"]]
                        x2, y2, _ = in_plane[bond["b"]]
                        ax.plot([x1, x2], [y1, y2], color="white", lw=1.6, alpha=0.85, zorder=4)
                        ax.plot([x1, x2], [y1, y2], color="#1F2937", lw=0.75, alpha=0.9, zorder=5)
                for _, (au, av, elem) in in_plane.items():
                    ax.scatter([au], [av], s=26, facecolor="white", edgecolor="#0F172A", linewidths=0.75, zorder=6)
                    ax.text(au, av, elem, fontsize=max(5.0, float(preset["font_size"]) - 2.0), fontweight="bold",
                            color="#0F172A", ha="center", va="center", zorder=7)

            ax.set_aspect("equal")
            ax.set_xlabel(r"In-plane $X$ ($\mathrm{\AA}$)", fontweight="bold")
            ax.set_ylabel(r"In-plane $Y$ ($\mathrm{\AA}$)", fontweight="bold")
            cbar = fig.colorbar(cf, ax=ax, fraction=0.046, pad=0.04)
            cbar.set_label(cbar_label, fontweight="bold")
            if title:
                ax.set_title(title, fontsize=float(preset["font_size"]) + 0.8, fontweight="bold", pad=5)
            fig.tight_layout(pad=0.6)
            buf = BytesIO()
            fig.savefig(buf, format=fmt, dpi=dpi)
            plt.close(fig)
            return buf.getvalue()
        finally:
            plt.rcParams.update(rc_backup)

    # TDM & IFCT Heatmaps (Module 4 B1)
    if plot_2d.kind in {"tdm", "ifct"}:
        mat = parse_tmat_txt(Path(curve_path))
        is_ifct = plot_2d.kind == "ifct"
        disp = (mat * 100.0) if is_ifct else mat
        n = disp.shape[0]
        labels = plot_2d.matrix_labels if len(plot_2d.matrix_labels) == n else [str(i + 1) for i in range(n)]
        rc_backup = plt.rcParams.copy()
        try:
            plt.rcParams.update({
                "font.family": "sans-serif",
                "font.sans-serif": [str(preset["font"]), "DejaVu Sans"],
                "font.size": float(preset["font_size"]),
                "mathtext.default": "regular",
                "axes.linewidth": 0.8,
            })
            w_in = max(float(preset["width_cm"]) / 2.54, 3.6)
            h_in = max(float(preset["height_cm"]) / 2.54, 3.3)
            fig, ax = plt.subplots(figsize=(w_in, h_in), dpi=dpi)
            cmap_name = "Blues" if is_ifct else (plot_2d.plane_colormap or "inferno")
            im = ax.imshow(disp, origin="lower", cmap=cmap_name, aspect="equal", interpolation="nearest")
            if not is_ifct:
                ax.plot([-0.5, n - 0.5], [-0.5, n - 0.5], color="white", ls="--", lw=0.7, alpha=0.65)
            else:
                vmax_m = float(disp.max()) if disp.size else 1.0
                for i in range(n):
                    for j in range(n):
                        val = float(disp[i, j])
                        txt_col = "white" if (vmax_m > 0 and val > 0.55 * vmax_m) else "#0F172A"
                        ax.text(j, i, f"{val:.1f}%", ha="center", va="center", color=txt_col,
                                fontsize=max(6.8, float(preset["font_size"]) - 0.2), fontweight="bold")

            step = 1 if n <= 16 else (2 if n <= 32 else max(1, n // 12))
            ticks = list(range(0, n, step))
            ax.set_xticks(ticks)
            ax.set_yticks(ticks)
            ax.set_xticklabels([labels[k] for k in ticks], rotation=45 if n > 6 else 0, ha="right" if n > 6 else "center")
            ax.set_yticklabels([labels[k] for k in ticks])
            ax.set_xlabel("Electron / Acceptor" if is_ifct else "Atom Index (Hole)", fontweight="bold")
            ax.set_ylabel("Hole / Donor" if is_ifct else "Atom Index (Electron)", fontweight="bold")
            cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
            cbar.set_label("Transfer (%)" if is_ifct else "TDM", fontweight="bold")
            hdr = title or plot_2d.matrix_subtitle
            if hdr:
                ax.set_title(hdr, fontsize=float(preset["font_size"]) + 0.5, fontweight="bold", pad=6)
            fig.tight_layout(pad=0.6)
            buf = BytesIO()
            fig.savefig(buf, format=fmt, dpi=dpi)
            plt.close(fig)
            return buf.getvalue()
        finally:
            plt.rcParams.update(rc_backup)

    # Multi-column PDOS / OPDOS / Fermi / d-band center / COHP / Combined DOS+COHP
    if plot_2d.kind in {"cohp", "dos_cohp"} or (
        plot_2d.kind == "tdos"
        and (
            plot_2d.shift_to_fermi
            or plot_2d.d_band_center is not None
            or plot_2d.show_opdos
            or bool(plot_2d.pdos_labels)
        )
    ):
        rc_backup = plt.rcParams.copy()
        try:
            plt.rcParams.update({
                "font.family": "sans-serif",
                "font.sans-serif": [str(preset["font"]), "DejaVu Sans"],
                "font.size": float(preset["font_size"]),
                "mathtext.default": "regular",
                "axes.linewidth": 0.8,
                "xtick.direction": "in",
                "ytick.direction": "in",
                "xtick.top": True,
                "ytick.right": True,
                "xtick.major.width": 0.8,
                "ytick.major.width": 0.8,
            })
            lw = float(preset["lw"])
            fs = float(preset["font_size"])
            w_in = float(preset["width_cm"]) / 2.54
            h_in = float(preset["height_cm"]) / 2.54

            ef_ev = (homo_energy * AU_TO_EV) if homo_energy is not None else None
            ef_dos = ef_ev if plot_2d.x_unit == "eV" else homo_energy

            if plot_2d.kind == "cohp":
                cpath = Path(plot_2d.cohp_curve_path or curve_path)
                fig, ax = plt.subplots(figsize=(w_in, h_in), dpi=dpi)
                _draw_cohp_panel(ax, cpath, plot_2d, ef_ev=ef_ev, lw=lw, font_size=fs)
                if title:
                    ax.set_title(title, fontsize=fs + 0.8, fontweight="bold", pad=5)
                fig.tight_layout(pad=0.6)
            elif plot_2d.kind == "dos_cohp" and plot_2d.cohp_curve_path and Path(plot_2d.cohp_curve_path).is_file():
                dos_arr = np.loadtxt(Path(curve_path), dtype=np.float64)
                if dos_arr.ndim == 1:
                    dos_arr = dos_arr.reshape(1, -1)
                fig, (ax_top, ax_bot) = plt.subplots(
                    2, 1, figsize=(w_in, h_in * 1.42), dpi=dpi,
                    sharex=True, gridspec_kw={"height_ratios": [1.22, 1.0], "hspace": 0.08},
                )
                lo_x, hi_x = _draw_dos_panel(
                    ax_top, dos_arr, plot_2d, ef_raw=ef_dos, lw=lw, font_size=fs, show_xlabel=False
                )
                ax_top.tick_params(labelbottom=False)
                if title:
                    ax_top.set_title(title, fontsize=fs + 0.8, fontweight="bold", pad=5)
                _draw_cohp_panel(
                    ax_bot, Path(plot_2d.cohp_curve_path), plot_2d,
                    ef_ev=ef_ev, lw=lw, font_size=fs, x_limits=(lo_x, hi_x),
                )
                fig.subplots_adjust(left=0.14, right=0.90 if plot_2d.show_opdos else 0.96, top=0.93, bottom=0.12)
            else:
                dos_arr = np.loadtxt(Path(curve_path), dtype=np.float64)
                if dos_arr.ndim == 1:
                    dos_arr = dos_arr.reshape(1, -1)
                fig, ax = plt.subplots(figsize=(w_in, h_in), dpi=dpi)
                _draw_dos_panel(ax, dos_arr, plot_2d, ef_raw=ef_dos, lw=lw, font_size=fs, show_xlabel=True)
                if title:
                    ax.set_title(title, fontsize=fs + 0.8, fontweight="bold", pad=5)
                fig.tight_layout(pad=0.6)

            buf = BytesIO()
            fig.savefig(buf, format=fmt, dpi=dpi)
            plt.close(fig)
            return buf.getvalue()
        finally:
            plt.rcParams.update(rc_backup)

    xlabel, ylabel, ylabel_right, default_invert = _axis_labels_mathtext(plot_2d.kind, plot_2d.x_unit)
    invert_x = plot_2d.invert_x or default_invert

    use_recompute = (
        plot_2d.recompute_broadening
        or (plot_2d.kind in {"uvvis", "ecd"} and plot_2d.x_unit == "eV")
        or (plot_2d.kind == "tdos" and plot_2d.x_unit == "eV")
    )

    sx = np.empty(0, dtype=np.float64)
    sy = np.empty(0, dtype=np.float64)
    if use_recompute and line_path is not None and Path(line_path).is_file():
        sticks_raw = parse_xy_txt(Path(line_path))
        if np.any(np.abs(sticks_raw[:, 1]) > 1e-12):
            x, y, sx, sy = broaden_sticks(
                sticks_raw,
                plot_2d.kind,
                plot_2d.broadening,
                plot_2d.fwhm,
                plot_2d.x_unit,
                plot_2d.x_range,
            )
        else:
            curve = parse_xy_txt(Path(curve_path))
            x, y = curve[:, 0], curve[:, 1]
    else:
        curve = parse_xy_txt(Path(curve_path))
        x, y = curve[:, 0], curve[:, 1]
        if line_path is not None and Path(line_path).is_file():
            sticks_raw = parse_xy_txt(Path(line_path))
            mask = np.abs(sticks_raw[:, 1]) > 1e-12
            sx, sy = sticks_raw[mask, 0], sticks_raw[mask, 1]

    homo_plot = (
        homo_energy * AU_TO_EV
        if (homo_energy is not None and plot_2d.kind == "tdos" and plot_2d.x_unit == "eV")
        else homo_energy
    )

    rc_backup = plt.rcParams.copy()
    try:
        plt.rcParams.update({
            "font.family": "sans-serif",
            "font.sans-serif": [str(preset["font"]), "DejaVu Sans"],
            "font.size": float(preset["font_size"]),
            "mathtext.default": "regular",
            "axes.linewidth": 0.8,
            "xtick.direction": "in",
            "ytick.direction": "in",
            "xtick.top": True,
            "ytick.right": ylabel_right is None,
            "xtick.major.width": 0.8,
            "ytick.major.width": 0.8,
        })

        fig, ax = plt.subplots(
            figsize=(float(preset["width_cm"]) / 2.54, float(preset["height_cm"]) / 2.54),
            dpi=dpi,
        )
        ax.plot(x, y, color=plot_2d.line_color, lw=float(preset["lw"]), label="Calculated", zorder=3)
        if plot_2d.show_fill:
            ax.fill_between(x, 0.0, y, color=plot_2d.line_color, alpha=0.10, zorder=2)

        xmin, xmax = (
            (float(plot_2d.x_range[0]), float(plot_2d.x_range[1]))
            if plot_2d.x_range
            else (float(x.min()), float(x.max()))
        )
        lo_x, hi_x = min(xmin, xmax), max(xmin, xmax)
        in_view = (x >= lo_x) & (x <= hi_x)
        y_view = y[in_view] if np.any(in_view) else y
        ymin, ymax = float(y_view.min()), float(y_view.max())

        has_overlay = False
        if plot_2d.exp_overlay_path and Path(plot_2d.exp_overlay_path).is_file():
            exp_arr = parse_experimental_xy(Path(plot_2d.exp_overlay_path))
            ex, ey = exp_arr[:, 0], exp_arr[:, 1]
            if plot_2d.exp_normalize:
                e_mask = (ex >= lo_x) & (ex <= hi_x)
                e_peak = float(np.max(np.abs(ey[e_mask]))) if np.any(e_mask) else float(np.max(np.abs(ey)))
                t_peak = float(np.max(np.abs(y_view)))
                if e_peak > 1e-12 and t_peak > 1e-12:
                    ey = ey * (t_peak / e_peak)
            ax.plot(
                ex, ey,
                color=plot_2d.exp_overlay_color,
                ls="--",
                lw=max(0.95, float(preset["lw"]) * 0.9),
                label=plot_2d.exp_overlay_label,
                zorder=4,
            )
            has_overlay = True
            ey_in = ey[(ex >= lo_x) & (ex <= hi_x)]
            if len(ey_in) > 0:
                ymin = min(ymin, float(ey_in.min()))
                ymax = max(ymax, float(ey_in.max()))

        ax.set_xlabel(xlabel, fontweight="bold")
        ax.set_ylabel(ylabel, fontweight="bold", color=plot_2d.line_color)
        ax.set_xlim(lo_x, hi_x)

        headroom = 1.26 if plot_2d.annotate_peaks else 1.14
        if plot_2d.kind == "ecd":
            pad = max(abs(ymin), abs(ymax), 1.0) * (0.24 if plot_2d.annotate_peaks else 0.14)
            ax.axhline(0.0, color="#6B7280", lw=0.6)
            ax.set_ylim(ymin - pad, ymax + pad)
        else:
            ax.set_ylim(0.0, ymax * headroom if ymax > 0 else 1.0)

        if invert_x:
            ax.invert_xaxis()

        # Automatic peak wavelength / wavenumber / energy annotation
        if plot_2d.annotate_peaks and len(x) >= 5:
            min_dist = max(1, len(x) // 25)
            pos_prom = max(abs(ymax), 1e-9) * 0.04
            p_idx, _ = find_peaks(y, distance=min_dist, prominence=pos_prom)
            candidates: list[tuple[float, int, bool]] = [
                (float(abs(y[i])), int(i), True) for i in p_idx if lo_x <= x[i] <= hi_x
            ]
            if plot_2d.kind == "ecd":
                neg_prom = max(abs(ymin), 1e-9) * 0.04
                n_idx, _ = find_peaks(-y, distance=min_dist, prominence=neg_prom)
                candidates.extend(
                    (float(abs(y[i])), int(i), False) for i in n_idx if lo_x <= x[i] <= hi_x
                )
            candidates.sort(key=lambda item: item[0], reverse=True)
            chosen = candidates[: plot_2d.max_peak_labels]
            y_span = max(ax.get_ylim()[1] - ax.get_ylim()[0], 1e-6)
            for _, idx, is_pos in chosen:
                px, py = float(x[idx]), float(y[idx])
                offset_y = (y_span * 0.035) if is_pos else (-y_span * 0.045)
                va = "bottom" if is_pos else "top"
                ax.annotate(
                    _peak_label_text(px, plot_2d.kind, plot_2d.x_unit),
                    xy=(px, py),
                    xytext=(px, py + offset_y),
                    ha="center",
                    va=va,
                    fontsize=max(5.8, float(preset["font_size"]) - 1.3),
                    fontweight="bold",
                    color="#1F2937",
                    arrowprops=dict(arrowstyle="-", color="#6B7280", lw=0.55),
                    zorder=5,
                )

        if plot_2d.show_sticks and len(sx) > 0:
            in_rng = (sx >= lo_x) & (sx <= hi_x)
            sx_v, sy_v = sx[in_rng], sy[in_rng]
            if len(sx_v) > 0:
                if ylabel_right:
                    ax2 = ax.twinx()
                    ax2.vlines(sx_v, 0.0, sy_v, color=plot_2d.stick_color, lw=0.85, alpha=0.85)
                    ax2.set_ylabel(ylabel_right, fontweight="bold", color=plot_2d.stick_color)
                    if plot_2d.kind == "ecd":
                        smax = max(float(np.abs(sy_v).max()), 1e-6)
                        ax2.set_ylim(-smax * 1.25, smax * 1.25)
                    else:
                        ax2.set_ylim(0.0, float(sy_v.max()) * 1.25)
                    ax2.tick_params(axis="y", direction="in", colors=plot_2d.stick_color)
                    ax.tick_params(axis="y", colors=plot_2d.line_color)
                else:
                    s_scale = max(ymax, 1e-6) * 0.65 / max(float(np.abs(sy_v).max()), 1e-9)
                    ax.vlines(sx_v, 0.0, sy_v * s_scale, color=plot_2d.stick_color, lw=0.65, alpha=0.75)

        if plot_2d.show_homo_line and homo_plot is not None:
            ax.axvline(homo_plot, color="#6B7280", ls="--", lw=0.9, label="HOMO")

        if has_overlay or (plot_2d.show_homo_line and homo_plot is not None):
            ax.legend(frameon=False, fontsize=float(preset["font_size"]) - 0.8, loc="best")

        if title:
            ax.set_title(title, fontsize=float(preset["font_size"]) + 0.8, fontweight="bold", pad=5)

        fig.tight_layout(pad=0.6)
        buf = BytesIO()
        fig.savefig(buf, format=fmt, dpi=dpi)
        plt.close(fig)
        return buf.getvalue()
    finally:
        plt.rcParams.update(rc_backup)
