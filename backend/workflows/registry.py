"""Read-only loader for schemas/workflows.yaml and citation generator."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from backend.config import SCHEMAS_DIR


@lru_cache(maxsize=1)
def load_workflows_spec() -> dict[str, Any]:
    return yaml.safe_load((SCHEMAS_DIR / "workflows.yaml").read_text(encoding="utf-8"))


def get_workflow_def(workflow_id: str) -> dict[str, Any]:
    spec = load_workflows_spec()
    wf = spec["workflows"].get(workflow_id)
    if wf is None:
        raise KeyError(f"Unknown workflow_id: {workflow_id}")
    return wf


def get_active_workflow_ids() -> list[str]:
    spec = load_workflows_spec()
    return [k for k, v in spec["workflows"].items() if v.get("status") == "active"]


def get_citations_bibtex(keys: list[str]) -> str:
    spec = load_workflows_spec()
    cites = spec["citations"]
    seen: set[str] = set()
    blocks: list[str] = []
    for k in keys:
        if k in seen:
            continue
        seen.add(k)
        entry = cites.get(k)
        if entry:
            blocks.append(entry["bibtex"].strip())
    return "\n\n".join(blocks) + ("\n" if blocks else "")
