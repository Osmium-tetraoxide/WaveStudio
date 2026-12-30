# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir spec for WaveStudio backend sidecar (ZERO external BYOB EXEs bundled)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

hidden_imports = [
    "backend",
    "backend.main",
    "backend.mcp_server",
    "backend.services",
    "backend.config",
    "backend.models",
    "backend.core.lifecycle",
    "backend.core.runner",
    "backend.core.camera_sync",
    "backend.core.tasks",
    "backend.core.state",
    "backend.workflows.registry",
    "backend.workflows.parsers",
    "backend.workflows.executor",
    "backend.mesh.cube_io",
    "backend.mesh.isosurface",
    "backend.renderers.vmd_tachyon",
    "backend.composer.background",
    "backend.composer.colorbar",
    "backend.composer.fmo_grid",
    "backend.composer.plot2d",
    "backend.composer.exporters",
    "backend.handoff.blender_kit",
    "matplotlib.backends.backend_svg",
    "matplotlib.backends.backend_pdf",
    "matplotlib.backends.backend_agg",
    "matplotlib.backends.backend_ps",
    "mcubes",
    "mcubes._mcubes",
    "scipy.interpolate",
    "scipy.signal",
    "scipy.spatial",
    "openpyxl",
    "yaml",
    "jinja2",
    "jsonschema",
    "sse_starlette",
    "anyio._backends._asyncio",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]
hidden_imports += collect_submodules("mcp.server")
hidden_imports += collect_submodules("mcp.types")
hidden_imports += collect_submodules("mcp.shared")
hidden_imports += collect_submodules("uvicorn")

datas = [
    (str(ROOT / "schemas"), "schemas"),
]
datas += collect_data_files("jsonschema_specifications")
datas += collect_data_files("matplotlib")

a = Analysis(
    [str(ROOT / "packaging" / "backend_entry.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "PyQt5",
        "PyQt6",
        "PySide6",
        "pytest",
        "IPython",
        "notebook",
        "jupyter",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="wavestudio-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="wavestudio-backend",
)
