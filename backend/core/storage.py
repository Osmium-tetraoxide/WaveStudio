"""Isolated runs/ disk usage summary and safe temporary grid cache cleanup."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

TEMP_EXTS: set[str] = {".cub", ".cube", ".tga", ".dat", ".tmp"}
FINAL_EXTS: set[str] = {".png", ".svg", ".pdf", ".tif", ".tiff", ".tex", ".bib", ".csv", ".xlsx", ".fchk"}


def summarize_runs_dir(runs_dir: Path) -> dict[str, Any]:
    """Compute disk usage statistics inside runs_dir (skips symlinks safely)."""
    root = Path(runs_dir)
    if not root.is_dir():
        return {
            "runs_dir": str(root),
            "total_bytes": 0,
            "total_files": 0,
            "run_folders": 0,
            "temp_grid_bytes": 0,
            "temp_grid_files": 0,
            "final_artifact_bytes": 0,
            "final_artifact_files": 0,
        }

    total_bytes = 0
    total_files = 0
    temp_bytes = 0
    temp_files = 0
    final_bytes = 0
    final_files = 0
    run_folders = sum(1 for p in root.iterdir() if p.is_dir() and not p.is_symlink())

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
        for fname in filenames:
            fp = Path(dirpath) / fname
            if fp.is_symlink():
                continue
            try:
                sz = fp.stat().st_size
            except OSError:
                continue
            ext = fp.suffix.lower()
            total_bytes += sz
            total_files += 1
            if ext in TEMP_EXTS:
                temp_bytes += sz
                temp_files += 1
            elif ext in FINAL_EXTS:
                final_bytes += sz
                final_files += 1

    return {
        "runs_dir": str(root),
        "total_bytes": total_bytes,
        "total_files": total_files,
        "run_folders": run_folders,
        "temp_grid_bytes": temp_bytes,
        "temp_grid_files": temp_files,
        "final_artifact_bytes": final_bytes,
        "final_artifact_files": final_files,
    }


def cleanup_runs_dir(
    runs_dir: Path,
    *,
    older_than_days: int = 7,
    clean_cubes_only: bool = True,
) -> dict[str, Any]:
    """Safely delete expired temporary grids (or all old files) strictly inside runs_dir."""
    root = Path(runs_dir).resolve()
    if not root.is_dir():
        return {"deleted_files": 0, "freed_bytes": 0, "summary": summarize_runs_dir(root)}

    now = time.time()
    cutoff = now - max(0, int(older_than_days)) * 86400.0
    deleted_files = 0
    freed_bytes = 0

    for dirpath, dirnames, filenames in os.walk(root, topdown=False, followlinks=False):
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
        for fname in filenames:
            fp = Path(dirpath) / fname
            if fp.is_symlink():
                continue
            try:
                resolved = fp.resolve()
                if not resolved.is_relative_to(root):
                    continue
                st = fp.stat()
            except OSError:
                continue
            if older_than_days > 0 and st.st_mtime >= cutoff:
                continue
            if clean_cubes_only and fp.suffix.lower() not in TEMP_EXTS:
                continue
            try:
                fp.unlink()
                deleted_files += 1
                freed_bytes += st.st_size
            except OSError:
                continue

        if not clean_cubes_only:
            dp = Path(dirpath)
            if dp != root and not dp.is_symlink():
                try:
                    if not any(dp.iterdir()):
                        dp.rmdir()
                except OSError:
                    pass

    return {
        "deleted_files": deleted_files,
        "freed_bytes": freed_bytes,
        "summary": summarize_runs_dir(root),
    }
