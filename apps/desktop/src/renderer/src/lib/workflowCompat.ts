import type { WorkflowId } from '@/types'

export const WAVEFUNCTION_EXTS = new Set(['.chk', '.fch', '.fchk', '.wfx', '.wfn', '.molden', '.mwfn'])
export const LOG_EXTS = new Set(['.out', '.log'])
export const CUBE_EXTS = new Set(['.cub', '.cube'])

export interface WorkflowAvailability {
  enabled: boolean
  reason: string | null
}

export function getFileExtension(filePath: string | null): string {
  if (!filePath) return ''
  const name = filePath.split(/[\\/]/).pop() ?? ''
  const dot = name.lastIndexOf('.')
  return dot >= 0 ? name.slice(dot).toLowerCase() : ''
}

export function getWorkflowAvailability(workflowId: WorkflowId, activeFile: string | null): WorkflowAvailability {
  if (!activeFile) return { enabled: true, reason: null }
  const ext = getFileExtension(activeFile)
  const label = ext || '未知格式'

  switch (workflowId) {
    case 'module1_orbital':
      return WAVEFUNCTION_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，分子轨道分析需要波函数文件（.chk / .fch / .fchk / .wfx / .molden）。`
          }
    case 'module2_esp':
      return WAVEFUNCTION_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，表面静电势（ESP）分析需要波函数文件（.chk / .fch / .fchk / .wfx / .molden）。`
          }
    case 'module3_igmh_nci':
      return WAVEFUNCTION_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，弱相互作用（NCI-RDG / IGMH）分析需要波函数文件（.chk / .fch / .fchk / .wfx / .molden）。`
          }
    case 'module4_hole_electron':
      return WAVEFUNCTION_EXTS.has(ext) || LOG_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，激发态分析需要波函数文件（.chk / .fch / .fchk）或 TDDFT 输出文件（.out / .log）。`
          }
    case 'module5_qtaim_charges':
      return WAVEFUNCTION_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，原子电荷 / Mayer / LBO / NAdO / AIM 拓扑分析需要波函数文件（.chk / .fch / .fchk / .wfx / .molden）。`
          }
    case 'module5_grid_diff':
      return WAVEFUNCTION_EXTS.has(ext) || CUBE_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，空间格点与差分密度需要波函数文件或 .cub/.cube 格点文件。`
          }
    case 'module5_cdft':
      return WAVEFUNCTION_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，简缩福井函数与双描述符 (CDFT) 需要波函数文件（.chk / .fch / .fchk / .wfx / .mwfn）。`
          }
    case 'module5_plane2d':
      return WAVEFUNCTION_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，2D 平面填色等高线图需要波函数文件（.chk / .fch / .fchk / .wfx / .molden）。`
          }
    case 'module6_tdos':
      return WAVEFUNCTION_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}，TDOS 态密度需要包含轨道与基组信息的波函数文件（.chk / .fch / .fchk / .wfx / .molden）。`
          }
    case 'module6_uvvis':
      return LOG_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}（不含 TDDFT 激发态与振子强度数据），UV-Vis 光谱必须使用 Gaussian 输出文件（.out / .log）。`
          }
    case 'module6_ecd':
      return LOG_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}（不含 TDDFT 旋光强度数据），ECD 圆二色谱必须使用 Gaussian 输出文件（.out / .log）。`
          }
    case 'module6_ir':
      return LOG_EXTS.has(ext)
        ? { enabled: true, reason: null }
        : {
            enabled: false,
            reason: `当前文件为 ${label}（不含振动频率与红外强度数据），IR 红外光谱必须使用含 Freq 计算的 Gaussian 输出文件（.out / .log）。`
          }
    case 'module7_reaction_profile':
      return { enabled: true, reason: null }
    default:
      return { enabled: true, reason: null }
  }
}

export function getDefaultWorkflowForFile(filePath: string): WorkflowId {
  const ext = getFileExtension(filePath)
  if (CUBE_EXTS.has(ext)) return 'module5_grid_diff'
  return LOG_EXTS.has(ext) ? 'module6_uvvis' : 'module1_orbital'
}
