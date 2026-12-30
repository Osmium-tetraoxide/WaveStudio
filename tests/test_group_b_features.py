"""Tests for WaveStudio V1.5 Group B features (B4 FMO grid, B5 2D editing/overlay, B6 measurements)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.composer.fmo_grid import compose_fmo_grid, shared_crop_rgba_panels
from backend.composer.plot2d import broaden_sticks, parse_experimental_xy, render_plot2d_bytes
from backend.core.state import WorkspaceState
from backend.models import BackgroundSpec, CameraPose, GeometryMeasurement, Plot2DSettings, ProjectState, SceneSpec
from backend.renderers.vmd_tachyon import compute_measurement_value, draw_measurements_rgba


def test_b4_shared_crop_and_compose_fmo_grid() -> None:
    def _mock_panel(x0: int, y0: int, x1: int, y1: int, rgba: tuple[int, int, int, int]) -> Image.Image:
        img = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
        arr = np.asarray(img).copy()
        arr[y0:y1, x0:x1] = rgba
        return Image.fromarray(arr, mode="RGBA")

    p_h1 = _mock_panel(60, 80, 220, 210, (36, 115, 217, 255))
    p_h = _mock_panel(50, 70, 240, 230, (230, 107, 26, 255))
    p_l = _mock_panel(70, 90, 210, 200, (36, 115, 217, 255))
    p_l1 = _mock_panel(80, 60, 230, 220, (230, 107, 26, 255))

    cropped = shared_crop_rgba_panels([p_h1, p_h, p_l, p_l1], pad=10)
    sizes = {im.size for im in cropped}
    assert len(sizes) == 1
    cw, ch = next(iter(sizes))
    assert cw == (240 - 50) + 20
    assert ch == (230 - 60) + 20

    panels = [
        {"label": "HOMO-1", "energy_ev": -6.82, "image": p_h1},
        {"label": "HOMO", "energy_ev": -5.41, "image": p_h},
        {"label": "LUMO", "energy_ev": -1.92, "image": p_l},
        {"label": "LUMO+1", "energy_ev": -0.78, "image": p_l1},
    ]
    out_2x2 = compose_fmo_grid(panels, BackgroundSpec(mode="white"), gap_ev=3.49, layout="2x2", title="H2O FMO")
    assert out_2x2.width > 800 and out_2x2.height > 800

    out_ladder = compose_fmo_grid(panels, BackgroundSpec(mode="solid", solid_color="#0F172A"), gap_ev=3.49, layout="ladder")
    assert out_ladder.width > out_ladder.height * 2


def test_b5_broaden_sticks_and_exp_overlay(tmp_path: Path) -> None:
    sticks = np.array([[386.3, 0.75], [276.1, 0.235], [357.6, 0.0]], dtype=np.float64)

    x_g_narrow, y_g_narrow, _, _ = broaden_sticks(sticks, "uvvis", "gaussian", 0.2, "nm")
    x_g_wide, y_g_wide, _, _ = broaden_sticks(sticks, "uvvis", "gaussian", 0.6, "nm")
    assert float(y_g_narrow.max()) > float(y_g_wide.max())

    x_l, y_l, _, _ = broaden_sticks(sticks, "uvvis", "lorentzian", 0.4, "nm")
    assert len(x_l) == 1500 and float(y_l.max()) > 0

    x_ev, y_ev, sx_ev, _ = broaden_sticks(sticks, "uvvis", "gaussian", 0.4, "eV")
    assert 2.0 < float(sx_ev.min()) < float(sx_ev.max()) < 6.0
    assert float(y_ev.max()) > 0

    # Parse experimental CSV with header & comment
    exp_csv = tmp_path / "exp_uv.csv"
    exp_csv.write_text(
        "# Measured UV-Vis\nwavelength_nm,absorbance\n250,0.12\n280,0.45\n330,0.08\n385,0.92\n420,0.05\n",
        encoding="utf-8",
    )
    parsed = parse_experimental_xy(exp_csv)
    assert parsed.shape == (5, 2)
    assert parsed[0, 0] == pytest.approx(250.0)

    curve_txt = tmp_path / "curve.txt"
    line_txt = tmp_path / "line.txt"
    np.savetxt(curve_txt, np.column_stack([x_g_wide, y_g_wide]))
    np.savetxt(line_txt, sticks)

    settings = Plot2DSettings(
        kind="uvvis",
        journal_preset="acs_single",
        broadening="lorentzian",
        fwhm=0.35,
        x_unit="nm",
        x_range=(240.0, 440.0),
        annotate_peaks=True,
        max_peak_labels=3,
        exp_overlay_path=str(exp_csv),
        exp_overlay_label="Exp.",
        exp_normalize=True,
        recompute_broadening=True,
    )
    svg = render_plot2d_bytes(curve_txt, settings, line_path=line_txt, fmt="svg")
    pdf = render_plot2d_bytes(curve_txt, settings, line_path=line_txt, fmt="pdf")
    assert b"<svg" in svg and len(svg) > 5000
    assert b"%PDF-" in pdf and len(pdf) > 5000


def test_b6_geometry_measurements_math_render_and_mwproj(tmp_path: Path) -> None:
    atoms = [
        {"index": 0, "element": "C", "x": 0.0, "y": 0.0, "z": 0.0},
        {"index": 1, "element": "O", "x": 1.5, "y": 0.0, "z": 0.0},
        {"index": 2, "element": "N", "x": 1.5, "y": 1.5, "z": 0.0},
        {"index": 3, "element": "H", "x": 1.5, "y": 1.5, "z": 1.0},
    ]
    by_idx = {a["index"]: a for a in atoms}

    md = GeometryMeasurement(id="m1", kind="distance", atom_indices=[0, 1])
    ma = GeometryMeasurement(id="m2", kind="angle", atom_indices=[0, 1, 2])
    mt = GeometryMeasurement(id="m3", kind="dihedral", atom_indices=[0, 1, 2, 3])

    t_d, _, _ = compute_measurement_value(by_idx, md)  # type: ignore[misc]
    t_a, _, _ = compute_measurement_value(by_idx, ma)  # type: ignore[misc]
    t_t, _, _ = compute_measurement_value(by_idx, mt)  # type: ignore[misc]
    assert t_d == "1.500 Å"
    assert t_a == "90.0°"
    assert abs(float(t_t.rstrip("°"))) == pytest.approx(90.0, abs=0.1)

    cam = CameraPose(
        projection="orthographic",
        target=(0.75, 0.75, 0.0),
        view_dir=(0.0, 0.0, 1.0),
        up=(0.0, 1.0, 0.0),
        ortho_height_angstrom=6.0,
        aspect=1.0,
    )
    blank = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    sc = SceneSpec(measurements=[md, ma, mt])
    drawn = np.asarray(draw_measurements_rgba(blank, atoms, sc, cam, dark_text=True))
    assert int(np.sum(drawn[..., 3] > 200)) > 200

    # Roundtrip in .mwproj with extended plot_2d settings
    ws = WorkspaceState()
    proj = ProjectState(
        scene=sc,
        plot_2d=Plot2DSettings(
            kind="uvvis",
            annotate_peaks=True,
            max_peak_labels=4,
            exp_overlay_label="Lab UV",
            exp_normalize=True,
            recompute_broadening=True,
        ),
    )
    mwproj = tmp_path / "v15_test.mwproj"
    ws.save_mwproj(mwproj, proj)
    loaded, _, _ = ws.load_mwproj(mwproj)
    assert len(loaded.scene.measurements) == 3
    assert loaded.plot_2d is not None and loaded.plot_2d.annotate_peaks is True
