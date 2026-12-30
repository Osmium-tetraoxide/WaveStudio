"""Unified world-space (Angstrom, right-handed) orthographic camera math & VMD matrix sync."""

from __future__ import annotations

import numpy as np

from backend.models import CameraPose


def _normalize(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        raise ValueError(f"Zero-length vector encountered in camera basis: {v}")
    return v / n


def compute_camera_basis(pose: CameraPose) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return orthonormal right-handed basis (right, ortho_up, view_dir) in world Angstroms.

    view_dir points FROM target TOWARD camera (+Z_cam).
    """
    view_dir = _normalize(np.asarray(pose.view_dir, dtype=np.float64))
    up_hint = np.asarray(pose.up, dtype=np.float64)
    if np.linalg.norm(np.cross(up_hint, view_dir)) < 1e-6:
        # Degenerate collinear up vector fallback
        up_hint = np.array([0.0, 0.0, 1.0]) if abs(view_dir[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
    right = _normalize(np.cross(up_hint, view_dir))
    ortho_up = _normalize(np.cross(view_dir, right))

    rot = np.vstack([right, ortho_up, view_dir])
    det = float(np.linalg.det(rot))
    if abs(det - 1.0) > 1e-5:
        raise ValueError(f"Camera rotation matrix is not proper right-handed SO(3): det={det}")
    return right, ortho_up, view_dir


def to_vmd_matrices(pose: CameraPose) -> dict[str, np.ndarray]:
    """Convert unified CameraPose to VMD 4x4 matrices (center, rotate, scale, global)."""
    right, ortho_up, view_dir = compute_camera_basis(pose)
    target = np.asarray(pose.target, dtype=np.float64)

    center = np.eye(4, dtype=np.float64)
    center[:3, 3] = -target

    rotate = np.eye(4, dtype=np.float64)
    rotate[:3, :3] = np.vstack([right, ortho_up, view_dir])

    # Empirically calibrated on VMD 2.0.0a7 WIN64 (`display height 2.0`, 400x400 px, 4.0 A span @ s=0.2 -> 320.00 px = 80.0%):
    # visible vertical span in VMD is `display_height / (2.0 * s) == 1.0 / s`, so s = 1.0 / ortho_height_angstrom.
    s = 1.0 / float(pose.ortho_height_angstrom)
    scale = np.diag([s, s, s, 1.0])

    glob = np.eye(4, dtype=np.float64)
    return {
        "center_matrix": center,
        "rotate_matrix": rotate,
        "scale_matrix": scale,
        "global_matrix": glob,
    }


def format_vmd_matrix_tcl(mat: np.ndarray) -> str:
    """Format a 4x4 numpy matrix as a VMD Tcl nested list string."""
    rows = []
    for r in range(4):
        vals = " ".join(f"{float(mat[r, c]):.8f}" for c in range(4))
        rows.append(f"{{{vals}}}")
    return "{" + " ".join(rows) + "}"


def auto_frame_camera(
    coords_ang: np.ndarray,
    view_dir: tuple[float, float, float] = (0.35, 0.72, 0.60),
    up: tuple[float, float, float] = (0.0, 0.64, -0.77),
    aspect: float = 1.0,
    margin_ratio: float = 0.14,
) -> CameraPose:
    """Compute an orthographic CameraPose framing coords_ang with generous breathing margins."""
    pts = np.asarray(coords_ang, dtype=np.float64).reshape(-1, 3)
    if len(pts) == 0:
        return CameraPose(view_dir=view_dir, up=up, aspect=aspect)

    # First normalize basis
    tmp = CameraPose(target=(0.0, 0.0, 0.0), view_dir=view_dir, up=up, ortho_height_angstrom=10.0, aspect=aspect)
    right, ortho_up, vd = compute_camera_basis(tmp)

    # Project points into camera frame and center target in projected bounds
    px = pts @ right
    py = pts @ ortho_up
    pz = pts @ vd
    cx = 0.5 * (float(px.min()) + float(px.max()))
    cy = 0.5 * (float(py.min()) + float(py.max()))
    cz = 0.5 * (float(pz.min()) + float(pz.max()))
    target_world = cx * right + cy * ortho_up + cz * vd

    extent_x = max(float(px.max() - px.min()), 1.0)
    extent_y = max(float(py.max() - py.min()), 1.0)
    ortho_h = max(extent_y, extent_x / max(aspect, 1e-6)) * (1.0 + 2.0 * margin_ratio)

    return CameraPose(
        projection="orthographic",
        target=(round(float(target_world[0]), 6), round(float(target_world[1]), 6), round(float(target_world[2]), 6)),
        view_dir=(round(float(vd[0]), 6), round(float(vd[1]), 6), round(float(vd[2]), 6)),
        up=(round(float(ortho_up[0]), 6), round(float(ortho_up[1]), 6), round(float(ortho_up[2]), 6)),
        ortho_height_angstrom=round(float(ortho_h), 5),
        aspect=float(aspect),
    )


def project_points_to_camera_2d(coords_ang: np.ndarray, pose: CameraPose) -> np.ndarray:
    """Project 3D Angstrom coords into normalized orthographic viewport coords [-1, 1]^2."""
    pts = np.asarray(coords_ang, dtype=np.float64).reshape(-1, 3)
    right, ortho_up, _ = compute_camera_basis(pose)
    rel = pts - np.asarray(pose.target, dtype=np.float64)
    half_h = 0.5 * pose.ortho_height_angstrom
    half_w = half_h * pose.aspect
    nx = (rel @ right) / max(half_w, 1e-9)
    ny = (rel @ ortho_up) / max(half_h, 1e-9)
    return np.column_stack([nx, ny])
