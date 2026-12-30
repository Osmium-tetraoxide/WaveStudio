"""Structured parsers for Multiwfn logs, orginfo.txt, ESP extrema, PDB geometry, and 2D curves."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np

from backend.workflows.registry import load_workflows_spec

# Standard covalent radii (Angstrom) for bond perception
COVALENT_RADII: dict[str, float] = {
    "H": 0.31, "He": 0.28, "Li": 1.28, "Be": 0.96, "B": 0.84, "C": 0.76, "N": 0.71, "O": 0.66, "F": 0.57,
    "Na": 1.66, "Mg": 1.41, "Al": 1.21, "Si": 1.11, "P": 1.07, "S": 1.05, "Cl": 1.02, "Br": 1.20, "I": 1.39,
    "Fe": 1.32, "Co": 1.26, "Ni": 1.24, "Cu": 1.32, "Zn": 1.22, "Ti": 1.60, "Pt": 1.36, "Pd": 1.39, "Au": 1.36,
}

CPK_COLORS: dict[str, str] = {
    "H": "#FFFFFF", "C": "#4A5568", "N": "#3050F8", "O": "#FF2020", "F": "#90E050",
    "P": "#FF8000", "S": "#FFFF30", "Cl": "#1FF01F", "Br": "#A62929", "I": "#940094",
    "Ti": "#BFC2C7", "Fe": "#E06633", "Cu": "#C88033", "Zn": "#7D80B0",
}

AU_TO_EV = 27.211386245988


def parse_multiwfn_boot(stdout: str) -> dict[str, Any]:
    spec = load_workflows_spec()["regex_parsers"]["multiwfn_boot"]
    out: dict[str, Any] = {}
    if m := re.search(spec["threads_reported"], stdout):
        out["threads_reported"] = int(m.group(1))
    if m := re.search(spec["formula"], stdout):
        out["formula"] = m.group(1).strip()
    if m := re.search(spec["total_atoms"], stdout):
        out["atom_count"] = int(m.group(1))
    if m := re.search(spec["molecule_weight_da"], stdout):
        out["molecule_weight_da"] = float(m.group(1))
    if m := re.search(spec["point_group"], stdout):
        out["point_group"] = m.group(1).strip()
    if m := re.search(spec["net_charge"], stdout):
        out["charge"] = float(m.group(1))
    if m := re.search(spec["multiplicity"], stdout):
        out["multiplicity"] = int(m.group(1))
    if m := re.search(spec["basis_functions"], stdout):
        out["basis_functions"] = int(m.group(1))
    if m := re.search(spec["total_energy_au"], stdout):
        out["total_energy_au"] = float(m.group(1))
    if m := re.search(spec["occupied_orbitals_restricted"], stdout):
        out["homo_index"] = int(m.group(1))
        out["lumo_index"] = int(m.group(1)) + 1
    out["cubegen_invoked"] = bool(re.search(spec["cubegen_invoked"], stdout, flags=re.IGNORECASE))
    return out


def parse_orginfo_txt(path: Path) -> dict[str, Any]:
    """Parse Multiwfn `orginfo.txt` (exported from `10 -> -3`) for MO energies and HOMO-LUMO gap."""
    orbitals: list[dict[str, Any]] = []
    if not path.is_file():
        return {"orbitals": orbitals}

    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    # Multiwfn orginfo.txt line 1 is header: "<num_orbitals> <spin_mode>" (e.g. "222 2")
    data_lines = raw_lines[1:] if raw_lines and len(raw_lines[0].split()) == 2 else raw_lines
    for line in data_lines:
        parts = line.split()
        if len(parts) >= 3:
            try:
                energy_au = float(parts[0])
                occ = float(parts[1])
                strength = float(parts[2])
                orbitals.append({
                    "index": len(orbitals) + 1,
                    "energy_au": energy_au,
                    "energy_ev": round(energy_au * AU_TO_EV, 4),
                    "occupation": occ,
                    "strength": strength,
                })
            except ValueError:
                continue

    result: dict[str, Any] = {"orbitals": orbitals}
    occ_orbs = [o for o in orbitals if o["occupation"] > 1e-6]
    vir_orbs = [o for o in orbitals if o["occupation"] <= 1e-6]
    if occ_orbs:
        homo = occ_orbs[-1]
        result["homo_index"] = homo["index"]
        result["homo_energy_au"] = homo["energy_au"]
    if vir_orbs:
        lumo = vir_orbs[0]
        result["lumo_index"] = lumo["index"]
        result["lumo_energy_au"] = lumo["energy_au"]
    if occ_orbs and vir_orbs:
        result["gap_ev"] = round((vir_orbs[0]["energy_au"] - occ_orbs[-1]["energy_au"]) * AU_TO_EV, 4)
    return result


def parse_esp_output(stdout: str) -> dict[str, Any]:
    """Parse Multiwfn module 12 ESP summary metrics and minima/maxima extrema tables."""
    spec = load_workflows_spec()["regex_parsers"]
    summary: dict[str, Any] = {}
    esp_pats = spec["esp_summary"]
    if m := re.search(esp_pats["volume_bohr3_ang3"], stdout):
        summary["volume_bohr3"] = float(m.group(1))
        summary["volume_ang3"] = float(m.group(2))
    if m := re.search(esp_pats["min_val_kcal"], stdout):
        summary["min_val_kcal"] = float(m.group(1))
    if m := re.search(esp_pats["max_val_kcal"], stdout):
        summary["max_val_kcal"] = float(m.group(1))
    if m := re.search(esp_pats["overall_area_bohr2_ang2"], stdout):
        summary["overall_area_bohr2"] = float(m.group(1))
        summary["overall_area_ang2"] = float(m.group(2))
    if m := re.search(esp_pats["positive_area_ang2"], stdout):
        summary["positive_area_ang2"] = float(m.group(1))
    if m := re.search(esp_pats["negative_area_ang2"], stdout):
        summary["negative_area_ang2"] = float(m.group(1))
    if m := re.search(esp_pats["overall_avg_kcal"], stdout):
        summary["overall_avg_kcal"] = float(m.group(1))
    if m := re.search(esp_pats["positive_avg_kcal"], stdout):
        summary["positive_avg_kcal"] = float(m.group(1))
    if m := re.search(esp_pats["negative_avg_kcal"], stdout):
        summary["negative_avg_kcal"] = float(m.group(1))
    if m := re.search(esp_pats["overall_var_kcal2"], stdout):
        summary["overall_var_kcal2"] = float(m.group(1))
    if m := re.search(esp_pats["balance_nu"], stdout):
        summary["balance_nu"] = float(m.group(1))
    if m := re.search(esp_pats["pi_kcal"], stdout):
        summary["pi_kcal"] = float(m.group(1))
    if m := re.search(esp_pats["mpi_kcal"], stdout):
        summary["mpi_kcal"] = float(m.group(1))
    if m := re.search(esp_pats["nonpolar_area_ang2_pct"], stdout):
        summary["nonpolar_area_ang2"] = float(m.group(1))
        summary["nonpolar_pct"] = float(m.group(2))
    if m := re.search(esp_pats["polar_area_ang2_pct"], stdout):
        summary["polar_area_ang2"] = float(m.group(1))
        summary["polar_pct"] = float(m.group(2))

    # Parse extrema rows
    row_re = re.compile(spec["esp_extrema_row"]["row"])
    minima: list[dict[str, Any]] = []
    maxima: list[dict[str, Any]] = []
    section: str | None = None
    for line in stdout.splitlines():
        if "The number of surface minima:" in line:
            section = "min"
            continue
        if "The number of surface maxima:" in line:
            section = "max"
            continue
        if "Summary of surface analysis" in line:
            section = None
            continue
        if section is not None:
            if m := row_re.match(line):
                entry = {
                    "type": "Vs,min" if section == "min" else "Vs,max",
                    "global": m.group(1) == "*",
                    "index": int(m.group(2)),
                    "value_au": float(m.group(3)),
                    "value_ev": float(m.group(4)),
                    "value_kcal": float(m.group(5)),
                    "x": float(m.group(6)),
                    "y": float(m.group(7)),
                    "z": float(m.group(8)),
                }
                (minima if section == "min" else maxima).append(entry)

    return {"summary": summary, "minima": minima, "maxima": maxima}


def parse_pdb_atoms_and_bonds(pdb_path: Path, scale: float = 1.20) -> dict[str, Any]:
    """Read ATOM/HETATM coordinates (Angstrom) from a PDB file and infer covalent bonds."""
    atoms: list[dict[str, Any]] = []
    for line in pdb_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not (line.startswith("ATOM  ") or line.startswith("HETATM")):
            continue
        x = float(line[30:38])
        y = float(line[38:46])
        z = float(line[46:54])
        elem = line[76:78].strip() if len(line) >= 78 else ""
        if not elem:
            name = line[12:16].strip()
            elem = "".join(ch for ch in name if ch.isalpha())[:2]
        elem = elem.capitalize()
        atoms.append({
            "index": len(atoms),
            "element": elem,
            "x": x,
            "y": y,
            "z": z,
            "color_hex": CPK_COLORS.get(elem, "#9CA3AF"),
        })

    bonds: list[dict[str, Any]] = []
    n = len(atoms)
    for i in range(n):
        ai = atoms[i]
        ri = COVALENT_RADII.get(ai["element"], 0.77)
        pi = np.array([ai["x"], ai["y"], ai["z"]], dtype=np.float64)
        for j in range(i + 1, n):
            aj = atoms[j]
            rj = COVALENT_RADII.get(aj["element"], 0.77)
            pj = np.array([aj["x"], aj["y"], aj["z"]], dtype=np.float64)
            dist = float(np.linalg.norm(pi - pj))
            if 0.4 <= dist <= (ri + rj) * scale:
                bonds.append({"a": i, "b": j, "length_ang": round(dist, 4)})
    return {"atoms": atoms, "bonds": bonds}


def parse_xy_txt(path: Path) -> np.ndarray:
    """Load 2-column numeric text file (Multiwfn spectrum/DOS curves & stick lines)."""
    return np.loadtxt(path, dtype=np.float64).reshape(-1, 2)


def parse_hole_electron_output(stdout: str) -> dict[str, Any]:
    """Parse Multiwfn 18 -> 1 Hole-Electron excitation metrics and classify LE/CT/Hybrid."""
    out: dict[str, Any] = {}
    float_pats = {
        "excitation_energy_ev": r"Excitation energy of this state:\s*([+-]?\d+\.\d+)",
        "integral_hole": r"Integral of hole:\s*([+-]?\d+\.\d+)",
        "integral_electron": r"Integral of electron:\s*([+-]?\d+\.\d+)",
        "sr_index": r"Sr index \(integral of Sr function\):\s*([+-]?\d+\.\d+)",
        "d_index_ang": r"D index:\s*([+-]?\d+\.\d+)\s*Angstrom",
        "h_ct_ang": r"H_CT:\s*([+-]?\d+\.\d+)",
        "h_index_ang": r"H index:\s*([+-]?\d+\.\d+)\s*Angstrom",
        "t_index_ang": r"t index:\s*([+-]?\d+\.\d+)\s*Angstrom",
        "hdi": r"Hole delocalization index \(HDI\):\s*([+-]?\d+\.\d+)",
        "edi": r"Electron delocalization index \(EDI\):\s*([+-]?\d+\.\d+)",
    }
    for key, pat in float_pats.items():
        if m := re.search(pat, stdout):
            out[key] = float(m.group(1))

    if m := re.search(
        r"Centroid of hole in X/Y/Z:\s*([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)",
        stdout,
    ):
        out["hole_centroid_ang"] = [float(m.group(1)), float(m.group(2)), float(m.group(3))]
    if m := re.search(
        r"Centroid of electron in X/Y/Z:\s*([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)",
        stdout,
    ):
        out["electron_centroid_ang"] = [float(m.group(1)), float(m.group(2)), float(m.group(3))]

    e_ev = out.get("excitation_energy_ev")
    if isinstance(e_ev, float) and e_ev > 0:
        out["excitation_wavelength_nm"] = round(1239.841984 / e_ev, 2)

    t_idx = out.get("t_index_ang", 0.0)
    d_idx = out.get("d_index_ang", 0.0)
    sr_idx = out.get("sr_index", 0.5)
    if t_idx > 0.0 or (d_idx >= 2.0 and sr_idx < 0.45):
        out["excitation_type"] = "CT (电荷转移)"
    elif d_idx < 1.5 and sr_idx >= 0.55:
        out["excitation_type"] = "LE (局域激发)"
    else:
        out["excitation_type"] = "Hybrid (LE/CT 混合)"
    return out


def parse_charges_output(stdout: str) -> list[dict[str, Any]]:
    """Parse Hirshfeld, ADCH, and CM5 atomic charges from Multiwfn menu 7 stdout."""
    by_idx: dict[int, dict[str, Any]] = {}
    adch_re = re.compile(
        r"Atom:\s*(\d+)\s*([A-Za-z]+)\s+Corrected charge:\s*([+-]?\d+\.\d+)\s+Before:\s*([+-]?\d+\.\d+)"
    )
    cm5_re = re.compile(
        r"Atom:\s*(\d+)\s*([A-Za-z]+)\s+CM5 charge:\s*([+-]?\d+\.\d+)\s+Hirshfeld charge:\s*([+-]?\d+\.\d+)"
    )
    for line in stdout.splitlines():
        if m := adch_re.search(line):
            idx = int(m.group(1))
            row = by_idx.setdefault(idx, {"atom_index": idx, "atom": f"{idx}{m.group(2)}"})
            row["adch"] = float(m.group(3))
            row["hirshfeld"] = float(m.group(4))
        elif m := cm5_re.search(line):
            idx = int(m.group(1))
            row = by_idx.setdefault(idx, {"atom_index": idx, "atom": f"{idx}{m.group(2)}"})
            row["cm5"] = float(m.group(3))
            row.setdefault("hirshfeld", float(m.group(4)))
    return [by_idx[k] for k in sorted(by_idx)]


def parse_mayer_bond_orders(stdout: str, threshold: float = 0.1) -> list[dict[str, Any]]:
    """Parse Mayer bond orders from Multiwfn menu 9 -> 1 stdout."""
    pat = re.compile(
        r"#\s*\d+:\s*(\d+)\(([A-Za-z]+)\s*\)\s+(\d+)\(([A-Za-z]+)\s*\)\s+([+-]?\d+\.\d+)"
    )
    rows: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        if m := pat.search(line):
            bo = float(m.group(5))
            if bo >= threshold:
                idx_a = int(m.group(1))
                idx_b = int(m.group(3))
                rows.append({
                    "atom_a_idx": idx_a - 1,
                    "atom_b_idx": idx_b - 1,
                    "atom_a": f"{idx_a}({m.group(2)})",
                    "atom_b": f"{idx_b}({m.group(4)})",
                    "mayer_bo": round(bo, 6),
                })
    rows.sort(key=lambda r: r["mayer_bo"], reverse=True)
    return rows


def parse_lbo_bond_orders(stdout: str, threshold: float = 0.05) -> list[dict[str, Any]]:
    """Parse Laplacian Bond Order (LBO) from Multiwfn menu 9 -> 8 stdout."""
    pat = re.compile(
        r"#\s*\d+:\s*(\d+)\(([A-Za-z]+)\s*\)\s+(\d+)\(([A-Za-z]+)\s*\):\s*([+-]?\d+\.\d+)"
    )
    rows: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        if m := pat.search(line):
            bo = float(m.group(5))
            if bo >= threshold:
                idx_a = int(m.group(1))
                idx_b = int(m.group(3))
                rows.append({
                    "atom_a_idx": idx_a - 1,
                    "atom_b_idx": idx_b - 1,
                    "atom_a": f"{idx_a}({m.group(2)})",
                    "atom_b": f"{idx_b}({m.group(4)})",
                    "lbo": round(bo, 6),
                })
    rows.sort(key=lambda r: r["lbo"], reverse=True)
    return rows


def parse_nado_output(stdout: str) -> dict[str, Any]:
    """Parse Natural Adaptive Orbital (NAdO) eigenvalues from Multiwfn 9 -> 20 -> 1 stdout."""
    total_bo = 0.0
    eigenvalues: list[float] = []
    lines = stdout.splitlines()
    start_idx: int | None = None
    for i, line in enumerate(lines):
        if m := re.search(r"Eigenvalues of NAdOs:\s*\(sum=\s*([+-]?\d+\.\d+)\s*\)", line):
            total_bo = float(m.group(1))
            start_idx = i + 1
            break
    if start_idx is not None:
        float_re = re.compile(r"^[+-]?\d+\.\d+(?:[Ee][+-]?\d+)?$")
        for line in lines[start_idx:]:
            tokens = line.split()
            if not tokens or not all(float_re.match(tok) for tok in tokens):
                break
            eigenvalues.extend(float(tok) for tok in tokens)

    # Sort by absolute magnitude descending while tracking 1-based orbital index as stored in NAdOs.mwfn
    indexed = list(enumerate(eigenvalues, start=1))
    significant = [(idx, val) for idx, val in indexed if abs(val) >= 0.0005]
    if not significant:
        significant = sorted(indexed, key=lambda x: abs(x[1]), reverse=True)[:20]
    else:
        significant = significant[:20]

    denom = total_bo if abs(total_bo) > 1e-9 else sum(abs(v) for v in eigenvalues) or 1.0
    rows: list[dict[str, Any]] = []
    for idx, val in significant:
        if val >= 0.01:
            character = "Bonding"
        elif val <= -0.01:
            character = "Antibonding"
        else:
            character = "Negligible"
        rows.append({
            "nado_index": idx,
            "eigenvalue": round(val, 5),
            "contrib_pct": round((val / denom) * 100.0, 2),
            "character": character,
        })
    return {"total_bo": round(total_bo, 5), "rows": rows}


BOHR_TO_ANG = 0.529177210903


def _parse_float_safe(val: str) -> float | None:
    s = val.strip()
    if not s or s.lower() in {"nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}:
        return None
    try:
        v = float(s)
        return v if np.isfinite(v) else None
    except ValueError:
        return None


def parse_aim_topology(cpprop_path: Path, *, include_all_non_nuclear: bool = True) -> dict[str, Any]:
    """Parse AIM critical points (BCP/RCP/CCP) + counts + Poincaré-Hopf check from `CPprop.txt`."""
    counts = {"ncp": 0, "bcp": 0, "rcp": 0, "ccp": 0}
    if not cpprop_path.is_file():
        return {"rows": [], "counts": counts, "poincare_hopf_lhs": 0, "poincare_hopf_ok": False}

    text = cpprop_path.read_text(encoding="utf-8", errors="replace")
    blocks = re.split(r"-{8,}\s+CP\s+", text)
    rows: list[dict[str, Any]] = []
    for blk in blocks[1:]:
        head_m = re.match(r"(\d+),\s*Type\s*\(([^)]+)\)", blk)
        if not head_m:
            continue
        cp_idx = int(head_m.group(1))
        cp_type = f"({head_m.group(2).replace(' ', '')})"
        if cp_type == "(3,-3)":
            counts["ncp"] += 1
            continue
        elif cp_type == "(3,-1)":
            counts["bcp"] += 1
        elif cp_type == "(3,+1)":
            counts["rcp"] += 1
            if not include_all_non_nuclear:
                continue
        elif cp_type == "(3,+3)":
            counts["ccp"] += 1
            if not include_all_non_nuclear:
                continue
        else:
            continue

        pos_m = re.search(
            r"Position \(Angstrom\):\s*([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)",
            blk,
        )
        if not pos_m:
            continue

        def _grab(pattern: str) -> float | None:
            mm = re.search(pattern, blk)
            return float(mm.group(1)) if mm else None

        rho = _grab(r"Density of all electrons:\s*([+-]?\d+\.\d+(?:[Ee][+-]?\d+)?)")
        lap = _grab(r"Laplacian of electron density:\s*([+-]?\d+\.\d+(?:[Ee][+-]?\d+)?)")
        g_val = _grab(r"Lagrangian kinetic energy G\(r\):\s*([+-]?\d+\.\d+(?:[Ee][+-]?\d+)?)")
        v_val = _grab(r"Potential energy density V\(r\):\s*([+-]?\d+\.\d+(?:[Ee][+-]?\d+)?)")
        h_val = _grab(r"Energy density E\(r\) or H\(r\):\s*([+-]?\d+\.\d+(?:[Ee][+-]?\d+)?)")
        elf = _grab(r"Electron localization function \(ELF\):\s*([+-]?\d+\.\d+(?:[Ee][+-]?\d+)?)")
        ellip = _grab(r"Ellipticity of electron density:\s*([+-]?\d+\.\d+(?:[Ee][+-]?\d+)?)")

        if cp_type == "(3,+1)":
            btype = "Ring CP"
        elif cp_type == "(3,+3)":
            btype = "Cage CP"
        elif lap is not None and lap < 0.0:
            btype = "Covalent"
        elif h_val is not None and h_val < 0.0:
            btype = "Partial Covalent"
        else:
            btype = "Non-covalent"

        rows.append({
            "cp_index": cp_idx,
            "type": cp_type,
            "cp_type": cp_type,
            "x": round(float(pos_m.group(1)), 5),
            "y": round(float(pos_m.group(2)), 5),
            "z": round(float(pos_m.group(3)), 5),
            "rho_au": round(rho, 6) if rho is not None else None,
            "laplacian_au": round(lap, 6) if lap is not None else None,
            "g_au": round(g_val, 6) if g_val is not None else None,
            "v_au": round(v_val, 6) if v_val is not None else None,
            "h_au": round(h_val, 6) if h_val is not None else None,
            "elf": round(elf, 4) if elf is not None else None,
            "ellipticity": round(ellip, 4) if ellip is not None else None,
            "bond_type": btype,
        })

    order = {"(3,-1)": 0, "(3,+1)": 1, "(3,+3)": 2}
    rows.sort(key=lambda r: (order.get(r["cp_type"], 9), r["cp_index"]))
    ph_lhs = counts["ncp"] - counts["bcp"] + counts["rcp"] - counts["ccp"]
    return {
        "rows": rows,
        "counts": counts,
        "poincare_hopf_lhs": ph_lhs,
        "poincare_hopf_ok": ph_lhs == 1,
    }


def parse_cpprop_bcp(cpprop_path: Path, *, include_all_non_nuclear: bool = True) -> list[dict[str, Any]]:
    """Parse QTAIM critical points from Multiwfn `CPprop.txt`."""
    return parse_aim_topology(cpprop_path, include_all_non_nuclear=include_all_non_nuclear)["rows"]


def parse_aim_paths_txt(paths_txt_path: Path, *, max_pts_per_path: int = 18) -> list[list[list[float]]]:
    """Parse Multiwfn `paths.txt` (Bohr) into downsampled polylines in Angstrom."""
    if not paths_txt_path.is_file():
        return []
    lines = paths_txt_path.read_text(encoding="utf-8", errors="replace").splitlines()
    paths: list[list[list[float]]] = []
    i = 0
    n_lines = len(lines)
    while i < n_lines:
        line = lines[i].strip()
        if line.startswith("Path index:"):
            i += 1
            while i < n_lines and not lines[i].strip():
                i += 1
            if i >= n_lines:
                break
            try:
                count = int(lines[i].strip())
            except ValueError:
                i += 1
                continue
            i += 1
            pts: list[list[float]] = []
            for _ in range(count):
                if i >= n_lines:
                    break
                parts = lines[i].split()
                i += 1
                if len(parts) >= 3:
                    try:
                        pts.append([
                            round(float(parts[0]) * BOHR_TO_ANG, 4),
                            round(float(parts[1]) * BOHR_TO_ANG, 4),
                            round(float(parts[2]) * BOHR_TO_ANG, 4),
                        ])
                    except ValueError:
                        continue
            if len(pts) >= 2:
                if len(pts) > max_pts_per_path:
                    idxs = np.linspace(0, len(pts) - 1, max_pts_per_path).round().astype(int)
                    pts = [pts[int(k)] for k in idxs]
                paths.append(pts)
        else:
            i += 1
    return paths


def parse_cdft_txt(cdft_path: Path) -> dict[str, Any]:
    """Parse Multiwfn 22 -> 2 `CDFT.txt` condensed Fukui/CDD rows and global descriptors."""
    if not cdft_path.is_file():
        return {"rows": [], "global_descriptors": {}}
    lines = cdft_path.read_text(encoding="utf-8", errors="replace").splitlines()
    by_idx: dict[int, dict[str, Any]] = {}
    fukui_re = re.compile(
        r"^\s*(\d+)\(([A-Za-z]+)\s*\)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)"
        r"\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)"
    )
    local_idx_re = re.compile(r"^\s*(\d+)\(([A-Za-z]+)\s*\)\s+(\S+)\s+(\S+)\s*$")

    section: str | None = None
    globals_dict: dict[str, float | None] = {}
    global_pats = {
        "E_N_au": r"^E\(N\):\s*(\S+)\s*Hartree",
        "E_Np1_au": r"^E\(N\+1\):\s*(\S+)\s*Hartree",
        "E_Nm1_au": r"^E\(N-1\):\s*(\S+)\s*Hartree",
        "IP_ev": r"^First vertical IP:.*?([+-]?\d+\.\d+|NaN|Infinity)\s*eV",
        "EA_ev": r"^First vertical EA:.*?([+-]?\d+\.\d+|NaN|Infinity)\s*eV",
        "electronegativity_ev": r"^Mulliken electronegativity:.*?([+-]?\d+\.\d+|NaN|Infinity)\s*eV",
        "chemical_potential_ev": r"^Chemical potential:.*?([+-]?\d+\.\d+|NaN|Infinity)\s*eV",
        "hardness_ev": r"^Hardness.*?:\s*.*?([+-]?\d+\.\d+|NaN|Infinity)\s*eV",
        "softness_ev_inv": r"^Softness:.*?([+-]?\d+\.\d+|NaN|Infinity)\s*eV\^-1",
        "electrophilicity_ev": r"^Electrophilicity index:.*?([+-]?\d+\.\d+|NaN|Infinity)\s*eV",
        "nucleophilicity_ev": r"^Nucleophilicity index:.*?([+-]?\d+\.\d+|NaN|Infinity)\s*eV",
    }

    for line in lines:
        s = line.strip()
        if "Hirshfeld charges, condensed Fukui functions" in line:
            section = "fukui"
            continue
        if "Condensed local electrophilicity/nucleophilicity" in line:
            section = "local_en"
            continue
        if "Condensed local softness" in line:
            section = "softness"
            continue
        if s.startswith("E(N):"):
            section = "global"

        if section == "fukui":
            if m := fukui_re.match(line):
                idx = int(m.group(1))
                by_idx[idx] = {
                    "atom_index": idx,
                    "atom": f"{idx}{m.group(2)}",
                    "q_N": round(float(m.group(3)), 4),
                    "q_Np1": round(float(m.group(4)), 4),
                    "q_Nm1": round(float(m.group(5)), 4),
                    "f_minus": round(float(m.group(6)), 4),
                    "f_plus": round(float(m.group(7)), 4),
                    "f0": round(float(m.group(8)), 4),
                    "cdd": round(float(m.group(9)), 4),
                }
        elif section == "local_en":
            if m := local_idx_re.match(line):
                idx = int(m.group(1))
                if idx in by_idx:
                    ep = _parse_float_safe(m.group(3))
                    nu = _parse_float_safe(m.group(4))
                    by_idx[idx]["electrophilicity"] = round(ep, 5) if ep is not None else None
                    by_idx[idx]["nucleophilicity"] = round(nu, 5) if nu is not None else None
        elif section == "global":
            for key, pat in global_pats.items():
                if m := re.search(pat, s):
                    val = _parse_float_safe(m.group(1))
                    globals_dict[key] = round(val, 4) if val is not None else None

    return {"rows": [by_idx[k] for k in sorted(by_idx)], "global_descriptors": globals_dict}


def parse_ow_cdft_stdout(stdout: str) -> list[dict[str, Any]]:
    """Parse Multiwfn 22 -> 6 orbital-weighted condensed Fukui & DD stdout table."""
    pat = re.compile(
        r"^\s*(\d+)\(([A-Za-z]+)\s*\)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)\s+([+-]?\d+\.\d+)"
    )
    rows: list[dict[str, Any]] = []
    in_table = False
    for line in stdout.splitlines():
        if "OW f+" in line and "OW DD" in line:
            in_table = True
            continue
        if in_table:
            if line.strip().startswith("Sum of orbital weighted"):
                break
            if m := pat.match(line):
                idx = int(m.group(1))
                rows.append({
                    "atom_index": idx,
                    "atom": f"{idx}{m.group(2)}",
                    "f_plus": round(float(m.group(3)), 5),
                    "f_minus": round(float(m.group(4)), 5),
                    "f0": round(float(m.group(5)), 5),
                    "cdd": round(float(m.group(6)), 5),
                })
    return rows


def parse_cohp_output(stdout: str) -> dict[str, Any]:
    """Parse Multiwfn 10 -> -7 -> 1 -> -2 COHP per-orbital rows and ICOHP summary."""
    icohp_ev: float | None = None
    unocc_ev: float | None = None
    if m := re.search(r"Sum of COHP of occupied levels:\s*([+-]?\d+\.\d+)\s*eV", stdout):
        icohp_ev = round(float(m.group(1)), 4)
    if m := re.search(r"Sum of COHP of unoccupied levels:\s*([+-]?\d+\.\d+)\s*eV", stdout):
        unocc_ev = round(float(m.group(1)), 4)

    row_re = re.compile(r"^\s*(\d+)\s+(\d+\.\d+)\s+([+-]?\d+\.\d+)\s+(\S+)\s+([+-]?\d+\.\d+)")
    rows: list[dict[str, Any]] = []
    in_table = False
    for line in stdout.splitlines():
        if "Orb." in line and "-COHP(eV)" in line:
            in_table = True
            continue
        if in_table:
            if line.strip().startswith("Sum of COHP"):
                break
            if m := row_re.match(line):
                rows.append({
                    "orbital": int(m.group(1)),
                    "occupation": float(m.group(2)),
                    "energy_ev": round(float(m.group(3)), 4),
                    "spin": m.group(4),
                    "neg_cohp_ev": round(float(m.group(5)), 5),
                })
    return {"icohp_ev": icohp_ev, "unocc_cohp_ev": unocc_ev, "rows": rows}


def compute_band_centers_from_dos_curve(
    dos_curve_path: Path,
    pdos_labels: list[str],
    *,
    fermi_energy: float | None = None,
    occupied_only: bool = False,
) -> list[dict[str, Any]]:
    """Compute band center ∫ E·PDOS(E) dE / ∫ PDOS(E) dE for each fragment column in `DOS_curve.txt`."""
    if not dos_curve_path.is_file() or not pdos_labels:
        return []
    arr = np.loadtxt(dos_curve_path, dtype=np.float64)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.shape[1] < 4 or arr.shape[0] < 2:
        return []

    _trapz = getattr(np, "trapezoid", None) or np.trapz
    x = arr[:, 0]
    mask = (x <= fermi_energy) if (occupied_only and fermi_energy is not None) else np.ones(len(x), dtype=bool)
    xm = x[mask]
    if len(xm) < 2:
        return []

    results: list[dict[str, Any]] = []
    for i, label in enumerate(pdos_labels):
        col_idx = 3 + i
        if col_idx >= arr.shape[1]:
            break
        ym = arr[mask, col_idx]
        denom = float(_trapz(ym, xm))
        if abs(denom) <= 1e-8:
            results.append({
                "fragment": label,
                "band_center": None,
                "center_minus_ef": None,
                "integral": round(denom, 5),
                "occupied_only": occupied_only,
            })
            continue
        center = float(_trapz(xm * ym, xm) / denom)
        rel = round(center - fermi_energy, 4) if fermi_energy is not None else None
        results.append({
            "fragment": label,
            "band_center": round(center, 4),
            "center_minus_ef": rel,
            "integral": round(denom, 4),
            "occupied_only": occupied_only,
        })
    return results


def _fmt_mo_label(orb_idx: int, homo_index: int | None, spin: str = "") -> str:
    suffix = spin
    if homo_index is None or homo_index < 1:
        return f"#{orb_idx}{suffix}"
    if orb_idx == homo_index:
        return f"H{suffix}"
    if orb_idx < homo_index:
        return f"H-{homo_index - orb_idx}{suffix}"
    if orb_idx == homo_index + 1:
        return f"L{suffix}"
    return f"L+{orb_idx - (homo_index + 1)}{suffix}"


def parse_tddft_excited_states(out_path: Path, homo_index: int | None = None) -> list[dict[str, Any]]:
    """Parse Gaussian TDDFT excited states (S1..Sn) and major MO transitions from .out/.log."""
    if not out_path.is_file():
        return []
    text = out_path.read_text(encoding="utf-8", errors="replace")

    if homo_index is None:
        # Count occupied Alpha orbitals from the last occupied eigenvalue block
        last_occ_count = 0
        cur_count = 0
        in_occ = False
        for line in text.splitlines():
            if "Alpha  occ. eigenvalues --" in line:
                vals = line.split("--", 1)[1].split()
                if not in_occ:
                    cur_count = len(vals)
                    in_occ = True
                else:
                    cur_count += len(vals)
            elif "Alpha virt. eigenvalues --" in line:
                if in_occ:
                    last_occ_count = cur_count
                    in_occ = False
            elif in_occ:
                last_occ_count = cur_count
                in_occ = False
        if last_occ_count > 0:
            homo_index = last_occ_count

    state_re = re.compile(
        r"^\s*Excited State\s+(\d+):\s+(\S+)\s+([+-]?\d+\.\d+)\s*eV\s+([+-]?\d+\.\d+)\s*nm"
        r"\s+f=([+-]?\d+\.\d+)\s+<S\*\*2>=([+-]?\d+\.\d+)"
    )
    trans_re = re.compile(r"^\s*(\d+)([AB]?)\s*->\s*(\d+)([AB]?)\s+([+-]?\d+\.\d+)")

    states: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    cur_trans: list[tuple[float, str]] = []

    def _flush() -> None:
        nonlocal cur, cur_trans
        if cur is None:
            return
        cur_trans.sort(key=lambda item: item[0], reverse=True)
        top = [f"{lbl} ({pct:.1f}%)" for pct, lbl in cur_trans if pct >= 2.0][:3]
        cur["Major Transitions"] = ", ".join(top) if top else (f"{cur_trans[0][1]} ({cur_trans[0][0]:.1f}%)" if cur_trans else "")
        states.append(cur)
        cur = None
        cur_trans = []

    for line in text.splitlines():
        if m := state_re.match(line):
            _flush()
            n = int(m.group(1))
            sym = m.group(2)
            prefix = "T" if "triplet" in sym.lower() else "S"
            cur = {
                "state": f"{prefix}{n}",
                "state_index": n,
                "symmetry": sym,
                "E_exc (eV)": round(float(m.group(3)), 4),
                "λ (nm)": round(float(m.group(4)), 2),
                "f": round(float(m.group(5)), 4),
                "<S**2>": round(float(m.group(6)), 3),
                "Major Transitions": "",
            }
            cur_trans = []
            continue
        if cur is not None:
            if tm := trans_re.match(line):
                o_i, s_i, o_f, s_f, coeff_s = tm.groups()
                coeff = float(coeff_s)
                pct = (coeff * coeff * 100.0) if (s_i or s_f) else (2.0 * coeff * coeff * 100.0)
                lbl = f"{_fmt_mo_label(int(o_i), homo_index, s_i)}→{_fmt_mo_label(int(o_f), homo_index, s_f)}"
                cur_trans.append((pct, lbl))
            elif line.strip().startswith(("SavETr:", "Leave Link", "******")):
                _flush()

    _flush()
    return states


def parse_tmat_txt(tmat_path: Path) -> np.ndarray:
    """Parse Multiwfn `tmat.txt` (1-based `i j val`) into an N×N float64 matrix."""
    raw = np.loadtxt(tmat_path, dtype=np.float64)
    if raw.ndim == 1:
        raw = raw.reshape(1, -1)
    n = int(max(raw[:, 0].max(), raw[:, 1].max()))
    mat = np.zeros((n, n), dtype=np.float64)
    for row in raw:
        i = int(round(row[0])) - 1
        j = int(round(row[1])) - 1
        if 0 <= i < n and 0 <= j < n:
            mat[i, j] = float(row[2])
    return mat


def parse_ifct_output(stdout: str, fragment_labels: list[str]) -> dict[str, Any]:
    """Parse Multiwfn 18 -> 8 Interfragment Charge Transfer (IFCT) stdout summary."""
    n = len(fragment_labels)
    hole_pct: dict[int, float] = {}
    elec_pct: dict[int, float] = {}
    delta_q: dict[int, float] = {}
    intra: dict[int, float] = {}
    mat = np.zeros((n, n), dtype=np.float64)

    contrib_re = re.compile(r"^\s*(\d+)\s+Hole:\s*([+-]?\d+\.\d+)\s*%\s+Electron:\s*([+-]?\d+\.\d+)\s*%")
    var_re = re.compile(r"Variation of population number of fragment\s+(\d+):\s*([+-]?\d+\.\d+)")
    intra_re = re.compile(r"Intrafragment electron redistribution of fragment\s+(\d+):\s*([+-]?\d+\.\d+)")
    trans_re = re.compile(
        r"^\s*(\d+)\s*->\s*(\d+):\s*([+-]?\d+\.\d+)\s+\d+\s*<-\s*\d+:\s*([+-]?\d+\.\d+)\s+Net\s+\d+\s*->\s*\d+:\s*([+-]?\d+\.\d+)"
    )

    transfer_rows: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        if m := contrib_re.match(line):
            idx = int(m.group(1))
            hole_pct[idx] = float(m.group(2))
            elec_pct[idx] = float(m.group(3))
        elif m := var_re.search(line):
            delta_q[int(m.group(1))] = float(m.group(2))
        elif m := intra_re.search(line):
            idx = int(m.group(1))
            val = float(m.group(2))
            intra[idx] = val
            if 1 <= idx <= n:
                mat[idx - 1, idx - 1] = val
        elif m := trans_re.match(line):
            i, j = int(m.group(1)), int(m.group(2))
            q_ij, q_ji, net_ij = float(m.group(3)), float(m.group(4)), float(m.group(5))
            if 1 <= i <= n and 1 <= j <= n:
                mat[i - 1, j - 1] = q_ij
                mat[j - 1, i - 1] = q_ji
                transfer_rows.append({
                    "Item": f"{fragment_labels[i - 1]} → {fragment_labels[j - 1]}",
                    "Hole (%)": None,
                    "Electron (%)": None,
                    "Delta Q": round(net_ij, 5),
                    "Transfer (e)": round(q_ij, 5),
                    "Back-transfer (e)": round(q_ji, 5),
                })

    def _grab_pct(pat: str) -> float | None:
        mm = re.search(pat, stdout)
        return round(float(mm.group(1)), 3) if mm else None

    ct_int = _grab_pct(r"Intrinsic charge transfer percentage,\s*CT\(%\):\s*([+-]?\d+\.\d+)")
    le_int = _grab_pct(r"Intrinsic local excitation percentage,\s*LE\(%\):\s*([+-]?\d+\.\d+)")
    ct_app = _grab_pct(r"Apparent charge transfer percentage,\s*CT\(%\):\s*([+-]?\d+\.\d+)")
    le_app = _grab_pct(r"Apparent local excitation percentage,\s*LE\(%\):\s*([+-]?\d+\.\d+)")

    table_rows: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        table_rows.append({
            "Item": fragment_labels[i - 1],
            "Hole (%)": round(hole_pct.get(i, 0.0), 2),
            "Electron (%)": round(elec_pct.get(i, 0.0), 2),
            "Delta Q": round(delta_q.get(i, 0.0), 5),
            "Transfer (e)": round(intra.get(i, 0.0), 5),
            "Back-transfer (e)": None,
        })
    table_rows.extend(transfer_rows)

    return {
        "matrix": mat,
        "table_rows": table_rows,
        "ct_intrinsic_pct": ct_int,
        "le_intrinsic_pct": le_int,
        "ct_apparent_pct": ct_app,
        "le_apparent_pct": le_app,
    }
