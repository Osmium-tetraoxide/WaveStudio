import {
  Activity,
  Box,
  Camera,
  Eye,
  EyeOff,
  Flame,
  Globe,
  Grid3x3,
  Layers,
  Link2,
  Orbit,
  Plus,
  RotateCcw,
  Ruler,
  Sparkles,
  Tag,
  Trash2,
  TrendingUp,
  Zap
} from 'lucide-react'
import { useState } from 'react'
import { getWorkflowAvailability } from '@/lib/workflowCompat'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'
import type { WorkflowId } from '@/types'

const WORKFLOW_CARDS: Array<{ id: WorkflowId; title: string; subtitle: string; icon: 'orb' | 'esp' | 'spec' | 'nci' | 'he' | 'bond' | 'grid' | 'cdft' | 'plane' | 'irc' }> = [
  { id: 'module1_orbital', title: '分子轨道', subtitle: 'HOMO / LUMO / 4 联组图', icon: 'orb' },
  { id: 'module2_esp', title: '表面静电势', subtitle: 'ESP 映射 + 极值点 / MPI', icon: 'esp' },
  { id: 'module3_igmh_nci', title: '弱相互作用', subtitle: 'NCI-RDG / IGMH + 散点', icon: 'nci' },
  { id: 'module4_hole_electron', title: '激发态分析', subtitle: '空穴-电子 · TDM · IFCT · 汇总表', icon: 'he' },
  { id: 'module5_qtaim_charges', title: '成键与原子电荷', subtitle: 'ADCH / Mayer / LBO / NAdO / AIM', icon: 'bond' },
  { id: 'module5_grid_diff', title: '空间格点与差分密度', subtitle: 'ELF / LOL / ∇²ρ / Δρ (5·13)', icon: 'grid' },
  { id: 'module5_plane2d', title: '2D 平面等高线图', subtitle: 'ELF / LOL / ∇²ρ / Δρ 切面 (4)', icon: 'plane' },
  { id: 'module5_cdft', title: '福井函数与双描述符', subtitle: 'CDFT 22→2 / OW-CDD 3D', icon: 'cdft' },
  { id: 'module6_uvvis', title: 'UV-Vis 光谱', subtitle: '电子吸收光谱 SVG/PDF', icon: 'spec' },
  { id: 'module6_ecd', title: 'ECD 圆二色谱', subtitle: '手性电子圆二色 SVG/PDF', icon: 'spec' },
  { id: 'module6_ir', title: 'IR 红外光谱', subtitle: '振动频率展宽 SVG/PDF', icon: 'spec' },
  { id: 'module6_tdos', title: 'DOS / PDOS / COHP', subtitle: '态密度 · d带中心 · Fermi · COHP', icon: 'spec' },
  { id: 'module7_reaction_profile', title: '反应路径 / IRC 能垒图', subtitle: 'IRC 拼接 · 阶梯平台 · 关键结构', icon: 'irc' }
]

export function LeftSidebar() {
  const activeFile = useWorkspaceStore((s) => s.activeFile)
  const selectedWorkflow = useWorkspaceStore((s) => s.selectedWorkflow)
  const setSelectedWorkflow = useWorkspaceStore((s) => s.setSelectedWorkflow)
  const scene = useWorkspaceStore((s) => s.scene)
  const camera = useWorkspaceStore((s) => s.camera)
  const setMoleculeStyle = useWorkspaceStore((s) => s.setMoleculeStyle)
  const showAllAtoms = useWorkspaceStore((s) => s.showAllAtoms)
  const setLabelAllAtoms = useWorkspaceStore((s) => s.setLabelAllAtoms)
  const setLabelFormat = useWorkspaceStore((s) => s.setLabelFormat)
  const setLabelHideHydrogen = useWorkspaceStore((s) => s.setLabelHideHydrogen)
  const clearAtomLabels = useWorkspaceStore((s) => s.clearAtomLabels)
  const clearValueLabels = useWorkspaceStore((s) => s.clearValueLabels)
  const atoms = useWorkspaceStore((s) => s.atoms)
  const measureMode = useWorkspaceStore((s) => s.measureMode)
  const setMeasureMode = useWorkspaceStore((s) => s.setMeasureMode)
  const removeMeasurement = useWorkspaceStore((s) => s.removeMeasurement)
  const clearMeasurements = useWorkspaceStore((s) => s.clearMeasurements)
  const updateLayer = useWorkspaceStore((s) => s.updateLayer)
  const addBookmark = useWorkspaceStore((s) => s.addBookmark)
  const restoreBookmark = useWorkspaceStore((s) => s.restoreBookmark)
  const deleteBookmark = useWorkspaceStore((s) => s.deleteBookmark)

  const [bmLabel, setBmLabel] = useState('')
  const [hoveredTip, setHoveredTip] = useState<{ reason: string; left: number; top: number } | null>(null)

  return (
    <aside className="flex h-full flex-col overflow-y-auto bg-ws-panel p-3 text-[13px]">
      {/* Workflow Cards */}
      <section className="mb-4">
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ws-muted">分析工作流</h3>
        <div className="space-y-1.5">
          {WORKFLOW_CARDS.map((card) => {
            const compat = getWorkflowAvailability(card.id, activeFile)
            const active = compat.enabled && selectedWorkflow === card.id
            if (!compat.enabled) {
              return (
                <div
                  key={card.id}
                  title={compat.reason ?? undefined}
                  onMouseEnter={(e) => {
                    const rect = e.currentTarget.getBoundingClientRect()
                    setHoveredTip({
                      reason: compat.reason ?? '当前文件格式不支持该模块',
                      left: rect.right + 10,
                      top: rect.top + rect.height * 0.5
                    })
                  }}
                  onMouseLeave={() => setHoveredTip(null)}
                  className="cursor-not-allowed"
                >
                  <button
                    type="button"
                    disabled
                    aria-disabled="true"
                    className="pointer-events-none flex w-full items-start gap-2.5 rounded-md border border-ws-border/40 bg-ws-bg/40 px-2.5 py-2 text-left text-ws-muted/50 opacity-55"
                  >
                    {card.icon === 'orb' && <Orbit className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'esp' && <Globe className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'nci' && <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'he' && <Flame className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'bond' && <Link2 className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'grid' && <Box className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'plane' && <Grid3x3 className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'cdft' && <Zap className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'spec' && <Activity className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    {card.icon === 'irc' && <TrendingUp className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />}
                    <div className="min-w-0">
                      <div className="font-medium text-slate-400">{card.title}</div>
                      <div className="truncate text-xs text-slate-500">{card.subtitle}</div>
                    </div>
                  </button>
                </div>
              )
            }
            return (
              <button
                key={card.id}
                type="button"
                onClick={() => setSelectedWorkflow(card.id)}
                className={`flex w-full items-start gap-2.5 rounded-md border px-2.5 py-2 text-left transition-colors ${
                  active
                    ? 'border-ws-accent bg-ws-accent/15 text-ws-text'
                    : 'border-ws-border bg-ws-surface/60 text-ws-muted hover:bg-ws-hover hover:text-ws-text'
                }`}
              >
                {card.icon === 'orb' && <Orbit className="mt-0.5 h-4 w-4 shrink-0 text-blue-400" />}
                {card.icon === 'esp' && <Globe className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />}
                {card.icon === 'nci' && <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-teal-400" />}
                {card.icon === 'he' && <Flame className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />}
                {card.icon === 'bond' && <Link2 className="mt-0.5 h-4 w-4 shrink-0 text-orange-400" />}
                {card.icon === 'grid' && <Box className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />}
                {card.icon === 'plane' && <Grid3x3 className="mt-0.5 h-4 w-4 shrink-0 text-lime-400" />}
                {card.icon === 'cdft' && <Zap className="mt-0.5 h-4 w-4 shrink-0 text-fuchsia-400" />}
                {card.icon === 'spec' && <Activity className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />}
                {card.icon === 'irc' && <TrendingUp className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />}
                <div className="min-w-0">
                  <div className="font-medium text-ws-text">{card.title}</div>
                  <div className="truncate text-xs text-ws-muted">{card.subtitle}</div>
                </div>
              </button>
            )
          })}
        </div>
      </section>

      {hoveredTip && (
        <div
          className="pointer-events-none fixed z-50 max-w-[260px] -translate-y-1/2 rounded-md border border-slate-600 bg-slate-900/95 px-2.5 py-2 text-[11px] leading-relaxed text-slate-100 shadow-xl backdrop-blur-sm"
          style={{ left: hoveredTip.left, top: hoveredTip.top }}
        >
          {hoveredTip.reason}
        </div>
      )}

      {/* Scene Outliner */}
      <section className="mb-4">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-ws-muted">
            <Layers className="h-3 w-3" /> 场景图层树
          </h3>
        </div>
        <div className="space-y-1.5 rounded-md border border-ws-border bg-ws-bg/60 p-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-ws-text">分子骨架</span>
            <select
              value={scene.molecule_style}
              onChange={(e) => setMoleculeStyle(e.target.value as typeof scene.molecule_style)}
              className="rounded border border-ws-border bg-ws-surface px-1.5 py-0.5 text-[11px] text-ws-text outline-none"
            >
              <option value="cpk">CPK 球棍</option>
              <option value="ball_and_stick">细球棍</option>
              <option value="licorice">Licorice</option>
              <option value="hidden">隐藏</option>
            </select>
          </div>

          {/* Atom Element Labels */}
          <div className="space-y-1.5 rounded border border-ws-border/70 bg-ws-surface/40 p-2">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1 text-[11px] font-medium text-ws-text">
                <Tag className="h-3 w-3 text-sky-400" /> 原子元素标注
              </span>
              <select
                value={scene.label_format}
                onChange={(e) => setLabelFormat(e.target.value as 'element' | 'element_index')}
                className="rounded border border-ws-border bg-ws-bg px-1 py-0.5 text-[10px] text-ws-text outline-none"
              >
                <option value="element">元素 (C)</option>
                <option value="element_index">元素+序号 (C1)</option>
              </select>
            </div>
            <div className="flex items-center justify-between gap-2 text-[11px] text-ws-muted">
              <label className="flex cursor-pointer items-center gap-1 hover:text-ws-text">
                <input
                  type="checkbox"
                  checked={scene.label_all_atoms}
                  onChange={(e) => setLabelAllAtoms(e.target.checked)}
                />
                标注全部原子
              </label>
              <label className="flex cursor-pointer items-center gap-1 hover:text-ws-text">
                <input
                  type="checkbox"
                  checked={scene.label_hide_hydrogen}
                  onChange={(e) => setLabelHideHydrogen(e.target.checked)}
                />
                忽略 H
              </label>
            </div>
            {!scene.label_all_atoms && scene.labeled_atom_indices.length > 0 && (
              <div className="flex items-center justify-between rounded bg-ws-bg/80 px-1.5 py-0.5 text-[10px]">
                <span className="text-sky-300">已单独标注 {scene.labeled_atom_indices.length} 个原子</span>
                <button
                  onClick={clearAtomLabels}
                  className="text-ws-accent hover:underline"
                >
                  清除
                </button>
              </div>
            )}
            <p className="text-[10px] text-ws-muted/80">提示：在 3D 视口中右键原子可单独标注</p>
          </div>

          {/* Geometry Measurements (Distance / Angle / Dihedral) */}
          <div className="space-y-1.5 rounded border border-ws-border/70 bg-ws-surface/40 p-2">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1 text-[11px] font-medium text-ws-text">
                <Ruler className="h-3 w-3 text-amber-400" /> 几何测量
              </span>
              {scene.measurements.length > 0 && (
                <button
                  onClick={clearMeasurements}
                  className="text-[10px] text-rose-400 hover:underline"
                >
                  清空
                </button>
              )}
            </div>
            <button
              onClick={() => setMeasureMode(!measureMode)}
              className={`w-full rounded py-1 text-[11px] font-medium transition-colors ${
                measureMode
                  ? 'bg-amber-600 text-white hover:bg-amber-500'
                  : 'bg-ws-bg text-ws-text ring-1 ring-ws-border hover:bg-ws-hover'
              }`}
            >
              {measureMode ? '退出测量模式（点击原子拾取）' : '开启测量模式 (键长/角/二面角)'}
            </button>
            {scene.measurements.length > 0 && (
              <ul className="space-y-1 pt-0.5 text-[10px] font-mono">
                {scene.measurements.map((m) => {
                  const atomNames = m.atom_indices
                    .map((idx) => {
                      const a = atoms.find((x) => x.index === idx)
                      return a ? `${a.element}${a.index + 1}` : `#${idx + 1}`
                    })
                    .join('–')
                  const kindName = m.kind === 'distance' ? '键长' : m.kind === 'angle' ? '键角' : '二面角'
                  return (
                    <li key={m.id} className="flex items-center justify-between rounded bg-ws-bg/80 px-1.5 py-0.5">
                      <span className="truncate text-amber-200">
                        {kindName} {atomNames}
                      </span>
                      <button
                        onClick={() => removeMeasurement(m.id)}
                        className="ml-1 text-ws-muted hover:text-rose-400"
                        title="删除此测量"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          {(Object.keys(scene.atom_value_labels).length > 0 || scene.bond_value_labels.length > 0) && (
            <div className="flex items-center justify-between rounded bg-sky-950/60 px-2 py-1 text-[10px] ring-1 ring-sky-800/60">
              <span className="text-sky-200">
                已标 {Object.keys(scene.atom_value_labels).length} 电荷 / {scene.bond_value_labels.length} 键级
              </span>
              <button onClick={clearValueLabels} className="text-rose-300 hover:underline">
                清除
              </button>
            </div>
          )}

          {scene.hidden_atom_indices.length > 0 && (
            <div className="flex items-center justify-between rounded bg-ws-surface px-2 py-1 text-[11px]">
              <span className="text-amber-300">已隐藏 {scene.hidden_atom_indices.length} 个原子</span>
              <button
                onClick={showAllAtoms}
                className="flex items-center gap-1 text-ws-accent hover:underline"
              >
                <RotateCcw className="h-3 w-3" /> 恢复
              </button>
            </div>
          )}

          {scene.layers.length === 0 ? (
            <p className="py-1 text-[11px] text-ws-muted">暂无等值面图层</p>
          ) : (
            scene.layers.map((layer) => (
              <div
                key={layer.id}
                className="flex items-center justify-between rounded bg-ws-surface px-2 py-1 text-[11px]"
              >
                <span className="truncate pr-2 text-ws-text">{layer.name}</span>
                <button
                  onClick={() => updateLayer(layer.id, { visible: !layer.visible })}
                  className="text-ws-muted hover:text-ws-text"
                  title={layer.visible ? '隐藏图层' : '显示图层'}
                >
                  {layer.visible ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5 opacity-50" />}
                </button>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Camera Bookmarks */}
      <section>
        <h3 className="mb-2 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-ws-muted">
          <Camera className="h-3 w-3" /> 相机视角书签
        </h3>
        <div className="mb-1.5 flex gap-1">
          <input
            value={bmLabel}
            onChange={(e) => setBmLabel(e.target.value)}
            placeholder="审稿视角_1"
            className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-2 py-1 text-[11px] text-ws-text outline-none focus:border-ws-accent"
          />
          <button
            onClick={() => {
              addBookmark(bmLabel || `视角_${camera.bookmarks.length + 1}`)
              setBmLabel('')
            }}
            className="rounded bg-ws-surface px-2 py-1 text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
            title="保存当前正交视角"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className="space-y-1">
          {camera.bookmarks.map((bm) => (
            <div
              key={bm.id}
              className="flex items-center justify-between rounded border border-ws-border bg-ws-surface/70 px-2 py-1"
            >
              <button
                onClick={() => restoreBookmark(bm)}
                className="flex-1 truncate text-left text-ws-text hover:text-ws-accent"
              >
                {bm.label}
              </button>
              <button
                onClick={() => deleteBookmark(bm.id)}
                className="ml-1 text-ws-muted hover:text-rose-400"
              >
                <Trash2 className="h-3 w-3" />
              </button>
            </div>
          ))}
        </div>
      </section>
    </aside>
  )
}
