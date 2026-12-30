import * as THREE from 'three'

export interface DecodedWsm1 {
  vertexCount: number
  indexCount: number
  hasScalars: boolean
  bbox: [number, number, number, number, number, number]
  geometry: THREE.BufferGeometry
}

export function decodeWsm1ToGeometry(buffer: ArrayBuffer): DecodedWsm1 {
  if (buffer.byteLength < 44) {
    throw new Error('Truncated WSM1 binary header')
  }
  const view = new DataView(buffer)
  const magic =
    String.fromCharCode(view.getUint8(0)) +
    String.fromCharCode(view.getUint8(1)) +
    String.fromCharCode(view.getUint8(2)) +
    String.fromCharCode(view.getUint8(3))
  if (magic !== 'WSM1') {
    throw new Error(`Invalid WSM1 magic: ${magic}`)
  }
  const version = view.getUint32(4, true)
  if (version !== 1) {
    throw new Error(`Unsupported WSM1 version: ${version}`)
  }
  const flags = view.getUint32(8, true)
  const vertexCount = view.getUint32(12, true)
  const indexCount = view.getUint32(16, true)
  const bbox: [number, number, number, number, number, number] = [
    view.getFloat32(20, true),
    view.getFloat32(24, true),
    view.getFloat32(28, true),
    view.getFloat32(32, true),
    view.getFloat32(36, true),
    view.getFloat32(40, true)
  ]
  const hasScalars = (flags & 1) !== 0

  let offset = 44
  const positions = new Float32Array(buffer.slice(offset, offset + vertexCount * 12))
  offset += vertexCount * 12
  const normals = new Float32Array(buffer.slice(offset, offset + vertexCount * 12))
  offset += vertexCount * 12
  const indices = new Uint32Array(buffer.slice(offset, offset + indexCount * 4))
  offset += indexCount * 4

  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  geometry.setAttribute('normal', new THREE.BufferAttribute(normals, 3))
  geometry.setIndex(new THREE.BufferAttribute(indices, 1))

  if (hasScalars && offset + vertexCount * 4 <= buffer.byteLength) {
    const scalars = new Float32Array(buffer.slice(offset, offset + vertexCount * 4))
    geometry.setAttribute('aScalar', new THREE.BufferAttribute(scalars, 1))
  }
  geometry.computeBoundingSphere()
  return { vertexCount, indexCount, hasScalars, bbox, geometry }
}
