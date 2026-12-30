import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { api } from '@/lib/api'
import { formatAtomRanges } from '@/lib/atomGeometry'
import { wsClient } from '@/lib/wsClient'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'
import type { Atom, BackgroundSpec, BcpOverlayLayer, DualCubeLayer, EspLayer, GeometryMeasurement, OrbitalLayer } from '@/types'
import { buildLutTexture, createEspShaderMaterial, cssLinearGradientForColormap } from '@/viewport/espShader'
import { decodeWsm1ToGeometry } from '@/viewport/wsm1'

const COVALENT_VIS_RADIUS: Record<string, number> = {
  H: 0.31,
  C: 0.54,
  N: 0.52,
  O: 0.5,
  F: 0.46,
  P: 0.65,
  S: 0.64,
  Cl: 0.62,
  Br: 0.72,
  I: 0.8
}

function backgroundStyle(bg: BackgroundSpec): React.CSSProperties {
  if (bg.mode === 'white') return { backgroundColor: '#FFFFFF' }
  if (bg.mode === 'transparent') return {}
  if (bg.mode === 'solid') return { backgroundColor: bg.solid_color || '#0F172A' }
  if (bg.mode === 'gradient' && bg.gradient) {
    if (bg.gradient.type === 'radial') {
      return {
        backgroundImage: `radial-gradient(circle, ${bg.gradient.start_color}, ${bg.gradient.end_color})`
      }
    }
    return {
      backgroundImage: `linear-gradient(${bg.gradient.angle_deg}deg, ${bg.gradient.start_color}, ${bg.gradient.end_color})`
    }
  }
  return { backgroundColor: '#111827' }
}

function disposeObjectTree(group: THREE.Object3D): void {
  group.traverse((obj) => {
    const mesh = obj as THREE.Mesh
    if (mesh.geometry) mesh.geometry.dispose()
    if (mesh.material) {
      const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
      for (const m of mats) {
        const sm = m as THREE.ShaderMaterial
        if (sm.uniforms?.uLut?.value?.dispose) sm.uniforms.uLut.value.dispose()
        m.dispose()
      }
    }
  })
  while (group.children.length > 0) {
    group.remove(group.children[0])
  }
}

function disposeLabelGroup(group: THREE.Group): void {
  for (const child of [...group.children]) {
    const sprite = child as THREE.Sprite
    const mat = sprite.material as THREE.SpriteMaterial | undefined
    if (mat) {
      mat.map?.dispose()
      mat.dispose()
    }
    group.remove(child)
  }
}

function createLabelSprite(
  text: string,
  darkText: boolean,
  options?: { fillColor?: string; renderOrder?: number }
): THREE.Sprite {
  const canvas = document.createElement('canvas')
  canvas.width = 224
  canvas.height = 96
  const ctx = canvas.getContext('2d')!
  ctx.clearRect(0, 0, canvas.width, canvas.height)
  ctx.font = 'bold 48px Arial, "Segoe UI", sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.lineJoin = 'round'
  ctx.lineWidth = 10
  ctx.strokeStyle = darkText ? 'rgba(255,255,255,0.94)' : 'rgba(15,23,42,0.94)'
  ctx.fillStyle = options?.fillColor ?? (darkText ? '#0F172A' : '#F8FAFC')
  ctx.strokeText(text, canvas.width / 2, canvas.height / 2 + 2)
  ctx.fillText(text, canvas.width / 2, canvas.height / 2 + 2)

  const tex = new THREE.CanvasTexture(canvas)
  tex.minFilter = THREE.LinearFilter
  tex.magFilter = THREE.LinearFilter
  tex.needsUpdate = true

  const mat = new THREE.SpriteMaterial({
    map: tex,
    transparent: true,
    depthTest: false,
    depthWrite: false
  })
  const sprite = new THREE.Sprite(mat)
  sprite.renderOrder = options?.renderOrder ?? 10
  sprite.userData = { labelAspect: canvas.width / canvas.height }
  return sprite
}

function computeMeasurementPreview(
  atomsByIdx: Map<number, Atom>,
  m: GeometryMeasurement
): { text: string; anchor: THREE.Vector3; points: THREE.Vector3[] } | null {
  const pts: THREE.Vector3[] = []
  for (const idx of m.atom_indices) {
    const a = atomsByIdx.get(idx)
    if (!a) return null
    pts.push(new THREE.Vector3(a.x, a.y, a.z))
  }
  if (m.kind === 'distance' && pts.length >= 2) {
    const d = pts[0].distanceTo(pts[1])
    const anchor = pts[0].clone().add(pts[1]).multiplyScalar(0.5)
    return { text: m.label || `${d.toFixed(3)} Å`, anchor, points: [pts[0], pts[1]] }
  }
  if (m.kind === 'angle' && pts.length >= 3) {
    const u = pts[0].clone().sub(pts[1])
    const v = pts[2].clone().sub(pts[1])
    const nu = u.length()
    const nv = v.length()
    if (nu < 1e-6 || nv < 1e-6) return null
    const cosT = Math.max(-1, Math.min(1, u.dot(v) / (nu * nv)))
    const deg = (Math.acos(cosT) * 180) / Math.PI
    const bis = u.clone().divideScalar(nu).add(v.clone().divideScalar(nv))
    const anchor = bis.length() > 1e-5 ? pts[1].clone().add(bis.normalize().multiplyScalar(0.55)) : pts[1].clone()
    return { text: m.label || `${deg.toFixed(1)}°`, anchor, points: [pts[0], pts[1], pts[2]] }
  }
  if (m.kind === 'dihedral' && pts.length >= 4) {
    const b0 = pts[0].clone().sub(pts[1])
    const b1 = pts[2].clone().sub(pts[1])
    const b2 = pts[3].clone().sub(pts[2])
    const n1 = b1.length()
    if (n1 < 1e-6) return null
    const b1u = b1.clone().divideScalar(n1)
    const v = b0.clone().sub(b1u.clone().multiplyScalar(b0.dot(b1u)))
    const w = b2.clone().sub(b1u.clone().multiplyScalar(b2.dot(b1u)))
    if (v.length() < 1e-6 || w.length() < 1e-6) return null
    const x = v.dot(w)
    const y = b1u.clone().cross(v).dot(w)
    const deg = (Math.atan2(y, x) * 180) / Math.PI
    const anchor = pts[1].clone().add(pts[2]).multiplyScalar(0.5)
    return { text: m.label || `${deg.toFixed(1)}°`, anchor, points: [pts[0], pts[1], pts[2], pts[3]] }
  }
  return null
}

function disposeMeasureGroup(group: THREE.Group): void {
  for (const child of [...group.children]) {
    if (child instanceof THREE.Sprite) {
      const mat = child.material as THREE.SpriteMaterial | undefined
      if (mat) {
        mat.map?.dispose()
        mat.dispose()
      }
    } else if (child instanceof THREE.Line) {
      child.geometry.dispose()
      if (Array.isArray(child.material)) child.material.forEach((m) => m.dispose())
      else child.material.dispose()
    }
    group.remove(child)
  }
}

interface ContextMenuState {
  x: number
  y: number
  atomIndex: number | null
  element?: string
  bondAtoms?: [number, number] | null
}

export function ThreeViewport() {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const rendererRef = useRef<THREE.WebGLRenderer | null>(null)
  const sceneRef = useRef<THREE.Scene | null>(null)
  const cameraRef = useRef<THREE.OrthographicCamera | null>(null)
  const controlsRef = useRef<OrbitControls | null>(null)
  const molGroupRef = useRef<THREE.Group>(new THREE.Group())
  const meshGroupRef = useRef<THREE.Group>(new THREE.Group())
  const labelGroupRef = useRef<THREE.Group>(new THREE.Group())
  const valueLabelGroupRef = useRef<THREE.Group>(new THREE.Group())
  const measureGroupRef = useRef<THREE.Group>(new THREE.Group())
  const espMatRef = useRef<THREE.ShaderMaterial | null>(null)
  const espColormapRef = useRef<string>('')
  const suppressSyncRef = useRef(false)
  const debounceTimerRef = useRef<number | null>(null)
  const boxStartRef = useRef<{ x: number; y: number } | null>(null)
  const rightDownRef = useRef<{ x: number; y: number } | null>(null)

  const [boxRect, setBoxRect] = useState<{ x: number; y: number; w: number; h: number } | null>(null)
  const [contextMenu, setContextMenu] = useState<ContextMenuState | null>(null)
  const [stats, setStats] = useState<{ tris: number; loading: boolean }>({ tris: 0, loading: false })

  const atoms = useWorkspaceStore((s) => s.atoms)
  const bonds = useWorkspaceStore((s) => s.bonds)
  const scene = useWorkspaceStore((s) => s.scene)
  const camera = useWorkspaceStore((s) => s.camera)
  const cameraVersion = useWorkspaceStore((s) => s.cameraVersion)
  const background = useWorkspaceStore((s) => s.background)
  const colorbar = useWorkspaceStore((s) => s.colorbar)
  const meshLod = useWorkspaceStore((s) => s.meshLod)
  const selectedAtomIndices = useWorkspaceStore((s) => s.selectedAtomIndices)
  const multiSelectMode = useWorkspaceStore((s) => s.multiSelectMode)
  const setMultiSelectMode = useWorkspaceStore((s) => s.setMultiSelectMode)
  const toggleSelectAtom = useWorkspaceStore((s) => s.toggleSelectAtom)
  const clearSelectedAtoms = useWorkspaceStore((s) => s.clearSelectedAtoms)
  const alignCameraToThreeAtoms = useWorkspaceStore((s) => s.alignCameraToThreeAtoms)
  const recentFiles = useWorkspaceStore((s) => s.recentFiles)
  const loadFile = useWorkspaceStore((s) => s.loadFile)
  const measureMode = useWorkspaceStore((s) => s.measureMode)
  const measureSelection = useWorkspaceStore((s) => s.measureSelection)
  const setMeasureMode = useWorkspaceStore((s) => s.setMeasureMode)
  const pickAtomForMeasure = useWorkspaceStore((s) => s.pickAtomForMeasure)
  const resetMeasureSelection = useWorkspaceStore((s) => s.resetMeasureSelection)
  const commitMeasurement = useWorkspaceStore((s) => s.commitMeasurement)
  const setCameraPoseLocal = useWorkspaceStore((s) => s.setCameraPoseLocal)
  const hideAtoms = useWorkspaceStore((s) => s.hideAtoms)
  const showAllAtoms = useWorkspaceStore((s) => s.showAllAtoms)
  const setLabelAllAtoms = useWorkspaceStore((s) => s.setLabelAllAtoms)
  const toggleAtomLabel = useWorkspaceStore((s) => s.toggleAtomLabel)
  const labelOnlyAtom = useWorkspaceStore((s) => s.labelOnlyAtom)
  const labelElementGroup = useWorkspaceStore((s) => s.labelElementGroup)
  const clearAtomLabels = useWorkspaceStore((s) => s.clearAtomLabels)
  const setSelectedAtoms = useWorkspaceStore((s) => s.setSelectedAtoms)
  const tableRows = useWorkspaceStore((s) => s.tableRows)
  const lastTableKind = useWorkspaceStore((s) => s.lastTableKind)
  const toggleBondOrderLabel = useWorkspaceStore((s) => s.toggleBondOrderLabel)
  const setOnlyBondOrderLabel = useWorkspaceStore((s) => s.setOnlyBondOrderLabel)

  const activeEspLayer = useMemo(
    () => scene.layers.find((l): l is EspLayer => l.type === 'esp_mapped_surface' && l.visible) ?? null,
    [scene.layers]
  )

  // Initialize Three.js scene once
  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const w = Math.max(container.clientWidth, 1)
    const h = Math.max(container.clientHeight, 1)
    const aspect = w / h

    const threeScene = new THREE.Scene()
    threeScene.add(new THREE.AmbientLight(0xffffff, 0.72))
    const keyLight = new THREE.DirectionalLight(0xffffff, 1.05)
    keyLight.position.set(12, 16, 18)
    const fillLight = new THREE.DirectionalLight(0xdbeafe, 0.45)
    fillLight.position.set(-14, -8, 12)
    threeScene.add(keyLight, fillLight)
    threeScene.add(molGroupRef.current)
    threeScene.add(meshGroupRef.current)
    threeScene.add(labelGroupRef.current)
    threeScene.add(valueLabelGroupRef.current)
    threeScene.add(measureGroupRef.current)

    const ortho = new THREE.OrthographicCamera(
      (-10 * aspect) / 2,
      (10 * aspect) / 2,
      5,
      -5,
      0.01,
      500
    )
    ortho.position.set(3.5, 7.2, 6.0)
    ortho.lookAt(0, 0, 0)

    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true
    })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(w, h)
    renderer.setClearColor(0x000000, 0)
    container.appendChild(renderer.domElement)

    const controls = new OrbitControls(ortho, renderer.domElement)
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.screenSpacePanning = true
    controls.zoomSpeed = 1.15

    const pushCameraToStore = () => {
      if (suppressSyncRef.current) return
      const target = controls.target
      const dir = new THREE.Vector3().subVectors(ortho.position, target)
      const len = dir.length() || 1
      dir.divideScalar(len)
      const up = new THREE.Vector3(0, 1, 0).applyQuaternion(ortho.quaternion).normalize()
      const orthoH = (ortho.top - ortho.bottom) / (ortho.zoom || 1)
      const asp = container.clientWidth / Math.max(container.clientHeight, 1)
      setCameraPoseLocal({
        projection: 'orthographic',
        target: [Number(target.x.toFixed(5)), Number(target.y.toFixed(5)), Number(target.z.toFixed(5))],
        view_dir: [Number(dir.x.toFixed(5)), Number(dir.y.toFixed(5)), Number(dir.z.toFixed(5))],
        up: [Number(up.x.toFixed(5)), Number(up.y.toFixed(5)), Number(up.z.toFixed(5))],
        ortho_height_angstrom: Number(Math.max(orthoH, 0.5).toFixed(5)),
        aspect: Number(asp.toFixed(5))
      })
    }

    const onControlChange = () => {
      if (debounceTimerRef.current !== null) window.clearTimeout(debounceTimerRef.current)
      debounceTimerRef.current = window.setTimeout(pushCameraToStore, 90)
    }
    controls.addEventListener('change', onControlChange)

    sceneRef.current = threeScene
    cameraRef.current = ortho
    controlsRef.current = controls
    rendererRef.current = renderer

    // Register fast MCP viewport capture callback (<100ms)
    wsClient.registerCaptureCallback(async (widthPx, heightPx) => {
      renderer.render(threeScene, ortho)
      const src = renderer.domElement
      const out = document.createElement('canvas')
      out.width = Math.max(64, Math.min(widthPx, 2048))
      out.height = Math.max(64, Math.min(heightPx, 2048))
      const ctx = out.getContext('2d')!
      // Fill solid white backing for clean preview visibility
      ctx.fillStyle = '#FFFFFF'
      ctx.fillRect(0, 0, out.width, out.height)
      ctx.drawImage(src, 0, 0, out.width, out.height)
      return out.toDataURL('image/png').replace(/^data:image\/png;base64,/, '')
    })

    const ro = new ResizeObserver(() => {
      const cw = Math.max(container.clientWidth, 1)
      const ch = Math.max(container.clientHeight, 1)
      const asp = cw / ch
      const curH = ortho.top - ortho.bottom
      ortho.left = (-curH * asp) / 2
      ortho.right = (curH * asp) / 2
      ortho.updateProjectionMatrix()
      renderer.setSize(cw, ch)
    })
    ro.observe(container)

    let raf = 0
    const animate = () => {
      raf = requestAnimationFrame(animate)
      controls.update()
      const labels = labelGroupRef.current.children
      const curOrthoH = (ortho.top - ortho.bottom) / (ortho.zoom || 1)
      const hWorld = Math.max(curOrthoH, 0.5) * 0.052
      if (labels.length > 0) {
        for (const obj of labels) {
          const aspectSprite = Number(obj.userData?.labelAspect ?? 2.0)
          obj.scale.set(hWorld * aspectSprite, hWorld, 1)
        }
      }
      for (const obj of measureGroupRef.current.children) {
        if (obj instanceof THREE.Sprite) {
          const aspectSprite = Number(obj.userData?.labelAspect ?? 2.0)
          obj.scale.set(hWorld * aspectSprite * 1.05, hWorld * 1.05, 1)
        }
      }
      const valChildren = valueLabelGroupRef.current.children
      if (valChildren.length > 0) {
        const camDown = new THREE.Vector3(0, -1, 0).applyQuaternion(ortho.quaternion).normalize()
        for (const obj of valChildren) {
          const aspectSprite = Number(obj.userData?.labelAspect ?? 2.3)
          obj.scale.set(hWorld * aspectSprite * 0.9, hWorld * 0.9, 1)
          const base = obj.userData?.basePos as THREE.Vector3 | undefined
          if (base) {
            if (obj.userData?.offsetDown) {
              obj.position.copy(base).addScaledVector(camDown, hWorld * 0.85)
            } else {
              obj.position.copy(base)
            }
          }
        }
      }
      renderer.render(threeScene, ortho)
    }
    animate()

    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      wsClient.registerCaptureCallback(null)
      controls.removeEventListener('change', onControlChange)
      controls.dispose()
      disposeObjectTree(molGroupRef.current)
      disposeObjectTree(meshGroupRef.current)
      disposeLabelGroup(labelGroupRef.current)
      disposeLabelGroup(valueLabelGroupRef.current)
      disposeMeasureGroup(measureGroupRef.current)
      renderer.dispose()
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement)
      }
    }
  }, [setCameraPoseLocal])

  // Apply external camera updates (presets, bookmarks, auto-frame, MCP update_viewport)
  useEffect(() => {
    const ortho = cameraRef.current
    const controls = controlsRef.current
    const container = containerRef.current
    if (!ortho || !controls || !container) return

    suppressSyncRef.current = true
    const asp = container.clientWidth / Math.max(container.clientHeight, 1)
    const h = Math.max(camera.ortho_height_angstrom, 0.5)
    ortho.left = (-h * asp) / 2
    ortho.right = (h * asp) / 2
    ortho.top = h / 2
    ortho.bottom = -h / 2
    ortho.zoom = 1
    ortho.updateProjectionMatrix()

    const tgt = new THREE.Vector3(...camera.target)
    const vd = new THREE.Vector3(...camera.view_dir).normalize()
    const up = new THREE.Vector3(...camera.up).normalize()
    controls.target.copy(tgt)
    ortho.up.copy(up)
    ortho.position.copy(tgt).addScaledVector(vd, 40)
    ortho.lookAt(tgt)
    controls.update()
    window.setTimeout(() => {
      suppressSyncRef.current = false
    }, 30)
  }, [cameraVersion])

  // Rebuild molecular skeleton when atoms/bonds/style/hidden/selection change
  useEffect(() => {
    const grp = molGroupRef.current
    disposeObjectTree(grp)
    if (scene.molecule_style === 'hidden' || atoms.length === 0) return

    const hidden = new Set(scene.hidden_atom_indices)
    const selected = new Set(selectedAtomIndices)
    const measured = new Set(measureSelection)
    const sphereGeo = new THREE.SphereGeometry(1, 24, 24)
    const cylGeo = new THREE.CylinderGeometry(1, 1, 1, 16)

    for (const a of atoms) {
      if (hidden.has(a.index)) continue
      const rBase = COVALENT_VIS_RADIUS[a.element] ?? 0.52
      const r =
        scene.molecule_style === 'licorice'
          ? scene.bond_radius * 0.6
          : rBase * scene.atom_scale * (scene.molecule_style === 'ball_and_stick' ? 0.85 : 1.0)
      const col = new THREE.Color(
        measured.has(a.index) ? '#F59E0B' : selected.has(a.index) ? '#FACC15' : a.color_hex
      )
      const mat = new THREE.MeshStandardMaterial({
        color: col,
        roughness: 0.35,
        metalness: 0.1
      })
      const m = new THREE.Mesh(sphereGeo.clone(), mat)
      m.position.set(a.x, a.y, a.z)
      m.scale.setScalar(r)
      m.userData = { atomIndex: a.index }
      grp.add(m)
    }

    const upVec = new THREE.Vector3(0, 1, 0)
    const br = scene.bond_radius * 0.5
    for (const b of bonds) {
      if (hidden.has(b.a) || hidden.has(b.b)) continue
      const a1 = atoms[b.a]
      const a2 = atoms[b.b]
      if (!a1 || !a2) continue
      const p1 = new THREE.Vector3(a1.x, a1.y, a1.z)
      const p2 = new THREE.Vector3(a2.x, a2.y, a2.z)
      const dir = new THREE.Vector3().subVectors(p2, p1)
      const len = dir.length()
      if (len < 1e-4) continue
      const mat = new THREE.MeshStandardMaterial({ color: '#94A3B8', roughness: 0.45, metalness: 0.15 })
      const cyl = new THREE.Mesh(cylGeo.clone(), mat)
      cyl.position.copy(p1).add(p2).multiplyScalar(0.5)
      cyl.scale.set(br, len, br)
      cyl.quaternion.setFromUnitVectors(upVec, dir.normalize())
      cyl.userData = { bondAtoms: [b.a, b.b] }
      grp.add(cyl)
    }

    sphereGeo.dispose()
    cylGeo.dispose()
  }, [atoms, bonds, scene.molecule_style, scene.atom_scale, scene.bond_radius, scene.hidden_atom_indices, selectedAtomIndices, measureSelection])

  // Rebuild 3D geometry measurement lines & value sprites
  useEffect(() => {
    const grp = measureGroupRef.current
    disposeMeasureGroup(grp)
    if (atoms.length === 0 || scene.measurements.length === 0) return

    const byIdx = new Map<number, Atom>(atoms.map((a) => [a.index, a]))
    const darkText = !(background.mode === 'solid' || background.mode === 'gradient')

    for (const m of scene.measurements) {
      const res = computeMeasurementPreview(byIdx, m)
      if (!res) continue
      const geo = new THREE.BufferGeometry().setFromPoints(res.points)
      const lineMat = new THREE.LineDashedMaterial({
        color: new THREE.Color(m.color),
        dashSize: 0.22,
        gapSize: 0.14,
        depthTest: false,
        transparent: true,
        opacity: 0.95
      })
      const line = new THREE.Line(geo, lineMat)
      line.computeLineDistances()
      line.renderOrder = 9
      grp.add(line)

      const sprite = createLabelSprite(res.text, darkText)
      sprite.position.copy(res.anchor)
      sprite.renderOrder = 11
      grp.add(sprite)
    }
  }, [atoms, scene.measurements, background.mode])

  // Rebuild atom element name sprites when label settings / atoms / background change
  useEffect(() => {
    const grp = labelGroupRef.current
    disposeLabelGroup(grp)
    if (atoms.length === 0 || (!scene.label_all_atoms && scene.labeled_atom_indices.length === 0)) return

    const hidden = new Set(scene.hidden_atom_indices)
    const explicit = new Set(scene.labeled_atom_indices)
    const darkText = !(background.mode === 'solid' || background.mode === 'gradient')

    for (const a of atoms) {
      if (hidden.has(a.index)) continue
      const isAll = scene.label_all_atoms && !(scene.label_hide_hydrogen && a.element === 'H')
      if (!isAll && !explicit.has(a.index)) continue
      const text = scene.label_format === 'element' ? a.element : `${a.element}${a.index + 1}`
      const sprite = createLabelSprite(text, darkText)
      sprite.position.set(a.x, a.y, a.z)
      grp.add(sprite)
    }
  }, [
    atoms,
    scene.hidden_atom_indices,
    scene.label_all_atoms,
    scene.labeled_atom_indices,
    scene.label_format,
    scene.label_hide_hydrogen,
    background.mode
  ])

  // Rebuild atomic charge & bond-order value label sprites
  useEffect(() => {
    const grp = valueLabelGroupRef.current
    disposeLabelGroup(grp)
    const atomEntries = Object.entries(scene.atom_value_labels)
    if (atoms.length === 0 || (atomEntries.length === 0 && scene.bond_value_labels.length === 0)) return

    const hidden = new Set(scene.hidden_atom_indices)
    const explicit = new Set(scene.labeled_atom_indices)
    const byIdx = new Map<number, Atom>(atoms.map((a) => [a.index, a]))
    const darkText = !(background.mode === 'solid' || background.mode === 'gradient')

    for (const [key, text] of atomEntries) {
      const idx = Number(key)
      if (!Number.isFinite(idx) || hidden.has(idx) || !text) continue
      const atom = byIdx.get(idx)
      if (!atom) continue
      const num = Number(text)
      const fillColor = Number.isFinite(num)
        ? num < -1e-9
          ? darkText ? '#DC2626' : '#FCA5A5'
          : num > 1e-9
            ? darkText ? '#2563EB' : '#93C5FD'
            : undefined
        : undefined
      const sprite = createLabelSprite(text, darkText, { fillColor, renderOrder: 12 })
      const isAll = scene.label_all_atoms && !(scene.label_hide_hydrogen && atom.element === 'H')
      const basePos = new THREE.Vector3(atom.x, atom.y, atom.z)
      sprite.position.copy(basePos)
      sprite.userData = {
        ...sprite.userData,
        basePos,
        offsetDown: isAll || explicit.has(idx)
      }
      grp.add(sprite)
    }

    for (const b of scene.bond_value_labels) {
      if (hidden.has(b.atom_a) || hidden.has(b.atom_b) || !b.text) continue
      const aa = byIdx.get(b.atom_a)
      const ab = byIdx.get(b.atom_b)
      if (!aa || !ab) continue
      const sprite = createLabelSprite(b.text, darkText, { fillColor: b.color, renderOrder: 12 })
      const basePos = new THREE.Vector3(
        0.5 * (aa.x + ab.x),
        0.5 * (aa.y + ab.y),
        0.5 * (aa.z + ab.z)
      )
      sprite.position.copy(basePos)
      sprite.userData = { ...sprite.userData, basePos, offsetDown: false }
      grp.add(sprite)
    }
  }, [
    atoms,
    scene.hidden_atom_indices,
    scene.label_all_atoms,
    scene.labeled_atom_indices,
    scene.label_hide_hydrogen,
    scene.atom_value_labels,
    scene.bond_value_labels,
    background.mode
  ])

  // Close context menu on Escape or outside click
  useEffect(() => {
    if (!contextMenu) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setContextMenu(null)
    }
    const onDown = () => setContextMenu(null)
    window.addEventListener('keydown', onKey)
    window.addEventListener('pointerdown', onDown)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('pointerdown', onDown)
    }
  }, [contextMenu])

  // Fetch & render WSM1 isosurface meshes (supports 2x LOD drag & full-res release)
  const layerGeoKey = useMemo(
    () =>
      scene.layers
        .map((l) => {
          if (l.type === 'orbital_isosurface') {
            return `orb:${l.id}:${l.visible}:${l.cube_file}:${l.isovalue}:${l.positive_color}:${l.negative_color}:${l.opacity}:${l.dual_sign ?? true}`
          }
          if (l.type === 'esp_mapped_surface') {
            return `esp:${l.id}:${l.visible}:${l.density_cube}:${l.esp_cube}:${l.density_isovalue}`
          }
          if (l.type === 'dual_cube_isosurface') {
            return `dual:${l.id}:${l.visible}:${l.cube_a}:${l.cube_b}:${l.isovalue}:${l.color_a}:${l.color_b}:${l.opacity}`
          }
          return `bcp:${l.id}:${l.visible}:${l.sphere_radius}:${l.color}:${l.rcp_color ?? ''}:${l.ccp_color ?? ''}:${l.show_paths ?? true}:${l.path_color ?? ''}:${l.bcp_points.length}:${l.bond_paths?.length ?? 0}`
        })
        .join('|') + `|lod:${meshLod}`,
    [scene.layers, meshLod]
  )

  useEffect(() => {
    let cancelled = false
    const grp = meshGroupRef.current

    const loadMeshes = async () => {
      disposeObjectTree(grp)
      espMatRef.current = null
      let totalTris = 0
      const visible = scene.layers.filter((l) => l.visible)
      if (visible.length === 0) {
        setStats({ tris: 0, loading: false })
        return
      }
      setStats((s) => ({ ...s, loading: true }))

      try {
        for (const layer of visible) {
          if (layer.type === 'orbital_isosurface') {
            const orb = layer as OrbitalLayer
            const dualSign = orb.dual_sign !== false
            const posBuf = await api.fetchMeshWsm1(orb.cube_file, orb.isovalue, null, meshLod)
            const negBuf = dualSign ? await api.fetchMeshWsm1(orb.cube_file, -orb.isovalue, null, meshLod) : null
            if (cancelled) return
            const posDec = decodeWsm1ToGeometry(posBuf)
            const negDec = negBuf ? decodeWsm1ToGeometry(negBuf) : null
            totalTris += Math.floor((posDec.indexCount + (negDec?.indexCount ?? 0)) / 3)

            const posMat = new THREE.MeshStandardMaterial({
              color: new THREE.Color(orb.positive_color),
              transparent: orb.opacity < 0.999,
              opacity: orb.opacity,
              roughness: 0.28,
              metalness: 0.05,
              side: THREE.DoubleSide,
              depthWrite: orb.opacity >= 0.999
            })
            const posMesh = new THREE.Mesh(posDec.geometry, posMat)
            posMesh.renderOrder = 1
            grp.add(posMesh)

            if (negDec) {
              const negMat = new THREE.MeshStandardMaterial({
                color: new THREE.Color(orb.negative_color),
                transparent: orb.opacity < 0.999,
                opacity: orb.opacity,
                roughness: 0.28,
                metalness: 0.05,
                side: THREE.DoubleSide,
                depthWrite: orb.opacity >= 0.999
              })
              const negMesh = new THREE.Mesh(negDec.geometry, negMat)
              negMesh.renderOrder = 1
              grp.add(negMesh)
            }
          } else if (layer.type === 'esp_mapped_surface') {
            const esp = layer as EspLayer
            const buf = await api.fetchMeshWsm1(esp.density_cube, esp.density_isovalue, esp.esp_cube, meshLod)
            if (cancelled) return
            const dec = decodeWsm1ToGeometry(buf)
            totalTris += Math.floor(dec.indexCount / 3)
            const scale = esp.unit === 'kcal/mol' ? 627.5094740631 : esp.unit === 'eV' ? 27.211386245988 : 1.0
            const mat = createEspShaderMaterial(
              esp.colormap,
              esp.color_range[0] / scale,
              esp.color_range[1] / scale,
              esp.opacity
            )
            espMatRef.current = mat
            espColormapRef.current = esp.colormap
            const espMesh = new THREE.Mesh(dec.geometry, mat)
            espMesh.renderOrder = 1
            grp.add(espMesh)
          } else if (layer.type === 'dual_cube_isosurface') {
            const dual = layer as DualCubeLayer
            const [bufA, bufB] = await Promise.all([
              api.fetchMeshWsm1(dual.cube_a, dual.isovalue, null, meshLod),
              api.fetchMeshWsm1(dual.cube_b, dual.isovalue, null, meshLod)
            ])
            if (cancelled) return
            const decA = decodeWsm1ToGeometry(bufA)
            const decB = decodeWsm1ToGeometry(bufB)
            totalTris += Math.floor((decA.indexCount + decB.indexCount) / 3)
            const matA = new THREE.MeshStandardMaterial({
              color: new THREE.Color(dual.color_a),
              transparent: dual.opacity < 0.999,
              opacity: dual.opacity,
              roughness: 0.28,
              metalness: 0.05,
              side: THREE.DoubleSide,
              depthWrite: dual.opacity >= 0.999
            })
            const matB = new THREE.MeshStandardMaterial({
              color: new THREE.Color(dual.color_b),
              transparent: dual.opacity < 0.999,
              opacity: dual.opacity,
              roughness: 0.28,
              metalness: 0.05,
              side: THREE.DoubleSide,
              depthWrite: dual.opacity >= 0.999
            })
            const meshA = new THREE.Mesh(decA.geometry, matA)
            const meshB = new THREE.Mesh(decB.geometry, matB)
            meshA.renderOrder = 1
            meshB.renderOrder = 1
            grp.add(meshA)
            grp.add(meshB)
          } else if (layer.type === 'qtaim_bcp_overlay') {
            const bcp = layer as BcpOverlayLayer
            const sGeo = new THREE.SphereGeometry(bcp.sphere_radius, 18, 18)
            for (const pt of bcp.bcp_points) {
              const cpCol =
                pt.cp_type === '(3,+1)'
                  ? (bcp.rcp_color ?? '#EAB308')
                  : pt.cp_type === '(3,+3)'
                    ? (bcp.ccp_color ?? '#22C55E')
                    : bcp.color
              const sMat = new THREE.MeshStandardMaterial({
                color: new THREE.Color(cpCol),
                roughness: 0.25,
                metalness: 0.15
              })
              const m = new THREE.Mesh(sGeo.clone(), sMat)
              m.position.set(pt.x, pt.y, pt.z)
              if (pt.cp_type === '(3,+1)' || pt.cp_type === '(3,+3)') m.scale.setScalar(0.9)
              m.renderOrder = 2
              grp.add(m)
            }
            sGeo.dispose()
            if (bcp.show_paths !== false && Array.isArray(bcp.bond_paths) && bcp.bond_paths.length > 0) {
              const pathCol = new THREE.Color(bcp.path_color ?? '#F59E0B')
              for (const pathPts of bcp.bond_paths) {
                if (pathPts.length < 2) continue
                const vecs = pathPts.map((p) => new THREE.Vector3(p[0], p[1], p[2]))
                const lineGeo = new THREE.BufferGeometry().setFromPoints(vecs)
                const lineMat = new THREE.LineBasicMaterial({ color: pathCol, transparent: true, opacity: 0.92 })
                const line = new THREE.Line(lineGeo, lineMat)
                line.renderOrder = 2
                grp.add(line)
              }
            }
          }
        }
        if (!cancelled) setStats({ tris: totalTris, loading: false })
      } catch {
        if (!cancelled) setStats({ tris: 0, loading: false })
      }
    }

    void loadMeshes()
    return () => {
      cancelled = true
    }
  }, [layerGeoKey])

  // 0ms GPU uniform update when ESP colormap / range / opacity change (NO mesh reload!)
  useEffect(() => {
    const mat = espMatRef.current
    if (!mat || !activeEspLayer) return
    const scale =
      activeEspLayer.unit === 'kcal/mol' ? 627.5094740631 : activeEspLayer.unit === 'eV' ? 27.211386245988 : 1.0
    const prevTrans = mat.transparent
    mat.uniforms.uMin.value = activeEspLayer.color_range[0] / scale
    mat.uniforms.uMax.value = activeEspLayer.color_range[1] / scale
    mat.uniforms.uOpacity.value = activeEspLayer.opacity
    mat.transparent = activeEspLayer.opacity < 0.999
    mat.depthWrite = activeEspLayer.opacity >= 0.999
    if (mat.transparent !== prevTrans) {
      mat.needsUpdate = true
    }
    if (espColormapRef.current !== activeEspLayer.colormap) {
      mat.uniforms.uLut.value?.dispose?.()
      mat.uniforms.uLut.value = buildLutTexture(activeEspLayer.colormap)
      espColormapRef.current = activeEspLayer.colormap
    }
  }, [activeEspLayer?.colormap, activeEspLayer?.color_range, activeEspLayer?.unit, activeEspLayer?.opacity])

  // Shift+Drag marquee box to hide atoms; click to pick atom; right-click (no drag) opens atom label menu
  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (contextMenu) setContextMenu(null)
    if (e.button === 2) {
      rightDownRef.current = { x: e.clientX, y: e.clientY }
      return
    }
    if (!e.shiftKey || e.button !== 0 || !containerRef.current) return
    e.stopPropagation()
    const rect = containerRef.current.getBoundingClientRect()
    boxStartRef.current = { x: e.clientX - rect.left, y: e.clientY - rect.top }
    setBoxRect({ x: boxStartRef.current.x, y: boxStartRef.current.y, w: 0, h: 0 })
    if (controlsRef.current) controlsRef.current.enabled = false
  }

  const handleContextMenu = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault()
    if (!containerRef.current || !cameraRef.current) return
    if (rightDownRef.current) {
      const moved = Math.hypot(e.clientX - rightDownRef.current.x, e.clientY - rightDownRef.current.y)
      rightDownRef.current = null
      if (moved > 5) return
    }
    const rect = containerRef.current.getBoundingClientRect()
    const ndc = new THREE.Vector2(
      ((e.clientX - rect.left) / rect.width) * 2 - 1,
      -((e.clientY - rect.top) / rect.height) * 2 + 1
    )
    const rc = new THREE.Raycaster()
    rc.setFromCamera(ndc, cameraRef.current)
    const hits = rc.intersectObjects(molGroupRef.current.children, false)
    const atomHit = hits.find((h) => typeof h.object.userData?.atomIndex === 'number')
    const bondHit = !atomHit ? hits.find((h) => Array.isArray(h.object.userData?.bondAtoms)) : undefined
    const menuX = Math.min(Math.max(8, e.clientX - rect.left), Math.max(8, rect.width - 210))
    const menuY = Math.min(Math.max(8, e.clientY - rect.top), Math.max(8, rect.height - 190))

    if (atomHit) {
      const idx = atomHit.object.userData.atomIndex as number
      const atom = atoms.find((a) => a.index === idx)
      setContextMenu({ x: menuX, y: menuY, atomIndex: idx, element: atom?.element ?? '?', bondAtoms: null })
    } else if (bondHit) {
      const pair = bondHit.object.userData.bondAtoms as [number, number]
      setContextMenu({ x: menuX, y: menuY, atomIndex: null, bondAtoms: pair })
    } else {
      setContextMenu({ x: menuX, y: menuY, atomIndex: null, bondAtoms: null })
    }
  }

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!boxStartRef.current || !containerRef.current) return
    const rect = containerRef.current.getBoundingClientRect()
    const cx = e.clientX - rect.left
    const cy = e.clientY - rect.top
    const sx = boxStartRef.current.x
    const sy = boxStartRef.current.y
    setBoxRect({ x: Math.min(sx, cx), y: Math.min(sy, cy), w: Math.abs(cx - sx), h: Math.abs(cy - sy) })
  }

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!containerRef.current || !cameraRef.current) return
    if (boxStartRef.current && boxRect && boxRect.w > 6 && boxRect.h > 6) {
      const rect = containerRef.current.getBoundingClientRect()
      const ortho = cameraRef.current
      const toHide: number[] = []
      for (const a of atoms) {
        const p = new THREE.Vector3(a.x, a.y, a.z).project(ortho)
        const sx = (p.x * 0.5 + 0.5) * rect.width
        const sy = (-p.y * 0.5 + 0.5) * rect.height
        if (sx >= boxRect.x && sx <= boxRect.x + boxRect.w && sy >= boxRect.y && sy <= boxRect.y + boxRect.h) {
          toHide.push(a.index)
        }
      }
      if (toHide.length > 0) hideAtoms(toHide)
      boxStartRef.current = null
      setBoxRect(null)
      if (controlsRef.current) controlsRef.current.enabled = true
      return
    }
    if (boxStartRef.current) {
      boxStartRef.current = null
      setBoxRect(null)
      if (controlsRef.current) controlsRef.current.enabled = true
    }

    // Light single-click raycast picking for atoms
    if (!e.shiftKey && e.button === 0) {
      const rect = containerRef.current.getBoundingClientRect()
      const ndc = new THREE.Vector2(
        ((e.clientX - rect.left) / rect.width) * 2 - 1,
        -((e.clientY - rect.top) / rect.height) * 2 + 1
      )
      const rc = new THREE.Raycaster()
      rc.setFromCamera(ndc, cameraRef.current)
      const hits = rc.intersectObjects(molGroupRef.current.children, false)
      const atomHit = hits.find((h) => typeof h.object.userData?.atomIndex === 'number')
      if (atomHit) {
        const idx = atomHit.object.userData.atomIndex as number
        if (measureMode) {
          pickAtomForMeasure(idx)
        } else if (e.ctrlKey || e.metaKey || multiSelectMode) {
          toggleSelectAtom(idx)
        } else {
          setSelectedAtoms([idx])
        }
      }
    }
  }

  const isLightText =
    colorbar.text_color_mode === 'light' ||
    (colorbar.text_color_mode === 'auto' && (background.mode === 'solid' || background.mode === 'gradient'))

  const fmtTick = (v: number) => (Math.abs(v) < 1e-6 ? '0.0' : `${v > 0 ? '+' : ''}${v.toFixed(1)}`)

  const isAtomCurrentlyLabeled = (idx: number): boolean => {
    const atom = atoms.find((a) => a.index === idx)
    if (!atom) return false
    const isAll = scene.label_all_atoms && !(scene.label_hide_hydrogen && atom.element === 'H')
    return isAll || scene.labeled_atom_indices.includes(idx)
  }

  return (
    <div
      className={`relative w-full h-full overflow-hidden ${background.mode === 'transparent' ? 'checkerboard-bg' : ''}`}
      style={backgroundStyle(background)}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onContextMenu={handleContextMenu}
      onWheel={() => {
        if (contextMenu) setContextMenu(null)
      }}
    >
      <div ref={containerRef} className="w-full h-full" />

      {/* Right-click context menu for per-atom element labeling */}
      {contextMenu && (
        <div
          className="absolute z-30 w-56 rounded-md border border-slate-600 bg-slate-900/95 py-1 text-[13px] text-slate-100 shadow-2xl backdrop-blur-sm"
          style={{ left: contextMenu.x, top: contextMenu.y }}
          onPointerDown={(e) => e.stopPropagation()}
        >
          {contextMenu.atomIndex !== null ? (
            <>
              <div className="border-b border-slate-700 px-3 py-1.5 font-mono text-[11px] font-semibold text-sky-300">
                原子 {contextMenu.element}
                {contextMenu.atomIndex + 1}
              </div>
              <button
                onClick={() => {
                  toggleAtomLabel(contextMenu.atomIndex!)
                  setContextMenu(null)
                }}
                className="flex w-full items-center justify-between px-3 py-1.5 text-left hover:bg-slate-700/80"
              >
                <span>
                  {isAtomCurrentlyLabeled(contextMenu.atomIndex)
                    ? '取消标注该原子'
                    : `标注该原子名称 (${
                        scene.label_format === 'element'
                          ? contextMenu.element
                          : `${contextMenu.element}${contextMenu.atomIndex + 1}`
                      })`}
                </span>
              </button>
              <button
                onClick={() => {
                  labelOnlyAtom(contextMenu.atomIndex!)
                  setContextMenu(null)
                }}
                className="flex w-full items-center px-3 py-1.5 text-left hover:bg-slate-700/80"
              >
                仅标注该原子
              </button>
              {contextMenu.element && (
                <button
                  onClick={() => {
                    labelElementGroup(contextMenu.element!)
                    setContextMenu(null)
                  }}
                  className="flex w-full items-center px-3 py-1.5 text-left hover:bg-slate-700/80"
                >
                  标注所有 {contextMenu.element} 原子
                </button>
              )}
              <div className="my-1 border-t border-slate-700" />
              <button
                onClick={() => {
                  hideAtoms([contextMenu.atomIndex!])
                  setContextMenu(null)
                }}
                className="flex w-full items-center px-3 py-1.5 text-left text-amber-300 hover:bg-slate-700/80"
              >
                隐藏该原子
              </button>
            </>
          ) : contextMenu.bondAtoms ? (
            (() => {
              const [ba, bb] = contextMenu.bondAtoms!
              const aa = atoms.find((x) => x.index === ba)
              const ab = atoms.find((x) => x.index === bb)
              const bondTitle = `${aa?.element ?? '?'}${ba + 1}–${ab?.element ?? '?'}${bb + 1}`
              const boField = lastTableKind === 'lbo' ? 'lbo' : lastTableKind === 'mayer' ? 'mayer_bo' : null
              const boColor = lastTableKind === 'lbo' ? '#0D9488' : '#0284C7'
              const matchedRow = boField
                ? tableRows.find(
                    (r) =>
                      (Number(r.atom_a_idx) === ba && Number(r.atom_b_idx) === bb) ||
                      (Number(r.atom_a_idx) === bb && Number(r.atom_b_idx) === ba)
                  )
                : undefined
              const boVal = boField && matchedRow && typeof matchedRow[boField] === 'number' ? Number(matchedRow[boField]) : null
              const marked = scene.bond_value_labels.some(
                (l) => (l.atom_a === ba && l.atom_b === bb) || (l.atom_a === bb && l.atom_b === ba)
              )
              return (
                <>
                  <div className="border-b border-slate-700 px-3 py-1.5 font-mono text-[11px] font-semibold text-teal-300">
                    化学键 {bondTitle}
                  </div>
                  {boVal !== null ? (
                    <>
                      <div className="px-3 py-1 font-mono text-[10px] text-slate-300">
                        {lastTableKind === 'lbo' ? 'LBO' : 'Mayer'} = {boVal.toFixed(4)}
                      </div>
                      <button
                        onClick={() => {
                          toggleBondOrderLabel(ba, bb, boVal.toFixed(2), boColor)
                          setContextMenu(null)
                        }}
                        className="flex w-full items-center px-3 py-1.5 text-left hover:bg-slate-700/80"
                      >
                        {marked ? '取消该键键级标注' : `标注该键键级 (${boVal.toFixed(2)})`}
                      </button>
                      <button
                        onClick={() => {
                          setOnlyBondOrderLabel(ba, bb, boVal.toFixed(2), boColor)
                          setContextMenu(null)
                        }}
                        className="flex w-full items-center px-3 py-1.5 text-left text-teal-300 hover:bg-slate-700/80"
                      >
                        仅标注该键键级
                      </button>
                    </>
                  ) : (
                    <div className="px-3 py-2 text-[10px] leading-relaxed text-slate-400">
                      先运行 Mayer 或 LBO 键级分析即可单独标注此键数值
                    </div>
                  )}
                </>
              )
            })()
          ) : (
            <>
              <button
                onClick={() => {
                  setLabelAllAtoms(!scene.label_all_atoms)
                  setContextMenu(null)
                }}
                className="flex w-full items-center px-3 py-1.5 text-left hover:bg-slate-700/80"
              >
                {scene.label_all_atoms ? '关闭全部标注' : '标注全部原子'}
              </button>
              <button
                onClick={() => {
                  setMeasureMode(!measureMode)
                  setContextMenu(null)
                }}
                className="flex w-full items-center px-3 py-1.5 text-left text-amber-300 hover:bg-slate-700/80"
              >
                {measureMode ? '退出测量模式' : '开启几何测量模式'}
              </button>
              {scene.labeled_atom_indices.length > 0 && (
                <button
                  onClick={() => {
                    clearAtomLabels()
                    setContextMenu(null)
                  }}
                  className="flex w-full items-center px-3 py-1.5 text-left hover:bg-slate-700/80"
                >
                  清除所有单独标注
                </button>
              )}
              {scene.hidden_atom_indices.length > 0 && (
                <button
                  onClick={() => {
                    showAllAtoms()
                    setContextMenu(null)
                  }}
                  className="flex w-full items-center px-3 py-1.5 text-left text-amber-300 hover:bg-slate-700/80"
                >
                  恢复全部隐藏原子
                </button>
              )}
            </>
          )}
        </div>
      )}

      {/* Empty state hint */}
      {atoms.length === 0 && scene.layers.length === 0 && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-center">
          <div className="pointer-events-none rounded-lg border border-dashed border-slate-400/50 bg-slate-900/65 px-7 py-6 text-slate-200 backdrop-blur-sm">
            <p className="text-base font-semibold">拖入量化文件开始分析</p>
            <p className="mt-1.5 text-xs text-slate-400">支持 .chk（自动转换）/ .fch / .fchk / .wfx / .molden / .out / .log / .cub / .mwproj</p>
          </div>
          {recentFiles.length > 0 && (
            <div className="flex max-w-lg flex-wrap justify-center gap-2 px-4">
              {recentFiles.slice(0, 5).map((fp) => (
                <button
                  key={fp}
                  onClick={() => void loadFile(fp)}
                  className="rounded-md border border-slate-600 bg-slate-900/80 px-3 py-1 font-mono text-xs text-slate-200 hover:border-ws-accent hover:text-white"
                  title={fp}
                >
                  {fp.split(/[\\/]/).pop()}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* A1/A2: Floating Multi-Select & Plane Alignment Toolbar */}
      {atoms.length > 0 && !measureMode && (selectedAtomIndices.length > 0 || multiSelectMode) && (
        <div
          className="absolute left-3 top-3 z-20 flex flex-wrap items-center gap-2 rounded-lg border border-sky-500/60 bg-slate-900/90 px-3 py-1.5 text-xs text-slate-100 shadow-xl backdrop-blur-sm"
          onPointerDown={(e) => e.stopPropagation()}
        >
          <span className="font-semibold text-sky-300">
            已选 {selectedAtomIndices.length} 个原子
            {selectedAtomIndices.length > 0 && (
              <span className="ml-1 font-mono text-slate-300">({formatAtomRanges(selectedAtomIndices)})</span>
            )}
          </span>
          <button
            onClick={() => setMultiSelectMode(!multiSelectMode)}
            className={`rounded px-2 py-0.5 ${multiSelectMode ? 'bg-sky-600 text-white' : 'bg-slate-700 text-slate-200 hover:bg-slate-600'}`}
          >
            {multiSelectMode ? '多选: 开' : '多选模式'}
          </button>
          {selectedAtomIndices.length === 3 && (
            <button
              onClick={alignCameraToThreeAtoms}
              className="rounded bg-indigo-600 px-2 py-0.5 font-medium text-white hover:bg-indigo-500"
            >
              3点定XY平面
            </button>
          )}
          {selectedAtomIndices.length > 0 && (
            <>
              <button
                onClick={() => { hideAtoms(selectedAtomIndices); clearSelectedAtoms() }}
                className="rounded bg-amber-700/80 px-2 py-0.5 text-white hover:bg-amber-600"
              >
                隐藏选中
              </button>
              <button
                onClick={clearSelectedAtoms}
                className="rounded bg-slate-700 px-2 py-0.5 hover:bg-slate-600"
              >
                清空
              </button>
            </>
          )}
        </div>
      )}

      {/* B6: Floating Geometry Measurement Toolbar */}
      {measureMode && (
        <div
          className="absolute left-3 top-3 z-20 flex flex-wrap items-center gap-1.5 rounded-lg border border-amber-500/60 bg-slate-900/90 px-3 py-1.5 text-[11px] text-slate-100 shadow-xl backdrop-blur-sm"
          onPointerDown={(e) => e.stopPropagation()}
        >
          <span className="font-semibold text-amber-300">测量模式</span>
          <span className="font-mono text-slate-300">
            {measureSelection.length === 0
              ? '点击拾取 2/3/4 个原子'
              : measureSelection
                  .map((i) => {
                    const a = atoms.find((x) => x.index === i)
                    return a ? `${a.element}${a.index + 1}` : `#${i + 1}`
                  })
                  .join(' → ')}
          </span>
          <button
            disabled={measureSelection.length < 2}
            onClick={() => commitMeasurement('distance')}
            className="rounded bg-amber-600 px-2 py-0.5 text-white hover:bg-amber-500 disabled:opacity-40"
          >
            标键长 (2)
          </button>
          <button
            disabled={measureSelection.length < 3}
            onClick={() => commitMeasurement('angle')}
            className="rounded bg-emerald-600 px-2 py-0.5 text-white hover:bg-emerald-500 disabled:opacity-40"
          >
            标键角 (3)
          </button>
          <button
            disabled={measureSelection.length < 4}
            onClick={() => commitMeasurement('dihedral')}
            className="rounded bg-purple-600 px-2 py-0.5 text-white hover:bg-purple-500 disabled:opacity-40"
          >
            标二面角 (4)
          </button>
          <button
            onClick={resetMeasureSelection}
            className="rounded bg-slate-700 px-2 py-0.5 hover:bg-slate-600"
          >
            重置
          </button>
          <button
            onClick={() => setMeasureMode(false)}
            className="rounded bg-slate-800 px-2 py-0.5 text-slate-300 hover:bg-slate-700"
          >
            退出
          </button>
        </div>
      )}

      {/* Marquee hide box */}
      {boxRect && (
        <div
          className="pointer-events-none absolute border border-blue-400 bg-blue-500/20"
          style={{ left: boxRect.x, top: boxRect.y, width: boxRect.w, height: boxRect.h }}
        />
      )}

      {/* Live ESP Colorbar preview overlay (0ms synced) */}
      {colorbar.enabled && activeEspLayer && (
        <div
          className={`pointer-events-none absolute right-5 top-1/2 -translate-y-1/2 flex items-center gap-2 rounded px-2 py-2 ${
            isLightText ? 'text-slate-100' : 'text-slate-900'
          }`}
        >
          <div
            className={`h-48 w-4 rounded-sm border ${isLightText ? 'border-slate-200/80' : 'border-slate-800/80'}`}
            style={{ background: cssLinearGradientForColormap(activeEspLayer.colormap) }}
          />
          <div className="flex h-48 flex-col justify-between font-mono text-[10px]">
            <span>{fmtTick(activeEspLayer.color_range[1])}</span>
            <span>{fmtTick(0.5 * (activeEspLayer.color_range[0] + activeEspLayer.color_range[1]))}</span>
            <span>{fmtTick(activeEspLayer.color_range[0])}</span>
          </div>
          <span className="text-[10px] font-semibold [writing-mode:vertical-rl]">
            {colorbar.title} ({activeEspLayer.unit})
          </span>
        </div>
      )}

      {/* Bottom HUD */}
      <div className="pointer-events-none absolute bottom-2 left-3 right-3 flex items-center justify-between font-mono text-xs">
        <span className="rounded bg-black/50 px-2.5 py-1 text-slate-200 backdrop-blur-sm">
          正交锁定 · Ctrl+点击多选 · Shift+框选隐藏 · 右键原子/键标注 · 面数: {(stats.tris / 1000).toFixed(1)}k {stats.loading ? '· 加载网格…' : ''}
        </span>
        {atoms.length > 0 && (
          <span className="rounded bg-black/50 px-2.5 py-1 text-slate-200 backdrop-blur-sm">
            视口高度: {camera.ortho_height_angstrom.toFixed(2)} Å
          </span>
        )}
      </div>
    </div>
  )
}
