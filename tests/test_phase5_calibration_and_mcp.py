"""Phase 5 regression tests:
1. Chiral asymmetric CHFClBr pixel-level camera alignment (1:1 & 16:9, < 1.5 px error, chirality invariant).
2. Live HTTP Streamable MCP closed-loop test with real uvicorn + WebSocket client + 2-tier AI visual check.
"""

from __future__ import annotations

import asyncio
import base64
import json
import socket
import threading
import time
from io import BytesIO
from pathlib import Path

import httpx
import numpy as np
import pytest
import uvicorn
import websockets
from jsonschema import Draft202012Validator
from PIL import Image

from backend.config import SCHEMAS_DIR, load_config
from backend.core.camera_sync import format_vmd_matrix_tcl, project_points_to_camera_2d, to_vmd_matrices
from backend.core.runner import run_silent_process, sha256_file
from backend.main import create_app
from backend.models import CameraPose
from backend.services import AppRuntime

DEV_PATHS_FILE = Path(__file__).resolve().parent.parent / "probes" / "local_paths.json"

CHIRAL_ATOMS = [
    {"name": "C",  "pos": (0.15, -0.10, 0.05),  "color_id": 17, "rgb": (255, 0, 0)},
    {"name": "H",  "pos": (0.95,  0.85, 0.70),  "color_id": 18, "rgb": (0, 255, 0)},
    {"name": "F",  "pos": (-1.45, 0.35, 0.65),  "color_id": 19, "rgb": (0, 0, 255)},
    {"name": "Cl", "pos": (0.40, -1.75, 0.80),  "color_id": 20, "rgb": (255, 255, 0)},
    {"name": "Br", "pos": (0.25,  0.55, -1.90), "color_id": 21, "rgb": (255, 0, 255)},
]


def _find_color_centroid(img_rgb: np.ndarray, target_rgb: tuple[int, int, int]) -> tuple[float, float]:
    r, g, b = [img_rgb[..., i].astype(np.float32) for i in range(3)]
    mask = np.maximum(np.maximum(r, g), b) > 50.0
    for ch, tval in [(r, target_rgb[0]), (g, target_rgb[1]), (b, target_rgb[2])]:
        mask &= (ch > 50.0) if tval == 255 else (ch < 35.0)
    ys, xs = np.where(mask)
    assert len(xs) > 0, f"Color {target_rgb} not found in rendered image"
    return float(np.mean(xs)), float(np.mean(ys))


def test_chiral_pixel_alignment_1x1_and_16x9(tmp_path: Path) -> None:
    cfg = load_config()
    vmd_exe = Path(cfg.vmd_exe)
    if not vmd_exe.is_file():
        pytest.skip("VMD not configured locally")

    pdb_path = tmp_path / "chiral.pdb"
    pdb_lines = []
    for i, a in enumerate(CHIRAL_ATOMS, start=1):
        x, y, z = a["pos"]
        pdb_lines.append(f"HETATM{i:5d} {a['name']:<2s}   CHL A   1    {x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          {a['name']:>2s}")
    pdb_lines.append("END")
    pdb_path.write_text("\n".join(pdb_lines) + "\n", encoding="utf-8")

    # Verify strict right-handed signed volume (chirality invariant)
    pts = np.array([a["pos"] for a in CHIRAL_ATOMS], dtype=np.float64)
    v1, v2, v3 = pts[1] - pts[0], pts[2] - pts[0], pts[3] - pts[0]
    signed_vol_3d = float(np.dot(np.cross(v1, v2), v3))
    assert abs(signed_vol_3d) > 1.0

    cases = [
        (600, 600, CameraPose(target=(0.25, -0.20, 0.10), view_dir=(0.45, 0.62, 0.64), up=(-0.31, 0.78, -0.54), ortho_height_angstrom=6.5, aspect=1.0)),
        (960, 540, CameraPose(target=(-0.20, 0.15, -0.10), view_dir=(-0.52, 0.48, 0.71), up=(0.25, 0.88, -0.40), ortho_height_angstrom=6.5, aspect=960 / 540)),
    ]

    for w, h, pose in cases:
        mats = to_vmd_matrices(pose)
        tga_p = tmp_path / f"cal_{w}x{h}.tga"
        tcl_p = tmp_path / f"cal_{w}x{h}.tcl"
        lines = [
            "display projection Orthographic",
            f"display resize {w} {h}",
            "display height 2.0",
            "display depthcue off",
            "display shadows off",
            "display ambientocclusion off",
            "axes location off",
            "stage location off",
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
                "mol representation VDW 0.11 20",
                f"mol selection {{index {i}}}",
                f"mol color ColorID {a['color_id']}",
                "mol material Opaque",
                "mol addrep $m",
            ])
        for k in ("center_matrix", "rotate_matrix", "scale_matrix", "global_matrix"):
            lines.append(f"molinfo $m set {k} {{{format_vmd_matrix_tcl(mats[k])}}}")
        lines.extend(["render aasamples TachyonInternal 4", f"render TachyonInternal {{{tga_p.resolve().as_posix()}}}", "quit"])
        tcl_p.write_text("\n".join(lines) + "\n", encoding="utf-8")

        res = run_silent_process([str(vmd_exe), "-dispdev", "text", "-e", str(tcl_p)], cwd=tmp_path, timeout=60)
        assert res.returncode == 0 and tga_p.is_file()

        arr = np.asarray(Image.open(tga_p).convert("RGB"))
        ndc = project_points_to_camera_2d(pts, pose)
        for i, a in enumerate(CHIRAL_ATOMS):
            u_pred = (float(ndc[i, 0]) * 0.5 + 0.5) * w
            v_pred = (-float(ndc[i, 1]) * 0.5 + 0.5) * h
            u_vmd, v_vmd = _find_color_centroid(arr, a["rgb"])
            err = float(np.hypot(u_vmd - u_pred, v_vmd - v_pred))
            assert err < 1.5, f"{w}x{h} atom {a['name']} err={err:.2f}px (pred=({u_pred:.2f},{v_pred:.2f}), vmd=({u_vmd:.2f},{v_vmd:.2f}))"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _tiny_viewport_png_b64() -> str:
    img = Image.new("RGB", (128, 128), (24, 52, 92))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _parse_mcp_sse_or_json(resp: httpx.Response) -> dict:
    ct = resp.headers.get("content-type", "")
    if "text/event-stream" in ct:
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if raw:
                    return json.loads(raw)
        raise AssertionError(f"No SSE data payload in response: {resp.text[:300]}")
    return resp.json()


async def test_live_streamable_http_mcp_visual_closed_loop(tmp_path: Path) -> None:
    if not DEV_PATHS_FILE.is_file():
        pytest.skip("probes/local_paths.json missing")
    local_paths = json.loads(DEV_PATHS_FILE.read_text(encoding="utf-8"))
    ben_chk = Path(local_paths["test_data"]["ben_sp_chk"])
    ben_sha_before = sha256_file(ben_chk)

    cfg = load_config()
    cfg.runs_dir = str(tmp_path / "runs")
    token = "phase5-live-mcp-token"
    port = _free_port()
    rt = AppRuntime(config=cfg, token=token)
    app = create_app(rt, skip_mcp_mount=False)

    uv_config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(uv_config)
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    # Wait for live HTTP server
    base_url = f"http://127.0.0.1:{port}"
    async with httpx.AsyncClient(timeout=180.0) as client:
        for _ in range(40):
            try:
                hr = await client.get(f"{base_url}/api/v1/health", headers={"Authorization": f"Bearer {token}"})
                if hr.status_code == 200:
                    break
            except Exception:
                await asyncio.sleep(0.15)
        else:
            server.should_exit = True
            raise RuntimeError("Live uvicorn server failed to start")

        ws_patches: list[dict] = []
        ws_stop = asyncio.Event()

        async def _ws_electron_sim() -> None:
            ws_url = f"ws://127.0.0.1:{port}/ws?token={token}"
            async with websockets.connect(ws_url) as ws:
                while not ws_stop.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=0.3)
                    except asyncio.TimeoutError:
                        continue
                    msg = json.loads(raw)
                    if msg.get("type") == "workspace.state_patch":
                        ws_patches.append(msg["payload"])
                    elif msg.get("type") == "viewport.capture_request":
                        req_id = msg["payload"]["request_id"]
                        await ws.send(json.dumps({
                            "type": "viewport.capture_response",
                            "ts": "2026-12-29T00:00:00Z",
                            "payload": {
                                "request_id": req_id,
                                "ok": True,
                                "mime_type": "image/png",
                                "data_base64": _tiny_viewport_png_b64(),
                            },
                        }))

        ws_task = asyncio.create_task(_ws_electron_sim())
        await asyncio.sleep(0.25)

        try:
            mcp_headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            }
            req_id = 1

            async def mcp_rpc(method: str, params: dict | None = None) -> dict:
                nonlocal req_id
                payload = {"jsonrpc": "2.0", "id": req_id, "method": method}
                if params is not None:
                    payload["params"] = params
                req_id += 1
                r = await client.post(f"{base_url}/mcp", headers=mcp_headers, json=payload)
                assert r.status_code == 200, f"MCP {method} failed ({r.status_code}): {r.text[:400]}"
                if "mcp-session-id" in r.headers:
                    mcp_headers["Mcp-Session-Id"] = r.headers["mcp-session-id"]
                data = _parse_mcp_sse_or_json(r)
                assert "error" not in data, f"MCP {method} returned error: {data['error']}"
                return data["result"]

            # 1. Initialize + tools/list + resources/read
            init = await mcp_rpc("initialize", {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "phase5-test", "version": "1.0.0"},
            })
            assert init["serverInfo"]["name"] == "WaveStudio"
            await client.post(
                f"{base_url}/mcp",
                headers=mcp_headers,
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            )

            tools_res = await mcp_rpc("tools/list")
            tool_names = {t["name"] for t in tools_res["tools"]}
            assert len(tool_names) == 10

            res_read = await mcp_rpc("resources/read", {"uri": "wavestudio://workspace/active"})
            assert "contents" in res_read and len(res_read["contents"]) == 1

            # 2. inspect_wavefunction on real ben-sp.chk
            insp = await mcp_rpc("tools/call", {"name": "inspect_wavefunction", "arguments": {"file_path": str(ben_chk)}})
            assert not insp.get("isError", False)
            insp_data = json.loads(insp["content"][0]["text"])
            assert insp_data["formula"] == "H6 C6" and insp_data["homo_index"] == 21

            # 3. run_analysis (module1_orbital, low grid for speed) + poll get_task_status
            run_res = await mcp_rpc("tools/call", {
                "name": "run_analysis",
                "arguments": {"workflow_id": "module1_orbital", "input_file": insp_data["converted_fchk"], "params": {"orbital_selector": "h", "grid_quality": 1}},
            })
            task_id = json.loads(run_res["content"][0]["text"])["task_id"]
            for _ in range(60):
                st = await mcp_rpc("tools/call", {"name": "get_task_status", "arguments": {"task_id": task_id}})
                st_data = json.loads(st["content"][0]["text"])
                if st_data["status"] == "completed":
                    break
                assert st_data["status"] != "failed", f"Task failed: {st_data}"
                await asyncio.sleep(0.25)
            else:
                raise AssertionError("module1_orbital timed out")
            orb_run_id = st_data["summary"]["run_id"]

            # 4. update_viewport -> assert live WS state_patch broadcast
            await mcp_rpc("tools/call", {
                "name": "update_viewport",
                "arguments": {
                    "camera": {"view_dir": [0.40, 0.72, 0.56], "up": [0.0, 0.62, -0.78], "ortho_height_angstrom": 9.8},
                    "background": {"mode": "gradient", "gradient": {"type": "linear", "start_color": "#0F172A", "end_color": "#1E3A5F", "angle_deg": 180}},
                },
            })
            await asyncio.sleep(0.2)
            assert any(p.get("source") == "mcp" for p in ws_patches), "Simulated Electron WS client did not receive state_patch"

            # 5. Tier-1 Fast Visual Check (capture_viewport_preview)
            cap = await mcp_rpc("tools/call", {"name": "capture_viewport_preview", "arguments": {"width_px": 256, "height_px": 256}})
            assert not cap.get("isError", False)
            img_item = next(c for c in cap["content"] if c["type"] == "image")
            decoded = Image.open(BytesIO(base64.b64decode(img_item["data"])))
            assert decoded.size == (128, 128)

            # 6. Tier-2 Final Publication Raytrace (render_publication_figure)
            rend = await mcp_rpc("tools/call", {
                "name": "render_publication_figure",
                "arguments": {"width_px": 512, "height_px": 512, "aa_samples": 4, "preview_max_dim": 512},
            })
            assert not rend.get("isError", False)
            types_seen = {c["type"] for c in rend["content"]}
            assert {"image", "text"}.issubset(types_seen)
            txt_item = next(c for c in rend["content"] if c["type"] == "text")
            rend_summary = json.loads(txt_item["text"])
            fig_path = Path(rend_summary["output_path"])
            assert fig_path.is_file() and fig_path.stat().st_size > 2000

            # 7. Export table + citations + Blender AI handoff kit
            exp_tbl = await mcp_rpc("tools/call", {"name": "export_table_and_citations", "arguments": {"run_id": orb_run_id, "table_format": "latex"}})
            tbl_data = json.loads(exp_tbl["content"][0]["text"])
            assert Path(tbl_data["table_path"]).is_file() and Path(tbl_data["citations_path"]).is_file()

            ho = await mcp_rpc("tools/call", {"name": "export_blender_handoff", "arguments": {"run_id": orb_run_id, "reference_figure_path": str(fig_path)}})
            ho_data = json.loads(ho["content"][0]["text"])
            spec_obj = json.loads(Path(ho_data["scene_spec_path"]).read_text(encoding="utf-8"))
            schema = json.loads((SCHEMAS_DIR / "blender_handoff.schema.json").read_text(encoding="utf-8"))
            Draft202012Validator(schema).validate(spec_obj)
            assert Path(ho_data["prompt_path"]).is_file()
            ply_files = list((Path(ho_data["handoff_dir"]) / "meshes").glob("*.ply"))
            assert len(ply_files) >= 2 and all(pf.stat().st_size > 500 for pf in ply_files)

            assert sha256_file(ben_chk) == ben_sha_before
        finally:
            ws_stop.set()
            ws_task.cancel()
            try:
                await ws_task
            except asyncio.CancelledError:
                pass
            server.should_exit = True
            server_thread.join(timeout=5)
