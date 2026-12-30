import { create } from 'zustand'
import { api, configureApi } from '@/lib/api'
import { computePrincipalAxesPose, computeThreeAtomPlanePose } from '@/lib/atomGeometry'
import { getDefaultWorkflowForFile, getWorkflowAvailability } from '@/lib/workflowCompat'
import { wsClient } from '@/lib/wsClient'
import type {
  Atom,
  BackgroundSpec,
  BcpOverlayLayer,
  Bond,
  BondValueLabel,
  CameraBookmark,
  CameraPose,
  CameraState,
  ColorbarSpec,
  DualCubeLayer,
  EngineConfig,
  EngineProbes,
  EspLayer,
  GeometryMeasurement,
  IrcTrajectoryData,
  LayerSpec,
  LogEntry,
  MoleculeSummary,
  OrbitalLayer,
  PanelItem,
  Plot2DSettings,
  ProjectState,
  ReactionProfileRequest,
  RenderSettings,
  SceneSpec,
  TaskEntry,
  ViewMode,
  WorkflowId
} from '@/types'

const DEFAULT_CAMERA: CameraState = {
  projection: 'orthographic',
  target: [0, 0, 0],
  view_dir: [0.35, 0.72, 0.6],
  up: [0, 0.64, -0.77],
  ortho_height_angstrom: 10.5,
  aspect: 1.0,
  bookmarks: []
}

const DEFAULT_SCENE: SceneSpec = {
  molecule_style: 'cpk',
  atom_scale: 0.8,
  bond_radius: 0.24,
  hidden_atom_indices: [],
  label_all_atoms: false,
  labeled_atom_indices: [],
  label_format: 'element',
  label_hide_hydrogen: false,
  measurements: [],
  atom_value_labels: {},
  bond_value_labels: [],
  layers: []
}

const DEFAULT_BG: BackgroundSpec = {
  mode: 'white',
  solid_color: '#0F172A',
  gradient: { type: 'linear', start_color: '#0F172A', end_color: '#1E3A5F', angle_deg: 180 }
}

const DEFAULT_CB: ColorbarSpec = {
  enabled: false,
  position: 'right',
  title: 'ESP',
  unit: 'kcal/mol',
  ticks: 5,
  text_color_mode: 'auto',
  transparent_overlay: true
}

const DEFAULT_RENDER: RenderSettings = {
  engine: 'vmd_tachyon_internal',
  width_px: 1200,
  height_px: 1200,
  dpi: 300,
  aa_samples: 12,
  ao_enabled: true,
  ao_samples: 12,
  autocrop: true,
  padding_px: 40,
  margin_ratio: 0.14,
  output_format: 'png'
}

const DEFAULT_PLOT2D: Plot2DSettings = {
  kind: 'uvvis',
  journal_preset: 'acs_single',
  broadening: 'gaussian',
  fwhm: 0.4,
  x_unit: 'nm',
  x_range: null,
  invert_x: false,
  show_sticks: true,
  show_fill: true,
  show_homo_line: false,
  line_color: '#1F4E79',
  stick_color: '#C0392B',
  use_mathtext: true,
  annotate_peaks: false,
  max_peak_labels: 5,
  exp_overlay_path: null,
  exp_overlay_label: 'Experimental',
  exp_overlay_color: '#111827',
  exp_normalize: true,
  recompute_broadening: false
}

const DEFAULT_REACTION_PROFILE: ReactionProfileRequest = {
  steps: [],
  pathways: [
    {
      name: 'Path A',
      color: '#1D4ED8',
      line_style: 'solid',
      steps: [
        {
          kind: 'irc',
          reactant: { file_path: null, label: 'R', manual_energy: null },
          ts: { file_path: null, label: 'TS1', manual_energy: null },
          product: { file_path: null, label: 'P', manual_energy: null },
          irc_file: null,
          irc_reverse_file: null,
          stitch_with_prev: false,
          energy_offset: 0
        }
      ]
    }
  ],
  energy_type: 'scf',
  unit: 'kcal/mol',
  journal_preset: 'acs_double',
  structure_layout: 'strip_top',
  show_structures: true,
  show_barriers: true,
  show_ts_bond_lengths: true,
  title: null,
  dpi: 300,
  structure_renderer: 'python_fast',
  structure_rot_x: 0,
  structure_rot_y: 0,
  structure_rot_z: 0
}

const RECENT_FILES_KEY = 'wavestudio.recentFiles'

interface HistorySnap {
  scene: SceneSpec
  camera: CameraState
  background: BackgroundSpec
  colorbar: ColorbarSpec
}

function loadRecentFiles(): string[] {
  try {
    const raw = window.localStorage.getItem(RECENT_FILES_KEY)
    const arr = raw ? JSON.parse(raw) : []
    return Array.isArray(arr) ? arr.filter((x): x is string => typeof x === 'string').slice(0, 8) : []
  } catch {
    return []
  }
}

function saveRecentFiles(list: string[]): void {
  try {
    window.localStorage.setItem(RECENT_FILES_KEY, JSON.stringify(list.slice(0, 8)))
  } catch {
    // ignore storage errors
  }
}

function snapshotState(s: WorkspaceStore): HistorySnap {
  return {
    scene: JSON.parse(JSON.stringify(s.scene)) as SceneSpec,
    camera: JSON.parse(JSON.stringify(s.camera)) as CameraState,
    background: JSON.parse(JSON.stringify(s.background)) as BackgroundSpec,
    colorbar: JSON.parse(JSON.stringify(s.colorbar)) as ColorbarSpec
  }
}

let logSeq = 1

export interface WorkspaceStore {
  // Connection & engine health
  connected: boolean
  connectionError: string | null
  mcpUrl: string
  authToken: string
  config: EngineConfig | null
  probes: EngineProbes | null

  // Project / file state
  projectName: string
  projectPath: string | null
  activeFile: string | null
  convertedFchk: string | null
  activePdbPath: string | null
  nonAsciiWarning: string | null
  moleculeSummary: MoleculeSummary | null
  atoms: Atom[]
  bonds: Bond[]

  // View & scene
  viewMode: ViewMode
  camera: CameraState
  cameraVersion: number
  scene: SceneSpec
  background: BackgroundSpec
  colorbar: ColorbarSpec
  renderSettings: RenderSettings
  plot2dSettings: Plot2DSettings
  activeCurvePath: string | null
  activeLinePath: string | null
  activeHomoEnergy: number | null
  svgUrl: string | null
  plot2dError: string | null
  reactionProfileArtifacts: { svg: string; pdf: string; png: string } | null
  reactionProfileWarnings: string[]
  reactionProfileBusy: boolean
  reactionProfileConfig: ReactionProfileRequest
  ircTrajectory: IrcTrajectoryData | null
  ircFrameIndex: number
  ircPlaying: boolean
  ircFps: number
  panelComposerOpen: boolean
  panelItems: PanelItem[]
  latestRenderPath: string | null
  latestRenderUrl: string | null
  lastEspExtremes: [number, number] | null
  lastRunId: string | null
  lastRunOutputDir: string | null
  lastCitationsUsed: string[]
  meshLod: 1 | 2

  // UI & dock state
  selectedWorkflow: WorkflowId
  selectedAtomIndices: number[]
  multiSelectMode: boolean
  selectedRowIndex: number | null
  historyPast: HistorySnap[]
  historyFuture: HistorySnap[]
  recentFiles: string[]
  measureMode: boolean
  measureSelection: number[]
  compareSplit: number
  bottomTab: 'table' | 'tasks' | 'logs'
  lastTableKind: 'esp' | 'charges' | 'mayer' | 'lbo' | 'nado' | 'qtaim' | 'cdft' | 'dos_cohp' | 'hole_electron' | 'orbitals' | 'reaction_profile' | null
  tableColumns: string[]
  tableRows: Array<Record<string, unknown>>
  tasks: Record<string, TaskEntry>
  logs: LogEntry[]
  settingsOpen: boolean
  mcpOpen: boolean
  batchOpen: boolean
  toast: string | null

  // Actions
  bootstrap: () => Promise<void>
  dismissWarning: () => void
  setToast: (msg: string | null) => void
  setViewMode: (m: ViewMode) => void
  setSelectedWorkflow: (w: WorkflowId) => void
  setSettingsOpen: (v: boolean) => void
  setMcpOpen: (v: boolean) => void
  setBatchOpen: (v: boolean) => void
  setMeshLod: (lod: 1 | 2) => void
  submitBatch: (args: {
    inputFiles: string[]
    workflowId: 'module1_orbital' | 'module2_esp'
    params: Record<string, unknown>
    lockCamera: boolean
    autoRender: boolean
    outputDir?: string | null
  }) => Promise<void>

  loadFile: (filePath: string) => Promise<void>
  runWorkflow: (workflowId: WorkflowId, params: Record<string, unknown>) => Promise<void>
  cancelTask: (taskId: string) => Promise<void>
  saveConfig: (cfg: EngineConfig) => Promise<void>

  setCameraPoseLocal: (pose: CameraPose, syncWs?: boolean) => void
  applyCameraPreset: (dir: [number, number, number], up: [number, number, number]) => void
  fitCameraToMolecule: () => void
  addBookmark: (label: string) => void
  restoreBookmark: (bm: CameraBookmark) => void
  deleteBookmark: (id: string) => void

  setMoleculeStyle: (style: SceneSpec['molecule_style']) => void
  hideAtoms: (indices: number[]) => void
  showAllAtoms: () => void
  setLabelAllAtoms: (v: boolean) => void
  setLabelFormat: (fmt: 'element' | 'element_index') => void
  setLabelHideHydrogen: (v: boolean) => void
  toggleAtomLabel: (atomIndex: number) => void
  labelOnlyAtom: (atomIndex: number) => void
  labelElementGroup: (element: string) => void
  clearAtomLabels: () => void
  setMeasureMode: (v: boolean) => void
  pickAtomForMeasure: (atomIndex: number) => void
  resetMeasureSelection: () => void
  commitMeasurement: (kind: GeometryMeasurement['kind']) => void
  removeMeasurement: (id: string) => void
  clearMeasurements: () => void
  setBottomTab: (tab: 'table' | 'tasks' | 'logs') => void
  applyChargesTo3D: (scheme: 'hirshfeld' | 'adch' | 'cm5') => void
  applyCdftTo3D: (metric: 'cdd' | 'f_plus' | 'f_minus' | 'f0') => void
  toggleAtomValueLabel: (atomIndex0: number, text: string) => void
  applyBondOrdersTo3D: (minVal?: number) => void
  toggleBondOrderLabel: (atomA: number, atomB: number, text: string, color?: string) => void
  setOnlyBondOrderLabel: (atomA: number, atomB: number, text: string, color?: string) => void
  clearValueLabels: () => void
  setCompareSplit: (v: number) => void
  triggerFmoGrid: (layout: '2x2' | 'ladder', gridQuality: 1 | 2 | 3) => Promise<void>
  setSelectedAtoms: (indices: number[]) => void
  toggleSelectAtom: (idx: number) => void
  clearSelectedAtoms: () => void
  setMultiSelectMode: (v: boolean) => void
  alignCameraToThreeAtoms: () => void
  alignCameraToPrincipalAxes: (face: 'top' | 'front' | 'side') => void
  undo: () => void
  redo: () => void
  recordRecentFile: (filePath: string) => void
  clearRecentFiles: () => void
  setSelectedRowIndex: (idx: number | null) => void
  updateLayer: (
    id: string,
    patch: Partial<OrbitalLayer> | Partial<EspLayer> | Partial<DualCubeLayer> | Partial<BcpOverlayLayer>
  ) => void
  setBackground: (bg: BackgroundSpec) => void
  setColorbar: (patch: Partial<ColorbarSpec>) => void
  setRenderSettings: (patch: Partial<RenderSettings>) => void
  setPlot2dSettings: (patch: Partial<Plot2DSettings>) => void

  refreshPlot2D: () => Promise<void>
  downloadPlot2D: (fmt: 'svg' | 'pdf') => Promise<void>
  runReactionProfile: (req: ReactionProfileRequest) => Promise<void>
  downloadReactionArtifact: (fmt: 'svg' | 'pdf' | 'png') => Promise<void>
  setReactionProfileConfig: (cfg: ReactionProfileRequest) => void
  loadIrcTrajectoryTo3D: (args: {
    irc_file: string
    irc_reverse_file?: string | null
    reactant_file?: string | null
    product_file?: string | null
  }) => Promise<void>
  setIrcFrameIndex: (idx: number) => void
  setIrcPlaying: (v: boolean) => void
  setIrcFps: (fps: number) => void
  closeIrcTrajectory: () => void
  exportCurrentIrcFrameXyz: () => Promise<void>
  setPanelComposerOpen: (v: boolean) => void
  addPanelItem: (item: Omit<PanelItem, 'id'>) => void
  removePanelItem: (id: string) => void
  movePanelItem: (id: string, dir: -1 | 1) => void
  updatePanelItem: (id: string, patch: Partial<PanelItem>) => void
  clearPanelItems: () => void
  captureCurrentPlot2DToPanel: () => Promise<void>
  captureLatestRenderToPanel: () => void
  resetEspRangeAuto: () => void
  triggerPublicationRender: () => Promise<void>
  saveLatestRenderCopy: () => Promise<void>
  openLatestRenderFolder: () => Promise<void>
  exportTable: (fmt: 'csv' | 'xlsx' | 'latex') => Promise<void>
  exportCitations: () => Promise<void>
  exportBlenderHandoff: () => Promise<void>
  saveProjectFile: () => Promise<void>
  openProjectFile: () => Promise<void>
  newProject: () => void
  appendLog: (taskId: string, stream: LogEntry['stream'], line: string) => void
}

function unitVec(v: [number, number, number]): [number, number, number] {
  const n = Math.hypot(v[0], v[1], v[2]) || 1
  return [v[0] / n, v[1] / n, v[2] / n]
}

export const useWorkspaceStore = create<WorkspaceStore>((set, get) => ({
  connected: false,
  connectionError: null,
  mcpUrl: 'http://127.0.0.1:18765/mcp',
  authToken: '',
  config: null,
  probes: null,

  projectName: 'Untitled WaveStudio Project',
  projectPath: null,
  activeFile: null,
  convertedFchk: null,
  activePdbPath: null,
  nonAsciiWarning: null,
  moleculeSummary: null,
  atoms: [],
  bonds: [],

  viewMode: '3d',
  camera: DEFAULT_CAMERA,
  cameraVersion: 0,
  scene: DEFAULT_SCENE,
  background: DEFAULT_BG,
  colorbar: DEFAULT_CB,
  renderSettings: DEFAULT_RENDER,
  plot2dSettings: DEFAULT_PLOT2D,
  activeCurvePath: null,
  activeLinePath: null,
  activeHomoEnergy: null,
  svgUrl: null,
  plot2dError: null,
  reactionProfileArtifacts: null,
  reactionProfileWarnings: [],
  reactionProfileBusy: false,
  reactionProfileConfig: DEFAULT_REACTION_PROFILE,
  ircTrajectory: null,
  ircFrameIndex: 0,
  ircPlaying: false,
  ircFps: 8,
  panelComposerOpen: false,
  panelItems: [],
  latestRenderPath: null,
  latestRenderUrl: null,
  lastEspExtremes: null,
  lastRunId: null,
  lastRunOutputDir: null,
  lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'vmd_1996', 'tachyon_1998'],
  meshLod: 1,

  selectedWorkflow: 'module1_orbital',
  selectedAtomIndices: [],
  multiSelectMode: false,
  selectedRowIndex: null,
  historyPast: [],
  historyFuture: [],
  recentFiles: loadRecentFiles(),
  measureMode: false,
  measureSelection: [],
  compareSplit: 50,
  bottomTab: 'table',
  lastTableKind: null,
  tableColumns: [],
  tableRows: [],
  tasks: {},
  logs: [],
  settingsOpen: false,
  mcpOpen: false,
  batchOpen: false,
  toast: null,

  appendLog: (taskId, stream, line) => {
    set((s) => ({
      logs: [...s.logs.slice(-499), { id: logSeq++, ts: new Date().toLocaleTimeString(), task_id: taskId, stream, line }]
    }))
  },

  setToast: (msg) => {
    set({ toast: msg })
    if (msg) {
      window.setTimeout(() => {
        if (get().toast === msg) set({ toast: null })
      }, 4200)
    }
  },

  dismissWarning: () => set({ nonAsciiWarning: null }),
  setViewMode: (viewMode) => set({ viewMode }),
  setSelectedWorkflow: (selectedWorkflow) => set({ selectedWorkflow }),
  setSettingsOpen: (settingsOpen) => set({ settingsOpen }),
  setMcpOpen: (mcpOpen) => set({ mcpOpen }),
  setBatchOpen: (batchOpen) => set({ batchOpen }),
  setMeshLod: (meshLod) => set({ meshLod }),

  submitBatch: async ({ inputFiles, workflowId, params, lockCamera, autoRender, outputDir }) => {
    const s = get()
    const camPose: CameraPose = {
      projection: 'orthographic',
      target: s.camera.target,
      view_dir: s.camera.view_dir,
      up: s.camera.up,
      ortho_height_angstrom: s.camera.ortho_height_angstrom,
      aspect: s.renderSettings.width_px / Math.max(s.renderSettings.height_px, 1)
    }
    try {
      const res = await api.submitBatch({
        input_files: inputFiles,
        workflow_id: workflowId,
        params,
        template_lock: {
          lock_camera: lockCamera,
          lock_isovalue: true,
          lock_color_range: true,
          lock_background: true,
          lock_colorbar: true
        },
        auto_render: autoRender,
        camera: camPose,
        background: s.background,
        colorbar: s.colorbar,
        render_settings: s.renderSettings,
        output_dir: outputDir ?? null
      })
      get().appendLog(res.task_id, 'info', `Queued batch series for ${res.count} files`)
      get().setToast(`已提交 ${res.count} 个体系的批处理队列`)
    } catch (e) {
      get().setToast(`提交批处理失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  bootstrap: async () => {
    if (!window.wavestudio) {
      set({ connectionError: 'Electron preload bridge unavailable (run via Electron).' })
      return
    }
    const conn = await window.wavestudio.getConnectionInfo()
    if (!conn.ready) {
      set({ connected: false, connectionError: conn.error || 'Python backend failed to start.' })
      return
    }
    configureApi(conn.baseUrl, conn.token)
    set({ authToken: conn.token, mcpUrl: conn.mcpUrl, connectionError: null })

    try {
      const [probes, config] = await Promise.all([api.health(), api.getConfig()])
      const needsOnboarding = !probes.multiwfn_ok || !probes.vmd_ok
      set({ connected: true, probes, config, settingsOpen: needsOnboarding })
      get().appendLog('system', 'info', `Connected to WaveStudio backend (${conn.baseUrl})`)
      if (needsOnboarding) {
        get().setToast('首次启动：请在设置页配置本机 Multiwfn.exe 与 vmd.exe 路径')
      }
    } catch (e) {
      set({ connected: false, connectionError: e instanceof Error ? e.message : String(e) })
      return
    }

    wsClient.connect(conn.wsUrl, async (msg) => {
      const p = msg.payload
      if (msg.type === 'task.progress') {
        const tid = String(p.task_id)
        set((s) => {
          const prev = s.tasks[tid] ?? {
            task_id: tid,
            workflow_id: 'unknown',
            status: 'running',
            progress: 0,
            step: '',
            created_at: msg.ts,
            elapsed_sec: 0,
            summary: {},
            artifacts: {}
          }
          return {
            tasks: {
              ...s.tasks,
              [tid]: { ...prev, status: 'running', progress: Number(p.progress ?? 0), step: String(p.step ?? '') }
            }
          }
        })
      } else if (msg.type === 'task.log') {
        get().appendLog(String(p.task_id ?? ''), (p.stream as 'stdout' | 'stderr') ?? 'stdout', String(p.line ?? ''))
      } else if (msg.type === 'task.failed') {
        const tid = String(p.task_id)
        set((s) => ({
          tasks: {
            ...s.tasks,
            [tid]: {
              ...(s.tasks[tid] ?? {
                task_id: tid,
                workflow_id: '',
                progress: 0,
                step: 'Failed',
                created_at: msg.ts,
                elapsed_sec: 0,
                summary: {},
                artifacts: {}
              }),
              status: 'failed',
              step: 'Failed',
              error: String(p.message ?? '')
            }
          }
        }))
        get().setToast(`任务失败：${String(p.message ?? '')}`)
      } else if (msg.type === 'task.completed') {
        const tid = String(p.task_id)
        const wfId = String(p.workflow_id ?? '')
        const summary = (p.summary as Record<string, unknown>) ?? {}
        const artifacts = (p.artifacts as Record<string, string>) ?? {}
        const runId = String(summary.run_id ?? tid)

        set((s) => ({
          tasks: {
            ...s.tasks,
            [tid]: {
              ...(s.tasks[tid] ?? { task_id: tid, workflow_id: wfId, created_at: msg.ts, elapsed_sec: 0 }),
              status: 'completed',
              progress: 100,
              step: 'Completed',
              summary,
              artifacts
            }
          }
        }))

        if ((wfId === 'render_publication_figure' || wfId === 'module1_fmo_grid') && artifacts.figure) {
          try {
            const blob = await api.fetchArtifactBlob(artifacts.figure)
            const prevUrl = get().latestRenderUrl
            if (prevUrl) URL.revokeObjectURL(prevUrl)
            const url = URL.createObjectURL(blob)
            if (wfId === 'module1_fmo_grid') {
              const gapStr = typeof summary.gap_ev === 'number' ? `（ΔE = ${summary.gap_ev.toFixed(2)} eV）` : ''
              set({ latestRenderPath: artifacts.figure, latestRenderUrl: url, viewMode: 'compare', compareSplit: 0 })
              get().setToast(`前线轨道组图已完成${gapStr}`)
            } else {
              set({ latestRenderPath: artifacts.figure, latestRenderUrl: url, viewMode: 'compare', compareSplit: 50 })
              get().setToast('光追成图已完成，已切换至「成图对比」')
            }
          } catch (e) {
            get().appendLog(tid, 'stderr', `Failed to load render preview: ${String(e)}`)
          }
          return
        }

        set({
          lastRunId: runId,
          lastRunOutputDir: String(summary.output_dir ?? '')
        })

        if (artifacts.geometry_pdb) {
          try {
            const geo = await api.getGeometry(artifacts.geometry_pdb)
            set((s) => ({
              activePdbPath: artifacts.geometry_pdb,
              atoms: geo.atoms,
              bonds: geo.bonds,
              camera: { ...s.camera, ...geo.auto_camera },
              cameraVersion: s.cameraVersion + 1
            }))
          } catch {
            // ignore
          }
        }

        if (wfId === 'module1_orbital' && artifacts.orbital_cube) {
          const newLayer: OrbitalLayer = {
            id: `orb_${runId.slice(-6)}`,
            type: 'orbital_isosurface',
            name: `MO (${String(summary.orbital_selector ?? 'h')})`,
            visible: true,
            orbital_selector: String(summary.orbital_selector ?? 'h'),
            orbital_index: typeof summary.homo_index === 'number' ? summary.homo_index : null,
            cube_file: artifacts.orbital_cube,
            isovalue: Number(summary.isovalue ?? 0.04),
            positive_color: '#2473D9',
            negative_color: '#E66B1A',
            opacity: 0.82,
            material: 'translucent'
          }
          set((s) => ({
            scene: { ...s.scene, layers: [newLayer] },
            colorbar: { ...s.colorbar, enabled: false },
            viewMode: '3d',
            lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'vmd_1996', 'tachyon_1998']
          }))
          get().setToast('分子轨道网格计算完成')
        } else if (wfId === 'module2_esp' && artifacts.density_cube && artifacts.esp_cube) {
          const suggestedRange: [number, number] =
            Array.isArray(summary.suggested_color_range) && summary.suggested_color_range.length === 2
              ? [Number(summary.suggested_color_range[0]), Number(summary.suggested_color_range[1])]
              : [-18.83, 18.83]
          const suggestedSym =
            typeof summary.suggested_symmetric_lock === 'boolean' ? summary.suggested_symmetric_lock : true
          const extremes: [number, number] | null =
            typeof summary.min_val_kcal === 'number' && typeof summary.max_val_kcal === 'number'
              ? [summary.min_val_kcal, summary.max_val_kcal]
              : null
          const newEsp: EspLayer = {
            id: `esp_${runId.slice(-6)}`,
            type: 'esp_mapped_surface',
            name: 'ESP Surface (ρ=0.001)',
            visible: true,
            density_cube: artifacts.density_cube,
            esp_cube: artifacts.esp_cube,
            extrema_pdb: artifacts.extrema_pdb ?? null,
            density_isovalue: 0.001,
            colormap: 'RWB',
            color_range: suggestedRange,
            unit: 'kcal/mol',
            symmetric_lock: suggestedSym,
            opacity: 0.68,
            material: 'glossy',
            show_extrema: true
          }
          set((s) => ({
            scene: { ...s.scene, layers: [newEsp] },
            colorbar: { ...s.colorbar, enabled: true, title: 'ESP', unit: 'kcal/mol' },
            lastEspExtremes: extremes,
            viewMode: '3d',
            lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'esp_surface_2012', 'mpi_2021', 'vmd_1996', 'tachyon_1998']
          }))
          try {
            const tbl = await api.getRunTable(runId)
            set({ tableColumns: tbl.columns, tableRows: tbl.rows, bottomTab: 'table', lastTableKind: 'esp' })
          } catch {
            // ignore
          }
          get().setToast(`ESP 表面分析完成（色标已自动适配为 ${suggestedRange[0]} ~ ${suggestedRange[1]} kcal/mol）`)
        } else if (wfId === 'module3_igmh_nci' && artifacts.isosurface_cube && artifacts.sign_lambda2_rho_cube) {
          const isIgmh = summary.mode === 'igmh'
          const nciLayer: EspLayer = {
            id: `nci_${runId.slice(-6)}`,
            type: 'esp_mapped_surface',
            name: isIgmh ? 'IGMH (δg_inter)' : 'NCI-RDG',
            visible: true,
            density_cube: artifacts.isosurface_cube,
            esp_cube: artifacts.sign_lambda2_rho_cube,
            density_isovalue: Number(summary.isovalue ?? (isIgmh ? 0.005 : 0.5)),
            colormap: 'BGR',
            color_range: [-0.035, 0.02],
            unit: 'a.u.',
            symmetric_lock: false,
            opacity: 0.85,
            material: 'glossy',
            show_extrema: false
          }
          set((s) => ({
            scene: { ...s.scene, layers: [nciLayer] },
            colorbar: { ...s.colorbar, enabled: true, title: 'sign(λ2)ρ', unit: 'a.u.' },
            activeCurvePath: artifacts.scatter_txt ?? null,
            activeLinePath: null,
            plot2dSettings: {
              ...s.plot2dSettings,
              kind: 'nci_scatter',
              x_range: [-0.05, 0.05],
              invert_x: false,
              show_sticks: false,
              show_fill: false,
              show_homo_line: false
            },
            viewMode: '3d',
            lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'nci_2010', 'igmh_2022', 'vmd_1996', 'tachyon_1998']
          }))
          if (artifacts.scatter_txt) {
            void get().refreshPlot2D()
          }
          get().setToast(`${isIgmh ? 'IGMH' : 'NCI-RDG'} 弱相互作用计算完成（可切至「2D 矢量」查看散点图）`)
        } else if (wfId === 'module4_hole_electron') {
          const sub = String(summary.submode ?? 'hole_electron')
          if (sub === 'summary_table') {
            try {
              const tbl = await api.getRunTable(runId)
              set({ tableColumns: tbl.columns, tableRows: tbl.rows, bottomTab: 'table', lastTableKind: 'hole_electron' })
            } catch {
              // ignore
            }
            get().setToast(`已提取 ${String(summary.state_count ?? 0)} 个激发态汇总表（支持导出 LaTeX / CSV）`)
          } else if (sub === 'tdm' && artifacts.tmat_txt) {
            const mLabels = Array.isArray(summary.matrix_labels) ? (summary.matrix_labels as string[]) : []
            const mSub = typeof summary.matrix_subtitle === 'string' ? summary.matrix_subtitle : null
            set((s) => ({
              activeCurvePath: artifacts.tmat_txt,
              activeLinePath: null,
              plot2dSettings: {
                ...s.plot2dSettings,
                kind: 'tdm',
                plane_colormap: 'inferno',
                matrix_labels: mLabels,
                matrix_subtitle: mSub
              },
              viewMode: '2d',
              lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'tdm_2002']
            }))
            await get().refreshPlot2D()
            get().setToast(`S${String(summary.state_index ?? 1)} 跃迁密度矩阵 (TDM) 热图已生成`)
          } else if (sub === 'ifct' && artifacts.ifct_matrix_txt) {
            const mLabels = Array.isArray(summary.matrix_labels) ? (summary.matrix_labels as string[]) : []
            const mSub = typeof summary.matrix_subtitle === 'string' ? summary.matrix_subtitle : null
            try {
              const tbl = await api.getRunTable(runId)
              set({ tableColumns: tbl.columns, tableRows: tbl.rows, bottomTab: 'table', lastTableKind: 'hole_electron' })
            } catch {
              // ignore
            }
            set((s) => ({
              activeCurvePath: artifacts.ifct_matrix_txt,
              activeLinePath: null,
              plot2dSettings: {
                ...s.plot2dSettings,
                kind: 'ifct',
                matrix_labels: mLabels,
                matrix_subtitle: mSub
              },
              viewMode: '2d',
              lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'hole_electron_2020']
            }))
            await get().refreshPlot2D()
            const ctTxt = typeof summary.ct_intrinsic_pct === 'number' ? `CT=${summary.ct_intrinsic_pct.toFixed(1)}%` : ''
            const leTxt = typeof summary.le_intrinsic_pct === 'number' ? `LE=${summary.le_intrinsic_pct.toFixed(1)}%` : ''
            get().setToast(`IFCT 片段电荷转移完成${ctTxt ? `（${ctTxt}, ${leTxt}）` : ''}`)
          } else if (artifacts.hole_cube && artifacts.electron_cube) {
            const stIdx = Number(summary.state_index ?? 1)
            const heLayer: DualCubeLayer = {
              id: `he_${runId.slice(-6)}`,
              type: 'dual_cube_isosurface',
              name: `Hole-Electron (S${stIdx})`,
              visible: true,
              cube_a: artifacts.hole_cube,
              cube_b: artifacts.electron_cube,
              label_a: 'Hole',
              label_b: 'Electron',
              isovalue: Number(summary.isovalue ?? 0.002),
              color_a: '#2563EB',
              color_b: '#10B981',
              opacity: 0.78,
              material: 'translucent'
            }
            set((s) => ({
              scene: { ...s.scene, layers: [heLayer] },
              colorbar: { ...s.colorbar, enabled: false },
              viewMode: '3d',
              lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'hole_electron_2020', 'vmd_1996', 'tachyon_1998']
            }))
            try {
              const tbl = await api.getRunTable(runId)
              set({ tableColumns: tbl.columns, tableRows: tbl.rows, bottomTab: 'table', lastTableKind: 'hole_electron' })
            } catch {
              // ignore
            }
            const eType = String(summary.excitation_type ?? '')
            get().setToast(`空穴-电子 (S${stIdx}) 完成${eType ? `：${eType}` : ''}`)
          }
        } else if (wfId === 'module5_plane2d' && artifacts.plane_txt) {
          const fnCode = String(summary.func_code ?? 'elf')
          const defCmap =
            fnCode === 'laplacian' || fnCode === 'diff_rho' || fnCode === 'esp' || fnCode === 'spin'
              ? 'RdBu_r'
              : fnCode === 'rho'
                ? 'viridis'
                : 'jet'
          set((s) => ({
            activeCurvePath: artifacts.plane_txt,
            activeLinePath: null,
            plot2dSettings: {
              ...s.plot2dSettings,
              kind: 'plane2d',
              plane_func: fnCode,
              plane_colormap: defCmap,
              plane_show_contours: true,
              plane_show_atoms: true,
              plane_pdb_path: artifacts.geometry_pdb ?? s.activePdbPath
            },
            viewMode: '2d',
            lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024']
          }))
          await get().refreshPlot2D()
          get().setToast(`${String(summary.plane_label ?? fnCode.toUpperCase())} 2D 平面填色等高线图已生成`)
        } else if (wfId === 'module5_qtaim_charges') {
          const sub = String(summary.submode ?? 'charges')
          try {
            const tbl = await api.getRunTable(runId)
            const kindMap: Record<string, WorkspaceStore['lastTableKind']> = {
              charges: 'charges',
              mayer: 'mayer',
              lbo: 'lbo',
              nado: 'nado',
              qtaim: 'qtaim'
            }
            set({
              tableColumns: tbl.columns,
              tableRows: tbl.rows,
              bottomTab: 'table',
              lastTableKind: kindMap[sub] ?? 'charges'
            })
            if (sub === 'qtaim' && artifacts.cps_pdb) {
              const pts = tbl.rows
                .filter((r) => typeof r.cp_index === 'number' && typeof r.x === 'number')
                .map((r) => ({
                  cp_index: Number(r.cp_index),
                  cp_type: typeof r.cp_type === 'string' ? r.cp_type : '(3,-1)',
                  x: Number(r.x),
                  y: Number(r.y),
                  z: Number(r.z),
                  rho_au: typeof r.rho_au === 'number' ? Number(r.rho_au) : null,
                  ellipticity: typeof r.ellipticity === 'number' ? Number(r.ellipticity) : null
                }))
              const bondPaths = Array.isArray(summary.bond_paths)
                ? (summary.bond_paths as Array<Array<[number, number, number]>>)
                : []
              const bcpCount = Number(summary.bcp_count ?? pts.length)
              const rcpCount = Number(summary.rcp_count ?? 0)
              const ccpCount = Number(summary.ccp_count ?? 0)
              const pathCount = Number(summary.path_count ?? bondPaths.length)
              const phOk = Boolean(summary.poincare_hopf_ok)
              const bcpLayer: BcpOverlayLayer = {
                id: `bcp_${runId.slice(-6)}`,
                type: 'qtaim_bcp_overlay',
                name: rcpCount > 0 ? `AIM (${bcpCount} BCP / ${rcpCount} RCP)` : `AIM Topology (${bcpCount} BCP)`,
                visible: true,
                cps_pdb: artifacts.cps_pdb,
                bcp_points: pts,
                paths_pdb: artifacts.paths_pdb ?? null,
                bond_paths: bondPaths,
                show_paths: true,
                path_color: '#F59E0B',
                rcp_color: '#EAB308',
                ccp_color: '#22C55E',
                sphere_radius: 0.16,
                color: '#F97316'
              }
              set((s) => ({
                scene: { ...s.scene, layers: [bcpLayer] },
                viewMode: '3d',
                lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'qtaim_1990', 'adch_2012']
              }))
              get().setToast(
                `AIM 拓扑完成：${bcpCount} BCP / ${rcpCount} RCP / ${ccpCount} CCP，${pathCount} 条键径${phOk ? '（Poincaré-Hopf ✓）' : ''}`
              )
            } else if (sub === 'nado' && artifacts.orbital_cube) {
              const nadoIdx = Number(summary.nado_index ?? 1)
              const pair = String(summary.atom_pair ?? '')
              const nadoLayer: OrbitalLayer = {
                id: `nado_${runId.slice(-6)}`,
                type: 'orbital_isosurface',
                name: `NAdO #${nadoIdx} (${pair})`,
                visible: true,
                orbital_selector: String(nadoIdx),
                orbital_index: nadoIdx,
                cube_file: artifacts.orbital_cube,
                isovalue: Number(summary.isovalue ?? 0.04),
                positive_color: '#2473D9',
                negative_color: '#E66B1A',
                opacity: 0.82,
                material: 'translucent'
              }
              set((s) => ({
                scene: { ...s.scene, layers: [nadoLayer] },
                colorbar: { ...s.colorbar, enabled: false },
                viewMode: '3d',
                lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'vmd_1996', 'tachyon_1998']
              }))
              const sumVal = typeof summary.nado_sum === 'number' ? `（sum = ${summary.nado_sum.toFixed(3)}）` : ''
              get().setToast(`NAdO #${nadoIdx} 分析完成${sumVal}，特征值见下方数据表`)
            } else if (sub === 'lbo') {
              set({ lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'lbo_2013'] })
              get().setToast('LBO 拉普拉斯键级计算完成（见下方数据表，可一键标到 3D 化学键）')
            } else if (sub === 'mayer') {
              set({ lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'adch_2012'] })
              get().setToast('Mayer 键级计算完成（见下方数据表，可一键标到 3D 化学键）')
            } else {
              set({ lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'adch_2012'] })
              get().setToast('Hirshfeld / ADCH / CM5 原子电荷计算完成（可一键标到 3D 原子）')
            }
          } catch {
            get().setToast('成键与电荷分析完成')
          }
        } else if (wfId === 'module5_grid_diff' && artifacts.grid_cube) {
          const dualSign = typeof summary.dual_sign === 'boolean' ? summary.dual_sign : true
          const layerTitle = String(summary.layer_title ?? 'Grid')
          const gLayer: OrbitalLayer = {
            id: `grid_${runId.slice(-6)}`,
            type: 'orbital_isosurface',
            name: layerTitle,
            visible: true,
            orbital_selector: String(summary.func_code ?? 'grid'),
            cube_file: artifacts.grid_cube,
            isovalue: Number(summary.isovalue ?? 0.05),
            positive_color: dualSign ? '#2563EB' : '#0EA5E9',
            negative_color: '#E11D48',
            opacity: 0.78,
            material: 'translucent',
            dual_sign: dualSign
          }
          set((s) => ({
            scene: { ...s.scene, layers: [gLayer] },
            colorbar: { ...s.colorbar, enabled: false },
            viewMode: '3d',
            lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'vmd_1996', 'tachyon_1998']
          }))
          get().setToast(`${layerTitle} 3D 格点计算完成`)
        } else if (wfId === 'module5_cdft') {
          try {
            const tbl = await api.getRunTable(runId)
            set({ tableColumns: tbl.columns, tableRows: tbl.rows, bottomTab: 'table', lastTableKind: 'cdft' })
          } catch {
            // ignore
          }
          if (artifacts.cdft_cube) {
            const dualSign = typeof summary.dual_sign === 'boolean' ? summary.dual_sign : true
            const layerTitle = String(summary.layer_title ?? 'CDFT')
            const cLayer: OrbitalLayer = {
              id: `cdft_${runId.slice(-6)}`,
              type: 'orbital_isosurface',
              name: layerTitle,
              visible: true,
              orbital_selector: String(summary.cube_function ?? 'dd'),
              cube_file: artifacts.cdft_cube,
              isovalue: Number(summary.isovalue ?? 0.005),
              positive_color: '#2563EB',
              negative_color: '#E11D48',
              opacity: 0.78,
              material: 'translucent',
              dual_sign: dualSign
            }
            set((s) => ({
              scene: { ...s.scene, layers: [cLayer] },
              colorbar: { ...s.colorbar, enabled: false },
              viewMode: '3d',
              lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'cdft_2022', 'vmd_1996', 'tachyon_1998']
            }))
          } else {
            set({ lastCitationsUsed: ['multiwfn_2012', 'multiwfn_2024', 'cdft_2022'] })
          }
          get().setToast(
            summary.submode === 'finite_diff'
              ? '三态差分福井函数与双描述符 CDD 完成（可一键标到 3D 原子）'
              : '轨道加权 OW-福井函数与 OW-CDD 完成（可一键标到 3D 原子）'
          )
        } else if (wfId.startsWith('module6_') && artifacts.curve_txt) {
          const kindMap: Record<string, Plot2DSettings['kind']> = {
            module6_uvvis: 'uvvis',
            module6_ecd: 'ecd',
            module6_ir: 'ir',
            module6_tdos: 'tdos'
          }
          const hasCohp = Boolean(artifacts.cohp_curve_txt)
          const dosUnit = (summary.x_unit === 'eV' || summary.x_unit === 'a.u.') ? (summary.x_unit as 'eV' | 'a.u.') : 'a.u.'
          const kind: Plot2DSettings['kind'] =
            wfId === 'module6_tdos' && hasCohp ? 'dos_cohp' : (kindMap[wfId] ?? 'uvvis')
          const pdosLabels = Array.isArray(summary.pdos_labels) ? (summary.pdos_labels as string[]) : []
          const dBandCenter = typeof summary.d_band_center === 'number' ? summary.d_band_center : null
          const dBandLabel = typeof summary.d_band_label === 'string' ? summary.d_band_label : null
          const icohpEv = typeof summary.icohp_ev === 'number' ? summary.icohp_ev : null
          set((s) => ({
            activeCurvePath: artifacts.curve_txt,
            activeLinePath: artifacts.line_txt ?? null,
            activeHomoEnergy: typeof summary.homo_energy_au === 'number' ? summary.homo_energy_au : null,
            plot2dSettings: {
              ...s.plot2dSettings,
              kind,
              x_unit: kind === 'ir' ? 'cm^-1' : wfId === 'module6_tdos' ? dosUnit : 'nm',
              fwhm: kind === 'ir' ? 8.0 : wfId === 'module6_tdos' ? (dosUnit === 'eV' ? 0.5 : 0.05) : 0.4,
              broadening: kind === 'ir' ? 'lorentzian' : 'gaussian',
              x_range: null,
              recompute_broadening: false,
              invert_x: kind === 'ir',
              show_homo_line: wfId === 'module6_tdos' ? Boolean(summary.show_fermi_line ?? true) : false,
              show_opdos: Boolean(summary.show_opdos ?? false),
              shift_to_fermi: Boolean(summary.shift_to_fermi ?? false),
              pdos_labels: pdosLabels,
              d_band_center: dBandCenter,
              d_band_label: dBandLabel,
              icohp_ev: icohpEv,
              cohp_curve_path: artifacts.cohp_curve_txt ?? null,
              cohp_line_path: artifacts.cohp_line_txt ?? null,
              dos_view_mode: hasCohp ? 'dos_cohp' : 'dos'
            },
            viewMode: '2d',
            lastCitationsUsed: hasCohp ? ['multiwfn_2012', 'multiwfn_2024', 'cohp_1993'] : ['multiwfn_2012', 'multiwfn_2024']
          }))
          if (wfId === 'module6_tdos' && (pdosLabels.length > 0 || hasCohp)) {
            try {
              const tbl = await api.getRunTable(runId)
              if (tbl.rows.length > 0) {
                set({ tableColumns: tbl.columns, tableRows: tbl.rows, bottomTab: 'table', lastTableKind: 'dos_cohp' })
              }
            } catch {
              // ignore
            }
          }
          await get().refreshPlot2D()
          const pairedNote = typeof summary.auto_paired_note === 'string' ? summary.auto_paired_note : null
          const extras: string[] = []
          if (dBandCenter !== null) extras.push(`εd = ${dBandCenter.toFixed(2)} ${dosUnit}`)
          if (icohpEv !== null) extras.push(`ICOHP = ${icohpEv.toFixed(2)} eV`)
          if (typeof summary.d_band_note === 'string') extras.push(summary.d_band_note)
          if (typeof summary.cohp_warning === 'string') extras.push(summary.cohp_warning)
          get().setToast(
            pairedNote
              ? `${pairedNote}，2D 矢量光谱已生成`
              : extras.length > 0
                ? `DOS/COHP 分析完成：${extras.join('；')}`
                : '2D 矢量光谱已生成'
          )
        }
      } else if (msg.type === 'workspace.state_patch') {
        const patch = (p.patch as Record<string, unknown>) ?? {}
        set((s) => ({
          camera: patch.camera ? (patch.camera as CameraState) : s.camera,
          cameraVersion: patch.camera ? s.cameraVersion + 1 : s.cameraVersion,
          background: patch.background ? (patch.background as BackgroundSpec) : s.background,
          colorbar: patch.colorbar ? (patch.colorbar as ColorbarSpec) : s.colorbar,
          scene: {
            ...s.scene,
            hidden_atom_indices: Array.isArray(patch.hidden_atom_indices)
              ? (patch.hidden_atom_indices as number[])
              : s.scene.hidden_atom_indices,
            layers: Array.isArray(patch.layers) ? (patch.layers as LayerSpec[]) : s.scene.layers
          }
        }))
      }
    })
  },

  loadFile: async (filePath) => {
    if (!filePath) return
    if (filePath.toLowerCase().endsWith('.mwproj')) {
      try {
        const res = await api.loadProject(filePath)
        const pr = res.project
        set({
          projectName: pr.name,
          projectPath: filePath,
          activeFile: pr.source.primary_file,
          convertedFchk: pr.source.converted_fchk ?? null,
          nonAsciiWarning: res.non_ascii_warning,
          moleculeSummary: pr.source.molecule_summary ?? null,
          camera: pr.camera,
          cameraVersion: get().cameraVersion + 1,
          scene: {
            ...DEFAULT_SCENE,
            ...pr.scene,
            label_all_atoms: pr.scene.label_all_atoms ?? false,
            labeled_atom_indices: pr.scene.labeled_atom_indices ?? [],
            label_format: pr.scene.label_format ?? 'element',
            label_hide_hydrogen: pr.scene.label_hide_hydrogen ?? false,
            measurements: pr.scene.measurements ?? [],
            atom_value_labels: pr.scene.atom_value_labels ?? {},
            bond_value_labels: pr.scene.bond_value_labels ?? []
          },
          background: pr.background,
          colorbar: pr.colorbar,
          renderSettings: pr.render_settings,
          plot2dSettings: pr.plot_2d ? { ...DEFAULT_PLOT2D, ...pr.plot_2d } : DEFAULT_PLOT2D,
          reactionProfileConfig: pr.reaction_profile
            ? { ...DEFAULT_REACTION_PROFILE, ...pr.reaction_profile }
            : DEFAULT_REACTION_PROFILE
        })
        get().setToast('已打开 .mwproj 工程快照')
      } catch (e) {
        get().setToast(`打开工程失败：${e instanceof Error ? e.message : String(e)}`)
      }
      return
    }

    try {
      const check = await api.checkPath(filePath)
      const fileName = filePath.split(/[\\/]/).pop() || 'WaveStudio Project'
      const prevSvg = get().svgUrl
      const prevRender = get().latestRenderUrl
      if (prevSvg) URL.revokeObjectURL(prevSvg)
      if (prevRender) URL.revokeObjectURL(prevRender)
      set((s) => ({
        activeFile: filePath,
        projectName: fileName,
        nonAsciiWarning: check.non_ascii_warning,
        convertedFchk: null,
        activePdbPath: null,
        scene: { ...DEFAULT_SCENE, molecule_style: s.scene.molecule_style },
        colorbar: { ...DEFAULT_CB },
        activeCurvePath: null,
        activeLinePath: null,
        activeHomoEnergy: null,
        svgUrl: null,
        plot2dError: null,
        latestRenderPath: null,
        latestRenderUrl: null,
        lastEspExtremes: null,
        tableColumns: [],
        tableRows: [],
        lastTableKind: null,
        selectedAtomIndices: [],
        selectedRowIndex: null,
        measureMode: false,
        measureSelection: [],
        viewMode: '3d'
      }))
      get().appendLog('inspect', 'info', `Loading ${filePath}`)
      if (!check.exists) {
        get().setToast('文件不存在')
        return
      }
      get().recordRecentFile(filePath)
      const insp = await api.inspectFile(filePath)
      const artifacts = (insp.artifacts as Record<string, string>) ?? {}
      const summary: MoleculeSummary = {
        formula: (insp.formula as string) ?? null,
        atom_count: (insp.atom_count as number) ?? null,
        charge: (insp.charge as number) ?? null,
        multiplicity: (insp.multiplicity as number) ?? null,
        basis_functions: (insp.basis_functions as number) ?? null,
        total_energy_au: (insp.total_energy_au as number) ?? null,
        point_group: (insp.point_group as string) ?? null,
        homo_index: (insp.homo_index as number) ?? null,
        homo_energy_au: (insp.homo_energy_au as number) ?? null,
        lumo_index: (insp.lumo_index as number) ?? null,
        lumo_energy_au: (insp.lumo_energy_au as number) ?? null,
        gap_ev: (insp.gap_ev as number) ?? null
      }
      set({
        moleculeSummary: summary,
        convertedFchk: (insp.converted_fchk as string) ?? null,
        lastRunId: (insp.run_id as string) ?? null,
        lastRunOutputDir: (insp.output_dir as string) ?? null
      })

      if (artifacts.geometry_pdb) {
        const geo = await api.getGeometry(artifacts.geometry_pdb)
        set((s) => ({
          activePdbPath: artifacts.geometry_pdb,
          atoms: geo.atoms,
          bonds: geo.bonds,
          camera: { ...s.camera, ...geo.auto_camera },
          cameraVersion: s.cameraVersion + 1
        }))
      }
      if (insp.run_id && artifacts.orbital_energies) {
        const tbl = await api.getRunTable(String(insp.run_id))
        set({ tableColumns: tbl.columns, tableRows: tbl.rows, lastTableKind: 'orbitals' })
      }
      const ext = check.ext
      const curWf = get().selectedWorkflow
      if (!getWorkflowAvailability(curWf, filePath).enabled) {
        set({ selectedWorkflow: getDefaultWorkflowForFile(filePath) })
      }
      if (ext === '.out' || ext === '.log') {
        set({ selectedWorkflow: 'module6_uvvis' })
        get().setToast(`已载入 ${fileName}，已自动选定 UV-Vis 光谱，请点击右侧「运行分析」生成 2D 图`)
      } else {
        get().setToast(`已载入 ${fileName}（已完成结构与轨道体检，请在左侧选择模块后点击「运行分析」）`)
      }
    } catch (e) {
      get().setToast(`载入失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  runWorkflow: async (workflowId, params) => {
    const s = get()
    const compat = getWorkflowAvailability(workflowId, s.activeFile)
    if (!compat.enabled) {
      get().setToast(compat.reason ?? '当前文件格式不支持该分析模块')
      return
    }
    const busy = Object.values(s.tasks).some(
      (t) => t.workflow_id === workflowId && (t.status === 'queued' || t.status === 'running')
    )
    if (busy) {
      get().setToast('该分析任务正在运行中，请稍候（可在下方任务队列取消）')
      return
    }
    const useRawActive =
      (workflowId.startsWith('module6_') && workflowId !== 'module6_tdos') ||
      (workflowId === 'module4_hole_electron' && params.submode === 'summary_table')
    const input = useRawActive ? s.activeFile : s.convertedFchk || s.activeFile
    if (!input) {
      get().setToast('请先拖入或导入量化文件（.chk/.fch/.out/.log）')
      return
    }
    try {
      const res = await api.submitAnalysis(workflowId, input, params)
      set((st) => ({
        tasks: {
          ...st.tasks,
          [res.task_id]: {
            task_id: res.task_id,
            workflow_id: workflowId,
            status: 'queued',
            progress: 0,
            step: 'Queued',
            created_at: new Date().toISOString(),
            elapsed_sec: 0,
            summary: {},
            artifacts: {}
          }
        }
      }))
    } catch (e) {
      get().setToast(`启动计算失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  cancelTask: async (taskId) => {
    try {
      await api.cancelTask(taskId)
      set((s) => ({
        tasks: s.tasks[taskId]
          ? { ...s.tasks, [taskId]: { ...s.tasks[taskId], status: 'cancelled', step: 'Cancelled' } }
          : s.tasks
      }))
    } catch (e) {
      get().setToast(String(e))
    }
  },

  saveConfig: async (cfg) => {
    const res = await api.putConfig(cfg)
    set({ config: res.config, probes: res.probes, settingsOpen: false })
    get().setToast('引擎路径已保存并完成体检')
  },

  setCameraPoseLocal: (pose, syncWs = true) => {
    set((s) => ({ camera: { ...s.camera, ...pose } }))
    if (syncWs) wsClient.send('workspace.camera_changed', { camera: pose })
  },

  applyCameraPreset: (dir, up) => {
    const snap = snapshotState(get())
    const vd = unitVec(dir)
    const u = unitVec(up)
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snap],
      historyFuture: [],
      camera: { ...s.camera, view_dir: vd, up: u },
      cameraVersion: s.cameraVersion + 1
    }))
  },

  fitCameraToMolecule: () => {
    const { atoms, camera } = get()
    if (atoms.length === 0) return
    const snap = snapshotState(get())
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity
    for (const a of atoms) {
      minX = Math.min(minX, a.x); maxX = Math.max(maxX, a.x)
      minY = Math.min(minY, a.y); maxY = Math.max(maxY, a.y)
      minZ = Math.min(minZ, a.z); maxZ = Math.max(maxZ, a.z)
    }
    const span = Math.max(maxX - minX, maxY - minY, maxZ - minZ, 2.5)
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snap],
      historyFuture: [],
      camera: {
        ...camera,
        target: [(minX + maxX) * 0.5, (minY + maxY) * 0.5, (minZ + maxZ) * 0.5],
        ortho_height_angstrom: span * 1.45
      },
      cameraVersion: get().cameraVersion + 1
    }))
  },

  addBookmark: (label) => {
    const { camera } = get()
    const pose: CameraPose = {
      projection: 'orthographic',
      target: camera.target,
      view_dir: camera.view_dir,
      up: camera.up,
      ortho_height_angstrom: camera.ortho_height_angstrom,
      aspect: camera.aspect
    }
    const bm: CameraBookmark = { id: `bm_${Date.now()}`, label: label.trim() || '视角书签', pose }
    set({ camera: { ...camera, bookmarks: [...camera.bookmarks, bm] } })
  },

  restoreBookmark: (bm) => {
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      camera: { ...s.camera, ...bm.pose },
      cameraVersion: s.cameraVersion + 1
    }))
  },

  deleteBookmark: (id) => {
    set((s) => ({
      camera: { ...s.camera, bookmarks: s.camera.bookmarks.filter((b) => b.id !== id) }
    }))
  },

  setMoleculeStyle: (molecule_style) =>
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: { ...s.scene, molecule_style }
    })),
  hideAtoms: (indices) =>
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: {
        ...s.scene,
        hidden_atom_indices: Array.from(new Set([...s.scene.hidden_atom_indices, ...indices])).sort((a, b) => a - b)
      }
    })),
  showAllAtoms: () =>
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: { ...s.scene, hidden_atom_indices: [] }
    })),
  setLabelAllAtoms: (label_all_atoms) => set((s) => ({ scene: { ...s.scene, label_all_atoms } })),
  setLabelFormat: (label_format) => set((s) => ({ scene: { ...s.scene, label_format } })),
  setLabelHideHydrogen: (label_hide_hydrogen) => set((s) => ({ scene: { ...s.scene, label_hide_hydrogen } })),
  toggleAtomLabel: (atomIndex) =>
    set((s) => {
      if (s.scene.label_all_atoms) {
        const hidden = new Set(s.scene.hidden_atom_indices)
        const expanded = s.atoms
          .filter((a) => !hidden.has(a.index) && !(s.scene.label_hide_hydrogen && a.element === 'H'))
          .map((a) => a.index)
        const merged = Array.from(new Set([...expanded, ...s.scene.labeled_atom_indices])).filter(
          (i) => i !== atomIndex
        )
        return {
          scene: { ...s.scene, label_all_atoms: false, labeled_atom_indices: merged.sort((a, b) => a - b) }
        }
      }
      const exists = s.scene.labeled_atom_indices.includes(atomIndex)
      const next = exists
        ? s.scene.labeled_atom_indices.filter((i) => i !== atomIndex)
        : [...s.scene.labeled_atom_indices, atomIndex].sort((a, b) => a - b)
      return { scene: { ...s.scene, labeled_atom_indices: next } }
    }),
  labelOnlyAtom: (atomIndex) =>
    set((s) => ({
      scene: { ...s.scene, label_all_atoms: false, labeled_atom_indices: [atomIndex] }
    })),
  labelElementGroup: (element) =>
    set((s) => {
      const hidden = new Set(s.scene.hidden_atom_indices)
      const matching = s.atoms.filter((a) => !hidden.has(a.index) && a.element === element).map((a) => a.index)
      const merged = Array.from(new Set([...s.scene.labeled_atom_indices, ...matching])).sort((a, b) => a - b)
      return { scene: { ...s.scene, labeled_atom_indices: merged } }
    }),
  clearAtomLabels: () =>
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: { ...s.scene, label_all_atoms: false, labeled_atom_indices: [] }
    })),
  setMeasureMode: (measureMode) =>
    set({ measureMode, measureSelection: [] }),
  pickAtomForMeasure: (atomIndex) =>
    set((s) => {
      if (s.measureSelection.includes(atomIndex)) {
        return { measureSelection: s.measureSelection.filter((i) => i !== atomIndex) }
      }
      const next = [...s.measureSelection, atomIndex].slice(-4)
      return { measureSelection: next }
    }),
  resetMeasureSelection: () => set({ measureSelection: [] }),
  commitMeasurement: (kind) => {
    const s = get()
    const needed = kind === 'distance' ? 2 : kind === 'angle' ? 3 : 4
    if (s.measureSelection.length < needed) {
      get().setToast(`请先依次点击选择 ${needed} 个原子`)
      return
    }
    const idxs = s.measureSelection.slice(0, needed)
    const item: GeometryMeasurement = {
      id: `meas_${Date.now()}_${Math.floor(Math.random() * 1000)}`,
      kind,
      atom_indices: idxs,
      color: kind === 'distance' ? '#F59E0B' : kind === 'angle' ? '#10B981' : '#A855F7'
    }
    set((st) => ({
      historyPast: [...st.historyPast.slice(-39), snapshotState(st)],
      historyFuture: [],
      scene: { ...st.scene, measurements: [...st.scene.measurements, item] },
      measureSelection: []
    }))
    get().setToast(`已添加${kind === 'distance' ? '键长' : kind === 'angle' ? '键角' : '二面角'}标注`)
  },
  removeMeasurement: (id) =>
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: { ...s.scene, measurements: s.scene.measurements.filter((m) => m.id !== id) }
    })),
  clearMeasurements: () =>
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: { ...s.scene, measurements: [] },
      measureSelection: []
    })),
  setBottomTab: (bottomTab) => set({ bottomTab }),
  applyChargesTo3D: (scheme) => {
    const { tableRows } = get()
    const labels: Record<string, string> = {}
    for (const r of tableRows) {
      const idx1 = Number(r.atom_index)
      const val = r[scheme]
      if (!Number.isFinite(idx1) || idx1 < 1 || typeof val !== 'number') continue
      labels[String(idx1 - 1)] = val >= 0 ? `+${val.toFixed(3)}` : val.toFixed(3)
    }
    const count = Object.keys(labels).length
    if (count === 0) {
      get().setToast(`当前数据表中没有 ${scheme.toUpperCase()} 电荷列`)
      return
    }
    set((s) => ({
      scene: { ...s.scene, atom_value_labels: labels },
      viewMode: '3d'
    }))
    get().setToast(`已将 ${count} 个 ${scheme.toUpperCase()} 原子电荷标注到 3D 视口（光追出图自动同步）`)
  },
  applyCdftTo3D: (metric) => {
    const { tableRows } = get()
    const labels: Record<string, string> = {}
    for (const r of tableRows) {
      const idx1 = Number(r.atom_index)
      const val = r[metric]
      if (!Number.isFinite(idx1) || idx1 < 1 || typeof val !== 'number') continue
      labels[String(idx1 - 1)] = val >= 0 ? `+${val.toFixed(3)}` : val.toFixed(3)
    }
    const count = Object.keys(labels).length
    if (count === 0) {
      get().setToast(`当前数据表中没有 ${metric} 列`)
      return
    }
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: { ...s.scene, atom_value_labels: labels },
      viewMode: '3d'
    }))
    const lblMap = { cdd: 'CDD 双描述符', f_plus: 'f+', f_minus: 'f−', f0: 'f0' }
    get().setToast(`已将 ${count} 个 ${lblMap[metric]} 数值标注到 3D 原子`)
  },
  toggleAtomValueLabel: (atomIndex0, text) => {
    set((s) => {
      const key = String(atomIndex0)
      const next = { ...s.scene.atom_value_labels }
      if (key in next) {
        delete next[key]
      } else {
        next[key] = text
      }
      return {
        historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
        historyFuture: [],
        scene: { ...s.scene, atom_value_labels: next },
        viewMode: '3d'
      }
    })
  },
  applyBondOrdersTo3D: (minVal = 0.0) => {
    const { tableRows, lastTableKind } = get()
    const field = lastTableKind === 'lbo' ? 'lbo' : 'mayer_bo'
    const color = lastTableKind === 'lbo' ? '#0D9488' : '#0284C7'
    const labels: BondValueLabel[] = []
    for (const r of tableRows) {
      const a = Number(r.atom_a_idx)
      const b = Number(r.atom_b_idx)
      const val = r[field]
      if (!Number.isFinite(a) || !Number.isFinite(b) || typeof val !== 'number') continue
      if (val < minVal) continue
      labels.push({ atom_a: a, atom_b: b, text: val.toFixed(2), color })
    }
    if (labels.length === 0) {
      get().setToast('当前数据表中没有可标注到 3D 化学键的键级记录')
      return
    }
    set((s) => ({
      scene: { ...s.scene, bond_value_labels: labels },
      viewMode: '3d'
    }))
    const tag = lastTableKind === 'lbo' ? 'LBO' : 'Mayer'
    get().setToast(`已将 ${labels.length} 条 ${tag} 键级标注到 3D 化学键（光追出图自动同步）`)
  },
  toggleBondOrderLabel: (atomA, atomB, text, color = '#0284C7') => {
    const samePair = (l: BondValueLabel) =>
      (l.atom_a === atomA && l.atom_b === atomB) || (l.atom_a === atomB && l.atom_b === atomA)
    const exists = get().scene.bond_value_labels.some(samePair)
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: {
        ...s.scene,
        bond_value_labels: exists
          ? s.scene.bond_value_labels.filter((l) => !samePair(l))
          : [...s.scene.bond_value_labels, { atom_a: atomA, atom_b: atomB, text, color }]
      },
      viewMode: '3d'
    }))
    get().setToast(exists ? '已取消该化学键的键级标注' : `已标注键级 ${text} 到 3D 化学键`)
  },
  setOnlyBondOrderLabel: (atomA, atomB, text, color = '#0284C7') => {
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: {
        ...s.scene,
        bond_value_labels: [{ atom_a: atomA, atom_b: atomB, text, color }]
      },
      viewMode: '3d'
    }))
    get().setToast(`已仅标注该化学键键级 ${text}`)
  },
  clearValueLabels: () => {
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      scene: { ...s.scene, atom_value_labels: {}, bond_value_labels: [] }
    }))
    get().setToast('已清除 3D 电荷与键级标注')
  },
  setCompareSplit: (compareSplit) => set({ compareSplit }),
  triggerFmoGrid: async (layout, gridQuality) => {
    const s = get()
    const busy = Object.values(s.tasks).some(
      (t) =>
        (t.workflow_id === 'module1_fmo_grid' || t.workflow_id === 'module1_orbital') &&
        (t.status === 'queued' || t.status === 'running')
    )
    if (busy) {
      get().setToast('轨道或组图任务正在运行中，请稍候')
      return
    }
    const input = s.convertedFchk || s.activeFile
    if (!input) {
      get().setToast('请先载入波函数文件（.chk / .fch / .fchk / .wfx / .molden）')
      return
    }
    const activeOrb = s.scene.layers.find((l): l is OrbitalLayer => l.type === 'orbital_isosurface')
    const camPose: CameraPose = {
      projection: 'orthographic',
      target: s.camera.target,
      view_dir: s.camera.view_dir,
      up: s.camera.up,
      ortho_height_angstrom: s.camera.ortho_height_angstrom,
      aspect: 1.0
    }
    try {
      const res = await api.submitFmoGrid({
        input_file: input,
        selectors: ['h-1', 'h', 'l', 'l+1'],
        grid_quality: gridQuality,
        isovalue: activeOrb?.isovalue ?? 0.04,
        positive_color: activeOrb?.positive_color ?? '#2473D9',
        negative_color: activeOrb?.negative_color ?? '#E66B1A',
        opacity: activeOrb?.opacity ?? 0.82,
        material: activeOrb?.material ?? 'translucent',
        layout,
        camera: camPose,
        background: s.background,
        render_settings: s.renderSettings,
        scene: s.scene
      })
      set((st) => ({
        tasks: {
          ...st.tasks,
          [res.task_id]: {
            task_id: res.task_id,
            workflow_id: 'module1_fmo_grid',
            status: 'queued',
            progress: 0,
            step: 'Queued FMO Grid',
            created_at: new Date().toISOString(),
            elapsed_sec: 0,
            summary: {},
            artifacts: {}
          }
        }
      }))
      get().appendLog(res.task_id, 'info', `Queued 4-panel FMO grid (${layout})`)
      get().setToast('已提交前线轨道 4 联组图任务（HOMO-1 / HOMO / LUMO / LUMO+1）')
    } catch (e) {
      get().setToast(`提交前线轨道组图失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },
  setSelectedAtoms: (selectedAtomIndices) => set({ selectedAtomIndices }),
  toggleSelectAtom: (idx) =>
    set((s) => ({
      selectedAtomIndices: s.selectedAtomIndices.includes(idx)
        ? s.selectedAtomIndices.filter((i) => i !== idx)
        : [...s.selectedAtomIndices, idx]
    })),
  clearSelectedAtoms: () => set({ selectedAtomIndices: [] }),
  setMultiSelectMode: (multiSelectMode) => set({ multiSelectMode }),
  alignCameraToThreeAtoms: () => {
    const s = get()
    if (s.selectedAtomIndices.length < 3) {
      get().setToast('请先在 3D 视口选中 3 个原子（Ctrl+点击 或 开启多选模式）')
      return
    }
    const [i0, i1, i2] = s.selectedAtomIndices
    const pose = computeThreeAtomPlanePose(s.atoms, i0, i1, i2, s.camera.aspect || 1.0)
    if (!pose) {
      get().setToast('所选 3 个原子共线，无法确定平面')
      return
    }
    set((st) => ({
      historyPast: [...st.historyPast.slice(-39), snapshotState(st)],
      historyFuture: [],
      camera: { ...st.camera, ...pose },
      cameraVersion: st.cameraVersion + 1
    }))
    get().setToast(`已将原子 #${i0 + 1}, #${i1 + 1}, #${i2 + 1} 所在平面摆正到 XY 视角`)
  },
  alignCameraToPrincipalAxes: (face) => {
    const s = get()
    const hidden = new Set(s.scene.hidden_atom_indices)
    const visAtoms = s.atoms.filter((a) => !hidden.has(a.index))
    const pose = computePrincipalAxesPose(visAtoms, face, s.camera.aspect || 1.0)
    if (!pose) {
      get().setToast('请先载入分子结构再使用主轴摆正')
      return
    }
    set((st) => ({
      historyPast: [...st.historyPast.slice(-39), snapshotState(st)],
      historyFuture: [],
      camera: { ...st.camera, ...pose },
      cameraVersion: st.cameraVersion + 1
    }))
    const lbl = face === 'top' ? '主轴俯视' : face === 'front' ? '主轴正视' : '主轴侧视'
    get().setToast(`已切换至 ${lbl}`)
  },
  undo: () => {
    const s = get()
    if (s.historyPast.length === 0) return
    const prev = s.historyPast[s.historyPast.length - 1]
    const cur = snapshotState(s)
    set({
      historyPast: s.historyPast.slice(0, -1),
      historyFuture: [cur, ...s.historyFuture.slice(0, 39)],
      scene: prev.scene,
      camera: prev.camera,
      cameraVersion: s.cameraVersion + 1,
      background: prev.background,
      colorbar: prev.colorbar
    })
    get().setToast('已撤销上一步操作')
  },
  redo: () => {
    const s = get()
    if (s.historyFuture.length === 0) return
    const next = s.historyFuture[0]
    const cur = snapshotState(s)
    set({
      historyPast: [...s.historyPast.slice(-39), cur],
      historyFuture: s.historyFuture.slice(1),
      scene: next.scene,
      camera: next.camera,
      cameraVersion: s.cameraVersion + 1,
      background: next.background,
      colorbar: next.colorbar
    })
    get().setToast('已重做')
  },
  recordRecentFile: (filePath) => {
    const next = [filePath, ...get().recentFiles.filter((p) => p !== filePath)].slice(0, 8)
    saveRecentFiles(next)
    set({ recentFiles: next })
  },
  clearRecentFiles: () => {
    saveRecentFiles([])
    set({ recentFiles: [] })
  },
  setSelectedRowIndex: (selectedRowIndex) => set({ selectedRowIndex }),

  updateLayer: (id, patch) =>
    set((s) => ({
      scene: {
        ...s.scene,
        layers: s.scene.layers.map((l) => (l.id === id ? ({ ...l, ...patch } as LayerSpec) : l))
      }
    })),

  setBackground: (background) =>
    set((s) => ({
      historyPast: [...s.historyPast.slice(-39), snapshotState(s)],
      historyFuture: [],
      background
    })),
  setColorbar: (patch) => set((s) => ({ colorbar: { ...s.colorbar, ...patch } })),
  setRenderSettings: (patch) => set((s) => ({ renderSettings: { ...s.renderSettings, ...patch } })),
  setPlot2dSettings: (patch) => set((s) => ({ plot2dSettings: { ...s.plot2dSettings, ...patch } })),

  refreshPlot2D: async () => {
    const s = get()
    if (!s.activeCurvePath) return
    try {
      const blob = await api.renderPlot2D({
        curve_path: s.activeCurvePath,
        line_path: s.activeLinePath,
        plot_2d: s.plot2dSettings,
        homo_energy: s.activeHomoEnergy,
        format: 'svg'
      })
      const prev = s.svgUrl
      if (prev) URL.revokeObjectURL(prev)
      set({ svgUrl: URL.createObjectURL(blob), plot2dError: null })
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      set({ plot2dError: msg })
      get().setToast(`2D 绘图失败：${msg}`)
    }
  },

  downloadPlot2D: async (fmt) => {
    const s = get()
    if (s.lastTableKind === 'reaction_profile' && s.reactionProfileArtifacts) {
      await s.downloadReactionArtifact(fmt)
      return
    }
    if (!s.activeCurvePath) return
    try {
      const blob = await api.renderPlot2D({
        curve_path: s.activeCurvePath,
        line_path: s.activeLinePath,
        plot_2d: s.plot2dSettings,
        homo_energy: s.activeHomoEnergy,
        format: fmt
      })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `wavestudio_${s.plot2dSettings.kind}_${s.plot2dSettings.journal_preset}.${fmt}`
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      get().setToast(`已导出 ${fmt.toUpperCase()} 矢量图`)
    } catch (e) {
      get().setToast(`导出 ${fmt.toUpperCase()} 失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  runReactionProfile: async (req) => {
    set({ reactionProfileBusy: true, plot2dError: null })
    try {
      const res = await api.renderReactionProfile(req)
      const svgBlob = await api.fetchArtifactBlob(res.artifacts.svg)
      const prev = get().svgUrl
      if (prev) URL.revokeObjectURL(prev)
      set({
        svgUrl: URL.createObjectURL(svgBlob),
        reactionProfileArtifacts: res.artifacts,
        reactionProfileWarnings: res.warnings,
        lastTableKind: 'reaction_profile',
        tableColumns: res.columns,
        tableRows: res.rows,
        lastRunId: res.run_id,
        lastRunOutputDir: res.output_dir,
        viewMode: '2d',
        bottomTab: 'table',
        plot2dError: null
      })
      const totalSteps = req.pathways?.length
        ? req.pathways.reduce((acc, pw) => acc + pw.steps.length, 0)
        : (req.steps?.length ?? 0)
      get().appendLog(res.run_id, 'info', `Reaction profile rendered (${totalSteps} step(s), ${res.warnings.length} warning(s))`)
      get().setToast(
        res.warnings.length > 0
          ? `反应路径图已生成（含 ${res.warnings.length} 条校验提示）`
          : '反应路径 / IRC 能垒图已生成'
      )
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      set({ plot2dError: msg })
      get().setToast(`反应路径绘图失败：${msg}`)
    } finally {
      set({ reactionProfileBusy: false })
    }
  },

  downloadReactionArtifact: async (fmt) => {
    const arts = get().reactionProfileArtifacts
    if (!arts) return
    try {
      const blob = await api.fetchArtifactBlob(arts[fmt])
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `wavestudio_reaction_profile.${fmt}`
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      get().setToast(`已导出反应路径图 (${fmt.toUpperCase()})`)
    } catch (e) {
      get().setToast(`导出失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  setReactionProfileConfig: (reactionProfileConfig) => set({ reactionProfileConfig }),

  loadIrcTrajectoryTo3D: async (args) => {
    try {
      const traj = await api.getIrcTrajectory(args)
      const startIdx = Math.max(0, Math.min(traj.n_frames - 1, traj.ts_index))
      const frame = traj.frames[startIdx]
      const atoms: Atom[] = traj.elements.map((el, i) => ({
        index: i,
        element: el,
        x: frame.coords[i][0],
        y: frame.coords[i][1],
        z: frame.coords[i][2],
        color_hex: traj.atom_colors[i] || '#9CA3AF'
      }))
      set((s) => ({
        ircTrajectory: traj,
        ircFrameIndex: startIdx,
        ircPlaying: false,
        viewMode: '3d',
        atoms,
        bonds: frame.bonds,
        camera: { ...traj.auto_camera, bookmarks: s.camera.bookmarks },
        cameraVersion: s.cameraVersion + 1,
        scene: { ...s.scene, layers: [] }
      }))
      get().setToast(`已载入 IRC 轨迹（共 ${traj.n_frames} 帧，已定位至 TS 帧 #${startIdx + 1}）`)
    } catch (e) {
      get().setToast(`载入 IRC 轨迹失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  setIrcFrameIndex: (idx) => {
    const s = get()
    const traj = s.ircTrajectory
    if (!traj || traj.n_frames === 0) return
    const clamped = Math.max(0, Math.min(traj.n_frames - 1, Math.round(idx)))
    const frame = traj.frames[clamped]
    const atoms: Atom[] = traj.elements.map((el, i) => ({
      index: i,
      element: el,
      x: frame.coords[i][0],
      y: frame.coords[i][1],
      z: frame.coords[i][2],
      color_hex: traj.atom_colors[i] || '#9CA3AF'
    }))
    set({ ircFrameIndex: clamped, atoms, bonds: frame.bonds })
  },

  setIrcPlaying: (ircPlaying) => set({ ircPlaying }),
  setIrcFps: (ircFps) => set({ ircFps }),
  closeIrcTrajectory: () => set({ ircTrajectory: null, ircPlaying: false, ircFrameIndex: 0 }),

  exportCurrentIrcFrameXyz: async () => {
    const s = get()
    const traj = s.ircTrajectory
    if (!traj) return
    const frame = traj.frames[s.ircFrameIndex]
    const outPath = await window.wavestudio?.saveFileDialog(
      `irc_frame_${s.ircFrameIndex + 1}.xyz`,
      [{ name: 'XYZ Structure', extensions: ['xyz'] }]
    )
    if (!outPath) return
    try {
      await api.exportIrcFrameXyz({
        elements: traj.elements,
        coords: frame.coords,
        comment: `IRC frame ${s.ircFrameIndex + 1}/${traj.n_frames} RxCoord=${frame.rxcoord} E=${frame.energy_au}`,
        output_path: outPath
      })
      get().setToast(`已导出当前帧 XYZ：${outPath}`)
    } catch (e) {
      get().setToast(`导出 XYZ 失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  setPanelComposerOpen: (panelComposerOpen) => set({ panelComposerOpen }),

  addPanelItem: (item) =>
    set((s) => ({
      panelItems: [...s.panelItems.slice(0, 11), { ...item, id: `pn_${Date.now()}_${Math.random().toString(36).slice(2, 6)}` }]
    })),

  removePanelItem: (id) => set((s) => ({ panelItems: s.panelItems.filter((x) => x.id !== id) })),

  movePanelItem: (id, dir) =>
    set((s) => {
      const idx = s.panelItems.findIndex((x) => x.id === id)
      if (idx < 0) return s
      const next = idx + dir
      if (next < 0 || next >= s.panelItems.length) return s
      const copy = [...s.panelItems]
      const [item] = copy.splice(idx, 1)
      copy.splice(next, 0, item)
      return { panelItems: copy }
    }),

  updatePanelItem: (id, patch) =>
    set((s) => ({ panelItems: s.panelItems.map((x) => (x.id === id ? { ...x, ...patch } : x)) })),

  clearPanelItems: () => set({ panelItems: [] }),

  captureCurrentPlot2DToPanel: async () => {
    const s = get()
    if (s.lastTableKind === 'reaction_profile' && s.reactionProfileArtifacts?.png) {
      get().addPanelItem({ path: s.reactionProfileArtifacts.png, caption: 'Reaction Profile' })
      get().setToast('已加入多图拼版（反应路径图）')
      return
    }
    if (!s.activeCurvePath) {
      get().setToast('当前没有可加入拼版的 2D 图')
      return
    }
    try {
      const snap = await api.snapshotPlot2DPng({
        curve_path: s.activeCurvePath,
        line_path: s.activeLinePath,
        plot_2d: s.plot2dSettings,
        homo_energy: s.activeHomoEnergy
      })
      get().addPanelItem({ path: snap.png_path, caption: s.plot2dSettings.kind.toUpperCase() })
      get().setToast('已加入多图拼版（2D 谱图快照）')
    } catch (e) {
      get().setToast(`加入拼版失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  captureLatestRenderToPanel: () => {
    const p = get().latestRenderPath
    if (!p) {
      get().setToast('尚未生成 VMD 光追成图')
      return
    }
    get().addPanelItem({ path: p, caption: get().moleculeSummary?.formula || '3D Render' })
    get().setToast('已加入多图拼版（光追成图）')
  },

  resetEspRangeAuto: () => {
    const s = get()
    const espLayer = s.scene.layers.find((l): l is EspLayer => l.type === 'esp_mapped_surface')
    if (!espLayer || !s.lastEspExtremes) return
    const [vmin, vmax] = s.lastEspExtremes
    let range: [number, number] = [-18.83, 18.83]
    let sym = true
    if (vmax > vmin) {
      if (vmin < 0 && vmax > 0 && Math.min(Math.abs(vmin), Math.abs(vmax)) >= 0.15 * Math.max(Math.abs(vmin), Math.abs(vmax))) {
        const bound = Math.round(Math.max(5.0, Math.max(Math.abs(vmin), Math.abs(vmax)) * 0.9) * 10) / 10
        range = [-bound, bound]
        sym = true
      } else {
        let lo = Math.round(vmin * 10) / 10
        let hi = Math.round(vmax * 10) / 10
        if (hi - lo < 1.0) {
          const mid = Math.round(0.5 * (lo + hi) * 10) / 10
          lo = Math.round((mid - 0.5) * 10) / 10
          hi = Math.round((mid + 0.5) * 10) / 10
        }
        range = [lo, hi]
        sym = false
      }
    }
    get().updateLayer(espLayer.id, { color_range: range, symmetric_lock: sym })
    get().setToast(`已自动适配 ESP 色标：${range[0]} ~ ${range[1]} kcal/mol`)
  },

  triggerPublicationRender: async () => {
    const s = get()
    const busy = Object.values(s.tasks).some(
      (t) => t.workflow_id === 'render_publication_figure' && (t.status === 'queued' || t.status === 'running')
    )
    if (busy) {
      get().setToast('光追渲染正在进行中，请稍候')
      return
    }
    if (s.scene.layers.length === 0 && !s.activePdbPath) {
      get().setToast('请先载入分子并计算轨道或 ESP 图层')
      return
    }
    try {
      const camPose: CameraPose = {
        projection: 'orthographic',
        target: s.camera.target,
        view_dir: s.camera.view_dir,
        up: s.camera.up,
        ortho_height_angstrom: s.camera.ortho_height_angstrom,
        aspect: s.renderSettings.width_px / Math.max(s.renderSettings.height_px, 1)
      }
      const res = await api.submitRender({
        molecule_pdb: s.activePdbPath,
        scene: s.scene,
        camera: camPose,
        background: s.background,
        colorbar: s.colorbar,
        render_settings: s.renderSettings
      })
      get().appendLog(res.task_id, 'info', 'Queued VMD 2.0 TachyonInternal publication render')
      get().setToast('已提交 VMD 2.0 光追出图任务')
    } catch (e) {
      get().setToast(`提交光追失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  saveLatestRenderCopy: async () => {
    const s = get()
    if (!s.latestRenderPath) return
    const extMatch = s.latestRenderPath.match(/\.([^.]+)$/)
    const ext = (extMatch?.[1] || 'png').toLowerCase()
    const stem = (s.activeFile?.split(/[\\/]/).pop() || 'wavestudio').replace(/\.[^.]+$/, '')
    const saved = await window.wavestudio?.saveCopyDialog(s.latestRenderPath, `${stem}_render.${ext}`, [
      { name: ext.toUpperCase(), extensions: [ext] }
    ])
    if (saved) get().setToast(`已另存图片：${saved}`)
  },

  openLatestRenderFolder: async () => {
    const target = get().latestRenderPath
    if (!target) return
    await window.wavestudio?.openPathInExplorer(target)
  },

  exportTable: async (fmt) => {
    const { tableRows } = get()
    if (tableRows.length === 0) {
      get().setToast('当前没有可导出的数据表')
      return
    }
    const ext = fmt === 'latex' ? 'tex' : fmt
    const outPath = await window.wavestudio?.saveFileDialog(`wavestudio_results.${ext}`, [
      { name: fmt.toUpperCase(), extensions: [ext] }
    ])
    if (!outPath) return
    try {
      await api.exportTable(tableRows, fmt, outPath)
      get().setToast(`已导出 ${fmt.toUpperCase()}：${outPath}`)
    } catch (e) {
      get().setToast(`导出失败：${String(e)}`)
    }
  },

  exportCitations: async () => {
    const outPath = await window.wavestudio?.saveFileDialog('citations.bib', [
      { name: 'BibTeX', extensions: ['bib'] }
    ])
    if (!outPath) return
    try {
      await api.exportCitations(get().lastCitationsUsed, outPath)
      get().setToast(`已生成参考文献：${outPath}`)
    } catch (e) {
      get().setToast(`生成 BibTeX 失败：${String(e)}`)
    }
  },

  exportBlenderHandoff: async () => {
    const s = get()
    if (!s.lastRunId || !s.latestRenderPath) {
      get().setToast('请先完成一次 3D 分析并运行「光追出图」，再导出 Blender AI 精修包')
      return
    }
    try {
      const camPose: CameraPose = {
        projection: 'orthographic',
        target: s.camera.target,
        view_dir: s.camera.view_dir,
        up: s.camera.up,
        ortho_height_angstrom: s.camera.ortho_height_angstrom,
        aspect: s.camera.aspect
      }
      const res = await api.exportBlenderHandoff({
        run_id: s.lastRunId,
        reference_figure_path: s.latestRenderPath,
        camera: camPose,
        background: s.background
      })
      get().setToast(`已导出 Blender AI 精修包：${res.handoff_dir}`)
      await window.wavestudio?.openPathInExplorer(res.handoff_dir)
    } catch (e) {
      get().setToast(`导出精修包失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  saveProjectFile: async () => {
    const s = get()
    const target =
      s.projectPath ||
      (await window.wavestudio?.saveFileDialog(`${s.projectName.replace(/\.[^.]+$/, '')}.mwproj`, [
        { name: 'WaveStudio Project', extensions: ['mwproj'] }
      ]))
    if (!target) return
    const now = new Date().toISOString()
    const proj: ProjectState = {
      schema_version: '1.0.0',
      project_id: `proj_${Date.now()}`,
      name: s.projectName,
      created_at: now,
      updated_at: now,
      source: {
        primary_file: s.activeFile || 'unloaded',
        converted_fchk: s.convertedFchk,
        auxiliary_files: [],
        non_ascii_warning: s.nonAsciiWarning,
        molecule_summary: s.moleculeSummary
      },
      camera: s.camera,
      scene: s.scene,
      background: s.background,
      colorbar: s.colorbar,
      render_settings: s.renderSettings,
      plot_2d: s.plot2dSettings,
      reaction_profile: s.reactionProfileConfig,
      runs: []
    }
    try {
      await api.saveProject(target, proj)
      set({ projectPath: target })
      get().setToast(`已保存工程：${target}`)
    } catch (e) {
      get().setToast(`保存工程失败：${e instanceof Error ? e.message : String(e)}`)
    }
  },

  openProjectFile: async () => {
    const filePath = await window.wavestudio?.openFileDialog([
      { name: 'WaveStudio Project', extensions: ['mwproj'] }
    ])
    if (filePath) await get().loadFile(filePath)
  },

  newProject: () => {
    set({
      projectName: 'Untitled WaveStudio Project',
      projectPath: null,
      activeFile: null,
      convertedFchk: null,
      activePdbPath: null,
      nonAsciiWarning: null,
      moleculeSummary: null,
      atoms: [],
      bonds: [],
      scene: DEFAULT_SCENE,
      camera: DEFAULT_CAMERA,
      cameraVersion: get().cameraVersion + 1,
      activeCurvePath: null,
      activeLinePath: null,
      svgUrl: null,
      latestRenderPath: null,
      latestRenderUrl: null,
      tableColumns: [],
      tableRows: [],
      lastTableKind: null,
      selectedAtomIndices: [],
      selectedRowIndex: null,
      reactionProfileConfig: DEFAULT_REACTION_PROFILE,
      reactionProfileArtifacts: null,
      reactionProfileWarnings: [],
      ircTrajectory: null,
      ircPlaying: false,
      ircFrameIndex: 0
    })
  }
}))
