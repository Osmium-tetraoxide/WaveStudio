"""Probe 1: Gaussian .chk -> .fchk conversion (Windows G16W strict 2-arg syntax, SHA-256 read-only guard)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_PATHS = json.loads((ROOT / "probes" / "local_paths.json").read_text(encoding="utf-8"))
OUT_DIR = ROOT / "probes" / "out" / "01_formchk"

NON_ASCII_WARNING = "请注意当前路径中存在非英文字符，Multiwfn/VMD 可能会读取失败，建议移至纯英文路径。"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def check_path_warning(path: str) -> str | None:
    """Return warning message iff path contains any non-ASCII character (ord > 127)."""
    if any(ord(ch) > 127 for ch in path):
        return NON_ASCII_WARNING
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def convert_chk_to_fchk(chk_path: Path, fchk_path: Path) -> dict:
    """Convert .chk to .fchk silently via Windows G16W formchk.exe (strict 2-arg syntax)."""
    fchk_path.parent.mkdir(parents=True, exist_ok=True)
    if fchk_path.exists():
        fchk_path.unlink()

    # Safety invariants: never modify source .chk and never pass '-' flags to Windows formchk.exe
    chk_resolved = chk_path.resolve()
    fchk_resolved = fchk_path.resolve()
    assert chk_resolved != fchk_resolved, "Refusing to overwrite input .chk file"
    assert fchk_resolved.is_relative_to(OUT_DIR.resolve()), f"Output must stay inside {OUT_DIR}: {fchk_resolved}"

    src_size_before = chk_path.stat().st_size
    src_sha_before = sha256_file(chk_path)

    candidates = [
        ("x64", Path(LOCAL_PATHS["formchk_exe"])),
        ("x86", Path(LOCAL_PATHS["formchk32_exe"])),
    ]
    attempts = []
    for arch, exe in candidates:
        args = [str(exe), str(chk_resolved), str(fchk_resolved)]
        assert len(args) == 3, "Windows formchk expects strictly 2 positional arguments"
        assert not any(a.startswith("-") for a in args[1:]), f"Flags are forbidden for Windows formchk: {args}"

        t0 = time.perf_counter()
        proc = subprocess.run(
            args,
            cwd=str(fchk_path.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=60,
        )
        dt = time.perf_counter() - t0
        attempts.append({
            "arch": arch,
            "exe": str(exe),
            "args": args,
            "returncode": proc.returncode,
            "elapsed_sec": round(dt, 3),
            "stdout_tail": proc.stdout.strip().splitlines()[-5:],
            "stderr_tail": proc.stderr.strip().splitlines()[-5:],
        })
        if proc.returncode == 0 and fchk_path.exists() and fchk_path.stat().st_size > 0:
            break

    src_size_after = chk_path.stat().st_size
    src_sha_after = sha256_file(chk_path)
    assert src_size_before == src_size_after and src_sha_before == src_sha_after, (
        f"Source file changed unexpectedly: {chk_path}"
    )

    required_markers = [
        "Number of atoms",
        "Number of basis functions",
        "Alpha MO coefficients",
    ]
    present = {}
    if fchk_path.exists() and fchk_path.stat().st_size > 0:
        content = fchk_path.read_text(encoding="latin-1", errors="ignore")
        for m in required_markers:
            present[m] = m in content
    else:
        for m in required_markers:
            present[m] = False

    ok = fchk_path.exists() and fchk_path.stat().st_size > 0 and all(present.values())
    return {
        "input": str(chk_path),
        "source_size_bytes": src_size_before,
        "source_sha256_unchanged": True,
        "source_sha256": src_sha_before,
        "output": str(fchk_path),
        "size_bytes": fchk_path.stat().st_size if fchk_path.exists() else 0,
        "markers": present,
        "ok": ok,
        "attempts": attempts,
    }


def main() -> int:
    # 1. Unit test non-ASCII path warning helper
    cases = [
        (r"e:\chem\calculation\examples\h2o.chk", False),
        (r"e:\chem\calculation\examples\tdaweisuan 10.fch", False),
        (r"e:\桌面\测试\h2o.chk", True),
        (r"e:\chem\乙酰胺.fch", True),
    ]
    for path_str, expect_warn in cases:
        res = check_path_warning(path_str)
        assert (res is not None) == expect_warn, f"Unexpected warning for {path_str}: {res}"
        if expect_warn:
            assert res == NON_ASCII_WARNING
    print("[PASS] check_path_warning unit tests (4/4)")

    # 2. Convert h2o.chk and ben-sp.chk safely
    results = {}
    for key, out_name in [("h2o_chk", "h2o.fchk"), ("ben_sp_chk", "ben-sp.fchk")]:
        src = Path(LOCAL_PATHS["test_data"][key])
        dst = OUT_DIR / out_name
        res = convert_chk_to_fchk(src, dst)
        results[out_name] = res
        status = "PASS" if res["ok"] else "FAIL"
        last = res["attempts"][-1]
        print(
            f"[{status}] {src.name} -> {dst.name} | "
            f"arch={last['arch']} | rc={last['returncode']} | "
            f"time={last['elapsed_sec']}s | size={res['size_bytes']} B | "
            f"sha_unchanged={res['source_sha256_unchanged']} | "
            f"markers={res['markers']}"
        )

    report_path = OUT_DIR / "probe_report.json"
    report_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    all_ok = all(r["ok"] for r in results.values())
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
