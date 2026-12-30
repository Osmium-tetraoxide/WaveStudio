"""Phase 5: Asymmetric 5-atom chiral molecule (CHFClBr) pixel-level camera calibration.

Verifies exact correspondence between Three.js orthographic projection (right-handed Angstrom)
and VMD 2.0 TachyonInternal 4-matrix camera sync across:
  1. 1:1 oblique (800x800)
  2. 16:9 oblique (1280x720)
  3. Near-pole (800x800)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import load_config
from backend.core.camera_sync import format_vmd_matrix_tcl, project_points_to_camera_2d, to_vmd_matrices
from backend.core.runner import run_silent_process
from backend.models import CameraPose

OUT_DIR = ROOT / "probes" / "out" / "05_calibration"

# Asymmetric chiral CHFClBr geometry in Angstroms + unique pure RGB colors
CHIRAL_ATOMS = [
    {"name": "C",  "pos": (0.15, -0.10, 0.05),  "color_id": 17, "rgb": (255, 0, 0),   "radius": 0.11},
    {"name": "H",  "pos": (0.95,  0.85, 0.70),  "color_id": 18, "rgb": (0, 255, 0),   "radius": 0.11},
    {"name": "F",  "pos": (-1.45, 0.35, 0.65),  "color_id": 19, "rgb": (0, 0, 255),   "radius": 0.11},
    {"name": "Cl", "pos": (0.40, -1.75, 0.80),  "color_id": 20, "rgb": (255, 255, 0), "radius": 0.11},
    {"name": "Br", "pos": (0.25,  0.55, -1.90), "color_id": 21, "rgb": (255, 0, 255), "radius": 0.11},
]

TEST_CASES = [
    {
        "id": "1x1_oblique",
        "width": 800,
        "height": 800,
        "pose": CameraPose(
            projection="orthographic",
            target=(0.30, -0.25, 0.15),
            view_dir=(0.45, 0.62, 0.64),
            up=(-0.31, 0.78, -0.54),
            ortho_height_angstrom=6.5,
            aspect=1.0,
        ),
        "overlay_name": "chiral_overlay_1x1.png",
    },
    {
        "id": "16x9_oblique",
        "width": 1280,
        "height": 720,
        "pose": CameraPose(
            projection="orthographic",
            target=(-0.20, 0.15, -0.10),
            view_dir=(-0.52, 0.48, 0.71),
            up=(0.25, 0.88, -0.40),
            ortho_height_angstrom=6.5,
            aspect=1280.0 / 720.0,
        ),
        "overlay_name": "chiral_overlay_16x9.png",
    },
    {
        "id": "near_pole",
        "width": 800,
        "height": 800,
        "pose": CameraPose(
            projection="orthographic",
            target=(0.10, 0.05, -0.15),
            view_dir=(0.06, 0.99, 0.12),
            up=(-0.20, 0.12, -0.97),
            ortho_height_angstrom=6.5,
            aspect=1.0,
        ),
        "overlay_name": "chiral_overlay_pole.png",
    },
]


def write_chiral_pdb(path: Path) -> None:
    lines = []
    for i, a in enumerate(CHIRAL_ATOMS, start=1):
        x, y, z = a["pos"]
        lines.append(f"HETATM{i:5d} {a['name']:<2s}   CHL A   1    {x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          {a['name']:>2s}")
    lines.append("END")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def find_color_centroid(img_rgb: np.ndarray, target_rgb: tuple[int, int, int]) -> tuple[float, float, int]:
    """Locate rendered sphere centroid by matching normalized chromaticity / dominant RGB channels."""
    r = img_rgb[..., 0].astype(np.float32)
    g = img_rgb[..., 1].astype(np.float32)
    b = img_rgb[..., 2].astype(np.float32)
    bright = np.maximum(np.maximum(r, g), b) > 50.0
    tr, tg, tb = target_rgb
    hi_mask = np.ones(r.shape, dtype=bool)
    for ch, tval in [(r, tr), (g, tg), (b, tb)]:
        if tval == 255:
            hi_mask &= ch > 50.0
        else:
            hi_mask &= ch < 35.0
    mask = bright & hi_mask
    count = int(np.sum(mask))
    if count == 0:
        return (float("nan"), float("nan"), 0)
    ys, xs = np.where(mask)
    return (float(np.mean(xs)), float(np.mean(ys)), count)


def run_calibration_case(case: dict, pdb_path: Path, vmd_exe: Path) -> dict:
    cid = case["id"]
    w, h = case["width"], case["height"]
    pose: CameraPose = case["pose"]
    mats = to_vmd_matrices(pose)
    out_tga = OUT_DIR / f"{cid}.tga"
    tcl_path = OUT_DIR / f"{cid}.tcl"

    lines = [
        "display projection Orthographic",
        f"display resize {w} {h}",
        "display height 2.0",
        "display depthcue off",
        "display shadows off",
        "display ambientocclusion off",
        "axes location off",
        "stage location off",
        "light 0 on",
        "light 1 on",
        "light 2 off",
        "light 3 off",
        "color Display Background black",
        "material change ambient Opaque 0.85",
        "material change diffuse Opaque 0.50",
        "material change specular Opaque 0.0",
        f"set m [mol new {{{pdb_path.resolve().as_posix()}}} type pdb waitfor all]",
        "mol delrep 0 $m",
    ]
    for i, a in enumerate(CHIRAL_ATOMS):
        cr, cg, cb = a["rgb"][0] / 255.0, a["rgb"][1] / 255.0, a["rgb"][2] / 255.0
        lines.extend([
            f"color change rgb {a['color_id']} {cr:.4f} {cg:.4f} {cb:.4f}",
            f"mol representation VDW {a['radius']:.3f} 24",
            f"mol selection {{index {i}}}",
            f"mol color ColorID {a['color_id']}",
            "mol material Opaque",
            "mol addrep $m",
        ])

    for key in ("center_matrix", "rotate_matrix", "scale_matrix", "global_matrix"):
        lines.append(f"molinfo $m set {key} {{{format_vmd_matrix_tcl(mats[key])}}}")

    lines.extend([
        "render aasamples TachyonInternal 4",
        f"render TachyonInternal {{{out_tga.resolve().as_posix()}}}",
        "quit",
    ])
    tcl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    res = run_silent_process([str(vmd_exe), "-dispdev", "text", "-e", str(tcl_path)], cwd=OUT_DIR, timeout=60)
    if res.returncode != 0 or not out_tga.is_file():
        raise RuntimeError(f"VMD failed on {cid}: rc={res.returncode}\n{res.stdout[-400:]}")

    img = Image.open(out_tga).convert("RGB")
    arr = np.asarray(img)

    coords = np.array([a["pos"] for a in CHIRAL_ATOMS], dtype=np.float64)
    ndc = project_points_to_camera_2d(coords, pose)

    draw = ImageDraw.Draw(img)
    atom_results = []
    max_err = 0.0
    for i, a in enumerate(CHIRAL_ATOMS):
        u_pred = (float(ndc[i, 0]) * 0.5 + 0.5) * w
        v_pred = (-float(ndc[i, 1]) * 0.5 + 0.5) * h
        u_vmd, v_vmd, px_count = find_color_centroid(arr, a["rgb"])
        dx = u_vmd - u_pred
        dy = v_vmd - v_pred
        err = float(np.hypot(dx, dy))
        max_err = max(max_err, err)
        atom_results.append({
            "atom": a["name"],
            "px_count": px_count,
            "pred": [round(u_pred, 2), round(v_pred, 2)],
            "vmd": [round(u_vmd, 2), round(v_vmd, 2)],
            "dx": round(dx, 2),
            "dy": round(dy, 2),
            "error_px": round(err, 2),
        })
        # Draw crisp white crosshair at predicted Three.js position
        r_ch = 14
        draw.line([(u_pred - r_ch, v_pred), (u_pred + r_ch, v_pred)], fill=(255, 255, 255), width=2)
        draw.line([(u_pred, v_pred - r_ch), (u_pred, v_pred + r_ch)], fill=(255, 255, 255), width=2)
        draw.text((u_pred + 16, v_pred - 12), f"{a['name']} ({err:.2f}px)", fill=(255, 255, 255))

    overlay_path = OUT_DIR / case["overlay_name"]
    img.save(overlay_path)

    return {
        "id": cid,
        "resolution": [w, h],
        "vmd_elapsed_sec": res.elapsed_sec,
        "max_error_px": round(max_err, 3),
        "atoms": atom_results,
        "overlay": str(overlay_path),
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    vmd_exe = Path(cfg.vmd_exe)
    pdb_path = OUT_DIR / "chiral_chfclbr.pdb"
    write_chiral_pdb(pdb_path)

    report = {"cases": {}}
    all_ok = True
    for case in TEST_CASES:
        res = run_calibration_case(case, pdb_path, vmd_exe)
        report["cases"][case["id"]] = res
        ok = res["max_error_px"] < 1.5
        all_ok &= ok
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {case['id']} ({case['width']}x{case['height']}) max_err={res['max_error_px']:.2f} px")
        for ar in res["atoms"]:
            print(f"    {ar['atom']:>2s}: pred={ar['pred']} vmd={ar['vmd']} dx={ar['dx']:+.2f} dy={ar['dy']:+.2f} err={ar['error_px']:.2f}px")

    (OUT_DIR / "calibration_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
