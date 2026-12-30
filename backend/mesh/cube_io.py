"""Fast NumPy Gaussian Cube (.cub) reader with stat-keyed LRU cache."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

BOHR_TO_ANGSTROM = 0.529177210903


@dataclass(frozen=True)
class CubeData:
    path: str
    origin_ang: np.ndarray        # shape (3,) float64
    voxel_axes_ang: np.ndarray    # shape (3, 3) float64; rows are step vectors (dx, dy, dz) in Angstrom
    inv_voxel_axes: np.ndarray    # shape (3, 3) float64; world delta -> fractional grid indices
    shape: tuple[int, int, int]   # (nx, ny, nz)
    atom_numbers: np.ndarray      # shape (natoms,) int32
    atom_coords_ang: np.ndarray   # shape (natoms, 3) float64
    values: np.ndarray            # shape (nx, ny, nz) float32


class _CubeCache:
    def __init__(self, max_items: int = 8) -> None:
        self._max = max_items
        self._data: OrderedDict[tuple[str, int, int], CubeData] = OrderedDict()

    def get(self, key: tuple[str, int, int]) -> CubeData | None:
        item = self._data.get(key)
        if item is not None:
            self._data.move_to_end(key)
        return item

    def put(self, key: tuple[str, int, int], val: CubeData) -> None:
        self._data[key] = val
        self._data.move_to_end(key)
        while len(self._data) > self._max:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()


_CACHE = _CubeCache(max_items=8)


def clear_cube_cache() -> None:
    _CACHE.clear()


def read_cube(path: str | Path, *, use_cache: bool = True) -> CubeData:
    """Parse ASCII Gaussian cube file strictly honoring Bohr/Angstrom signs and non-orthogonal axes."""
    p = Path(path).resolve()
    st = p.stat()
    cache_key = (str(p), st.st_mtime_ns, st.st_size)
    if use_cache:
        hit = _CACHE.get(cache_key)
        if hit is not None:
            return hit

    with p.open("r", encoding="utf-8", errors="replace") as f:
        _title1 = f.readline()
        _title2 = f.readline()
        parts = f.readline().split()
        natoms_raw = int(parts[0])
        has_mo_header = natoms_raw < 0
        natoms = abs(natoms_raw)
        origin_raw = np.array([float(parts[1]), float(parts[2]), float(parts[3])], dtype=np.float64)

        counts = []
        raw_axes = []
        ang_flags = []
        for _ in range(3):
            ap = f.readline().split()
            n_raw = int(ap[0])
            # Gaussian Cube spec: n_raw < 0 means units are already Angstrom; n_raw > 0 means Bohr
            ang_flags.append(n_raw < 0)
            counts.append(abs(n_raw))
            raw_axes.append([float(ap[1]), float(ap[2]), float(ap[3])])

        unit_scales = [1.0 if is_ang else BOHR_TO_ANGSTROM for is_ang in ang_flags]
        origin_scale = 1.0 if all(ang_flags) else BOHR_TO_ANGSTROM
        origin_ang = origin_raw * origin_scale
        voxel_axes_ang = np.array(
            [[raw_axes[i][j] * unit_scales[i] for j in range(3)] for i in range(3)],
            dtype=np.float64,
        )

        atom_nums = np.zeros(natoms, dtype=np.int32)
        atom_coords = np.zeros((natoms, 3), dtype=np.float64)
        for i in range(natoms):
            at = f.readline().split()
            atom_nums[i] = int(at[0])
            atom_coords[i] = np.array([float(at[2]), float(at[3]), float(at[4])], dtype=np.float64) * origin_scale

        if has_mo_header:
            mo_line = f.readline().split()
            if mo_line:
                n_mo = int(mo_line[0])
                # Skip wrapped MO index lines if more than 1 line (typically 9 ints after count on line 1)
                remaining = n_mo - (len(mo_line) - 1)
                while remaining > 0:
                    extra = f.readline().split()
                    if not extra:
                        break
                    remaining -= len(extra)

        raw_text = f.read()

    nx, ny, nz = counts
    arr = np.fromstring(raw_text, sep=" ", dtype=np.float32)
    expected = nx * ny * nz
    if arr.size < expected:
        raise ValueError(f"Cube file {p.name} truncated: expected {expected} values, got {arr.size}")
    if arr.size > expected:
        arr = arr[:expected]
    values = arr.reshape((nx, ny, nz))

    inv_axes = np.linalg.inv(voxel_axes_ang)
    cube = CubeData(
        path=str(p),
        origin_ang=origin_ang,
        voxel_axes_ang=voxel_axes_ang,
        inv_voxel_axes=inv_axes,
        shape=(nx, ny, nz),
        atom_numbers=atom_nums,
        atom_coords_ang=atom_coords,
        values=values,
    )
    if use_cache:
        _CACHE.put(cache_key, cube)
    return cube
