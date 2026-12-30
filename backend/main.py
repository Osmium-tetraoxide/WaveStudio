"""WaveStudio FastAPI + WebSocket + FastMCP (Streamable HTTP) unified local sidecar."""

from __future__ import annotations

import argparse
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response

from backend import __version__
from backend.composer.exporters import export_citations_bib, export_table
from backend.composer.panel_composer import compose_figure_panels
from backend.composer.plot2d import render_plot2d_bytes
from backend.composer.reaction_profile import (
    build_irc_trajectory_payload,
    compose_reaction_profile,
    export_frame_xyz,
)
from backend.config import EngineConfig, check_path_warning, probe_engines
from backend.core.camera_sync import auto_frame_camera
from backend.core.lifecycle import attach_kill_on_close_job_object, start_parent_watchdog
from backend.core.runner import run_formchk
from backend.core.storage import cleanup_runs_dir, summarize_runs_dir
from backend.handoff.blender_kit import export_blender_handoff_kit
from backend.mcp_server import create_mcp_server
from backend.mesh.isosurface import extract_isosurface, pack_wsm1
from backend.models import (
    AnalysisTaskRequest,
    BatchTaskRequest,
    CameraPose,
    ConvertChkRequest,
    EspLayer,
    ExportBlenderHandoffRequest,
    ExportCitationsRequest,
    ExportIrcFrameRequest,
    ExportTableRequest,
    FmoGridRequest,
    InspectRequest,
    IrcTrajectoryRequest,
    MeshIsosurfaceRequest,
    PanelComposeRequest,
    PathCheckRequest,
    Plot2DRenderRequest,
    ProjectLoadRequest,
    ProjectSaveRequest,
    ReactionProfileRequest,
    RenderTaskRequest,
    RunRecord,
    StorageCleanupRequest,
)
from backend.services import AppRuntime
from backend.workflows.executor import allocate_run_dir
from backend.workflows.parsers import parse_orginfo_txt, parse_pdb_atoms_and_bonds
from backend.workflows.registry import get_workflow_def
import numpy as np

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "testserver"}
ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "app://.",
    "null",
]


def create_app(runtime: AppRuntime | None = None, *, skip_mcp_mount: bool = False) -> FastAPI:
    rt = runtime or AppRuntime()
    mcp_server = create_mcp_server(rt)
    mcp_app = None
    if not skip_mcp_mount:
        mcp_app = mcp_server.streamable_http_app(
            streamable_http_path="/mcp",
            stateless_http=False,
            host="127.0.0.1",
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if mcp_app is not None:
            async with mcp_server.session_manager.run():
                yield
        else:
            yield

    app = FastAPI(title="WaveStudio Backend", version=__version__, lifespan=lifespan)
    app.state.runtime = rt
    app.state.mcp_server = mcp_server

    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id"],
    )

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        host_header = request.headers.get("host", "").split(":")[0].lower()
        if host_header and host_header not in ALLOWED_HOSTS:
            return JSONResponse(
                status_code=400,
                content={"error": {"code": "INVALID_HOST", "message": f"Host not allowed: {host_header}", "details": {}}},
            )
        # Protect API and MCP endpoints with Bearer token (allow /api/v1/health without token? No: contract says all /api/v1/*)
        path = request.url.path
        if request.method != "OPTIONS" and (path.startswith("/api/v1/") or path.startswith("/mcp")):
            auth = request.headers.get("authorization", "")
            expected = f"Bearer {rt.token}"
            if auth != expected:
                return JSONResponse(
                    status_code=401,
                    content={"error": {"code": "UNAUTHORIZED", "message": "Missing or invalid Bearer token", "details": {}}},
                )
        return await call_next(request)

    def _err(status_code: int, code: str, message: str) -> HTTPException:
        return HTTPException(status_code=status_code, detail={"error": {"code": code, "message": message, "details": {}}})

    # --- Health & Config ---
    @app.get("/api/v1/health")
    def health(refresh: bool = Query(default=False), probe: bool = Query(default=False)) -> dict[str, Any]:
        if probe or refresh:
            return {"status": "ok", "version": __version__, **rt.get_probes(refresh=refresh)}
        cached = rt._cached_probes
        if cached is not None:
            return {"status": "ok", "version": __version__, **cached}
        return {"status": "ok", "version": __version__, "multiwfn_ok": Path(rt.config.multiwfn_exe).is_file() if rt.config.multiwfn_exe else False, "vmd_ok": Path(rt.config.vmd_exe).is_file() if rt.config.vmd_exe else False}

    @app.get("/api/v1/config")
    def get_config() -> dict[str, Any]:
        return rt.config.model_dump()

    @app.put("/api/v1/config")
    def put_config(cfg: EngineConfig) -> dict[str, Any]:
        updated = rt.update_config(cfg)
        return {"config": updated.model_dump(), "probes": rt.get_probes(refresh=False)}

    # --- Files ---
    @app.post("/api/v1/files/check-path")
    def check_path(req: PathCheckRequest) -> dict[str, Any]:
        p = Path(req.path)
        return {
            "path": req.path,
            "exists": p.is_file(),
            "ext": p.suffix.lower(),
            "size_bytes": p.stat().st_size if p.is_file() else 0,
            "non_ascii_warning": check_path_warning(req.path),
        }

    @app.post("/api/v1/files/convert-chk")
    def convert_chk(req: ConvertChkRequest) -> dict[str, Any]:
        _, run_dir = allocate_run_dir(rt.config, "convert_chk")
        out_fchk = run_dir / f"{Path(req.chk_path).stem}.fchk"
        try:
            return run_formchk(
                Path(req.chk_path),
                out_fchk,
                rt.config,
                save_copy_beside_source=req.save_copy_beside_source,
            )
        except Exception as exc:
            raise _err(400, "FORMCHK_FAILED", str(exc))

    @app.post("/api/v1/files/inspect")
    async def inspect_file(req: InspectRequest) -> dict[str, Any]:
        rec = rt.submit_analysis("inspect_wavefunction", req.file_path, {})
        done = await rt.tasks.wait_for(rec.task_id, timeout=180.0)
        if done.status != "completed":
            raise _err(500, "MULTIWFN_FAILED", done.error or done.status)
        return {**done.summary, "artifacts": done.artifacts, "non_ascii_warning": check_path_warning(req.file_path)}

    @app.get("/api/v1/files/geometry")
    def get_geometry(pdb_path: str = Query(..., min_length=1)) -> dict[str, Any]:
        p = Path(pdb_path)
        if not p.is_file():
            raise _err(404, "INVALID_INPUT", f"PDB file not found: {pdb_path}")
        topo = parse_pdb_atoms_and_bonds(p)
        coords = np.array([[a["x"], a["y"], a["z"]] for a in topo["atoms"]], dtype=np.float64) if topo["atoms"] else np.zeros((0, 3))
        auto_cam = auto_frame_camera(coords, aspect=1.0, margin_ratio=0.14)
        return {
            "atoms": topo["atoms"],
            "bonds": topo["bonds"],
            "auto_camera": auto_cam.model_dump(mode="json"),
        }

    @app.get("/api/v1/runs/{run_id}/table")
    def get_run_table(run_id: str) -> dict[str, Any]:
        run = rt.state.get_run(run_id)
        if run is None:
            raise _err(404, "TASK_NOT_FOUND", f"Run not found: {run_id}")
        if run_id in rt.state.latest_results_rows:
            rows = rt.state.latest_results_rows[run_id]
        elif "orbital_energies" in run.artifacts and Path(run.artifacts["orbital_energies"]).is_file():
            org = parse_orginfo_txt(Path(run.artifacts["orbital_energies"]))
            rows = org.get("orbitals", [])
        else:
            rows = [run.summary]
        columns = list(rows[0].keys()) if rows else []
        return {"run_id": run_id, "columns": columns, "rows": rows}

    @app.get("/api/v1/files/artifact")
    def get_artifact(path: str = Query(..., min_length=1)) -> FileResponse:
        target = Path(path).resolve()
        allowed_roots = [Path(rt.config.runs_dir).resolve()]
        for run in rt.state.project.runs:
            if run.output_dir:
                allowed_roots.append(Path(run.output_dir).resolve())
        if not any(target.is_relative_to(root) for root in allowed_roots):
            raise _err(403, "FORBIDDEN", "Artifact access is restricted to the isolated runs directory.")
        if not target.is_file():
            raise _err(404, "INVALID_INPUT", f"Artifact not found: {path}")
        media_map = {
            ".png": "image/png",
            ".tiff": "image/tiff",
            ".tif": "image/tiff",
            ".svg": "image/svg+xml",
            ".pdf": "application/pdf",
            ".bib": "text/plain; charset=utf-8",
            ".tex": "text/plain; charset=utf-8",
            ".csv": "text/csv; charset=utf-8",
        }
        ext = target.suffix.lower()
        if ext not in media_map:
            raise _err(403, "FORBIDDEN", f"Artifact extension not allowed: {ext}")
        return FileResponse(path=str(target), media_type=media_map[ext])

    # --- Tasks ---
    @app.post("/api/v1/tasks/analysis", status_code=202)
    async def create_analysis_task(req: AnalysisTaskRequest) -> dict[str, Any]:
        rec = rt.submit_analysis(req.workflow_id, req.input_file, req.params)
        return {"task_id": rec.task_id, "status": rec.status, "workflow_id": req.workflow_id}

    @app.post("/api/v1/tasks/render", status_code=202)
    async def create_render_task(req: RenderTaskRequest) -> dict[str, Any]:
        rec = rt.submit_render(
            scene=req.scene,
            camera=req.camera,
            background=req.background,
            colorbar=req.colorbar,
            render_settings=req.render_settings,
            molecule_pdb=req.molecule_pdb,
            output_path=req.output_path,
        )
        return {"task_id": rec.task_id, "status": rec.status}

    @app.post("/api/v1/tasks/batch", status_code=202)
    async def create_batch_task(req: BatchTaskRequest) -> dict[str, Any]:
        rec = rt.submit_batch_series(
            input_files=req.input_files,
            workflow_id=req.workflow_id,
            params=req.params,
            template_lock=req.template_lock,
            auto_render=req.auto_render,
            camera=req.camera,
            background=req.background,
            colorbar=req.colorbar,
            render_settings=req.render_settings,
            output_dir=req.output_dir,
        )
        return {"task_id": rec.task_id, "status": rec.status, "count": len(req.input_files)}

    @app.post("/api/v1/tasks/fmo-grid", status_code=202)
    async def create_fmo_grid_task(req: FmoGridRequest) -> dict[str, Any]:
        rec = rt.submit_fmo_grid(
            input_file=req.input_file,
            selectors=req.selectors,
            grid_quality=req.grid_quality,
            isovalue=req.isovalue,
            positive_color=req.positive_color,
            negative_color=req.negative_color,
            opacity=req.opacity,
            material=req.material,
            layout=req.layout,
            camera=req.camera,
            background=req.background,
            render_settings=req.render_settings,
            scene=req.scene,
            output_path=req.output_path,
        )
        return {"task_id": rec.task_id, "status": rec.status, "workflow_id": "module1_fmo_grid"}

    @app.get("/api/v1/tasks")
    def list_tasks() -> list[dict[str, Any]]:
        return rt.tasks.list_all()

    @app.get("/api/v1/tasks/{task_id}")
    def get_task(task_id: str) -> dict[str, Any]:
        rec = rt.tasks.get(task_id)
        if rec is None:
            raise _err(404, "TASK_NOT_FOUND", f"Task not found: {task_id}")
        return rec.to_public_dict()

    @app.delete("/api/v1/tasks/{task_id}")
    def cancel_task(task_id: str) -> dict[str, Any]:
        ok = rt.tasks.cancel(task_id)
        if not ok:
            raise _err(404, "TASK_NOT_FOUND", f"Task not found: {task_id}")
        return {"task_id": task_id, "cancelled": True}

    # --- Binary Mesh (WSM1) ---
    @app.post("/api/v1/mesh/isosurface")
    def mesh_isosurface(req: MeshIsosurfaceRequest) -> Response:
        try:
            mesh = extract_isosurface(
                req.cube_path,
                req.isovalue,
                scalar_cube_path=req.scalar_cube_path,
                downsample=req.downsample,
            )
            return Response(content=pack_wsm1(mesh), media_type="application/octet-stream")
        except Exception as exc:
            raise _err(400, "INVALID_INPUT", str(exc))

    # --- 2D Plot (Matplotlib Single Source of Truth) ---
    @app.post("/api/v1/plot2d/render")
    def plot2d_render(req: Plot2DRenderRequest) -> Response:
        mime = {"svg": "image/svg+xml", "pdf": "application/pdf", "png": "image/png"}[req.format]
        try:
            data = render_plot2d_bytes(
                req.curve_path,
                req.plot_2d,
                line_path=req.line_path,
                title=req.title,
                homo_energy=req.homo_energy,
                fmt=req.format,
            )
            return Response(content=data, media_type=mime)
        except Exception as exc:
            raise _err(400, "INVALID_INPUT", str(exc))

    # --- Reaction Path & IRC Energy Profile (Pure Python / Optional VMD Raytrace) ---
    @app.post("/api/v1/reaction-profile/render")
    def reaction_profile_render(req: ReactionProfileRequest) -> dict[str, Any]:
        run_id, run_dir = allocate_run_dir(rt.config, "module7_reaction_profile")
        try:
            result = compose_reaction_profile(req, run_dir, cfg=rt.config)
        except Exception as exc:
            raise _err(400, "INVALID_INPUT", str(exc))
        result["run_id"] = run_id
        rt.state.latest_results_rows[run_id] = result["rows"]
        citations_used = ["vmd_1996", "tachyon_1998"] if result.get("renderer_used") == "vmd_raytrace" else []
        rt.state.add_run(
            RunRecord(
                run_id=run_id,
                workflow_id="module7_reaction_profile",
                output_dir=str(run_dir),
                status="completed",
                artifacts=result["artifacts"],
                summary={
                    "steps": len(req.steps) or sum(len(pw.steps) for pw in req.pathways),
                    "pathways": len(req.pathways) or 1,
                    "warnings": len(result["warnings"]),
                    "renderer_used": result.get("renderer_used", "python_fast"),
                },
                citations_used=citations_used,
            )
        )
        return result

    # --- IRC 3D Trajectory Animation & Frame XYZ Export (B1) ---
    @app.post("/api/v1/reaction-profile/irc-trajectory")
    def reaction_profile_irc_trajectory(req: IrcTrajectoryRequest) -> dict[str, Any]:
        try:
            return build_irc_trajectory_payload(
                req.irc_file,
                irc_reverse_file=req.irc_reverse_file,
                reactant_file=req.reactant_file,
                product_file=req.product_file,
            )
        except Exception as exc:
            raise _err(400, "INVALID_INPUT", str(exc))

    @app.post("/api/v1/reaction-profile/export-frame-xyz")
    def reaction_profile_export_frame_xyz(req: ExportIrcFrameRequest) -> dict[str, Any]:
        try:
            out_path = Path(req.output_path) if req.output_path else (Path(rt.config.runs_dir) / "irc_frame.xyz")
            saved = export_frame_xyz(req.elements, req.coords, out_path, comment=req.comment)
            return {"output_path": str(saved)}
        except Exception as exc:
            raise _err(400, "INVALID_INPUT", str(exc))

    # --- 2D Snapshot PNG & Multi-Panel Composer (B2) ---
    @app.post("/api/v1/plot2d/snapshot-png")
    def plot2d_snapshot_png(req: Plot2DRenderRequest) -> dict[str, Any]:
        run_id, run_dir = allocate_run_dir(rt.config, "plot2d_snapshot")
        try:
            data = render_plot2d_bytes(
                req.curve_path,
                req.plot_2d,
                line_path=req.line_path,
                title=req.title,
                homo_energy=req.homo_energy,
                fmt="png",
            )
            out_path = run_dir / "plot2d_panel.png"
            out_path.write_bytes(data)
        except Exception as exc:
            raise _err(400, "INVALID_INPUT", str(exc))
        rt.state.add_run(
            RunRecord(
                run_id=run_id,
                workflow_id="plot2d_snapshot",
                output_dir=str(run_dir),
                status="completed",
                artifacts={"png": str(out_path)},
                summary={"kind": req.plot_2d.kind},
                citations_used=[],
            )
        )
        return {"run_id": run_id, "png_path": str(out_path)}

    @app.post("/api/v1/composer/panels")
    def composer_panels(req: PanelComposeRequest) -> dict[str, Any]:
        run_id, run_dir = allocate_run_dir(rt.config, "panel_composer")
        try:
            result = compose_figure_panels(req, run_dir)
        except Exception as exc:
            raise _err(400, "INVALID_INPUT", str(exc))
        result["run_id"] = run_id
        rt.state.add_run(
            RunRecord(
                run_id=run_id,
                workflow_id="panel_composer",
                output_dir=str(run_dir),
                status="completed",
                artifacts=result["artifacts"],
                summary={"rows": result["rows"], "cols": result["cols"], "count": result["count"]},
                citations_used=[],
            )
        )
        return result

    # --- Isolated runs/ Storage Management (C1) ---
    @app.get("/api/v1/storage/runs-summary")
    def storage_runs_summary() -> dict[str, Any]:
        return summarize_runs_dir(Path(rt.config.runs_dir))

    @app.post("/api/v1/storage/cleanup")
    def storage_cleanup(req: StorageCleanupRequest) -> dict[str, Any]:
        return cleanup_runs_dir(
            Path(rt.config.runs_dir),
            older_than_days=req.older_than_days,
            clean_cubes_only=req.clean_cubes_only,
        )

    # --- Exports ---
    @app.post("/api/v1/export/table")
    def api_export_table(req: ExportTableRequest) -> dict[str, Any]:
        ext = "tex" if req.format == "latex" else req.format
        out_path = Path(req.output_path) if req.output_path else (Path(rt.config.runs_dir) / f"results.{ext}")
        path, preview = export_table(req.rows, out_path, fmt=req.format, columns=req.columns, caption=req.caption)
        return {"output_path": str(path), "content_preview": preview}

    @app.post("/api/v1/export/citations")
    def api_export_citations(req: ExportCitationsRequest) -> dict[str, Any]:
        out_path = Path(req.output_path) if req.output_path else (Path(rt.config.runs_dir) / "citations.bib")
        path, bib = export_citations_bib(req.citation_keys, out_path)
        return {"output_path": str(path), "bibtex": bib}

    @app.post("/api/v1/export/blender-handoff")
    def api_export_blender_handoff(req: ExportBlenderHandoffRequest) -> dict[str, Any]:
        run = rt.state.get_run(req.run_id)
        if run is None:
            raise _err(404, "TASK_NOT_FOUND", f"Run not found: {req.run_id}")
        pdb_str = run.artifacts.get("geometry_pdb") or rt.state.active_pdb_path
        if not pdb_str or not Path(pdb_str).is_file():
            raise _err(400, "INVALID_INPUT", "No geometry PDB available for Blender handoff.")
        cam = req.camera or CameraPose.model_validate(
            {k: v for k, v in rt.state.project.camera.model_dump().items() if k != "bookmarks"}
        )
        bg = req.background or rt.state.project.background
        formula = (rt.state.project.source.molecule_summary.formula if rt.state.project.source.molecule_summary else None) or "Molecule"
        module = "module_2" if any(isinstance(l, EspLayer) and l.visible for l in rt.state.project.scene.layers) else "module_1"
        out_root = Path(req.output_dir) if req.output_dir else Path(run.output_dir)
        return export_blender_handoff_kit(
            output_root=out_root,
            molecule_pdb=Path(pdb_str),
            molecule_formula=formula,
            reference_figure_path=Path(req.reference_figure_path),
            scene=rt.state.project.scene,
            camera=cam,
            background=bg,
            module=module,
        )

    # --- Projects (.mwproj) ---
    @app.get("/api/v1/projects/state")
    def project_state() -> dict[str, Any]:
        return rt.state.snapshot_dict()

    @app.post("/api/v1/projects/save")
    def project_save(req: ProjectSaveRequest) -> dict[str, Any]:
        saved = rt.state.save_mwproj(Path(req.path), req.project)
        return {"path": str(saved), "saved": True}

    @app.post("/api/v1/projects/load")
    def project_load(req: ProjectLoadRequest) -> dict[str, Any]:
        proj, missing, warning = rt.state.load_mwproj(Path(req.path))
        return {
            "project": proj.model_dump(mode="json"),
            "missing_files": missing,
            "non_ascii_warning": warning,
        }

    # --- WebSocket bidirectional hub ---
    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        tok = ws.query_params.get("token", "")
        if not tok:
            auth = ws.headers.get("authorization", "")
            tok = auth.removeprefix("Bearer ").strip()
        if tok != rt.token:
            await ws.close(code=4401, reason="Unauthorized")
            return

        await rt.ws_hub.connect(ws)
        try:
            while True:
                raw = await ws.receive_text()
                msg = json.loads(raw)
                mtype = msg.get("type")
                payload = msg.get("payload") or {}
                if mtype == "workspace.camera_changed" and "camera" in payload:
                    merged = {**rt.state.project.camera.model_dump(), **payload["camera"]}
                    rt.state.project.camera = rt.state.project.camera.model_validate(merged)
                elif mtype == "viewport.capture_response" and "request_id" in payload:
                    rt.state.resolve_capture_future(payload["request_id"], payload)
        except WebSocketDisconnect:
            pass
        finally:
            await rt.ws_hub.disconnect(ws)

    # Mount FastMCP Streamable HTTP sub-app at root (serves /mcp)
    if mcp_app is not None:
        app.mount("/", mcp_app)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="WaveStudio Local Backend Sidecar")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("WAVESTUDIO_PORT", "18765")))
    parser.add_argument("--parent-pid", type=int, default=0, help="Electron parent PID for auto-exit watchdog")
    args = parser.parse_args()

    attach_kill_on_close_job_object()
    if args.parent_pid > 0:
        start_parent_watchdog(args.parent_pid)

    app = create_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
