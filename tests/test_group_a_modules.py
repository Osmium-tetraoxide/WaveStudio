"""End-to-end tests for WaveStudio V2.0 Group A modules (3: NCI/IGMH, 4: Hole-Electron, 5: Charges/Mayer/QTAIM)."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.composer.plot2d import render_plot2d_bytes
from backend.config import load_config
from backend.core.state import WorkspaceState
from backend.mesh.isosurface import get_colormap
from backend.models import (
    BcpOverlayLayer,
    BcpPoint,
    BondValueLabel,
    CameraPose,
    DualCubeLayer,
    Plot2DSettings,
    ProjectState,
    RenderSettings,
    SceneSpec,
)
from backend.renderers.vmd_tachyon import build_vmd_tcl, draw_value_labels_rgba
from backend.workflows.executor import execute_workflow

TDA_FCH = Path(r"E:\chem\calculation\examples\tdaweisuan 10.fch")
TDA_OUT = Path(r"E:\chem\calculation\examples\tdaweisuan 10.out")


def _cam() -> CameraPose:
    return CameraPose(
        projection="orthographic",
        target=(0.0, 0.0, 0.0),
        view_dir=(0.0, 0.0, 1.0),
        up=(0.0, 1.0, 0.0),
        ortho_height_angstrom=10.0,
        aspect=1.0,
    )


def test_module3_nci_real_and_scatter_plot(tmp_path: Path) -> None:
    if not TDA_FCH.is_file():
        pytest.skip("tdaweisuan 10.fch not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})
    res = execute_workflow("module3_igmh_nci", str(TDA_FCH), {"mode": "nci", "grid_quality": 1}, cfg)
    arts = res["artifacts"]
    assert Path(arts["isosurface_cube"]).is_file()
    assert Path(arts["sign_lambda2_rho_cube"]).is_file()
    assert Path(arts["scatter_txt"]).is_file()
    assert res["summary"]["mode"] == "nci"

    # Verify BGR colormap exists and scatter SVG/PDF render cleanly
    cmap = get_colormap("BGR")
    assert cmap(0.0)[2] > cmap(0.0)[0]  # Blue at low sign(l2)rho
    assert cmap(1.0)[0] > cmap(1.0)[2]  # Red at high sign(l2)rho

    s = Plot2DSettings(kind="nci_scatter", journal_preset="acs_single", x_range=(-0.05, 0.05))
    svg = render_plot2d_bytes(arts["scatter_txt"], s, fmt="svg")
    pdf = render_plot2d_bytes(arts["scatter_txt"], s, fmt="pdf")
    assert b"<svg" in svg and len(svg) > 3000
    assert b"%PDF-" in pdf and len(pdf) > 3000


def test_module4_hole_electron_real_and_vmd_tcl(tmp_path: Path) -> None:
    if not (TDA_FCH.is_file() and TDA_OUT.is_file()):
        pytest.skip("tdaweisuan 10.fch/.out not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})
    res = execute_workflow(
        "module4_hole_electron",
        str(TDA_FCH),
        {"state_index": 1, "grid_quality": 1, "isovalue": 0.002},
        cfg,
    )
    arts = res["artifacts"]
    s = res["summary"]
    assert Path(arts["hole_cube"]).is_file()
    assert Path(arts["electron_cube"]).is_file()
    assert isinstance(s.get("d_index_ang"), float)
    assert isinstance(s.get("sr_index"), float)
    assert isinstance(s.get("excitation_type"), str)
    assert len(s.get("table_rows", [])) == 1

    dual = DualCubeLayer(
        id="he_test",
        name="Hole-Electron S1",
        cube_a=arts["hole_cube"],
        cube_b=arts["electron_cube"],
        isovalue=0.002,
    )
    tcl = build_vmd_tcl(SceneSpec(layers=[dual]), _cam(), RenderSettings(), tmp_path / "w.tga", tmp_path / "b.tga")
    assert "WSMat_dual_0" in tcl
    assert "hole.cub" in tcl and "electron.cub" in tcl


def test_module5_charges_mayer_qtaim_and_mwproj(tmp_path: Path) -> None:
    if not TDA_FCH.is_file():
        pytest.skip("tdaweisuan 10.fch not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})

    # 1. Atomic charges (Hirshfeld + ADCH + CM5)
    r_chg = execute_workflow("module5_qtaim_charges", str(TDA_FCH), {"submode": "charges"}, cfg)
    chg_rows = r_chg["summary"]["table_rows"]
    assert len(chg_rows) == 23
    assert {"atom", "hirshfeld", "adch", "cm5"}.issubset(chg_rows[0].keys())

    # 2. Mayer bond orders
    r_may = execute_workflow("module5_qtaim_charges", str(TDA_FCH), {"submode": "mayer", "bond_order_threshold": 0.5}, cfg)
    may_rows = r_may["summary"]["table_rows"]
    assert len(may_rows) > 10
    assert may_rows[0]["mayer_bo"] >= may_rows[-1]["mayer_bo"]

    # 3. QTAIM (3,-1) BCP topology
    r_qtaim = execute_workflow("module5_qtaim_charges", str(TDA_FCH), {"submode": "qtaim"}, cfg)
    bcp_rows = r_qtaim["summary"]["table_rows"]
    cps_pdb = r_qtaim["artifacts"]["cps_pdb"]
    assert len(bcp_rows) >= 20
    assert Path(cps_pdb).is_file()

    pts = [BcpPoint(cp_index=int(r["cp_index"]), x=float(r["x"]), y=float(r["y"]), z=float(r["z"]), rho_au=r["rho_au"]) for r in bcp_rows[:5]]
    bcp_layer = BcpOverlayLayer(id="bcp_0", name="QTAIM BCP", cps_pdb=cps_pdb, bcp_points=pts)
    tcl = build_vmd_tcl(SceneSpec(layers=[bcp_layer]), _cam(), RenderSettings(), tmp_path / "w.tga", tmp_path / "b.tga")
    assert "CPs.pdb" in tcl and "mol selection {name N}" in tcl

    # .mwproj roundtrip with BcpOverlayLayer & DualCubeLayer
    ws = WorkspaceState()
    proj = ProjectState(
        scene=SceneSpec(
            layers=[
                bcp_layer,
                DualCubeLayer(id="he_0", name="HE", cube_a="hole.cub", cube_b="electron.cub"),
            ]
        )
    )
    mwproj = tmp_path / "v20_test.mwproj"
    ws.save_mwproj(mwproj, proj)
    loaded, _, _ = ws.load_mwproj(mwproj)
    assert len(loaded.scene.layers) == 2


def test_module5_lbo_nado_and_value_labels(tmp_path: Path) -> None:
    if not TDA_FCH.is_file():
        pytest.skip("tdaweisuan 10.fch not found")
    import numpy as np
    from PIL import Image

    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})

    # 1. Mayer rows now carry 0-based atom indices for 3D overlay
    r_may = execute_workflow("module5_qtaim_charges", str(TDA_FCH), {"submode": "mayer", "bond_order_threshold": 0.5}, cfg)
    may_rows = r_may["summary"]["table_rows"]
    assert len(may_rows) > 10
    assert {"atom_a_idx", "atom_b_idx", "mayer_bo"}.issubset(may_rows[0].keys())
    assert may_rows[0]["atom_a_idx"] >= 0 and may_rows[0]["atom_b_idx"] >= 0

    # 2. LBO (Laplacian Bond Order, 9 -> 8)
    r_lbo = execute_workflow("module5_qtaim_charges", str(TDA_FCH), {"submode": "lbo", "bond_order_threshold": 0.05}, cfg)
    lbo_rows = r_lbo["summary"]["table_rows"]
    assert len(lbo_rows) >= 15
    assert {"atom_a_idx", "atom_b_idx", "atom_a", "atom_b", "lbo"}.issubset(lbo_rows[0].keys())
    assert lbo_rows[0]["lbo"] >= lbo_rows[-1]["lbo"]

    # 3. NAdO (Natural Adaptive Orbital, 15->3 + 9->20->1 + 5->4 cube)
    r_nado = execute_workflow(
        "module5_qtaim_charges",
        str(TDA_FCH),
        {"submode": "nado", "atom_pair": "20,21", "nado_index": 1, "grid_quality": 1},
        cfg,
    )
    ns = r_nado["summary"]
    na = r_nado["artifacts"]
    assert ns["submode"] == "nado"
    assert ns["nado_sum"] > 1.0
    assert len(ns["table_rows"]) >= 3
    assert {"nado_index", "eigenvalue", "contrib_pct", "character"}.issubset(ns["table_rows"][0].keys())
    assert Path(na["nado_mwfn"]).is_file()
    assert Path(na["orbital_cube"]).is_file()

    # 4. VMD overlay draw_value_labels_rgba pixel verification
    atoms = [
        {"index": 0, "element": "C", "x": -1.0, "y": 0.0, "z": 0.0},
        {"index": 1, "element": "O", "x": 1.0, "y": 0.0, "z": 0.0},
    ]
    sc = SceneSpec(
        atom_value_labels={"0": "+0.312", "1": "-0.456"},
        bond_value_labels=[BondValueLabel(atom_a=0, atom_b=1, text="1.85", color="#0D9488")],
    )
    blank = Image.new("RGBA", (400, 300), (255, 255, 255, 0))
    drawn = draw_value_labels_rgba(blank, atoms, sc, _cam(), dark_text=True)
    arr = np.asarray(drawn)
    assert int(np.sum(arr[..., 3] > 200)) > 150
    # Verify both red (negative charge) and blue (positive charge) pixels were drawn
    assert int(np.sum((arr[..., 0] > 180) & (arr[..., 2] < 100) & (arr[..., 3] > 200))) > 10
    assert int(np.sum((arr[..., 2] > 180) & (arr[..., 0] < 100) & (arr[..., 3] > 200))) > 10

    # 5. .mwproj roundtrip with atom_value_labels & bond_value_labels
    ws = WorkspaceState()
    proj = ProjectState(scene=sc)
    mwproj = tmp_path / "value_labels_test.mwproj"
    ws.save_mwproj(mwproj, proj)
    loaded, _, _ = ws.load_mwproj(mwproj)
    assert loaded.scene.atom_value_labels == {"0": "+0.312", "1": "-0.456"}
    assert len(loaded.scene.bond_value_labels) == 1
    assert loaded.scene.bond_value_labels[0].text == "1.85"
    assert loaded.scene.bond_value_labels[0].color == "#0D9488"
