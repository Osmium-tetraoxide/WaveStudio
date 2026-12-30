"""Unit tests for WaveStudio core utilities, camera sync, cube/WSM1, backgrounds, colorbar, and exporters."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.composer.background import build_background, is_dark_background
from backend.composer.colorbar import compose_publication_image
from backend.composer.exporters import export_citations_bib, export_table
from backend.config import NON_ASCII_WARNING, check_path_warning
from backend.core.camera_sync import (
    auto_frame_camera,
    compute_camera_basis,
    project_points_to_camera_2d,
    to_vmd_matrices,
)
from backend.core.runner import validate_formchk_args
from backend.mesh.cube_io import BOHR_TO_ANGSTROM, read_cube
from backend.mesh.isosurface import MeshData, extract_isosurface, pack_wsm1, unpack_wsm1
from backend.models import BackgroundSpec, CameraPose, ColorbarSpec, GradientSpec, ImageBgSpec


def test_check_path_warning() -> None:
    assert check_path_warning(r"e:\chem\calculation\examples\ben-sp.chk") is None
    assert check_path_warning(r"e:\chem\calculation\examples\tdaweisuan 10.fch") is None
    assert check_path_warning(r"e:\桌面\测试\file.chk") == NON_ASCII_WARNING


def test_formchk_safety_guards(tmp_path: Path) -> None:
    exe = tmp_path / "formchk.exe"
    chk = tmp_path / "a.chk"
    fchk = tmp_path / "a.fchk"
    args = validate_formchk_args(exe, chk, fchk)
    assert len(args) == 3
    assert not any(a.startswith("-") for a in args[1:])

    with pytest.raises(ValueError, match="Refusing to overwrite"):
        validate_formchk_args(exe, chk, chk)


def test_camera_basis_vmd_matrices_and_auto_frame() -> None:
    coords = np.array([
        [0.0, 0.0, 0.0],
        [3.0, 0.0, 0.0],
        [0.0, 2.0, 0.0],
        [-2.0, -1.5, 1.0],
    ])
    pose = auto_frame_camera(coords, view_dir=(0.4, 0.6, 0.7), up=(0.0, 1.0, 0.0), aspect=1.0, margin_ratio=0.14)
    right, ortho_up, vd = compute_camera_basis(pose)
    rot = np.vstack([right, ortho_up, vd])
    assert abs(float(np.linalg.det(rot)) - 1.0) < 1e-5
    assert abs(float(np.dot(right, ortho_up))) < 1e-6
    assert abs(float(np.dot(right, vd))) < 1e-6

    # Verify all points fit strictly inside [-1, 1] with breathing margin
    pts_2d = project_points_to_camera_2d(coords, pose)
    assert float(np.max(np.abs(pts_2d))) < 0.85

    mats = to_vmd_matrices(pose)
    assert set(mats.keys()) == {"center_matrix", "rotate_matrix", "scale_matrix", "global_matrix"}
    np.testing.assert_allclose(mats["global_matrix"], np.eye(4))
    np.testing.assert_allclose(mats["scale_matrix"][0, 0], 1.0 / pose.ortho_height_angstrom, rtol=1e-6)


def test_cube_io_non_orthogonal_and_wsm1_roundtrip(tmp_path: Path) -> None:
    # Build a synthetic sphere scalar field in Bohr coordinates with a slight skew axis
    nx, ny, nz = 18, 18, 18
    origin_bohr = np.array([-3.0, -3.0, -3.0])
    step = 0.35
    x = np.linspace(-3.0, 3.0, nx)
    y = np.linspace(-3.0, 3.0, ny)
    z = np.linspace(-3.0, 3.0, nz)
    X, Y, Z = np.meshgrid(x, y, z, indexing="ij")
    vals = np.exp(-(X**2 + Y**2 + Z**2) * 0.5).astype(np.float32)

    cub_path = tmp_path / "synth_bohr.cub"
    header = [
        "Synthetic sphere",
        "Bohr units",
        f"    1 {origin_bohr[0]:12.6f} {origin_bohr[1]:12.6f} {origin_bohr[2]:12.6f}",
        f"   {nx} {step:12.6f} {0.02:12.6f} {0.0:12.6f}",
        f"   {ny} {0.0:12.6f} {step:12.6f} {0.0:12.6f}",
        f"   {nz} {0.0:12.6f} {0.0:12.6f} {step:12.6f}",
        "    6     6.000000     0.000000     0.000000     0.000000",
    ]
    body = " ".join(f"{v:.5e}" for v in vals.ravel())
    cub_path.write_text("\n".join(header) + "\n" + body + "\n", encoding="utf-8")

    cube = read_cube(cub_path)
    assert cube.shape == (nx, ny, nz)
    np.testing.assert_allclose(cube.origin_ang, origin_bohr * BOHR_TO_ANGSTROM, rtol=1e-5)

    # Extract full + 2x LOD meshes
    full = extract_isosurface(cub_path, 0.5, scalar_cube_path=cub_path, downsample=1)
    lod = extract_isosurface(cub_path, 0.5, scalar_cube_path=cub_path, downsample=2)
    assert full.positions.shape[0] > lod.positions.shape[0] > 0
    assert full.scalars is not None
    assert np.allclose(full.scalars, 0.5, atol=0.05)

    blob = pack_wsm1(full)
    unpacked = unpack_wsm1(blob)
    assert blob[:4] == b"WSM1"
    np.testing.assert_allclose(unpacked.positions, full.positions)
    np.testing.assert_allclose(unpacked.normals, full.normals)
    np.testing.assert_array_equal(unpacked.indices, full.indices)
    np.testing.assert_allclose(unpacked.scalars, full.scalars)


def test_five_backgrounds_and_seamless_colorbar(tmp_path: Path) -> None:
    size = (300, 220)
    # 1. White
    bg_w = build_background(BackgroundSpec(mode="white"), size)
    assert not is_dark_background(bg_w)
    # 2. Transparent
    bg_t = build_background(BackgroundSpec(mode="transparent"), size)
    assert np.asarray(bg_t)[..., 3].max() == 0
    assert not is_dark_background(bg_t)
    # 3. Solid dark
    bg_s = build_background(BackgroundSpec(mode="solid", solid_color="#0A192F"), size)
    assert is_dark_background(bg_s)
    # 4. Gradient (radial)
    bg_g = build_background(
        BackgroundSpec(
            mode="gradient",
            gradient=GradientSpec(type="radial", start_color="#102542", end_color="#1F4E79", angle_deg=180),
        ),
        size,
    )
    assert bg_g.size == size and is_dark_background(bg_g)
    # 5. Image background
    sample_img = tmp_path / "bg.png"
    Image.new("RGB", (100, 80), (20, 40, 80)).save(sample_img)
    bg_i = build_background(
        BackgroundSpec(mode="image", image=ImageBgSpec(path=str(sample_img), fit="cover", blur_px=2.0, brightness=0.8)),
        size,
    )
    assert bg_i.size == size

    # Seamless colorbar check: gradient canvas must have NO vertical seam discontinuity!
    fg = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    grad_spec = BackgroundSpec(
        mode="gradient",
        gradient=GradientSpec(type="linear", start_color="#0F172A", end_color="#1E3A5F", angle_deg=180),
    )
    cb_spec = ColorbarSpec(enabled=True, position="right", title="ESP", unit="kcal/mol", ticks=5, text_color_mode="auto")
    comp = compose_publication_image(fg, grad_spec, cb_spec, vmin=-20.0, vmax=20.0, dpi=150)
    arr = np.asarray(comp.convert("RGB"), dtype=np.float32)
    # Compare column just left of colorbar region vs column just right (near top border where no ticks exist)
    top_strip = arr[5, :, :]
    max_step = float(np.max(np.abs(np.diff(top_strip, axis=0))))
    assert max_step < 2.0, f"Detected seam discontinuity in gradient colorbar background: max_step={max_step}"


def test_exporters_csv_xlsx_latex_bib(tmp_path: Path) -> None:
    rows = [
        {"Type": "Vs,max", "Value_kcal": 14.7547, "Note": "H_ring"},
        {"Type": "Vs,min", "Value_kcal": -17.5401, "Note": "pi_center"},
    ]
    csv_p, csv_txt = export_table(rows, tmp_path / "r.csv", fmt="csv")
    assert csv_p.is_file() and "Vs,max" in csv_txt

    xlsx_p, _ = export_table(rows, tmp_path / "r.xlsx", fmt="xlsx")
    assert xlsx_p.is_file() and xlsx_p.stat().st_size > 1000

    tex_p, tex_txt = export_table(rows, tmp_path / "r.tex", fmt="latex", caption="Benzene ESP")
    assert tex_p.is_file() and r"\toprule" in tex_txt and r"H\_ring" in tex_txt

    bib_p, bib_txt = export_citations_bib(["multiwfn_2012", "multiwfn_2012", "vmd_1996"], tmp_path / "citations.bib")
    assert bib_p.is_file()
    assert bib_txt.count("@article{Lu2012Multiwfn") == 1
    assert "@article{Humphrey1996VMD" in bib_txt


def test_lifecycle_job_object_no_crash() -> None:
    from backend.core.lifecycle import attach_kill_on_close_job_object

    # Must succeed or safely return False if runner already holds a non-nested job; never raise
    res = attach_kill_on_close_job_object()
    assert isinstance(res, bool)
