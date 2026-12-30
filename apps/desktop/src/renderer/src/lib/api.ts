import type {
  Atom,
  BackgroundSpec,
  Bond,
  CameraPose,
  ColorbarSpec,
  EngineConfig,
  EngineProbes,
  IrcTrajectoryData,
  PanelComposeRequest,
  PanelComposeResult,
  Plot2DSettings,
  ProjectState,
  ReactionProfileRequest,
  ReactionProfileResult,
  RenderSettings,
  RunsStorageSummary,
  SceneSpec,
  TaskEntry
} from '@/types'

let baseUrl = 'http://127.0.0.1:18765'
let authToken = ''

export function configureApi(url: string, token: string): void {
  baseUrl = url.replace(/\/+$/, '')
  authToken = token
}

function headers(json = true): Record<string, string> {
  const h: Record<string, string> = {}
  if (authToken) h['Authorization'] = `Bearer ${authToken}`
  if (json) h['Content-Type'] = 'application/json'
  return h
}

async function reqJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${baseUrl}${path}`, {
    ...init,
    headers: { ...headers(true), ...(init?.headers as Record<string, string> | undefined) }
  })
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`
    try {
      const err = await res.json()
      msg = err?.detail?.error?.message || err?.error?.message || msg
    } catch {
      // ignore parse failure
    }
    throw new Error(msg)
  }
  return (await res.json()) as T
}

export const api = {
  health: () => reqJson<EngineProbes>('/api/v1/health?probe=1'),
  getConfig: () => reqJson<EngineConfig>('/api/v1/config'),
  putConfig: (cfg: EngineConfig) =>
    reqJson<{ config: EngineConfig; probes: EngineProbes }>('/api/v1/config', {
      method: 'PUT',
      body: JSON.stringify(cfg)
    }),

  checkPath: (filePath: string) =>
    reqJson<{ path: string; exists: boolean; ext: string; size_bytes: number; non_ascii_warning: string | null }>(
      '/api/v1/files/check-path',
      { method: 'POST', body: JSON.stringify({ path: filePath }) }
    ),

  convertChk: (chkPath: string, saveCopyBesideSource = false) =>
    reqJson<{ fchk_path: string; arch_used: string; elapsed_sec: number; size_bytes: number }>(
      '/api/v1/files/convert-chk',
      { method: 'POST', body: JSON.stringify({ chk_path: chkPath, save_copy_beside_source: saveCopyBesideSource }) }
    ),

  inspectFile: (filePath: string) =>
    reqJson<Record<string, unknown>>('/api/v1/files/inspect', {
      method: 'POST',
      body: JSON.stringify({ file_path: filePath })
    }),

  getGeometry: (pdbPath: string) =>
    reqJson<{ atoms: Atom[]; bonds: Bond[]; auto_camera: CameraPose }>(
      `/api/v1/files/geometry?pdb_path=${encodeURIComponent(pdbPath)}`
    ),

  submitAnalysis: (workflowId: string, inputFile: string, params: Record<string, unknown>) =>
    reqJson<{ task_id: string; status: string; workflow_id: string }>('/api/v1/tasks/analysis', {
      method: 'POST',
      body: JSON.stringify({ workflow_id: workflowId, input_file: inputFile, params })
    }),

  submitRender: (payload: {
    molecule_pdb?: string | null
    scene: SceneSpec
    camera: CameraPose
    background: BackgroundSpec
    colorbar: ColorbarSpec
    render_settings: RenderSettings
    output_path?: string | null
  }) =>
    reqJson<{ task_id: string; status: string }>('/api/v1/tasks/render', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  submitBatch: (payload: {
    input_files: string[]
    workflow_id: string
    params: Record<string, unknown>
    template_lock?: { lock_camera: boolean; lock_isovalue: boolean; lock_color_range: boolean; lock_background: boolean; lock_colorbar: boolean }
    auto_render: boolean
    camera: CameraPose
    background: BackgroundSpec
    colorbar: ColorbarSpec
    render_settings: RenderSettings
    output_dir?: string | null
  }) =>
    reqJson<{ task_id: string; status: string; count: number }>('/api/v1/tasks/batch', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  submitFmoGrid: (payload: {
    input_file: string
    selectors?: string[]
    grid_quality?: 1 | 2 | 3
    isovalue?: number
    positive_color?: string
    negative_color?: string
    opacity?: number
    material?: 'translucent' | 'glossy' | 'opaque' | 'glass'
    layout?: '2x2' | 'ladder'
    camera?: CameraPose | null
    background?: BackgroundSpec | null
    render_settings?: RenderSettings | null
    scene?: SceneSpec | null
    output_path?: string | null
  }) =>
    reqJson<{ task_id: string; status: string; workflow_id: string }>('/api/v1/tasks/fmo-grid', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  listTasks: () => reqJson<TaskEntry[]>('/api/v1/tasks'),
  getTask: (taskId: string) => reqJson<TaskEntry>(`/api/v1/tasks/${encodeURIComponent(taskId)}`),
  cancelTask: (taskId: string) =>
    reqJson<{ task_id: string; cancelled: boolean }>(`/api/v1/tasks/${encodeURIComponent(taskId)}`, {
      method: 'DELETE'
    }),

  getRunTable: (runId: string) =>
    reqJson<{ run_id: string; columns: string[]; rows: Array<Record<string, unknown>> }>(
      `/api/v1/runs/${encodeURIComponent(runId)}/table`
    ),

  async fetchMeshWsm1(
    cubePath: string,
    isovalue: number,
    scalarCubePath?: string | null,
    downsample: 1 | 2 = 1
  ): Promise<ArrayBuffer> {
    const res = await fetch(`${baseUrl}/api/v1/mesh/isosurface`, {
      method: 'POST',
      headers: headers(true),
      body: JSON.stringify({
        cube_path: cubePath,
        isovalue,
        scalar_cube_path: scalarCubePath ?? null,
        downsample
      })
    })
    if (!res.ok) throw new Error(`Mesh extract failed: ${res.status}`)
    return await res.arrayBuffer()
  },

  async renderPlot2D(payload: {
    curve_path: string
    line_path?: string | null
    plot_2d: Plot2DSettings
    title?: string | null
    homo_energy?: number | null
    format?: 'svg' | 'pdf' | 'png'
  }): Promise<Blob> {
    const res = await fetch(`${baseUrl}/api/v1/plot2d/render`, {
      method: 'POST',
      headers: headers(true),
      body: JSON.stringify(payload)
    })
    if (!res.ok) throw new Error(`Plot2D render failed: ${res.status}`)
    return await res.blob()
  },

  async fetchArtifactBlob(artifactPath: string): Promise<Blob> {
    const res = await fetch(`${baseUrl}/api/v1/files/artifact?path=${encodeURIComponent(artifactPath)}`, {
      headers: headers(false)
    })
    if (!res.ok) throw new Error(`Artifact fetch failed: ${res.status}`)
    return await res.blob()
  },

  exportTable: (rows: Array<Record<string, unknown>>, format: 'csv' | 'xlsx' | 'latex', outputPath?: string) =>
    reqJson<{ output_path: string; content_preview: string }>('/api/v1/export/table', {
      method: 'POST',
      body: JSON.stringify({ rows, format, output_path: outputPath ?? null })
    }),

  exportCitations: (citationKeys: string[], outputPath?: string) =>
    reqJson<{ output_path: string; bibtex: string }>('/api/v1/export/citations', {
      method: 'POST',
      body: JSON.stringify({ citation_keys: citationKeys, output_path: outputPath ?? null })
    }),

  exportBlenderHandoff: (payload: {
    run_id: string
    reference_figure_path: string
    camera: CameraPose
    background: BackgroundSpec
    output_dir?: string | null
  }) =>
    reqJson<{ handoff_dir: string; prompt_path: string; scene_spec_path: string; files: string[] }>(
      '/api/v1/export/blender-handoff',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  getProjectState: () => reqJson<ProjectState>('/api/v1/projects/state'),
  saveProject: (filePath: string, project?: ProjectState) =>
    reqJson<{ path: string; saved: boolean }>('/api/v1/projects/save', {
      method: 'POST',
      body: JSON.stringify({ path: filePath, project: project ?? null })
    }),
  loadProject: (filePath: string) =>
    reqJson<{ project: ProjectState; missing_files: string[]; non_ascii_warning: string | null }>(
      '/api/v1/projects/load',
      { method: 'POST', body: JSON.stringify({ path: filePath }) }
    ),

  renderReactionProfile: (payload: ReactionProfileRequest) =>
    reqJson<ReactionProfileResult>('/api/v1/reaction-profile/render', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  getIrcTrajectory: (payload: {
    irc_file: string
    irc_reverse_file?: string | null
    reactant_file?: string | null
    product_file?: string | null
  }) =>
    reqJson<IrcTrajectoryData>('/api/v1/reaction-profile/irc-trajectory', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  exportIrcFrameXyz: (payload: {
    elements: string[]
    coords: Array<[number, number, number]>
    comment?: string
    output_path?: string | null
  }) =>
    reqJson<{ output_path: string }>('/api/v1/reaction-profile/export-frame-xyz', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  snapshotPlot2DPng: (payload: {
    curve_path: string
    line_path?: string | null
    plot_2d: Plot2DSettings
    title?: string | null
    homo_energy?: number | null
  }) =>
    reqJson<{ run_id: string; png_path: string }>('/api/v1/plot2d/snapshot-png', {
      method: 'POST',
      body: JSON.stringify({ ...payload, format: 'png' })
    }),

  composePanels: (payload: PanelComposeRequest) =>
    reqJson<PanelComposeResult>('/api/v1/composer/panels', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  getRunsStorageSummary: () => reqJson<RunsStorageSummary>('/api/v1/storage/runs-summary'),

  cleanupRunsStorage: (payload: { older_than_days: number; clean_cubes_only: boolean }) =>
    reqJson<{ deleted_files: number; freed_bytes: number; summary: RunsStorageSummary }>('/api/v1/storage/cleanup', {
      method: 'POST',
      body: JSON.stringify(payload)
    })
}
