"""Probe 2: Multiwfn 3.8(dev) controlled settings.ini + Modules 1, 2, and 6 verification."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_PATHS = json.loads((ROOT / "probes" / "local_paths.json").read_text(encoding="utf-8"))
OUT_DIR = ROOT / "probes" / "out" / "02_multiwfn"
FCHK_DIR = ROOT / "probes" / "out" / "01_formchk"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

MW_EXE = Path(LOCAL_PATHS["multiwfn_exe"])
CUBEGEN_EXE = Path(LOCAL_PATHS["cubegen_exe"])
FORMCHK_EXE = Path(LOCAL_PATHS["formchk_exe"])
NTHREADS = min(8, os.cpu_count() or 4)


def write_controlled_settings(cwd: Path, use_cubegen: bool = True) -> Path:
    cwd.mkdir(parents=True, exist_ok=True)
    ini_path = cwd / "settings.ini"
    cubegen_val = f'"{CUBEGEN_EXE}"' if use_cubegen else "none"
    content = (
        f"nthreads= {NTHREADS}\n"
        f"isilent= 1\n"
        f"ompstacksize= 400000000\n"
        f'cubegenpath= {cubegen_val}\n'
        f'formchkpath= "{FORMCHK_EXE}"\n'
    )
    ini_path.write_text(content, encoding="utf-8")
    return ini_path


def run_multiwfn(
    cwd: Path,
    input_file: Path | None,
    commands: list[str],
    *,
    use_cli_arg: bool = True,
    use_set_flag: bool = True,
    timeout: int = 90,
) -> dict:
    ini_path = write_controlled_settings(cwd, use_cubegen=True)
    args = [str(MW_EXE)]
    if use_set_flag:
        # Note: in Multiwfn 3.8(dev), passing -set as arg1 triggers "unable to find input file in argument"
        # while reading settings.ini from cwd still works cleanly. Test arg order: input_file first when CLI is used.
        if input_file is not None and use_cli_arg:
            args.append(str(input_file))
        args.extend(["-set", str(ini_path)])
    elif input_file is not None and use_cli_arg:
        args.append(str(input_file))

    stdin_lines = []
    if input_file is not None and not use_cli_arg:
        stdin_lines.append(str(input_file))
    stdin_lines.extend(commands)
    stdin_payload = "\n".join(stdin_lines) + "\n"

    t0 = time.perf_counter()
    proc = subprocess.Popen(
        args,
        cwd=str(cwd),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(input=stdin_payload, timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.kill()
        stdout, stderr = proc.communicate()
    elapsed = time.perf_counter() - t0

    (cwd / "multiwfn_stdout.log").write_text(stdout, encoding="utf-8")
    if stderr:
        (cwd / "multiwfn_stderr.log").write_text(stderr, encoding="utf-8")

    files = sorted(
        f.name for f in cwd.iterdir()
        if f.is_file() and f.name not in {"settings.ini", "multiwfn_stdout.log", "multiwfn_stderr.log"}
    )
    thread_match = re.search(r"Number of parallel threads:\s*(\d+)", stdout)
    return {
        "args": args,
        "commands": commands,
        "returncode": proc.returncode,
        "timed_out": timed_out,
        "elapsed_sec": round(elapsed, 3),
        "threads_reported": int(thread_match.group(1)) if thread_match else None,
        "cubegen_invoked": ("cubegen" in stdout.lower()) and ("running" in stdout.lower() or "invoking" in stdout.lower()),
        "files_created": files,
        "stdout": stdout,
        "stderr": stderr,
    }


def parse_homo_lumo(stdout: str) -> dict:
    info = {}
    m_occ = re.search(r"Orbital\s+(\d+)\s+is\s+HOMO,\s+energy:\s*([-\d.]+)\s*a\.u\.\s*([-\d.]+)\s*eV", stdout)
    if m_occ:
        info["homo_index"] = int(m_occ.group(1))
        info["homo_au"] = float(m_occ.group(2))
        info["homo_ev"] = float(m_occ.group(3))
    m_vir = re.search(r"Orbital\s+(\d+)\s+is\s+LUMO,\s+energy:\s*([-\d.]+)\s*a\.u\.\s*([-\d.]+)\s*eV", stdout)
    if m_vir:
        info["lumo_index"] = int(m_vir.group(1))
        info["lumo_au"] = float(m_vir.group(2))
        info["lumo_ev"] = float(m_vir.group(3))
    m_gap = re.search(r"HOMO-LUMO gap:\s*([-\d.]+)\s*a\.u\.\s*([-\d.]+)\s*eV", stdout)
    if m_gap:
        info["gap_au"] = float(m_gap.group(1))
        info["gap_ev"] = float(m_gap.group(2))
    return info


def parse_esp_summary(stdout: str) -> dict:
    info = {}
    patterns = {
        "overall_area_bohr2": r"Overall surface area:\s*([-\d.]+)\s*Bohr\^2",
        "overall_area_ang2": r"Overall surface area:.*?\(\s*([-\d.]+)\s*Angstrom\^2\)",
        "volume_ang3": r"Volume:\s*([-\d.]+)\s*Bohr\^3\s*\(\s*([-\d.]+)\s*Angstrom\^3\)",
        "min_val_kcal": r"Minimal value:\s*([-\d.]+)\s*kcal/mol",
        "max_val_kcal": r"Maximal value:\s*([-\d.]+)\s*kcal/mol",
        "overall_avg_kcal": r"Overall average value:\s*([-\d.]+)\s*kcal/mol",
        "pos_avg_kcal": r"Positive average value:\s*([-\d.]+)\s*kcal/mol",
        "neg_avg_kcal": r"Negative average value:\s*([-\d.]+)\s*kcal/mol",
        "overall_var_kcal2": r"Overall variance.*?:\s*([-\d.]+)\s*\(kcal/mol\)\^2",
        "balance_nu": r"Balance of charges \(nu\):\s*([-\d.]+)",
        "pi_kcal": r"Internal charge separation \(Pi\):\s*([-\d.]+)\s*kcal/mol",
        "mpi_kcal": r"Molecular polarity index \(MPI\):\s*([-\d.]+)\s*kcal/mol",
    }
    for k, pat in patterns.items():
        m = re.search(pat, stdout)
        if m:
            info[k] = float(m.group(2) if k == "volume_ang3" else m.group(1))
    return info


def summarize_result(res: dict) -> dict:
    return {k: v for k, v in res.items() if k not in {"stdout", "stderr"}}


def main() -> int:
    ben_fchk = FCHK_DIR / "ben-sp.fchk"
    tda_out = Path(LOCAL_PATHS["test_data"]["tdaweisuan_out"])
    yixianan_out = Path(LOCAL_PATHS["test_data"]["yixianan_out"])
    assert ben_fchk.exists(), f"Missing {ben_fchk}; run 01_probe_formchk.py first"

    report: dict = {"expected_nthreads": NTHREADS}

    # --- 2a. Module 1: HOMO/LUMO cube + PDB export on ben-sp.fchk ---
    # 100 -> 2 -> 1 (export PDB -> ben.pdb), then 0 (return), then 5 -> 4 -> h -> 2 -> 2 (export MOvalue.cub)
    cwd_2a = OUT_DIR / "2a_module1_homo"
    if cwd_2a.exists():
        for p in cwd_2a.iterdir():
            if p.is_file():
                p.unlink()
    res_2a = run_multiwfn(
        cwd_2a,
        ben_fchk,
        [
            "100", "2", "1", "ben.pdb", "0",     # export PDB & return to main menu
            "5", "4", "h", "2", "2", "0", "q",   # HOMO cube (medium grid) & quit
        ],
        use_cli_arg=False,
        use_set_flag=False,
    )
    homo_info = parse_homo_lumo(res_2a["stdout"])
    s2a = summarize_result(res_2a)
    s2a["homo_lumo"] = homo_info
    report["2a_module1_homo"] = s2a
    print(
        f"[2a] rc={s2a['returncode']} timeout={s2a['timed_out']} "
        f"threads={s2a['threads_reported']} time={s2a['elapsed_sec']}s "
        f"files={s2a['files_created']} homo_lumo={homo_info}"
    )

    # --- 2b. Module 2: ESP surface analysis + surfanalysis.pdb/txt + surf.cub + mapfunc.cub ---
    cwd_2b = OUT_DIR / "2b_module2_esp"
    if cwd_2b.exists():
        for p in cwd_2b.iterdir():
            if p.is_file():
                p.unlink()
    # 12 -> 0 (quantitative surface analysis; auto-uses cubegen!)
    # -> 1 (surfanalysis.txt) -> 2 (surfanalysis.pdb) -> -2 (surf.cub) -> -1 -> -1 -> q
    # Note: matched ESP grid (mapfunc.cub) is generated via cubegen.exe directly (orders of magnitude faster than Multiwfn option 13).
    res_2b = run_multiwfn(
        cwd_2b,
        ben_fchk,
        [
            "12", "0", "1", "2", "-2",
            "-1", "-1", "q",
        ],
        use_cli_arg=False,
        use_set_flag=False,
        timeout=120,
    )
    esp_info = parse_esp_summary(res_2b["stdout"])
    s2b = summarize_result(res_2b)
    s2b["esp_summary"] = esp_info
    s2b["cubegen_lines"] = [
        ln.strip() for ln in res_2b["stdout"].splitlines()
        if "cubegen" in ln.lower()
    ][:10]
    report["2b_module2_esp"] = s2b
    print(
        f"[2b] rc={s2b['returncode']} timeout={s2b['timed_out']} "
        f"threads={s2b['threads_reported']} time={s2b['elapsed_sec']}s "
        f"cubegen_invoked={s2b['cubegen_invoked']} files={s2b['files_created']} esp={esp_info}"
    )

    # --- 2c. Module 6a: UV-Vis on spaced filename "tdaweisuan 10.out" ---
    cwd_2c_cli = OUT_DIR / "2c_module6_uvvis_cli"
    if cwd_2c_cli.exists():
        for p in cwd_2c_cli.iterdir():
            if p.is_file():
                p.unlink()
    res_2c_cli = run_multiwfn(
        cwd_2c_cli,
        tda_out,
        ["11", "3", "2", "-3", "q"],
        use_cli_arg=True,
        use_set_flag=True,
    )
    s2c_cli = summarize_result(res_2c_cli)
    report["2c_module6_uvvis_cli"] = s2c_cli
    print(
        f"[2c-cli] rc={s2c_cli['returncode']} timeout={s2c_cli['timed_out']} "
        f"threads={s2c_cli['threads_reported']} time={s2c_cli['elapsed_sec']}s files={s2c_cli['files_created']}"
    )

    cwd_2c_stdin = OUT_DIR / "2c_module6_uvvis_stdin"
    if cwd_2c_stdin.exists():
        for p in cwd_2c_stdin.iterdir():
            if p.is_file():
                p.unlink()
    res_2c_stdin = run_multiwfn(
        cwd_2c_stdin,
        tda_out,
        ["11", "3", "2", "-3", "q"],
        use_cli_arg=False,
        use_set_flag=False,
    )
    s2c_stdin = summarize_result(res_2c_stdin)
    report["2c_module6_uvvis_stdin"] = s2c_stdin
    print(
        f"[2c-stdin] rc={s2c_stdin['returncode']} timeout={s2c_stdin['timed_out']} "
        f"threads={s2c_stdin['threads_reported']} time={s2c_stdin['elapsed_sec']}s files={s2c_stdin['files_created']}"
    )

    # --- 2d. Module 6b: IR spectrum on yixianan.out + TDOS on ben-sp.fchk ---
    cwd_2d_ir = OUT_DIR / "2d_module6_ir"
    if cwd_2d_ir.exists():
        for p in cwd_2d_ir.iterdir():
            if p.is_file():
                p.unlink()
    res_2d_ir = run_multiwfn(
        cwd_2d_ir,
        yixianan_out,
        ["11", "1", "2", "-3", "q"],
        use_cli_arg=False,
        use_set_flag=False,
    )
    s2d_ir = summarize_result(res_2d_ir)
    report["2d_module6_ir"] = s2d_ir
    print(
        f"[2d-ir] rc={s2d_ir['returncode']} timeout={s2d_ir['timed_out']} "
        f"threads={s2d_ir['threads_reported']} time={s2d_ir['elapsed_sec']}s files={s2d_ir['files_created']}"
    )

    cwd_2d_dos = OUT_DIR / "2d_module6_dos"
    if cwd_2d_dos.exists():
        for p in cwd_2d_dos.iterdir():
            if p.is_file():
                p.unlink()
    # 10 (DOS) -> -3 (orginfo.txt) -> 0 (compute TDOS) -> 3 (export DOS curve & line txt) -> 0 -> -10 -> q
    res_2d_dos = run_multiwfn(
        cwd_2d_dos,
        ben_fchk,
        ["10", "-3", "0", "3", "0", "-10", "q"],
        use_cli_arg=False,
        use_set_flag=False,
    )
    s2d_dos = summarize_result(res_2d_dos)
    report["2d_module6_dos"] = s2d_dos
    print(
        f"[2d-dos] rc={s2d_dos['returncode']} timeout={s2d_dos['timed_out']} "
        f"time={s2d_dos['elapsed_sec']}s files={s2d_dos['files_created']}"
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "probe_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
