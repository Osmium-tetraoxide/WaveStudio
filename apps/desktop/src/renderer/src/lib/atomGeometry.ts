import type { Atom, CameraPose, Vec3 } from '@/types'

/** Convert 0-based atom indices to compact 1-based Multiwfn range string, e.g. [0,1,2,5,6] -> "1-3,6-7". */
export function formatAtomRanges(indices0: number[]): string {
  const uniq = Array.from(new Set(indices0.filter((i) => Number.isFinite(i) && i >= 0))).sort((a, b) => a - b)
  if (uniq.length === 0) return ''
  const parts: string[] = []
  let start = uniq[0]
  let end = uniq[0]
  for (let i = 1; i < uniq.length; i++) {
    if (uniq[i] === end + 1) {
      end = uniq[i]
    } else {
      parts.push(start === end ? `${start + 1}` : `${start + 1}-${end + 1}`)
      start = uniq[i]
      end = uniq[i]
    }
  }
  parts.push(start === end ? `${start + 1}` : `${start + 1}-${end + 1}`)
  return parts.join(',')
}

function sub(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

function dot(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

function norm(a: Vec3): number {
  return Math.hypot(a[0], a[1], a[2])
}

function normalize(a: Vec3): Vec3 {
  const n = norm(a) || 1
  return [a[0] / n, a[1] / n, a[2] / n]
}

function framePose(atoms: Atom[], viewDir: Vec3, up: Vec3, aspect: number): CameraPose {
  let minX = Infinity, maxX = -Infinity
  let minY = Infinity, maxY = -Infinity
  let minZ = Infinity, maxZ = -Infinity
  for (const a of atoms) {
    minX = Math.min(minX, a.x); maxX = Math.max(maxX, a.x)
    minY = Math.min(minY, a.y); maxY = Math.max(maxY, a.y)
    minZ = Math.min(minZ, a.z); maxZ = Math.max(maxZ, a.z)
  }
  const target: Vec3 = [(minX + maxX) * 0.5, (minY + maxY) * 0.5, (minZ + maxZ) * 0.5]
  const n = normalize(viewDir)
  const u0 = normalize(up)
  const r = normalize(cross(u0, n))
  const u = normalize(cross(n, r))

  let spanX = 1, spanY = 1
  for (const a of atoms) {
    const rel = sub([a.x, a.y, a.z], target)
    spanX = Math.max(spanX, Math.abs(dot(rel, r)) * 2 + 1.8)
    spanY = Math.max(spanY, Math.abs(dot(rel, u)) * 2 + 1.8)
  }
  const orthoH = Math.max(spanY, spanX / Math.max(aspect, 0.25)) * 1.18
  return {
    projection: 'orthographic',
    target,
    view_dir: n,
    up: u,
    ortho_height_angstrom: Math.max(orthoH, 2.5),
    aspect
  }
}

/** Align orthographic camera so the plane defined by 3 atoms lies flat on screen (XY plane). */
export function computeThreeAtomPlanePose(
  atoms: Atom[],
  i0: number,
  i1: number,
  i2: number,
  aspect = 1.0
): CameraPose | null {
  const a0 = atoms.find((a) => a.index === i0)
  const a1 = atoms.find((a) => a.index === i1)
  const a2 = atoms.find((a) => a.index === i2)
  if (!a0 || !a1 || !a2) return null
  const p0: Vec3 = [a0.x, a0.y, a0.z]
  const p1: Vec3 = [a1.x, a1.y, a1.z]
  const p2: Vec3 = [a2.x, a2.y, a2.z]
  const v1 = sub(p1, p0)
  const v2 = sub(p2, p0)
  const nRaw = cross(v1, v2)
  if (norm(nRaw) < 1e-4) return null
  const n = normalize(nRaw)
  const xAxis = normalize(v1)
  const yAxis = normalize(cross(n, xAxis))
  return framePose(atoms, n, yAxis, aspect)
}

/** Symmetric 3x3 Jacobi eigendecomposition returning eigenvectors sorted by descending eigenvalue. */
function symmetricEigen3x3(m: number[][]): { values: number[]; vectors: Vec3[] } {
  const a = [
    [m[0][0], m[0][1], m[0][2]],
    [m[1][0], m[1][1], m[1][2]],
    [m[2][0], m[2][1], m[2][2]]
  ]
  const v = [
    [1, 0, 0],
    [0, 1, 0],
    [0, 0, 1]
  ]
  for (let iter = 0; iter < 40; iter++) {
    let p = 0, q = 1, maxOff = Math.abs(a[0][1])
    if (Math.abs(a[0][2]) > maxOff) { p = 0; q = 2; maxOff = Math.abs(a[0][2]) }
    if (Math.abs(a[1][2]) > maxOff) { p = 1; q = 2; maxOff = Math.abs(a[1][2]) }
    if (maxOff < 1e-12) break
    const app = a[p][p], aqq = a[q][q], apq = a[p][q]
    const phi = 0.5 * Math.atan2(2 * apq, aqq - app)
    const c = Math.cos(phi), s = Math.sin(phi)
    for (let i = 0; i < 3; i++) {
      if (i !== p && i !== q) {
        const aip = a[i][p], aiq = a[i][q]
        a[i][p] = a[p][i] = c * aip - s * aiq
        a[i][q] = a[q][i] = s * aip + c * aiq
      }
    }
    a[p][p] = c * c * app - 2 * s * c * apq + s * s * aqq
    a[q][q] = s * s * app + 2 * s * c * apq + c * c * aqq
    a[p][q] = a[q][p] = 0
    for (let i = 0; i < 3; i++) {
      const vip = v[i][p], viq = v[i][q]
      v[i][p] = c * vip - s * viq
      v[i][q] = s * vip + c * viq
    }
  }
  const idx = [0, 1, 2].sort((i, j) => a[j][j] - a[i][i])
  const values = idx.map((i) => a[i][i])
  const vectors: Vec3[] = idx.map((i) => normalize([v[0][i], v[1][i], v[2][i]]))
  // Enforce right-handed basis
  if (dot(cross(vectors[0], vectors[1]), vectors[2]) < 0) {
    vectors[2] = [-vectors[2][0], -vectors[2][1], -vectors[2][2]]
  }
  return { values, vectors }
}

/** Align orthographic camera to molecule's PCA principal axes (top = molecular plane face-on). */
export function computePrincipalAxesPose(
  atoms: Atom[],
  face: 'top' | 'front' | 'side',
  aspect = 1.0
): CameraPose | null {
  if (atoms.length < 2) return null
  let cx = 0, cy = 0, cz = 0
  for (const a of atoms) { cx += a.x; cy += a.y; cz += a.z }
  cx /= atoms.length; cy /= atoms.length; cz /= atoms.length
  const cov = [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0]
  ]
  for (const a of atoms) {
    const dx = a.x - cx, dy = a.y - cy, dz = a.z - cz
    cov[0][0] += dx * dx; cov[0][1] += dx * dy; cov[0][2] += dx * dz
    cov[1][1] += dy * dy; cov[1][2] += dy * dz
    cov[2][2] += dz * dz
  }
  cov[1][0] = cov[0][1]; cov[2][0] = cov[0][2]; cov[2][1] = cov[1][2]
  const { vectors } = symmetricEigen3x3(cov)
  const [e0, e1, e2] = vectors // e0 = longest axis, e1 = mid axis, e2 = plane normal (smallest variance)
  if (face === 'top') return framePose(atoms, e2, e1, aspect)
  if (face === 'front') return framePose(atoms, e1, e2, aspect)
  return framePose(atoms, e0, e2, aspect)
}
