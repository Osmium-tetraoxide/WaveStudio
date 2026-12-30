"""Real end-to-end Phase 3 workflow tests against user chemistry test files (read-only)."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pytest
from jsonschema import Draft202012Validator
from PIL import Image

from backend.composer.colorbar import compose_publication_image
from backend.composer.exporters import export_citations_bib, export_table
from backend.composer.plot2d import render_plot2d_bytes
from backend.config import SCHEMAS_DIR, load_config
from backend.core.camera_sync import auto_frame_camera
from backend.core.runner import sha256_file
from backend.handoff.blender_kit import export_blender_handoff_kit
from backend.mesh.cube_io import read_cube
from backend.mesh.isosurface import extract_isosurface, pack_wsm1, unpack_wsm1
from backend.models import (
    BackgroundSpec,
    ColorbarSpec,
    EspLayer,
    GradientSpec,
    OrbitalLayer,
    Plot2DSettings,
    RenderSettings,
    SceneSpec,
)
from backend.renderers.vmd_tachyon import render_vmd_foreground_rgba
from backend.workflows.executor import execute_workflow
from backend.workflows.parsers import parse_pdb_atoms_and_bonds

DEV_PATHS_FILE = Path(__file__).resolve().parent.parent / "probes" / "local_paths.json"


@pytest.fixture(scope="module")
def local_paths() -> dict:
    if not DEV_PATHS_FILE.is_file():
        pytest.skip("probes/local_paths.json missing")
    return json.loads(DEV_PATHS_FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def real_cfg(tmp_path_factory: pytest.TempPathFactory):
    cfg = load_config()
    cfg.runs_dir = str(tmp_path_factory.mktemp("wavestudio_runs"))
    return cfg


def test_full_real_pipeline_benzene_h2o_spectra_handoff(local_paths: dict, real_cfg, tmp_path: Path) -> None:
    ben_chk = Path(local_paths["test_data"]["ben_sp_chk"])
    h2o_chk = Path(local_paths["test_data"]["h2o_chk"])
    tda_out = Path(local_paths["test_data"]["tdaweisuan_out"])
    yix_out = Path(local_paths["test_data"]["yixianan_out"])

    ben_sha_before = sha256_file(ben_chk)
    h2o_sha_before = sha256_file(h2o_chk)

    # 1. H2O convert_chk
    h2o_conv = execute_workflow("convert_chk", str(h2o_chk), {}, real_cfg)
    assert Path(h2o_conv["artifacts"]["fchk"]).is_file()
    assert sha256_file(h2o_chk) == h2o_sha_before

    # 2. Benzene inspect_wavefunction (auto-converts .chk -> .fchk + reads orginfo.txt)
    insp = execute_workflow("inspect_wavefunction", str(ben_chk), {}, real_cfg)
    s = insp["summary"]
    assert s["formula"] == "H6 C6"
    assert s["atom_count"] == 12
    assert s["homo_index"] == 21
    assert s["lumo_index"] == 22
    assert s["gap_ev"] > 5.0
    ben_fchk = insp["artifacts"]["converted_fchk"]

    # 3. Module 1 (HOMO) -> PyMCubes WSM1 (full + LOD) -> VMD 2.0 TachyonInternal render
    m1 = execute_workflow("module1_orbital", ben_fchk, {"orbital_selector": "h", "grid_quality": 2}, real_cfg)
    orb_cub = m1["artifacts"]["orbital_cube"]
    orb_pdb = m1["artifacts"]["geometry_pdb"]
    full_m = extract_isosurface(orb_cub, 0.04, downsample=1)
    lod_m = extract_isosurface(orb_cub, 0.04, downsample=2)
    assert full_m.positions.shape[0] > lod_m.positions.shape[0] > 0
    assert unpack_wsm1(pack_wsm1(full_m)).positions.shape == full_m.positions.shape

    # Auto-frame camera with generous margin from cube + atoms
    cube_orb = read_cube(orb_cub)
    pts_for_cam = np.vstack([cube_orb.atom_coords_ang, full_m.positions])
    cam_m1 = auto_frame_camera(pts_for_cam, view_dir=(0.40, 0.72, 0.56), up=(0.0, 0.62, -0.78), margin_ratio=0.14)
    sc_m1 = SceneSpec(
        molecule_style="cpk",
        atom_scale=0.8,
        bond_radius=0.28,
        layers=[OrbitalLayer(id="homo", name="HOMO", visible=True, cube_file=orb_cub, isovalue=0.04)],
    )
    rs_fast = RenderSettings(width_px=800, height_px=800, aa_samples=6, ao_enabled=True, ao_samples=6)
    fg_homo, stats_homo = render_vmd_foreground_rgba(sc_m1, cam_m1, rs_fast, tmp_path / "render_m1", real_cfg, molecule_pdb=orb_pdb)
    assert stats_homo["opaque_mean_abs_diff"] < 1.5
    homo_out = tmp_path / "render_m1" / "homo_final.png"
    compose_publication_image(fg_homo, BackgroundSpec(mode="white")).convert("RGB").save(homo_out)
    assert homo_out.is_file()

    # 4. Module 2 (ESP + cubegen) -> WSM1 with scalars -> VMD 2.0 render -> seamless dark gradient colorbar
    m2 = execute_workflow("module2_esp", ben_fchk, {"grid_preset": "medium"}, real_cfg)
    assert m2["summary"]["cubegen_invoked"] is True
    assert m2["summary"]["min_val_kcal"] < -15.0
    assert m2["summary"]["max_val_kcal"] > 12.0
    assert len(m2["summary"]["extrema_rows"]) >= 8

    dens_cub = m2["artifacts"]["density_cube"]
    esp_cub = m2["artifacts"]["esp_cube"]
    ext_pdb = m2["artifacts"]["extrema_pdb"]
    esp_mesh = extract_isosurface(dens_cub, 0.001, scalar_cube_path=esp_cub)
    assert esp_mesh.scalars is not None and esp_mesh.scalars.min() < -0.02

    pts_esp = np.vstack([read_cube(dens_cub).atom_coords_ang, esp_mesh.positions])
    cam_esp = auto_frame_camera(pts_esp, view_dir=(0.35, 0.72, 0.60), up=(0.0, 0.64, -0.77), margin_ratio=0.14)
    sc_esp = SceneSpec(
        molecule_style="cpk",
        layers=[
            EspLayer(
                id="esp",
                name="ESP Surface",
                visible=True,
                density_cube=dens_cub,
                esp_cube=esp_cub,
                extrema_pdb=ext_pdb,
                density_isovalue=0.001,
                colormap="RWB",
                color_range=(-18.83, 18.83),
                unit="kcal/mol",
                show_extrema=True,
            )
        ],
    )
    fg_esp, stats_esp = render_vmd_foreground_rgba(sc_esp, cam_esp, rs_fast, tmp_path / "render_m2", real_cfg)
    assert stats_esp["opaque_mean_abs_diff"] < 1.0

    bg_dark_grad = BackgroundSpec(
        mode="gradient",
        gradient=GradientSpec(type="linear", start_color="#0F172A", end_color="#1E3A5F", angle_deg=180),
    )
    cb_spec = ColorbarSpec(enabled=True, position="right", title="ESP", unit="kcal/mol", ticks=5, text_color_mode="auto")
    esp_dark = compose_publication_image(fg_esp, bg_dark_grad, cb_spec, colormap="RWB", vmin=-18.83, vmax=18.83, dpi=300)
    # Persist a copy inside probes/out/phase3_verify for visual inspection!
    verify_dir = Path(__file__).resolve().parent.parent / "probes" / "out" / "phase3_verify"
    verify_dir.mkdir(parents=True, exist_ok=True)
    esp_dark_path = verify_dir / "esp_phase3_seamless_dark.png"
    esp_dark.convert("RGB").save(esp_dark_path, dpi=(300, 300))
    assert esp_dark_path.is_file()

    # Verify NO vertical gradient seam near top border
    arr = np.asarray(esp_dark.convert("RGB"), dtype=np.float32)
    assert float(np.max(np.abs(np.diff(arr[4, :, :], axis=0)))) < 2.0

    # Export ESP extrema table & citations
    export_table(m2["summary"]["extrema_rows"], tmp_path / "esp.csv", fmt="csv")
    export_table(m2["summary"]["extrema_rows"], tmp_path / "esp.xlsx", fmt="xlsx")
    _, tex = export_table(m2["summary"]["extrema_rows"], tmp_path / "esp.tex", fmt="latex")
    assert r"\toprule" in tex
    _, bib = export_citations_bib(m2["citations_used"], tmp_path / "citations.bib")
    assert "Lu2012ESP" in bib and "Liu2021MPI" in bib

    # 5. Module 6 (UV-Vis spaced filename, IR, TDOS) — assert ZERO missing-glyph warnings!
    m6_uv = execute_workflow("module6_uvvis", str(tda_out), {}, real_cfg)
    m6_ir = execute_workflow("module6_ir", str(yix_out), {}, real_cfg)
    m6_dos = execute_workflow("module6_tdos", ben_fchk, {}, real_cfg)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        svg_uv = render_plot2d_bytes(
            m6_uv["artifacts"]["curve_txt"],
            Plot2DSettings(kind="uvvis", journal_preset="acs_single", x_unit="nm"),
            line_path=m6_uv["artifacts"]["line_txt"],
            title="UV-Vis",
            fmt="svg",
        )
        svg_ir = render_plot2d_bytes(
            m6_ir["artifacts"]["curve_txt"],
            Plot2DSettings(kind="ir", journal_preset="nature_single", x_unit="cm^-1", invert_x=True),
            line_path=m6_ir["artifacts"]["line_txt"],
            title="IR",
            fmt="svg",
        )
        svg_dos = render_plot2d_bytes(
            m6_dos["artifacts"]["curve_txt"],
            Plot2DSettings(kind="tdos", journal_preset="rsc_single", x_unit="a.u.", show_homo_line=True),
            line_path=m6_dos["artifacts"]["line_txt"],
            homo_energy=m6_dos["summary"]["homo_energy_au"],
            title="TDOS",
            fmt="svg",
        )
    glyph_warns = [str(w.message) for w in caught if "missing from font" in str(w.message).lower()]
    assert not glyph_warns, f"Unexpected missing-glyph warnings: {glyph_warns}"
    assert b"<svg" in svg_uv and b"<svg" in svg_ir and b"<svg" in svg_dos

    # 6. Blender AI Handoff Kit validated against frozen schema
    kit = export_blender_handoff_kit(
        output_root=tmp_path / "handoff",
        molecule_pdb=Path(orb_pdb),
        molecule_formula="H6 C6",
        reference_figure_path=esp_dark_path,
        scene=sc_esp,
        camera=cam_esp,
        background=bg_dark_grad,
        module="module_2",
    )
    spec_data = json.loads(Path(kit["scene_spec_path"]).read_text(encoding="utf-8"))
    schema = json.loads((SCHEMAS_DIR / "blender_handoff.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(spec_data)
    assert Path(kit["prompt_path"]).is_file()
    assert any(f.endswith(".ply") for f in kit["files"])

    # Confirm ZERO mutation to source files in e:\chem\calculation\examples\
    assert sha256_file(ben_chk) == ben_sha_before
    assert sha256_file(h2o_chk) == h2o_sha_before
