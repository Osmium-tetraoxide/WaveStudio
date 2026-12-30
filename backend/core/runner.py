"""Silent Windows subprocess runner for formchk, Multiwfn, cubegen, and VMD."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from backend.config import CREATE_NO_WINDOW, EngineConfig

LogCallback = Callable[[str, str], None]


@dataclass
class ProcessResult:
    args: list[str]
    cwd: str
    returncode: int
    timed_out: bool
    elapsed_sec: float
    stdout: str
    stderr: str


def kill_process_tree(pid: int) -> None:
    """Force-terminate a subprocess and all its children on Windows."""
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            creationflags=CREATE_NO_WINDOW,
            timeout=10,
        )
    except Exception:
        pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_silent_process(
    args: list[str],
    cwd: Path,
    *,
    stdin_text: str | None = None,
    timeout: int = 180,
    on_line: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
    register_pid: Callable[[int | None], None] | None = None,
) -> ProcessResult:
    """Execute an external binary silently (shell=False, CREATE_NO_WINDOW) with timeout & cancellation."""
    cwd.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        args,
        cwd=str(cwd),
        stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    if register_pid:
        register_pid(proc.pid)

    stdout_lines: list[str] = []
    stderr_lines: list[str] = []

    def _pump(stream, bucket: list[str], stream_name: str) -> None:
        if stream is None:
            return
        try:
            for line in iter(stream.readline, ""):
                bucket.append(line)
                if on_line:
                    on_line(stream_name, line.rstrip("\r\n"))
        finally:
            stream.close()

    t_out = threading.Thread(target=_pump, args=(proc.stdout, stdout_lines, "stdout"), daemon=True)
    t_err = threading.Thread(target=_pump, args=(proc.stderr, stderr_lines, "stderr"), daemon=True)
    t_out.start()
    t_err.start()

    if stdin_text is not None and proc.stdin is not None:
        try:
            proc.stdin.write(stdin_text)
            proc.stdin.close()
        except BrokenPipeError:
            pass

    timed_out = False
    deadline = time.monotonic() + timeout
    while proc.poll() is None:
        if cancel_event and cancel_event.is_set():
            kill_process_tree(proc.pid)
            break
        if time.monotonic() >= deadline:
            timed_out = True
            kill_process_tree(proc.pid)
            break
        time.sleep(0.05)

    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    t_out.join(timeout=5)
    t_err.join(timeout=5)

    if register_pid:
        register_pid(None)

    return ProcessResult(
        args=args,
        cwd=str(cwd),
        returncode=proc.returncode if proc.returncode is not None else -1,
        timed_out=timed_out,
        elapsed_sec=round(time.perf_counter() - t0, 3),
        stdout="".join(stdout_lines),
        stderr="".join(stderr_lines),
    )


def validate_formchk_args(exe: Path, chk_path: Path, fchk_path: Path) -> list[str]:
    """Enforce Windows G16W formchk safety invariants (NO leading '-' flags, output != input)."""
    chk_res = chk_path.resolve()
    fchk_res = fchk_path.resolve()
    if chk_res == fchk_res:
        raise ValueError("Refusing to overwrite source .chk file with formchk output.")
    args = [str(exe), str(chk_res), str(fchk_res)]
    if len(args) != 3 or any(a.startswith("-") for a in args[1:]):
        raise ValueError(f"Unsafe formchk arguments rejected: {args}")
    return args


def run_formchk(
    chk_path: Path,
    output_fchk: Path,
    cfg: EngineConfig,
    *,
    save_copy_beside_source: bool = False,
    on_line: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
    register_pid: Callable[[int | None], None] | None = None,
) -> dict:
    """Convert .chk to .fchk silently with strict 2-arg syntax and x64 -> x86 fallback."""
    resolved = cfg.resolve_g16_utilities()
    if not chk_path.is_file():
        raise FileNotFoundError(f"Checkpoint file not found: {chk_path}")

    candidates: list[tuple[str, Path]] = []
    if resolved.formchk_exe and Path(resolved.formchk_exe).is_file():
        candidates.append(("x64", Path(resolved.formchk_exe)))
    if resolved.formchk32_exe and Path(resolved.formchk32_exe).is_file():
        candidates.append(("x86", Path(resolved.formchk32_exe)))
    if not candidates:
        raise RuntimeError("No Gaussian formchk executable configured.")

    output_fchk.parent.mkdir(parents=True, exist_ok=True)
    if output_fchk.exists():
        output_fchk.unlink()

    src_sha_before = sha256_file(chk_path)
    last_res: ProcessResult | None = None
    arch_used = ""

    for arch, exe in candidates:
        args = validate_formchk_args(exe, chk_path, output_fchk)
        res = run_silent_process(
            args,
            cwd=output_fchk.parent,
            timeout=120,
            on_line=on_line,
            cancel_event=cancel_event,
            register_pid=register_pid,
        )
        last_res = res
        arch_used = arch
        if res.returncode == 0 and output_fchk.is_file() and output_fchk.stat().st_size > 0:
            break

    src_sha_after = sha256_file(chk_path)
    if src_sha_before != src_sha_after:
        raise RuntimeError(f"Integrity violation: source .chk changed during conversion: {chk_path}")

    required_markers = ("Number of atoms", "Number of basis functions", "Alpha MO coefficients")
    if last_res is None or last_res.returncode != 0 or not output_fchk.is_file():
        tail = last_res.stdout.splitlines()[-5:] if last_res else []
        raise RuntimeError(f"formchk failed (rc={last_res.returncode if last_res else -1}): {' | '.join(tail)}")

    content = output_fchk.read_text(encoding="latin-1", errors="ignore")
    missing = [m for m in required_markers if m not in content]
    if missing:
        raise RuntimeError(f"Converted .fchk missing required sections: {missing}")

    beside_path: str | None = None
    if save_copy_beside_source:
        dst = chk_path.with_suffix(".fchk")
        if dst.resolve() != chk_path.resolve():
            shutil.copy2(output_fchk, dst)
            beside_path = str(dst)

    return {
        "fchk_path": str(output_fchk),
        "beside_source_path": beside_path,
        "arch_used": arch_used,
        "elapsed_sec": last_res.elapsed_sec,
        "size_bytes": output_fchk.stat().st_size,
        "sha_unchanged": True,
    }


def write_controlled_settings_ini(cwd: Path, cfg: EngineConfig) -> Path:
    """Write minimal deterministic settings.ini inside an isolated Multiwfn cwd."""
    resolved = cfg.resolve_g16_utilities()
    cwd.mkdir(parents=True, exist_ok=True)
    cg_val = f'"{resolved.cubegen_exe}"' if resolved.cubegen_exe and Path(resolved.cubegen_exe).is_file() else "none"
    fc_val = f'"{resolved.formchk_exe}"' if resolved.formchk_exe and Path(resolved.formchk_exe).is_file() else "none"
    ini_path = cwd / "settings.ini"
    ini_path.write_text(
        f"nthreads= {resolved.nthreads}\n"
        f"isilent= 1\n"
        f"ompstacksize= 400000000\n"
        f"cubegenpath= {cg_val}\n"
        f"formchkpath= {fc_val}\n",
        encoding="utf-8",
    )
    return ini_path


def run_multiwfn(
    cwd: Path,
    input_file: Path,
    commands: list[str],
    cfg: EngineConfig,
    *,
    timeout: int = 180,
    on_line: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
    register_pid: Callable[[int | None], None] | None = None,
) -> ProcessResult:
    """Invoke Multiwfn with isolated settings.ini and stdin line-1 input path delivery."""
    mw_exe = Path(cfg.multiwfn_exe)
    if not mw_exe.is_file():
        raise RuntimeError(f"Multiwfn executable not configured or missing: {mw_exe}")
    if not input_file.is_file():
        raise FileNotFoundError(f"Input file not found: {input_file}")

    write_controlled_settings_ini(cwd, cfg)
    stdin_payload = "\n".join([str(input_file), *commands]) + "\n"
    res = run_silent_process(
        [str(mw_exe)],
        cwd=cwd,
        stdin_text=stdin_payload,
        timeout=timeout,
        on_line=on_line,
        cancel_event=cancel_event,
        register_pid=register_pid,
    )
    (cwd / "multiwfn_stdout.log").write_text(res.stdout, encoding="utf-8")
    if res.stderr:
        (cwd / "multiwfn_stderr.log").write_text(res.stderr, encoding="utf-8")
    return res


CUBEGEN_GRID_NPTS = {"low": 50, "medium": 80, "high": 120}


def run_cubegen_esp_pair(
    cwd: Path,
    fchk_path: Path,
    cfg: EngineConfig,
    *,
    grid_preset: str = "medium",
    timeout: int = 240,
    on_line: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
    register_pid: Callable[[int | None], None] | None = None,
) -> tuple[Path, Path, float]:
    """Generate voxel-matched density_cg.cub & esp_cg.cub using Gaussian cubegen.exe."""
    resolved = cfg.resolve_g16_utilities()
    cg_exe = Path(resolved.cubegen_exe) if resolved.cubegen_exe else None
    if cg_exe is None or not cg_exe.is_file():
        raise RuntimeError("cubegen.exe not configured or missing.")

    npts = CUBEGEN_GRID_NPTS.get(grid_preset, 80)
    cwd.mkdir(parents=True, exist_ok=True)
    dens_cub = cwd / "density_cg.cub"
    esp_cub = cwd / "esp_cg.cub"

    r1 = run_silent_process(
        [str(cg_exe), str(resolved.nthreads), "Density=SCF", str(fchk_path), str(dens_cub), str(npts), "h"],
        cwd=cwd,
        timeout=timeout,
        on_line=on_line,
        cancel_event=cancel_event,
        register_pid=register_pid,
    )
    if r1.returncode != 0 or not dens_cub.is_file():
        raise RuntimeError(f"cubegen Density=SCF failed (rc={r1.returncode}): {r1.stdout[-300:]}")

    r2 = run_silent_process(
        [str(cg_exe), str(resolved.nthreads), "Potential=SCF", str(fchk_path), str(esp_cub), "-1", "h", str(dens_cub)],
        cwd=cwd,
        timeout=timeout,
        on_line=on_line,
        cancel_event=cancel_event,
        register_pid=register_pid,
    )
    if r2.returncode != 0 or not esp_cub.is_file():
        raise RuntimeError(f"cubegen Potential=SCF failed (rc={r2.returncode}): {r2.stdout[-300:]}")

    return dens_cub, esp_cub, round(r1.elapsed_sec + r2.elapsed_sec, 3)
