"""End-to-end tests for WaveStudio V2.3 features:
- A3: 2D Real-Space Plane Filled Contour Map (Menu 4: ELF 3-atom plane + Laplacian XY plane + SVG/PDF)
- B1: Excited-State Suite (TDDFT summary table, TDM 18->2 heatmap, IFCT 18->8 Hirshfeld matrix)
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from backend.composer.plot2d import render_plot2d_bytes
from backend.config import load_config
from backend.models import Plot2DSettings
from backend.workflows.executor import execute_workflow
from backend.workflows.parsers import parse_tmat_txt

TDA_FCH = Path(r"E:\chem\calculation\examples\tdaweisuan 10.fch")
TDA_OUT = Path(r"E:\chem\calculation\examples\tdaweisuan 10.out")


def test_plane2d_elf_and_laplacian_svg_pdf(tmp_path: Path) -> None:
    if not TDA_FCH.is_file():
        pytest.skip("tdaweisuan 10.fch not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})

    # 1. ELF on 3-atom plane (1,2,3)
    r_elf = execute_workflow(
        "module5_plane2d",
        str(TDA_FCH),
        {"func_code": "elf", "plane_mode": "3atoms", "plane_atoms": "1,2,3", "grid_points": 50},
        cfg,
    )
    plane_elf = Path(r_elf["artifacts"]["plane_txt"])
    assert plane_elf.is_file() and plane_elf.stat().st_size > 1000
    s_elf = Plot2DSettings(
        kind="plane2d",
        plane_func="elf",
        plane_colormap="jet",
        plane_show_contours=True,
        plane_show_atoms=True,
        plane_pdb_path=r_elf["artifacts"]["geometry_pdb"],
    )
    svg = render_plot2d_bytes(plane_elf, s_elf, title="ELF 2D Cut", fmt="svg")
    pdf = render_plot2d_bytes(plane_elf, s_elf, title="ELF 2D Cut", fmt="pdf")
    assert b"<svg" in svg and len(svg) > 5000
    assert b"%PDF-" in pdf and len(pdf) > 5000

    # 2. Laplacian on XY plane (z = 0)
    r_lap = execute_workflow(
        "module5_plane2d",
        str(TDA_FCH),
        {"func_code": "laplacian", "plane_mode": "xy", "plane_offset": 0.0, "grid_points": 45},
        cfg,
    )
    plane_lap = Path(r_lap["artifacts"]["plane_txt"])
    assert plane_lap.is_file()
    s_lap = Plot2DSettings(
        kind="plane2d",
        plane_func="laplacian",
        plane_colormap="RdBu_r",
        plane_show_contours=True,
        plane_show_atoms=True,
        plane_pdb_path=r_lap["artifacts"]["geometry_pdb"],
    )
    svg_lap = render_plot2d_bytes(plane_lap, s_lap, fmt="svg")
    assert b"<svg" in svg_lap and len(svg_lap) > 5000


def test_b1_tddft_summary_table(tmp_path: Path) -> None:
    if not TDA_OUT.is_file():
        pytest.skip("tdaweisuan 10.out not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})
    res = execute_workflow(
        "module4_hole_electron",
        str(TDA_OUT),
        {"submode": "summary_table"},
        cfg,
    )
    rows = res["summary"]["table_rows"]
    assert len(rows) == 10
    s1 = rows[0]
    assert s1["state"] == "S1"
    assert abs(s1["E_exc (eV)"] - 3.2095) < 1e-3
    assert abs(s1["λ (nm)"] - 386.30) < 0.1
    assert abs(s1["f"] - 0.7503) < 1e-3
    assert "H→L" in s1["Major Transitions"]


def test_b1_tdm_heatmap_and_svg(tmp_path: Path) -> None:
    if not (TDA_FCH.is_file() and TDA_OUT.is_file()):
        pytest.skip("tdaweisuan 10.fch/.out not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})
    res = execute_workflow(
        "module4_hole_electron",
        str(TDA_FCH),
        {"submode": "tdm", "state_index": 1, "include_hydrogens": False},
        cfg,
    )
    tmat_p = Path(res["artifacts"]["tmat_txt"])
    assert tmat_p.is_file()
    mat = parse_tmat_txt(tmat_p)
    assert mat.shape == (14, 14)
    assert len(res["summary"]["matrix_labels"]) == 14
    assert np.max(mat) > 0.01

    p = Plot2DSettings(
        kind="tdm",
        plane_colormap="inferno",
        matrix_labels=res["summary"]["matrix_labels"],
        matrix_subtitle=res["summary"]["matrix_subtitle"],
    )
    svg = render_plot2d_bytes(tmat_p, p, fmt="svg")
    pdf = render_plot2d_bytes(tmat_p, p, fmt="pdf")
    assert b"<svg" in svg and len(svg) > 4000
    assert b"%PDF-" in pdf and len(pdf) > 4000


def test_b1_ifct_hirshfeld_and_heatmap(tmp_path: Path) -> None:
    if not (TDA_FCH.is_file() and TDA_OUT.is_file()):
        pytest.skip("tdaweisuan 10.fch/.out not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})
    res = execute_workflow(
        "module4_hole_electron",
        str(TDA_FCH),
        {
            "submode": "ifct",
            "state_index": 1,
            "ifct_partition": "hirshfeld",
            "ifct_fragments": [
                {"label": "Donor", "atom_spec": "1-15"},
                {"label": "Acceptor", "atom_spec": "16-23"},
            ],
        },
        cfg,
    )
    s = res["summary"]
    mat_p = Path(res["artifacts"]["ifct_matrix_txt"])
    assert mat_p.is_file()
    assert s["ct_intrinsic_pct"] is not None and 40.0 < s["ct_intrinsic_pct"] < 70.0
    assert s["le_intrinsic_pct"] is not None and 30.0 < s["le_intrinsic_pct"] < 60.0
    assert len(s["table_rows"]) == 3  # 2 fragments + 1 transfer pair

    p = Plot2DSettings(
        kind="ifct",
        matrix_labels=s["matrix_labels"],
        matrix_subtitle=s["matrix_subtitle"],
    )
    svg = render_plot2d_bytes(mat_p, p, fmt="svg")
    assert b"<svg" in svg and b"IFCT" in svg
