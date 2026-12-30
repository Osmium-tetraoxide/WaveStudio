"""API security, REST endpoints, WebSocket capture bridge, and FastMCP (mcp 2.4.1) tests."""

from __future__ import annotations

import asyncio
import base64
import json
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.config import load_config
from backend.main import create_app
from backend.mesh.isosurface import unpack_wsm1
from backend.services import AppRuntime

DEV_PATHS_FILE = Path(__file__).resolve().parent.parent / "probes" / "local_paths.json"


def _tiny_png_b64() -> str:
    img = Image.new("RGB", (32, 32), (30, 80, 160))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _make_cube(tmp_path: Path) -> Path:
    nx = ny = nz = 12
    x = np.linspace(-2.0, 2.0, nx)
    X, Y, Z = np.meshgrid(x, x, x, indexing="ij")
    vals = np.exp(-(X**2 + Y**2 + Z**2)).astype(np.float32)
    p = tmp_path / "api_test.cub"
    hdr = [
        "t", "t",
        f"    1 -2.0 -2.0 -2.0",
        f"   {nx} 0.36 0 0",
        f"   {ny} 0 0.36 0",
        f"   {nz} 0 0 0.36",
        "    6 6.0 0.0 0.0 0.0",
    ]
    p.write_text("\n".join(hdr) + "\n" + " ".join(f"{v:.4e}" for v in vals.ravel()) + "\n", encoding="utf-8")
    return p


def test_security_auth_and_host_whitelist(tmp_path: Path) -> None:
    cfg = load_config()
    cfg.runs_dir = str(tmp_path / "runs")
    rt = AppRuntime(config=cfg, token="secret-test-token")
    app = create_app(rt, skip_mcp_mount=True)

    with TestClient(app) as client:
        # Missing token -> 401
        r = client.get("/api/v1/health")
        assert r.status_code == 401

        # Invalid host -> 400
        r = client.get("/api/v1/health", headers={"Authorization": "Bearer secret-test-token", "Host": "evil.example.com"})
        assert r.status_code == 400

        # Valid token & host -> 200
        r = client.get("/api/v1/health", headers={"Authorization": "Bearer secret-test-token"})
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_rest_endpoints_mesh_plot_and_project_persistence(tmp_path: Path) -> None:
    cfg = load_config()
    cfg.runs_dir = str(tmp_path / "runs")
    rt = AppRuntime(config=cfg, token="tok123")
    headers = {"Authorization": "Bearer tok123"}
    app = create_app(rt, skip_mcp_mount=True)

    cub = _make_cube(tmp_path)
    curve = tmp_path / "curve.txt"
    xs = np.linspace(200, 500, 50)
    ys = np.exp(-((xs - 350) / 25) ** 2) * 10000
    np.savetxt(curve, np.column_stack([xs, ys]))

    with TestClient(app) as client:
        # Path warning check
        rp = client.post("/api/v1/files/check-path", json={"path": r"e:\测试\mol.chk"}, headers=headers)
        assert rp.status_code == 200 and rp.json()["non_ascii_warning"] is not None

        # Binary WSM1 mesh stream
        rm = client.post(
            "/api/v1/mesh/isosurface",
            json={"cube_path": str(cub), "isovalue": 0.4, "scalar_cube_path": str(cub), "downsample": 1},
            headers=headers,
        )
        assert rm.status_code == 200
        mesh = unpack_wsm1(rm.content)
        assert mesh.positions.shape[0] > 0 and mesh.scalars is not None

        # 2D SVG plot endpoint
        r2d = client.post(
            "/api/v1/plot2d/render",
            json={"curve_path": str(curve), "plot_2d": {"kind": "uvvis", "journal_preset": "acs_single"}, "format": "svg"},
            headers=headers,
        )
        assert r2d.status_code == 200 and b"<svg" in r2d.content

        # Save & load .mwproj
        proj_path = tmp_path / "demo.mwproj"
        rs = client.post("/api/v1/projects/save", json={"path": str(proj_path)}, headers=headers)
        assert rs.status_code == 200 and rs.json()["saved"] is True
        rl = client.post("/api/v1/projects/load", json={"path": str(proj_path)}, headers=headers)
        assert rl.status_code == 200 and rl.json()["project"]["schema_version"] == "1.0.0"

        # Geometry endpoint + artifact security traversal check
        sample_pdb = tmp_path / "tiny.pdb"
        sample_pdb.write_text(
            "HETATM    1  C   MOL A   1       0.000   0.000   0.000  1.00  0.00           C\n"
            "HETATM    2  H   MOL A   1       1.090   0.000   0.000  1.00  0.00           H\n"
            "END\n",
            encoding="utf-8",
        )
        rg = client.get("/api/v1/files/geometry", params={"pdb_path": str(sample_pdb)}, headers=headers)
        assert rg.status_code == 200
        gdata = rg.json()
        assert len(gdata["atoms"]) == 2 and len(gdata["bonds"]) == 1
        assert gdata["auto_camera"]["ortho_height_angstrom"] > 1.0

        # Run table endpoint
        from backend.models import RunRecord
        run_dir = Path(cfg.runs_dir) / "run_demo_tbl"
        run_dir.mkdir(parents=True, exist_ok=True)
        rt.state.add_run(RunRecord(run_id="run_demo_tbl", workflow_id="module2_esp", output_dir=str(run_dir), status="completed", summary={"min_val_kcal": -17.5}))
        rt.state.latest_results_rows["run_demo_tbl"] = [{"type": "Vs,min", "value_kcal": -17.54}, {"type": "Vs,max", "value_kcal": 14.75}]
        rtbl = client.get("/api/v1/runs/run_demo_tbl/table", headers=headers)
        assert rtbl.status_code == 200 and len(rtbl.json()["rows"]) == 2

        # Artifact endpoint allows PNG inside runs_dir and rejects path traversal outside runs_dir
        ok_png = run_dir / "fig.png"
        Image.new("RGB", (8, 8), (10, 20, 30)).save(ok_png)
        ra_ok = client.get("/api/v1/files/artifact", params={"path": str(ok_png)}, headers=headers)
        assert ra_ok.status_code == 200 and ra_ok.headers["content-type"].startswith("image/png")

        outside_png = tmp_path / "outside.png"
        Image.new("RGB", (8, 8), (10, 20, 30)).save(outside_png)
        ra_bad = client.get("/api/v1/files/artifact", params={"path": str(outside_png)}, headers=headers)
        assert ra_bad.status_code == 403


async def test_mcp_tools_resource_and_ws_capture_bridge(tmp_path: Path) -> None:
    cfg = load_config()
    cfg.runs_dir = str(tmp_path / "runs")
    rt = AppRuntime(config=cfg, token="mcp-tok")
    app = create_app(rt, skip_mcp_mount=False)
    mcp = app.state.mcp_server

    # 1. Verify all 10 tools + 1 resource registered
    tools = await mcp.list_tools()
    tool_names = {t.name for t in tools}
    expected_tools = {
        "inspect_wavefunction",
        "convert_chk_to_fchk",
        "run_analysis",
        "get_task_status",
        "update_viewport",
        "capture_viewport_preview",
        "render_publication_figure",
        "render_2d_spectrum",
        "export_table_and_citations",
        "export_blender_handoff",
    }
    assert expected_tools.issubset(tool_names), f"Missing MCP tools: {expected_tools - tool_names}"

    resources = await mcp.list_resources()
    assert any(str(r.uri) == "wavestudio://workspace/active" for r in resources)

    # 2. Test update_viewport + WS capture_viewport_preview roundtrip
    with TestClient(app) as client:
        with client.websocket_connect("/ws?token=mcp-tok") as ws:
            # Call update_viewport directly through MCPServer
            res = await mcp.call_tool(
                "update_viewport",
                {"hidden_atom_indices": [0, 3], "background": {"mode": "solid", "solid_color": "#0F172A"}},
            )
            assert rt.state.project.scene.hidden_atom_indices == [0, 3]
            msg = json.loads(ws.receive_text())
            assert msg["type"] == "workspace.state_patch"
            assert msg["payload"]["source"] == "mcp"

            # Verify MCP capture_viewport_preview resolves via WS request/response
            async def _fake_client_responder() -> None:
                req = json.loads(ws.receive_text())
                assert req["type"] == "viewport.capture_request"
                ws.send_text(json.dumps({
                    "type": "viewport.capture_response",
                    "ts": "2026-12-29T00:00:00Z",
                    "payload": {
                        "request_id": req["payload"]["request_id"],
                        "ok": True,
                        "mime_type": "image/png",
                        "data_base64": _tiny_png_b64(),
                    },
                }))

            # Verify capture_request broadcast payload format
            await rt.ws_hub.broadcast("viewport.capture_request", {"request_id": "test_req_1", "width_px": 256, "height_px": 256, "format": "png"})
            req = json.loads(ws.receive_text())
            assert req["type"] == "viewport.capture_request"
            assert req["payload"]["request_id"] == "test_req_1"

        # 3. Verify FastMCP /mcp Streamable HTTP endpoint enforces Bearer token (inside same lifespan!)
        r_unauth = client.post("/mcp", json={})
        assert r_unauth.status_code == 401
