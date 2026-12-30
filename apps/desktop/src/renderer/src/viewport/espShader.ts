import * as THREE from 'three'

export type ColormapName = 'RWB' | 'BWR' | 'BGR' | 'RdBu_r' | 'viridis' | 'coolwarm'

const COLORMAP_STOPS: Record<ColormapName, Array<[number, number, number, number]>> = {
  RWB: [
    [0.0, 214, 39, 40],
    [0.5, 255, 255, 255],
    [1.0, 31, 119, 180]
  ],
  BWR: [
    [0.0, 31, 119, 180],
    [0.5, 255, 255, 255],
    [1.0, 214, 39, 40]
  ],
  BGR: [
    [0.0, 29, 78, 216],
    [0.25, 6, 182, 212],
    [0.5, 22, 163, 74],
    [0.75, 234, 179, 8],
    [1.0, 220, 38, 38]
  ],
  RdBu_r: [
    [0.0, 178, 24, 43],
    [0.5, 247, 247, 247],
    [1.0, 33, 102, 172]
  ],
  viridis: [
    [0.0, 68, 1, 84],
    [0.25, 59, 82, 139],
    [0.5, 33, 145, 140],
    [0.75, 94, 201, 98],
    [1.0, 253, 231, 37]
  ],
  coolwarm: [
    [0.0, 59, 76, 192],
    [0.5, 221, 221, 221],
    [1.0, 180, 4, 38]
  ]
}

export function buildLutTexture(name: ColormapName): THREE.DataTexture {
  const stops = COLORMAP_STOPS[name] ?? COLORMAP_STOPS.RWB
  const width = 256
  const data = new Uint8Array(width * 4)
  for (let i = 0; i < width; i++) {
    const t = i / (width - 1)
    let left = stops[0]
    let right = stops[stops.length - 1]
    for (let s = 0; s < stops.length - 1; s++) {
      if (t >= stops[s][0] && t <= stops[s + 1][0]) {
        left = stops[s]
        right = stops[s + 1]
        break
      }
    }
    const span = Math.max(right[0] - left[0], 1e-6)
    const u = (t - left[0]) / span
    data[i * 4 + 0] = Math.round(left[1] + (right[1] - left[1]) * u)
    data[i * 4 + 1] = Math.round(left[2] + (right[2] - left[2]) * u)
    data[i * 4 + 2] = Math.round(left[3] + (right[3] - left[3]) * u)
    data[i * 4 + 3] = 255
  }
  const tex = new THREE.DataTexture(data, width, 1, THREE.RGBAFormat)
  tex.minFilter = THREE.LinearFilter
  tex.magFilter = THREE.LinearFilter
  tex.wrapS = THREE.ClampToEdgeWrapping
  tex.wrapT = THREE.ClampToEdgeWrapping
  tex.needsUpdate = true
  return tex
}

export function cssLinearGradientForColormap(name: ColormapName): string {
  const stops = COLORMAP_STOPS[name] ?? COLORMAP_STOPS.RWB
  // CSS top -> bottom should go max -> min (matching vertical scientific colorbar)
  const parts = [...stops].reverse().map(([t, r, g, b]) => `rgb(${r},${g},${b}) ${Math.round((1 - t) * 100)}%`)
  return `linear-gradient(to bottom, ${parts.join(', ')})`
}

const VERT_SHADER = /* glsl */ `
attribute float aScalar;
varying float vScalar;
varying vec3 vNormalView;
varying vec3 vViewPos;

void main() {
  vScalar = aScalar;
  vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
  vViewPos = -mvPos.xyz;
  vNormalView = normalize(normalMatrix * normal);
  gl_Position = projectionMatrix * mvPos;
}
`

const FRAG_SHADER = /* glsl */ `
uniform sampler2D uLut;
uniform float uMin;
uniform float uMax;
uniform float uOpacity;
varying float vScalar;
varying vec3 vNormalView;
varying vec3 vViewPos;

void main() {
  float t = clamp((vScalar - uMin) / max(uMax - uMin, 1e-6), 0.0, 1.0);
  vec3 baseColor = texture2D(uLut, vec2(t, 0.5)).rgb;

  vec3 N = normalize(vNormalView);
  if (!gl_FrontFacing) N = -N;
  vec3 V = normalize(vViewPos);
  vec3 L1 = normalize(vec3(0.45, 0.65, 0.85));
  vec3 L2 = normalize(vec3(-0.6, -0.3, 0.5));

  float diff1 = max(dot(N, L1), 0.0);
  float diff2 = max(dot(N, L2), 0.0) * 0.35;
  vec3 H = normalize(L1 + V);
  float spec = pow(max(dot(N, H), 0.0), 42.0) * 0.32;

  vec3 shaded = baseColor * (0.34 + 0.58 * diff1 + diff2) + vec3(spec);
  gl_FragColor = vec4(shaded, uOpacity);
}
`

export function createEspShaderMaterial(
  colormap: ColormapName,
  vminAu: number,
  vmaxAu: number,
  opacity: number
): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: VERT_SHADER,
    fragmentShader: FRAG_SHADER,
    transparent: opacity < 0.999,
    side: THREE.DoubleSide,
    depthWrite: opacity >= 0.999,
    uniforms: {
      uLut: { value: buildLutTexture(colormap) },
      uMin: { value: vminAu },
      uMax: { value: vmaxAu },
      uOpacity: { value: opacity }
    }
  })
}
