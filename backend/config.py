"""BYOB engine path configuration, non-ASCII path warning, and environment probes."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resolve_schemas_dir() -> Path:
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            cand = Path(meipass) / "schemas"
            if cand.is_dir():
                return cand
        cand2 = Path(sys.executable).resolve().parent / "_internal" / "schemas"
        if cand2.is_dir():
            return cand2
        return Path(sys.executable).resolve().parent / "schemas"
    return Path(__file__).resolve().parent.parent / "schemas"


def get_default_user_data_dir() -> Path:
    if is_frozen():
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "WaveStudio"
        return Path.home() / ".wavestudio"
    return Path(__file__).resolve().parent.parent / ".wavestudio"


def get_default_runs_dir() -> Path:
    env_r = os.environ.get("WAVESTUDIO_RUNS_DIR")
    if env_r:
        return Path(env_r)
    return get_default_user_data_dir() / "runs"


PROJECT_ROOT = Path(sys.executable).resolve().parent if is_frozen() else Path(__file__).resolve().parent.parent
SCHEMAS_DIR = resolve_schemas_dir()
DEFAULT_CONFIG_PATH = get_default_user_data_dir() / "config.json"
DEFAULT_RUNS_DIR = get_default_runs_dir()

NON_ASCII_WARNING = "请注意当前路径中存在非英文字符，Multiwfn/VMD 可能会读取失败，建议移至纯英文路径。"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def check_path_warning(path: str) -> str | None:
    """Return warning message iff path contains any non-ASCII character (ord > 127)."""
    if any(ord(ch) > 127 for ch in path):
        return NON_ASCII_WARNING
    return None


def get_pe_arch(path: Path) -> str:
    """Inspect Windows PE header to classify 32-bit vs 64-bit executable."""
    if not path.is_file():
        return "missing"
    try:
        with path.open("rb") as f:
            f.seek(0x3C)
            pe_offset = struct.unpack("<i", f.read(4))[0]
            f.seek(pe_offset + 4)
            machine = struct.unpack("<H", f.read(2))[0]
        return {0x014C: "x86", 0x8664: "x64", 0xAA64: "arm64"}.get(machine, f"unknown(0x{machine:04x})")
    except Exception:
        return "unknown"


class EngineConfig(BaseModel):
    multiwfn_exe: str = ""
    vmd_exe: str = ""
    tachyon_exe: str = ""  # Optional legacy VMD 1.9.3 external Tachyon
    g16w_dir: str = ""
    formchk_exe: str = ""
    formchk32_exe: str = ""
    cubegen_exe: str = ""
    nthreads: int = Field(default_factory=lambda: min(8, os.cpu_count() or 4), ge=1, le=64)
    runs_dir: str = Field(default_factory=lambda: str(get_default_runs_dir()))
    mcp_enabled: bool = True

    def resolve_g16_utilities(self) -> "EngineConfig":
        """Auto-fill formchk/formchk32/cubegen from g16w_dir when unset."""
        updates: dict[str, Any] = {}
        if self.g16w_dir:
            gdir = Path(self.g16w_dir)
            if not self.formchk_exe and (gdir / "formchk.exe").is_file():
                updates["formchk_exe"] = str(gdir / "formchk.exe")
            if not self.formchk32_exe and (gdir / "formchk32.exe").is_file():
                updates["formchk32_exe"] = str(gdir / "formchk32.exe")
            if not self.cubegen_exe and (gdir / "cubegen.exe").is_file():
                updates["cubegen_exe"] = str(gdir / "cubegen.exe")
        return self.model_copy(update=updates) if updates else self


def get_config_path() -> Path:
    env_p = os.environ.get("WAVESTUDIO_CONFIG_PATH")
    return Path(env_p) if env_p else DEFAULT_CONFIG_PATH


def load_config(path: Path | None = None) -> EngineConfig:
    cfg_path = path or get_config_path()
    if cfg_path.is_file():
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg = EngineConfig.model_validate(data).resolve_g16_utilities()
        env_r = os.environ.get("WAVESTUDIO_RUNS_DIR")
        if env_r and not data.get("runs_dir"):
            cfg = cfg.model_copy(update={"runs_dir": env_r})
        return cfg

    # Dev convenience ONLY: bootstrap from probes/local_paths.json when NOT frozen
    if not is_frozen():
        dev_paths = PROJECT_ROOT / "probes" / "local_paths.json"
        if dev_paths.is_file():
            raw = json.loads(dev_paths.read_text(encoding="utf-8"))
            return EngineConfig(
                multiwfn_exe=raw.get("multiwfn_exe", ""),
                vmd_exe=raw.get("vmd_exe", ""),
                g16w_dir=raw.get("g16w_dir", ""),
                formchk_exe=raw.get("formchk_exe", ""),
                formchk32_exe=raw.get("formchk32_exe", ""),
                cubegen_exe=raw.get("cubegen_exe", ""),
            ).resolve_g16_utilities()

    return EngineConfig()


def save_config(cfg: EngineConfig, path: Path | None = None) -> Path:
    cfg_path = path or get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    resolved = cfg.resolve_g16_utilities()
    cfg_path.write_text(resolved.model_dump_json(indent=2), encoding="utf-8")
    return cfg_path


def probe_engines(cfg: EngineConfig) -> dict[str, Any]:
    """Non-destructive probe of configured BYOB engines."""
    resolved = cfg.resolve_g16_utilities()
    mw = Path(resolved.multiwfn_exe) if resolved.multiwfn_exe else None
    vmd = Path(resolved.vmd_exe) if resolved.vmd_exe else None
    fc64 = Path(resolved.formchk_exe) if resolved.formchk_exe else None
    fc32 = Path(resolved.formchk32_exe) if resolved.formchk32_exe else None
    cg = Path(resolved.cubegen_exe) if resolved.cubegen_exe else None
    tach = Path(resolved.tachyon_exe) if resolved.tachyon_exe else None

    vmd_ok = bool(vmd and vmd.is_file())
    vmd_renderer = "missing"
    vmd_version = None
    if vmd_ok and vmd is not None:
        # VMD 2.0 on Windows requires `-e <script.tcl>` (piping stdin to `-dispdev text` can time out)
        import tempfile
        tmp_tcl: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".tcl", delete=False, encoding="utf-8") as tf:
                tf.write('puts "VS_VER=[vmdinfo version]"\nputs "VS_REND=[render list]"\nquit\n')
                tmp_tcl = Path(tf.name)
            proc = subprocess.run(
                [str(vmd), "-dispdev", "text", "-e", str(tmp_tcl)],
                cwd=str(vmd.parent),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
                timeout=15,
            )
            out = proc.stdout
            for line in out.splitlines():
                if line.startswith("VS_VER="):
                    vmd_version = line.split("=", 1)[1].strip()
                if line.startswith("VS_REND="):
                    renderers = line.split("=", 1)[1].split()
                    if "TachyonInternal" in renderers:
                        vmd_renderer = "vmd_tachyon_internal"
                    elif "Tachyon" in renderers:
                        vmd_renderer = "vmd_tachyon_external"
        except Exception:
            vmd_renderer = "unknown"
        finally:
            if tmp_tcl is not None and tmp_tcl.exists():
                tmp_tcl.unlink(missing_ok=True)

    return {
        "multiwfn_ok": bool(mw and mw.is_file()),
        "multiwfn_arch": get_pe_arch(mw) if mw else "missing",
        "vmd_ok": vmd_ok,
        "vmd_arch": get_pe_arch(vmd) if vmd else "missing",
        "vmd_version": vmd_version,
        "vmd_renderer": vmd_renderer,
        "tachyon_external_ok": bool(tach and tach.is_file()),
        "formchk_ok": bool(fc64 and fc64.is_file()),
        "formchk_arch": get_pe_arch(fc64) if fc64 else "missing",
        "formchk32_ok": bool(fc32 and fc32.is_file()),
        "cubegen_ok": bool(cg and cg.is_file()),
        "cubegen_arch": get_pe_arch(cg) if cg else "missing",
    }
