"""PyInstaller entry point for WaveStudio onedir Python sidecar."""

from __future__ import annotations

import multiprocessing
import sys


def main() -> None:
    multiprocessing.freeze_support()
    from backend.main import main as backend_main
    backend_main()


if __name__ == "__main__":
    main()
