"""Generate self-contained Blender AI Handoff Kit + validated scene_spec.json + Jinja2 prompt."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from jsonschema import Draft202012Validator
from PIL import Image

from backend.config import SCHEMAS_DIR
from backend.mesh.isosurface import export_ply, extract_isosurface
from backend.models import BackgroundSpec, CameraPose, EspLayer, OrbitalLayer, SceneSpec, utc_now_iso
from backend.workflows.parsers import parse_pdb_atoms_and_bonds

DEFAULT_REDLINES = [
    "Do NOT translate, rotate, scale, or sculpt molecule.xyz coordinates or any .ply surface geometry.",
    "Do NOT mirror or flip axes (molecular chirality must remain strictly invariant).",
    "Do NOT alter physical color semantics (orbital phase colors or ESP red = negative / white = neutral / blue = positive).",
]


def _write_xyz(atoms: list[dict[str, Any]], out_path: Path, comment: str) -> None:
    lines = [str(len(atoms)), comment]
    for a in atoms:
        lines.append(f"{a['element']:<2s} {a['x']:12.6f} {a['y']:12.6f} {a['z']:12.6f}")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_blender_handoff_kit(
    *,
    output_root: Path,
    molecule_pdb: Path,
    molecule_formula: str,
    reference_figure_path: Path,
    scene: SceneSpec,
    camera: CameraPose,
    background: BackgroundSpec,
    module: str,
) -> dict[str, Any]:
    """Assemble self-contained handoff directory validated against blender_handoff.schema.json."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    kit_dir = output_root / f"export_blender_handoff_{ts}"
    meshes_dir = kit_dir / "meshes"
    meshes_dir.mkdir(parents=True, exist_ok=True)

    # 1. Reference anchor image
    ref_dst = kit_dir / "reference_figure.png"
    ref_img = Image.open(reference_figure_path)
    ref_w, ref_h = ref_img.size
    shutil.copy2(reference_figure_path, ref_dst)

    # 2. Geometry + topology
    topo = parse_pdb_atoms_and_bonds(molecule_pdb)
    _write_xyz(topo["atoms"], kit_dir / "molecule.xyz", f"WaveStudio handoff: {molecule_formula}")
    (kit_dir / "topology.json").write_text(
        json.dumps(
            {
                "formula": molecule_formula,
                "atoms": topo["atoms"],
                "bonds": topo["bonds"],
                "hidden_atom_indices": scene.hidden_atom_indices,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # 3. Export PLY meshes with vertex RGB colors
    exported_meshes: list[dict[str, Any]] = []
    for layer in scene.layers:
        if not layer.visible:
            continue
        if isinstance(layer, OrbitalLayer):
            pos_mesh = extract_isosurface(layer.cube_file, layer.isovalue)
            pos_path = meshes_dir / f"{layer.id}_pos.ply"
            export_ply(pos_mesh, pos_path, color_hex=layer.positive_color)
            exported_meshes.append({
                "name": f"{layer.name} (+)",
                "path": f"meshes/{pos_path.name}",
                "role": "orbital_pos",
                "isovalue": float(layer.isovalue),
                "has_vertex_colors": True,
                "color_hex": layer.positive_color,
                "opacity": float(layer.opacity),
            })

            neg_mesh = extract_isosurface(layer.cube_file, -layer.isovalue)
            neg_path = meshes_dir / f"{layer.id}_neg.ply"
            export_ply(neg_mesh, neg_path, color_hex=layer.negative_color)
            exported_meshes.append({
                "name": f"{layer.name} (-)",
                "path": f"meshes/{neg_path.name}",
                "role": "orbital_neg",
                "isovalue": float(-layer.isovalue),
                "has_vertex_colors": True,
                "color_hex": layer.negative_color,
                "opacity": float(layer.opacity),
            })

        elif isinstance(layer, EspLayer):
            esp_mesh = extract_isosurface(
                layer.density_cube,
                layer.density_isovalue,
                scalar_cube_path=layer.esp_cube,
            )
            # Convert color_range to a.u. matching raw cube scalar units
            scale = 627.5094740631 if layer.unit == "kcal/mol" else (27.211386245988 if layer.unit == "eV" else 1.0)
            vmin_au, vmax_au = layer.color_range[0] / scale, layer.color_range[1] / scale
            esp_path = meshes_dir / f"{layer.id}.ply"
            export_ply(
                esp_mesh,
                esp_path,
                colormap=layer.colormap,
                vmin=vmin_au,
                vmax=vmax_au,
            )
            kcal_scale = 627.5094740631
            exported_meshes.append({
                "name": layer.name,
                "path": f"meshes/{esp_path.name}",
                "role": "esp_surface",
                "isovalue": float(layer.density_isovalue),
                "has_vertex_colors": True,
                "colormap": layer.colormap,
                "color_range_kcal": [round(vmin_au * kcal_scale, 2), round(vmax_au * kcal_scale, 2)],
                "opacity": float(layer.opacity),
            })

    bg_desc = {
        "white": "Clean pure-white publication paper backdrop.",
        "transparent": "Transparent studio film (film_transparent=True) for flexible compositing.",
        "solid": f"Solid studio color backdrop ({background.solid_color}).",
        "gradient": "Smooth deep-toned gradient studio backdrop suitable for TOC / cover art.",
        "image": "Custom atmospheric backdrop matching user reference image.",
    }.get(background.mode, "Clean studio backdrop.")

    scene_spec = {
        "schema_version": "1.0.0",
        "created_at": utc_now_iso(),
        "molecule": {
            "formula": molecule_formula,
            "xyz_file": "molecule.xyz",
            "topology_file": "topology.json",
            "atom_count": len(topo["atoms"]),
            "units": "angstrom",
            "hidden_atom_indices": scene.hidden_atom_indices,
        },
        "reference_figure": {
            "path": "reference_figure.png",
            "width_px": ref_w,
            "height_px": ref_h,
            "module": module,
        },
        "camera": camera.model_dump(mode="json"),
        "meshes": exported_meshes,
        "background_intent": {
            "mode": background.mode,
            "description": bg_desc,
        },
        "scientific_redlines": DEFAULT_REDLINES,
    }

    # Validate against frozen JSON Schema
    schema = json.loads((SCHEMAS_DIR / "blender_handoff.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(scene_spec)
    spec_path = kit_dir / "scene_spec.json"
    spec_path.write_text(json.dumps(scene_spec, indent=2, ensure_ascii=False), encoding="utf-8")

    # Render Jinja2 prompt with StrictUndefined
    env = Environment(
        loader=FileSystemLoader(str(SCHEMAS_DIR)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    tpl = env.get_template("blender_agent_prompt.md.j2")
    prompt_text = tpl.render(
        molecule_formula=molecule_formula,
        module_label="Module 1 — Molecular Orbital" if module == "module_1" else "Module 2 — ESP Surface",
        handoff_dir=str(kit_dir),
        reference_figure_path="reference_figure.png",
        ref_width_px=ref_w,
        ref_height_px=ref_h,
        xyz_file="molecule.xyz",
        atom_count=len(topo["atoms"]),
        hidden_atom_indices=scene.hidden_atom_indices,
        topology_file="topology.json",
        scene_spec_path="scene_spec.json",
        meshes=exported_meshes,
        scientific_redlines=DEFAULT_REDLINES,
        camera=scene_spec["camera"],
        background_mode=background.mode,
        background_description=bg_desc,
    )
    prompt_path = kit_dir / "BLENDER_AGENT_PROMPT.md"
    prompt_path.write_text(prompt_text, encoding="utf-8")

    files = sorted(str(p.relative_to(kit_dir)) for p in kit_dir.rglob("*") if p.is_file())
    return {
        "handoff_dir": str(kit_dir),
        "prompt_path": str(prompt_path),
        "scene_spec_path": str(spec_path),
        "files": files,
    }
