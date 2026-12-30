"""PyMCubes Marching Cubes extractor, WSM1 binary packer/unpacker, and PLY exporter."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import mcubes
import numpy as np
from matplotlib import cm
from matplotlib.colors import LinearSegmentedColormap, Normalize
from scipy.interpolate import RegularGridInterpolator

from backend.mesh.cube_io import CubeData, read_cube

WSM1_MAGIC = b"WSM1"
WSM1_VERSION = 1
WSM1_FLAG_HAS_SCALARS = 1


@dataclass
class MeshData:
    positions: np.ndarray        # (V, 3) float32 in Angstrom
    normals: np.ndarray          # (V, 3) float32 unit normals
    indices: np.ndarray          # (I,) uint32, multiple of 3
    scalars: np.ndarray | None   # (V,) float32 optional raw mapped field
    bbox: np.ndarray             # (6,) float32 [xmin,ymin,zmin,xmax,ymax,zmax]


def _compute_vertex_normals(positions: np.ndarray, faces: np.ndarray) -> np.ndarray:
    if len(positions) == 0 or len(faces) == 0:
        return np.zeros_like(positions, dtype=np.float32)
    v0 = positions[faces[:, 0]]
    v1 = positions[faces[:, 1]]
    v2 = positions[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    normals = np.zeros_like(positions, dtype=np.float64)
    np.add.at(normals, faces[:, 0], fn)
    np.add.at(normals, faces[:, 1], fn)
    np.add.at(normals, faces[:, 2], fn)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.where(norms > 1e-12, normals / np.maximum(norms, 1e-12), np.array([0.0, 0.0, 1.0]))
    return normals.astype(np.float32)


def _sample_scalar_cube(scalar_cube: CubeData, world_pos: np.ndarray) -> np.ndarray:
    nx, ny, nz = scalar_cube.shape
    # Transform world Angstrom -> fractional voxel indices (x_idx, y_idx, z_idx)
    # row-vector convention: delta = idx @ voxel_axes_ang  => idx = delta @ inv(voxel_axes_ang)
    rel = world_pos.astype(np.float64) - scalar_cube.origin_ang[None, :]
    idx_coords = rel @ scalar_cube.inv_voxel_axes
    interp = RegularGridInterpolator(
        (np.arange(nx, dtype=np.float64), np.arange(ny, dtype=np.float64), np.arange(nz, dtype=np.float64)),
        scalar_cube.values.astype(np.float64),
        method="linear",
        bounds_error=False,
        fill_value=None,
    )
    return interp(idx_coords).astype(np.float32)


def extract_isosurface(
    cube_path: str | Path,
    isovalue: float,
    *,
    scalar_cube_path: str | Path | None = None,
    downsample: int = 1,
) -> MeshData:
    """Extract triangle mesh in world Angstrom coords using PyMCubes (optional 2x LOD)."""
    if downsample not in (1, 2):
        raise ValueError(f"downsample must be 1 or 2; got {downsample}")
    cube = read_cube(cube_path)
    vol = cube.values
    step = float(downsample)
    if downsample == 2:
        vol = vol[::2, ::2, ::2]

    verts_idx, faces = mcubes.marching_cubes(vol, float(isovalue))
    if len(verts_idx) == 0 or len(faces) == 0:
        empty3 = np.zeros((0, 3), dtype=np.float32)
        return MeshData(
            positions=empty3,
            normals=empty3,
            indices=np.zeros((0,), dtype=np.uint32),
            scalars=np.zeros((0,), dtype=np.float32) if scalar_cube_path else None,
            bbox=np.zeros((6,), dtype=np.float32),
        )

    # Map voxel index coords -> world Angstroms via full 3x3 lattice matrix
    world_pos = (verts_idx * step) @ cube.voxel_axes_ang + cube.origin_ang[None, :]
    positions = world_pos.astype(np.float32)
    faces_u32 = faces.astype(np.uint32)
    normals = _compute_vertex_normals(positions.astype(np.float64), faces_u32)

    scalars: np.ndarray | None = None
    if scalar_cube_path is not None:
        sc = read_cube(scalar_cube_path)
        scalars = _sample_scalar_cube(sc, positions)

    bbox = np.concatenate([positions.min(axis=0), positions.max(axis=0)]).astype(np.float32)
    return MeshData(
        positions=positions,
        normals=normals,
        indices=faces_u32.reshape(-1),
        scalars=scalars,
        bbox=bbox,
    )


def pack_wsm1(mesh: MeshData) -> bytes:
    """Serialize MeshData into WSM1 little-endian binary wire format."""
    vcount = int(mesh.positions.shape[0])
    icount = int(mesh.indices.shape[0])
    flags = WSM1_FLAG_HAS_SCALARS if mesh.scalars is not None else 0
    header = struct.pack(
        "<4sIIII6f",
        WSM1_MAGIC,
        WSM1_VERSION,
        flags,
        vcount,
        icount,
        *[float(x) for x in mesh.bbox],
    )
    parts = [
        header,
        np.ascontiguousarray(mesh.positions, dtype="<f4").tobytes(),
        np.ascontiguousarray(mesh.normals, dtype="<f4").tobytes(),
        np.ascontiguousarray(mesh.indices, dtype="<u4").tobytes(),
    ]
    if mesh.scalars is not None:
        parts.append(np.ascontiguousarray(mesh.scalars, dtype="<f4").tobytes())
    return b"".join(parts)


def unpack_wsm1(data: bytes) -> MeshData:
    """Deserialize WSM1 binary stream back into MeshData."""
    if len(data) < 44:
        raise ValueError("Truncated WSM1 header")
    magic, version, flags, vcount, icount, *bbox_vals = struct.unpack_from("<4sIIII6f", data, 0)
    if magic != WSM1_MAGIC or version != WSM1_VERSION:
        raise ValueError(f"Invalid WSM1 header: magic={magic!r}, version={version}")
    offset = 44
    pos = np.frombuffer(data, dtype="<f4", count=3 * vcount, offset=offset).reshape((vcount, 3)).copy()
    offset += 12 * vcount
    norm = np.frombuffer(data, dtype="<f4", count=3 * vcount, offset=offset).reshape((vcount, 3)).copy()
    offset += 12 * vcount
    idx = np.frombuffer(data, dtype="<u4", count=icount, offset=offset).copy()
    offset += 4 * icount
    scalars: np.ndarray | None = None
    if flags & WSM1_FLAG_HAS_SCALARS:
        scalars = np.frombuffer(data, dtype="<f4", count=vcount, offset=offset).copy()
    return MeshData(
        positions=pos,
        normals=norm,
        indices=idx,
        scalars=scalars,
        bbox=np.array(bbox_vals, dtype=np.float32),
    )


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def get_colormap(name: str):
    if name == "RWB":
        return LinearSegmentedColormap.from_list("vmd_rwb", ["#d62728", "#ffffff", "#1f77b4"])
    if name == "BWR":
        return LinearSegmentedColormap.from_list("vmd_bwr", ["#1f77b4", "#ffffff", "#d62728"])
    if name == "BGR":
        return LinearSegmentedColormap.from_list(
            "vmd_bgr", ["#1d4ed8", "#06b6d4", "#16a34a", "#eab308", "#dc2626"]
        )
    return cm.get_cmap(name)


def export_ply(
    mesh: MeshData,
    out_path: str | Path,
    *,
    color_hex: str | None = None,
    colormap: str | None = None,
    vmin: float | None = None,
    vmax: float | None = None,
) -> Path:
    """Write ASCII PLY with normals and vertex RGB colors (Blender 4.x / 5.x Color Attribute ready)."""
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    vcount = mesh.positions.shape[0]
    faces = mesh.indices.reshape(-1, 3)
    fcount = faces.shape[0]

    if mesh.scalars is not None and colormap:
        cmap = get_colormap(colormap)
        lo = float(mesh.scalars.min()) if vmin is None else float(vmin)
        hi = float(mesh.scalars.max()) if vmax is None else float(vmax)
        rgba = cmap(Normalize(vmin=lo, vmax=hi)(mesh.scalars))
        colors = np.clip(rgba[:, :3] * 255.0, 0, 255).round().astype(np.uint8)
    elif color_hex:
        rgb = _hex_to_rgb(color_hex)
        colors = np.tile(np.array(rgb, dtype=np.uint8), (vcount, 1))
    else:
        colors = np.full((vcount, 3), 200, dtype=np.uint8)

    lines = [
        "ply",
        "format ascii 1.0",
        f"element vertex {vcount}",
        "property float x",
        "property float y",
        "property float z",
        "property float nx",
        "property float ny",
        "property float nz",
        "property uchar red",
        "property uchar green",
        "property uchar blue",
        f"element face {fcount}",
        "property list uchar int vertex_indices",
        "end_header",
    ]
    for i in range(vcount):
        px, py, pz = mesh.positions[i]
        nx, ny, nz = mesh.normals[i]
        r, g, b = colors[i]
        lines.append(f"{px:.6f} {py:.6f} {pz:.6f} {nx:.5f} {ny:.5f} {nz:.5f} {r} {g} {b}")
    for f in faces:
        lines.append(f"3 {f[0]} {f[1]} {f[2]}")

    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p
