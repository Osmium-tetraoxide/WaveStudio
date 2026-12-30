"""End-to-end tests for WaveStudio V2.2 features:
1. Full AIM topology (NCP/BCP/RCP/CCP + Bond Paths + Ellipticity + Poincaré-Hopf + VMD Tcl)
2. Real-space grid (ELF single-sign) + multi-wavefunction diff density (5->0) + cube arithmetic (13->11)
3. Conceptual DFT: condensed Fukui functions & dual descriptor CDD (22->6/7 OW and 22->2/3 finite diff)
4. Enhanced DOS: PDOS fragments, OPDOS, Fermi line/shift, d-band center math, COHP/ICOHP, and linear-dep warning
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from backend.composer.plot2d import render_plot2d_bytes
from backend.config import load_config
from backend.core.runner import run_formchk
from backend.core.state import WorkspaceState
from backend.models import (
    BcpOverlayLayer,
    BcpPoint,
    CameraPose,
    OrbitalLayer,
    Plot2DSettings,
    ProjectState,
    RenderSettings,
    SceneSpec,
)
from backend.renderers.vmd_tachyon import build_vmd_tcl
from backend.workflows.executor import execute_workflow
from backend.workflows.parsers import compute_band_centers_from_dos_curve

TDA_FCH = Path(r"E:\chem\calculation\examples\tdaweisuan 10.fch")
BEN_CHK = Path(r"E:\chem\calculation\examples\ben-sp.chk")


def _cam() -> CameraPose:
    return CameraPose(
        projection="orthographic",
        target=(0.0, 0.0, 0.0),
        view_dir=(0.0, 0.0, 1.0),
        up=(0.0, 1.0, 0.0),
        ortho_height_angstrom=10.0,
        aspect=1.0,
    )


def test_aim_full_topology_bond_paths_and_vmd_tcl(tmp_path: Path) -> None:
    if not TDA_FCH.is_file():
        pytest.skip("tdaweisuan 10.fch not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})
    res = execute_workflow("module5_qtaim_charges", str(TDA_FCH), {"submode": "qtaim"}, cfg)
    s = res["summary"]
    a = res["artifacts"]

    assert s["bcp_count"] >= 20
    assert s["rcp_count"] >= 1
    assert s["path_count"] >= 20
    assert Path(a["cps_pdb"]).is_file()
    assert Path(a["paths_pdb"]).is_file()
    assert Path(a["paths_txt"]).is_file()
    assert len(s["bond_paths"]) >= 20
    assert len(s["bond_paths"][0]) >= 2

    pts = [
        BcpPoint(
            cp_index=int(r["cp_index"]),
            cp_type=str(r["cp_type"]),
            x=float(r["x"]),
            y=float(r["y"]),
            z=float(r["z"]),
            rho_au=r.get("rho_au"),
            ellipticity=r.get("ellipticity"),
        )
        for r in s["table_rows"][:6]
    ]
    layer = BcpOverlayLayer(
        id="aim_0",
        name="AIM Full",
        cps_pdb=a["cps_pdb"],
        bcp_points=pts,
        paths_pdb=a["paths_pdb"],
        bond_paths=[[(float(p[0]), float(p[1]), float(p[2])) for p in path] for path in s["bond_paths"][:5]],
    )
    tcl = build_vmd_tcl(SceneSpec(layers=[layer]), _cam(), RenderSettings(), tmp_path / "w.tga", tmp_path / "b.tga")
    assert "CPs.pdb" in tcl and "name N" in tcl and "name O" in tcl and "paths.pdb" in tcl

    ws = WorkspaceState()
    mwproj = tmp_path / "aim_v22.mwproj"
    ws.save_mwproj(mwproj, ProjectState(scene=SceneSpec(layers=[layer])))
    loaded, _, _ = ws.load_mwproj(mwproj)
    assert isinstance(loaded.scene.layers[0], BcpOverlayLayer)
    assert loaded.scene.layers[0].show_paths is True
    assert len(loaded.scene.layers[0].bond_paths) == 5


def test_grid_single_wf_diff_and_cube_op(tmp_path: Path) -> None:
    if not BEN_CHK.is_file():
        pytest.skip("ben-sp.chk not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})
    ben_fchk = tmp_path / "ben.fchk"
    run_formchk(BEN_CHK, ben_fchk, cfg)

    # 1. Single-file ELF (unsigned -> dual_sign=False)
    r_elf = execute_workflow(
        "module5_grid_diff",
        str(ben_fchk),
        {"submode": "single", "func_code": "elf", "grid_quality": 1},
        cfg,
    )
    elf_cub = Path(r_elf["artifacts"]["grid_cube"])
    assert elf_cub.is_file() and elf_cub.stat().st_size > 1000
    assert r_elf["summary"]["dual_sign"] is False

    orb = OrbitalLayer(
        id="elf_0",
        name="ELF",
        cube_file=str(elf_cub),
        isovalue=0.8,
        dual_sign=False,
    )
    tcl = build_vmd_tcl(SceneSpec(layers=[orb]), _cam(), RenderSettings(), tmp_path / "w.tga", tmp_path / "b.tga")
    assert "Isosurface 0.800000" in tcl
    assert "Isosurface -0.800000" not in tcl

    # 2. Multi-wavefunction difference density (Menu 5->0)
    r_diff = execute_workflow(
        "module5_grid_diff",
        str(ben_fchk),
        {"submode": "wf_diff", "func_code": "rho", "grid_quality": 1, "ref_files": [str(ben_fchk)], "ref_ops": ["-"]},
        cfg,
    )
    diff_cub = Path(r_diff["artifacts"]["grid_cube"])
    assert diff_cub.is_file() and diff_cub.stat().st_size > 1000
    assert r_diff["summary"]["dual_sign"] is True

    # 3. Cube file arithmetic (Menu 13->11)
    r_op = execute_workflow(
        "module5_grid_diff",
        str(elf_cub),
        {"submode": "cube_op", "cube_op": "subtract", "cube_b": str(elf_cub)},
        cfg,
    )
    op_cub = Path(r_op["artifacts"]["grid_cube"])
    assert op_cub.is_file() and op_cub.stat().st_size > 1000


def test_cdft_finite_diff_and_orbital_weighted(tmp_path: Path) -> None:
    if not TDA_FCH.is_file():
        pytest.skip("tdaweisuan 10.fch not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})

    # 1. Single-file Orbital-Weighted OW Fukui & OW-DD (22->6 + 22->7)
    r_ow = execute_workflow(
        "module5_cdft",
        str(TDA_FCH),
        {"submode": "orbital_weighted", "delta_au": 0.1, "generate_3d_cube": True, "cube_function": "dd", "grid_quality": 1},
        cfg,
    )
    ow_rows = r_ow["summary"]["table_rows"]
    assert len(ow_rows) == 23
    assert {"atom_index", "atom", "f_plus", "f_minus", "f0", "cdd"}.issubset(ow_rows[0].keys())
    assert Path(r_ow["artifacts"]["cdft_cube"]).is_file()
    assert r_ow["summary"]["dual_sign"] is True

    # 2. Classic 3-state finite difference CDFT (22->2 + 22->3)
    r_fd = execute_workflow(
        "module5_cdft",
        str(TDA_FCH),
        {
            "submode": "finite_diff",
            "file_n_plus_1": str(TDA_FCH),
            "file_n_minus_1": str(TDA_FCH),
            "generate_3d_cube": True,
            "cube_function": "dd",
            "grid_quality": 1,
        },
        cfg,
    )
    fd_rows = r_fd["summary"]["table_rows"]
    assert len(fd_rows) == 23
    assert {"q_N", "f_minus", "f_plus", "f0", "cdd"}.issubset(fd_rows[0].keys())
    assert Path(r_fd["artifacts"]["cdft_txt"]).is_file()
    assert Path(r_fd["artifacts"]["cdft_cube"]).is_file()
    assert "E_N_au" in r_fd["summary"]["global_descriptors"]


def test_dos_pdos_opdos_fermi_dband_and_cohp(tmp_path: Path) -> None:
    # 1. Exact analytical check for d-band center helper: symmetric Gaussian centered at -2.0 eV
    xs = np.linspace(-10.0, 4.0, 1401)
    tdos = np.exp(-0.5 * ((xs + 2.0) / 0.8) ** 2)
    opdos = 0.2 * np.sin(xs)
    pdos1 = np.exp(-0.5 * ((xs + 2.0) / 0.5) ** 2)
    synth = tmp_path / "synth_dos.txt"
    np.savetxt(synth, np.column_stack([xs, tdos, opdos, pdos1]))
    bcs = compute_band_centers_from_dos_curve(synth, ["Fe d-band"], fermi_energy=0.0, occupied_only=False)
    assert len(bcs) == 1
    assert bcs[0]["band_center"] is not None
    assert abs(bcs[0]["band_center"] - (-2.0)) < 1e-3

    # 2. Real PDOS + OPDOS + Fermi + d-band center + COHP on ben-sp.chk
    if not BEN_CHK.is_file():
        pytest.skip("ben-sp.chk not found")
    cfg = load_config().model_copy(update={"runs_dir": str(tmp_path)})
    res = execute_workflow(
        "module6_tdos",
        str(BEN_CHK),
        {
            "x_unit": "eV",
            "enable_pdos": True,
            "pdos_fragments": [
                {"label": "C ring", "atom_spec": "1-6", "shell": ""},
                {"label": "H shell", "atom_spec": "7-12", "shell": ""},
            ],
            "show_opdos": True,
            "show_fermi_line": True,
            "shift_to_fermi": True,
            "compute_d_band_center": True,
            "enable_cohp": True,
        },
        cfg,
    )
    s = res["summary"]
    a = res["artifacts"]
    assert Path(a["curve_txt"]).is_file()
    dos_arr = np.loadtxt(a["curve_txt"])
    assert dos_arr.shape[1] >= 5
    assert Path(a["cohp_curve_txt"]).is_file()
    assert isinstance(s.get("icohp_ev"), float) and s["icohp_ev"] < 0.0
    assert len(s.get("band_centers", [])) >= 2

    # Render SVG & PDF for tdos (PDOS+OPDOS+Fermi shift), cohp, and combined dos_cohp
    p_dos = Plot2DSettings(
        kind="tdos",
        x_unit="eV",
        show_homo_line=True,
        shift_to_fermi=True,
        show_opdos=True,
        pdos_labels=s["pdos_labels"],
    )
    svg_dos = render_plot2d_bytes(a["curve_txt"], p_dos, homo_energy=s["homo_energy_au"], fmt="svg")
    assert b"<svg" in svg_dos and len(svg_dos) > 3000

    p_cohp = Plot2DSettings(
        kind="cohp",
        x_unit="eV",
        show_homo_line=True,
        shift_to_fermi=True,
        icohp_ev=s["icohp_ev"],
        cohp_curve_path=a["cohp_curve_txt"],
    )
    svg_cohp = render_plot2d_bytes(a["cohp_curve_txt"], p_cohp, homo_energy=s["homo_energy_au"], fmt="svg")
    assert b"<svg" in svg_cohp and b"ICOHP" in svg_cohp

    p_both = Plot2DSettings(
        kind="dos_cohp",
        dos_view_mode="dos_cohp",
        x_unit="eV",
        show_homo_line=True,
        shift_to_fermi=True,
        show_opdos=True,
        pdos_labels=s["pdos_labels"],
        icohp_ev=s["icohp_ev"],
        cohp_curve_path=a["cohp_curve_txt"],
    )
    pdf_both = render_plot2d_bytes(a["curve_txt"], p_both, homo_energy=s["homo_energy_au"], fmt="pdf")
    assert b"%PDF-" in pdf_both and len(pdf_both) > 4000

    # 3. Verify linear-dependent diffuse basis (tdaweisuan 10.fch) warns gracefully without crashing DOS
    if TDA_FCH.is_file():
        r_warn = execute_workflow(
            "module6_tdos",
            str(TDA_FCH),
            {"x_unit": "eV", "enable_cohp": True},
            cfg,
        )
        assert Path(r_warn["artifacts"]["curve_txt"]).is_file()
        assert "cohp_warning" in r_warn["summary"]
