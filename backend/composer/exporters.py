"""Table exporters (CSV, Excel .xlsx, LaTeX booktabs) and citations.bib generator."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from backend.workflows.registry import get_citations_bibtex


def _latex_escape(val: Any) -> str:
    s = str(val)
    for old, new in [("\\", r"\textbackslash{}"), ("_", r"\_"), ("%", r"\%"), ("&", r"\&"), ("#", r"\#")]:
        s = s.replace(old, new)
    return s


def export_table(
    rows: list[dict[str, Any]],
    out_path: Path,
    *,
    fmt: str = "csv",
    columns: list[str] | None = None,
    caption: str = "WaveStudio Analysis Results",
) -> tuple[Path, str]:
    """Export structured rows to CSV, XLSX, or LaTeX booktabs; return (path, text_preview)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cols = columns or (list(rows[0].keys()) if rows else [])

    if fmt == "csv":
        with out_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
        preview = out_path.read_text(encoding="utf-8-sig")[:1500]
        return out_path, preview

    if fmt == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "Results"
        ws.append(cols)
        for r in rows:
            ws.append([r.get(c, "") for c in cols])
        wb.save(out_path)
        return out_path, f"Saved {len(rows)} rows x {len(cols)} cols to {out_path.name}"

    if fmt == "latex":
        align = "l" + "r" * max(len(cols) - 1, 0)
        lines = [
            r"\begin{table}[htbp]",
            r"  \centering",
            f"  \\caption{{{_latex_escape(caption)}}}",
            f"  \\begin{{tabular}}{{{align}}}",
            r"    \toprule",
            "    " + " & ".join(_latex_escape(c) for c in cols) + r" \\",
            r"    \midrule",
        ]
        for r in rows:
            vals = []
            for c in cols:
                v = r.get(c, "")
                vals.append(f"{v:.4f}" if isinstance(v, float) else _latex_escape(v))
            lines.append("    " + " & ".join(vals) + r" \\")
        lines.extend([
            r"    \bottomrule",
            r"  \end{tabular}",
            r"\end{table}",
        ])
        text = "\n".join(lines) + "\n"
        out_path.write_text(text, encoding="utf-8")
        return out_path, text

    raise ValueError(f"Unsupported table export format: {fmt}")


def export_citations_bib(citation_keys: list[str], out_path: Path) -> tuple[Path, str]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bib = get_citations_bibtex(citation_keys)
    out_path.write_text(bib, encoding="utf-8")
    return out_path, bib
