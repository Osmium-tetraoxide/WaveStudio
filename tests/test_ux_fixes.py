"""Regression tests for WaveStudio UX fixes: adaptive ESP range, sibling auto-pairing, and runs_dir precedence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.config import load_config
from backend.core.state import WorkspaceState
from backend.models import CameraPose, EspLayer, OrbitalLayer, ProjectState, RenderSettings, SceneSpec
from backend.renderers.vmd_tachyon import build_vmd_tcl, draw_atom_labels_rgba
from backend.workflows.executor import compute_adaptive_esp_range, resolve_workflow_input


def test_compute_adaptive_esp_range_anion() -> None:
    rng, sym = compute_adaptive_esp_range(-127.99, -9.88)
    assert sym is False
    assert rng == (-128.0, -9.9)


def test_compute_adaptive_esp_range_cation() -> None:
    rng, sym = compute_adaptive_esp_range(35.24, 118.42)
    assert sym is False
    assert rng == (35.2, 118.4)


def test_compute_adaptive_esp_range_neutral() -> None:
    rng, sym = compute_adaptive_esp_range(-20.0, 16.0)
    assert sym is True
    assert rng == (-18.0, 18.0)


def test_compute_adaptive_esp_range_missing_or_degenerate() -> None:
    assert compute_adaptive_esp_range(None, None) == ((-18.83, 18.83), True)
    assert compute_adaptive_esp_range(5.0, 5.0) == ((-18.83, 18.83), True)
    assert compute_adaptive_esp_range(10.0, 2.0) == ((-18.83, 18.83), True)


def test_compute_adaptive_esp_range_narrow_ion_span() -> None:
    rng, sym = compute_adaptive_esp_range(-10.1, -9.9)
    assert sym is False
    assert rng[1] - rng[0] >= 1.0


def test_resolve_workflow_input_pairs_real_tdaweisuan_out() -> None:
    fch = Path(r"E:\chem\calculation\examples\tdaweisuan 10.fch")
    expected = Path(r"E:\chem\calculation\examples\tdaweisuan 10.out")
    if not (fch.is_file() and expected.is_file()):
        pytest.skip("Local example files not available")
    resolved, note = resolve_workflow_input("module6_uvvis", fch)
    assert resolved == expected
    assert note is not None and "tdaweisuan 10.out" in note


def test_resolve_workflow_input_friendly_error_when_no_sibling(tmp_path: Path) -> None:
    fake_fch = tmp_path / "lonely.fch"
    fake_fch.write_text("dummy", encoding="utf-8")
    with pytest.raises(ValueError, match="UV-Vis / ECD / IR"):
        resolve_workflow_input("module6_uvvis", fake_fch)


def test_load_config_prefers_saved_runs_dir_over_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "config.json"
    saved_runs = str(tmp_path / "custom_runs")
    env_runs = str(tmp_path / "default_env_runs")
    monkeypatch.setenv("WAVESTUDIO_RUNS_DIR", env_runs)

    cfg_file.write_text(json.dumps({"runs_dir": saved_runs}), encoding="utf-8")
    loaded = load_config(cfg_file)
    assert loaded.runs_dir == saved_runs

    cfg_file.write_text(json.dumps({"nthreads": 4}), encoding="utf-8")
    loaded_fallback = load_config(cfg_file)
    assert loaded_fallback.runs_dir == env_runs


def test_esp_layer_default_opacity_is_translucent() -> None:
    esp = EspLayer(
        id="esp_default",
        name="ESP Surface",
        density_cube="dens.cub",
        esp_cube="esp.cub",
    )
    assert esp.opacity == pytest.approx(0.68)


def test_build_vmd_tcl_emits_custom_material_opacity(tmp_path: Path) -> None:
    esp = EspLayer(
        id="esp_0",
        name="ESP Surface",
        density_cube=str(tmp_path / "dens.cub"),
        esp_cube=str(tmp_path / "esp.cub"),
        material="glossy",
        opacity=0.68,
    )
    orb = OrbitalLayer(
        id="orb_0",
        name="HOMO",
        orbital_selector="h",
        cube_file=str(tmp_path / "mo.cub"),
        isovalue=0.04,
        material="translucent",
        opacity=0.55,
    )
    scene = SceneSpec(layers=[esp, orb])
    cam = CameraPose(
        projection="orthographic",
        target=(0.0, 0.0, 0.0),
        view_dir=(0.0, 0.0, 1.0),
        up=(0.0, 1.0, 0.0),
        ortho_height_angstrom=10.0,
        aspect=1.0,
    )
    rs = RenderSettings()
    tcl = build_vmd_tcl(scene, cam, rs, tmp_path / "w.tga", tmp_path / "b.tga")

    assert "material add WSMat_esp_0 copy Glossy" in tcl
    assert "material change opacity WSMat_esp_0 0.6800" in tcl
    assert "mol material WSMat_esp_0" in tcl

    assert "material add WSMat_orb_1 copy Translucent" in tcl
    assert "material change opacity WSMat_orb_1 0.5500" in tcl
    assert "mol material WSMat_orb_1" in tcl


def test_scene_atom_label_defaults_and_mwproj_roundtrip(tmp_path: Path) -> None:
    default_scene = SceneSpec()
    assert default_scene.label_all_atoms is False
    assert default_scene.labeled_atom_indices == []
    assert default_scene.label_format == "element"
    assert default_scene.label_hide_hydrogen is False

    ws = WorkspaceState()
    proj = ProjectState(
        scene=SceneSpec(
            label_all_atoms=False,
            labeled_atom_indices=[0, 2],
            label_format="element",
            label_hide_hydrogen=True,
        )
    )
    mwproj = tmp_path / "labels.mwproj"
    ws.save_mwproj(mwproj, proj)
    loaded, _, _ = ws.load_mwproj(mwproj)
    assert loaded.scene.label_all_atoms is False
    assert loaded.scene.labeled_atom_indices == [0, 2]
    assert loaded.scene.label_format == "element"
    assert loaded.scene.label_hide_hydrogen is True


def test_draw_atom_labels_rgba_individual_and_hide_h() -> None:
    import numpy as np
    from PIL import Image

    atoms = [
        {"index": 0, "element": "C", "x": -2.0, "y": 0.0, "z": 0.0},
        {"index": 1, "element": "O", "x": 2.0, "y": 0.0, "z": 0.0},
        {"index": 2, "element": "H", "x": 0.0, "y": 2.0, "z": 0.0},
    ]
    cam = CameraPose(
        projection="orthographic",
        target=(0.0, 0.0, 0.0),
        view_dir=(0.0, 0.0, 1.0),
        up=(0.0, 1.0, 0.0),
        ortho_height_angstrom=8.0,
        aspect=1.0,
    )
    blank = Image.new("RGBA", (400, 400), (0, 0, 0, 0))

    # Individual label on atom 0 (C) at (-2, 0) -> px=100, py=200
    s_one = SceneSpec(label_all_atoms=False, labeled_atom_indices=[0], label_format="element")
    img_one = np.asarray(draw_atom_labels_rgba(blank, atoms, s_one, cam, dark_text=True))
    assert np.any(img_one[180:220, 80:120, 3] > 200)
    assert not np.any(img_one[180:220, 280:320, 3] > 0)
    assert not np.any(img_one[80:120, 180:220, 3] > 0)

    # Label all except H -> C (100,200) and O (300,200) drawn; H (200,100) empty
    s_all_noh = SceneSpec(label_all_atoms=True, label_hide_hydrogen=True, label_format="element_index")
    img_all = np.asarray(draw_atom_labels_rgba(blank, atoms, s_all_noh, cam, dark_text=False))
    assert np.any(img_all[180:220, 80:120, 3] > 200)
    assert np.any(img_all[180:220, 280:320, 3] > 200)
    assert not np.any(img_all[80:120, 180:220, 3] > 0)
