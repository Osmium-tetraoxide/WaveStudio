"""WaveStudio FastMCP server (mcp 2.4.1 MCPServer) exposing 1 Resource + 10 Tools.

Supports both in-process Streamable HTTP mounting inside FastAPI (`127.0.0.1:<port>/mcp`)
and standalone `--stdio` headless batch mode.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
from io import BytesIO
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.types import ImageContent, TextContent
from PIL import Image

from backend.composer.exporters import export_citations_bib, export_table
from backend.composer.plot2d import render_plot2d_bytes
from backend.core.runner import run_formchk
from backend.handoff.blender_kit import export_blender_handoff_kit
from backend.models import BackgroundSpec, CameraPose, EspLayer, Plot2DSettings
from backend.services import AppRuntime
from backend.workflows.executor import allocate_run_dir
from backend.workflows.registry import get_workflow_def


def _make_preview_png_b64(img_path: Path, max_dim: int = 1024) -> str:
    img = Image.open(img_path)
    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def create_mcp_server(runtime: AppRuntime) -> MCPServer:
    mcp = MCPServer(
        name="WaveStudio",
        instructions=(
            "WaveStudio controls a local Windows quantum-chemical visualization & rendering workstation. "
            "Always use capture_viewport_preview for fast visual iteration (<100ms) BEFORE calling "
            "render_publication_figure for the final TachyonInternal raytrace."
        ),
    )

    # --- Resource ---
    @mcp.resource(
        "wavestudio://workspace/active",
        mime_type="application/json",
        description="Compact snapshot of active molecule, camera pose, visible layers, background, colorbar, and recent runs.",
    )
    def active_workspace_resource() -> str:
        return json.dumps(runtime.state.active_mcp_summary(), indent=2, ensure_ascii=False)

    # --- 10 Tools ---
    @mcp.tool(description="Inspect wavefunction metadata (formula, charge, multiplicity, HOMO/LUMO, energy). Auto-converts .chk.")
    async def inspect_wavefunction(file_path: str) -> dict[str, Any]:
        rec = runtime.submit_analysis("inspect_wavefunction", file_path, {})
        done = await runtime.tasks.wait_for(rec.task_id, timeout=180.0)
        if done.status != "completed":
            raise RuntimeError(done.error or f"inspect_wavefunction failed: {done.status}")
        return done.summary

    @mcp.tool(description="Silently convert Gaussian .chk to .fchk using strict 2-arg Windows formchk (x64 -> x86 fallback).")
    async def convert_chk_to_fchk(chk_path: str, save_copy_beside_source: bool = False) -> dict[str, Any]:
        _, run_dir = allocate_run_dir(runtime.config, "convert_chk")
        out_fchk = run_dir / f"{Path(chk_path).stem}.fchk"
        return await asyncio.to_thread(
            run_formchk,
            Path(chk_path),
            out_fchk,
            runtime.config,
            save_copy_beside_source=save_copy_beside_source,
        )

    @mcp.tool(description="Queue an asynchronous Multiwfn/cubegen analysis task and return task_id immediately.")
    async def run_analysis(workflow_id: str, input_file: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        rec = runtime.submit_analysis(workflow_id, input_file, params or {})
        return {"task_id": rec.task_id, "status": rec.status, "workflow_id": workflow_id}

    @mcp.tool(description="Poll concise structured status/summary/artifacts for a queued or running task.")
    async def get_task_status(task_id: str) -> dict[str, Any]:
        rec = runtime.tasks.get(task_id)
        if rec is None:
            return {"task_id": task_id, "status": "not_found", "error": "Unknown task_id"}
        d = rec.to_public_dict()
        # Strip bulky rows table to protect LLM context window
        summary = dict(d.get("summary") or {})
        if "extrema_rows" in summary:
            summary["extrema_rows_count"] = len(summary.pop("extrema_rows"))
        d["summary"] = summary
        return d

    @mcp.tool(description="Update camera pose, layer style, background, colorbar, or hidden atoms and broadcast live via WebSocket.")
    async def update_viewport(
        camera: dict[str, Any] | None = None,
        layer_patch: dict[str, Any] | None = None,
        background: dict[str, Any] | None = None,
        colorbar: dict[str, Any] | None = None,
        hidden_atom_indices: list[int] | None = None,
    ) -> dict[str, Any]:
        patch: dict[str, Any] = {}
        if camera is not None:
            merged_cam = {**runtime.state.project.camera.model_dump(), **camera}
            runtime.state.project.camera = runtime.state.project.camera.model_validate(merged_cam)
            patch["camera"] = runtime.state.project.camera.model_dump(mode="json")
        if background is not None:
            runtime.state.project.background = BackgroundSpec.model_validate(background)
            patch["background"] = runtime.state.project.background.model_dump(mode="json")
        if colorbar is not None:
            merged_cb = {**runtime.state.project.colorbar.model_dump(), **colorbar}
            runtime.state.project.colorbar = runtime.state.project.colorbar.model_validate(merged_cb)
            patch["colorbar"] = runtime.state.project.colorbar.model_dump(mode="json")
        if hidden_atom_indices is not None:
            runtime.state.project.scene.hidden_atom_indices = sorted(set(hidden_atom_indices))
            patch["hidden_atom_indices"] = runtime.state.project.scene.hidden_atom_indices
        if layer_patch is not None:
            layer_id = layer_patch.get("id")
            updated_layers = []
            for layer in runtime.state.project.scene.layers:
                if layer_id is None or layer.id == layer_id:
                    merged_l = {**layer.model_dump(), **{k: v for k, v in layer_patch.items() if k != "id"}}
                    layer = type(layer).model_validate(merged_l)
                updated_layers.append(layer)
            runtime.state.project.scene.layers = updated_layers
            patch["layers"] = [l.model_dump(mode="json") for l in updated_layers]

        await runtime.ws_hub.broadcast("workspace.state_patch", {"source": "mcp", "patch": patch})
        return {"applied": True, "active_state": runtime.state.active_mcp_summary()}

    @mcp.tool(description="Fast (<100ms) Three.js viewport snapshot via WebSocket for AI framing/occlusion checks.")
    async def capture_viewport_preview(width_px: int = 800, height_px: int = 800) -> ImageContent:
        if runtime.ws_hub.client_count == 0:
            raise RuntimeError("No active Electron viewport client connected to WebSocket /ws.")
        req_id, fut = runtime.state.create_capture_future()
        try:
            await runtime.ws_hub.broadcast(
                "viewport.capture_request",
                {"request_id": req_id, "width_px": width_px, "height_px": height_px, "format": "png"},
            )
            resp = await asyncio.wait_for(fut, timeout=10.0)
        finally:
            runtime.state.drop_capture_future(req_id)

        if not resp.get("ok"):
            raise RuntimeError(resp.get("error") or "Viewport capture failed")
        return ImageContent(type="image", data=resp["data_base64"], mime_type=resp.get("mime_type", "image/png"))

    @mcp.tool(description="Final publication raytrace via VMD 2.0 TachyonInternal + Difference Matting + Colorbar + custom background.")
    async def render_publication_figure(
        output_path: str | None = None,
        width_px: int | None = None,
        height_px: int | None = None,
        aa_samples: int | None = None,
        preview_max_dim: int = 1024,
    ) -> list[ImageContent | TextContent]:
        rs = runtime.state.project.render_settings.model_copy()
        if width_px is not None:
            rs.width_px = width_px
        if height_px is not None:
            rs.height_px = height_px
        if aa_samples is not None:
            rs.aa_samples = aa_samples

        rec = runtime.submit_render(render_settings=rs, output_path=output_path)
        done = await runtime.tasks.wait_for(rec.task_id, timeout=300.0)
        if done.status != "completed":
            raise RuntimeError(done.error or f"Render failed: {done.status}")

        fig_path = Path(done.artifacts["figure"])
        b64 = _make_preview_png_b64(fig_path, max_dim=preview_max_dim)
        return [
            ImageContent(type="image", data=b64, mime_type="image/png"),
            TextContent(type="text", text=json.dumps(done.summary, ensure_ascii=False)),
        ]

    @mcp.tool(description="Render a publication-grade 2D spectrum/DOS figure (SVG/PDF/PNG) from a completed Module 6 run.")
    async def render_2d_spectrum(
        run_id: str,
        plot_2d: dict[str, Any] | None = None,
        format: str = "svg",
    ) -> dict[str, Any]:
        run = runtime.state.get_run(run_id)
        if run is None or "curve_txt" not in run.artifacts:
            raise ValueError(f"Run '{run_id}' not found or has no 2D curve_txt artifact.")
        cfg2d = Plot2DSettings.model_validate(plot_2d) if plot_2d else (runtime.state.project.plot_2d or Plot2DSettings())
        img_bytes = render_plot2d_bytes(
            run.artifacts["curve_txt"],
            cfg2d,
            line_path=run.artifacts.get("line_txt"),
            homo_energy=run.summary.get("homo_energy_au"),
            fmt=format,
        )
        out_path = Path(run.output_dir) / f"spectrum_{cfg2d.journal_preset}.{format}"
        out_path.write_bytes(img_bytes)
        return {"output_path": str(out_path), "format": format, "size_bytes": len(img_bytes)}

    @mcp.tool(description="Export structured LaTeX/CSV/XLSX results table and deduplicated citations.bib for a run.")
    async def export_table_and_citations(run_id: str, table_format: str = "latex") -> dict[str, Any]:
        run = runtime.state.get_run(run_id)
        if run is None:
            raise ValueError(f"Unknown run_id: {run_id}")
        out_dir = Path(run.output_dir)
        ext = "tex" if table_format == "latex" else table_format
        rows = runtime.state.latest_results_rows.get(run_id) or [run.summary]
        table_path, preview = export_table(rows, out_dir / f"results.{ext}", fmt=table_format)

        wf_cites = list(get_workflow_def(run.workflow_id).get("citations", []))
        bib_path, _ = export_citations_bib(wf_cites, out_dir / "citations.bib")
        return {
            "table_path": str(table_path),
            "citations_path": str(bib_path),
            "latex_preview": preview if table_format == "latex" else None,
        }

    @mcp.tool(description="Export a self-contained Blender AI aesthetic refinement handoff kit + BLENDER_AGENT_PROMPT.md.")
    async def export_blender_handoff(run_id: str, reference_figure_path: str) -> dict[str, Any]:
        run = runtime.state.get_run(run_id)
        if run is None:
            raise ValueError(f"Unknown run_id: {run_id}")
        pdb_str = run.artifacts.get("geometry_pdb") or runtime.state.active_pdb_path
        if not pdb_str or not Path(pdb_str).is_file():
            raise RuntimeError("No geometry PDB available for Blender handoff export.")
        cam = CameraPose.model_validate(
            {k: v for k, v in runtime.state.project.camera.model_dump().items() if k != "bookmarks"}
        )
        formula = (runtime.state.project.source.molecule_summary.formula if runtime.state.project.source.molecule_summary else None) or "Molecule"
        module = "module_2" if any(isinstance(l, EspLayer) and l.visible for l in runtime.state.project.scene.layers) else "module_1"
        return export_blender_handoff_kit(
            output_root=Path(run.output_dir),
            molecule_pdb=Path(pdb_str),
            molecule_formula=formula,
            reference_figure_path=Path(reference_figure_path),
            scene=runtime.state.project.scene,
            camera=cam,
            background=runtime.state.project.background,
            module=module,
        )

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="WaveStudio MCP Server (stdio mode)")
    parser.add_argument("--stdio", action="store_true", help="Run MCP server over stdio transport")
    args = parser.parse_args()
    runtime = AppRuntime()
    mcp = create_mcp_server(runtime)
    if args.stdio:
        mcp.run(transport="stdio")
    else:
        mcp.run(transport="streamable-http", host="127.0.0.1", port=18766)


if __name__ == "__main__":
    main()
