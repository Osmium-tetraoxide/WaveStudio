"""VMD 2.0 TachyonInternal headless renderer with exact camera sync & dual-render true alpha."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.config import EngineConfig
from backend.core.camera_sync import format_vmd_matrix_tcl, project_points_to_camera_2d, to_vmd_matrices
from backend.core.runner import run_silent_process
from backend.models import (
    BcpOverlayLayer,
    CameraPose,
    DualCubeLayer,
    EspLayer,
    GeometryMeasurement,
    OrbitalLayer,
    RenderSettings,
    SceneSpec,
)
from backend.workflows.parsers import parse_pdb_atoms_and_bonds

AU_TO_KCAL = 627.5094740631
AU_TO_EV = 27.211386245988


def _tcl_path(p: str | Path) -> str:
    return Path(p).resolve().as_posix()


def _hex_to_float_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def _vmd_material_name(mat: str) -> str:
    return {
        "translucent": "Translucent",
        "glossy": "Glossy",
        "opaque": "Opaque",
        "glass": "Glass3",
        "ao_shiny": "AOShiny",
    }.get(mat, "Glossy")


def _convert_range_to_au(color_range: tuple[float, float], unit: str) -> tuple[float, float]:
    lo, hi = float(color_range[0]), float(color_range[1])
    if unit == "kcal/mol":
        return (lo / AU_TO_KCAL, hi / AU_TO_KCAL)
    if unit == "eV":
        return (lo / AU_TO_EV, hi / AU_TO_EV)
    return (lo, hi)


def difference_matte(white_img_path: Path, black_img_path: Path) -> tuple[Image.Image, dict[str, Any]]:
    """Recover true un-premultiplied RGBA foreground from white & black background renders."""
    iw = np.asarray(Image.open(white_img_path).convert("RGB"), dtype=np.float32)
    ib = np.asarray(Image.open(black_img_path).convert("RGB"), dtype=np.float32)
    diff = iw - ib
    alpha = np.clip(1.0 - np.mean(diff, axis=2) / 255.0, 0.0, 1.0)
    safe_a = np.maximum(alpha[..., None], 1e-6)
    fg = np.where(alpha[..., None] > 1e-4, np.clip(ib / safe_a, 0.0, 255.0), 0.0)
    rgba = np.dstack([fg, alpha * 255.0]).round().astype(np.uint8)

    fg_mask = alpha > 0.99
    opaque_diff = np.abs(diff[fg_mask]) if np.any(fg_mask) else np.array([0.0], dtype=np.float32)
    stats = {
        "shape": [int(iw.shape[0]), int(iw.shape[1])],
        "opaque_pixels": int(np.sum(fg_mask)),
        "semitransparent_pixels": int(np.sum((alpha > 0.02) & (alpha <= 0.99))),
        "transparent_pixels": int(np.sum(alpha <= 0.02)),
        "opaque_mean_abs_diff": round(float(np.mean(opaque_diff)), 4),
        "opaque_max_abs_diff": round(float(np.max(opaque_diff)), 4),
    }
    return Image.fromarray(rgba, mode="RGBA"), stats


def _load_label_font(font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, font_size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_atom_labels_rgba(
    img: Image.Image,
    atoms: list[dict[str, Any]],
    scene: SceneSpec,
    camera: CameraPose,
    *,
    dark_text: bool = True,
) -> Image.Image:
    """Draw crisp projected atom element labels onto an RGBA render before autocrop."""
    if not atoms or (not scene.label_all_atoms and not scene.labeled_atom_indices):
        return img

    hidden = set(scene.hidden_atom_indices)
    explicit = set(scene.labeled_atom_indices)
    selected: list[dict[str, Any]] = []
    for atom in atoms:
        idx = int(atom["index"])
        if idx in hidden:
            continue
        is_all = scene.label_all_atoms and not (scene.label_hide_hydrogen and atom.get("element") == "H")
        if is_all or idx in explicit:
            selected.append(atom)
    if not selected:
        return img

    coords = np.array([[float(a["x"]), float(a["y"]), float(a["z"])] for a in selected], dtype=np.float64)
    proj = project_points_to_camera_2d(coords, camera)
    w, h = img.size
    font_size = max(14, int(round(h * 0.030)))
    font = _load_label_font(font_size)
    stroke_w = max(2, font_size // 8)
    fill = (15, 23, 42, 255) if dark_text else (248, 250, 252, 255)
    stroke_fill = (255, 255, 255, 240) if dark_text else (15, 23, 42, 240)

    out = img.convert("RGBA").copy()
    draw = ImageDraw.Draw(out)
    for atom, (nx, ny) in zip(selected, proj):
        px = (float(nx) * 0.5 + 0.5) * w
        py = (-float(ny) * 0.5 + 0.5) * h
        text = str(atom["element"]) if scene.label_format == "element" else f"{atom['element']}{int(atom['index']) + 1}"
        draw.text((px, py), text, font=font, fill=fill, anchor="mm", stroke_width=stroke_w, stroke_fill=stroke_fill)
    return out


def draw_value_labels_rgba(
    img: Image.Image,
    atoms: list[dict[str, Any]],
    scene: SceneSpec,
    camera: CameraPose,
    *,
    dark_text: bool = True,
) -> Image.Image:
    """Draw projected atomic charge values and bond order values onto RGBA render before autocrop."""
    if not atoms or (not scene.atom_value_labels and not scene.bond_value_labels):
        return img

    atoms_by_idx = {int(a["index"]): a for a in atoms}
    hidden = set(scene.hidden_atom_indices)
    explicit = set(scene.labeled_atom_indices)
    w, h = img.size
    font_size = max(13, int(round(h * 0.025)))
    font = _load_label_font(font_size)
    stroke_w = max(2, font_size // 8)
    stroke_fill = (255, 255, 255, 240) if dark_text else (15, 23, 42, 240)
    neg_fill = (220, 38, 38, 255) if dark_text else (252, 165, 165, 255)
    pos_fill = (37, 99, 235, 255) if dark_text else (147, 197, 253, 255)
    neutral_fill = (15, 23, 42, 255) if dark_text else (248, 250, 252, 255)

    out = img.convert("RGBA").copy()
    draw = ImageDraw.Draw(out)

    # Atomic value labels (e.g., Hirshfeld/ADCH/CM5 charges)
    atom_items: list[tuple[dict[str, Any], str]] = []
    for key, text in scene.atom_value_labels.items():
        try:
            idx = int(key)
        except ValueError:
            continue
        if idx in hidden or idx not in atoms_by_idx or not text:
            continue
        atom_items.append((atoms_by_idx[idx], str(text)))

    if atom_items:
        coords = np.array([[float(a["x"]), float(a["y"]), float(a["z"])] for a, _ in atom_items], dtype=np.float64)
        proj = project_points_to_camera_2d(coords, camera)
        for (atom, text), (nx, ny) in zip(atom_items, proj):
            px = (float(nx) * 0.5 + 0.5) * w
            py = (-float(ny) * 0.5 + 0.5) * h
            idx = int(atom["index"])
            is_all = scene.label_all_atoms and not (scene.label_hide_hydrogen and atom.get("element") == "H")
            if is_all or idx in explicit:
                py += font_size * 0.85
            try:
                val = float(text)
                fill = neg_fill if val < -1e-9 else (pos_fill if val > 1e-9 else neutral_fill)
            except ValueError:
                fill = neutral_fill
            draw.text((px, py), text, font=font, fill=fill, anchor="mm", stroke_width=stroke_w, stroke_fill=stroke_fill)

    # Bond value labels (e.g., Mayer / LBO bond orders)
    bond_items: list[tuple[np.ndarray, str, str]] = []
    for b in scene.bond_value_labels:
        if b.atom_a in hidden or b.atom_b in hidden or not b.text:
            continue
        aa = atoms_by_idx.get(b.atom_a)
        ab = atoms_by_idx.get(b.atom_b)
        if aa is None or ab is None:
            continue
        mid = np.array(
            [
                0.5 * (float(aa["x"]) + float(ab["x"])),
                0.5 * (float(aa["y"]) + float(ab["y"])),
                0.5 * (float(aa["z"]) + float(ab["z"])),
            ],
            dtype=np.float64,
        )
        bond_items.append((mid, b.text, b.color))

    if bond_items:
        coords = np.vstack([p for p, _, _ in bond_items])
        proj = project_points_to_camera_2d(coords, camera)
        for (_, text, hex_col), (nx, ny) in zip(bond_items, proj):
            px = (float(nx) * 0.5 + 0.5) * w
            py = (-float(ny) * 0.5 + 0.5) * h
            r, g, b_ch = _hex_to_float_rgb(hex_col)
            fill = (int(round(r * 255)), int(round(g * 255)), int(round(b_ch * 255)), 255)
            draw.text((px, py), text, font=font, fill=fill, anchor="mm", stroke_width=stroke_w, stroke_fill=stroke_fill)

    return out


def compute_measurement_value(
    atoms_by_idx: dict[int, dict[str, Any]], m: GeometryMeasurement
) -> tuple[str, np.ndarray, list[np.ndarray]] | None:
    """Compute distance (A), angle (deg), or signed dihedral (deg) plus label anchor & line points."""
    pts: list[np.ndarray] = []
    for idx in m.atom_indices:
        atom = atoms_by_idx.get(idx)
        if atom is None:
            return None
        pts.append(np.array([float(atom["x"]), float(atom["y"]), float(atom["z"])], dtype=np.float64))

    if m.kind == "distance" and len(pts) >= 2:
        a, b = pts[0], pts[1]
        d = float(np.linalg.norm(b - a))
        return (m.label or f"{d:.3f} Å", 0.5 * (a + b), [a, b])

    if m.kind == "angle" and len(pts) >= 3:
        a, b, c = pts[0], pts[1], pts[2]
        u, v = a - b, c - b
        nu, nv = float(np.linalg.norm(u)), float(np.linalg.norm(v))
        if nu < 1e-9 or nv < 1e-9:
            return None
        cos_t = float(np.clip(np.dot(u, v) / (nu * nv), -1.0, 1.0))
        deg = float(np.degrees(np.arccos(cos_t)))
        bis = u / nu + v / nv
        nb = float(np.linalg.norm(bis))
        anchor = b + (0.55 * bis / nb) if nb > 1e-6 else b
        return (m.label or f"{deg:.1f}°", anchor, [a, b, c])

    if m.kind == "dihedral" and len(pts) >= 4:
        a, b, c, d = pts[0], pts[1], pts[2], pts[3]
        b0 = -(b - a)
        b1 = c - b
        b2 = d - c
        n1 = float(np.linalg.norm(b1))
        if n1 < 1e-9:
            return None
        b1_u = b1 / n1
        v = b0 - np.dot(b0, b1_u) * b1_u
        w = b2 - np.dot(b2, b1_u) * b1_u
        if float(np.linalg.norm(v)) < 1e-9 or float(np.linalg.norm(w)) < 1e-9:
            return None
        x = float(np.dot(v, w))
        y = float(np.dot(np.cross(b1_u, v), w))
        deg = float(np.degrees(np.arctan2(y, x)))
        return (m.label or f"{deg:.1f}°", 0.5 * (b + c), [a, b, c, d])

    return None


def _draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    color: tuple[int, int, int, int],
    *,
    width: int = 3,
    dash_px: float = 10.0,
    gap_px: float = 7.0,
) -> None:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    dist = float(np.hypot(dx, dy))
    if dist < 1e-3:
        return
    ux, uy = dx / dist, dy / dist
    step = dash_px + gap_px
    pos = 0.0
    while pos < dist:
        end = min(dist, pos + dash_px)
        draw.line(
            [(p0[0] + ux * pos, p0[1] + uy * pos), (p0[0] + ux * end, p0[1] + uy * end)],
            fill=color,
            width=width,
        )
        pos += step


def draw_measurements_rgba(
    img: Image.Image,
    atoms: list[dict[str, Any]],
    scene: SceneSpec,
    camera: CameraPose,
    *,
    dark_text: bool = True,
) -> Image.Image:
    """Draw projected dashed geometry measurement overlays (distance/angle/dihedral) onto RGBA render."""
    if not atoms or not scene.measurements:
        return img

    atoms_by_idx = {int(a["index"]): a for a in atoms}
    w, h = img.size
    font_size = max(14, int(round(h * 0.028)))
    font = _load_label_font(font_size)
    stroke_w = max(2, font_size // 8)
    line_w = max(2, h // 320)
    dash_px = max(6.0, float(h) / 110.0)
    gap_px = max(4.0, dash_px * 0.65)
    bg_stroke = (255, 255, 255, 235) if dark_text else (15, 23, 42, 235)
    txt_fill = (15, 23, 42, 255) if dark_text else (248, 250, 252, 255)

    out = img.convert("RGBA").copy()
    draw = ImageDraw.Draw(out)

    for m in scene.measurements:
        computed = compute_measurement_value(atoms_by_idx, m)
        if computed is None:
            continue
        text, anchor, segs = computed
        all_pts = np.vstack([*segs, anchor])
        proj = project_points_to_camera_2d(all_pts, camera)
        pxs = [(float(nx) * 0.5 + 0.5) * w for nx, _ in proj]
        pys = [(-float(ny) * 0.5 + 0.5) * h for _, ny in proj]

        r, g, b = _hex_to_float_rgb(m.color)
        col = (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)), 245)
        for i in range(len(segs) - 1):
            p0, p1 = (pxs[i], pys[i]), (pxs[i + 1], pys[i + 1])
            _draw_dashed_line(draw, p0, p1, bg_stroke, width=line_w + 2, dash_px=dash_px, gap_px=gap_px)
            _draw_dashed_line(draw, p0, p1, col, width=line_w, dash_px=dash_px, gap_px=gap_px)

        draw.text((pxs[-1], pys[-1]), text, font=font, fill=txt_fill, anchor="mm", stroke_width=stroke_w, stroke_fill=bg_stroke)
    return out


def autocrop_rgba(img: Image.Image, pad: int = 40) -> Image.Image:
    arr = np.asarray(img)
    ys, xs = np.where(arr[..., 3] > 6)
    if len(xs) == 0:
        return img
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(img.width, int(xs.max()) + pad + 1)
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(img.height, int(ys.max()) + pad + 1)
    return img.crop((x0, y0, x1, y1))


def build_vmd_tcl(
    scene: SceneSpec,
    camera: CameraPose,
    settings: RenderSettings,
    white_tga: Path,
    black_tga: Path,
    *,
    molecule_pdb: str | None = None,
    use_external_tachyon: bool = False,
) -> str:
    """Build deterministic VMD Tcl script applying exact 4-matrix orthographic camera sync."""
    mats = to_vmd_matrices(camera)
    atom_sel = "all"
    if scene.hidden_atom_indices:
        idx_str = " ".join(str(i) for i in sorted(set(scene.hidden_atom_indices)))
        atom_sel = f"not index {idx_str}"

    lines = [
        "display projection Orthographic",
        f"display resize {settings.width_px} {settings.height_px}",
        "display height 2.0",
        "display depthcue off",
        "display shadows off",
        f"display ambientocclusion {'on' if settings.ao_enabled else 'off'}",
        "axes location off",
        "stage location off",
        "light 0 on",
        "light 1 on",
        "light 2 off",
        "light 3 off",
    ]

    # Define custom orbital colors using unused ColorIDs
    custom_color_id = 17
    mol_ids: list[str] = []

    def _add_skeleton_rep(mol_ref: str) -> None:
        if scene.molecule_style == "hidden":
            return
        if scene.molecule_style == "licorice":
            lines.append(f"mol representation Licorice {scene.bond_radius:.3f} 32 32")
        elif scene.molecule_style == "ball_and_stick":
            lines.append(f"mol representation CPK {scene.atom_scale:.3f} {scene.bond_radius:.3f} 32 32")
        else:
            lines.append(f"mol representation CPK {scene.atom_scale:.3f} {scene.bond_radius:.3f} 32 32")
        lines.append(f"mol selection {{{atom_sel}}}")
        lines.append("mol color Name")
        lines.append("mol material Opaque")
        lines.append(f"mol addrep {mol_ref}")

    primary_mol_var: str | None = None
    if molecule_pdb and Path(molecule_pdb).is_file():
        lines.append(f"set mol0 [mol new {{{_tcl_path(molecule_pdb)}}} type pdb waitfor all]")
        lines.append("mol delrep 0 $mol0")
        _add_skeleton_rep("$mol0")
        primary_mol_var = "$mol0"
        mol_ids.append("$mol0")

    visible_layers = [l for l in scene.layers if l.visible]
    for l_idx, layer in enumerate(visible_layers):
        if isinstance(layer, OrbitalLayer):
            if primary_mol_var is None:
                lines.append(f"set mol_orb_{l_idx} [mol new {{{_tcl_path(layer.cube_file)}}} type cube waitfor all]")
                lines.append(f"mol delrep 0 $mol_orb_{l_idx}")
                target_mol = f"$mol_orb_{l_idx}"
                _add_skeleton_rep(target_mol)
                primary_mol_var = target_mol
                mol_ids.append(target_mol)
            else:
                lines.append(f"mol addfile {{{_tcl_path(layer.cube_file)}}} type cube waitfor all molid {primary_mol_var}")
                target_mol = primary_mol_var

            # Track volume dataset index (for primary mol loaded with cube, vol 0; addfile increments)
            # Simplest robust approach: load each orbital cube into its own mol sharing the exact 4-matrix camera!
            if l_idx > 0 or (molecule_pdb and Path(molecule_pdb).is_file()):
                lines.pop()  # replace addfile with dedicated mol sharing camera
                lines.append(f"set mol_orb_{l_idx} [mol new {{{_tcl_path(layer.cube_file)}}} type cube waitfor all]")
                lines.append(f"mol delrep 0 $mol_orb_{l_idx}")
                target_mol = f"$mol_orb_{l_idx}"
                mol_ids.append(target_mol)

            pos_id = custom_color_id
            neg_id = custom_color_id + 1
            custom_color_id += 2
            pr, pg, pb = _hex_to_float_rgb(layer.positive_color)
            nr, ng, nb = _hex_to_float_rgb(layer.negative_color)
            lines.append(f"color change rgb {pos_id} {pr:.4f} {pg:.4f} {pb:.4f}")
            lines.append(f"color change rgb {neg_id} {nr:.4f} {ng:.4f} {nb:.4f}")
            mat_base = _vmd_material_name(layer.material)
            mat_custom = f"WSMat_orb_{l_idx}"
            lines.append(f"material add {mat_custom} copy {mat_base}")
            lines.append(f"material change opacity {mat_custom} {layer.opacity:.4f}")

            # Positive lobe
            lines.append(f"mol representation Isosurface {layer.isovalue:.6f} 0 0 0 1 1")
            lines.append(f"mol color ColorID {pos_id}")
            lines.append(f"mol material {mat_custom}")
            lines.append(f"mol addrep {target_mol}")
            # Negative lobe (skip for unsigned fields like ELF/LOL/rho/IRI)
            if layer.dual_sign:
                lines.append(f"mol representation Isosurface {-layer.isovalue:.6f} 0 0 0 1 1")
                lines.append(f"mol color ColorID {neg_id}")
                lines.append(f"mol material {mat_custom}")
                lines.append(f"mol addrep {target_mol}")

        elif isinstance(layer, EspLayer):
            if layer.colormap == "BGR":
                cmap_vmd = "BGR"
            elif layer.colormap in {"RWB", "RdBu_r"}:
                cmap_vmd = "RWB"
            else:
                cmap_vmd = "BWR"
            lines.append(f"color scale method {cmap_vmd}")
            mv = f"$mol_esp_{l_idx}"
            lines.append(f"set mol_esp_{l_idx} [mol new {{{_tcl_path(layer.density_cube)}}} type cube waitfor all]")
            lines.append(f"mol addfile {{{_tcl_path(layer.esp_cube)}}} type cube waitfor all molid {mv}")
            lines.append(f"mol delrep 0 {mv}")
            mol_ids.append(mv)
            if primary_mol_var is None:
                _add_skeleton_rep(mv)
                primary_mol_var = mv

            vmin_au, vmax_au = _convert_range_to_au(layer.color_range, layer.unit)
            mat_base = _vmd_material_name(layer.material)
            mat_custom = f"WSMat_esp_{l_idx}"
            lines.append(f"material add {mat_custom} copy {mat_base}")
            lines.append(f"material change opacity {mat_custom} {layer.opacity:.4f}")
            lines.append(f"mol representation Isosurface {layer.density_isovalue:.6f} 0 0 0 1 1")
            lines.append("mol color Volume 1")
            lines.append(f"mol material {mat_custom}")
            lines.append(f"mol addrep {mv}")
            # Find newly added rep index (last rep on mv)
            lines.append(f"set esp_rep_idx [expr {{[molinfo {mv} get numreps] - 1}}]")
            lines.append(f"mol scaleminmax {mv} $esp_rep_idx {vmin_au:.8f} {vmax_au:.8f}")

            if layer.show_extrema and layer.extrema_pdb and Path(layer.extrema_pdb).is_file():
                ex_mv = f"$mol_ext_{l_idx}"
                lines.append(f"set mol_ext_{l_idx} [mol new {{{_tcl_path(layer.extrema_pdb)}}} type pdb waitfor all]")
                lines.append(f"mol delrep 0 {ex_mv}")
                lines.append(f"mol representation VDW 0.16 24")
                lines.append(f"mol color Name")
                lines.append(f"mol material Glossy")
                lines.append(f"mol addrep {ex_mv}")
                mol_ids.append(ex_mv)

        elif isinstance(layer, DualCubeLayer):
            mat_base = _vmd_material_name(layer.material)
            mat_custom = f"WSMat_dual_{l_idx}"
            lines.append(f"material add {mat_custom} copy {mat_base}")
            lines.append(f"material change opacity {mat_custom} {layer.opacity:.4f}")
            for suffix, cube_path, hex_col in [("a", layer.cube_a, layer.color_a), ("b", layer.cube_b, layer.color_b)]:
                cid = custom_color_id
                custom_color_id += 1
                cr, cg, cb = _hex_to_float_rgb(hex_col)
                lines.append(f"color change rgb {cid} {cr:.4f} {cg:.4f} {cb:.4f}")
                mv = f"$mol_dual_{suffix}_{l_idx}"
                lines.append(f"set mol_dual_{suffix}_{l_idx} [mol new {{{_tcl_path(cube_path)}}} type cube waitfor all]")
                lines.append(f"mol delrep 0 {mv}")
                lines.append(f"mol representation Isosurface {layer.isovalue:.6f} 0 0 0 1 1")
                lines.append(f"mol color ColorID {cid}")
                lines.append(f"mol material {mat_custom}")
                lines.append(f"mol addrep {mv}")
                mol_ids.append(mv)

        elif isinstance(layer, BcpOverlayLayer):
            if layer.cps_pdb and Path(layer.cps_pdb).is_file():
                bcp_cid = custom_color_id
                rcp_cid = custom_color_id + 1
                ccp_cid = custom_color_id + 2
                custom_color_id += 3
                for cid, hex_c in (
                    (bcp_cid, layer.color),
                    (rcp_cid, layer.rcp_color),
                    (ccp_cid, layer.ccp_color),
                ):
                    cr, cg, cb = _hex_to_float_rgb(hex_c)
                    lines.append(f"color change rgb {cid} {cr:.4f} {cg:.4f} {cb:.4f}")
                mv = f"$mol_bcp_{l_idx}"
                lines.append(f"set mol_bcp_{l_idx} [mol new {{{_tcl_path(layer.cps_pdb)}}} type pdb waitfor all]")
                lines.append(f"mol delrep 0 {mv}")
                # BCP (3,-1) = N
                lines.append(f"mol representation VDW {layer.sphere_radius:.3f} 24")
                lines.append("mol selection {name N}")
                lines.append(f"mol color ColorID {bcp_cid}")
                lines.append("mol material Glossy")
                lines.append(f"mol addrep {mv}")
                # RCP (3,+1) = O
                lines.append(f"mol representation VDW {layer.sphere_radius * 0.9:.3f} 24")
                lines.append("mol selection {name O}")
                lines.append(f"mol color ColorID {rcp_cid}")
                lines.append("mol material Glossy")
                lines.append(f"mol addrep {mv}")
                # CCP (3,+3) = F
                lines.append(f"mol representation VDW {layer.sphere_radius * 0.9:.3f} 24")
                lines.append("mol selection {name F}")
                lines.append(f"mol color ColorID {ccp_cid}")
                lines.append("mol material Glossy")
                lines.append(f"mol addrep {mv}")
                mol_ids.append(mv)
            if layer.show_paths and layer.paths_pdb and Path(layer.paths_pdb).is_file():
                p_cid = custom_color_id
                custom_color_id += 1
                pr, pg, pb = _hex_to_float_rgb(layer.path_color)
                lines.append(f"color change rgb {p_cid} {pr:.4f} {pg:.4f} {pb:.4f}")
                pmv = f"$mol_paths_{l_idx}"
                lines.append(f"set mol_paths_{l_idx} [mol new {{{_tcl_path(layer.paths_pdb)}}} type pdb waitfor all]")
                lines.append(f"mol delrep 0 {pmv}")
                lines.append("mol representation VDW 0.055 16")
                lines.append("mol selection {all}")
                lines.append(f"mol color ColorID {p_cid}")
                lines.append("mol material Opaque")
                lines.append(f"mol addrep {pmv}")
                mol_ids.append(pmv)

    # Explicitly apply identical 4-matrix camera pose to EVERY loaded molecule (defeats VMD auto-center)
    c_str = format_vmd_matrix_tcl(mats["center_matrix"])
    r_str = format_vmd_matrix_tcl(mats["rotate_matrix"])
    s_str = format_vmd_matrix_tcl(mats["scale_matrix"])
    g_str = format_vmd_matrix_tcl(mats["global_matrix"])
    for mv in mol_ids:
        lines.append(f"molinfo {mv} set center_matrix {{{c_str}}}")
        lines.append(f"molinfo {mv} set rotate_matrix {{{r_str}}}")
        lines.append(f"molinfo {mv} set scale_matrix {{{s_str}}}")
        lines.append(f"molinfo {mv} set global_matrix {{{g_str}}}")

    if not use_external_tachyon:
        lines.extend([
            f"render aasamples TachyonInternal {settings.aa_samples}",
            f"render aosamples TachyonInternal {settings.ao_samples}",
            "color Display Background white",
            f"render TachyonInternal {{{_tcl_path(white_tga)}}}",
            "color Display Background black",
            f"render TachyonInternal {{{_tcl_path(black_tga)}}}",
        ])
    else:
        w_dat = white_tga.with_suffix(".dat")
        b_dat = black_tga.with_suffix(".dat")
        lines.extend([
            "color Display Background white",
            f"render Tachyon {{{_tcl_path(w_dat)}}}",
            "color Display Background black",
            f"render Tachyon {{{_tcl_path(b_dat)}}}",
        ])

    lines.append("quit")
    return "\n".join(lines) + "\n"


def render_vmd_foreground_rgba(
    scene: SceneSpec,
    camera: CameraPose,
    settings: RenderSettings,
    work_dir: Path,
    cfg: EngineConfig,
    *,
    molecule_pdb: str | None = None,
    dark_text: bool = True,
    cancel_event: threading.Event | None = None,
    register_pid: Callable[[int | None], None] | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Run VMD headless dual render and return cropped/raw true RGBA foreground image + stats."""
    vmd_exe = Path(cfg.vmd_exe)
    if not vmd_exe.is_file():
        raise RuntimeError(f"VMD executable not configured or missing: {vmd_exe}")

    work_dir.mkdir(parents=True, exist_ok=True)
    white_tga = work_dir / "render_white.tga"
    black_tga = work_dir / "render_black.tga"
    tcl_path = work_dir / "render_scene.tcl"

    use_ext = settings.engine == "vmd_tachyon_external"
    tcl_code = build_vmd_tcl(
        scene,
        camera,
        settings,
        white_tga,
        black_tga,
        molecule_pdb=molecule_pdb,
        use_external_tachyon=use_ext,
    )
    tcl_path.write_text(tcl_code, encoding="utf-8")

    res = run_silent_process(
        [str(vmd_exe), "-dispdev", "text", "-e", str(tcl_path)],
        cwd=work_dir,
        timeout=240,
        cancel_event=cancel_event,
        register_pid=register_pid,
    )
    (work_dir / "vmd_stdout.log").write_text(res.stdout, encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError(f"VMD failed (rc={res.returncode}): {res.stdout[-400:]}")

    if use_ext:
        tach_exe = Path(cfg.tachyon_exe)
        if not tach_exe.is_file():
            raise RuntimeError("External Tachyon executable not configured for legacy fallback.")
        for dat, out_tga in [(white_tga.with_suffix(".dat"), white_tga), (black_tga.with_suffix(".dat"), black_tga)]:
            tr = run_silent_process(
                [str(tach_exe), "-aasamples", str(settings.aa_samples), str(dat), "-format", "TARGA", "-o", str(out_tga)],
                cwd=work_dir,
                timeout=240,
                cancel_event=cancel_event,
                register_pid=register_pid,
            )
            if tr.returncode != 0 or not out_tga.is_file():
                raise RuntimeError(f"External Tachyon failed (rc={tr.returncode})")

    if not white_tga.is_file() or not black_tga.is_file():
        raise RuntimeError("VMD did not produce both white and black TGA renders.")

    rgba, stats = difference_matte(white_tga, black_tga)
    if (
        scene.label_all_atoms
        or scene.labeled_atom_indices
        or scene.measurements
        or scene.atom_value_labels
        or scene.bond_value_labels
    ) and molecule_pdb and Path(molecule_pdb).is_file():
        atoms = parse_pdb_atoms_and_bonds(Path(molecule_pdb))["atoms"]
        if scene.label_all_atoms or scene.labeled_atom_indices:
            rgba = draw_atom_labels_rgba(rgba, atoms, scene, camera, dark_text=dark_text)
        if scene.measurements:
            rgba = draw_measurements_rgba(rgba, atoms, scene, camera, dark_text=dark_text)
        if scene.atom_value_labels or scene.bond_value_labels:
            rgba = draw_value_labels_rgba(rgba, atoms, scene, camera, dark_text=dark_text)
    if settings.autocrop:
        rgba = autocrop_rgba(rgba, pad=settings.padding_px)
    stats["vmd_elapsed_sec"] = res.elapsed_sec
    stats["engine"] = settings.engine
    return rgba, stats
