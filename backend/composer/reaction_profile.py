"""Pure-Python publication-grade Reaction Path & IRC Energy Profile composer.

Supports:
- Strict IRC continuous profiles (requires Reactant + IRC log + Product)
- Stepwise electrochemistry / catalysis plateau diagrams (R + optional TS + P)
- Multi-step seamless stitching (IRC+IRC, Plateau+Plateau, Hybrid)
- Embedded Kabsch/PCA-aligned CPK 3D structure thumbnails (strip_top / inline)
- Native SVG / PDF / PNG (300 or 600 DPI) export with zero Multiwfn dependency.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.patches import Circle
import numpy as np
from PIL import Image, ImageDraw

from backend.composer.plot2d import JOURNAL_PRESETS
from backend.config import EngineConfig
from backend.core.camera_sync import (
    auto_frame_camera,
    format_vmd_matrix_tcl,
    project_points_to_camera_2d,
    to_vmd_matrices,
)
from backend.core.runner import run_silent_process
from backend.renderers.vmd_tachyon import _load_label_font, autocrop_rgba, difference_matte
from backend.workflows.parsers import COVALENT_RADII, CPK_COLORS, parse_pdb_atoms_and_bonds

HARTREE_TO_KCAL = 627.5094740631
HARTREE_TO_EV = 27.211386245988
BOHR_TO_ANG = 0.529177210903

ATOMIC_NUM_TO_SYM: dict[int, str] = {
    1: "H", 2: "He", 3: "Li", 4: "Be", 5: "B", 6: "C", 7: "N", 8: "O", 9: "F", 10: "Ne",
    11: "Na", 12: "Mg", 13: "Al", 14: "Si", 15: "P", 16: "S", 17: "Cl", 18: "Ar",
    19: "K", 20: "Ca", 21: "Sc", 22: "Ti", 23: "V", 24: "Cr", 25: "Mn", 26: "Fe",
    27: "Co", 28: "Ni", 29: "Cu", 30: "Zn", 31: "Ga", 32: "Ge", 33: "As", 34: "Se",
    35: "Br", 36: "Kr", 37: "Rb", 38: "Sr", 39: "Y", 40: "Zr", 41: "Nb", 42: "Mo",
    43: "Tc", 44: "Ru", 45: "Rh", 46: "Pd", 47: "Ag", 48: "Cd", 49: "In", 50: "Sn",
    51: "Sb", 52: "Te", 53: "I", 54: "Xe", 55: "Cs", 56: "Ba", 57: "La", 58: "Ce",
    59: "Pr", 60: "Nd", 61: "Pm", 62: "Sm", 63: "Eu", 64: "Gd", 65: "Tb", 66: "Dy",
    67: "Ho", 68: "Er", 69: "Tm", 70: "Yb", 71: "Lu", 72: "Hf", 73: "Ta", 74: "W",
    75: "Re", 76: "Os", 77: "Ir", 78: "Pt", 79: "Au", 80: "Hg", 81: "Tl", 82: "Pb",
    83: "Bi", 84: "Po", 85: "At", 86: "Rn",
}

EXTENDED_COVALENT_RADII: dict[str, float] = {
    **COVALENT_RADII,
    "K": 2.03, "Ca": 1.76, "Sc": 1.70, "V": 1.53, "Cr": 1.39, "Mn": 1.39,
    "Ga": 1.22, "Ge": 1.20, "As": 1.19, "Se": 1.20, "Rb": 2.20, "Sr": 1.95,
    "Y": 1.90, "Zr": 1.75, "Nb": 1.64, "Mo": 1.54, "Ru": 1.46, "Rh": 1.42,
    "Ag": 1.45, "Cd": 1.44, "In": 1.42, "Sn": 1.39, "Sb": 1.39, "Te": 1.38,
    "W": 1.62, "Re": 1.51, "Os": 1.44, "Ir": 1.41, "Hg": 1.32, "Pb": 1.46, "Bi": 1.48,
}

EXTENDED_CPK_COLORS: dict[str, str] = {
    **CPK_COLORS,
    "H": "#F1F5F9", "C": "#4B5563", "N": "#2563EB", "O": "#DC2626", "F": "#22C55E",
    "B": "#F9A8D4", "Si": "#D97706", "P": "#EA580C", "S": "#EAB308", "Cl": "#16A34A",
    "Br": "#991B1B", "I": "#7E22CE", "Li": "#A855F7", "Na": "#7C3AED", "Mg": "#65A30D",
    "Al": "#94A3B8", "K": "#8B5CF6", "Ca": "#4D7C0F", "Cr": "#64748B", "Mn": "#9333EA",
    "Co": "#E11D48", "Ni": "#10B981", "Pd": "#0284C7", "Pt": "#94A3B8", "Au": "#CA8A04",
    "Ag": "#CBD5E1", "Ru": "#0D9488", "Rh": "#0891B2", "Ir": "#1D4ED8", "Mo": "#0F766E",
}

_FLOAT_RE = re.compile(r"[+-]?\d+(?:\.\d+)?(?:[EeDd][+-]?\d+)?")
_SCF_RE = re.compile(r"SCF Done:\s*E\([^)]+\)\s*=\s*([+-]?\d+(?:\.\d+)?(?:[EeDd][+-]?\d+)?)", re.IGNORECASE)
_POINT_RE = re.compile(r"Point Number:\s*(\d+)\s+Path Number:\s*(\d+)")
_RXCOORD_RE = re.compile(r"NET REACTION COORDINATE UP TO THIS POINT\s*=\s*([+-]?\d+(?:\.\d+)?(?:[EeDd][+-]?\d+)?)")
_SUMMARY_ROW_RE = re.compile(r"^\s*\d+\s+([+-]?\d+(?:\.\d+)?(?:[EeDd][+-]?\d+)?)\s+([+-]?\d+(?:\.\d+)?(?:[EeDd][+-]?\d+)?)\s*$")
_ORIENT_HEADER_RE = re.compile(r"^\s*(?:Standard|Input)\s+orientation:\s*$")


def _to_float(token: str) -> float:
    return float(token.replace("D", "E").replace("d", "e"))


def _energy_unit_factor(unit: str) -> float:
    return HARTREE_TO_EV if unit == "eV" else HARTREE_TO_KCAL


def _energy_unit_label(unit: str) -> str:
    return "eV" if unit == "eV" else "kcal/mol"


def _energy_type_symbol(energy_type: str) -> str:
    return {"scf": r"\Delta E", "g": r"\Delta G", "zpe": r"\Delta E_{\mathrm{ZPE}}", "h": r"\Delta H"}.get(
        energy_type, r"\Delta E"
    )


def _barrier_symbol(energy_type: str) -> str:
    return {"scf": r"\Delta E^\ddagger", "g": r"\Delta G^\ddagger", "zpe": r"\Delta E^\ddagger_{\mathrm{ZPE}}", "h": r"\Delta H^\ddagger"}.get(
        energy_type, r"\Delta E^\ddagger"
    )


@dataclass
class StationaryPointData:
    file_path: str
    elements: list[str] = field(default_factory=list)
    coords: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=np.float64))
    scf_au: float | None = None
    zpe_au: float | None = None
    h_au: float | None = None
    g_au: float | None = None
    imag_freqs: list[float] = field(default_factory=list)

    def energy_au(self, energy_type: str) -> tuple[float | None, str | None]:
        """Return (energy_au, warning_if_fallback)."""
        field_map = {"scf": self.scf_au, "zpe": self.zpe_au, "h": self.h_au, "g": self.g_au}
        val = field_map.get(energy_type)
        if val is not None:
            return val, None
        if self.scf_au is not None and energy_type != "scf":
            label = Path(self.file_path).name
            return self.scf_au, f"{label} 缺少 {energy_type.upper()} 热化学数据，已自动回退使用 SCF 电子能。"
        return None, f"{Path(self.file_path).name} 未解析到有效能量。"


@dataclass
class IrcPoint:
    path_num: int
    point_num: int
    rxcoord: float
    energy_au: float
    elements: list[str] = field(default_factory=list)
    coords: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=np.float64))


def _parse_orientation_block(lines: list[str], start_idx: int) -> tuple[list[str], np.ndarray]:
    """Parse a Gaussian Input/Standard orientation table starting at the header line."""
    # Expect header -> ---- -> column header -> column header -> ---- -> rows -> ----
    i = start_idx + 1
    dashes = 0
    while i < len(lines) and dashes < 2:
        if "-----" in lines[i]:
            dashes += 1
        i += 1
    elements: list[str] = []
    coords: list[list[float]] = []
    while i < len(lines):
        line = lines[i]
        if "-----" in line:
            break
        parts = line.split()
        if len(parts) >= 6:
            try:
                z = int(parts[1])
                x, y, zc = float(parts[3]), float(parts[4]), float(parts[5])
                elements.append(ATOMIC_NUM_TO_SYM.get(z, "X"))
                coords.append([x, y, zc])
            except ValueError:
                pass
        i += 1
    arr = np.array(coords, dtype=np.float64) if coords else np.zeros((0, 3), dtype=np.float64)
    return elements, arr


def _parse_gaussian_log_stationary(path: Path) -> StationaryPointData:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    data = StationaryPointData(file_path=str(path))
    last_std: tuple[list[str], np.ndarray] | None = None
    last_inp: tuple[list[str], np.ndarray] | None = None

    for i, line in enumerate(lines):
        if "Standard orientation:" in line:
            elems, coords = _parse_orientation_block(lines, i)
            if len(elems) > 0:
                last_std = (elems, coords)
        elif "Input orientation:" in line:
            elems, coords = _parse_orientation_block(lines, i)
            if len(elems) > 0:
                last_inp = (elems, coords)
        elif "SCF Done:" in line:
            if m := _SCF_RE.search(line):
                data.scf_au = _to_float(m.group(1))
        elif "Sum of electronic and zero-point Energies=" in line:
            toks = _FLOAT_RE.findall(line.split("=", 1)[1])
            if toks:
                data.zpe_au = _to_float(toks[0])
        elif "Sum of electronic and thermal Enthalpies=" in line:
            toks = _FLOAT_RE.findall(line.split("=", 1)[1])
            if toks:
                data.h_au = _to_float(toks[0])
        elif "Sum of electronic and thermal Free Energies=" in line:
            toks = _FLOAT_RE.findall(line.split("=", 1)[1])
            if toks:
                data.g_au = _to_float(toks[0])
        elif line.lstrip().startswith("Frequencies --"):
            for tok in _FLOAT_RE.findall(line.split("--", 1)[1]):
                val = _to_float(tok)
                if val < 0:
                    data.imag_freqs.append(val)

    chosen = last_std or last_inp
    if chosen is not None:
        data.elements, data.coords = chosen
    return data


def _parse_fchk_stationary(path: Path) -> StationaryPointData:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    data = StationaryPointData(file_path=str(path))
    atomic_nums: list[int] = []
    coords_flat: list[float] = []

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("Total Energy"):
            toks = line.split()
            if toks:
                try:
                    data.scf_au = _to_float(toks[-1])
                except ValueError:
                    pass
        elif line.startswith("Atomic numbers") and "N=" in line:
            n = int(line.split("N=")[-1].strip())
            i += 1
            while i < len(lines) and len(atomic_nums) < n:
                atomic_nums.extend(int(t) for t in lines[i].split())
                i += 1
            continue
        elif line.startswith("Current cartesian coordinates") and "N=" in line:
            n = int(line.split("N=")[-1].strip())
            i += 1
            while i < len(lines) and len(coords_flat) < n:
                coords_flat.extend(_to_float(t) for t in lines[i].split())
                i += 1
            continue
        i += 1

    if atomic_nums and len(coords_flat) >= 3 * len(atomic_nums):
        data.elements = [ATOMIC_NUM_TO_SYM.get(z, "X") for z in atomic_nums]
        arr = np.array(coords_flat[: 3 * len(atomic_nums)], dtype=np.float64).reshape(-1, 3)
        data.coords = arr * BOHR_TO_ANG
    return data


def _parse_xyz_stationary(path: Path) -> StationaryPointData:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    data = StationaryPointData(file_path=str(path))
    if len(lines) < 3:
        return data
    try:
        n = int(lines[0].strip())
    except ValueError:
        return data
    comment = lines[1].strip()
    if m := re.search(r"E\s*=\s*([+-]?\d+(?:\.\d+)?(?:[EeDd][+-]?\d+)?)", comment, re.IGNORECASE):
        data.scf_au = _to_float(m.group(1))
    elif m2 := re.fullmatch(r"([+-]?\d+\.\d+(?:[EeDd][+-]?\d+)?)", comment):
        data.scf_au = _to_float(m2.group(1))
    elements: list[str] = []
    coords: list[list[float]] = []
    for line in lines[2 : 2 + n]:
        parts = line.split()
        if len(parts) >= 4:
            sym = parts[0].capitalize()
            if sym.isdigit():
                sym = ATOMIC_NUM_TO_SYM.get(int(sym), "X")
            elements.append(sym)
            coords.append([_to_float(parts[1]), _to_float(parts[2]), _to_float(parts[3])])
    data.elements = elements
    data.coords = np.array(coords, dtype=np.float64) if coords else np.zeros((0, 3), dtype=np.float64)
    return data


def parse_stationary_point(file_path: str | Path) -> StationaryPointData:
    """Parse geometry & energy from Gaussian .out/.log, .fch/.fchk, .xyz, or .pdb."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到量化文件：{path}")
    ext = path.suffix.lower()
    if ext in {".out", ".log"}:
        return _parse_gaussian_log_stationary(path)
    if ext in {".fch", ".fchk"}:
        return _parse_fchk_stationary(path)
    if ext == ".xyz":
        return _parse_xyz_stationary(path)
    if ext == ".pdb":
        topo = parse_pdb_atoms_and_bonds(path)
        elems = [a["element"] for a in topo["atoms"]]
        coords = np.array([[a["x"], a["y"], a["z"]] for a in topo["atoms"]], dtype=np.float64) if topo["atoms"] else np.zeros((0, 3))
        return StationaryPointData(file_path=str(path), elements=elems, coords=coords)
    raise ValueError(f"不支持的驻点文件格式：{ext}（支持 .out/.log/.fch/.fchk/.xyz/.pdb）")


def _parse_single_irc_file(path: Path) -> list[IrcPoint]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    points: list[IrcPoint] = []
    summary_rows: list[tuple[float, float]] = []

    last_elems: list[str] = []
    last_coords: np.ndarray = np.zeros((0, 3), dtype=np.float64)
    last_energy: float | None = None
    in_summary = False
    pending_point: IrcPoint | None = None

    for i, line in enumerate(lines):
        if "Summary of reaction path following" in line:
            in_summary = True
            pending_point = None
            continue

        if in_summary:
            if m := _SUMMARY_ROW_RE.match(line):
                summary_rows.append((_to_float(m.group(1)), _to_float(m.group(2))))
            elif summary_rows and "-----" in line:
                in_summary = False
            continue

        if _ORIENT_HEADER_RE.match(line):
            elems, coords = _parse_orientation_block(lines, i)
            if len(elems) > 0:
                last_elems, last_coords = elems, coords
            continue

        if "SCF Done:" in line:
            if m := _SCF_RE.search(line):
                last_energy = _to_float(m.group(1))
            continue

        if m := _POINT_RE.search(line):
            pt_num = int(m.group(1))
            path_num = int(m.group(2))
            if last_energy is not None:
                rx = 0.0 if pt_num == 0 else 0.0
                pending_point = IrcPoint(
                    path_num=path_num,
                    point_num=pt_num,
                    rxcoord=rx,
                    energy_au=last_energy,
                    elements=list(last_elems),
                    coords=last_coords.copy(),
                )
                points.append(pending_point)
            continue

        if pending_point is not None and "NET REACTION COORDINATE UP TO THIS POINT" in line:
            if m := _RXCOORD_RE.search(line):
                raw_rx = _to_float(m.group(1))
                pending_point.rxcoord = -abs(raw_rx) if pending_point.path_num == 2 else abs(raw_rx)
                pending_point = None

    # Fallback: if inline Point Number markers were missing, use Summary of reaction path following
    if not points and summary_rows:
        base_e = last_energy if last_energy is not None else 0.0
        for idx, (rel_e, rx) in enumerate(summary_rows):
            points.append(
                IrcPoint(
                    path_num=2 if rx < 0 else 1,
                    point_num=idx,
                    rxcoord=rx,
                    energy_au=base_e + rel_e,
                    elements=list(last_elems),
                    coords=last_coords.copy() if len(last_coords) else np.zeros((0, 3)),
                )
            )
    elif points and summary_rows and len(summary_rows) == len(points):
        # Verify zero-rxcoord points (excluding TS) if any happened to miss NET REACTION COORDINATE
        missing_rx = sum(1 for p in points if p.point_num > 0 and abs(p.rxcoord) < 1e-12)
        if missing_rx > 0:
            sorted_pts = sorted(points, key=lambda p: (0 if p.path_num == 2 else 1, -p.point_num if p.path_num == 2 else p.point_num))
            for p, (_, rx) in zip(sorted_pts, summary_rows):
                if p.point_num > 0 and abs(p.rxcoord) < 1e-12:
                    p.rxcoord = rx

    return points


def parse_gaussian_irc(irc_path: str | Path, irc_reverse_path: str | Path | None = None) -> list[IrcPoint]:
    """Parse bidirectional Gaussian IRC (.out/.log), optionally merging a separate reverse path file."""
    p_fwd = Path(irc_path)
    if not p_fwd.is_file():
        raise FileNotFoundError(f"找不到 IRC 文件：{p_fwd}")
    pts = _parse_single_irc_file(p_fwd)

    if irc_reverse_path:
        p_rev = Path(irc_reverse_path)
        if not p_rev.is_file():
            raise FileNotFoundError(f"找不到反向 IRC 文件：{p_rev}")
        rev_pts = _parse_single_irc_file(p_rev)
        for rp in rev_pts:
            if rp.point_num == 0 and any(p.point_num == 0 for p in pts):
                continue
            rp.path_num = 2
            rp.rxcoord = -abs(rp.rxcoord)
            pts.append(rp)

    if not pts:
        raise ValueError(f"无法从 {p_fwd.name} 中解析出任何 IRC 路径点（请确认文件为 Gaussian IRC 输出）。")

    # Sort strictly along reaction coordinate ascending
    pts.sort(key=lambda p: p.rxcoord)
    return pts


def kabsch_align(mobile: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """Return optimal proper-rotation aligned mobile coordinates onto ref."""
    if mobile.shape != ref.shape or len(mobile) == 0:
        return mobile.copy()
    mc = mobile.mean(axis=0)
    rc = ref.mean(axis=0)
    p = mobile - mc
    q = ref - rc
    cov = p.T @ q
    v, _s, wt = np.linalg.svd(cov)
    d = np.linalg.det(v @ wt)
    diag = np.diag([1.0, 1.0, -1.0 if d < 0 else 1.0])
    rot = v @ diag @ wt
    return p @ rot + rc


def kabsch_rmsd(coords_a: np.ndarray, coords_b: np.ndarray) -> float:
    if coords_a.shape != coords_b.shape or len(coords_a) == 0:
        return float("inf")
    aligned = kabsch_align(coords_a, coords_b)
    diff = aligned - coords_b
    return float(np.sqrt(np.mean(np.sum(diff * diff, axis=1))))


def _distance_matrix_score(elems_a: list[str], coords_a: np.ndarray, elems_b: list[str], coords_b: np.ndarray) -> float:
    """Permutation-robust fallback RMSD-like score using sorted interatomic distances by element."""
    if len(elems_a) != len(elems_b) or len(elems_a) == 0:
        return float("inf")
    da = np.linalg.norm(coords_a[:, None, :] - coords_a[None, :, :], axis=-1)
    db = np.linalg.norm(coords_b[:, None, :] - coords_b[None, :, :], axis=-1)
    iu = np.triu_indices(len(elems_a), k=1)
    va = np.sort(da[iu])
    vb = np.sort(db[iu])
    return float(np.sqrt(np.mean((va - vb) ** 2)))


def structure_distance_score(
    elems_a: list[str], coords_a: np.ndarray, elems_b: list[str], coords_b: np.ndarray
) -> float:
    """Compute heavy-atom Kabsch RMSD (fallback to sorted distance-matrix score if atom order differs)."""
    if len(coords_a) == 0 or len(coords_b) == 0 or len(elems_a) != len(elems_b):
        return float("inf")
    heavy_a = [i for i, e in enumerate(elems_a) if e != "H"]
    heavy_b = [i for i, e in enumerate(elems_b) if e != "H"]
    if heavy_a and len(heavy_a) == len(heavy_b):
        sub_ea = [elems_a[i] for i in heavy_a]
        sub_eb = [elems_b[i] for i in heavy_b]
        ca = coords_a[heavy_a]
        cb = coords_b[heavy_b]
        if sub_ea == sub_eb:
            return kabsch_rmsd(ca, cb)
        return _distance_matrix_score(sub_ea, ca, sub_eb, cb)
    if elems_a == elems_b:
        return kabsch_rmsd(coords_a, coords_b)
    return _distance_matrix_score(elems_a, coords_a, elems_b, coords_b)


def verify_and_orient_irc(
    reactant: StationaryPointData,
    irc_points: list[IrcPoint],
    product: StationaryPointData,
    *,
    delta_e_tol_kcal: float = 2.5,
    rmsd_tol_ang: float = 0.45,
) -> tuple[list[IrcPoint], bool, dict[str, Any], list[str]]:
    """Verify IRC endpoints against R/P and auto-flip left-to-right (R -> TS -> P)."""
    p_first = irc_points[0]
    p_last = irc_points[-1]

    def _pair_cost(pt: IrcPoint, sp: StationaryPointData) -> tuple[float, float, float]:
        de = abs((pt.energy_au - sp.scf_au) * HARTREE_TO_KCAL) if sp.scf_au is not None else float("inf")
        rmsd = structure_distance_score(pt.elements, pt.coords, sp.elements, sp.coords)
        # Combined normalized cost for orientation selection
        cost = (rmsd / rmsd_tol_ang if math.isfinite(rmsd) else 50.0) + (de / delta_e_tol_kcal if math.isfinite(de) else 50.0)
        return de, rmsd, cost

    de_r1, rmsd_r1, c_r1 = _pair_cost(p_first, reactant)
    de_p1, rmsd_p1, c_p1 = _pair_cost(p_last, product)
    cost_fwd = c_r1 + c_p1

    de_r2, rmsd_r2, c_r2 = _pair_cost(p_last, reactant)
    de_p2, rmsd_p2, c_p2 = _pair_cost(p_first, product)
    cost_rev = c_r2 + c_p2

    flipped = cost_rev < cost_fwd
    if flipped:
        oriented = [
            IrcPoint(
                path_num=p.path_num,
                point_num=p.point_num,
                rxcoord=-p.rxcoord,
                energy_au=p.energy_au,
                elements=p.elements,
                coords=p.coords,
            )
            for p in reversed(irc_points)
        ]
        de_r, rmsd_r = de_r2, rmsd_r2
        de_p, rmsd_p = de_p2, rmsd_p2
    else:
        oriented = list(irc_points)
        de_r, rmsd_r = de_r1, rmsd_r1
        de_p, rmsd_p = de_p1, rmsd_p1

    r_ok = (math.isfinite(de_r) and de_r <= delta_e_tol_kcal) and (math.isfinite(rmsd_r) and rmsd_r <= rmsd_tol_ang)
    p_ok = (math.isfinite(de_p) and de_p <= delta_e_tol_kcal) and (math.isfinite(rmsd_p) and rmsd_p <= rmsd_tol_ang)

    warnings: list[str] = []
    if not r_ok:
        de_txt = f"{de_r:.2f} kcal/mol" if math.isfinite(de_r) else "未知"
        rmsd_txt = f"{rmsd_r:.3f} Å" if math.isfinite(rmsd_r) else "未知"
        warnings.append(
            f"反应物端校验提示：IRC 起点与 R 文件偏差较大（|ΔE|={de_txt}, RMSD={rmsd_txt}），请确认 IRC 是否收敛至反应物极小值点。"
        )
    if not p_ok:
        de_txt = f"{de_p:.2f} kcal/mol" if math.isfinite(de_p) else "未知"
        rmsd_txt = f"{rmsd_p:.3f} Å" if math.isfinite(rmsd_p) else "未知"
        warnings.append(
            f"产物端校验提示：IRC 终点与 P 文件偏差较大（|ΔE|={de_txt}, RMSD={rmsd_txt}），请确认 IRC 是否收敛至产物极小值点。"
        )

    validation = {
        "flipped": flipped,
        "reactant_ok": r_ok,
        "reactant_delta_e_kcal": round(de_r, 3) if math.isfinite(de_r) else None,
        "reactant_rmsd_ang": round(rmsd_r, 4) if math.isfinite(rmsd_r) else None,
        "product_ok": p_ok,
        "product_delta_e_kcal": round(de_p, 3) if math.isfinite(de_p) else None,
        "product_rmsd_ang": round(rmsd_p, 4) if math.isfinite(rmsd_p) else None,
        "n_points": len(oriented),
    }
    return oriented, flipped, validation, warnings


def _infer_bonds(elements: list[str], coords: np.ndarray, scale: float = 1.22) -> list[tuple[int, int]]:
    bonds: list[tuple[int, int]] = []
    n = len(elements)
    for i in range(n):
        ri = EXTENDED_COVALENT_RADII.get(elements[i], 0.77)
        for j in range(i + 1, n):
            rj = EXTENDED_COVALENT_RADII.get(elements[j], 0.77)
            d = float(np.linalg.norm(coords[i] - coords[j]))
            if 0.35 <= d <= scale * (ri + rj):
                bonds.append((i, j))
    return bonds


def _find_ts_highlight_bonds(
    ts_elems: list[str],
    ts_coords: np.ndarray,
    r_coords: np.ndarray | None,
    p_coords: np.ndarray | None,
) -> list[tuple[int, int]]:
    """Detect forming/breaking bonds at TS relative to R and P."""
    if len(ts_elems) == 0 or r_coords is None or p_coords is None:
        return []
    if r_coords.shape != ts_coords.shape or p_coords.shape != ts_coords.shape:
        return []
    r_bonds = set(_infer_bonds(ts_elems, r_coords, scale=1.22))
    p_bonds = set(_infer_bonds(ts_elems, p_coords, scale=1.22))
    diff = r_bonds ^ p_bonds
    active: list[tuple[int, int]] = []
    for i, j in diff:
        d = float(np.linalg.norm(ts_coords[i] - ts_coords[j]))
        r_sum = EXTENDED_COVALENT_RADII.get(ts_elems[i], 0.77) + EXTENDED_COVALENT_RADII.get(ts_elems[j], 0.77)
        if d <= max(2.9, r_sum * 2.1):
            active.append((i, j))
    return active


def _pca_align(coords: np.ndarray) -> np.ndarray:
    """Center and orient coordinates so the two largest variance axes lie on XY."""
    if len(coords) <= 1:
        return coords.copy()
    centered = coords - coords.mean(axis=0)
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    proj = centered @ vt.T
    if proj.shape[1] < 3:
        pad = np.zeros((proj.shape[0], 3), dtype=np.float64)
        pad[:, : proj.shape[1]] = proj
        return pad
    # Keep right-handed frame
    if np.linalg.det(vt) < 0:
        proj[:, 2] *= -1.0
    return proj


def _lighten(hex_color: str, factor: float = 0.55) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
    return (r + (1 - r) * factor, g + (1 - g) * factor, b + (1 - b) * factor)


def _hex_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def _euler_matrix(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    """Return proper SO(3) rotation matrix Rz @ Ry @ Rx for Euler angles in degrees."""
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    rot_x = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float64)
    rot_y = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    rot_z = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return rot_z @ rot_y @ rot_x


def _orient_coords(
    coords: np.ndarray,
    *,
    reference_coords: np.ndarray | None = None,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> np.ndarray:
    """Align coordinates via Kabsch (if reference matches) or PCA, then apply Euler rotation."""
    if reference_coords is not None and reference_coords.shape == coords.shape:
        aligned = kabsch_align(coords, reference_coords)
    else:
        aligned = _pca_align(coords)
    if any(abs(a) > 1e-6 for a in rot_deg):
        center = aligned.mean(axis=0)
        rot = _euler_matrix(*rot_deg)
        aligned = (aligned - center) @ rot.T + center
    return aligned


def _write_oriented_pdb(path: Path, elements: list[str], coords: np.ndarray) -> None:
    """Write fixed-width ASCII PDB with right-justified element symbol at columns 77-78."""
    lines: list[str] = []
    for i, (elem, (x, y, z)) in enumerate(zip(elements, coords)):
        sym = elem.strip().capitalize()[:2] or "C"
        lines.append(
            f"ATOM  {i + 1:5d} {sym:<4s} MOL A   1    {float(x):8.3f}{float(y):8.3f}{float(z):8.3f}  1.00  0.00          {sym:>2s}"
        )
    lines.append("END")
    path.write_text("\n".join(lines) + "\n", encoding="ascii", errors="replace")


def _tcl_path_fwd(p: str | Path) -> str:
    return str(Path(p).resolve()).replace("\\", "/")


def render_vmd_structure_thumbnails_batch(
    items: list[dict[str, Any]],
    work_dir: Path,
    cfg: EngineConfig | None,
    *,
    size_px: int = 480,
    aa_samples: int = 12,
    ao_samples: int = 12,
    show_bond_lengths: bool = True,
) -> dict[int, np.ndarray]:
    """Batch-render transparent CPK 3D structure thumbnails via ONE headless VMD TachyonInternal invocation."""
    if cfg is None or not cfg.vmd_exe or not Path(cfg.vmd_exe).is_file():
        raise RuntimeError("VMD 未配置")
    if not items:
        return {}

    vmd_exe = Path(cfg.vmd_exe)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    lines = [
        "display projection Orthographic",
        f"display resize {size_px} {size_px}",
        "display height 2.0",
        "display depthcue off",
        "display shadows off",
        "display ambientocclusion on",
        "axes location off",
        "stage location off",
        "light 0 on",
        "light 1 on",
        "light 2 off",
        "light 3 off",
        "color change rgb 2 0.30 0.34 0.40",
        "color Name C gray",
        "color Element C gray",
        "color change rgb 25 0.8627 0.1490 0.1490",
        f"render aasamples TachyonInternal {aa_samples}",
        f"render aosamples TachyonInternal {ao_samples}",
    ]

    dash_intervals = [(0.14, 0.24), (0.29, 0.39), (0.44, 0.54), (0.59, 0.69), (0.74, 0.84)]
    expected_pairs: list[tuple[int, Path, Path, Any, np.ndarray, list[tuple[int, int]]]] = []

    for item in items:
        node_idx = int(item["node_idx"])
        elements: list[str] = item["elements"]
        aligned: np.ndarray = item["aligned_coords"]
        hl_bonds: list[tuple[int, int]] = item.get("highlight_bonds") or []

        pdb_path = work_dir / f"node_{node_idx}.pdb"
        w_tga = work_dir / f"node_{node_idx}_w.tga"
        b_tga = work_dir / f"node_{node_idx}_b.tga"
        _write_oriented_pdb(pdb_path, elements, aligned)

        cam = auto_frame_camera(
            aligned,
            view_dir=(0.0, 0.0, 1.0),
            up=(0.0, 1.0, 0.0),
            aspect=1.0,
            margin_ratio=0.18,
        )
        cam.ortho_height_angstrom = max(cam.ortho_height_angstrom + 1.8, 3.4)
        expected_pairs.append((node_idx, w_tga, b_tga, cam, aligned, hl_bonds))
        mats = to_vmd_matrices(cam)

        lines.append(f"set m [mol new {{{_tcl_path_fwd(pdb_path)}}} type pdb waitfor all]")
        lines.append("mol delrep 0 $m")
        lines.append("mol representation CPK 0.85 0.26 32 32")
        lines.append("mol selection {all}")
        lines.append("mol color Element")
        lines.append("mol material Opaque")
        lines.append("mol addrep $m")

        for a, b in hl_bonds:
            if 0 <= a < len(aligned) and 0 <= b < len(aligned):
                pa = aligned[a]
                pb = aligned[b]
                lines.append("graphics $m color 25")
                lines.append("graphics $m material Opaque")
                for t0, t1 in dash_intervals:
                    p0 = pa + t0 * (pb - pa)
                    p1 = pa + t1 * (pb - pa)
                    lines.append(
                        f"graphics $m cylinder {{{p0[0]:.4f} {p0[1]:.4f} {p0[2]:.4f}}} "
                        f"{{{p1[0]:.4f} {p1[1]:.4f} {p1[2]:.4f}}} radius 0.095 resolution 20 filled yes"
                    )

        c_str = format_vmd_matrix_tcl(mats["center_matrix"])
        r_str = format_vmd_matrix_tcl(mats["rotate_matrix"])
        s_str = format_vmd_matrix_tcl(mats["scale_matrix"])
        g_str = format_vmd_matrix_tcl(mats["global_matrix"])
        lines.append(f"molinfo $m set center_matrix {{{c_str}}}")
        lines.append(f"molinfo $m set rotate_matrix {{{r_str}}}")
        lines.append(f"molinfo $m set scale_matrix {{{s_str}}}")
        lines.append(f"molinfo $m set global_matrix {{{g_str}}}")

        lines.append("color Display Background white")
        lines.append(f"render TachyonInternal {{{_tcl_path_fwd(w_tga)}}}")
        lines.append("color Display Background black")
        lines.append(f"render TachyonInternal {{{_tcl_path_fwd(b_tga)}}}")
        lines.append("mol delete $m")

    lines.append("quit")
    tcl_path = work_dir / "render_thumbs.tcl"
    tcl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    res = run_silent_process(
        [str(vmd_exe), "-dispdev", "text", "-e", str(tcl_path)],
        cwd=work_dir,
        timeout=240,
    )
    (work_dir / "vmd_thumbs.log").write_text(res.stdout, encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError(f"VMD 退出码 {res.returncode}")

    out: dict[int, np.ndarray] = {}
    font_lbl = _load_label_font(18) if show_bond_lengths else None
    for node_idx, w_tga, b_tga, cam, aligned, hl_bonds in expected_pairs:
        if not w_tga.is_file() or not b_tga.is_file():
            raise RuntimeError(f"VMD 未生成节点 {node_idx} 的双底色 TGA 文件")
        rgba, _stats = difference_matte(w_tga, b_tga)
        if show_bond_lengths and hl_bonds and font_lbl is not None:
            w_img, h_img = rgba.size
            proj = project_points_to_camera_2d(aligned, cam)
            px = (proj[:, 0] + 1.0) * 0.5 * w_img
            py = (1.0 - proj[:, 1]) * 0.5 * h_img
            cx_m, cy_m = float(px.mean()), float(py.mean())
            draw = ImageDraw.Draw(rgba)
            for a, b in hl_bonds:
                if not (0 <= a < len(aligned) and 0 <= b < len(aligned)):
                    continue
                d_ang = float(np.linalg.norm(aligned[a] - aligned[b]))
                txt = f"{d_ang:.2f} Å"
                mx, my = 0.5 * (float(px[a]) + float(px[b])), 0.5 * (float(py[a]) + float(py[b]))
                dx, dy = float(px[b]) - float(px[a]), float(py[b]) - float(py[a])
                ln = math.hypot(dx, dy) or 1.0
                nx, ny = -dy / ln, dx / ln
                # Flip perpendicular normal to point away from molecule 2D center
                if (mx + nx * 26.0 - cx_m) ** 2 + (my + ny * 26.0 - cy_m) ** 2 < (mx - nx * 26.0 - cx_m) ** 2 + (my - ny * 26.0 - cy_m) ** 2:
                    nx, ny = -nx, -ny
                lx, ly = mx + nx * 26.0, my + ny * 26.0
                bb = draw.textbbox((0, 0), txt, font=font_lbl)
                tw_t, th_t = bb[2] - bb[0], bb[3] - bb[1]
                pad_x, pad_y = 6, 3
                rx0 = max(4.0, min(w_img - tw_t - 2 * pad_x - 4.0, lx - tw_t * 0.5 - pad_x))
                ry0 = max(4.0, min(h_img - th_t - 2 * pad_y - 4.0, ly - th_t * 0.5 - pad_y))
                rx1, ry1 = rx0 + tw_t + 2 * pad_x, ry0 + th_t + 2 * pad_y
                draw.rounded_rectangle([rx0, ry0, rx1, ry1], radius=6, fill=(255, 255, 255, 235), outline=(220, 38, 38, 220), width=2)
                draw.text((rx0 + pad_x - bb[0], ry0 + pad_y - bb[1]), txt, font=font_lbl, fill=(153, 27, 27, 255))
        cropped = autocrop_rgba(rgba, pad=10)
        out[node_idx] = np.asarray(cropped, dtype=np.uint8)
    return out


def render_structure_thumbnail_rgba(
    elements: list[str],
    coords: np.ndarray,
    *,
    bonds: list[tuple[int, int]] | None = None,
    reference_coords: np.ndarray | None = None,
    highlight_bonds: list[tuple[int, int]] | None = None,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    show_bond_lengths: bool = True,
    size_px: int = 260,
) -> np.ndarray | None:
    """Render a transparent-background CPK ball-and-stick thumbnail as an RGBA numpy array."""
    if len(elements) == 0 or len(coords) == 0:
        return None
    aligned = _orient_coords(coords, reference_coords=reference_coords, rot_deg=rot_deg)

    c_min = aligned[:, :2].min(axis=0)
    c_max = aligned[:, :2].max(axis=0)
    center = 0.5 * (c_min + c_max)
    span = float(max(c_max[0] - c_min[0], c_max[1] - c_min[1], 1.8))
    pad = span * 0.28

    draw_bonds = bonds if bonds is not None else _infer_bonds(elements, coords)
    hl_set = {tuple(sorted(pair)) for pair in (highlight_bonds or [])}

    dpi = 100
    fig = plt.figure(figsize=(size_px / dpi, size_px / dpi), dpi=dpi)
    fig.patch.set_alpha(0.0)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_facecolor((0, 0, 0, 0))
    ax.set_xlim(center[0] - span * 0.5 - pad, center[0] + span * 0.5 + pad)
    ax.set_ylim(center[1] - span * 0.5 - pad, center[1] + span * 0.5 + pad)
    ax.set_aspect("equal")
    ax.axis("off")

    # Sort bonds back-to-front by average Z
    bond_items = []
    for a, b in draw_bonds:
        if tuple(sorted((a, b))) in hl_set:
            continue
        zavg = 0.5 * (aligned[a, 2] + aligned[b, 2])
        bond_items.append((zavg, a, b, False))
    for a, b in hl_set:
        zavg = 0.5 * (aligned[a, 2] + aligned[b, 2])
        bond_items.append((zavg, a, b, True))
    bond_items.sort(key=lambda t: t[0])

    # Sort atoms back-to-front by Z
    atom_order = np.argsort(aligned[:, 2])

    # Interleave using simple painters order: bonds slightly behind their endpoint atoms
    for _, a, b, is_hl in bond_items:
        xa, ya = aligned[a, 0], aligned[a, 1]
        xb, yb = aligned[b, 0], aligned[b, 1]
        if is_hl:
            ax.plot([xa, xb], [ya, yb], color="#DC2626", lw=1.8, linestyle=(0, (2.2, 1.8)), zorder=1.5, solid_capstyle="round")
        else:
            ax.plot([xa, xb], [ya, yb], color="#64748B", lw=2.3, zorder=1.0, solid_capstyle="round")

    # Draw shaded CPK spheres
    base_rad_scale = 0.34 if len(elements) <= 25 else 0.27
    for idx in atom_order:
        elem = elements[idx]
        x, y = float(aligned[idx, 0]), float(aligned[idx, 1])
        cov = EXTENDED_COVALENT_RADII.get(elem, 0.77)
        rad = base_rad_scale * (0.65 if elem == "H" else min(1.35, 0.55 + cov * 0.65))
        hex_c = EXTENDED_CPK_COLORS.get(elem, "#9CA3AF")
        rgb = _hex_rgb(hex_c)
        edge = (0.20, 0.25, 0.33, 0.90) if elem == "H" else (rgb[0] * 0.45, rgb[1] * 0.45, rgb[2] * 0.45, 0.95)
        z = 2.0 + float(aligned[idx, 2]) * 0.01
        circ = Circle((x, y), rad, facecolor=rgb, edgecolor=edge, linewidth=0.75, zorder=z)
        ax.add_patch(circ)
        # Specular highlight dot
        spec = Circle((x - rad * 0.28, y + rad * 0.28), rad * 0.26, facecolor=_lighten(hex_c, 0.68), edgecolor="none", alpha=0.85, zorder=z + 0.001)
        ax.add_patch(spec)

    if show_bond_lengths and hl_set:
        c2d = aligned[:, :2].mean(axis=0)
        for a, b in hl_set:
            if not (0 <= a < len(coords) and 0 <= b < len(coords)):
                continue
            d_ang = float(np.linalg.norm(coords[a] - coords[b]))
            pa, pb = aligned[a, :2], aligned[b, :2]
            mid = 0.5 * (pa + pb)
            dv = pb - pa
            ln = float(np.linalg.norm(dv)) or 1.0
            nrm = np.array([-dv[1] / ln, dv[0] / ln], dtype=np.float64)
            off = span * 0.14
            if np.linalg.norm(mid + nrm * off - c2d) < np.linalg.norm(mid - nrm * off - c2d):
                nrm = -nrm
            pos = mid + nrm * off
            ax.text(
                float(pos[0]), float(pos[1]), f"{d_ang:.2f} Å",
                fontsize=8.5, fontweight="bold", color="#991B1B",
                ha="center", va="center",
                bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#DC2626", linewidth=0.7, alpha=0.92),
                zorder=10,
            )

    fig.canvas.draw()
    buf = np.asarray(fig.canvas.buffer_rgba(), dtype=np.uint8).copy()
    plt.close(fig)

    # Autocrop transparent border
    alpha = buf[:, :, 3]
    ys, xs = np.where(alpha > 8)
    if len(ys) == 0:
        return None
    pad_px = 6
    y0, y1 = max(0, int(ys.min()) - pad_px), min(buf.shape[0], int(ys.max()) + pad_px + 1)
    x0, x1 = max(0, int(xs.min()) - pad_px), min(buf.shape[1], int(xs.max()) + pad_px + 1)
    return buf[y0:y1, x0:x1]


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _format_energy_val(val: float, unit: str = "kcal/mol") -> str:
    if abs(val) < 0.005:
        return "0.0"
    if unit == "eV":
        return f"{val:+.2f}"
    return f"{val:+.1f}" if abs(val) >= 10 else f"{val:+.2f}"


def _sanitize_label(text: str) -> str:
    """Convert Unicode superscripts missing from Windows Arial to Matplotlib mathtext."""
    return (
        text.replace("⁻", r"$^{-}$")
        .replace("⁺", r"$^{+}$")
        .replace("‡", r"$^{\ddagger}$")
    )


def _resolve_point(pt_cfg: Any, role: str, step_idx: int) -> tuple[str, StationaryPointData | None, float | None]:
    file_path = (_get_field(pt_cfg, "file_path", None) or "").strip() or None
    label = (_get_field(pt_cfg, "label", None) or "").strip() or f"{role}{step_idx + 1}"
    manual_energy = _get_field(pt_cfg, "manual_energy", None)
    if manual_energy is not None:
        manual_energy = float(manual_energy)
    sp = parse_stationary_point(file_path) if file_path else None
    return label, sp, manual_energy


def _point_rot_override(pt_cfg: Any) -> tuple[float | None, float | None, float | None]:
    return (
        _get_field(pt_cfg, "rot_x", None),
        _get_field(pt_cfg, "rot_y", None),
        _get_field(pt_cfg, "rot_z", None),
    )


def _merge_rot(global_rot: tuple[float, float, float], override: tuple[float | None, float | None, float | None] | None) -> tuple[float, float, float]:
    if not override:
        return global_rot
    return (
        float(override[0]) if override[0] is not None else global_rot[0],
        float(override[1]) if override[1] is not None else global_rot[1],
        float(override[2]) if override[2] is not None else global_rot[2],
    )


def _mpl_linestyle(style: str) -> str:
    return {"solid": "-", "dashed": "--", "dashdot": "-."}.get(style, "-")


def compose_reaction_profile(req: Any, run_dir: Path, cfg: EngineConfig | None = None) -> dict[str, Any]:
    """Build and export publication-grade Reaction Path / IRC Energy Profile SVG/PDF/PNG."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    energy_type: str = _get_field(req, "energy_type", "scf")
    unit: str = _get_field(req, "unit", "kcal/mol")
    preset_key: str = _get_field(req, "journal_preset", "acs_double")
    structure_layout: str = _get_field(req, "structure_layout", "strip_top")
    show_structures: bool = bool(_get_field(req, "show_structures", True))
    show_barriers: bool = bool(_get_field(req, "show_barriers", True))
    show_ts_bond_lengths: bool = bool(_get_field(req, "show_ts_bond_lengths", True))
    title: str | None = _get_field(req, "title", None)
    dpi: int = int(_get_field(req, "dpi", 300))
    line_color: str = _get_field(req, "line_color", "#1D4ED8")
    plateau_color: str = _get_field(req, "plateau_color", "#0F172A")
    structure_renderer: str = _get_field(req, "structure_renderer", "python_fast")
    rot_deg = (
        float(_get_field(req, "structure_rot_x", 0.0) or 0.0),
        float(_get_field(req, "structure_rot_y", 0.0) or 0.0),
        float(_get_field(req, "structure_rot_z", 0.0) or 0.0),
    )

    raw_pathways = _get_field(req, "pathways", None) or []
    raw_steps = _get_field(req, "steps", None) or []
    if raw_pathways:
        active_pathways: list[dict[str, Any]] = [
            {
                "name": (_get_field(pw, "name", None) or f"Path {chr(65 + i)}"),
                "color": (_get_field(pw, "color", None) or line_color),
                "line_style": (_get_field(pw, "line_style", None) or "solid"),
                "steps": _get_field(pw, "steps", []) or [],
            }
            for i, pw in enumerate(raw_pathways)
        ]
    elif raw_steps:
        active_pathways = [
            {
                "name": "Path A",
                "color": line_color,
                "line_style": "solid",
                "steps": raw_steps,
            }
        ]
    else:
        raise ValueError("至少需要配置 1 个反应步骤。")

    if not any(pw["steps"] for pw in active_pathways):
        raise ValueError("至少需要配置 1 个反应步骤。")

    is_multi_pw = len(active_pathways) > 1
    max_steps_in_pw = max(len(pw["steps"]) for pw in active_pathways)
    factor = _energy_unit_factor(unit)
    unit_lbl = _energy_unit_label(unit)

    warnings: list[str] = []
    validations: list[dict[str, Any]] = []
    table_rows: list[dict[str, Any]] = []

    # Collected drawable segments & stationary nodes (tagged with pathway metadata)
    irc_curves: list[tuple[np.ndarray, np.ndarray, str, str, int, str]] = []
    plateau_segments: list[tuple[float, float, float, str, str, int, str]] = []
    dashed_connectors: list[tuple[float, float, float, float, str, str]] = []
    barrier_arrows: list[tuple[float, float, float, str, str]] = []
    nodes: list[dict[str, Any]] = []
    legend_entries: list[tuple[str, str, str]] = []

    ref_au: float | None = None

    for pi, pw in enumerate(active_pathways):
        pw_name: str = pw["name"]
        pw_color: str = pw["color"]
        pw_ls: str = _mpl_linestyle(pw["line_style"])
        pw_plat_color = pw_color if is_multi_pw else plateau_color
        pw_steps = pw["steps"]
        if not pw_steps:
            continue
        legend_entries.append((pw_name, pw_color, pw_ls))
        prev_end_y: float | None = None
        prev_end_x: float = 0.0
        x_cursor: float = 0.0

        for si, step in enumerate(pw_steps):
            kind = _get_field(step, "kind", "plateau")
            stitch = bool(_get_field(step, "stitch_with_prev", True)) if si > 0 else False
            step_offset = float(_get_field(step, "energy_offset", 0.0) or 0.0)
            r_cfg = _get_field(step, "reactant", None)
            ts_cfg = _get_field(step, "ts", None)
            p_cfg = _get_field(step, "product", None)
            irc_file = (_get_field(step, "irc_file", None) or "").strip() or None
            irc_rev_file = (_get_field(step, "irc_reverse_file", None) or "").strip() or None

            if kind == "irc":
                r_path = (_get_field(r_cfg, "file_path", None) or "").strip()
                p_path = (_get_field(p_cfg, "file_path", None) or "").strip()
                if not r_path or not irc_file or not p_path:
                    raise ValueError(
                        f"{pw_name} 第 {si + 1} 步（IRC 模式）必须同时拖入反应物 (R)、IRC 路径文件 (.out/.log) 和产物 (P) 三个文件。"
                    )
                if not Path(r_path).is_file():
                    raise ValueError(f"{pw_name} 第 {si + 1} 步反应物文件不存在：{r_path}")
                if not Path(irc_file).is_file():
                    raise ValueError(f"{pw_name} 第 {si + 1} 步 IRC 文件不存在：{irc_file}")
                if not Path(p_path).is_file():
                    raise ValueError(f"{pw_name} 第 {si + 1} 步产物文件不存在：{p_path}")

                r_label, r_sp, _ = _resolve_point(r_cfg, "R", si)
                p_label, p_sp, _ = _resolve_point(p_cfg, "P", si)
                ts_label = (_get_field(ts_cfg, "label", None) or "").strip() or f"TS{si + 1}"
                ts_file = (_get_field(ts_cfg, "file_path", None) or "").strip() or None
                ts_sp = parse_stationary_point(ts_file) if ts_file else None
                assert r_sp is not None and p_sp is not None

                raw_pts = parse_gaussian_irc(irc_file, irc_rev_file)
                oriented, _flipped, val_info, val_warns = verify_and_orient_irc(r_sp, raw_pts, p_sp)
                val_info["pathway"] = pw_name
                val_info["step"] = si + 1
                validations.append(val_info)
                warnings.extend(val_warns)

                er_au, wr = r_sp.energy_au(energy_type)
                ep_au, wp = p_sp.energy_au(energy_type)
                if wr:
                    warnings.append(wr)
                if wp:
                    warnings.append(wp)

                ts_idx = int(np.argmax([pt.energy_au for pt in oriented]))
                irc_ts_pt = oriented[ts_idx]
                if ts_sp is not None:
                    ets_au, wts = ts_sp.energy_au(energy_type)
                    if wts:
                        warnings.append(wts)
                    if ets_au is None:
                        ets_au = irc_ts_pt.energy_au
                else:
                    ets_au = irc_ts_pt.energy_au

                if er_au is None:
                    er_au = oriented[0].energy_au
                if ep_au is None:
                    ep_au = oriented[-1].energy_au

                if ref_au is None:
                    ref_au = er_au
                    y_r = 0.0 + step_offset
                    anchor_shift = y_r
                elif si > 0 and stitch and prev_end_y is not None:
                    y_r = prev_end_y + step_offset
                    anchor_shift = y_r
                else:
                    y_r = (er_au - ref_au) * factor + step_offset
                    anchor_shift = y_r

                y_ts = anchor_shift + (ets_au - er_au) * factor
                y_p = anchor_shift + (ep_au - er_au) * factor

                step_w = 2.4
                rx_arr = np.array([pt.rxcoord for pt in oriented], dtype=np.float64)
                e_arr = np.array([pt.energy_au for pt in oriented], dtype=np.float64)
                rx_min, rx_max = float(rx_arr[0]), float(rx_arr[-1])
                rx_span = max(rx_max - rx_min, 1e-6)
                x_start = prev_end_x if (si > 0 and stitch) else (x_cursor + (0.45 if si > 0 else 0.0))
                x_curve = x_start + (rx_arr - rx_min) / rx_span * step_w

                y_curve = np.empty_like(e_arr)
                left_span_e = e_arr[ts_idx] - e_arr[0]
                for k in range(0, ts_idx + 1):
                    if abs(left_span_e) > 1e-9:
                        frac = (e_arr[k] - e_arr[0]) / left_span_e
                        y_curve[k] = y_r + frac * (y_ts - y_r)
                    else:
                        y_curve[k] = y_r + (e_arr[k] - e_arr[0]) * factor
                right_span_e = e_arr[-1] - e_arr[ts_idx]
                for k in range(ts_idx, len(e_arr)):
                    if abs(right_span_e) > 1e-9:
                        frac = (e_arr[k] - e_arr[ts_idx]) / right_span_e
                        y_curve[k] = y_ts + frac * (y_p - y_ts)
                    else:
                        y_curve[k] = y_ts + (e_arr[k] - e_arr[ts_idx]) * factor

                irc_curves.append((x_curve, y_curve, pw_color, pw_ls, pi, pw_name))

                ref_coords_pca: np.ndarray | None = None
                ts_elems = ts_sp.elements if (ts_sp and len(ts_sp.elements)) else irc_ts_pt.elements
                ts_coords = ts_sp.coords if (ts_sp and len(ts_sp.coords)) else irc_ts_pt.coords
                if show_structures and len(ts_coords):
                    ref_coords_pca = _pca_align(ts_coords)

                hl_bonds = _find_ts_highlight_bonds(ts_elems, ts_coords, r_sp.coords, p_sp.coords) if show_structures else []
                r_spec = (
                    {"elements": list(r_sp.elements), "coords": r_sp.coords.copy(), "ref_coords": ref_coords_pca, "highlight_bonds": [], "rot_override": _point_rot_override(r_cfg)}
                    if (show_structures and len(r_sp.coords))
                    else None
                )
                ts_spec = (
                    {"elements": list(ts_elems), "coords": ts_coords.copy(), "ref_coords": ref_coords_pca, "highlight_bonds": hl_bonds, "rot_override": _point_rot_override(ts_cfg)}
                    if (show_structures and len(ts_coords))
                    else None
                )
                p_spec = (
                    {"elements": list(p_sp.elements), "coords": p_sp.coords.copy(), "ref_coords": ref_coords_pca, "highlight_bonds": [], "rot_override": _point_rot_override(p_cfg)}
                    if (show_structures and len(p_sp.coords))
                    else None
                )

                x_r = float(x_curve[0])
                x_ts = float(x_curve[ts_idx])
                x_p = float(x_curve[-1])

                if si == 0 or not stitch:
                    nodes.append({"x": x_r, "y": y_r, "label": r_label, "role": "R", "step_idx": si, "pathway_idx": pi, "pathway_color": pw_color, "thumb": None, "struct_spec": r_spec})
                nodes.append({"x": x_ts, "y": y_ts, "label": ts_label, "role": "TS", "step_idx": si, "pathway_idx": pi, "pathway_color": pw_color, "thumb": None, "struct_spec": ts_spec})
                nodes.append({"x": x_p, "y": y_p, "label": p_label, "role": "P", "step_idx": si, "pathway_idx": pi, "pathway_color": pw_color, "thumb": None, "struct_spec": p_spec})

                if show_barriers and y_ts > y_r + (0.02 if unit == "eV" else 0.2):
                    b_diff = y_ts - y_r
                    b_fmt = f"{b_diff:.2f}" if (unit == "eV" or b_diff < 5.0) else f"{b_diff:.1f}"
                    barrier_arrows.append((x_ts, y_r, y_ts, b_fmt, pw_color if is_multi_pw else "#B91C1C"))

                def _row(role_s: str, lbl_s: str, e_au_v: float, rel_v: float, chk: str) -> dict[str, Any]:
                    rd: dict[str, Any] = {}
                    if is_multi_pw:
                        rd["pathway"] = pw_name
                    rd.update({
                        "step": si + 1, "mode": "IRC", "label": lbl_s, "role": role_s,
                        "energy_au": round(e_au_v, 6), f"rel_energy_{unit}": round(rel_v, 3),
                        "check": chk,
                    })
                    return rd

                if si == 0 or not stitch:
                    table_rows.append(_row("R", r_label, er_au, y_r, "OK" if val_info["reactant_ok"] else "WARN"))
                table_rows.append(_row("TS", ts_label, ets_au, y_ts, f"pts={len(oriented)}"))
                table_rows.append(_row("P", p_label, ep_au, y_p, "OK" if val_info["product_ok"] else "WARN"))

                prev_end_x = x_p
                prev_end_y = y_p
                x_cursor = x_p

            else:
                r_label, r_sp, r_man = _resolve_point(r_cfg, "R", si)
                p_label, p_sp, p_man = _resolve_point(p_cfg, "P", si)
                ts_has_data = ts_cfg is not None and (
                    bool((_get_field(ts_cfg, "file_path", None) or "").strip())
                    or _get_field(ts_cfg, "manual_energy", None) is not None
                )
                ts_label, ts_sp, ts_man = _resolve_point(ts_cfg, "TS", si) if ts_has_data else ("", None, None)

                def _resolve_e(sp: StationaryPointData | None, manual: float | None, role_name: str) -> tuple[float | None, float | None]:
                    if sp is not None:
                        au, w = sp.energy_au(energy_type)
                        if w:
                            warnings.append(w)
                        if au is not None:
                            return au, None
                    if manual is not None:
                        return None, manual
                    if role_name == "R" and si > 0 and stitch and prev_end_y is not None:
                        return None, prev_end_y
                    raise ValueError(f"{pw_name} 第 {si + 1} 步（阶梯平台模式）的 {role_name} 缺少文件能量或手动输入能量。")

                r_au, r_manual_val = _resolve_e(r_sp, r_man, "R")
                p_au, p_manual_val = _resolve_e(p_sp, p_man, "P")
                ts_au, ts_manual_val = (_resolve_e(ts_sp, ts_man, "TS") if ts_has_data else (None, None))

                if ref_au is None and r_au is not None:
                    ref_au = r_au
                    y_r = 0.0 + step_offset
                elif si == 0:
                    y_r = (r_au - ref_au) * factor + step_offset if (r_au is not None and ref_au is not None) else float(r_manual_val or 0.0) + step_offset
                elif stitch and prev_end_y is not None:
                    y_r = prev_end_y + step_offset
                else:
                    if r_au is not None and ref_au is not None:
                        y_r = (r_au - ref_au) * factor + step_offset
                    elif r_au is not None:
                        ref_au = r_au
                        y_r = 0.0 + step_offset
                    else:
                        y_r = float(r_manual_val or 0.0) + step_offset

                def _rel_y(au: float | None, manual_val: float | None, base_au: float | None, base_y: float) -> float:
                    if au is not None and base_au is not None:
                        return base_y + (au - base_au) * factor
                    if au is not None and ref_au is not None:
                        return (au - ref_au) * factor + step_offset
                    return float(manual_val or 0.0)

                y_p = _rel_y(p_au, p_manual_val, r_au, y_r)
                y_ts = _rel_y(ts_au, ts_manual_val, r_au, y_r) if ts_has_data else None

                plat_w = 0.56
                gap_w = 0.52

                ref_coords_pca = None
                if show_structures:
                    for cand in (ts_sp, r_sp, p_sp):
                        if cand is not None and len(cand.coords):
                            ref_coords_pca = _pca_align(cand.coords)
                            break

                def _prow(role_s: str, lbl_s: str, e_au_v: float | None, rel_v: float) -> dict[str, Any]:
                    rd: dict[str, Any] = {}
                    if is_multi_pw:
                        rd["pathway"] = pw_name
                    rd.update({
                        "step": si + 1, "mode": "Plateau", "label": lbl_s, "role": role_s,
                        "energy_au": round(e_au_v, 6) if e_au_v is not None else None,
                        f"rel_energy_{unit}": round(rel_v, 3), "check": "OK",
                    })
                    return rd

                if si == 0 or not stitch:
                    xr_center = x_cursor + (0.55 if si > 0 else 0.0) + plat_w * 0.5
                    plateau_segments.append((xr_center - plat_w * 0.5, xr_center + plat_w * 0.5, y_r, pw_plat_color, pw_ls, pi, pw_name))
                    r_spec = (
                        {"elements": list(r_sp.elements), "coords": r_sp.coords.copy(), "ref_coords": ref_coords_pca, "highlight_bonds": [], "rot_override": _point_rot_override(r_cfg)}
                        if (show_structures and r_sp and len(r_sp.coords))
                        else None
                    )
                    nodes.append({"x": xr_center, "y": y_r, "label": r_label, "role": "R", "step_idx": si, "pathway_idx": pi, "pathway_color": pw_color, "thumb": None, "struct_spec": r_spec})
                    table_rows.append(_prow("R", r_label, r_au, y_r))
                else:
                    xr_center = prev_end_x
                    if not plateau_segments or abs(plateau_segments[-1][1] - (xr_center + plat_w * 0.5)) > 0.4:
                        plateau_segments.append((xr_center - plat_w * 0.5, xr_center + plat_w * 0.5, y_r, pw_plat_color, pw_ls, pi, pw_name))

                last_x_right = xr_center + plat_w * 0.5
                last_y = y_r

                if ts_has_data and y_ts is not None:
                    xts_center = last_x_right + gap_w + plat_w * 0.5
                    dashed_connectors.append((last_x_right, last_y, xts_center - plat_w * 0.5, y_ts, pw_color if is_multi_pw else "#64748B", "--" if not is_multi_pw else pw_ls))
                    plateau_segments.append((xts_center - plat_w * 0.5, xts_center + plat_w * 0.5, y_ts, pw_color if is_multi_pw else "#B91C1C", pw_ls, pi, pw_name))
                    hl = (
                        _find_ts_highlight_bonds(
                            ts_sp.elements,
                            ts_sp.coords,
                            r_sp.coords if r_sp else None,
                            p_sp.coords if p_sp else None,
                        )
                        if (show_structures and ts_sp and len(ts_sp.coords))
                        else []
                    )
                    ts_spec = (
                        {"elements": list(ts_sp.elements), "coords": ts_sp.coords.copy(), "ref_coords": ref_coords_pca, "highlight_bonds": hl, "rot_override": _point_rot_override(ts_cfg)}
                        if (show_structures and ts_sp and len(ts_sp.coords))
                        else None
                    )
                    nodes.append({"x": xts_center, "y": y_ts, "label": ts_label, "role": "TS", "step_idx": si, "pathway_idx": pi, "pathway_color": pw_color, "thumb": None, "struct_spec": ts_spec})
                    if show_barriers and y_ts > y_r + (0.02 if unit == "eV" else 0.15):
                        b_diff = y_ts - y_r
                        b_fmt = f"{b_diff:.2f}" if (unit == "eV" or b_diff < 5.0) else f"{b_diff:.1f}"
                        barrier_arrows.append((xts_center, y_r, y_ts, b_fmt, pw_color if is_multi_pw else "#B91C1C"))
                    table_rows.append(_prow("TS", ts_label, ts_au, y_ts))
                    last_x_right = xts_center + plat_w * 0.5
                    last_y = y_ts

                xp_center = last_x_right + gap_w + plat_w * 0.5
                dashed_connectors.append((last_x_right, last_y, xp_center - plat_w * 0.5, y_p, pw_color if is_multi_pw else "#64748B", "--" if not is_multi_pw else pw_ls))
                plateau_segments.append((xp_center - plat_w * 0.5, xp_center + plat_w * 0.5, y_p, pw_plat_color, pw_ls, pi, pw_name))
                p_spec = (
                    {"elements": list(p_sp.elements), "coords": p_sp.coords.copy(), "ref_coords": ref_coords_pca, "highlight_bonds": [], "rot_override": _point_rot_override(p_cfg)}
                    if (show_structures and p_sp and len(p_sp.coords))
                    else None
                )
                nodes.append({"x": xp_center, "y": y_p, "label": p_label, "role": "P", "step_idx": si, "pathway_idx": pi, "pathway_color": pw_color, "thumb": None, "struct_spec": p_spec})
                table_rows.append(_prow("P", p_label, p_au, y_p))

                prev_end_x = xp_center
                prev_end_y = y_p
                x_cursor = xp_center + plat_w * 0.5

    # --- Decide which nodes display thumbnails in strip_top when multi-pathway is crowded ---
    total_struct_nodes = sum(1 for n in nodes if n.get("struct_spec") is not None)
    keep_all_thumbs = (structure_layout != "strip_top") or total_struct_nodes <= 6

    # --- Batch Render 3D Structure Thumbnails (Python Fast or VMD Raytrace) ---
    renderer_used = "python_fast"
    struct_items: list[dict[str, Any]] = []
    if show_structures:
        for ni, n in enumerate(nodes):
            sp_info = n.get("struct_spec")
            if sp_info is None:
                continue
            if not keep_all_thumbs and n["pathway_idx"] > 0 and n["role"] != "TS":
                continue
            eff_rot = _merge_rot(rot_deg, sp_info.get("rot_override"))
            aligned_coords = _orient_coords(
                sp_info["coords"],
                reference_coords=sp_info["ref_coords"],
                rot_deg=eff_rot,
            )
            struct_items.append({
                "node_idx": ni,
                "elements": sp_info["elements"],
                "coords": sp_info["coords"],
                "ref_coords": sp_info["ref_coords"],
                "aligned_coords": aligned_coords,
                "highlight_bonds": sp_info["highlight_bonds"],
                "rot_deg": eff_rot,
            })

    if struct_items and structure_renderer == "vmd_raytrace":
        try:
            vmd_thumbs = render_vmd_structure_thumbnails_batch(
                struct_items,
                run_dir / "vmd_thumbs",
                cfg,
                show_bond_lengths=show_ts_bond_lengths,
            )
            for item in struct_items:
                nodes[item["node_idx"]]["thumb"] = vmd_thumbs.get(item["node_idx"])
            renderer_used = "vmd_raytrace"
        except Exception as exc:
            warnings.append(f"VMD 光追缩略图失败或未配置，已自动回退为 Python 快速 CPK 渲染（原因：{exc}）")
            renderer_used = "python_fast"
            for item in struct_items:
                nodes[item["node_idx"]]["thumb"] = render_structure_thumbnail_rgba(
                    item["elements"],
                    item["coords"],
                    reference_coords=item["ref_coords"],
                    highlight_bonds=item["highlight_bonds"],
                    rot_deg=item["rot_deg"],
                    show_bond_lengths=show_ts_bond_lengths,
                )
    elif struct_items:
        for item in struct_items:
            nodes[item["node_idx"]]["thumb"] = render_structure_thumbnail_rgba(
                item["elements"],
                item["coords"],
                reference_coords=item["ref_coords"],
                highlight_bonds=item["highlight_bonds"],
                rot_deg=item["rot_deg"],
                show_bond_lengths=show_ts_bond_lengths,
            )

    # --- Render Figure ---
    preset = JOURNAL_PRESETS.get(preset_key, JOURNAL_PRESETS["acs_double"])
    fig_w_cm = float(preset["width_cm"])
    has_any_thumb = show_structures and any(n["thumb"] is not None for n in nodes)
    extra_h = 3.2 if (has_any_thumb and structure_layout == "strip_top") else (1.4 if has_any_thumb else 0.4)
    if max_steps_in_pw >= 2:
        fig_w_cm = max(fig_w_cm, min(22.0, 9.0 + 4.2 * max_steps_in_pw))
    fig_h_cm = float(preset["height_cm"]) + extra_h
    font_size = float(preset["font_size"])
    lw = float(preset["lw"])
    fig_w_pt = (fig_w_cm / 2.54) * 72.0

    with plt.rc_context({
        "font.family": "sans-serif",
        "font.sans-serif": [str(preset["font"]), "DejaVu Sans"],
        "font.size": font_size,
        "axes.linewidth": 0.9,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "svg.fonttype": "none",
        "mathtext.default": "regular",
    }):
        fig = plt.figure(figsize=(fig_w_cm / 2.54, fig_h_cm / 2.54), dpi=dpi)
        fig.patch.set_facecolor("white")

        if has_any_thumb and structure_layout == "strip_top":
            gs = GridSpec(2, 1, height_ratios=[1.15, 2.5], hspace=0.06, left=0.10, right=0.97, top=0.92 if title else 0.96, bottom=0.13)
            ax_top = fig.add_subplot(gs[0])
            ax = fig.add_subplot(gs[1], sharex=ax_top)
            ax_top.axis("off")
        else:
            ax_top = None
            ax = fig.add_axes([0.10, 0.14, 0.87, 0.78 if title else 0.81])

        all_xs = [n["x"] for n in nodes]
        all_ys = [n["y"] for n in nodes]
        for xc, yc, _c, _ls, _pi, _pn in irc_curves:
            all_xs.extend([float(xc.min()), float(xc.max())])
            all_ys.extend([float(yc.min()), float(yc.max())])
        x_lo, x_hi = min(all_xs), max(all_xs)
        y_lo, y_hi = min(all_ys), max(all_ys)
        x_span = max(x_hi - x_lo, 1.0)
        y_span = max(y_hi - y_lo, 2.0)

        ax.set_xlim(x_lo - x_span * 0.12, x_hi + x_span * 0.12)
        y_pad_top = y_span * (0.42 if (has_any_thumb and structure_layout == "inline") else 0.24)
        y_pad_bot = y_span * 0.22
        ax.set_ylim(y_lo - y_pad_bot, y_hi + y_pad_top)

        ax.axhline(0.0, color="#CBD5E1", lw=0.75, linestyle=":", zorder=0)

        for x0, y0, x1, y1, col, ls in dashed_connectors:
            ax.plot([x0, x1], [y0, y1], color=col, lw=lw * 0.9, linestyle=ls, zorder=2)

        labeled_pw: set[int] = set()
        for xc, yc, col, ls, pi, pname in irc_curves:
            lbl = _sanitize_label(pname) if (is_multi_pw and pi not in labeled_pw) else None
            if lbl:
                labeled_pw.add(pi)
            ax.plot(xc, yc, color=col, lw=lw * 1.45, linestyle=ls, solid_capstyle="round", label=lbl, zorder=3)

        for x0, x1, y, col, ls, pi, pname in plateau_segments:
            lbl = _sanitize_label(pname) if (is_multi_pw and pi not in labeled_pw) else None
            if lbl:
                labeled_pw.add(pi)
            ax.plot([x0, x1], [y, y], color=col, lw=lw * 2.1, linestyle=ls, solid_capstyle="butt", label=lbl, zorder=4)

        for x_b, y_low, y_high, b_txt, b_col in barrier_arrows:
            ax.annotate(
                "",
                xy=(x_b, y_high),
                xytext=(x_b, y_low),
                arrowprops=dict(arrowstyle="<->", color=b_col, lw=0.85, shrinkA=2, shrinkB=2),
                zorder=3.5,
            )
            ax.text(
                x_b + x_span * 0.015,
                0.5 * (y_low + y_high),
                f"${_barrier_symbol(energy_type)}={b_txt}$",
                fontsize=max(6.2, font_size - 1.2),
                color=b_col,
                va="center",
                ha="left",
                bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="none", alpha=0.82),
                zorder=5,
            )

        placed_labels: list[tuple[float, float]] = []
        thumb_count = sum(1 for n in nodes if n["thumb"] is not None)
        for n in nodes:
            nx, ny = n["x"], n["y"]
            is_ts = n["role"] == "TS"
            dot_col = (n["pathway_color"] if is_multi_pw else ("#DC2626" if is_ts else line_color))
            ax.scatter(
                [nx], [ny],
                s=28 if is_ts else 22,
                color=dot_col,
                edgecolor="white",
                linewidth=0.8,
                zorder=6,
            )
            e_str = _format_energy_val(ny, unit)
            safe_lbl = _sanitize_label(n["label"])
            lbl_txt = f"{safe_lbl}\n{e_str}"
            collided = any(abs(nx - px) < 0.35 and abs(ny - py) < y_span * 0.10 for px, py in placed_labels)
            placed_labels.append((nx, ny))
            lbl_bbox = (
                dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.82)
                if is_multi_pw
                else None
            )
            if is_ts:
                y_off = -14 if collided else 7
                va_mode = "top" if collided else "bottom"
                ax.annotate(
                    lbl_txt,
                    xy=(nx, ny),
                    xytext=(0, y_off),
                    textcoords="offset points",
                    ha="center",
                    va=va_mode,
                    fontsize=max(6.5, font_size - 0.8),
                    fontweight="bold",
                    color=n["pathway_color"] if is_multi_pw else "#991B1B",
                    bbox=lbl_bbox,
                    zorder=7,
                )
            else:
                y_off = 10 if collided else -8
                va_mode = "bottom" if collided else "top"
                ax.annotate(
                    lbl_txt,
                    xy=(nx, ny),
                    xytext=(0, y_off),
                    textcoords="offset points",
                    ha="center",
                    va=va_mode,
                    fontsize=max(6.5, font_size - 0.8),
                    color="#0F172A",
                    bbox=lbl_bbox,
                    zorder=7,
                )

            if n["thumb"] is not None:
                th, tw = n["thumb"].shape[:2]
                if ax_top is not None:
                    ax.plot([nx, nx], [ny, y_hi + y_pad_top], color="#94A3B8", lw=0.65, linestyle=(0, (2.5, 2.5)), alpha=0.7, zorder=1)
                    max_w_pt = min(74.0, (fig_w_pt * 0.80) / max(thumb_count, 3))
                    max_h_pt = 56.0
                    img_zoom = min(max_w_pt / max(tw, 1), max_h_pt / max(th, 1))
                    ab = AnnotationBbox(
                        OffsetImage(n["thumb"], zoom=img_zoom),
                        (nx, 0.47),
                        frameon=False,
                        box_alignment=(0.5, 0.5),
                    )
                    ax_top.set_ylim(0, 1)
                    ax_top.add_artist(ab)
                    ax_top.text(
                        nx, 0.04, safe_lbl,
                        ha="center", va="bottom",
                        fontsize=max(6.2, font_size - 1.2),
                        color=n["pathway_color"] if is_multi_pw else ("#991B1B" if is_ts else "#334155"),
                        fontweight="bold" if is_ts else "normal",
                    )
                else:
                    max_w_pt = 48.0
                    max_h_pt = 38.0
                    img_zoom = min(max_w_pt / max(tw, 1), max_h_pt / max(th, 1))
                    offset_y = (28 if is_ts else -34)
                    ab = AnnotationBbox(
                        OffsetImage(n["thumb"], zoom=img_zoom),
                        (nx, ny),
                        xybox=(0, offset_y),
                        boxcoords="offset points",
                        frameon=False,
                        zorder=6.5,
                    )
                    ax.add_artist(ab)

        if is_multi_pw and legend_entries:
            ax.legend(frameon=False, loc="best", fontsize=max(6.5, font_size - 0.8))

        ax.set_ylabel(f"Relative Energy, ${_energy_type_symbol(energy_type)}$ ({unit_lbl})", fontsize=font_size + 0.5)
        ax.set_xlabel("Reaction Coordinate", fontsize=font_size + 0.5)
        ax.set_xticks([])
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        if title:
            fig.suptitle(_sanitize_label(title), fontsize=font_size + 1.4, fontweight="bold", y=0.985)

        svg_path = run_dir / "reaction_profile.svg"
        pdf_path = run_dir / "reaction_profile.pdf"
        png_path = run_dir / "reaction_profile.png"
        fig.savefig(svg_path, format="svg", facecolor="white")
        fig.savefig(pdf_path, format="pdf", facecolor="white")
        fig.savefig(png_path, format="png", dpi=dpi, facecolor="white")
        plt.close(fig)

    columns = (["pathway"] if is_multi_pw else []) + ["step", "mode", "label", "role", "energy_au", f"rel_energy_{unit}", "check"]
    return {
        "run_id": run_dir.name,
        "output_dir": str(run_dir),
        "artifacts": {
            "svg": str(svg_path),
            "pdf": str(pdf_path),
            "png": str(png_path),
        },
        "columns": columns,
        "rows": table_rows,
        "warnings": warnings,
        "validation": validations,
        "renderer_used": renderer_used,
    }


def build_irc_trajectory_payload(
    irc_file: str | Path,
    *,
    irc_reverse_file: str | Path | None = None,
    reactant_file: str | Path | None = None,
    product_file: str | Path | None = None,
) -> dict[str, Any]:
    """Parse Gaussian IRC trajectory into animated 3D frames with live bonds & auto-camera."""
    pts = parse_gaussian_irc(irc_file, irc_reverse_file)
    flipped = False
    if reactant_file and product_file and Path(reactant_file).is_file() and Path(product_file).is_file():
        r_sp = parse_stationary_point(reactant_file)
        p_sp = parse_stationary_point(product_file)
        pts, flipped, _val, _warns = verify_and_orient_irc(r_sp, pts, p_sp)

    ts_index = int(np.argmax([p.energy_au for p in pts]))
    e0 = pts[0].energy_au
    elements = list(pts[0].elements)
    atom_colors = [EXTENDED_CPK_COLORS.get(e, "#9CA3AF") for e in elements]
    ts_coords = pts[ts_index].coords if len(pts[ts_index].coords) else np.zeros((0, 3))
    auto_cam = auto_frame_camera(ts_coords, aspect=1.0, margin_ratio=0.16).model_dump(mode="json")

    frames: list[dict[str, Any]] = []
    for idx, pt in enumerate(pts):
        bond_pairs = _infer_bonds(pt.elements, pt.coords, scale=1.22)
        bonds = [
            {
                "a": a,
                "b": b,
                "length_ang": round(float(np.linalg.norm(pt.coords[a] - pt.coords[b])), 4),
            }
            for a, b in bond_pairs
        ]
        frames.append({
            "index": idx,
            "rxcoord": round(float(pt.rxcoord), 5),
            "energy_au": round(float(pt.energy_au), 8),
            "rel_energy_kcal": round(float((pt.energy_au - e0) * HARTREE_TO_KCAL), 3),
            "coords": [[round(float(x), 5), round(float(y), 5), round(float(z), 5)] for x, y, z in pt.coords],
            "bonds": bonds,
        })

    return {
        "n_frames": len(frames),
        "ts_index": ts_index,
        "flipped": flipped,
        "elements": elements,
        "atom_colors": atom_colors,
        "auto_camera": auto_cam,
        "frames": frames,
    }


def export_frame_xyz(elements: list[str], coords: list[list[float]], output_path: Path, comment: str = "") -> Path:
    """Export a single IRC trajectory frame to standard XYZ format."""
    if len(elements) != len(coords):
        raise ValueError("elements 与 coords 长度不一致。")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [str(len(elements)), comment.replace("\n", " ").strip()]
    for sym, xyz in zip(elements, coords):
        x, y, z = float(xyz[0]), float(xyz[1]), float(xyz[2])
        lines.append(f"{sym:<2s} {x:14.8f} {y:14.8f} {z:14.8f}")
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path
