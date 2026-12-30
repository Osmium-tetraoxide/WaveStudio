"""Active workspace ProjectState store, .mwproj persistence, and WS viewport capture bridge."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from jsonschema import Draft202012Validator

from backend.config import SCHEMAS_DIR, check_path_warning
from backend.models import ProjectState, RunRecord, utc_now_iso

_PROJECT_VALIDATOR: Draft202012Validator | None = None


def get_project_validator() -> Draft202012Validator:
    global _PROJECT_VALIDATOR
    if _PROJECT_VALIDATOR is None:
        schema = json.loads((SCHEMAS_DIR / "project.schema.json").read_text(encoding="utf-8"))
        _PROJECT_VALIDATOR = Draft202012Validator(schema)
    return _PROJECT_VALIDATOR


class WorkspaceState:
    """In-memory active project state shared across REST, WebSocket, and FastMCP."""

    def __init__(self) -> None:
        self.project: ProjectState = ProjectState()
        self.active_pdb_path: str | None = None
        self.latest_results_rows: dict[str, list[dict[str, Any]]] = {}
        self._capture_futures: dict[str, asyncio.Future[dict[str, Any]]] = {}

    def snapshot_dict(self) -> dict[str, Any]:
        return self.project.model_dump(mode="json")

    def active_mcp_summary(self) -> dict[str, Any]:
        """Compact workspace snapshot safe for LLM context windows."""
        return {
            "project_id": self.project.project_id,
            "name": self.project.name,
            "source": self.project.source.model_dump(mode="json"),
            "active_pdb_path": self.active_pdb_path,
            "camera": self.project.camera.model_dump(mode="json"),
            "molecule_style": self.project.scene.molecule_style,
            "hidden_atom_indices": self.project.scene.hidden_atom_indices,
            "layers": [l.model_dump(mode="json") for l in self.project.scene.layers],
            "background": self.project.background.model_dump(mode="json"),
            "colorbar": self.project.colorbar.model_dump(mode="json"),
            "render_settings": self.project.render_settings.model_dump(mode="json"),
            "recent_runs": [r.model_dump(mode="json") for r in self.project.runs[-8:]],
        }

    def add_run(self, run: RunRecord) -> None:
        self.project.runs.append(run)
        self.project.updated_at = utc_now_iso()

    def get_run(self, run_id: str) -> RunRecord | None:
        for r in reversed(self.project.runs):
            if r.run_id == run_id:
                return r
        return None

    def save_mwproj(self, path: Path, project: ProjectState | None = None) -> Path:
        target = project or self.project
        target.updated_at = utc_now_iso()
        data = target.model_dump(mode="json", exclude_none=True)
        # Preserve nullable fields required/allowed cleanly
        if "plot_2d" not in data:
            pass
        get_project_validator().validate(data)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        self.project = target
        return path

    def load_mwproj(self, path: Path) -> tuple[ProjectState, list[str], str | None]:
        raw = json.loads(path.read_text(encoding="utf-8"))
        get_project_validator().validate(raw)
        proj = ProjectState.model_validate(raw)
        self.project = proj

        missing: list[str] = []
        for candidate in [proj.source.primary_file, proj.source.converted_fchk, *proj.source.auxiliary_files]:
            if candidate and candidate != "unloaded" and not Path(candidate).exists():
                missing.append(candidate)
        warning = check_path_warning(proj.source.primary_file)
        return proj, missing, warning

    def create_capture_future(self) -> tuple[str, asyncio.Future[dict[str, Any]]]:
        req_id = f"cap_{uuid4().hex[:8]}"
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._capture_futures[req_id] = fut
        return req_id, fut

    def resolve_capture_future(self, req_id: str, payload: dict[str, Any]) -> bool:
        fut = self._capture_futures.pop(req_id, None)
        if fut is not None and not fut.done():
            fut.set_result(payload)
            return True
        return False

    def drop_capture_future(self, req_id: str) -> None:
        self._capture_futures.pop(req_id, None)
