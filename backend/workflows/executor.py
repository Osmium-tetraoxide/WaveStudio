"""Workflow executor for WaveStudio V1.0 (convert_chk, inspect, Modules 1, 2, 6)."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from backend.config import EngineConfig
from backend.core.runner import run_cubegen_esp_pair, run_formchk, run_multiwfn
from backend.workflows.parsers import (
    AU_TO_EV,
    compute_band_centers_from_dos_curve,
    parse_aim_paths_txt,
    parse_aim_topology,
    parse_cdft_txt,
    parse_charges_output,
    parse_cohp_output,
    parse_esp_output,
    parse_hole_electron_output,
    parse_ifct_output,
    parse_lbo_bond_orders,
    parse_mayer_bond_orders,
    parse_multiwfn_boot,
    parse_nado_output,
    parse_orginfo_txt,
    parse_ow_cdft_stdout,
    parse_pdb_atoms_and_bonds,
    parse_tddft_excited_states,
)
from backend.workflows.registry import get_workflow_def

ProgressCb = Callable[[float, str], None]
LogCb = Callable[[str, str], None]


def compute_adaptive_esp_range(
    vmin: float | None, vmax: float | None
) -> tuple[tuple[float, float], bool]:
    """Choose a publication-friendly ESP color range and symmetric-lock flag."""
    if vmin is None or vmax is None or vmax <= vmin:
        return ((-18.83, 18.83), True)
    if vmin < 0.0 < vmax and min(abs(vmin), abs(vmax)) >= 0.15 * max(abs(vmin), abs(vmax)):
        bound = round(max(5.0, max(abs(vmin), abs(vmax)) * 0.90), 1)
        return ((-bound, bound), True)
    lo, hi = round(vmin, 1), round(vmax, 1)
    if hi - lo < 1.0:
        mid = round(0.5 * (lo + hi), 1)
        lo, hi = round(mid - 0.5, 1), round(mid + 0.5, 1)
    return ((lo, hi), False)


def resolve_workflow_input(workflow_id: str, src: Path) -> tuple[Path, str | None]:
    """Auto-pair sibling .out/.log or wavefunction files when the user selects a mismatched extension."""
    ext = src.suffix.lower()
    if workflow_id in {"module6_uvvis", "module6_ecd", "module6_ir"}:
        if ext not in {".out", ".log"}:
            for cand_ext in (".out", ".log", ".OUT", ".LOG"):
                sibling = src.with_suffix(cand_ext)
                if sibling.is_file():
                    return (sibling, f"已自动配对同目录输出文件: {sibling.name}")
            raise ValueError(
                f"UV-Vis / ECD / IR 光谱必须使用 Gaussian 输出文件（.out 或 .log），当前文件为 {src.name} 且同目录未找到同名 .out/.log 文件，请直接导入对应的 .out / .log 文件。"
            )
    elif workflow_id in {
        "module1_orbital",
        "module2_esp",
        "module3_igmh_nci",
        "module5_qtaim_charges",
        "module5_cdft",
        "module5_plane2d",
    }:
        if ext in {".out", ".log"}:
            for cand_ext in (".fchk", ".fch", ".chk", ".wfx", ".molden", ".mwfn"):
                sibling = src.with_suffix(cand_ext)
                if sibling.is_file():
                    return (sibling, f"已自动配对同目录波函数文件: {sibling.name}")
            raise ValueError(
                f"该分析模块需要波函数文件（.chk / .fch / .fchk / .wfx / .molden），当前文件为 {src.name} 且同目录未找到同名波函数文件。"
            )
    elif workflow_id == "module5_grid_diff":
        if ext in {".out", ".log"}:
            for cand_ext in (".fchk", ".fch", ".chk", ".wfx", ".molden", ".mwfn"):
                sibling = src.with_suffix(cand_ext)
                if sibling.is_file():
                    return (sibling, f"已自动配对同目录波函数文件: {sibling.name}")
            raise ValueError(
                f"空间格点/差分密度分析需要波函数文件或 .cub 文件，当前文件为 {src.name} 且同目录未找到同名波函数文件。"
            )
    return (src, None)


def _extract_multiwfn_error(stdout: str) -> str | None:
    for line in stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith("Error:"):
            return stripped
    return None


def _frag_to_multiwfn_cmds(frag: dict[str, Any]) -> list[str]:
    """Convert a UI fragment spec {label, atom_spec, shell} into Multiwfn 10->-1 commands."""
    atom_spec = str(frag.get("atom_spec", "")).strip()
    shell = str(frag.get("shell", "")).strip().upper()
    if not shell and atom_spec.lower().startswith(("a ", "e ", "l ", "s ", "b ")):
        return [atom_spec]
    if not atom_spec and not shell:
        return ["addall"]
    clean_atom = atom_spec
    if clean_atom.lower().startswith(("a ", "e ")):
        clean_atom = clean_atom[2:].strip()
    return ["cond", clean_atom, "", shell]


def _pick_newest_cube(run_dir: Path, before: set[str]) -> Path | None:
    new_cubes = [p for p in run_dir.glob("*.cub") if p.name not in before]
    if not new_cubes:
        all_cubes = list(run_dir.glob("*.cub"))
        return max(all_cubes, key=lambda p: p.stat().st_mtime) if all_cubes else None
    return max(new_cubes, key=lambda p: p.stat().st_mtime)


def allocate_run_dir(cfg: EngineConfig, workflow_id: str) -> tuple[str, Path]:
    run_id = f"run_{workflow_id}_{uuid4().hex[:8]}"
    run_dir = Path(cfg.runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_id, run_dir


def _ensure_fchk_if_chk(
    input_path: Path,
    run_dir: Path,
    cfg: EngineConfig,
    *,
    progress_cb: ProgressCb | None = None,
    log_cb: LogCb | None = None,
    cancel_event: threading.Event | None = None,
    register_pid: Callable[[int | None], None] | None = None,
) -> tuple[Path, dict[str, Any] | None]:
    if input_path.suffix.lower() != ".chk":
        return input_path, None
    if progress_cb:
        progress_cb(12.0, "Converting .chk to .fchk")
    out_fchk = run_dir / f"{input_path.stem}.fchk"
    res = run_formchk(
        input_path,
        out_fchk,
        cfg,
        on_line=log_cb,
        cancel_event=cancel_event,
        register_pid=register_pid,
    )
    return out_fchk, res


def execute_workflow(
    workflow_id: str,
    input_file: str,
    params: dict[str, Any],
    cfg: EngineConfig,
    *,
    progress_cb: ProgressCb | None = None,
    log_cb: LogCb | None = None,
    cancel_event: threading.Event | None = None,
    register_pid: Callable[[int | None], None] | None = None,
) -> dict[str, Any]:
    """Execute an active workflow in an isolated cwd and return concise summary + artifacts."""
    wf = get_workflow_def(workflow_id)
    if wf.get("status") != "active":
        raise NotImplementedError(f"Workflow '{workflow_id}' is planned for a future release.")

    src = Path(input_file)
    if not src.is_file():
        raise FileNotFoundError(f"Input file not found: {src}")

    src, auto_paired_note = resolve_workflow_input(workflow_id, src)

    t0 = time.perf_counter()
    run_id, run_dir = allocate_run_dir(cfg, workflow_id)
    citations = list(wf.get("citations", []))
    artifacts: dict[str, str] = {}
    summary: dict[str, Any] = {"run_id": run_id, "workflow_id": workflow_id, "input_file": str(src)}
    if auto_paired_note is not None:
        summary["resolved_input_file"] = str(src)
        summary["auto_paired_note"] = auto_paired_note
        if log_cb:
            log_cb("info", auto_paired_note)

    # 1. convert_chk
    if workflow_id == "convert_chk":
        out_name = params.get("output_filename") or f"{src.stem}.fchk"
        out_fchk = run_dir / out_name
        res = run_formchk(
            src,
            out_fchk,
            cfg,
            save_copy_beside_source=bool(params.get("save_copy_beside_source", False)),
            on_line=log_cb,
            cancel_event=cancel_event,
            register_pid=register_pid,
        )
        artifacts["fchk"] = res["fchk_path"]
        if res.get("beside_source_path"):
            artifacts["fchk_beside_source"] = res["beside_source_path"]
        summary.update(res)
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # Auto-convert .chk for downstream Multiwfn workflows
    eff_input, conv_info = _ensure_fchk_if_chk(
        src,
        run_dir,
        cfg,
        progress_cb=progress_cb,
        log_cb=log_cb,
        cancel_event=cancel_event,
        register_pid=register_pid,
    )
    if conv_info is not None:
        artifacts["converted_fchk"] = conv_info["fchk_path"]
        summary["converted_fchk"] = conv_info["fchk_path"]

    # 2. inspect_wavefunction
    if workflow_id == "inspect_wavefunction":
        if progress_cb:
            progress_cb(30.0, "Inspecting wavefunction via Multiwfn")
        ext = eff_input.suffix.lower()
        is_log = ext in {".out", ".log"}
        cmds = ["100", "2", "1", "molecule.pdb", "0", "q"] if is_log else list(wf["stdin_sequence"])
        res = run_multiwfn(
            run_dir, eff_input, cmds, cfg,
            on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
        )
        if res.returncode != 0 and not (run_dir / "molecule.pdb").is_file():
            raise RuntimeError(f"Multiwfn inspect failed (rc={res.returncode})")
        boot = parse_multiwfn_boot(res.stdout)
        summary.update(boot)
        pdb_path = run_dir / "molecule.pdb"
        if pdb_path.is_file():
            artifacts["geometry_pdb"] = str(pdb_path)
            topo = parse_pdb_atoms_and_bonds(pdb_path)
            summary["atom_count"] = len(topo["atoms"])
            summary["bond_count"] = len(topo["bonds"])
        org_path = run_dir / "orginfo.txt"
        if org_path.is_file():
            artifacts["orbital_energies"] = str(org_path)
            org = parse_orginfo_txt(org_path)
            for k in ("homo_index", "homo_energy_au", "lumo_index", "lumo_energy_au", "gap_ev"):
                if k in org:
                    summary[k] = org[k]
            summary["orbital_count"] = len(org["orbitals"])
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 3. module1_orbital
    if workflow_id == "module1_orbital":
        orb_sel = str(params.get("orbital_selector", "h")).strip()
        grid_q = int(params.get("grid_quality", 2))
        if grid_q not in (1, 2, 3):
            raise ValueError(f"grid_quality must be 1, 2, or 3; got {grid_q}")
        if progress_cb:
            progress_cb(30.0, f"Generating orbital cube ({orb_sel}, grid={grid_q})")
        cmds = [
            step.replace("{orbital_selector}", orb_sel).replace("{grid_quality}", str(grid_q))
            for step in wf["stdin_sequence"]
        ]
        res = run_multiwfn(
            run_dir, eff_input, cmds, cfg,
            on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
        )
        cube_path = run_dir / "MOvalue.cub"
        pdb_path = run_dir / "molecule.pdb"
        if res.returncode != 0 or not cube_path.is_file():
            raise RuntimeError(f"Module 1 orbital failed (rc={res.returncode})")
        boot = parse_multiwfn_boot(res.stdout)
        summary.update(boot)
        summary["orbital_selector"] = orb_sel
        summary["grid_quality"] = grid_q
        summary["isovalue"] = float(params.get("isovalue", 0.04))
        artifacts["orbital_cube"] = str(cube_path)
        if pdb_path.is_file():
            artifacts["geometry_pdb"] = str(pdb_path)
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 4. module2_esp
    if workflow_id == "module2_esp":
        grid_preset = str(params.get("grid_preset", "medium"))
        if progress_cb:
            progress_cb(22.0, "Running Multiwfn ESP quantitative surface analysis")
        res = run_multiwfn(
            run_dir, eff_input, list(wf["stdin_sequence"]), cfg,
            timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Module 2 ESP surface analysis failed (rc={res.returncode})")
        boot = parse_multiwfn_boot(res.stdout)
        esp_parsed = parse_esp_output(res.stdout)
        summary.update(boot)
        summary.update(esp_parsed["summary"])
        rng, sym_lock = compute_adaptive_esp_range(
            summary.get("min_val_kcal"), summary.get("max_val_kcal")
        )
        summary["suggested_color_range"] = [rng[0], rng[1]]
        summary["suggested_symmetric_lock"] = sym_lock
        summary["extrema_min_count"] = len(esp_parsed["minima"])
        summary["extrema_max_count"] = len(esp_parsed["maxima"])
        summary["extrema_rows"] = [*esp_parsed["maxima"], *esp_parsed["minima"]]

        for key, fname in [
            ("extrema_txt", "surfanalysis.txt"),
            ("extrema_pdb", "surfanalysis.pdb"),
            ("surface_density_cube", "surf.cub"),
        ]:
            fp = run_dir / fname
            if fp.is_file():
                artifacts[key] = str(fp)

        # Also export clean molecular PDB for rendering skeleton
        resolved = cfg.resolve_g16_utilities()
        if eff_input.suffix.lower() in {".fch", ".fchk"} and resolved.cubegen_exe and Path(resolved.cubegen_exe).is_file():
            if progress_cb:
                progress_cb(55.0, f"Generating matched density + ESP cubes via cubegen ({grid_preset})")
            dens_cub, esp_cub, cg_sec = run_cubegen_esp_pair(
                run_dir, eff_input, cfg,
                grid_preset=grid_preset, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            artifacts["density_cube"] = str(dens_cub)
            artifacts["esp_cube"] = str(esp_cub)
            summary["cubegen_grid_sec"] = cg_sec
            summary["grid_preset"] = grid_preset
        else:
            summary["cubegen_grid_skipped"] = True

        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 5. Module 6 spectra & DOS (+ optional PDOS / OPDOS / d-band center / COHP)
    if workflow_id in {"module6_uvvis", "module6_ecd", "module6_ir", "module6_tdos"}:
        if workflow_id == "module6_tdos":
            enable_pdos = bool(params.get("enable_pdos", False))
            raw_frags = params.get("pdos_fragments") or []
            show_opdos = bool(params.get("show_opdos", False))
            show_fermi_line = bool(params.get("show_fermi_line", True))
            shift_to_fermi = bool(params.get("shift_to_fermi", False))
            compute_d_band = bool(params.get("compute_d_band_center", False))
            d_band_atom_spec = str(params.get("d_band_atom_spec", "")).strip()
            d_band_occ_only = bool(params.get("d_band_occupied_only", False))
            enable_cohp = bool(params.get("enable_cohp", False))
            enhanced = enable_pdos or compute_d_band or enable_cohp
            if "x_unit" in params and params["x_unit"] in {"a.u.", "eV"}:
                x_unit = str(params["x_unit"])
            else:
                x_unit = "eV" if enhanced else "a.u."

            eff_frags: list[dict[str, Any]] = []
            if enable_pdos:
                for idx_f, rf in enumerate(raw_frags[:9], start=1):
                    if not isinstance(rf, dict):
                        continue
                    atom_s = str(rf.get("atom_spec", "")).strip()
                    sh = str(rf.get("shell", "")).strip().upper()
                    if not atom_s and not sh:
                        continue
                    lbl = str(rf.get("label") or f"Frag {idx_f}").strip()
                    eff_frags.append({"label": lbl, "atom_spec": atom_s, "shell": sh, "is_d_band": sh == "D"})
            if compute_d_band and not any(f.get("shell", "").upper() == "D" for f in eff_frags):
                eff_frags.append({
                    "label": f"{d_band_atom_spec or 'All'} d-band",
                    "atom_spec": d_band_atom_spec,
                    "shell": "D",
                    "is_d_band": True,
                })

            if progress_cb:
                progress_cb(30.0, f"Computing {'TDOS/PDOS' if eff_frags else 'TDOS'} via Multiwfn")
            cmds: list[str] = ["10"]
            if x_unit == "eV":
                cmds.append("8")
            cmds.append("-3")
            if eff_frags:
                cmds.append("-1")
                for i_f, frag in enumerate(eff_frags, start=1):
                    cmds.extend([str(i_f), *_frag_to_multiwfn_cmds(frag), "q"])
                cmds.append("0")
            cmds.extend(["0", "3", "0", "-10", "q"])
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            if res.returncode != 0:
                err_line = _extract_multiwfn_error(res.stdout)
                detail = f": {err_line}" if err_line else ""
                raise RuntimeError(f"{workflow_id} failed (rc={res.returncode}){detail}")
            boot = parse_multiwfn_boot(res.stdout)
            summary.update(boot)
            summary["x_unit"] = x_unit
            summary["show_fermi_line"] = show_fermi_line
            summary["shift_to_fermi"] = shift_to_fermi
            summary["show_opdos"] = show_opdos and len(eff_frags) >= 2

            curve_p = run_dir / "DOS_curve.txt"
            line_p = run_dir / "DOS_line.txt"
            org_p = run_dir / "orginfo.txt"
            if not curve_p.is_file():
                raise RuntimeError("TDOS export missing DOS_curve.txt")
            artifacts["curve_txt"] = str(curve_p)
            if line_p.is_file():
                artifacts["line_txt"] = str(line_p)
            if org_p.is_file():
                artifacts["orbital_energies"] = str(org_p)
                org = parse_orginfo_txt(org_p)
                for k in ("homo_index", "homo_energy_au", "lumo_index", "lumo_energy_au", "gap_ev"):
                    if k in org:
                        summary[k] = org[k]

            fermi_plot: float | None = None
            if isinstance(summary.get("homo_energy_au"), (int, float)):
                fermi_plot = float(summary["homo_energy_au"]) * AU_TO_EV if x_unit == "eV" else float(summary["homo_energy_au"])
                summary["fermi_energy"] = round(fermi_plot, 4)

            table_rows: list[dict[str, Any]] = []
            if eff_frags:
                labels = [f["label"] for f in eff_frags]
                summary["pdos_labels"] = labels
                bc_rows = compute_band_centers_from_dos_curve(
                    curve_p, labels, fermi_energy=fermi_plot, occupied_only=d_band_occ_only
                )
                summary["band_centers"] = bc_rows
                table_rows.extend(bc_rows)
                d_row = next(
                    (
                        r for f, r in zip(eff_frags, bc_rows)
                        if (f.get("is_d_band") or f.get("shell", "").upper() == "D") and r.get("band_center") is not None
                    ),
                    None,
                )
                if d_row is not None:
                    summary["d_band_center"] = d_row["band_center"]
                    summary["d_band_center_rel_ef"] = d_row["center_minus_ef"]
                    summary["d_band_label"] = d_row["fragment"]
                elif compute_d_band:
                    summary["d_band_note"] = "当前分子/所选原子不含 d 轨道基函数，未检出 d 带分布（其他 PDOS 片段中心仍已计算）。"

            if enable_cohp:
                if progress_cb:
                    progress_cb(65.0, "Computing COHP / ICOHP via Multiwfn")
                cohp_cmds: list[str] = ["10", "-7", "1"]
                if len(eff_frags) >= 2:
                    cohp_cmds.extend([
                        "-1",
                        "1", *_frag_to_multiwfn_cmds(eff_frags[0]), "q",
                        "2", *_frag_to_multiwfn_cmds(eff_frags[1]), "q",
                        "0",
                    ])
                cohp_cmds.extend(["0", "-2", "3", "0", "-10", "q"])
                cohp_res = run_multiwfn(
                    run_dir, eff_input, cohp_cmds, cfg,
                    timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
                )
                cohp_curve = run_dir / "COHP_curve.txt"
                cohp_line = run_dir / "COHP_line.txt"
                if "orbital energies are zero" in cohp_res.stdout or not cohp_curve.is_file():
                    summary["cohp_warning"] = (
                        "COHP 需由轨道能重构 Fock 矩阵，当前波函数存在弥散基组线性相关导致部分虚轨道能量为 0"
                        "（可在 Gaussian 添加 IOp(3/32=2) 重算，或改用 OPDOS 观察成键/反键）。"
                    )
                else:
                    artifacts["cohp_curve_txt"] = str(cohp_curve)
                    if cohp_line.is_file():
                        artifacts["cohp_line_txt"] = str(cohp_line)
                    parsed_cohp = parse_cohp_output(cohp_res.stdout)
                    summary["icohp_ev"] = parsed_cohp["icohp_ev"]
                    summary["cohp_orbital_rows"] = parsed_cohp["rows"]
                    if not table_rows and parsed_cohp["rows"]:
                        table_rows.extend(parsed_cohp["rows"])
                    elif parsed_cohp["icohp_ev"] is not None:
                        table_rows.append({
                            "fragment": "ICOHP (Occupied)",
                            "band_center": parsed_cohp["icohp_ev"],
                            "center_minus_ef": None,
                            "integral": None,
                            "occupied_only": True,
                        })

            if table_rows:
                summary["table_rows"] = table_rows

            summary["output_dir"] = str(run_dir)
            summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
            return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

        if progress_cb:
            progress_cb(35.0, f"Exporting {wf['title']} data via Multiwfn")
        res = run_multiwfn(
            run_dir, eff_input, list(wf["stdin_sequence"]), cfg,
            on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
        )
        if res.returncode != 0:
            err_line = _extract_multiwfn_error(res.stdout)
            detail = f": {err_line}" if err_line else ""
            raise RuntimeError(f"{workflow_id} failed (rc={res.returncode}){detail}")
        boot = parse_multiwfn_boot(res.stdout)
        summary.update(boot)

        curve_p = run_dir / "spectrum_curve.txt"
        line_p = run_dir / "spectrum_line.txt"
        if not curve_p.is_file():
            raise RuntimeError(f"{workflow_id} export missing spectrum_curve.txt")
        artifacts["curve_txt"] = str(curve_p)
        if line_p.is_file():
            artifacts["line_txt"] = str(line_p)

        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 6. Module 3: Weak Interactions (NCI-RDG / IGMH)
    if workflow_id == "module3_igmh_nci":
        mode = str(params.get("mode", "nci")).lower().strip()
        grid_q = int(params.get("grid_quality", 2))
        if grid_q not in (1, 2, 3):
            raise ValueError(f"grid_quality must be 1, 2, or 3; got {grid_q}")
        if mode == "igmh":
            frag1 = str(params.get("frag1", "")).strip()
            frag2 = str(params.get("frag2", "")).strip()
            if not frag1 or not frag2:
                raise ValueError("IGMH 片段间相互作用分析必须填写片段 1 与片段 2 的原子编号范围（如 1-15 与 16-23）。")
            if progress_cb:
                progress_cb(25.0, f"Running Multiwfn IGMH ({frag1} vs {frag2}, grid={grid_q})")
            cmds = [
                "100", "2", "1", "molecule.pdb", "0",
                "20", "11", "2", frag1, frag2, str(grid_q), "2", "3", "0", "0", "q",
            ]
            iso_name, sl2r_name, default_iso = "dg_inter.cub", "sl2r.cub", 0.005
        else:
            mode = "nci"
            if progress_cb:
                progress_cb(25.0, f"Running Multiwfn NCI-RDG (grid={grid_q})")
            cmds = [
                "100", "2", "1", "molecule.pdb", "0",
                "20", "1", str(grid_q), "2", "3", "0", "0", "q",
            ]
            iso_name, sl2r_name, default_iso = "func2.cub", "func1.cub", 0.5

        res = run_multiwfn(
            run_dir, eff_input, cmds, cfg,
            timeout=300, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
        )
        iso_p = run_dir / iso_name
        sl2r_p = run_dir / sl2r_name
        if res.returncode != 0 or not iso_p.is_file() or not sl2r_p.is_file():
            err_line = _extract_multiwfn_error(res.stdout)
            raise RuntimeError(f"Module 3 {mode.upper()} failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
        boot = parse_multiwfn_boot(res.stdout)
        summary.update(boot)
        summary["mode"] = mode
        summary["grid_quality"] = grid_q
        summary["isovalue"] = float(params.get("isovalue", default_iso))
        summary["color_range"] = [-0.035, 0.020]
        artifacts["isosurface_cube"] = str(iso_p)
        artifacts["sign_lambda2_rho_cube"] = str(sl2r_p)
        for key, fname in [("geometry_pdb", "molecule.pdb"), ("scatter_txt", "output.txt")]:
            fp = run_dir / fname
            if fp.is_file():
                artifacts[key] = str(fp)
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 7. Module 4: Excited-State Suite (Hole-Electron / Summary Table / TDM / IFCT)
    if workflow_id == "module4_hole_electron":
        submode = str(params.get("submode", "hole_electron")).lower().strip()
        out_param = str(params.get("out_file", "")).strip()
        td_out: Path | None = None
        if out_param:
            cand = Path(out_param)
            if not cand.is_file():
                raise FileNotFoundError(f"指定的激发态输出文件不存在: {cand}")
            td_out = cand
        elif src.suffix.lower() in {".out", ".log"}:
            td_out = src
        else:
            for ext in (".out", ".log", ".OUT", ".LOG"):
                sibling = src.with_suffix(ext)
                if sibling.is_file():
                    td_out = sibling
                    break
        if td_out is None:
            raise ValueError(
                f"激发态分析需要配合含 TDDFT 计算的 Gaussian 输出文件（.out / .log）。未在 {src.parent} 找到同名 .out/.log，请在右侧手动选择。"
            )

        if submode == "summary_table":
            if progress_cb:
                progress_cb(40.0, "Parsing TDDFT excited states summary table")
            rows = parse_tddft_excited_states(td_out)
            if not rows:
                raise RuntimeError(f"未在 {td_out.name} 中找到 TDDFT 激发态（Excited State）记录。")
            summary["submode"] = "summary_table"
            summary["out_file"] = str(td_out)
            summary["state_count"] = len(rows)
            summary["table_rows"] = rows
            summary["output_dir"] = str(run_dir)
            summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
            return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

        # For Hole-Electron / TDM / IFCT, ensure eff_input is a wavefunction file
        wf_in = eff_input
        if wf_in.suffix.lower() in {".out", ".log"}:
            paired_wf: Path | None = None
            for cand_ext in (".fchk", ".fch", ".chk", ".wfx", ".molden", ".mwfn"):
                sib = src.with_suffix(cand_ext)
                if sib.is_file():
                    paired_wf = sib
                    break
            if paired_wf is None:
                raise ValueError(
                    f"该激发态分析子模式（{submode}）需要波函数文件（.chk/.fch/.fchk），当前文件为 {src.name} 且同目录未找到同名波函数文件。"
                )
            wf_in, conv_wf = _ensure_fchk_if_chk(
                paired_wf, run_dir, cfg,
                progress_cb=progress_cb, log_cb=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            if conv_wf is not None:
                artifacts["converted_fchk"] = conv_wf["fchk_path"]

        state_idx = max(1, int(params.get("state_index", 1)))

        if submode == "tdm":
            inc_h = bool(params.get("include_hydrogens", False))
            if progress_cb:
                progress_cb(30.0, f"Generating S{state_idx} Transition Density Matrix (18→2)")
            cmds = [
                "100", "2", "1", "molecule.pdb", "0",
                "18", "2", str(td_out), str(state_idx), "1", "1",
                *(["4"] if inc_h else []),
                "3", "0", "0", "q",
            ]
            res = run_multiwfn(
                run_dir, wf_in, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            tmat_p = run_dir / "tmat.txt"
            if res.returncode != 0 or not tmat_p.is_file():
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Module 4 TDM failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            pdb_p = run_dir / "molecule.pdb"
            labels: list[str] = []
            if pdb_p.is_file():
                artifacts["geometry_pdb"] = str(pdb_p)
                atoms = parse_pdb_atoms_and_bonds(pdb_p)["atoms"]
                shown = atoms if inc_h else [a for a in atoms if a["element"] != "H"]
                labels = [f"{a['element']}{int(a['index']) + 1}" for a in shown]
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "tdm"
            summary["state_index"] = state_idx
            summary["out_file"] = str(td_out)
            summary["include_hydrogens"] = inc_h
            summary["matrix_labels"] = labels
            summary["matrix_subtitle"] = f"S{state_idx} Transition Density Matrix ({'all atoms' if inc_h else 'non-H atoms'})"
            artifacts["tmat_txt"] = str(tmat_p)
            artifacts["curve_txt"] = str(tmat_p)
            summary["output_dir"] = str(run_dir)
            summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
            return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

        if submode == "ifct":
            raw_frags = params.get("ifct_fragments") or []
            frags = [
                {"label": str(f.get("label") or f"Frag {i + 1}").strip(), "atom_spec": str(f.get("atom_spec", "")).strip()}
                for i, f in enumerate(raw_frags)
                if isinstance(f, dict) and str(f.get("atom_spec", "")).strip()
            ]
            if len(frags) < 2:
                raise ValueError("IFCT 片段电荷转移分析至少需要定义 2 个有效片段（原子编号范围）。")
            part_opt = "1" if str(params.get("ifct_partition", "hirshfeld")).lower() == "mulliken" else "2"
            if progress_cb:
                progress_cb(30.0, f"Running S{state_idx} IFCT analysis ({len(frags)} fragments)")
            cmds = [
                "100", "2", "1", "molecule.pdb", "0",
                "18", "8", part_opt, str(td_out), str(state_idx), str(len(frags)),
                *[f["atom_spec"] for f in frags],
                "0", "0", "q",
            ]
            res = run_multiwfn(
                run_dir, wf_in, cmds, cfg,
                timeout=300, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            if res.returncode != 0:
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Module 4 IFCT failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            parsed = parse_ifct_output(res.stdout, [f["label"] for f in frags])
            mat_p = run_dir / "ifct_matrix.txt"
            mat = parsed["matrix"]
            mat_lines = [
                f"{i + 1:6d} {j + 1:6d} {mat[i, j]:.6f}"
                for i in range(mat.shape[0])
                for j in range(mat.shape[1])
            ]
            mat_p.write_text("\n".join(mat_lines) + "\n", encoding="utf-8")
            pdb_p = run_dir / "molecule.pdb"
            if pdb_p.is_file():
                artifacts["geometry_pdb"] = str(pdb_p)
            artifacts["ifct_matrix_txt"] = str(mat_p)
            artifacts["curve_txt"] = str(mat_p)
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "ifct"
            summary["state_index"] = state_idx
            summary["out_file"] = str(td_out)
            summary["ct_intrinsic_pct"] = parsed["ct_intrinsic_pct"]
            summary["le_intrinsic_pct"] = parsed["le_intrinsic_pct"]
            summary["ct_apparent_pct"] = parsed["ct_apparent_pct"]
            summary["le_apparent_pct"] = parsed["le_apparent_pct"]
            summary["matrix_labels"] = [f["label"] for f in frags]
            ct_txt = f"CT={parsed['ct_intrinsic_pct']:.1f}%" if parsed["ct_intrinsic_pct"] is not None else "CT=—"
            le_txt = f"LE={parsed['le_intrinsic_pct']:.1f}%" if parsed["le_intrinsic_pct"] is not None else "LE=—"
            summary["matrix_subtitle"] = f"S{state_idx} IFCT  ({ct_txt}, {le_txt})"
            summary["table_rows"] = parsed["table_rows"]
            summary["output_dir"] = str(run_dir)
            summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
            return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

        # Default: hole_electron 3D analysis (18->1)
        grid_q = int(params.get("grid_quality", 2))
        if grid_q not in (1, 2, 3):
            raise ValueError(f"grid_quality must be 1, 2, or 3; got {grid_q}")
        if progress_cb:
            progress_cb(25.0, f"Running Multiwfn Hole-Electron (S{state_idx}, grid={grid_q})")
        cmds = [
            "100", "2", "1", "molecule.pdb", "0",
            "18", "1", str(td_out), str(state_idx), "1", str(grid_q),
            "10", "1", "11", "1", "0", "0", "0", "q",
        ]
        res = run_multiwfn(
            run_dir, wf_in, cmds, cfg,
            timeout=300, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
        )
        hole_p = run_dir / "hole.cub"
        elec_p = run_dir / "electron.cub"
        if res.returncode != 0 or not hole_p.is_file() or not elec_p.is_file():
            err_line = _extract_multiwfn_error(res.stdout)
            raise RuntimeError(f"Module 4 Hole-Electron failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
        boot = parse_multiwfn_boot(res.stdout)
        metrics = parse_hole_electron_output(res.stdout)
        summary.update(boot)
        summary.update(metrics)
        summary["submode"] = "hole_electron"
        summary["state_index"] = state_idx
        summary["out_file"] = str(td_out)
        summary["isovalue"] = float(params.get("isovalue", 0.002))
        summary["table_rows"] = [{
            "state": f"S{state_idx}",
            "E_exc (eV)": metrics.get("excitation_energy_ev"),
            "λ (nm)": metrics.get("excitation_wavelength_nm"),
            "D (Å)": metrics.get("d_index_ang"),
            "Sr (a.u.)": metrics.get("sr_index"),
            "H (Å)": metrics.get("h_index_ang"),
            "t (Å)": metrics.get("t_index_ang"),
            "HDI": metrics.get("hdi"),
            "EDI": metrics.get("edi"),
            "Type": metrics.get("excitation_type"),
        }]
        artifacts["hole_cube"] = str(hole_p)
        artifacts["electron_cube"] = str(elec_p)
        pdb_p = run_dir / "molecule.pdb"
        if pdb_p.is_file():
            artifacts["geometry_pdb"] = str(pdb_p)
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 8. Module 5: Bonding, Atomic Charges & QTAIM BCP
    if workflow_id == "module5_qtaim_charges":
        submode = str(params.get("submode", "charges")).lower().strip()
        if submode == "mayer":
            thresh = float(params.get("bond_order_threshold", 0.1))
            if progress_cb:
                progress_cb(30.0, "Running Multiwfn Mayer bond order analysis")
            cmds = ["100", "2", "1", "molecule.pdb", "0", "9", "1", "n", "0", "q"]
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=180, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            if res.returncode != 0:
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Module 5 Mayer bond order failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            rows = parse_mayer_bond_orders(res.stdout, threshold=thresh)
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "mayer"
            summary["bond_count_reported"] = len(rows)
            summary["table_rows"] = rows
        elif submode == "lbo":
            thresh = float(params.get("bond_order_threshold", 0.05))
            if progress_cb:
                progress_cb(30.0, "Running Multiwfn Laplacian Bond Order (LBO) analysis")
            cmds = ["100", "2", "1", "molecule.pdb", "0", "9", "8", "n", "0", "q"]
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            if res.returncode != 0:
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Module 5 LBO bond order failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            rows = parse_lbo_bond_orders(res.stdout, threshold=thresh)
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "lbo"
            summary["bond_count_reported"] = len(rows)
            summary["table_rows"] = rows
        elif submode == "nado":
            import re as _re

            raw_pair = str(params.get("atom_pair", "")).strip()
            nums = _re.findall(r"\d+", raw_pair)
            if len(nums) != 2 or int(nums[0]) < 1 or int(nums[1]) < 1 or nums[0] == nums[1]:
                raise ValueError("NAdO 分析必须填写两个不同的正整数原子编号（例如 20,21）。")
            pair_str = f"{int(nums[0])},{int(nums[1])}"
            nado_index = max(1, int(params.get("nado_index", 1)))
            grid_q = int(params.get("grid_quality", 2))
            if grid_q not in (1, 2, 3):
                raise ValueError(f"grid_quality must be 1, 2, or 3; got {grid_q}")
            if progress_cb:
                progress_cb(25.0, f"Computing AOM & NAdO eigenvalues for pair ({pair_str})")
            cmds = [
                "100", "2", "1", "molecule.pdb", "0",
                "15", "3", "0",
                "9", "20", "1", "", pair_str, "n", "0", "q",
            ]
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            if res.returncode != 0:
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Module 5 NAdO failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            parsed_nado = parse_nado_output(res.stdout)
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "nado"
            summary["atom_pair"] = pair_str
            summary["nado_index"] = nado_index
            summary["nado_sum"] = parsed_nado["total_bo"]
            summary["isovalue"] = float(params.get("isovalue", 0.04))
            summary["table_rows"] = parsed_nado["rows"]
            nado_mwfn = run_dir / "NAdOs.mwfn"
            if nado_mwfn.is_file():
                artifacts["nado_mwfn"] = str(nado_mwfn)
                if progress_cb:
                    progress_cb(65.0, f"Exporting NAdO #{nado_index} cube (grid={grid_q})")
                cube_cmds = ["5", "4", str(nado_index), str(grid_q), "2", "0", "q"]
                cres = run_multiwfn(
                    run_dir, nado_mwfn, cube_cmds, cfg,
                    timeout=180, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
                )
                mo_cub = run_dir / "MOvalue.cub"
                if cres.returncode == 0 and mo_cub.is_file():
                    nado_cub = run_dir / f"nado_{nado_index}.cub"
                    if nado_cub.exists():
                        nado_cub.unlink()
                    mo_cub.rename(nado_cub)
                    artifacts["orbital_cube"] = str(nado_cub)
                else:
                    err_line = _extract_multiwfn_error(cres.stdout)
                    raise RuntimeError(f"NAdO cube export failed (rc={cres.returncode}){': ' + err_line if err_line else ''}")
        elif submode == "qtaim":
            if progress_cb:
                progress_cb(25.0, "Running full AIM topology analysis (CPs + Bond Paths)")
            cmds = [
                "100", "2", "1", "molecule.pdb", "0",
                "2", "2", "3", "4", "5", "8",
                "-5", "4", "6", "0",
                "-4", "6", "0",
                "7", "0", "-10", "q",
            ]
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            cpprop_p = run_dir / "CPprop.txt"
            cps_pdb = run_dir / "CPs.pdb"
            paths_pdb = run_dir / "paths.pdb"
            paths_txt = run_dir / "paths.txt"
            if res.returncode != 0 or not cpprop_p.is_file():
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Module 5 QTAIM failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            aim = parse_aim_topology(cpprop_p, include_all_non_nuclear=True)
            bond_paths = parse_aim_paths_txt(paths_txt) if paths_txt.is_file() else []
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "qtaim"
            summary["bcp_count"] = aim["counts"]["bcp"]
            summary["rcp_count"] = aim["counts"]["rcp"]
            summary["ccp_count"] = aim["counts"]["ccp"]
            summary["ncp_count"] = aim["counts"]["ncp"]
            summary["path_count"] = len(bond_paths)
            summary["poincare_hopf_lhs"] = aim["poincare_hopf_lhs"]
            summary["poincare_hopf_ok"] = aim["poincare_hopf_ok"]
            summary["bond_paths"] = bond_paths
            summary["table_rows"] = aim["rows"]
            artifacts["cpprop_txt"] = str(cpprop_p)
            if cps_pdb.is_file():
                artifacts["cps_pdb"] = str(cps_pdb)
            if paths_pdb.is_file():
                artifacts["paths_pdb"] = str(paths_pdb)
            if paths_txt.is_file():
                artifacts["paths_txt"] = str(paths_txt)
        else:
            submode = "charges"
            if progress_cb:
                progress_cb(30.0, "Computing Hirshfeld, ADCH & CM5 atomic charges")
            cmds = ["100", "2", "1", "molecule.pdb", "0", "7", "11", "1", "n", "16", "1", "n", "0", "q"]
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            if res.returncode != 0:
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Module 5 atomic charges failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            rows = parse_charges_output(res.stdout)
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "charges"
            summary["atom_charge_count"] = len(rows)
            summary["table_rows"] = rows

        pdb_p = run_dir / "molecule.pdb"
        if pdb_p.is_file():
            artifacts["geometry_pdb"] = str(pdb_p)
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 9. Module 5 Grid & Difference Density (Menu 5 / 5->0 / 13->11)
    if workflow_id == "module5_grid_diff":
        submode = str(params.get("submode", "single")).lower().strip()
        grid_q = int(params.get("grid_quality", 2))
        if grid_q not in (1, 2, 3):
            raise ValueError(f"grid_quality must be 1, 2, or 3; got {grid_q}")
        func_code = str(params.get("func_code", "elf")).lower().strip()
        func_map = {
            "rho": ("1", False, 0.05, "Electron Density ρ"),
            "laplacian": ("3", True, 0.15, "Laplacian ∇²ρ"),
            "spin": ("5", True, 0.002, "Spin Density"),
            "elf": ("9", False, 0.80, "ELF"),
            "lol": ("10", False, 0.55, "LOL"),
            "esp": ("12", True, 0.03, "ESP (Grid)"),
            "alie": ("18", False, 0.40, "ALIE"),
            "iri": ("24", False, 1.0, "IRI"),
        }

        if submode == "cube_op":
            cube_a = Path(str(params.get("cube_a") or src))
            cube_b = Path(str(params.get("cube_b", "")).strip())
            if not cube_a.is_file() or cube_a.suffix.lower() not in {".cub", ".cube"}:
                raise ValueError(f"Cube A 不存在或不是 .cub/.cube 文件: {cube_a}")
            if not cube_b.is_file() or cube_b.suffix.lower() not in {".cub", ".cube"}:
                raise ValueError(f"Cube B 不存在或不是 .cub/.cube 文件: {cube_b}")
            cube_op = str(params.get("cube_op", "subtract")).lower().strip()
            op_map = {"subtract": "4", "add": "2", "multiply": "6", "average": "12"}
            op_id = op_map.get(cube_op, "4")
            out_name = "grid_result.cub"
            if progress_cb:
                progress_cb(30.0, f"Running Multiwfn cube arithmetic ({cube_op})")
            cmds = ["13", "11", op_id, str(cube_b), "0", out_name, "-1", "q"]
            res = run_multiwfn(
                run_dir, cube_a, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            out_cub = run_dir / out_name
            if res.returncode != 0 or not out_cub.is_file():
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Grid cube arithmetic failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            artifacts["grid_cube"] = str(out_cub)
            summary["submode"] = "cube_op"
            summary["cube_op"] = cube_op
            summary["dual_sign"] = cube_op == "subtract"
            summary["isovalue"] = float(params.get("isovalue", 0.002))
            summary["layer_title"] = f"Cube ({cube_op})"
            summary["func_code"] = cube_op
        elif submode == "wf_diff":
            raw_refs = [str(p).strip() for p in (params.get("ref_files") or []) if str(p).strip()]
            if not raw_refs:
                raise ValueError("多波函数差分密度（菜单 5→0）必须至少指定 1 个参考波函数文件。")
            raw_ops = [str(o).strip() for o in (params.get("ref_ops") or [])]
            prepared_refs: list[tuple[str, Path]] = []
            for idx_r, ref_str in enumerate(raw_refs[:4]):
                rp = Path(ref_str)
                if not rp.is_file():
                    raise FileNotFoundError(f"参考波函数文件不存在: {rp}")
                eff_ref, _ = _ensure_fchk_if_chk(
                    rp, run_dir, cfg,
                    log_cb=log_cb, cancel_event=cancel_event, register_pid=register_pid,
                )
                op = raw_ops[idx_r] if idx_r < len(raw_ops) and raw_ops[idx_r] in {"+", "-"} else "-"
                prepared_refs.append((op, eff_ref))
            func_id, _, def_iso, label = func_map.get(func_code, func_map["rho"])
            before = {p.name for p in run_dir.glob("*.cub")}
            if progress_cb:
                progress_cb(30.0, f"Computing difference grid Δ{func_code.upper()} (Menu 5→0)")
            cmds = [
                "100", "2", "1", "molecule.pdb", "0",
                "5", "0", str(len(prepared_refs)),
                *[f"{op},{rp}" for op, rp in prepared_refs],
                func_id, str(grid_q), "2", "0", "q",
            ]
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=300, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            found_cub = _pick_newest_cube(run_dir, before)
            if res.returncode != 0 or found_cub is None:
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Difference density grid failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            target_cub = run_dir / "diff_grid.cub"
            if found_cub != target_cub:
                if target_cub.exists():
                    target_cub.unlink()
                found_cub.rename(target_cub)
            summary.update(parse_multiwfn_boot(res.stdout))
            artifacts["grid_cube"] = str(target_cub)
            summary["submode"] = "wf_diff"
            summary["func_code"] = func_code
            summary["dual_sign"] = True
            summary["isovalue"] = float(params.get("isovalue", 0.002 if func_code == "rho" else def_iso))
            summary["layer_title"] = f"Δ{label}"
        else:
            func_id, dual_sign, def_iso, label = func_map.get(func_code, func_map["elf"])
            before = {p.name for p in run_dir.glob("*.cub")}
            if progress_cb:
                progress_cb(30.0, f"Computing 3D {label} grid (Menu 5→{func_id})")
            cmds = ["100", "2", "1", "molecule.pdb", "0", "5", func_id, str(grid_q), "2", "0", "q"]
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            found_cub = _pick_newest_cube(run_dir, before)
            if res.returncode != 0 or found_cub is None:
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"Grid calculation failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            summary.update(parse_multiwfn_boot(res.stdout))
            artifacts["grid_cube"] = str(found_cub)
            summary["submode"] = "single"
            summary["func_code"] = func_code
            summary["dual_sign"] = dual_sign
            summary["isovalue"] = float(params.get("isovalue", def_iso))
            summary["layer_title"] = label

        pdb_p = run_dir / "molecule.pdb"
        if pdb_p.is_file():
            artifacts["geometry_pdb"] = str(pdb_p)
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 10. Module 5 Conceptual DFT: Condensed Fukui Functions & Dual Descriptor CDD (22->2 / 22->6)
    if workflow_id == "module5_cdft":
        submode = str(params.get("submode", "orbital_weighted")).lower().strip()
        gen_cube = bool(params.get("generate_3d_cube", True))
        grid_q = int(params.get("grid_quality", 2))
        if grid_q not in (1, 2, 3):
            raise ValueError(f"grid_quality must be 1, 2, or 3; got {grid_q}")
        cube_fn = str(params.get("cube_function", "dd")).lower().strip()

        if submode == "finite_diff":
            np1_str = str(params.get("file_n_plus_1", "")).strip()
            nm1_str = str(params.get("file_n_minus_1", "")).strip()
            if not np1_str or not nm1_str:
                raise ValueError("三态差分 CDFT（22→2）必须同时提供 N+1（阴离子）和 N-1（阳离子）波函数文件。")
            np1_path, nm1_path = Path(np1_str), Path(nm1_str)
            if not np1_path.is_file() or not nm1_path.is_file():
                raise FileNotFoundError("N+1 或 N-1 波函数文件不存在，请检查路径。")
            eff_np1, _ = _ensure_fchk_if_chk(np1_path, run_dir, cfg, log_cb=log_cb, cancel_event=cancel_event, register_pid=register_pid)
            eff_nm1, _ = _ensure_fchk_if_chk(nm1_path, run_dir, cfg, log_cb=log_cb, cancel_event=cancel_event, register_pid=register_pid)

            if progress_cb:
                progress_cb(25.0, "Running CDFT condensed Fukui & CDD (Menu 22→2)")
            cmds = [
                "100", "2", "1", "molecule.pdb", "0",
                "22", "2", str(eff_input), str(eff_np1), str(eff_nm1), "0", "q",
            ]
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            cdft_txt = run_dir / "CDFT.txt"
            if res.returncode != 0 or not cdft_txt.is_file():
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"CDFT 22->2 failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            parsed = parse_cdft_txt(cdft_txt)
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "finite_diff"
            summary["table_rows"] = parsed["rows"]
            summary["global_descriptors"] = parsed["global_descriptors"]
            artifacts["cdft_txt"] = str(cdft_txt)

            if gen_cube:
                fd_map = {
                    "f_plus": ("5", "f+.cub", False, "Fukui f+"),
                    "f_minus": ("6", "f-.cub", False, "Fukui f-"),
                    "f0": ("7", "f0.cub", False, "Fukui f0"),
                    "dd": ("8", "DD.cub", True, "Dual Descriptor (CDD)"),
                }
                opt_num, cub_name, dual_sign, lbl = fd_map.get(cube_fn, fd_map["dd"])
                if progress_cb:
                    progress_cb(60.0, f"Generating 3D {lbl} cube (Menu 22→3)")
                c_cmds = ["22", "3", str(eff_input), str(eff_np1), str(eff_nm1), str(grid_q), opt_num, "0", "0", "q"]
                cres = run_multiwfn(
                    run_dir, eff_input, c_cmds, cfg,
                    timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
                )
                out_cub = run_dir / cub_name
                if cres.returncode == 0 and out_cub.is_file():
                    artifacts["cdft_cube"] = str(out_cub)
                    summary["cube_function"] = cube_fn
                    summary["dual_sign"] = dual_sign
                    summary["isovalue"] = float(params.get("isovalue", 0.005))
                    summary["layer_title"] = lbl
        else:
            delta_au = float(params.get("delta_au", 0.1))
            ow_map = {
                "f_plus": ("5", "OW_f+.cub", False, "OW Fukui f+"),
                "f_minus": ("6", "OW_f-.cub", False, "OW Fukui f-"),
                "f0": ("7", "OW_f0.cub", False, "OW Fukui f0"),
                "dd": ("8", "OW_DD.cub", True, "OW Dual Descriptor"),
            }
            opt_num, cub_name, dual_sign, lbl = ow_map.get(cube_fn, ow_map["dd"])
            if progress_cb:
                progress_cb(30.0, f"Computing Orbital-Weighted Fukui & CDD (Menu 22→6{'/7' if gen_cube else ''})")
            cmds = ["100", "2", "1", "molecule.pdb", "0", "22", "4", f"{delta_au:.4f}", "6"]
            if gen_cube:
                cmds.extend(["7", str(grid_q), opt_num, "0"])
            cmds.extend(["0", "q"])
            res = run_multiwfn(
                run_dir, eff_input, cmds, cfg,
                timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
            )
            if res.returncode != 0:
                err_line = _extract_multiwfn_error(res.stdout)
                raise RuntimeError(f"CDFT OW failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
            rows = parse_ow_cdft_stdout(res.stdout)
            summary.update(parse_multiwfn_boot(res.stdout))
            summary["submode"] = "orbital_weighted"
            summary["delta_au"] = delta_au
            summary["table_rows"] = rows
            out_cub = run_dir / cub_name
            if gen_cube and out_cub.is_file():
                artifacts["cdft_cube"] = str(out_cub)
                summary["cube_function"] = cube_fn
                summary["dual_sign"] = dual_sign
                summary["isovalue"] = float(params.get("isovalue", 0.005))
                summary["layer_title"] = lbl

        pdb_p = run_dir / "molecule.pdb"
        if pdb_p.is_file():
            artifacts["geometry_pdb"] = str(pdb_p)
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    # 11. Module 5 2D Real-Space Plane Contour Map (Menu 4)
    if workflow_id == "module5_plane2d":
        import re as _re

        func_code = str(params.get("func_code", "elf")).lower().strip()
        fmap = {
            "elf": ("9", "ELF"),
            "lol": ("10", "LOL"),
            "rho": ("1", "Electron Density ρ"),
            "laplacian": ("3", "Laplacian ∇²ρ"),
            "esp": ("12", "ESP"),
            "spin": ("5", "Spin Density"),
            "diff_rho": ("1", "Δρ Difference Density"),
        }
        func_id, label = fmap.get(func_code, fmap["elf"])
        plane_mode = str(params.get("plane_mode", "3atoms")).lower().strip()
        npts = max(40, min(300, int(params.get("grid_points", 150))))

        if plane_mode == "3atoms":
            raw_atoms = str(params.get("plane_atoms", "1,2,3")).strip()
            nums = _re.findall(r"\d+", raw_atoms)
            if len(nums) != 3 or len(set(nums)) != 3 or any(int(k) < 1 for k in nums):
                raise ValueError("3 原子定平面必须填写 3 个互不相同的正整数原子编号（例如 1,2,3）。")
            mode_num = "4"
            mode_arg = f"{int(nums[0])},{int(nums[1])},{int(nums[2])}"
        elif plane_mode == "xz":
            mode_num, mode_arg = "2", f"{float(params.get('plane_offset', 0.0)):.4f}"
        elif plane_mode == "yz":
            mode_num, mode_arg = "3", f"{float(params.get('plane_offset', 0.0)):.4f}"
        else:
            plane_mode = "xy"
            mode_num, mode_arg = "1", f"{float(params.get('plane_offset', 0.0)):.4f}"

        custom_ops: list[str] = []
        if func_code == "diff_rho":
            raw_refs = [str(p).strip() for p in (params.get("ref_files") or []) if str(p).strip()]
            if not raw_refs:
                raise ValueError("2D 差分密度切面（Δρ）至少需要 1 个参考波函数文件。")
            ref_entries: list[str] = []
            for rp_str in raw_refs[:4]:
                rp = Path(rp_str)
                if not rp.is_file():
                    raise FileNotFoundError(f"参考波函数文件不存在: {rp}")
                eff_ref, _ = _ensure_fchk_if_chk(
                    rp, run_dir, cfg,
                    log_cb=log_cb, cancel_event=cancel_event, register_pid=register_pid,
                )
                ref_entries.append(f"-,{eff_ref}")
            custom_ops = ["0", str(len(ref_entries)), *ref_entries]

        if progress_cb:
            progress_cb(30.0, f"Computing 2D plane map: {label} ({npts}x{npts})")
        cmds = [
            "100", "2", "1", "molecule.pdb", "0",
            "4", *custom_ops, func_id, "1", f"{npts},{npts}",
            mode_num, mode_arg, "-8", "-6", "-5", "q",
        ]
        res = run_multiwfn(
            run_dir, eff_input, cmds, cfg,
            timeout=240, on_line=log_cb, cancel_event=cancel_event, register_pid=register_pid,
        )
        plane_p = run_dir / "plane.txt"
        if res.returncode != 0 or not plane_p.is_file():
            err_line = _extract_multiwfn_error(res.stdout)
            raise RuntimeError(f"Module 5 Plane2D failed (rc={res.returncode}){': ' + err_line if err_line else ''}")
        pdb_p = run_dir / "molecule.pdb"
        if pdb_p.is_file():
            artifacts["geometry_pdb"] = str(pdb_p)
        artifacts["plane_txt"] = str(plane_p)
        artifacts["curve_txt"] = str(plane_p)
        summary.update(parse_multiwfn_boot(res.stdout))
        summary["func_code"] = func_code
        summary["plane_mode"] = plane_mode
        summary["plane_label"] = label
        summary["output_dir"] = str(run_dir)
        summary["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        return {"run_id": run_id, "output_dir": str(run_dir), "summary": summary, "artifacts": artifacts, "citations_used": citations}

    raise KeyError(f"Unhandled workflow_id: {workflow_id}")
