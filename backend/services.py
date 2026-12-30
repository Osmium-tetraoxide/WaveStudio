"""Shared backend runtime container linking config, WorkspaceState, TaskManager, and WS hub."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
from pathlib import Path
from typing import Any

from backend.composer.background import build_background, is_dark_background
from backend.composer.colorbar import compose_publication_image
from backend.config import EngineConfig, load_config, probe_engines, save_config
from backend.core.state import WorkspaceState
from backend.core.tasks import TaskManager, TaskRecord
from backend.models import (
    BackgroundSpec,
    BcpOverlayLayer,
    BcpPoint,
    CameraPose,
    ColorbarSpec,
    DualCubeLayer,
    EspLayer,
    MoleculeSummary,
    OrbitalLayer,
    RenderSettings,
    RunRecord,
    SceneSpec,
    utc_now_iso,
)
from backend.renderers.vmd_tachyon import render_vmd_foreground_rgba
from backend.workflows.executor import allocate_run_dir, execute_workflow


class WebSocketHub:
    def __init__(self) -> None:
        self._connections: set[Any] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: Any) -> None:
        await ws.accept()
        async with self._lock:
            self._connections.add(ws)

    async def disconnect(self, ws: Any) -> None:
        async with self._lock:
            self._connections.discard(ws)

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        msg = json.dumps({"type": event_type, "ts": utc_now_iso(), "payload": payload}, ensure_ascii=False)
        async with self._lock:
            targets = list(self._connections)
        dead: list[Any] = []
        for ws in targets:
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._connections.discard(ws)

    @property
    def client_count(self) -> int:
        return len(self._connections)


class AppRuntime:
    def __init__(self, config: EngineConfig | None = None, token: str | None = None) -> None:
        self.config: EngineConfig = (config or load_config()).resolve_g16_utilities()
        self.token: str = token or os.environ.get("WAVESTUDIO_TOKEN") or secrets.token_urlsafe(32)
        self.state = WorkspaceState()
        self.ws_hub = WebSocketHub()
        self.tasks = TaskManager(broadcaster=self.ws_hub.broadcast)
        self._cached_probes: dict[str, Any] | None = None

    def get_probes(self, *, refresh: bool = False) -> dict[str, Any]:
        if refresh or self._cached_probes is None:
            self._cached_probes = probe_engines(self.config)
        return self._cached_probes

    def update_config(self, cfg: EngineConfig) -> EngineConfig:
        resolved = cfg.resolve_g16_utilities()
        if resolved.runs_dir:
            Path(resolved.runs_dir).mkdir(parents=True, exist_ok=True)
        save_config(resolved)
        self.config = resolved
        self._cached_probes = probe_engines(resolved)
        return resolved

    def _on_analysis_complete(self, rec: TaskRecord) -> None:
        s = rec.summary
        a = rec.artifacts
        run_rec = RunRecord(
            run_id=s.get("run_id", rec.task_id),
            workflow_id=rec.workflow_id,
            output_dir=s.get("output_dir", ""),
            status="completed",
            created_at=rec.created_at,
            elapsed_sec=rec.elapsed_sec,
            artifacts=a,
            summary={k: v for k, v in s.items() if k not in {"extrema_rows", "table_rows"}},
            citations_used=[],
        )
        self.state.add_run(run_rec)
        if "table_rows" in s and isinstance(s["table_rows"], list):
            self.state.latest_results_rows[run_rec.run_id] = s["table_rows"]

        if "geometry_pdb" in a:
            self.state.active_pdb_path = a["geometry_pdb"]
        if "converted_fchk" in a:
            self.state.project.source.converted_fchk = a["converted_fchk"]

        if rec.workflow_id == "inspect_wavefunction":
            self.state.project.source.molecule_summary = MoleculeSummary(
                formula=s.get("formula"),
                atom_count=s.get("atom_count"),
                charge=s.get("charge"),
                multiplicity=s.get("multiplicity"),
                basis_functions=s.get("basis_functions"),
                total_energy_au=s.get("total_energy_au"),
                point_group=s.get("point_group"),
                homo_index=s.get("homo_index"),
                homo_energy_au=s.get("homo_energy_au"),
                lumo_index=s.get("lumo_index"),
                lumo_energy_au=s.get("lumo_energy_au"),
                gap_ev=s.get("gap_ev"),
            )
        elif rec.workflow_id == "module1_orbital" and "orbital_cube" in a:
            self.state.project.scene.layers = [
                OrbitalLayer(
                    id=f"layer_{run_rec.run_id[-6:]}",
                    name=f"MO ({s.get('orbital_selector', 'h')})",
                    visible=True,
                    orbital_selector=str(s.get("orbital_selector", "h")),
                    orbital_index=s.get("homo_index") if s.get("orbital_selector") == "h" else None,
                    cube_file=a["orbital_cube"],
                    isovalue=float(s.get("isovalue", 0.04)),
                )
            ]
        elif rec.workflow_id == "module2_esp" and "density_cube" in a and "esp_cube" in a:
            if "extrema_rows" in s:
                self.state.latest_results_rows[run_rec.run_id] = s["extrema_rows"]
            rng_raw = s.get("suggested_color_range") or (-18.83, 18.83)
            rng = (float(rng_raw[0]), float(rng_raw[1]))
            sym_lock = bool(s.get("suggested_symmetric_lock", True))
            self.state.project.scene.layers = [
                EspLayer(
                    id=f"esp_{run_rec.run_id[-6:]}",
                    name="ESP Surface",
                    visible=True,
                    density_cube=a["density_cube"],
                    esp_cube=a["esp_cube"],
                    extrema_pdb=a.get("extrema_pdb"),
                    density_isovalue=0.001,
                    colormap="RWB",
                    color_range=rng,
                    unit="kcal/mol",
                    symmetric_lock=sym_lock,
                    opacity=0.68,
                    material="glossy",
                    show_extrema=True,
                )
            ]
            self.state.project.colorbar.enabled = True
        elif rec.workflow_id == "module3_igmh_nci" and "isosurface_cube" in a and "sign_lambda2_rho_cube" in a:
            self.state.project.scene.layers = [
                EspLayer(
                    id=f"nci_{run_rec.run_id[-6:]}",
                    name="IGMH" if s.get("mode") == "igmh" else "NCI-RDG",
                    visible=True,
                    density_cube=a["isosurface_cube"],
                    esp_cube=a["sign_lambda2_rho_cube"],
                    density_isovalue=float(s.get("isovalue", 0.5)),
                    colormap="BGR",
                    color_range=(-0.035, 0.020),
                    unit="a.u.",
                    symmetric_lock=False,
                    opacity=0.85,
                    material="glossy",
                    show_extrema=False,
                )
            ]
            self.state.project.colorbar.enabled = True
        elif rec.workflow_id == "module4_hole_electron" and "hole_cube" in a and "electron_cube" in a:
            self.state.project.scene.layers = [
                DualCubeLayer(
                    id=f"he_{run_rec.run_id[-6:]}",
                    name=f"Hole-Electron (S{s.get('state_index', 1)})",
                    visible=True,
                    cube_a=a["hole_cube"],
                    cube_b=a["electron_cube"],
                    label_a="Hole",
                    label_b="Electron",
                    isovalue=float(s.get("isovalue", 0.002)),
                )
            ]
        elif rec.workflow_id == "module5_qtaim_charges" and s.get("submode") == "nado" and "orbital_cube" in a:
            self.state.project.scene.layers = [
                OrbitalLayer(
                    id=f"nado_{run_rec.run_id[-6:]}",
                    name=f"NAdO #{s.get('nado_index', 1)} ({s.get('atom_pair', '')})",
                    visible=True,
                    orbital_selector=str(s.get("nado_index", 1)),
                    orbital_index=int(s.get("nado_index", 1)),
                    cube_file=a["orbital_cube"],
                    isovalue=float(s.get("isovalue", 0.04)),
                )
            ]
        elif rec.workflow_id == "module5_qtaim_charges" and s.get("submode") == "qtaim" and "cps_pdb" in a:
            pts = [
                BcpPoint(
                    cp_index=int(r["cp_index"]),
                    cp_type=str(r.get("cp_type", "(3,-1)")),
                    x=float(r["x"]),
                    y=float(r["y"]),
                    z=float(r["z"]),
                    rho_au=r.get("rho_au"),
                    ellipticity=r.get("ellipticity"),
                )
                for r in s.get("table_rows", [])
                if "cp_index" in r and "x" in r
            ]
            bond_paths = [
                [(float(p[0]), float(p[1]), float(p[2])) for p in path]
                for path in s.get("bond_paths", [])
                if isinstance(path, list) and len(path) >= 2
            ]
            bcp_n = int(s.get("bcp_count", len(pts)))
            rcp_n = int(s.get("rcp_count", 0))
            name = f"AIM ({bcp_n} BCP / {rcp_n} RCP)" if rcp_n > 0 else f"AIM Topology ({bcp_n} BCP)"
            self.state.project.scene.layers = [
                BcpOverlayLayer(
                    id=f"bcp_{run_rec.run_id[-6:]}",
                    name=name,
                    visible=True,
                    cps_pdb=a["cps_pdb"],
                    bcp_points=pts,
                    paths_pdb=a.get("paths_pdb"),
                    bond_paths=bond_paths,
                )
            ]
        elif rec.workflow_id == "module5_grid_diff" and "grid_cube" in a:
            self.state.project.scene.layers = [
                OrbitalLayer(
                    id=f"grid_{run_rec.run_id[-6:]}",
                    name=str(s.get("layer_title", "Grid")),
                    visible=True,
                    orbital_selector=str(s.get("func_code", "grid")),
                    cube_file=a["grid_cube"],
                    isovalue=float(s.get("isovalue", 0.05)),
                    dual_sign=bool(s.get("dual_sign", True)),
                )
            ]
        elif rec.workflow_id == "module5_cdft" and "cdft_cube" in a:
            self.state.project.scene.layers = [
                OrbitalLayer(
                    id=f"cdft_{run_rec.run_id[-6:]}",
                    name=str(s.get("layer_title", "CDFT")),
                    visible=True,
                    orbital_selector=str(s.get("cube_function", "dd")),
                    cube_file=a["cdft_cube"],
                    isovalue=float(s.get("isovalue", 0.005)),
                    dual_sign=bool(s.get("dual_sign", True)),
                )
            ]

    def submit_analysis(self, workflow_id: str, input_file: str, params: dict[str, Any]) -> TaskRecord:
        return self.tasks.submit(
            workflow_id,
            execute_workflow,
            workflow_id,
            input_file,
            params,
            self.config,
            on_complete=self._on_analysis_complete,
        )

    def render_figure_sync(
        self,
        *,
        scene: SceneSpec | None = None,
        camera: CameraPose | None = None,
        background: BackgroundSpec | None = None,
        colorbar: ColorbarSpec | None = None,
        render_settings: RenderSettings | None = None,
        molecule_pdb: str | None = None,
        output_path: str | None = None,
        progress_cb: Any = None,
        log_cb: Any = None,
        cancel_event: Any = None,
        register_pid: Any = None,
    ) -> dict[str, Any]:
        sc = scene or self.state.project.scene
        cam = camera or CameraPose.model_validate(
            {k: v for k, v in self.state.project.camera.model_dump().items() if k != "bookmarks"}
        )
        bg = background or self.state.project.background
        cb = colorbar or self.state.project.colorbar
        rs = render_settings or self.state.project.render_settings
        pdb = molecule_pdb or self.state.active_pdb_path

        run_id, run_dir = allocate_run_dir(self.config, "render")
        if progress_cb:
            progress_cb(20.0, "Running VMD 2.0 TachyonInternal dual render")

        dark_text = not (
            bg.mode in ("solid", "gradient") and is_dark_background(build_background(bg, (32, 32)))
        )
        fg_rgba, matte_stats = render_vmd_foreground_rgba(
            sc, cam, rs, run_dir, self.config,
            molecule_pdb=pdb,
            dark_text=dark_text,
            cancel_event=cancel_event,
            register_pid=register_pid,
        )

        # Pick colorbar range from first visible ESP layer if any
        esp_layer = next((l for l in sc.layers if l.visible and isinstance(l, EspLayer)), None)
        if progress_cb:
            progress_cb(80.0, "Compositing background and transparent colorbar")

        final_rgba = compose_publication_image(
            fg_rgba,
            bg,
            cb if esp_layer else None,
            colormap=esp_layer.colormap if esp_layer else "RWB",
            vmin=esp_layer.color_range[0] if esp_layer else -18.83,
            vmax=esp_layer.color_range[1] if esp_layer else 18.83,
            dpi=rs.dpi,
        )

        ext = ".tiff" if rs.output_format == "tiff" else ".png"
        out_file = Path(output_path) if output_path else (run_dir / f"figure{ext}")
        out_file.parent.mkdir(parents=True, exist_ok=True)
        if bg.mode == "transparent":
            final_rgba.save(out_file, dpi=(rs.dpi, rs.dpi))
        else:
            final_rgba.convert("RGB").save(out_file, dpi=(rs.dpi, rs.dpi))

        return {
            "summary": {
                "run_id": run_id,
                "output_path": str(out_file),
                "width_px": final_rgba.width,
                "height_px": final_rgba.height,
                "matte_stats": matte_stats,
            },
            "artifacts": {"figure": str(out_file)},
        }

    def submit_render(self, **kwargs: Any) -> TaskRecord:
        return self.tasks.submit("render_publication_figure", self.render_figure_sync, **kwargs)

    def render_fmo_grid_sync(
        self,
        *,
        input_file: str,
        selectors: list[str] | None = None,
        grid_quality: int = 2,
        isovalue: float = 0.04,
        positive_color: str = "#2473D9",
        negative_color: str = "#E66B1A",
        opacity: float = 0.82,
        material: str = "translucent",
        layout: str = "2x2",
        camera: CameraPose | None = None,
        background: BackgroundSpec | None = None,
        render_settings: RenderSettings | None = None,
        scene: SceneSpec | None = None,
        output_path: str | None = None,
        progress_cb: Any = None,
        log_cb: Any = None,
        cancel_event: Any = None,
        register_pid: Any = None,
    ) -> dict[str, Any]:
        import numpy as np
        from backend.composer.fmo_grid import compose_fmo_grid
        from backend.core.camera_sync import auto_frame_camera
        from backend.workflows.parsers import parse_orginfo_txt, parse_pdb_atoms_and_bonds

        sels = list(selectors or ["h-1", "h", "l", "l+1"])
        run_id, run_dir = allocate_run_dir(self.config, "module1_fmo_grid")
        if progress_cb:
            progress_cb(8.0, "Inspecting wavefunction & frontier MO energies")

        insp = execute_workflow(
            "inspect_wavefunction", input_file, {}, self.config,
            log_cb=log_cb, cancel_event=cancel_event, register_pid=register_pid,
        )
        eff_wf = insp["artifacts"].get("converted_fchk") or input_file
        pdb = insp["artifacts"].get("geometry_pdb")
        org_path = insp["artifacts"].get("orbital_energies")
        org = parse_orginfo_txt(Path(org_path)) if org_path and Path(org_path).is_file() else {"orbitals": []}
        orbitals = org.get("orbitals", [])
        homo_idx = org.get("homo_index") or insp["summary"].get("homo_index")
        lumo_idx = org.get("lumo_index") or insp["summary"].get("lumo_index")
        gap_ev = org.get("gap_ev")

        def _resolve_selector(sel: str) -> tuple[str, int | None, float | None]:
            raw = sel.strip().lower()
            idx: int | None = None
            label = sel.upper()
            if raw == "h" and homo_idx:
                idx, label = int(homo_idx), "HOMO"
            elif raw.startswith("h-") and homo_idx:
                off = int(raw[2:])
                idx, label = int(homo_idx) - off, f"HOMO-{off}"
            elif raw == "l" and lumo_idx:
                idx, label = int(lumo_idx), "LUMO"
            elif raw.startswith("l+") and lumo_idx:
                off = int(raw[2:])
                idx, label = int(lumo_idx) + off, f"LUMO+{off}"
            elif raw.isdigit():
                idx, label = int(raw), f"MO #{raw}"
            energy_ev: float | None = None
            if idx is not None and 1 <= idx <= len(orbitals):
                energy_ev = float(orbitals[idx - 1]["energy_ev"])
            elif idx is not None and idx < 1:
                return label, None, None
            return label, idx, energy_ev

        base_scene = scene or self.state.project.scene
        bg = background or self.state.project.background
        rs = render_settings or self.state.project.render_settings
        panel_rs = rs.model_copy(
            update={
                "width_px": min(rs.width_px, 900),
                "height_px": min(rs.height_px, 900),
                "autocrop": False,
            }
        )
        cam = camera or CameraPose.model_validate(
            {k: v for k, v in self.state.project.camera.model_dump().items() if k != "bookmarks"}
        )
        if camera is None and pdb and Path(pdb).is_file():
            topo = parse_pdb_atoms_and_bonds(Path(pdb))
            if topo["atoms"]:
                coords = np.array([[a["x"], a["y"], a["z"]] for a in topo["atoms"]], dtype=np.float64)
                cam = auto_frame_camera(coords, aspect=1.0, margin_ratio=rs.margin_ratio)

        dark_text = not (
            bg.mode in ("solid", "gradient") and is_dark_background(build_background(bg, (32, 32)))
        )

        panels: list[dict[str, Any]] = []
        panel_meta: list[dict[str, Any]] = []
        total = max(len(sels), 1)
        for i, sel in enumerate(sels):
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("Cancelled")
            label, orb_idx, energy_ev = _resolve_selector(sel)
            if orb_idx is None and sel.strip().lower().startswith(("h-", "l+")):
                continue
            if progress_cb:
                progress_cb(15.0 + (i / total) * 70.0, f"Computing & rendering {label} ({i + 1}/{total})")
            orb_res = execute_workflow(
                "module1_orbital",
                eff_wf,
                {"orbital_selector": sel, "grid_quality": int(grid_quality), "isovalue": float(isovalue)},
                self.config,
                log_cb=log_cb,
                cancel_event=cancel_event,
                register_pid=register_pid,
            )
            cube = orb_res["artifacts"]["orbital_cube"]
            panel_scene = SceneSpec(
                molecule_style=base_scene.molecule_style,
                atom_scale=base_scene.atom_scale,
                bond_radius=base_scene.bond_radius,
                hidden_atom_indices=list(base_scene.hidden_atom_indices),
                label_all_atoms=base_scene.label_all_atoms,
                labeled_atom_indices=list(base_scene.labeled_atom_indices),
                label_format=base_scene.label_format,
                label_hide_hydrogen=base_scene.label_hide_hydrogen,
                measurements=list(base_scene.measurements),
                layers=[
                    OrbitalLayer(
                        id=f"fmo_{i}",
                        name=label,
                        visible=True,
                        orbital_selector=sel,
                        orbital_index=orb_idx,
                        cube_file=cube,
                        isovalue=float(isovalue),
                        positive_color=positive_color,
                        negative_color=negative_color,
                        opacity=float(opacity),
                        material=material,  # type: ignore[arg-type]
                    )
                ],
            )
            panel_dir = run_dir / f"panel_{i}_{label.replace('+', 'p').replace('-', 'm')}"
            fg_rgba, _ = render_vmd_foreground_rgba(
                panel_scene,
                cam,
                panel_rs,
                panel_dir,
                self.config,
                molecule_pdb=pdb,
                dark_text=dark_text,
                cancel_event=cancel_event,
                register_pid=register_pid,
            )
            panels.append({"label": label, "energy_ev": energy_ev, "image": fg_rgba})
            panel_meta.append({"selector": sel, "label": label, "index": orb_idx, "energy_ev": energy_ev})

        if not panels:
            raise RuntimeError("No valid frontier orbitals could be rendered.")

        if progress_cb:
            progress_cb(90.0, "Compositing unified-scale FMO multi-panel figure")

        formula = insp["summary"].get("formula")
        title = f"{formula} — Frontier Molecular Orbitals" if formula else None
        composed = compose_fmo_grid(
            panels,
            bg,
            gap_ev=float(gap_ev) if isinstance(gap_ev, (int, float)) else None,
            layout="ladder" if layout == "ladder" else "2x2",
            dpi=rs.dpi,
            title=title,
        )
        ext = ".tiff" if rs.output_format == "tiff" else ".png"
        out_file = Path(output_path) if output_path else (run_dir / f"fmo_grid{ext}")
        out_file.parent.mkdir(parents=True, exist_ok=True)
        if bg.mode == "transparent":
            composed.save(out_file, dpi=(rs.dpi, rs.dpi))
        else:
            composed.convert("RGB").save(out_file, dpi=(rs.dpi, rs.dpi))

        summary = {
            "run_id": run_id,
            "output_dir": str(run_dir),
            "output_path": str(out_file),
            "gap_ev": gap_ev,
            "layout": layout,
            "width_px": composed.width,
            "height_px": composed.height,
            "panels": panel_meta,
        }
        artifacts = {"figure": str(out_file)}
        if pdb:
            artifacts["geometry_pdb"] = pdb
        self.state.add_run(
            RunRecord(
                run_id=run_id,
                workflow_id="module1_fmo_grid",
                output_dir=str(run_dir),
                status="completed",
                created_at=utc_now_iso(),
                artifacts=artifacts,
                summary=summary,
                citations_used=["multiwfn_2012", "multiwfn_2024", "vmd_1996", "tachyon_1998"],
            )
        )
        return {"summary": summary, "artifacts": artifacts}

    def submit_fmo_grid(self, **kwargs: Any) -> TaskRecord:
        return self.tasks.submit("module1_fmo_grid", self.render_fmo_grid_sync, **kwargs)

    def submit_batch_series(
        self,
        *,
        input_files: list[str],
        workflow_id: str,
        params: dict[str, Any],
        template_lock: Any = None,
        auto_render: bool = True,
        camera: CameraPose | None = None,
        background: BackgroundSpec | None = None,
        colorbar: ColorbarSpec | None = None,
        render_settings: RenderSettings | None = None,
        output_dir: str | None = None,
    ) -> TaskRecord:
        from backend.composer.exporters import export_citations_bib
        from backend.core.camera_sync import auto_frame_camera
        from backend.workflows.parsers import parse_pdb_atoms_and_bonds
        import numpy as np

        def _batch_worker(
            progress_cb: Any = None,
            log_cb: Any = None,
            cancel_event: Any = None,
            register_pid: Any = None,
        ) -> dict[str, Any]:
            batch_id, batch_dir = allocate_run_dir(self.config, "batch")
            target_dir = Path(output_dir) if output_dir else batch_dir
            target_dir.mkdir(parents=True, exist_ok=True)

            base_cam = camera or CameraPose.model_validate(
                {k: v for k, v in self.state.project.camera.model_dump().items() if k != "bookmarks"}
            )
            bg = background or self.state.project.background
            cb = colorbar or self.state.project.colorbar
            rs = render_settings or self.state.project.render_settings
            lock_cam = bool(getattr(template_lock, "lock_camera", True)) if template_lock else True

            outputs: list[dict[str, Any]] = []
            citations_all: list[str] = []
            total = max(len(input_files), 1)

            for idx, fpath in enumerate(input_files):
                if cancel_event and cancel_event.is_set():
                    break
                stem = Path(fpath).stem
                if progress_cb:
                    progress_cb((idx / total) * 95.0, f"Batch [{idx + 1}/{total}] analyzing {stem}")
                res = execute_workflow(
                    workflow_id, fpath, params, self.config,
                    log_cb=log_cb, cancel_event=cancel_event, register_pid=register_pid,
                )
                citations_all.extend(res.get("citations_used", []))
                item: dict[str, Any] = {"input_file": fpath, "run_id": res["run_id"], "artifacts": res["artifacts"]}

                if auto_render and workflow_id in {"module1_orbital", "module2_esp"}:
                    arts = res["artifacts"]
                    pdb = arts.get("geometry_pdb")
                    item_cam = base_cam
                    if lock_cam and pdb and Path(pdb).is_file():
                        topo = parse_pdb_atoms_and_bonds(Path(pdb))
                        if topo["atoms"]:
                            coords = np.array([[a["x"], a["y"], a["z"]] for a in topo["atoms"]], dtype=np.float64)
                            framed = auto_frame_camera(coords, view_dir=base_cam.view_dir, up=base_cam.up, aspect=rs.width_px / max(rs.height_px, 1), margin_ratio=rs.margin_ratio)
                            item_cam = base_cam.model_copy(update={"target": framed.target, "ortho_height_angstrom": max(base_cam.ortho_height_angstrom, framed.ortho_height_angstrom)})

                    if workflow_id == "module1_orbital" and "orbital_cube" in arts:
                        sc = SceneSpec(
                            molecule_style=self.state.project.scene.molecule_style,
                            atom_scale=self.state.project.scene.atom_scale,
                            bond_radius=self.state.project.scene.bond_radius,
                            layers=[OrbitalLayer(id=f"orb_{idx}", name=stem, visible=True, cube_file=arts["orbital_cube"], isovalue=float(params.get("isovalue", 0.04)))],
                        )
                        out_img = target_dir / f"{stem}_orbital.png"
                        r_out = self.render_figure_sync(
                            scene=sc, camera=item_cam, background=bg, colorbar=cb,
                            render_settings=rs, molecule_pdb=pdb, output_path=str(out_img),
                            cancel_event=cancel_event, register_pid=register_pid,
                        )
                        item["figure"] = r_out["artifacts"]["figure"]
                    elif workflow_id == "module2_esp" and "density_cube" in arts and "esp_cube" in arts:
                        sc = SceneSpec(
                            molecule_style=self.state.project.scene.molecule_style,
                            atom_scale=self.state.project.scene.atom_scale,
                            bond_radius=self.state.project.scene.bond_radius,
                            layers=[EspLayer(
                                id=f"esp_{idx}", name=stem, visible=True,
                                density_cube=arts["density_cube"], esp_cube=arts["esp_cube"],
                                extrema_pdb=arts.get("extrema_pdb"),
                                density_isovalue=0.001, colormap="RWB",
                                color_range=tuple(params.get("color_range", (-18.83, 18.83))),
                                unit="kcal/mol", symmetric_lock=True, opacity=1.0,
                                material="glossy", show_extrema=True,
                            )],
                        )
                        out_img = target_dir / f"{stem}_esp.png"
                        r_out = self.render_figure_sync(
                            scene=sc, camera=item_cam, background=bg,
                            colorbar=cb.model_copy(update={"enabled": True}),
                            render_settings=rs, molecule_pdb=pdb, output_path=str(out_img),
                            cancel_event=cancel_event, register_pid=register_pid,
                        )
                        item["figure"] = r_out["artifacts"]["figure"]
                outputs.append(item)

            bib_path, _ = export_citations_bib(citations_all, target_dir / "citations.bib")
            return {
                "summary": {
                    "run_id": batch_id,
                    "output_dir": str(target_dir),
                    "count": len(outputs),
                    "items": outputs,
                },
                "artifacts": {"batch_dir": str(target_dir), "citations_bib": str(bib_path)},
            }

        return self.tasks.submit("batch_series", _batch_worker)
