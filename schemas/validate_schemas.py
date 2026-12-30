"""Automated validation suite for Phase 2 WaveStudio schemas and templates."""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from jsonschema import Draft202012Validator, ValidationError

SCHEMAS_DIR = Path(__file__).resolve().parent


def validate_workflows_yaml() -> dict:
    wf_path = SCHEMAS_DIR / "workflows.yaml"
    data = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == "1.0.0"

    citations = data["citations"]
    assert len(citations) >= 6
    for ckey, cval in citations.items():
        assert cval.get("bibtex", "").strip().startswith("@"), f"Bad BibTeX for {ckey}"

    # Compile every regex parser pattern
    regex_count = 0
    for group, patterns in data["regex_parsers"].items():
        for name, pat in patterns.items():
            re.compile(pat)
            regex_count += 1

    # Validate workflows
    active_count = 0
    planned_count = 0
    for wf_id, wf in data["workflows"].items():
        assert wf["status"] in {"active", "planned"}, f"Bad status for {wf_id}"
        for ck in wf.get("citations", []):
            assert ck in citations, f"Unknown citation '{ck}' in workflow '{wf_id}'"
        if wf["status"] == "active":
            active_count += 1
            if wf["engine"] not in {"formchk", "python"}:
                assert wf.get("stdin_sequence"), f"Active workflow {wf_id} missing stdin_sequence"
            assert wf.get("outputs"), f"Active workflow {wf_id} missing outputs"
        else:
            planned_count += 1

    # Enforce Windows formchk safety rule
    fc = data["execution_rules"]["formchk"]
    assert fc["forbid_leading_dash_args"] is True
    assert fc["require_output_not_equal_input"] is True
    assert not any(a.startswith("-") for a in fc["args_template"])

    return {
        "citations": len(citations),
        "compiled_regexes": regex_count,
        "active_workflows": active_count,
        "planned_workflows": planned_count,
    }


def validate_project_schema() -> None:
    schema_path = SCHEMAS_DIR / "project.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    sample_project = {
        "schema_version": "1.0.0",
        "project_id": "proj_ben_001",
        "name": "Benzene HOMO & ESP Demo",
        "created_at": "2026-12-29T19:00:00Z",
        "updated_at": "2026-12-29T19:05:00Z",
        "source": {
            "primary_file": "e:\\chem\\calculation\\examples\\ben-sp.chk",
            "converted_fchk": "e:\\My AI Agent\\wavestudio\\runs\\run_01\\ben-sp.fchk",
            "auxiliary_files": ["e:\\chem\\calculation\\examples\\tdaweisuan 10.out"],
            "non_ascii_warning": None,
            "molecule_summary": {
                "formula": "H6 C6",
                "atom_count": 12,
                "charge": 0,
                "multiplicity": 1,
                "basis_functions": 222,
                "total_energy_au": -232.22441885,
                "point_group": "D6h",
                "homo_index": 21,
                "homo_energy_au": -0.30798,
                "lumo_index": 22,
                "lumo_energy_au": 0.0216,
                "gap_ev": 8.968,
            },
        },
        "camera": {
            "projection": "orthographic",
            "target": [0.0, 0.0, 0.0],
            "view_dir": [0.35, 0.72, 0.60],
            "up": [0.0, 0.64, -0.77],
            "ortho_height_angstrom": 9.8,
            "aspect": 1.0,
            "bookmarks": [
                {
                    "id": "bm_top",
                    "label": "Top Pi-Face",
                    "pose": {
                        "projection": "orthographic",
                        "target": [0.0, 0.0, 0.0],
                        "view_dir": [0.0, 0.0, 1.0],
                        "up": [0.0, 1.0, 0.0],
                        "ortho_height_angstrom": 9.5,
                        "aspect": 1.0,
                    },
                }
            ],
        },
        "scene": {
            "molecule_style": "cpk",
            "atom_scale": 0.8,
            "bond_radius": 0.28,
            "hidden_atom_indices": [],
            "layers": [
                {
                    "id": "layer_homo",
                    "type": "orbital_isosurface",
                    "name": "HOMO (MO 21)",
                    "visible": True,
                    "orbital_selector": "h",
                    "orbital_index": 21,
                    "cube_file": "runs/run_01/MOvalue.cub",
                    "isovalue": 0.04,
                    "positive_color": "#2473D9",
                    "negative_color": "#E66B1A",
                    "opacity": 0.78,
                    "material": "translucent",
                },
                {
                    "id": "layer_esp",
                    "type": "esp_mapped_surface",
                    "name": "ESP Surface (rho=0.001)",
                    "visible": False,
                    "density_cube": "runs/run_02/density_cg.cub",
                    "esp_cube": "runs/run_02/esp_cg.cub",
                    "extrema_pdb": "runs/run_02/surfanalysis.pdb",
                    "density_isovalue": 0.001,
                    "colormap": "RWB",
                    "color_range": [-18.83, 18.83],
                    "unit": "kcal/mol",
                    "symmetric_lock": True,
                    "opacity": 1.0,
                    "material": "glossy",
                    "show_extrema": True,
                },
            ],
        },
        "background": {
            "mode": "gradient",
            "gradient": {
                "type": "linear",
                "start_color": "#0F172A",
                "end_color": "#1E3252",
                "angle_deg": 180,
            },
        },
        "colorbar": {
            "enabled": True,
            "position": "right",
            "title": "ESP",
            "unit": "kcal/mol",
            "ticks": 5,
            "text_color_mode": "auto",
            "transparent_overlay": True,
        },
        "render_settings": {
            "engine": "vmd_tachyon_internal",
            "width_px": 1800,
            "height_px": 1800,
            "dpi": 300,
            "aa_samples": 12,
            "ao_enabled": True,
            "ao_samples": 12,
            "autocrop": True,
            "padding_px": 40,
            "margin_ratio": 0.14,
            "output_format": "png",
        },
        "plot_2d": {
            "kind": "uvvis",
            "journal_preset": "acs_single",
            "broadening": "gaussian",
            "fwhm": 0.4,
            "x_unit": "nm",
            "x_range": None,
            "invert_x": False,
            "show_sticks": True,
            "show_fill": True,
            "show_homo_line": False,
            "line_color": "#1F4E79",
            "stick_color": "#C0392B",
            "use_mathtext": True,
        },
        "runs": [
            {
                "run_id": "run_02",
                "workflow_id": "module2_esp",
                "output_dir": "runs/run_02",
                "status": "completed",
                "created_at": "2026-12-29T19:03:00Z",
                "elapsed_sec": 25.2,
                "artifacts": {
                    "density_cube": "runs/run_02/density_cg.cub",
                    "esp_cube": "runs/run_02/esp_cg.cub",
                    "extrema_pdb": "runs/run_02/surfanalysis.pdb",
                },
                "summary": {"min_val_kcal": -17.54, "max_val_kcal": 14.75},
                "citations_used": ["multiwfn_2012", "multiwfn_2024", "esp_surface_2012", "mpi_2021"],
            }
        ],
        "batch_template": {
            "lock_camera": True,
            "lock_isovalue": True,
            "lock_color_range": True,
            "lock_background": True,
            "lock_colorbar": True,
        },
    }

    validator.validate(sample_project)

    # Negative test: gradient mode missing `gradient` block MUST fail
    bad = copy.deepcopy(sample_project)
    bad["background"] = {"mode": "gradient"}
    try:
        validator.validate(bad)
        raise AssertionError("Expected ValidationError for missing gradient config")
    except ValidationError:
        pass

    # Negative test: perspective camera MUST fail
    bad_cam = copy.deepcopy(sample_project)
    bad_cam["camera"]["projection"] = "perspective"
    try:
        validator.validate(bad_cam)
        raise AssertionError("Expected ValidationError for perspective projection")
    except ValidationError:
        pass


def validate_blender_handoff_and_template() -> int:
    schema_path = SCHEMAS_DIR / "blender_handoff.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    sample_spec = {
        "schema_version": "1.0.0",
        "created_at": "2026-12-29T19:05:00Z",
        "molecule": {
            "formula": "H6 C6",
            "xyz_file": "molecule.xyz",
            "topology_file": "topology.json",
            "atom_count": 12,
            "units": "angstrom",
            "hidden_atom_indices": [],
        },
        "reference_figure": {
            "path": "reference_figure.png",
            "width_px": 1800,
            "height_px": 1800,
            "module": "module_2",
        },
        "camera": {
            "projection": "orthographic",
            "target": [0.0, 0.0, 0.0],
            "view_dir": [0.35, 0.72, 0.60],
            "up": [0.0, 0.64, -0.77],
            "ortho_height_angstrom": 9.8,
            "aspect": 1.0,
        },
        "meshes": [
            {
                "name": "esp_surface",
                "path": "meshes/esp_surface.ply",
                "role": "esp_surface",
                "isovalue": 0.001,
                "has_vertex_colors": True,
                "colormap": "RWB",
                "color_range_kcal": [-18.83, 18.83],
                "opacity": 1.0,
            }
        ],
        "background_intent": {
            "mode": "gradient",
            "description": "Deep navy studio gradient for TOC cover quality.",
        },
        "scientific_redlines": [
            "Do NOT translate, rotate, scale, or sculpt molecule.xyz coordinates or .ply surface geometry.",
            "Do NOT mirror or flip axes (molecular chirality must remain strictly invariant).",
            "Do NOT change ESP color semantics (red = negative / electron-rich, white = neutral, blue = positive / electron-poor).",
        ],
    }

    validator.validate(sample_spec)

    # Render Jinja2 template with StrictUndefined (catches any missing/typo variables)
    env = Environment(
        loader=FileSystemLoader(str(SCHEMAS_DIR)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    tpl = env.get_template("blender_agent_prompt.md.j2")
    rendered = tpl.render(
        molecule_formula=sample_spec["molecule"]["formula"],
        module_label="Module 2 — ESP Surface",
        handoff_dir="export_blender_handoff_20261229",
        reference_figure_path=sample_spec["reference_figure"]["path"],
        ref_width_px=sample_spec["reference_figure"]["width_px"],
        ref_height_px=sample_spec["reference_figure"]["height_px"],
        xyz_file=sample_spec["molecule"]["xyz_file"],
        atom_count=sample_spec["molecule"]["atom_count"],
        hidden_atom_indices=sample_spec["molecule"]["hidden_atom_indices"],
        topology_file=sample_spec["molecule"]["topology_file"],
        scene_spec_path="scene_spec.json",
        meshes=sample_spec["meshes"],
        scientific_redlines=sample_spec["scientific_redlines"],
        camera=sample_spec["camera"],
        background_mode=sample_spec["background_intent"]["mode"],
        background_description=sample_spec["background_intent"]["description"],
    )
    assert "H6 C6" in rendered and "esp_surface.ply" in rendered
    assert "red(−)/white(0)/blue(+)" in rendered
    return len(rendered)


def main() -> int:
    wf_stats = validate_workflows_yaml()
    print(f"[PASS] workflows.yaml: {wf_stats}")
    validate_project_schema()
    print("[PASS] project.schema.json: Draft 2020-12 valid + positive sample passed + 2 negative tests rejected")
    prompt_len = validate_blender_handoff_and_template()
    print(f"[PASS] blender_handoff.schema.json + blender_agent_prompt.md.j2 (StrictUndefined, {prompt_len} chars rendered)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
