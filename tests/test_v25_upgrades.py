"""Comprehensive tests for WaveStudio V2.5 upgrades (A1-A3, B1, B2, C1)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.composer.panel_composer import compose_figure_panels
from backend.composer.reaction_profile import compose_reaction_profile, parse_gaussian_irc
from backend.config import EngineConfig, load_config
from backend.core.storage import cleanup_runs_dir, summarize_runs_dir
from backend.main import create_app
from backend.models import (
    PanelComposeRequest,
    PanelItemInput,
    ProjectState,
    ReactionPathwayInput,
    ReactionPointInput,
    ReactionProfileRequest,
    ReactionStepInput,
)
from backend.services import AppRuntime

EXAMPLES = Path(r"E:\chem\calculation\examples")
IRC_CN = EXAMPLES / "irc-CN-qinhejiachengjiaquan.out"
IRC_DA = EXAMPLES / "IRC-DA.LOG"


def _write_xyz(path: Path, elements: list[str], coords, energy_au: float | None = None) -> Path:
    lines = [str(len(elements)), f"E = {energy_au:.10f}" if energy_au is not None else "generated"]
    for sym, (x, y, z) in zip(elements, coords):
        lines.append(f"{sym:2s} {x:14.8f} {y:14.8f} {z:14.8f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_a1_ts_bond_lengths_and_per_point_rotation(tmp_path: Path) -> None:
    pts = parse_gaussian_irc(IRC_CN)
    r_xyz = _write_xyz(tmp_path / "R.xyz", pts[0].elements, pts[0].coords, pts[0].energy_au)
    p_xyz = _write_xyz(tmp_path / "P.xyz", pts[-1].elements, pts[-1].coords, pts[-1].energy_au)

    # Python fast with bond lengths + per-point rotation override on TS
    res_py = compose_reaction_profile(
        ReactionProfileRequest(
            steps=[
                ReactionStepInput(
                    kind="irc",
                    reactant=ReactionPointInput(file_path=str(r_xyz), label="R"),
                    ts=ReactionPointInput(label="TS1", rot_x=10.0, rot_y=35.0, rot_z=0.0),
                    product=ReactionPointInput(file_path=str(p_xyz), label="P"),
                    irc_file=str(IRC_CN),
                )
            ],
            structure_renderer="python_fast",
            show_ts_bond_lengths=True,
        ),
        tmp_path / "a1_py",
    )
    assert res_py["renderer_used"] == "python_fast"
    assert Path(res_py["artifacts"]["png"]).stat().st_size > 5000

    # VMD raytrace with bond-length badge if VMD is available
    cfg = load_config()
    if cfg.vmd_exe and Path(cfg.vmd_exe).is_file():
        res_vmd = compose_reaction_profile(
            ReactionProfileRequest(
                steps=[
                    ReactionStepInput(
                        kind="irc",
                        reactant=ReactionPointInput(file_path=str(r_xyz), label="R"),
                        ts=ReactionPointInput(label="TS1", rot_x=15.0, rot_y=20.0, rot_z=0.0),
                        product=ReactionPointInput(file_path=str(p_xyz), label="P"),
                        irc_file=str(IRC_CN),
                    )
                ],
                structure_renderer="vmd_raytrace",
                show_ts_bond_lengths=True,
            ),
            tmp_path / "a1_vmd",
            cfg=cfg,
        )
        assert res_vmd["renderer_used"] == "vmd_raytrace"
        assert res_vmd["warnings"] == []
        assert Path(res_vmd["artifacts"]["png"]).stat().st_size > 5000


def test_a2_multi_pathway_overlay_and_legend(tmp_path: Path) -> None:
    pts_cn = parse_gaussian_irc(IRC_CN)
    r_xyz = _write_xyz(tmp_path / "R.xyz", pts_cn[0].elements, pts_cn[0].coords, pts_cn[0].energy_au)
    p_xyz = _write_xyz(tmp_path / "P.xyz", pts_cn[-1].elements, pts_cn[-1].coords, pts_cn[-1].energy_au)

    res = compose_reaction_profile(
        ReactionProfileRequest(
            pathways=[
                ReactionPathwayInput(
                    name="Path A (IRC)",
                    color="#1D4ED8",
                    line_style="solid",
                    steps=[
                        ReactionStepInput(
                            kind="irc",
                            reactant=ReactionPointInput(file_path=str(r_xyz), label="R"),
                            ts=ReactionPointInput(label="TS_A"),
                            product=ReactionPointInput(file_path=str(p_xyz), label="P_A"),
                            irc_file=str(IRC_CN),
                        )
                    ],
                ),
                ReactionPathwayInput(
                    name="Path B (Catalyzed)",
                    color="#DC2626",
                    line_style="dashed",
                    steps=[
                        ReactionStepInput(
                            kind="plateau",
                            reactant=ReactionPointInput(label="R", manual_energy=0.0),
                            ts=ReactionPointInput(label="TS_B", manual_energy=2.1),
                            product=ReactionPointInput(label="P_B", manual_energy=-1.8),
                        )
                    ],
                ),
            ],
            show_structures=True,
            show_barriers=True,
            title="Competing Pathways Comparison",
        ),
        tmp_path / "a2_multi",
    )
    assert res["columns"][0] == "pathway"
    assert len({r["pathway"] for r in res["rows"]}) == 2
    svg_text = Path(res["artifacts"]["svg"]).read_text(encoding="utf-8")
    assert "Path A (IRC)" in svg_text
    assert "Path B (Catalyzed)" in svg_text
    assert Path(res["artifacts"]["png"]).stat().st_size > 5000


def test_a3_mwproj_roundtrip_with_reaction_profile(tmp_path: Path) -> None:
    cfg = EngineConfig(runs_dir=str(tmp_path / "runs"))
    rt = AppRuntime(config=cfg)
    rp_req = ReactionProfileRequest(
        pathways=[
            ReactionPathwayInput(
                name="Main",
                color="#1D4ED8",
                line_style="solid",
                steps=[
                    ReactionStepInput(
                        kind="plateau",
                        reactant=ReactionPointInput(label="R", manual_energy=0.0, rot_y=15.0),
                        ts=ReactionPointInput(label="TS", manual_energy=12.4),
                        product=ReactionPointInput(label="P", manual_energy=-5.2),
                    )
                ],
            )
        ],
        unit="kcal/mol",
        show_ts_bond_lengths=True,
        structure_renderer="vmd_raytrace",
    )
    proj = ProjectState(name="V25 Test", reaction_profile=rp_req)
    mwproj_path = tmp_path / "test_v25.mwproj"
    rt.state.save_mwproj(mwproj_path, proj)

    raw = json.loads(mwproj_path.read_text(encoding="utf-8"))
    assert raw["reaction_profile"]["show_ts_bond_lengths"] is True

    loaded, _missing, _warn = rt.state.load_mwproj(mwproj_path)
    assert loaded.reaction_profile is not None
    assert loaded.reaction_profile.pathways[0].name == "Main"
    assert loaded.reaction_profile.pathways[0].steps[0].reactant.rot_y == 15.0


def test_b1_b2_c1_api_endpoints(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    cfg = EngineConfig(runs_dir=str(runs_dir))
    rt = AppRuntime(config=cfg)
    app = create_app(rt, skip_mcp_mount=True)
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {rt.token}"}

    # B1: IRC trajectory & export frame XYZ
    traj_resp = client.post(
        "/api/v1/reaction-profile/irc-trajectory",
        json={"irc_file": str(IRC_CN)},
        headers=headers,
    )
    assert traj_resp.status_code == 200, traj_resp.text
    traj = traj_resp.json()
    assert traj["n_frames"] == 31
    assert 0 <= traj["ts_index"] < 31
    assert len(traj["frames"][0]["coords"]) == 6
    b0 = {(b["a"], b["b"]) for b in traj["frames"][0]["bonds"]}
    b1 = {(b["a"], b["b"]) for b in traj["frames"][-1]["bonds"]}
    assert b0 != b1  # live bonds perceive forming/breaking bond across IRC!

    xyz_out = tmp_path / "frame_ts.xyz"
    ts_f = traj["frames"][traj["ts_index"]]
    exp_resp = client.post(
        "/api/v1/reaction-profile/export-frame-xyz",
        json={
            "elements": traj["elements"],
            "coords": ts_f["coords"],
            "comment": "TS frame",
            "output_path": str(xyz_out),
        },
        headers=headers,
    )
    assert exp_resp.status_code == 200
    assert xyz_out.is_file() and xyz_out.read_text(encoding="utf-8").startswith("6\n")

    # B2: Generate 2 real PNGs then compose them into 1x2 panel with (a)/(b)
    pts = parse_gaussian_irc(IRC_CN)
    r_xyz = _write_xyz(tmp_path / "R.xyz", pts[0].elements, pts[0].coords, pts[0].energy_au)
    p_xyz = _write_xyz(tmp_path / "P.xyz", pts[-1].elements, pts[-1].coords, pts[-1].energy_au)
    rp1 = compose_reaction_profile(
        ReactionProfileRequest(
            steps=[ReactionStepInput(kind="irc", reactant=ReactionPointInput(file_path=str(r_xyz), label="R"), product=ReactionPointInput(file_path=str(p_xyz), label="P"), irc_file=str(IRC_CN))],
            show_structures=False,
        ),
        tmp_path / "sub1",
    )
    rp2 = compose_reaction_profile(
        ReactionProfileRequest(
            steps=[ReactionStepInput(kind="plateau", reactant=ReactionPointInput(label="*+CO2", manual_energy=0.0), ts=ReactionPointInput(label="TS", manual_energy=0.45), product=ReactionPointInput(label="*COOH", manual_energy=0.12))],
            unit="eV",
            show_structures=False,
        ),
        tmp_path / "sub2",
    )
    panel_resp = client.post(
        "/api/v1/composer/panels",
        json={
            "items": [
                {"path": rp1["artifacts"]["png"], "caption": "IRC Profile"},
                {"path": rp2["artifacts"]["png"], "caption": "Free Energy (eV)"},
            ],
            "layout": "1x2",
            "journal_preset": "acs_double",
            "label_style": "(a)",
            "label_position": "top_left_outside",
            "dpi": 300,
            "title": "Figure 1. Reaction Profiles",
        },
        headers=headers,
    )
    assert panel_resp.status_code == 200, panel_resp.text
    pbody = panel_resp.json()
    assert pbody["rows"] == 1 and pbody["cols"] == 2
    for fmt in ("png", "pdf", "svg"):
        assert Path(pbody["artifacts"][fmt]).is_file() and Path(pbody["artifacts"][fmt]).stat().st_size > 2000

    # C1: runs/ disk summary & safe cleanup (preserves final artifacts!)
    sample_run = runs_dir / "old_run"
    sample_run.mkdir(parents=True, exist_ok=True)
    cub = sample_run / "density.cub"
    tga = sample_run / "render.tga"
    png = sample_run / "final.png"
    svg = sample_run / "final.svg"
    fchk = sample_run / "mol.fchk"
    for fp, payload in [(cub, b"c" * 4096), (tga, b"t" * 2048), (png, b"p" * 1024), (svg, b"s" * 512), (fchk, b"f" * 512)]:
        fp.write_bytes(payload)
    old_ts = time.time() - 10 * 86400
    for fp in (cub, tga, png, svg, fchk):
        os.utime(fp, (old_ts, old_ts))

    sum_resp = client.get("/api/v1/storage/runs-summary", headers=headers)
    assert sum_resp.status_code == 200
    summary = sum_resp.json()
    assert summary["temp_grid_files"] >= 2
    assert summary["temp_grid_bytes"] >= 6144

    clean_resp = client.post(
        "/api/v1/storage/cleanup",
        json={"older_than_days": 7, "clean_cubes_only": True},
        headers=headers,
    )
    assert clean_resp.status_code == 200
    clean = clean_resp.json()
    assert clean["deleted_files"] == 2
    assert clean["freed_bytes"] == 6144
    assert not cub.exists() and not tga.exists()
    assert png.exists() and svg.exists() and fchk.exists()
