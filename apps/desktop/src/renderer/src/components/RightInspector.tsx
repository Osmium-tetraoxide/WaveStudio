import { useState } from 'react'
import { BookOpen, Camera, FolderOpen, LayoutGrid, Loader2, Play, Save, Sparkles, Upload } from 'lucide-react'
import { formatAtomRanges } from '@/lib/atomGeometry'
import { getWorkflowAvailability } from '@/lib/workflowCompat'
import { ReactionProfilePanel } from '@/components/ReactionProfilePanel'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'
import type { BackgroundSpec, BcpOverlayLayer, DualCubeLayer, EspLayer, OrbitalLayer, Plot2DSettings } from '@/types'

export function RightInspector() {
  const [tab, setTab] = useState<'params' | 'visual' | 'export'>('params')
  const [orbSelector, setOrbSelector] = useState('h')
  const [orbGrid, setOrbGrid] = useState<1 | 2 | 3>(2)
  const [fmoLayout, setFmoLayout] = useState<'2x2' | 'ladder'>('2x2')
  const [espGrid, setEspGrid] = useState<'low' | 'medium' | 'high'>('medium')
  const [nciMode, setNciMode] = useState<'nci' | 'igmh'>('nci')
  const [nciGrid, setNciGrid] = useState<1 | 2 | 3>(2)
  const [igmhFrag1, setIgmhFrag1] = useState('')
  const [igmhFrag2, setIgmhFrag2] = useState('')

  // Module 4 Excited-State Suite (Hole-Electron / Summary / TDM / IFCT)
  const [heSubmode, setHeSubmode] = useState<'hole_electron' | 'summary_table' | 'tdm' | 'ifct'>('hole_electron')
  const [heStateIdx, setHeStateIdx] = useState(1)
  const [heGrid, setHeGrid] = useState<1 | 2 | 3>(2)
  const [heIsovalue, setHeIsovalue] = useState(0.002)
  const [heOutFile, setHeOutFile] = useState('')
  const [tdmIncH, setTdmIncH] = useState(false)
  const [ifctPart, setIfctPart] = useState<'hirshfeld' | 'mulliken'>('hirshfeld')
  const [ifctFrags, setIfctFrags] = useState<Array<{ label: string; atom_spec: string }>>([
    { label: 'Donor', atom_spec: '1-15' },
    { label: 'Acceptor', atom_spec: '16-23' }
  ])

  const [m5Submode, setM5Submode] = useState<'charges' | 'mayer' | 'lbo' | 'nado' | 'qtaim'>('charges')
  const [m5BoThresh, setM5BoThresh] = useState(0.1)
  const [nadoPair, setNadoPair] = useState('1,2')
  const [nadoIndex, setNadoIndex] = useState(1)
  const [nadoGrid, setNadoGrid] = useState<1 | 2 | 3>(2)

  // 2D Real-Space Plane Contour Map (Menu 4)
  const [p2Func, setP2Func] = useState<'elf' | 'lol' | 'rho' | 'laplacian' | 'esp' | 'spin' | 'diff_rho'>('elf')
  const [p2Mode, setP2Mode] = useState<'3atoms' | 'xy' | 'xz' | 'yz'>('3atoms')
  const [p2Atoms, setP2Atoms] = useState('1,2,3')
  const [p2Offset, setP2Offset] = useState(0)
  const [p2Pts, setP2Pts] = useState(150)
  const [p2Ref1, setP2Ref1] = useState('')
  const [p2Ref2, setP2Ref2] = useState('')

  // Grid & Difference Density (Menu 5 / 13)
  const [gridSubmode, setGridSubmode] = useState<'single' | 'wf_diff' | 'cube_op'>('single')
  const [gridFunc, setGridFunc] = useState<'elf' | 'lol' | 'rho' | 'laplacian' | 'spin' | 'alie' | 'iri'>('elf')
  const [gridQuality, setGridQuality] = useState<1 | 2 | 3>(2)
  const [gridIso, setGridIso] = useState(0.8)
  const [gridRef1, setGridRef1] = useState('')
  const [gridRef2, setGridRef2] = useState('')
  const [cubeOp, setCubeOp] = useState<'subtract' | 'add' | 'multiply' | 'average'>('subtract')
  const [cubeBPath, setCubeBPath] = useState('')

  // Conceptual DFT: Fukui & Dual Descriptor (Menu 22)
  const [cdftSubmode, setCdftSubmode] = useState<'orbital_weighted' | 'finite_diff'>('orbital_weighted')
  const [cdftDelta, setCdftDelta] = useState(0.1)
  const [cdftNp1, setCdftNp1] = useState('')
  const [cdftNm1, setCdftNm1] = useState('')
  const [cdftGenCube, setCdftGenCube] = useState(true)
  const [cdftCubeFn, setCdftCubeFn] = useState<'dd' | 'f_plus' | 'f_minus' | 'f0'>('dd')
  const [cdftGrid, setCdftGrid] = useState<1 | 2 | 3>(2)

  // Enhanced DOS / PDOS / d-band center / COHP
  const [dosShowFermi, setDosShowFermi] = useState(true)
  const [dosShiftFermi, setDosShiftFermi] = useState(false)
  const [dosEnablePdos, setDosEnablePdos] = useState(false)
  const [dosFrags, setDosFrags] = useState<Array<{ label: string; atom_spec: string; shell: string }>>([
    { label: 'Frag 1', atom_spec: '1-6', shell: '' },
    { label: 'Frag 2', atom_spec: '7-12', shell: '' }
  ])
  const [dosShowOpdos, setDosShowOpdos] = useState(false)
  const [dosEnableDBand, setDosEnableDBand] = useState(false)
  const [dosDBandAtoms, setDosDBandAtoms] = useState('')
  const [dosDBandOccOnly, setDosDBandOccOnly] = useState(false)
  const [dosEnableCohp, setDosEnableCohp] = useState(false)

  const activeFile = useWorkspaceStore((s) => s.activeFile)
  const selectedAtomIndices = useWorkspaceStore((s) => s.selectedAtomIndices)
  const setToast = useWorkspaceStore((s) => s.setToast)
  const lastTableKind = useWorkspaceStore((s) => s.lastTableKind)
  const applyChargesTo3D = useWorkspaceStore((s) => s.applyChargesTo3D)
  const applyCdftTo3D = useWorkspaceStore((s) => s.applyCdftTo3D)
  const applyBondOrdersTo3D = useWorkspaceStore((s) => s.applyBondOrdersTo3D)
  const clearValueLabels = useWorkspaceStore((s) => s.clearValueLabels)
  const selectedWorkflow = useWorkspaceStore((s) => s.selectedWorkflow)
  const compat = getWorkflowAvailability(selectedWorkflow, activeFile)
  const scene = useWorkspaceStore((s) => s.scene)
  const background = useWorkspaceStore((s) => s.background)
  const colorbar = useWorkspaceStore((s) => s.colorbar)
  const renderSettings = useWorkspaceStore((s) => s.renderSettings)
  const plot2d = useWorkspaceStore((s) => s.plot2dSettings)
  const activeCurvePath = useWorkspaceStore((s) => s.activeCurvePath)
  const tasks = useWorkspaceStore((s) => s.tasks)
  const lastEspExtremes = useWorkspaceStore((s) => s.lastEspExtremes)
  const latestRenderPath = useWorkspaceStore((s) => s.latestRenderPath)

  const runWorkflow = useWorkspaceStore((s) => s.runWorkflow)
  const updateLayer = useWorkspaceStore((s) => s.updateLayer)
  const resetEspRangeAuto = useWorkspaceStore((s) => s.resetEspRangeAuto)
  const setMeshLod = useWorkspaceStore((s) => s.setMeshLod)
  const setBackground = useWorkspaceStore((s) => s.setBackground)
  const setColorbar = useWorkspaceStore((s) => s.setColorbar)
  const setRenderSettings = useWorkspaceStore((s) => s.setRenderSettings)
  const setPlot2dSettings = useWorkspaceStore((s) => s.setPlot2dSettings)
  const refreshPlot2D = useWorkspaceStore((s) => s.refreshPlot2D)
  const triggerFmoGrid = useWorkspaceStore((s) => s.triggerFmoGrid)
  const triggerPublicationRender = useWorkspaceStore((s) => s.triggerPublicationRender)
  const saveLatestRenderCopy = useWorkspaceStore((s) => s.saveLatestRenderCopy)
  const openLatestRenderFolder = useWorkspaceStore((s) => s.openLatestRenderFolder)
  const exportCitations = useWorkspaceStore((s) => s.exportCitations)
  const exportBlenderHandoff = useWorkspaceStore((s) => s.exportBlenderHandoff)

  const activeAnalysisTask = Object.values(tasks).find(
    (t) =>
      (t.status === 'queued' || t.status === 'running') &&
      t.workflow_id !== 'render_publication_figure' &&
      t.workflow_id !== 'inspect_wavefunction'
  )
  const activeRenderTask = Object.values(tasks).find(
    (t) => t.workflow_id === 'render_publication_figure' && (t.status === 'queued' || t.status === 'running')
  )

  const orbLayer = scene.layers.find((l): l is OrbitalLayer => l.type === 'orbital_isosurface') ?? null
  const espLayer = scene.layers.find((l): l is EspLayer => l.type === 'esp_mapped_surface') ?? null
  const dualLayer = scene.layers.find((l): l is DualCubeLayer => l.type === 'dual_cube_isosurface') ?? null
  const bcpLayer = scene.layers.find((l): l is BcpOverlayLayer => l.type === 'qtaim_bcp_overlay') ?? null

  const handleRun = () => {
    if (selectedWorkflow === 'module1_orbital') {
      void runWorkflow('module1_orbital', { orbital_selector: orbSelector, grid_quality: orbGrid, isovalue: 0.04 })
    } else if (selectedWorkflow === 'module2_esp') {
      void runWorkflow('module2_esp', { grid_preset: espGrid })
    } else if (selectedWorkflow === 'module3_igmh_nci') {
      void runWorkflow('module3_igmh_nci', {
        mode: nciMode,
        grid_quality: nciGrid,
        frag1: igmhFrag1.trim(),
        frag2: igmhFrag2.trim()
      })
    } else if (selectedWorkflow === 'module4_hole_electron') {
      void runWorkflow('module4_hole_electron', {
        submode: heSubmode,
        state_index: heStateIdx,
        grid_quality: heGrid,
        isovalue: heIsovalue,
        out_file: heOutFile.trim(),
        include_hydrogens: tdmIncH,
        ifct_partition: ifctPart,
        ifct_fragments: ifctFrags
      })
    } else if (selectedWorkflow === 'module5_plane2d') {
      const refs = [p2Ref1.trim(), p2Ref2.trim()].filter(Boolean)
      void runWorkflow('module5_plane2d', {
        func_code: p2Func,
        plane_mode: p2Mode,
        plane_atoms: p2Atoms.trim(),
        plane_offset: p2Offset,
        grid_points: p2Pts,
        ref_files: refs
      })
    } else if (selectedWorkflow === 'module5_qtaim_charges') {
      if (m5Submode === 'nado') {
        void runWorkflow('module5_qtaim_charges', {
          submode: 'nado',
          atom_pair: nadoPair.trim(),
          nado_index: nadoIndex,
          grid_quality: nadoGrid
        })
      } else {
        void runWorkflow('module5_qtaim_charges', {
          submode: m5Submode,
          bond_order_threshold: m5BoThresh
        })
      }
    } else if (selectedWorkflow === 'module5_grid_diff') {
      if (gridSubmode === 'cube_op') {
        void runWorkflow('module5_grid_diff', {
          submode: 'cube_op',
          cube_op: cubeOp,
          cube_b: cubeBPath.trim(),
          isovalue: gridIso
        })
      } else if (gridSubmode === 'wf_diff') {
        const refs = [gridRef1.trim(), gridRef2.trim()].filter(Boolean)
        void runWorkflow('module5_grid_diff', {
          submode: 'wf_diff',
          func_code: gridFunc,
          grid_quality: gridQuality,
          ref_files: refs,
          ref_ops: refs.map(() => '-'),
          isovalue: gridIso
        })
      } else {
        void runWorkflow('module5_grid_diff', {
          submode: 'single',
          func_code: gridFunc,
          grid_quality: gridQuality,
          isovalue: gridIso
        })
      }
    } else if (selectedWorkflow === 'module5_cdft') {
      void runWorkflow('module5_cdft', {
        submode: cdftSubmode,
        delta_au: cdftDelta,
        file_n_plus_1: cdftNp1.trim(),
        file_n_minus_1: cdftNm1.trim(),
        generate_3d_cube: cdftGenCube,
        cube_function: cdftCubeFn,
        grid_quality: cdftGrid
      })
    } else if (selectedWorkflow === 'module6_tdos') {
      void runWorkflow('module6_tdos', {
        x_unit: plot2d.x_unit === 'eV' || plot2d.x_unit === 'a.u.' ? plot2d.x_unit : 'eV',
        enable_pdos: dosEnablePdos,
        pdos_fragments: dosEnablePdos ? dosFrags : [],
        show_opdos: dosEnablePdos && dosShowOpdos,
        show_fermi_line: dosShowFermi,
        shift_to_fermi: dosShiftFermi,
        compute_d_band_center: dosEnableDBand,
        d_band_atom_spec: dosDBandAtoms.trim(),
        d_band_occupied_only: dosDBandOccOnly,
        enable_cohp: dosEnableCohp
      })
    } else {
      void runWorkflow(selectedWorkflow, {})
    }
  }

  const pickBgImage = async () => {
    const path = await window.wavestudio?.openFileDialog([
      { name: 'Images', extensions: ['png', 'jpg', 'jpeg', 'webp'] }
    ])
    if (path) {
      setBackground({
        mode: 'image',
        image: { path, fit: 'cover', blur_px: 0, brightness: 1.0 }
      })
    }
  }

  const grabSelectedRange = (onFill: (spec: string) => void, exactCount?: number) => {
    if (selectedAtomIndices.length === 0) {
      setToast('请先在 3D 视口点击选择原子（Ctrl+点击 或 开启多选模式）')
      return
    }
    if (exactCount && selectedAtomIndices.length !== exactCount) {
      setToast(`需要恰好选中 ${exactCount} 个原子（当前已选 ${selectedAtomIndices.length} 个）`)
      return
    }
    const val = exactCount ? selectedAtomIndices.map((i) => i + 1).join(',') : formatAtomRanges(selectedAtomIndices)
    onFill(val)
    setToast(`已填入原子：${val}`)
  }

  return (
    <aside className="flex h-full flex-col bg-ws-panel text-[13px]">
      {/* Tabs */}
      <div className="grid grid-cols-3 border-b border-ws-border bg-ws-bg/60">
        {(
          [
            ['params', '分析参数'],
            ['visual', '视觉色标'],
            ['export', '出图导出']
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            onClick={() => setTab(id)}
            className={`py-2.5 text-xs font-semibold transition-colors ${
              tab === id
                ? 'border-b-2 border-ws-accent bg-ws-panel text-ws-text'
                : 'text-ws-muted hover:text-ws-text'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-3.5">
        {tab === 'params' && (
          <>
            <div className="rounded-md border border-ws-border bg-ws-surface/50 p-3">
              <div className="mb-2.5 text-xs font-semibold text-ws-text">
                当前工作流：<span className="font-mono text-ws-accent">{selectedWorkflow}</span>
              </div>

              {selectedWorkflow === 'module1_orbital' && (
                <div className="space-y-2.5">
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">目标轨道（h / l / h-1 / 编号）</label>
                    <input
                      value={orbSelector}
                      onChange={(e) => setOrbSelector(e.target.value)}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-ws-text outline-none focus:border-ws-accent"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">格点精度</label>
                    <select
                      value={orbGrid}
                      onChange={(e) => setOrbGrid(Number(e.target.value) as 1 | 2 | 3)}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value={1}>低 (~125k 格点，极速)</option>
                      <option value={2}>中 (~512k 格点，推荐)</option>
                      <option value={3}>高 (~1.72M 格点，论文精修)</option>
                    </select>
                  </div>
                </div>
              )}

              {selectedWorkflow === 'module2_esp' && (
                <div className="space-y-2">
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">cubegen 匹配格点精度</label>
                    <select
                      value={espGrid}
                      onChange={(e) => setEspGrid(e.target.value as 'low' | 'medium' | 'high')}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value="low">低 (50, 秒级预览)</option>
                      <option value="medium">中 (80, 推荐论文级)</option>
                      <option value="high">高 (120, 超精细)</option>
                    </select>
                  </div>
                  <p className="text-[10px] leading-relaxed text-ws-muted">
                    自动联动 Multiwfn 12 计算极值点与 MPI，并使用 cubegen 直出匹配格点（约快 25×）。
                  </p>
                </div>
              )}

              {selectedWorkflow === 'module3_igmh_nci' && (
                <div className="space-y-2">
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">分析模式</label>
                    <select
                      value={nciMode}
                      onChange={(e) => setNciMode(e.target.value as 'nci' | 'igmh')}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value="nci">NCI-RDG（全体系免分片）</option>
                      <option value="igmh">IGMH（片段间弱相互作用）</option>
                    </select>
                  </div>
                  {nciMode === 'igmh' && (
                    <div className="space-y-2">
                      <div>
                        <div className="mb-0.5 flex items-center justify-between text-xs text-ws-muted">
                          <span>片段 1 原子</span>
                          <button type="button" onClick={() => grabSelectedRange(setIgmhFrag1)} className="text-sky-400 hover:underline">从3D填入</button>
                        </div>
                        <input
                          placeholder="如 1-15"
                          value={igmhFrag1}
                          onChange={(e) => setIgmhFrag1(e.target.value)}
                          className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text"
                        />
                      </div>
                      <div>
                        <div className="mb-0.5 flex items-center justify-between text-xs text-ws-muted">
                          <span>片段 2 原子</span>
                          <button type="button" onClick={() => grabSelectedRange(setIgmhFrag2)} className="text-sky-400 hover:underline">从3D填入</button>
                        </div>
                        <input
                          placeholder="如 16-23"
                          value={igmhFrag2}
                          onChange={(e) => setIgmhFrag2(e.target.value)}
                          className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text"
                        />
                      </div>
                    </div>
                  )}
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">格点精度</label>
                    <select
                      value={nciGrid}
                      onChange={(e) => setNciGrid(Number(e.target.value) as 1 | 2 | 3)}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value={1}>低 (~125k 格点，极速)</option>
                      <option value={2}>中 (~512k 格点，推荐)</option>
                      <option value={3}>高 (~1.72M 格点，精细)</option>
                    </select>
                  </div>
                  <p className="text-[10px] leading-relaxed text-ws-muted">
                    自动生成蓝(氢键/吸引)-绿(范德华)-红(位阻) 3D 等值面与 2D 彩色散点图。
                  </p>
                </div>
              )}

              {selectedWorkflow === 'module4_hole_electron' && (
                <div className="space-y-2.5">
                  <div>
                    <label className="mb-1 block text-xs text-ws-muted">激发态分析子模块</label>
                    <select
                      value={heSubmode}
                      onChange={(e) => setHeSubmode(e.target.value as typeof heSubmode)}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value="hole_electron">空穴-电子 3D 分析 (18→1)</option>
                      <option value="summary_table">激发态汇总表 S₁–Sₙ (LaTeX/CSV)</option>
                      <option value="tdm">跃迁密度矩阵热图 TDM (18→2)</option>
                      <option value="ifct">片段电荷转移 IFCT (18→8)</option>
                    </select>
                  </div>

                  {heSubmode !== 'summary_table' && (
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="mb-0.5 block text-xs text-ws-muted">激发态 (S_n)</label>
                        <input
                          type="number"
                          min={1}
                          max={50}
                          value={heStateIdx}
                          onChange={(e) => setHeStateIdx(Math.max(1, Number(e.target.value) || 1))}
                          className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text"
                        />
                      </div>
                      {heSubmode === 'hole_electron' && (
                        <div>
                          <label className="mb-0.5 block text-xs text-ws-muted">等值面阈值</label>
                          <input
                            type="number"
                            step={0.0005}
                            min={0.0005}
                            value={heIsovalue}
                            onChange={(e) => setHeIsovalue(Math.max(0.0005, Number(e.target.value) || 0.002))}
                            className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text"
                          />
                        </div>
                      )}
                    </div>
                  )}

                  {heSubmode === 'hole_electron' && (
                    <div>
                      <label className="mb-0.5 block text-xs text-ws-muted">格点精度</label>
                      <select
                        value={heGrid}
                        onChange={(e) => setHeGrid(Number(e.target.value) as 1 | 2 | 3)}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                      >
                        <option value={1}>低 (~125k 格点，极速)</option>
                        <option value={2}>中 (~512k 格点，推荐)</option>
                        <option value={3}>高 (~1.72M 格点，精细)</option>
                      </select>
                    </div>
                  )}

                  {heSubmode === 'tdm' && (
                    <div className="space-y-2">
                      <label className="flex items-center gap-1.5 text-xs text-ws-muted">
                        <input type="checkbox" checked={tdmIncH} onChange={(e) => setTdmIncH(e.target.checked)} />
                        热图包含 H 原子
                      </label>
                      {plot2d.kind === 'tdm' && activeCurvePath && (
                        <select
                          value={plot2d.plane_colormap || 'inferno'}
                          onChange={(e) => {
                            setPlot2dSettings({ plane_colormap: e.target.value })
                            void refreshPlot2D()
                          }}
                          className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-xs text-ws-text"
                        >
                          <option value="inferno">配色: Inferno（论文经典）</option>
                          <option value="viridis">配色: Viridis</option>
                          <option value="YlOrRd">配色: YlOrRd</option>
                          <option value="Blues">配色: Blues</option>
                        </select>
                      )}
                    </div>
                  )}

                  {heSubmode === 'ifct' && (
                    <div className="space-y-2">
                      <div>
                        <label className="mb-0.5 block text-xs text-ws-muted">电子分区方法</label>
                        <select
                          value={ifctPart}
                          onChange={(e) => setIfctPart(e.target.value as 'hirshfeld' | 'mulliken')}
                          className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-xs text-ws-text"
                        >
                          <option value="hirshfeld">Hirshfeld（稳健，兼容弥散基组）</option>
                          <option value="mulliken">Mulliken（极速）</option>
                        </select>
                      </div>
                      <div className="space-y-1.5">
                        {ifctFrags.map((fr, idx) => (
                          <div key={idx} className="space-y-1 rounded border border-ws-border/70 bg-ws-bg/50 p-1.5">
                            <div className="flex items-center justify-between text-xs">
                              <input
                                value={fr.label}
                                placeholder="片段名称"
                                onChange={(e) => setIfctFrags((arr) => arr.map((it, i) => (i === idx ? { ...it, label: e.target.value } : it)))}
                                className="w-24 rounded border border-ws-border bg-ws-bg px-1.5 py-0.5 text-xs text-ws-text"
                              />
                              <div className="flex items-center gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => grabSelectedRange((val) => setIfctFrags((arr) => arr.map((it, i) => (i === idx ? { ...it, atom_spec: val } : it))))}
                                  className="text-sky-400 hover:underline"
                                >
                                  从3D填入
                                </button>
                                {ifctFrags.length > 2 && (
                                  <button type="button" onClick={() => setIfctFrags((arr) => arr.filter((_, i) => i !== idx))} className="text-rose-400">×</button>
                                )}
                              </div>
                            </div>
                            <input
                              value={fr.atom_spec}
                              placeholder="原子范围，如 1-15"
                              onChange={(e) => setIfctFrags((arr) => arr.map((it, i) => (i === idx ? { ...it, atom_spec: e.target.value } : it)))}
                              className="w-full rounded border border-ws-border bg-ws-bg px-2 py-0.5 font-mono text-xs text-ws-text"
                            />
                          </div>
                        ))}
                        {ifctFrags.length < 4 && (
                          <button
                            type="button"
                            onClick={() => setIfctFrags((arr) => [...arr, { label: `Frag ${arr.length + 1}`, atom_spec: '' }])}
                            className="text-xs text-ws-accent hover:underline"
                          >
                            + 添加片段
                          </button>
                        )}
                      </div>
                    </div>
                  )}

                  <div>
                    <label className="mb-0.5 block text-xs text-ws-muted">TDDFT .out/.log（留空自动配对同名文件）</label>
                    <div className="flex gap-1">
                      <input
                        placeholder="自动配对同目录 .out/.log"
                        value={heOutFile}
                        onChange={(e) => setHeOutFile(e.target.value)}
                        className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text"
                      />
                      <button
                        onClick={async () => {
                          const p = await window.wavestudio?.openFileDialog([
                            { name: 'Gaussian Output', extensions: ['out', 'log'] }
                          ])
                          if (p) setHeOutFile(p)
                        }}
                        className="rounded bg-ws-surface px-2 text-xs text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
                      >
                        选文件
                      </button>
                    </div>
                  </div>
                </div>
              )}

              {selectedWorkflow === 'module5_plane2d' && (
                <div className="space-y-2.5">
                  <div>
                    <label className="mb-1 block text-xs text-ws-muted">实空间函数（菜单 4）</label>
                    <select
                      value={p2Func}
                      onChange={(e) => setP2Func(e.target.value as typeof p2Func)}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value="elf">ELF (电子局域函数)</option>
                      <option value="lol">LOL (局域化轨道定位)</option>
                      <option value="rho">电子密度 ρ (对数填色)</option>
                      <option value="laplacian">拉普拉斯 ∇²ρ (正负实虚等高线)</option>
                      <option value="esp">静电势 ESP</option>
                      <option value="spin">自旋密度 (Spin)</option>
                      <option value="diff_rho">差分密度 Δρ (需选参考文件)</option>
                    </select>
                  </div>
                  {p2Func === 'diff_rho' && (
                    <div className="space-y-1.5">
                      <div className="flex gap-1">
                        <input placeholder="参考文件 1 (减数，必填)" value={p2Ref1} onChange={(e) => setP2Ref1(e.target.value)} className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text" />
                        <button onClick={async () => { const p = await window.wavestudio?.openFileDialog([{ name: 'Wavefunction', extensions: ['chk', 'fch', 'fchk', 'wfx', 'mwfn'] }]); if (p) setP2Ref1(p) }} className="rounded bg-ws-surface px-2 text-xs ring-1 ring-ws-border hover:bg-ws-hover">选文件</button>
                      </div>
                      <div className="flex gap-1">
                        <input placeholder="参考文件 2 (可选)" value={p2Ref2} onChange={(e) => setP2Ref2(e.target.value)} className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text" />
                        <button onClick={async () => { const p = await window.wavestudio?.openFileDialog([{ name: 'Wavefunction', extensions: ['chk', 'fch', 'fchk', 'wfx', 'mwfn'] }]); if (p) setP2Ref2(p) }} className="rounded bg-ws-surface px-2 text-xs ring-1 ring-ws-border hover:bg-ws-hover">选文件</button>
                      </div>
                    </div>
                  )}
                  <div>
                    <label className="mb-1 block text-xs text-ws-muted">切面定义方式</label>
                    <select
                      value={p2Mode}
                      onChange={(e) => setP2Mode(e.target.value as typeof p2Mode)}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value="3atoms">3 个原子定平面（推荐）</option>
                      <option value="xy">XY 平面 (指定 Z)</option>
                      <option value="xz">XZ 平面 (指定 Y)</option>
                      <option value="yz">YZ 平面 (指定 X)</option>
                    </select>
                  </div>
                  {p2Mode === '3atoms' ? (
                    <div>
                      <div className="mb-0.5 flex items-center justify-between text-xs text-ws-muted">
                        <span>3 个原子编号</span>
                        <button type="button" onClick={() => grabSelectedRange(setP2Atoms, 3)} className="text-sky-400 hover:underline">
                          从3D填入(3原子)
                        </button>
                      </div>
                      <input
                        placeholder="如 1,2,3"
                        value={p2Atoms}
                        onChange={(e) => setP2Atoms(e.target.value)}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text"
                      />
                    </div>
                  ) : (
                    <div>
                      <label className="mb-0.5 block text-xs text-ws-muted">平面坐标偏移 (Å)</label>
                      <input
                        type="number"
                        step={0.1}
                        value={p2Offset}
                        onChange={(e) => setP2Offset(Number(e.target.value) || 0)}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text"
                      />
                    </div>
                  )}
                  <div>
                    <label className="mb-0.5 block text-xs text-ws-muted">网格分辨率</label>
                    <select value={p2Pts} onChange={(e) => setP2Pts(Number(e.target.value))} className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-xs text-ws-text">
                      <option value={80}>80 × 80（极速预览）</option>
                      <option value={150}>150 × 150（论文推荐）</option>
                      <option value={220}>220 × 220（超精细）</option>
                    </select>
                  </div>
                  {plot2d.kind === 'plane2d' && activeCurvePath && (
                    <div className="space-y-1.5 rounded border border-ws-border/70 bg-ws-bg/50 p-2">
                      <select
                        value={plot2d.plane_colormap || 'jet'}
                        onChange={(e) => {
                          setPlot2dSettings({ plane_colormap: e.target.value })
                          void refreshPlot2D()
                        }}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-xs text-ws-text"
                      >
                        <option value="jet">色带: Jet (Multiwfn 经典)</option>
                        <option value="turbo">色带: Turbo</option>
                        <option value="RdBu_r">色带: RdBu_r (红蓝发散)</option>
                        <option value="viridis">色带: Viridis</option>
                        <option value="plasma">色带: Plasma</option>
                      </select>
                      <div className="flex items-center gap-3 text-xs text-ws-muted">
                        <label className="flex items-center gap-1">
                          <input
                            type="checkbox"
                            checked={plot2d.plane_show_contours ?? true}
                            onChange={(e) => {
                              setPlot2dSettings({ plane_show_contours: e.target.checked })
                              void refreshPlot2D()
                            }}
                          />
                          等高线
                        </label>
                        <label className="flex items-center gap-1">
                          <input
                            type="checkbox"
                            checked={plot2d.plane_show_atoms ?? true}
                            onChange={(e) => {
                              setPlot2dSettings({ plane_show_atoms: e.target.checked })
                              void refreshPlot2D()
                            }}
                          />
                          投影原子与键
                        </label>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {selectedWorkflow === 'module5_qtaim_charges' && (
                <div className="space-y-2">
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">分析子模块</label>
                    <select
                      value={m5Submode}
                      onChange={(e) => {
                        const v = e.target.value as 'charges' | 'mayer' | 'lbo' | 'nado' | 'qtaim'
                        setM5Submode(v)
                        if (v === 'lbo' && m5BoThresh === 0.1) setM5BoThresh(0.05)
                        if (v === 'mayer' && m5BoThresh === 0.05) setM5BoThresh(0.1)
                      }}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value="charges">原子电荷 (Hirshfeld / ADCH / CM5)</option>
                      <option value="mayer">Mayer 键级分析</option>
                      <option value="lbo">LBO 拉普拉斯键级 (9→8)</option>
                      <option value="nado">NAdO 自然自适应轨道 (9→20)</option>
                      <option value="qtaim">AIM 拓扑 (BCP/RCP/CCP + 键径)</option>
                    </select>
                  </div>
                  {(m5Submode === 'mayer' || m5Submode === 'lbo') && (
                    <div>
                      <label className="mb-0.5 block text-[10px] text-ws-muted">最小键级显示阈值</label>
                      <input
                        type="number"
                        step={0.05}
                        min={0}
                        value={m5BoThresh}
                        onChange={(e) => setM5BoThresh(Math.max(0, Number(e.target.value) || 0))}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[11px] text-ws-text"
                      />
                    </div>
                  )}
                  {m5Submode === 'nado' && (
                    <div className="space-y-2">
                      <div className="grid grid-cols-2 gap-1.5">
                        <div>
                          <div className="mb-0.5 flex items-center justify-between text-xs text-ws-muted">
                            <span>目标原子对</span>
                            <button type="button" onClick={() => grabSelectedRange(setNadoPair, 2)} className="text-sky-400 hover:underline">
                              从3D填入
                            </button>
                          </div>
                          <input
                            placeholder="如 20,21"
                            value={nadoPair}
                            onChange={(e) => setNadoPair(e.target.value)}
                            className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-xs text-ws-text"
                          />
                        </div>
                        <div>
                          <label className="mb-0.5 block text-[10px] text-ws-muted">导出轨道序号</label>
                          <input
                            type="number"
                            min={1}
                            max={20}
                            value={nadoIndex}
                            onChange={(e) => setNadoIndex(Math.max(1, Number(e.target.value) || 1))}
                            className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[11px] text-ws-text"
                          />
                        </div>
                      </div>
                      <div>
                        <label className="mb-0.5 block text-[10px] text-ws-muted">等值面格点精度</label>
                        <select
                          value={nadoGrid}
                          onChange={(e) => setNadoGrid(Number(e.target.value) as 1 | 2 | 3)}
                          className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                        >
                          <option value={1}>低 (~125k 格点，极速)</option>
                          <option value={2}>中 (~512k 格点，推荐)</option>
                          <option value={3}>高 (~1.72M 格点，精细)</option>
                        </select>
                      </div>
                      <p className="text-[10px] leading-relaxed text-ws-muted">
                        自动生成 AOM.txt 与 NAdOs.mwfn，输出键级特征值分解表并可视化选中 NAdO 3D 轨道。
                      </p>
                    </div>
                  )}
                </div>
              )}

              {selectedWorkflow === 'module5_grid_diff' && (
                <div className="space-y-2">
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">模式</label>
                    <select
                      value={gridSubmode}
                      onChange={(e) => {
                        const m = e.target.value as 'single' | 'wf_diff' | 'cube_op'
                        setGridSubmode(m)
                        if (m === 'wf_diff' || m === 'cube_op') setGridIso(0.002)
                        else setGridIso(gridFunc === 'elf' ? 0.8 : gridFunc === 'lol' ? 0.55 : gridFunc === 'rho' ? 0.05 : 0.002)
                      }}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value="single">单文件实空间格点 (菜单 5)</option>
                      <option value="wf_diff">多波函数差分密度 Δρ (菜单 5→0)</option>
                      <option value="cube_op">Cube 文件代数运算 (菜单 13→11)</option>
                    </select>
                  </div>
                  {gridSubmode !== 'cube_op' ? (
                    <>
                      <div>
                        <label className="mb-0.5 block text-[10px] text-ws-muted">实空间函数</label>
                        <select
                          value={gridFunc}
                          onChange={(e) => {
                            const f = e.target.value as typeof gridFunc
                            setGridFunc(f)
                            const defMap: Record<string, number> = { elf: 0.8, lol: 0.55, rho: gridSubmode === 'wf_diff' ? 0.002 : 0.05, laplacian: 0.15, spin: 0.002, alie: 0.4, iri: 1.0 }
                            setGridIso(defMap[f] ?? 0.05)
                          }}
                          className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                        >
                          <option value="elf">ELF (电子局域函数)</option>
                          <option value="lol">LOL (局域化轨道定位)</option>
                          <option value="rho">电子密度 ρ</option>
                          <option value="laplacian">拉普拉斯 ∇²ρ</option>
                          <option value="spin">自旋密度 (Spin)</option>
                          <option value="alie">ALIE (平均局域电离能)</option>
                          <option value="iri">IRI (相互作用区域指示)</option>
                        </select>
                      </div>
                      {gridSubmode === 'wf_diff' && (
                        <div className="space-y-1.5">
                          <div className="flex gap-1">
                            <input placeholder="参考文件 1 (减数，必填)" value={gridRef1} onChange={(e) => setGridRef1(e.target.value)} className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[10px] text-ws-text" />
                            <button onClick={async () => { const p = await window.wavestudio?.openFileDialog([{ name: 'Wavefunction', extensions: ['chk', 'fch', 'fchk', 'wfx', 'mwfn'] }]); if (p) setGridRef1(p) }} className="rounded bg-ws-surface px-2 text-[10px] ring-1 ring-ws-border hover:bg-ws-hover">选文件</button>
                          </div>
                          <div className="flex gap-1">
                            <input placeholder="参考文件 2 (可选，AB-A-B)" value={gridRef2} onChange={(e) => setGridRef2(e.target.value)} className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[10px] text-ws-text" />
                            <button onClick={async () => { const p = await window.wavestudio?.openFileDialog([{ name: 'Wavefunction', extensions: ['chk', 'fch', 'fchk', 'wfx', 'mwfn'] }]); if (p) setGridRef2(p) }} className="rounded bg-ws-surface px-2 text-[10px] ring-1 ring-ws-border hover:bg-ws-hover">选文件</button>
                          </div>
                        </div>
                      )}
                      <div className="grid grid-cols-2 gap-1.5">
                        <div>
                          <label className="mb-0.5 block text-[10px] text-ws-muted">格点精度</label>
                          <select value={gridQuality} onChange={(e) => setGridQuality(Number(e.target.value) as 1 | 2 | 3)} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[11px] text-ws-text">
                            <option value={1}>低 (~125k)</option>
                            <option value={2}>中 (~512k)</option>
                            <option value={3}>高 (~1.72M)</option>
                          </select>
                        </div>
                        <div>
                          <label className="mb-0.5 block text-[10px] text-ws-muted">默认等值面</label>
                          <input type="number" step={0.002} value={gridIso} onChange={(e) => setGridIso(Math.max(0.0002, Number(e.target.value) || 0.002))} className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[11px] text-ws-text" />
                        </div>
                      </div>
                    </>
                  ) : (
                    <div className="space-y-1.5">
                      <select value={cubeOp} onChange={(e) => setCubeOp(e.target.value as typeof cubeOp)} className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text">
                        <option value="subtract">A − B（差分密度）</option>
                        <option value="add">A + B（叠加）</option>
                        <option value="multiply">A × B（乘积）</option>
                        <option value="average">(A + B) / 2（平均）</option>
                      </select>
                      <div className="flex gap-1">
                        <input placeholder="选择第二个 .cub 文件 (Cube B)" value={cubeBPath} onChange={(e) => setCubeBPath(e.target.value)} className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[10px] text-ws-text" />
                        <button onClick={async () => { const p = await window.wavestudio?.openFileDialog([{ name: 'Cube', extensions: ['cub', 'cube'] }]); if (p) setCubeBPath(p) }} className="rounded bg-ws-surface px-2 text-[10px] ring-1 ring-ws-border hover:bg-ws-hover">选文件</button>
                      </div>
                      <input type="number" step={0.001} value={gridIso} onChange={(e) => setGridIso(Math.max(0.0002, Number(e.target.value) || 0.002))} className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[11px] text-ws-text" />
                    </div>
                  )}
                </div>
              )}

              {selectedWorkflow === 'module5_cdft' && (
                <div className="space-y-2">
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">计算方法</label>
                    <select value={cdftSubmode} onChange={(e) => setCdftSubmode(e.target.value as typeof cdftSubmode)} className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none">
                      <option value="orbital_weighted">单文件轨道加权 OW-福井 &amp; OW-CDD (22→6/7)</option>
                      <option value="finite_diff">经典三态差分 简缩福井 &amp; CDD (22→2/3)</option>
                    </select>
                  </div>
                  {cdftSubmode === 'orbital_weighted' ? (
                    <div>
                      <label className="mb-0.5 block text-[10px] text-ws-muted">加权宽度 delta (a.u.)</label>
                      <input type="number" step={0.01} min={0.01} value={cdftDelta} onChange={(e) => setCdftDelta(Math.max(0.01, Number(e.target.value) || 0.1))} className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[11px] text-ws-text" />
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      <div className="flex gap-1">
                        <input placeholder="N+1 (阴离子 .fch/.chk)" value={cdftNp1} onChange={(e) => setCdftNp1(e.target.value)} className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[10px] text-ws-text" />
                        <button onClick={async () => { const p = await window.wavestudio?.openFileDialog([{ name: 'Wavefunction', extensions: ['chk', 'fch', 'fchk', 'wfx', 'mwfn'] }]); if (p) setCdftNp1(p) }} className="rounded bg-ws-surface px-2 text-[10px] ring-1 ring-ws-border hover:bg-ws-hover">选文件</button>
                      </div>
                      <div className="flex gap-1">
                        <input placeholder="N-1 (阳离子 .fch/.chk)" value={cdftNm1} onChange={(e) => setCdftNm1(e.target.value)} className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[10px] text-ws-text" />
                        <button onClick={async () => { const p = await window.wavestudio?.openFileDialog([{ name: 'Wavefunction', extensions: ['chk', 'fch', 'fchk', 'wfx', 'mwfn'] }]); if (p) setCdftNm1(p) }} className="rounded bg-ws-surface px-2 text-[10px] ring-1 ring-ws-border hover:bg-ws-hover">选文件</button>
                      </div>
                    </div>
                  )}
                  <label className="flex items-center gap-1.5 text-[11px] text-ws-muted">
                    <input type="checkbox" checked={cdftGenCube} onChange={(e) => setCdftGenCube(e.target.checked)} />
                    同时生成 3D 等值面 (.cub)
                  </label>
                  {cdftGenCube && (
                    <div className="grid grid-cols-2 gap-1.5">
                      <select value={cdftCubeFn} onChange={(e) => setCdftCubeFn(e.target.value as typeof cdftCubeFn)} className="rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[11px] text-ws-text">
                        <option value="dd">双描述符 CDD</option>
                        <option value="f_plus">Fukui f+</option>
                        <option value="f_minus">Fukui f−</option>
                        <option value="f0">Fukui f0</option>
                      </select>
                      <select value={cdftGrid} onChange={(e) => setCdftGrid(Number(e.target.value) as 1 | 2 | 3)} className="rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[11px] text-ws-text">
                        <option value={1}>低精度</option>
                        <option value={2}>中精度</option>
                        <option value={3}>高精度</option>
                      </select>
                    </div>
                  )}
                </div>
              )}

              {selectedWorkflow.startsWith('module6_') && (
                <div className="space-y-2.5">
                  <div>
                    <label className="mb-1 block text-[11px] text-ws-muted">期刊排版预设</label>
                    <select
                      value={plot2d.journal_preset}
                      onChange={(e) => {
                        setPlot2dSettings({ journal_preset: e.target.value as Plot2DSettings['journal_preset'] })
                        if (activeCurvePath) void refreshPlot2D()
                      }}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                    >
                      <option value="acs_single">ACS 单栏 (8.3 cm)</option>
                      <option value="acs_double">ACS 双栏 (17.5 cm)</option>
                      <option value="nature_single">Nature 单栏 (8.9 cm)</option>
                      <option value="nature_double">Nature 双栏 (18.3 cm)</option>
                      <option value="rsc_single">RSC 单栏 (8.3 cm)</option>
                      <option value="rsc_double">RSC 双栏 (17.1 cm)</option>
                    </select>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="mb-0.5 block text-[10px] text-ws-muted">展宽函数</label>
                      <select
                        value={plot2d.broadening}
                        onChange={(e) => {
                          setPlot2dSettings({
                            broadening: e.target.value as Plot2DSettings['broadening'],
                            recompute_broadening: true
                          })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                        className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[11px] text-ws-text outline-none"
                      >
                        <option value="gaussian">Gaussian</option>
                        <option value="lorentzian">Lorentzian</option>
                      </select>
                    </div>
                    <div>
                      <label className="mb-0.5 block text-[10px] text-ws-muted">
                        FWHM ({selectedWorkflow === 'module6_ir' ? 'cm⁻¹' : selectedWorkflow === 'module6_tdos' ? plot2d.x_unit : 'eV'})
                      </label>
                      <input
                        type="number"
                        min={0.005}
                        step={selectedWorkflow === 'module6_ir' ? 1 : selectedWorkflow === 'module6_tdos' ? 0.01 : 0.05}
                        value={plot2d.fwhm}
                        onChange={(e) => {
                          const v = Math.max(0.005, Number(e.target.value) || 0.01)
                          setPlot2dSettings({ fwhm: v, recompute_broadening: true })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[11px] text-ws-text"
                      />
                    </div>
                  </div>

                  {(selectedWorkflow === 'module6_uvvis' ||
                    selectedWorkflow === 'module6_ecd' ||
                    selectedWorkflow === 'module6_tdos') && (
                    <div>
                      <label className="mb-0.5 block text-[10px] text-ws-muted">X 轴单位</label>
                      <select
                        value={plot2d.x_unit}
                        onChange={(e) => {
                          setPlot2dSettings({
                            x_unit: e.target.value as Plot2DSettings['x_unit'],
                            x_range: null,
                            recompute_broadening: true
                          })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-[11px] text-ws-text outline-none"
                      >
                        {selectedWorkflow === 'module6_tdos' ? (
                          <>
                            <option value="a.u.">Hartree (a.u.)</option>
                            <option value="eV">电子伏特 (eV)</option>
                          </>
                        ) : (
                          <>
                            <option value="nm">波长 (nm)</option>
                            <option value="eV">激发能 (eV)</option>
                          </>
                        )}
                      </select>
                    </div>
                  )}

                  <div>
                    <div className="mb-0.5 flex items-center justify-between text-[10px] text-ws-muted">
                      <span>自定义 X 范围</span>
                      {plot2d.x_range && (
                        <button
                          onClick={() => {
                            setPlot2dSettings({ x_range: null })
                            if (activeCurvePath) void refreshPlot2D()
                          }}
                          className="text-ws-accent hover:underline"
                        >
                          自动
                        </button>
                      )}
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      <input
                        type="number"
                        placeholder="Min"
                        value={plot2d.x_range?.[0] ?? ''}
                        onChange={(e) => {
                          const minV = e.target.value === '' ? null : Number(e.target.value)
                          const maxV = plot2d.x_range?.[1] ?? (minV !== null ? minV + 100 : null)
                          setPlot2dSettings({ x_range: minV !== null && maxV !== null ? [minV, maxV] : null })
                        }}
                        onBlur={() => activeCurvePath && void refreshPlot2D()}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[11px] text-ws-text"
                      />
                      <input
                        type="number"
                        placeholder="Max"
                        value={plot2d.x_range?.[1] ?? ''}
                        onChange={(e) => {
                          const maxV = e.target.value === '' ? null : Number(e.target.value)
                          const minV = plot2d.x_range?.[0] ?? (maxV !== null ? Math.max(0, maxV - 100) : null)
                          setPlot2dSettings({ x_range: minV !== null && maxV !== null ? [minV, maxV] : null })
                        }}
                        onBlur={() => activeCurvePath && void refreshPlot2D()}
                        className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-[11px] text-ws-text"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1 text-[10px] text-ws-muted">
                      <span>曲线颜色</span>
                      <input
                        type="color"
                        value={plot2d.line_color}
                        onChange={(e) => {
                          setPlot2dSettings({ line_color: e.target.value })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                        className="h-4 w-5 cursor-pointer bg-transparent"
                      />
                    </label>
                    <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1 text-[10px] text-ws-muted">
                      <span>振子竖线</span>
                      <input
                        type="color"
                        value={plot2d.stick_color}
                        onChange={(e) => {
                          setPlot2dSettings({ stick_color: e.target.value })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                        className="h-4 w-5 cursor-pointer bg-transparent"
                      />
                    </label>
                  </div>

                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-ws-muted">
                    <label className="flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={plot2d.show_sticks}
                        onChange={(e) => {
                          setPlot2dSettings({ show_sticks: e.target.checked })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                      />
                      显示振子竖线
                    </label>
                    <label className="flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={plot2d.show_fill}
                        onChange={(e) => {
                          setPlot2dSettings({ show_fill: e.target.checked })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                      />
                      填充阴影
                    </label>
                    <label className="flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={plot2d.annotate_peaks}
                        onChange={(e) => {
                          setPlot2dSettings({ annotate_peaks: e.target.checked })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                      />
                      自动标峰
                    </label>
                    {plot2d.annotate_peaks && (
                      <input
                        type="number"
                        min={1}
                        max={12}
                        title="最多标注峰数"
                        value={plot2d.max_peak_labels}
                        onChange={(e) => {
                          setPlot2dSettings({ max_peak_labels: Math.min(12, Math.max(1, Number(e.target.value) || 5)) })
                          if (activeCurvePath) void refreshPlot2D()
                        }}
                        className="w-11 rounded border border-ws-border bg-ws-bg px-1 py-0.5 font-mono text-[10px] text-ws-text"
                      />
                    )}
                  </div>

                  {/* DOS / PDOS / Fermi / d-band center / COHP Options */}
                  {selectedWorkflow === 'module6_tdos' && (
                    <div className="space-y-2 rounded border border-emerald-700/50 bg-emerald-950/20 p-2">
                      <div className="text-[10px] font-semibold text-emerald-200">DOS 增强选项（PDOS / Fermi / d 带中心 / COHP）</div>
                      <div className="flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-ws-muted">
                        <label className="flex items-center gap-1">
                          <input type="checkbox" checked={dosShowFermi} onChange={(e) => setDosShowFermi(e.target.checked)} />
                          标 Fermi/HOMO 线
                        </label>
                        <label className="flex items-center gap-1">
                          <input type="checkbox" checked={dosShiftFermi} onChange={(e) => setDosShiftFermi(e.target.checked)} />
                          E − E_F 平移
                        </label>
                      </div>
                      <label className="flex items-center gap-1 text-[11px] text-ws-text">
                        <input type="checkbox" checked={dosEnablePdos} onChange={(e) => setDosEnablePdos(e.target.checked)} />
                        启用 PDOS 分波态密度 (10→-1)
                      </label>
                      {dosEnablePdos && (
                        <div className="space-y-1.5 pl-1">
                          {dosFrags.map((fr, idx) => (
                            <div key={idx} className="grid grid-cols-[1fr_1fr_46px_18px] items-center gap-1">
                              <input
                                value={fr.label}
                                placeholder="标签"
                                onChange={(e) => setDosFrags((arr) => arr.map((it, i) => (i === idx ? { ...it, label: e.target.value } : it)))}
                                className="min-w-0 rounded border border-ws-border bg-ws-bg px-1 py-0.5 text-[10px] text-ws-text"
                              />
                              <div className="flex min-w-0 items-center gap-0.5">
                                <input
                                  value={fr.atom_spec}
                                  placeholder="1-6/Fe"
                                  onChange={(e) => setDosFrags((arr) => arr.map((it, i) => (i === idx ? { ...it, atom_spec: e.target.value } : it)))}
                                  className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-1 py-0.5 font-mono text-xs text-ws-text"
                                />
                                <button
                                  type="button"
                                  title="从 3D 视口已选原子填入"
                                  onClick={() => grabSelectedRange((val) => setDosFrags((arr) => arr.map((it, i) => (i === idx ? { ...it, atom_spec: val } : it))))}
                                  className="shrink-0 rounded bg-ws-surface px-1 py-0.5 text-[10px] text-sky-300 hover:bg-ws-hover"
                                >
                                  3D
                                </button>
                              </div>
                              <select
                                value={fr.shell}
                                onChange={(e) => setDosFrags((arr) => arr.map((it, i) => (i === idx ? { ...it, shell: e.target.value } : it)))}
                                className="rounded border border-ws-border bg-ws-bg px-0.5 py-0.5 text-[10px] text-ws-text"
                              >
                                <option value="">全</option>
                                <option value="S">s</option>
                                <option value="P">p</option>
                                <option value="D">d</option>
                                <option value="F">f</option>
                              </select>
                              <button
                                onClick={() => setDosFrags((arr) => arr.filter((_, i) => i !== idx))}
                                className="text-[11px] text-rose-400 hover:text-rose-300"
                                title="删除片段"
                              >
                                ×
                              </button>
                            </div>
                          ))}
                          <div className="flex items-center justify-between">
                            {dosFrags.length < 4 && (
                              <button
                                onClick={() => setDosFrags((arr) => [...arr, { label: `Frag ${arr.length + 1}`, atom_spec: '', shell: '' }])}
                                className="text-[10px] text-ws-accent hover:underline"
                              >
                                + 添加片段
                              </button>
                            )}
                            <label className="flex items-center gap-1 text-[10px] text-ws-muted">
                              <input type="checkbox" checked={dosShowOpdos} disabled={dosFrags.length < 2} onChange={(e) => setDosShowOpdos(e.target.checked)} />
                              绘制 OPDOS
                            </label>
                          </div>
                        </div>
                      )}
                      <label className="flex items-center gap-1 text-[11px] text-ws-text">
                        <input type="checkbox" checked={dosEnableDBand} onChange={(e) => setDosEnableDBand(e.target.checked)} />
                        计算并标注 d 带中心 (ε_d)
                      </label>
                      {dosEnableDBand && (
                        <div className="space-y-1 pl-1">
                          <div className="flex gap-1">
                            <input
                              value={dosDBandAtoms}
                              placeholder="目标原子（留空=全部 d，如 Fe 或 1-4）"
                              onChange={(e) => setDosDBandAtoms(e.target.value)}
                              className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-0.5 font-mono text-xs text-ws-text"
                            />
                            <button
                              type="button"
                              onClick={() => grabSelectedRange(setDosDBandAtoms)}
                              className="shrink-0 rounded bg-ws-surface px-1.5 text-xs text-sky-300 ring-1 ring-ws-border hover:bg-ws-hover"
                            >
                              3D填入
                            </button>
                          </div>
                          <label className="flex items-center gap-1 text-[10px] text-ws-muted">
                            <input type="checkbox" checked={dosDBandOccOnly} onChange={(e) => setDosDBandOccOnly(e.target.checked)} />
                            仅积分占据态 (E ≤ E_F)
                          </label>
                        </div>
                      )}
                      <label className="flex items-center gap-1 text-[11px] text-ws-text">
                        <input type="checkbox" checked={dosEnableCohp} onChange={(e) => setDosEnableCohp(e.target.checked)} />
                        同时计算 COHP / ICOHP (10→-7)
                      </label>
                      {plot2d.cohp_curve_path && (
                        <div className="grid grid-cols-3 gap-1 pt-1">
                          {(
                            [
                              ['dos', 'tdos', 'DOS'],
                              ['cohp', 'cohp', 'COHP'],
                              ['dos_cohp', 'dos_cohp', '联图']
                            ] as const
                          ).map(([mode, kind, lbl]) => (
                            <button
                              key={mode}
                              onClick={() => {
                                setPlot2dSettings({ dos_view_mode: mode, kind })
                                void refreshPlot2D()
                              }}
                              className={`rounded py-0.5 text-[10px] font-medium ${
                                plot2d.dos_view_mode === mode
                                  ? 'bg-emerald-600 text-white'
                                  : 'bg-ws-bg text-ws-muted ring-1 ring-ws-border hover:text-ws-text'
                              }`}
                            >
                              {lbl}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Experimental Spectrum Overlay */}
                  <div className="space-y-1.5 rounded border border-ws-border/70 bg-ws-bg/60 p-2">
                    <div className="text-[10px] font-semibold text-ws-text">实验谱叠加对比</div>
                    <button
                      onClick={async () => {
                        const p = await window.wavestudio?.openFileDialog([
                          { name: 'Spectrum Data', extensions: ['csv', 'txt', 'dat'] }
                        ])
                        if (p) {
                          setPlot2dSettings({ exp_overlay_path: p })
                          if (activeCurvePath) void refreshPlot2D()
                        }
                      }}
                      className="flex w-full items-center justify-center gap-1 rounded bg-ws-surface py-1 text-[11px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
                    >
                      <Upload className="h-3 w-3" />
                      {plot2d.exp_overlay_path ? '更换实验谱…' : '导入实验谱 (.csv/.txt)…'}
                    </button>
                    {plot2d.exp_overlay_path && (
                      <>
                        <div className="flex items-center justify-between gap-1 text-[10px]">
                          <span className="truncate font-mono text-emerald-300" title={plot2d.exp_overlay_path}>
                            {plot2d.exp_overlay_path.split(/[\\/]/).pop()}
                          </span>
                          <button
                            onClick={() => {
                              setPlot2dSettings({ exp_overlay_path: null })
                              if (activeCurvePath) void refreshPlot2D()
                            }}
                            className="shrink-0 text-rose-400 hover:underline"
                          >
                            清除
                          </button>
                        </div>
                        <label className="flex items-center gap-1 text-[10px] text-ws-muted">
                          <input
                            type="checkbox"
                            checked={plot2d.exp_normalize}
                            onChange={(e) => {
                              setPlot2dSettings({ exp_normalize: e.target.checked })
                              if (activeCurvePath) void refreshPlot2D()
                            }}
                          />
                          归一化实验谱纵轴高度
                        </label>
                      </>
                    )}
                  </div>
                </div>
              )}

              {selectedWorkflow === 'module7_reaction_profile' && <ReactionProfilePanel />}

              {selectedWorkflow !== 'module7_reaction_profile' && !compat.enabled && (
                <div className="mt-2 rounded border border-amber-700/60 bg-amber-950/50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-200">
                  {compat.reason}
                </div>
              )}

              {selectedWorkflow !== 'module7_reaction_profile' && (
                <button
                  onClick={handleRun}
                  disabled={Boolean(activeAnalysisTask) || !compat.enabled}
                  className="mt-3 flex w-full items-center justify-center gap-1.5 rounded bg-ws-accent py-1.5 text-xs font-semibold text-white hover:bg-ws-accentHover disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {activeAnalysisTask ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      计算中… ({Math.round(activeAnalysisTask.progress)}%)
                    </>
                  ) : (
                    <>
                      <Play className="h-3.5 w-3.5" /> 运行分析
                    </>
                  )}
                </button>
              )}
            </div>

            {/* Quick 3D value labeling after charges / bond-order / CDFT runs */}
            {selectedWorkflow === 'module5_cdft' && lastTableKind === 'cdft' && (
              <div className="space-y-2 rounded-md border border-fuchsia-700/50 bg-fuchsia-950/25 p-2.5">
                <div className="text-[11px] font-semibold text-fuchsia-200">3D 福井/双描述符数值标注</div>
                <div className="grid grid-cols-4 gap-1">
                  {(['cdd', 'f_plus', 'f_minus', 'f0'] as const).map((m) => (
                    <button key={m} onClick={() => applyCdftTo3D(m)} className="rounded bg-fuchsia-700/80 py-1 text-[10px] font-medium text-white hover:bg-fuchsia-600">
                      {m === 'cdd' ? 'CDD' : m === 'f_plus' ? 'f+' : m === 'f_minus' ? 'f−' : 'f0'}
                    </button>
                  ))}
                </div>
                {Object.keys(scene.atom_value_labels).length > 0 && (
                  <button onClick={clearValueLabels} className="w-full rounded bg-ws-surface py-1 text-[10px] text-rose-300 ring-1 ring-ws-border hover:bg-ws-hover">
                    清除全部 3D 数值标注
                  </button>
                )}
              </div>
            )}
            {selectedWorkflow === 'module5_qtaim_charges' &&
              (lastTableKind === 'charges' || lastTableKind === 'mayer' || lastTableKind === 'lbo') && (
                <div className="space-y-2 rounded-md border border-sky-700/50 bg-sky-950/25 p-2.5">
                  <div className="text-[11px] font-semibold text-sky-200">3D 数值标注</div>
                  <p className="text-[10px] leading-relaxed text-ws-muted">
                    {lastTableKind === 'charges'
                      ? '将最新计算的原子电荷叠加到 3D 分子上，并在 VMD 光追成图中同步输出。'
                      : '点击下方数据表每行「+ 标此键」或在 3D 视口右键某根化学键，可单独标注所需键级。'}
                  </p>
                  {lastTableKind === 'charges' ? (
                    <div className="grid grid-cols-3 gap-1">
                      <button
                        onClick={() => applyChargesTo3D('adch')}
                        className="rounded bg-sky-700/80 py-1 text-[10px] font-medium text-white hover:bg-sky-600"
                      >
                        ADCH
                      </button>
                      <button
                        onClick={() => applyChargesTo3D('cm5')}
                        className="rounded bg-sky-700/80 py-1 text-[10px] font-medium text-white hover:bg-sky-600"
                      >
                        CM5
                      </button>
                      <button
                        onClick={() => applyChargesTo3D('hirshfeld')}
                        className="rounded bg-sky-700/80 py-1 text-[10px] font-medium text-white hover:bg-sky-600"
                      >
                        Hirshfeld
                      </button>
                    </div>
                  ) : (
                    <button
                      onClick={() => applyBondOrdersTo3D()}
                      className="w-full rounded bg-teal-700/80 py-1.5 text-[11px] font-medium text-white hover:bg-teal-600"
                    >
                      全部标 {lastTableKind === 'lbo' ? 'LBO' : 'Mayer'} 键级到 3D 化学键
                    </button>
                  )}
                  {(Object.keys(scene.atom_value_labels).length > 0 || scene.bond_value_labels.length > 0) && (
                    <button
                      onClick={clearValueLabels}
                      className="w-full rounded bg-ws-surface py-1 text-[10px] text-rose-300 ring-1 ring-ws-border hover:bg-ws-hover"
                    >
                      清除全部 3D 数值标注
                    </button>
                  )}
                </div>
              )}

            {/* B4: Frontier MO 4-Panel Composition */}
            {selectedWorkflow === 'module1_orbital' && (
              <div className="space-y-2 rounded-md border border-indigo-700/50 bg-indigo-950/25 p-2.5">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-indigo-200">
                  <LayoutGrid className="h-3.5 w-3.5 text-indigo-400" />
                  前线轨道一键组图 (HOMO-1 ~ LUMO+1)
                </div>
                <p className="text-[10px] leading-relaxed text-ws-muted">
                  锁定当前正交视角与样式，自动渲染 4 条前线轨道并拼合能级（eV）与能隙 ΔE 标注。
                </p>
                <select
                  value={fmoLayout}
                  onChange={(e) => setFmoLayout(e.target.value as '2x2' | 'ladder')}
                  className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-[11px] text-ws-text outline-none"
                >
                  <option value="2x2">2×2 论文组图（推荐）</option>
                  <option value="ladder">横向能级阶梯图</option>
                </select>
                <button
                  onClick={() => void triggerFmoGrid(fmoLayout, orbGrid)}
                  disabled={Boolean(activeAnalysisTask) || !compat.enabled}
                  className="flex w-full items-center justify-center gap-1.5 rounded bg-indigo-600 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <LayoutGrid className="h-3.5 w-3.5" /> 生成 4 联能级组图
                </button>
              </div>
            )}
          </>
        )}

        {tab === 'visual' && (
          <>
            {/* Orbital Controls */}
            {orbLayer && (
              <div className="space-y-2.5 rounded-md border border-ws-border bg-ws-surface/50 p-2.5">
                <div className="text-[11px] font-semibold text-ws-text">分子轨道等值面</div>
                <div>
                  <div className="mb-1 flex justify-between font-mono text-[11px]">
                    <span className="text-ws-muted">阈值 (Isovalue)</span>
                    <span className="text-ws-text">{orbLayer.isovalue.toFixed(3)}</span>
                  </div>
                  <input
                    type="range"
                    min={0.005}
                    max={0.12}
                    step={0.002}
                    value={orbLayer.isovalue}
                    onPointerDown={() => setMeshLod(2)}
                    onPointerUp={() => setMeshLod(1)}
                    onChange={(e) => updateLayer(orbLayer.id, { isovalue: Number(e.target.value) })}
                    className="w-full accent-blue-500"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                    <span className="text-ws-muted">正相位</span>
                    <input
                      type="color"
                      value={orbLayer.positive_color}
                      onChange={(e) => updateLayer(orbLayer.id, { positive_color: e.target.value })}
                      className="h-5 w-6 cursor-pointer bg-transparent"
                    />
                  </label>
                  <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                    <span className="text-ws-muted">负相位</span>
                    <input
                      type="color"
                      value={orbLayer.negative_color}
                      onChange={(e) => updateLayer(orbLayer.id, { negative_color: e.target.value })}
                      className="h-5 w-6 cursor-pointer bg-transparent"
                    />
                  </label>
                </div>
                <div>
                  <div className="mb-1 flex justify-between font-mono text-[11px]">
                    <span className="text-ws-muted">不透明度</span>
                    <span>{Math.round(orbLayer.opacity * 100)}%</span>
                  </div>
                  <input
                    type="range"
                    min={0.15}
                    max={1.0}
                    step={0.05}
                    value={orbLayer.opacity}
                    onChange={(e) => updateLayer(orbLayer.id, { opacity: Number(e.target.value) })}
                    className="w-full accent-blue-500"
                  />
                </div>
              </div>
            )}

            {/* ESP 0ms GLSL Controls */}
            {espLayer && (
              <div className="space-y-2.5 rounded-md border border-ws-border bg-ws-surface/50 p-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold text-ws-text">ESP 色标映射 (0ms GPU)</span>
                  {lastEspExtremes && (
                    <button
                      onClick={resetEspRangeAuto}
                      className="rounded bg-ws-bg px-1.5 py-0.5 text-[10px] text-ws-accent ring-1 ring-ws-border hover:bg-ws-hover"
                    >
                      自动适配
                    </button>
                  )}
                </div>
                {lastEspExtremes && (
                  <p className="font-mono text-[10px] text-ws-muted">
                    实测 V_s: {lastEspExtremes[0].toFixed(1)} ~ {lastEspExtremes[1].toFixed(1)} kcal/mol
                  </p>
                )}
                <select
                  value={espLayer.colormap}
                  onChange={(e) => updateLayer(espLayer.id, { colormap: e.target.value as EspLayer['colormap'] })}
                  className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                >
                  <option value="RWB">RWB（红负-白零-蓝正 · 经典）</option>
                  <option value="BWR">BWR（蓝负-白零-红正）</option>
                  <option value="BGR">BGR（蓝吸引-绿范德华-红排斥 · NCI/IGMH）</option>
                  <option value="RdBu_r">RdBu_r（论文柔和红蓝）</option>
                  <option value="coolwarm">CoolWarm</option>
                  <option value="viridis">Viridis（色盲友好）</option>
                </select>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-0.5 block text-[10px] text-ws-muted">Min ({espLayer.unit})</label>
                    <input
                      type="number"
                      step={1}
                      value={espLayer.color_range[0]}
                      onChange={(e) => {
                        const v = Number(e.target.value)
                        updateLayer(espLayer.id, {
                          color_range: espLayer.symmetric_lock ? [v, -v] : [v, espLayer.color_range[1]]
                        })
                      }}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-ws-text"
                    />
                  </div>
                  <div>
                    <label className="mb-0.5 block text-[10px] text-ws-muted">Max ({espLayer.unit})</label>
                    <input
                      type="number"
                      step={1}
                      value={espLayer.color_range[1]}
                      onChange={(e) => {
                        const v = Number(e.target.value)
                        updateLayer(espLayer.id, {
                          color_range: espLayer.symmetric_lock ? [-v, v] : [espLayer.color_range[0], v]
                        })
                      }}
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-ws-text"
                    />
                  </div>
                </div>
                <div>
                  <div className="mb-1 flex justify-between font-mono text-[11px]">
                    <span className="text-ws-muted">不透明度 (Opacity)</span>
                    <span className="text-ws-text">{Math.round(espLayer.opacity * 100)}%</span>
                  </div>
                  <input
                    type="range"
                    min={0.15}
                    max={1.0}
                    step={0.05}
                    value={espLayer.opacity}
                    onChange={(e) => updateLayer(espLayer.id, { opacity: Number(e.target.value) })}
                    className="w-full accent-blue-500"
                  />
                  <p className="mt-0.5 text-[10px] text-ws-muted">
                    调低可透视内部 CPK 分子骨架（3D 视口与 VMD 光追同步生效）
                  </p>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-ws-muted">表面材质</label>
                  <select
                    value={espLayer.material}
                    onChange={(e) => updateLayer(espLayer.id, { material: e.target.value as EspLayer['material'] })}
                    className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
                  >
                    <option value="glossy">Glossy（高光 · 推荐）</option>
                    <option value="translucent">Translucent（磨砂半透明）</option>
                    <option value="ao_shiny">AOShiny（柔和 AO 光泽）</option>
                    <option value="opaque">Opaque（哑光）</option>
                  </select>
                </div>
                <div className="flex items-center justify-between text-[11px] text-ws-muted">
                  <label className="flex items-center gap-1">
                    <input
                      type="checkbox"
                      checked={espLayer.symmetric_lock}
                      onChange={(e) => updateLayer(espLayer.id, { symmetric_lock: e.target.checked })}
                    />
                    对称锁定 (-a ~ +a)
                  </label>
                  <label className="flex items-center gap-1">
                    <input
                      type="checkbox"
                      checked={espLayer.show_extrema}
                      onChange={(e) => updateLayer(espLayer.id, { show_extrema: e.target.checked })}
                    />
                    显示极值球
                  </label>
                </div>
                <label className="flex items-center gap-1.5 text-[11px] text-ws-muted">
                  <input
                    type="checkbox"
                    checked={colorbar.enabled}
                    onChange={(e) => setColorbar({ enabled: e.target.checked })}
                  />
                  成图附加透明 Colorbar
                </label>
              </div>
            )}

            {/* Dual Cube (Hole-Electron) Controls */}
            {dualLayer && (
              <div className="space-y-2.5 rounded-md border border-ws-border bg-ws-surface/50 p-2.5">
                <div className="text-[11px] font-semibold text-ws-text">空穴-电子等值面</div>
                <div>
                  <div className="mb-1 flex justify-between font-mono text-[11px]">
                    <span className="text-ws-muted">阈值 (Isovalue)</span>
                    <span className="text-ws-text">{dualLayer.isovalue.toFixed(4)}</span>
                  </div>
                  <input
                    type="range"
                    min={0.0005}
                    max={0.02}
                    step={0.0005}
                    value={dualLayer.isovalue}
                    onPointerDown={() => setMeshLod(2)}
                    onPointerUp={() => setMeshLod(1)}
                    onChange={(e) => updateLayer(dualLayer.id, { isovalue: Number(e.target.value) })}
                    className="w-full accent-blue-500"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                    <span className="text-ws-muted">空穴 (Hole)</span>
                    <input
                      type="color"
                      value={dualLayer.color_a}
                      onChange={(e) => updateLayer(dualLayer.id, { color_a: e.target.value })}
                      className="h-5 w-6 cursor-pointer bg-transparent"
                    />
                  </label>
                  <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                    <span className="text-ws-muted">电子 (Elec)</span>
                    <input
                      type="color"
                      value={dualLayer.color_b}
                      onChange={(e) => updateLayer(dualLayer.id, { color_b: e.target.value })}
                      className="h-5 w-6 cursor-pointer bg-transparent"
                    />
                  </label>
                </div>
                <div>
                  <div className="mb-1 flex justify-between font-mono text-[11px]">
                    <span className="text-ws-muted">不透明度</span>
                    <span>{Math.round(dualLayer.opacity * 100)}%</span>
                  </div>
                  <input
                    type="range"
                    min={0.15}
                    max={1.0}
                    step={0.05}
                    value={dualLayer.opacity}
                    onChange={(e) => updateLayer(dualLayer.id, { opacity: Number(e.target.value) })}
                    className="w-full accent-blue-500"
                  />
                </div>
              </div>
            )}

            {/* QTAIM BCP Overlay Controls */}
            {bcpLayer && (
              <div className="space-y-2 rounded-md border border-ws-border bg-ws-surface/50 p-2.5">
                <div className="text-[11px] font-semibold text-ws-text">QTAIM 键临界点 (BCP)</div>
                <div>
                  <div className="mb-1 flex justify-between font-mono text-[11px]">
                    <span className="text-ws-muted">球体半径</span>
                    <span>{bcpLayer.sphere_radius.toFixed(2)} Å</span>
                  </div>
                  <input
                    type="range"
                    min={0.08}
                    max={0.35}
                    step={0.01}
                    value={bcpLayer.sphere_radius}
                    onChange={(e) => updateLayer(bcpLayer.id, { sphere_radius: Number(e.target.value) })}
                    className="w-full accent-orange-500"
                  />
                </div>
                <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                  <span className="text-ws-muted">BCP 颜色</span>
                  <input
                    type="color"
                    value={bcpLayer.color}
                    onChange={(e) => updateLayer(bcpLayer.id, { color: e.target.value })}
                    className="h-5 w-6 cursor-pointer bg-transparent"
                  />
                </label>
                <label className="flex items-center gap-1.5 text-[11px] text-ws-muted">
                  <input
                    type="checkbox"
                    checked={bcpLayer.show_paths ?? true}
                    onChange={(e) => updateLayer(bcpLayer.id, { show_paths: e.target.checked })}
                  />
                  显示 AIM 键径 (Bond Paths)
                </label>
                <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                  <span className="text-ws-muted">键径颜色</span>
                  <input
                    type="color"
                    value={bcpLayer.path_color ?? '#F59E0B'}
                    onChange={(e) => updateLayer(bcpLayer.id, { path_color: e.target.value })}
                    className="h-5 w-6 cursor-pointer bg-transparent"
                  />
                </label>
              </div>
            )}

            {/* 5-Mode Custom Background */}
            <div className="space-y-2 rounded-md border border-ws-border bg-ws-surface/50 p-2.5">
              <div className="text-[11px] font-semibold text-ws-text">自定义背景 (5 模式零重渲)</div>
              <select
                value={background.mode}
                onChange={(e) => {
                  const mode = e.target.value as BackgroundSpec['mode']
                  setBackground({
                    ...background,
                    mode,
                    solid_color: background.solid_color || '#0F172A',
                    gradient: background.gradient || {
                      type: 'linear',
                      start_color: '#0F172A',
                      end_color: '#1E3A5F',
                      angle_deg: 180
                    }
                  })
                }}
                className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text outline-none"
              >
                <option value="white">纯白论文底</option>
                <option value="transparent">真透明底 (PNG RGBA)</option>
                <option value="solid">自定义纯色</option>
                <option value="gradient">自定义渐变</option>
                <option value="image">自定义背景图片</option>
              </select>

              {background.mode === 'solid' && (
                <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                  <span className="text-ws-muted">背景颜色</span>
                  <input
                    type="color"
                    value={background.solid_color || '#0F172A'}
                    onChange={(e) => setBackground({ ...background, solid_color: e.target.value })}
                    className="h-5 w-8 cursor-pointer bg-transparent"
                  />
                </label>
              )}

              {background.mode === 'gradient' && background.gradient && (
                <div className="space-y-2">
                  <div className="grid grid-cols-2 gap-2">
                    <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                      <span className="text-ws-muted">起始</span>
                      <input
                        type="color"
                        value={background.gradient.start_color}
                        onChange={(e) =>
                          setBackground({
                            ...background,
                            gradient: { ...background.gradient!, start_color: e.target.value }
                          })
                        }
                        className="h-5 w-6 bg-transparent"
                      />
                    </label>
                    <label className="flex items-center justify-between rounded bg-ws-bg px-2 py-1">
                      <span className="text-ws-muted">结束</span>
                      <input
                        type="color"
                        value={background.gradient.end_color}
                        onChange={(e) =>
                          setBackground({
                            ...background,
                            gradient: { ...background.gradient!, end_color: e.target.value }
                          })
                        }
                        className="h-5 w-6 bg-transparent"
                      />
                    </label>
                  </div>
                  <select
                    value={background.gradient.type}
                    onChange={(e) =>
                      setBackground({
                        ...background,
                        gradient: { ...background.gradient!, type: e.target.value as 'linear' | 'radial' }
                      })
                    }
                    className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text"
                  >
                    <option value="linear">线性渐变</option>
                    <option value="radial">径向渐变</option>
                  </select>
                </div>
              )}

              {background.mode === 'image' && (
                <button
                  onClick={() => void pickBgImage()}
                  className="w-full rounded bg-ws-bg py-1.5 text-[11px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
                >
                  {background.image?.path ? `更换图片 (${background.image.path.split(/[\\/]/).pop()})` : '选择背景图片…'}
                </button>
              )}
            </div>
          </>
        )}

        {tab === 'export' && (
          <div className="space-y-3">
            <div className="space-y-2.5 rounded-md border border-ws-border bg-ws-surface/50 p-2.5">
              <div className="text-[11px] font-semibold text-ws-text">VMD 2.0 TachyonInternal 光追</div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-0.5 block text-[10px] text-ws-muted">宽度 (px)</label>
                  <input
                    type="number"
                    value={renderSettings.width_px}
                    onChange={(e) => setRenderSettings({ width_px: Number(e.target.value) })}
                    className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-ws-text"
                  />
                </div>
                <div>
                  <label className="mb-0.5 block text-[10px] text-ws-muted">高度 (px)</label>
                  <input
                    type="number"
                    value={renderSettings.height_px}
                    onChange={(e) => setRenderSettings({ height_px: Number(e.target.value) })}
                    className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-ws-text"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-0.5 block text-[10px] text-ws-muted">DPI</label>
                  <select
                    value={renderSettings.dpi}
                    onChange={(e) => setRenderSettings({ dpi: Number(e.target.value) as 300 | 600 })}
                    className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-ws-text"
                  >
                    <option value={300}>300 DPI</option>
                    <option value={600}>600 DPI</option>
                  </select>
                </div>
                <div>
                  <label className="mb-0.5 block text-[10px] text-ws-muted">抗锯齿 (AA)</label>
                  <input
                    type="number"
                    min={1}
                    max={32}
                    value={renderSettings.aa_samples}
                    onChange={(e) => setRenderSettings({ aa_samples: Number(e.target.value) })}
                    className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 font-mono text-ws-text"
                  />
                </div>
              </div>
              <label className="flex items-center gap-1.5 text-[11px] text-ws-muted">
                <input
                  type="checkbox"
                  checked={renderSettings.ao_enabled}
                  onChange={(e) => setRenderSettings({ ao_enabled: e.target.checked })}
                />
                启用环境光遮蔽 (AO)
              </label>

              <label className="flex items-center gap-1.5 text-[11px] text-ws-muted">
                <input
                  type="checkbox"
                  checked={renderSettings.autocrop}
                  onChange={(e) => setRenderSettings({ autocrop: e.target.checked })}
                />
                自动裁边 (关闭可用于 1:1 像素叠加对比)
              </label>

              <button
                onClick={() => void triggerPublicationRender()}
                disabled={Boolean(activeRenderTask)}
                className="flex w-full items-center justify-center gap-1.5 rounded bg-ws-accent py-1.5 text-xs font-semibold text-white hover:bg-ws-accentHover disabled:cursor-not-allowed disabled:opacity-60"
              >
                {activeRenderTask ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    渲染中… ({Math.round(activeRenderTask.progress)}%)
                  </>
                ) : (
                  <>
                    <Camera className="h-3.5 w-3.5" /> 渲染论文级光追终稿
                  </>
                )}
              </button>

              {latestRenderPath && (
                <div className="grid grid-cols-2 gap-1.5">
                  <button
                    onClick={() => void saveLatestRenderCopy()}
                    className="flex items-center justify-center gap-1 rounded bg-ws-surface py-1 text-[11px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
                  >
                    <Save className="h-3 w-3" /> 另存图片…
                  </button>
                  <button
                    onClick={() => void openLatestRenderFolder()}
                    className="flex items-center justify-center gap-1 rounded bg-ws-surface py-1 text-[11px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
                  >
                    <FolderOpen className="h-3 w-3" /> 打开所在目录
                  </button>
                </div>
              )}
            </div>

            <button
              onClick={() => void exportBlenderHandoff()}
              className="flex w-full items-center justify-center gap-1.5 rounded bg-indigo-600 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
            >
              <Sparkles className="h-3.5 w-3.5" /> 导出 Blender AI 精修包
            </button>

            <button
              onClick={() => void exportCitations()}
              className="flex w-full items-center justify-center gap-1.5 rounded bg-ws-surface py-1.5 text-xs font-medium text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
            >
              <BookOpen className="h-3.5 w-3.5" /> 生成 citations.bib
            </button>
          </div>
        )}
      </div>
    </aside>
  )
}
