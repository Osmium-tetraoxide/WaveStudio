"""Tests for V2.4 pure-Python Reaction Path & IRC Energy Profile module."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.composer.reaction_profile import (
    compose_reaction_profile,
    parse_gaussian_irc,
    parse_stationary_point,
    verify_and_orient_irc,
)
from backend.config import EngineConfig, load_config
from backend.main import create_app
from backend.models import ReactionPointInput, ReactionProfileRequest, ReactionStepInput
from backend.services import AppRuntime

EXAMPLES = Path(r"E:\chem\calculation\examples")
IRC_CN = EXAMPLES / "irc-CN-qinhejiachengjiaquan.out"
IRC_DA = EXAMPLES / "IRC-DA.LOG"
OPT_FREQ_BEN = EXAMPLES / "opt+freq ben.out"


def _write_xyz(path: Path, elements: list[str], coords, energy_au: float | None = None) -> Path:
    lines = [str(len(elements)), f"E = {energy_au:.10f}" if energy_au is not None else "generated"]
    for sym, (x, y, z) in zip(elements, coords):
        lines.append(f"{sym:2s} {x:14.8f} {y:14.8f} {z:14.8f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_parse_real_gaussian_irc_both_files() -> None:
    pts_cn = parse_gaussian_irc(IRC_CN)
    assert len(pts_cn) == 31
    assert pts_cn[0].rxcoord < 0 < pts_cn[-1].rxcoord
    assert all(pts_cn[i].rxcoord <= pts_cn[i + 1].rxcoord for i in range(len(pts_cn) - 1))
    assert all(len(p.elements) == 6 and p.coords.shape == (6, 3) for p in pts_cn)
    # Peak energy near TS (rxcoord == 0)
    ts_pt = min(pts_cn, key=lambda p: abs(p.rxcoord))
    assert ts_pt.energy_au > pts_cn[0].energy_au
    assert ts_pt.energy_au > pts_cn[-1].energy_au

    pts_da = parse_gaussian_irc(IRC_DA)
    assert len(pts_da) == 81
    assert pts_da[0].rxcoord < 0 < pts_da[-1].rxcoord
    # Scientific notation check: PM6 energies around +0.0967 and -0.0061 Hartree
    assert max(p.energy_au for p in pts_da) > 0.08
    assert min(p.energy_au for p in pts_da) < 0.0


def test_parse_real_opt_freq_thermochemistry() -> None:
    sp = parse_stationary_point(OPT_FREQ_BEN)
    assert len(sp.elements) == 12
    assert sp.coords.shape == (12, 3)
    assert sp.scf_au is not None
    assert sp.zpe_au == pytest.approx(-232.176419, abs=1e-5)
    assert sp.h_au == pytest.approx(-232.171083, abs=1e-5)
    assert sp.g_au == pytest.approx(-232.203881, abs=1e-5)
    assert sp.imag_freqs == []


def test_irc_strict_endpoint_requirement_and_auto_flip(tmp_path: Path) -> None:
    pts = parse_gaussian_irc(IRC_CN)
    r_xyz = _write_xyz(tmp_path / "R.xyz", pts[0].elements, pts[0].coords, pts[0].energy_au)
    p_xyz = _write_xyz(tmp_path / "P.xyz", pts[-1].elements, pts[-1].coords, pts[-1].energy_au)

    # Strict: missing R or P or IRC MUST raise ValueError
    with pytest.raises(ValueError):
        compose_reaction_profile(
            ReactionProfileRequest(
                steps=[
                    ReactionStepInput(
                        kind="irc",
                        reactant=ReactionPointInput(file_path=None, label="R"),
                        product=ReactionPointInput(file_path=str(p_xyz), label="P"),
                        irc_file=str(IRC_CN),
                    )
                ]
            ),
            tmp_path / "run_missing_r",
        )
    with pytest.raises(ValueError):
        compose_reaction_profile(
            ReactionProfileRequest(
                steps=[
                    ReactionStepInput(
                        kind="irc",
                        reactant=ReactionPointInput(file_path=str(r_xyz), label="R"),
                        product=ReactionPointInput(file_path=None, label="P"),
                        irc_file=str(IRC_CN),
                    )
                ]
            ),
            tmp_path / "run_missing_p",
        )

    # Reversed endpoints (swap R and P) -> auto-flip must restore OK match!
    r_sp = parse_stationary_point(p_xyz)
    p_sp = parse_stationary_point(r_xyz)
    oriented, flipped, val, warns = verify_and_orient_irc(r_sp, pts, p_sp)
    assert flipped is True
    assert val["reactant_ok"] is True
    assert val["product_ok"] is True
    assert warns == []
    assert oriented[0].energy_au == pytest.approx(pts[-1].energy_au)

    # Render both strip_top and inline
    for layout in ("strip_top", "inline"):
        res = compose_reaction_profile(
            ReactionProfileRequest(
                steps=[
                    ReactionStepInput(
                        kind="irc",
                        reactant=ReactionPointInput(file_path=str(p_xyz), label="R_flip"),
                        product=ReactionPointInput(file_path=str(r_xyz), label="P_flip"),
                        irc_file=str(IRC_CN),
                    )
                ],
                structure_layout=layout,
                show_structures=True,
                show_barriers=True,
                title=f"IRC CN Addition ({layout})",
            ),
            tmp_path / f"run_{layout}",
        )
        for fmt in ("svg", "pdf", "png"):
            art = Path(res["artifacts"][fmt])
            assert art.is_file() and art.stat().st_size > 1000
        assert res["validation"][0]["flipped"] is True
        assert res["validation"][0]["reactant_ok"] is True
        assert res["validation"][0]["product_ok"] is True

    # Mismatched endpoint -> non-fatal Chinese warning
    bad_p = _write_xyz(tmp_path / "bad_P.xyz", pts[-1].elements, pts[-1].coords + 1.5, pts[-1].energy_au + 0.05)
    res_bad = compose_reaction_profile(
        ReactionProfileRequest(
            steps=[
                ReactionStepInput(
                    kind="irc",
                    reactant=ReactionPointInput(file_path=str(r_xyz), label="R"),
                    product=ReactionPointInput(file_path=str(bad_p), label="P_bad"),
                    irc_file=str(IRC_CN),
                )
            ],
            show_structures=False,
        ),
        tmp_path / "run_mismatch",
    )
    assert any("产物端校验提示" in w for w in res_bad["warnings"])


def test_multistep_irc_and_plateau_electrochemistry_stitching(tmp_path: Path) -> None:
    pts_cn = parse_gaussian_irc(IRC_CN)
    pts_da = parse_gaussian_irc(IRC_DA)
    cn_r = _write_xyz(tmp_path / "cn_r.xyz", pts_cn[0].elements, pts_cn[0].coords, pts_cn[0].energy_au)
    cn_p = _write_xyz(tmp_path / "cn_p.xyz", pts_cn[-1].elements, pts_cn[-1].coords, pts_cn[-1].energy_au)
    da_r = _write_xyz(tmp_path / "da_r.xyz", pts_da[0].elements, pts_da[0].coords, pts_da[0].energy_au)
    da_p = _write_xyz(tmp_path / "da_p.xyz", pts_da[-1].elements, pts_da[-1].coords, pts_da[-1].energy_au)

    # 1) 2-step IRC + IRC stitched
    res_irc2 = compose_reaction_profile(
        ReactionProfileRequest(
            steps=[
                ReactionStepInput(
                    kind="irc",
                    reactant=ReactionPointInput(file_path=str(cn_r), label="R"),
                    product=ReactionPointInput(file_path=str(cn_p), label="IM1"),
                    irc_file=str(IRC_CN),
                ),
                ReactionStepInput(
                    kind="irc",
                    reactant=ReactionPointInput(file_path=str(da_r), label="IM1"),
                    product=ReactionPointInput(file_path=str(da_p), label="P"),
                    irc_file=str(IRC_DA),
                    stitch_with_prev=True,
                ),
            ]
        ),
        tmp_path / "run_irc2",
    )
    assert len(res_irc2["rows"]) == 5  # R, TS1, IM1, TS2, P
    assert Path(res_irc2["artifacts"]["svg"]).stat().st_size > 2000

    # 2) 3-step electrochemistry plateau diagram in eV (manual energies, barrierless step included)
    res_echem = compose_reaction_profile(
        ReactionProfileRequest(
            steps=[
                ReactionStepInput(
                    kind="plateau",
                    reactant=ReactionPointInput(label="* + CO2", manual_energy=0.0),
                    ts=ReactionPointInput(label="TS1", manual_energy=0.52),
                    product=ReactionPointInput(label="*COOH", manual_energy=0.18),
                ),
                ReactionStepInput(
                    kind="plateau",
                    reactant=ReactionPointInput(label="*COOH", manual_energy=0.18),
                    product=ReactionPointInput(label="*CO + H2O", manual_energy=-0.12),
                    stitch_with_prev=True,
                ),
                ReactionStepInput(
                    kind="plateau",
                    reactant=ReactionPointInput(label="*CO", manual_energy=-0.12),
                    product=ReactionPointInput(label="* + CO", manual_energy=-0.35),
                    stitch_with_prev=True,
                ),
            ],
            unit="eV",
            energy_type="g",
            show_structures=False,
        ),
        tmp_path / "run_echem",
    )
    assert len(res_echem["rows"]) == 5
    assert Path(res_echem["artifacts"]["pdf"]).stat().st_size > 1000

    # 3) Hybrid IRC + Plateau + REST API endpoint verification
    cfg = EngineConfig(runs_dir=str(tmp_path / "runs"))
    rt = AppRuntime(config=cfg)
    app = create_app(rt, skip_mcp_mount=True)
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {rt.token}"}

    payload = {
        "steps": [
            {
                "kind": "irc",
                "reactant": {"file_path": str(cn_r), "label": "R"},
                "product": {"file_path": str(cn_p), "label": "IM1"},
                "irc_file": str(IRC_CN),
                "stitch_with_prev": False,
                "energy_offset": 0.0,
            },
            {
                "kind": "plateau",
                "reactant": {"file_path": str(cn_p), "label": "IM1"},
                "ts": {"label": "TS2", "manual_energy": 6.5},
                "product": {"label": "P_final", "manual_energy": -8.2},
                "stitch_with_prev": True,
                "energy_offset": 0.0,
            },
        ],
        "unit": "kcal/mol",
        "energy_type": "scf",
        "structure_layout": "strip_top",
        "show_structures": True,
        "show_barriers": True,
        "dpi": 300,
    }
    resp = client.post("/api/v1/reaction-profile/render", json=payload, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert Path(body["artifacts"]["svg"]).is_file()
    svg_resp = client.get("/api/v1/files/artifact", params={"path": body["artifacts"]["svg"]}, headers=headers)
    assert svg_resp.status_code == 200
    assert b"<svg" in svg_resp.content


def test_vmd_raytrace_reaction_profile_and_rotation(tmp_path: Path) -> None:
    cfg = load_config()
    if not cfg.vmd_exe or not Path(cfg.vmd_exe).is_file():
        pytest.skip("VMD not configured on this machine")

    pts = parse_gaussian_irc(IRC_CN)
    r_xyz = _write_xyz(tmp_path / "R.xyz", pts[0].elements, pts[0].coords, pts[0].energy_au)
    p_xyz = _write_xyz(tmp_path / "P.xyz", pts[-1].elements, pts[-1].coords, pts[-1].energy_au)

    run_dir = tmp_path / "run_vmd_raytrace"
    res = compose_reaction_profile(
        ReactionProfileRequest(
            steps=[
                ReactionStepInput(
                    kind="irc",
                    reactant=ReactionPointInput(file_path=str(r_xyz), label="HCHO + CN⁻"),
                    ts=ReactionPointInput(label="TS1"),
                    product=ReactionPointInput(file_path=str(p_xyz), label="Adduct"),
                    irc_file=str(IRC_CN),
                )
            ],
            structure_layout="strip_top",
            structure_renderer="vmd_raytrace",
            structure_rot_x=15.0,
            structure_rot_y=25.0,
            structure_rot_z=0.0,
            show_structures=True,
            show_barriers=True,
            title="CN⁻ Addition (VMD Raytrace)",
        ),
        run_dir,
        cfg=cfg,
    )
    assert res["renderer_used"] == "vmd_raytrace"
    assert res["warnings"] == []
    thumbs_dir = run_dir / "vmd_thumbs"
    assert len(list(thumbs_dir.glob("node_*.pdb"))) == 3
    assert len(list(thumbs_dir.glob("node_*_w.tga"))) == 3
    assert len(list(thumbs_dir.glob("node_*_b.tga"))) == 3
    for fmt in ("svg", "pdf", "png"):
        art = Path(res["artifacts"][fmt])
        assert art.is_file() and art.stat().st_size > 2000


def test_vmd_raytrace_graceful_fallback_when_vmd_missing(tmp_path: Path) -> None:
    pts = parse_gaussian_irc(IRC_CN)
    r_xyz = _write_xyz(tmp_path / "R.xyz", pts[0].elements, pts[0].coords, pts[0].energy_au)
    p_xyz = _write_xyz(tmp_path / "P.xyz", pts[-1].elements, pts[-1].coords, pts[-1].energy_au)

    res = compose_reaction_profile(
        ReactionProfileRequest(
            steps=[
                ReactionStepInput(
                    kind="irc",
                    reactant=ReactionPointInput(file_path=str(r_xyz), label="R"),
                    product=ReactionPointInput(file_path=str(p_xyz), label="P"),
                    irc_file=str(IRC_CN),
                )
            ],
            structure_renderer="vmd_raytrace",
            show_structures=True,
        ),
        tmp_path / "run_vmd_fallback",
        cfg=EngineConfig(vmd_exe=""),
    )
    assert res["renderer_used"] == "python_fast"
    assert any("VMD 光追缩略图失败或未配置" in w for w in res["warnings"])
    for fmt in ("svg", "pdf", "png"):
        art = Path(res["artifacts"][fmt])
        assert art.is_file() and art.stat().st_size > 1000
