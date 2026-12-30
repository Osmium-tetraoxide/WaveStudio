import { useState } from 'react'
import { AlertTriangle, ChevronDown, ChevronRight, Film, Loader2, Play, Plus, Trash2, Upload, X } from 'lucide-react'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'
import type { ReactionPathwayInput, ReactionPointInput, ReactionProfileRequest, ReactionStepInput } from '@/types'

const PATHWAY_PALETTE = ['#1D4ED8', '#DC2626', '#059669', '#7C3AED', '#D97706']

function basename(p?: string | null): string {
  if (!p) return ''
  return p.split(/[\\/]/).pop() || p
}

interface FileDropSlotProps {
  label: string
  required?: boolean
  value?: string | null
  placeholder?: string
  extensions?: string[]
  onChange: (filePath: string | null) => void
}

function FileDropSlot({
  label,
  required,
  value,
  placeholder = '拖入文件或点击选择',
  extensions = ['out', 'log', 'fch', 'fchk', 'xyz', 'pdb'],
  onChange
}: FileDropSlotProps) {
  const [dragging, setDragging] = useState(false)

  const handleBrowse = async () => {
    const p = await window.wavestudio?.openFileDialog([{ name: 'Quantum Files', extensions }])
    if (p) onChange(p)
  }

  return (
    <div
      onDragEnter={(e) => { e.preventDefault(); e.stopPropagation(); setDragging(true) }}
      onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); setDragging(true) }}
      onDragLeave={(e) => { e.preventDefault(); e.stopPropagation(); setDragging(false) }}
      onDrop={(e) => {
        e.preventDefault()
        e.stopPropagation()
        setDragging(false)
        const file = e.dataTransfer?.files?.[0]
        if (!file) return
        const realPath = window.wavestudio?.getPathForFile(file) || ''
        if (realPath) onChange(realPath)
      }}
      className={`flex items-center gap-1.5 rounded border px-2 py-1.5 text-[11px] transition-colors ${
        dragging
          ? 'border-sky-400 bg-sky-900/40'
          : value
            ? 'border-emerald-700/60 bg-emerald-950/25'
            : required
              ? 'border-amber-700/50 bg-ws-bg/80'
              : 'border-ws-border bg-ws-bg/60'
      }`}
    >
      <span className="shrink-0 font-semibold text-ws-text">
        {label}
        {required && <span className="ml-0.5 text-rose-400">*</span>}
      </span>
      <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-ws-muted" title={value || undefined}>
        {value ? basename(value) : placeholder}
      </span>
      <button
        type="button"
        onClick={() => void handleBrowse()}
        className="shrink-0 rounded bg-ws-surface px-1.5 py-0.5 text-[10px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
        title="浏览文件"
      >
        <Upload className="h-3 w-3" />
      </button>
      {value && (
        <button type="button" onClick={() => onChange(null)} className="shrink-0 text-ws-muted hover:text-rose-400" title="清除">
          <X className="h-3 w-3" />
        </button>
      )}
    </div>
  )
}

function makeDefaultStep(kind: 'irc' | 'plateau', index: number, prevProduct?: ReactionPointInput): ReactionStepInput {
  const rLabel = prevProduct?.label || (index === 0 ? 'R' : `IM${index}`)
  const pLabel = index === 0 ? 'P' : `IM${index + 1}`
  return {
    kind,
    reactant: prevProduct ? { ...prevProduct } : { file_path: null, label: rLabel, manual_energy: null },
    ts: { file_path: null, label: `TS${index + 1}`, manual_energy: null },
    product: { file_path: null, label: pLabel, manual_energy: null },
    irc_file: null,
    irc_reverse_file: null,
    stitch_with_prev: index > 0,
    energy_offset: 0
  }
}

function PointRotEditor({
  pt,
  onPatch
}: {
  pt: ReactionPointInput | null | undefined
  onPatch: (patch: Partial<ReactionPointInput>) => void
}) {
  const [expanded, setExpanded] = useState(false)
  const hasCustom = pt?.rot_x != null || pt?.rot_y != null || pt?.rot_z != null
  return (
    <div className="pl-[60px]">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex items-center gap-0.5 text-[9.5px] text-ws-muted hover:text-sky-300"
      >
        {expanded ? <ChevronDown className="h-2.5 w-2.5" /> : <ChevronRight className="h-2.5 w-2.5" />}
        逐点视角微调{hasCustom ? ' (已自定义)' : ''}
      </button>
      {expanded && (
        <div className="mt-1 grid grid-cols-3 gap-1 rounded bg-ws-surface/50 p-1 text-[9.5px]">
          {(['rot_x', 'rot_y', 'rot_z'] as const).map((k) => (
            <label key={k} className="flex items-center gap-0.5">
              <span className="font-mono text-ws-muted">{k.slice(-1).toUpperCase()}</span>
              <input
                type="number"
                min={-180}
                max={180}
                step={15}
                placeholder="全局"
                value={pt?.[k] ?? ''}
                onChange={(e) => onPatch({ [k]: e.target.value === '' ? null : Number(e.target.value) })}
                className="w-full rounded border border-ws-border bg-ws-bg px-1 py-0.5 font-mono text-[9.5px] text-ws-text"
              />
            </label>
          ))}
        </div>
      )}
    </div>
  )
}

export function ReactionProfilePanel() {
  const runReactionProfile = useWorkspaceStore((s) => s.runReactionProfile)
  const busy = useWorkspaceStore((s) => s.reactionProfileBusy)
  const warnings = useWorkspaceStore((s) => s.reactionProfileWarnings)
  const probes = useWorkspaceStore((s) => s.probes)
  const cfg = useWorkspaceStore((s) => s.reactionProfileConfig)
  const setCfg = useWorkspaceStore((s) => s.setReactionProfileConfig)
  const loadIrcTrajectoryTo3D = useWorkspaceStore((s) => s.loadIrcTrajectoryTo3D)

  const pathways: ReactionPathwayInput[] =
    cfg.pathways && cfg.pathways.length > 0
      ? cfg.pathways
      : [{ name: 'Path A', color: cfg.line_color || '#1D4ED8', line_style: 'solid', steps: cfg.steps || [makeDefaultStep('irc', 0)] }]

  const [activePwIdx, setActivePwIdx] = useState(0)
  const safePwIdx = Math.min(activePwIdx, pathways.length - 1)
  const curPw = pathways[safePwIdx]
  const steps = curPw.steps

  const patchCfg = (patch: Partial<ReactionProfileRequest>) => {
    setCfg({ ...cfg, pathways, steps: [], ...patch })
  }

  const updatePathway = (pi: number, patch: Partial<ReactionPathwayInput>) => {
    const next = pathways.map((pw, i) => (i === pi ? { ...pw, ...patch } : pw))
    setCfg({ ...cfg, pathways: next, steps: [] })
  }

  const addPathway = () => {
    const idx = pathways.length
    const baseR = pathways[0]?.steps[0]?.reactant
    const newPw: ReactionPathwayInput = {
      name: `Path ${String.fromCharCode(65 + idx)}`,
      color: PATHWAY_PALETTE[idx % PATHWAY_PALETTE.length],
      line_style: idx % 2 === 1 ? 'dashed' : 'solid',
      steps: [
        {
          kind: 'plateau',
          reactant: baseR ? { ...baseR } : { file_path: null, label: 'R', manual_energy: 0 },
          ts: { file_path: null, label: `TS_${String.fromCharCode(65 + idx)}`, manual_energy: null },
          product: { file_path: null, label: `P_${String.fromCharCode(65 + idx)}`, manual_energy: null },
          irc_file: null,
          irc_reverse_file: null,
          stitch_with_prev: false,
          energy_offset: 0
        }
      ]
    }
    setCfg({ ...cfg, pathways: [...pathways, newPw], steps: [] })
    setActivePwIdx(idx)
  }

  const removePathway = (pi: number) => {
    if (pathways.length <= 1) return
    const next = pathways.filter((_, i) => i !== pi)
    setCfg({ ...cfg, pathways: next, steps: [] })
    setActivePwIdx(Math.max(0, pi - 1))
  }

  const updateStep = (si: number, patch: Partial<ReactionStepInput>) => {
    const nextSteps = steps.map((s, i) => (i === si ? { ...s, ...patch } : s))
    updatePathway(safePwIdx, { steps: nextSteps })
  }

  const updatePoint = (si: number, role: 'reactant' | 'ts' | 'product', patch: Partial<ReactionPointInput>) => {
    const nextSteps = steps.map((s, i) => {
      if (i !== si) return s
      const cur = s[role] ?? { file_path: null, label: role === 'ts' ? `TS${i + 1}` : role.toUpperCase(), manual_energy: null }
      return { ...s, [role]: { ...cur, ...patch } }
    })
    updatePathway(safePwIdx, { steps: nextSteps })
  }

  const appendStep = (kind: 'irc' | 'plateau') => {
    const last = steps[steps.length - 1]
    updatePathway(safePwIdx, { steps: [...steps, makeDefaultStep(kind, steps.length, last?.product)] })
  }

  const removeStep = (si: number) => {
    if (steps.length <= 1) return
    updatePathway(safePwIdx, { steps: steps.filter((_, i) => i !== si) })
  }

  const validationError = (() => {
    for (let pi = 0; pi < pathways.length; pi++) {
      const pw = pathways[pi]
      for (let i = 0; i < pw.steps.length; i++) {
        const st = pw.steps[i]
        if (st.kind === 'irc') {
          if (!st.reactant.file_path || !st.irc_file || !st.product.file_path) {
            return `${pw.name} 步骤 ${i + 1}（IRC 模式）必须同时提供 R、IRC 和 P 三个文件`
          }
        } else {
          const hasR = Boolean(st.reactant.file_path) || st.reactant.manual_energy != null || (i > 0 && st.stitch_with_prev)
          const hasP = Boolean(st.product.file_path) || st.product.manual_energy != null
          if (!hasR || !hasP) {
            return `${pw.name} 步骤 ${i + 1}（阶梯平台）至少需要 R 和 P 的文件或手动能量值`
          }
        }
      }
    }
    return null
  })()

  const handleRender = () => {
    if (validationError) return
    const cleanedPathways: ReactionPathwayInput[] = pathways.map((pw) => ({
      ...pw,
      steps: pw.steps.map((st) => {
        const tsHas = Boolean(st.ts?.file_path) || st.ts?.manual_energy != null
        return { ...st, ts: tsHas ? st.ts : null }
      })
    }))
    void runReactionProfile({
      ...cfg,
      steps: [],
      pathways: cleanedPathways
    })
  }

  const structureRenderer = cfg.structure_renderer || 'python_fast'
  const rotX = cfg.structure_rot_x ?? 0
  const rotY = cfg.structure_rot_y ?? 0
  const rotZ = cfg.structure_rot_z ?? 0

  return (
    <div className="space-y-3">
      <p className="text-[10px] leading-relaxed text-ws-muted">
        支持 <b>IRC 连续曲线</b>、<b>阶梯能级平台</b>、<b>多路径同图对比</b>（自动写入 <span className="font-mono">.mwproj</span>），可切换 Python 快速预览或 VMD 光追终稿并自动标注 TS 活性键长。
      </p>

      {/* A2: Pathway Tabs Bar */}
      <div className="space-y-1.5 rounded-md border border-ws-border bg-ws-bg/60 p-2">
        <div className="flex flex-wrap items-center gap-1">
          {pathways.map((pw, pi) => (
            <button
              key={pi}
              type="button"
              onClick={() => setActivePwIdx(pi)}
              className={`flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-medium transition-colors ${
                pi === safePwIdx ? 'bg-ws-accent text-white' : 'bg-ws-surface text-ws-muted hover:text-ws-text'
              }`}
            >
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: pw.color }} />
              {pw.name}
            </button>
          ))}
          <button
            type="button"
            onClick={addPathway}
            className="flex items-center gap-0.5 rounded bg-ws-surface px-1.5 py-0.5 text-[10px] text-sky-300 ring-1 ring-sky-700/50 hover:bg-ws-hover"
          >
            <Plus className="h-2.5 w-2.5" /> 新增对比路径
          </button>
        </div>

        <div className="flex items-center gap-1.5 text-[10px]">
          <input
            value={curPw.name}
            onChange={(e) => updatePathway(safePwIdx, { name: e.target.value })}
            placeholder="路径名称"
            className="min-w-0 flex-1 rounded border border-ws-border bg-ws-bg px-1.5 py-0.5 text-[10px] text-ws-text"
          />
          <input
            type="color"
            value={curPw.color}
            onChange={(e) => updatePathway(safePwIdx, { color: e.target.value })}
            className="h-5 w-7 cursor-pointer rounded border border-ws-border bg-transparent p-0"
            title="路径颜色"
          />
          <select
            value={curPw.line_style}
            onChange={(e) => updatePathway(safePwIdx, { line_style: e.target.value as ReactionPathwayInput['line_style'] })}
            className="rounded border border-ws-border bg-ws-bg px-1 py-0.5 text-[10px] text-ws-text"
          >
            <option value="solid">实线</option>
            <option value="dashed">虚线</option>
            <option value="dashdot">点划线</option>
          </select>
          {pathways.length > 1 && (
            <button
              type="button"
              onClick={() => removePathway(safePwIdx)}
              className="rounded p-0.5 text-ws-muted hover:text-rose-400"
              title="删除此路径"
            >
              <Trash2 className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>

      {/* Step Cards */}
      <div className="space-y-2.5">
        {steps.map((st, idx) => (
          <div key={idx} className="space-y-2 rounded-md border border-ws-border bg-ws-bg/70 p-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold text-sky-300">{curPw.name} · 步骤 {idx + 1}</span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => updateStep(idx, { kind: 'irc' })}
                  className={`rounded px-1.5 py-0.5 text-[10px] ${
                    st.kind === 'irc' ? 'bg-sky-600 text-white' : 'bg-ws-surface text-ws-muted hover:text-ws-text'
                  }`}
                >
                  IRC 连续
                </button>
                <button
                  type="button"
                  onClick={() => updateStep(idx, { kind: 'plateau' })}
                  className={`rounded px-1.5 py-0.5 text-[10px] ${
                    st.kind === 'plateau' ? 'bg-indigo-600 text-white' : 'bg-ws-surface text-ws-muted hover:text-ws-text'
                  }`}
                >
                  阶梯平台
                </button>
                {steps.length > 1 && (
                  <button type="button" onClick={() => removeStep(idx)} className="ml-1 text-ws-muted hover:text-rose-400" title="删除此步骤">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>

            {idx > 0 && (
              <div className="flex items-center justify-between gap-2 rounded bg-ws-surface/60 px-2 py-1 text-[10px]">
                <label className="flex cursor-pointer items-center gap-1 text-ws-text">
                  <input type="checkbox" checked={st.stitch_with_prev} onChange={(e) => updateStep(idx, { stitch_with_prev: e.target.checked })} />
                  与上一步产物无缝拼接
                </label>
                <div className="flex items-center gap-1">
                  <span className="text-ws-muted">偏移</span>
                  <input
                    type="number"
                    step={0.5}
                    value={st.energy_offset}
                    onChange={(e) => updateStep(idx, { energy_offset: Number(e.target.value) || 0 })}
                    className="w-14 rounded border border-ws-border bg-ws-bg px-1 py-0.5 font-mono text-[10px] text-ws-text"
                  />
                </div>
              </div>
            )}

            {/* Reactant */}
            <div className="space-y-1">
              <div className="flex items-center gap-1">
                <input
                  value={st.reactant.label}
                  onChange={(e) => updatePoint(idx, 'reactant', { label: e.target.value })}
                  placeholder="R"
                  className="w-14 rounded border border-ws-border bg-ws-surface px-1.5 py-0.5 text-[10px] text-ws-text"
                />
                <div className="min-w-0 flex-1">
                  <FileDropSlot label="R" required={st.kind === 'irc'} value={st.reactant.file_path} onChange={(fp) => updatePoint(idx, 'reactant', { file_path: fp })} />
                </div>
              </div>
              {st.kind === 'plateau' && (
                <div className="flex items-center gap-1 pl-[60px]">
                  <span className="text-[10px] text-ws-muted">手动能量 ({cfg.unit}):</span>
                  <input
                    type="number"
                    step={0.1}
                    value={st.reactant.manual_energy ?? ''}
                    placeholder="可选"
                    onChange={(e) => updatePoint(idx, 'reactant', { manual_energy: e.target.value === '' ? null : Number(e.target.value) })}
                    className="w-20 rounded border border-ws-border bg-ws-bg px-1.5 py-0.5 font-mono text-[10px] text-ws-text"
                  />
                </div>
              )}
              <PointRotEditor pt={st.reactant} onPatch={(p) => updatePoint(idx, 'reactant', p)} />
            </div>

            {/* IRC File (IRC mode only) */}
            {st.kind === 'irc' && (
              <div className="space-y-1">
                <FileDropSlot label="IRC" required value={st.irc_file} placeholder="拖入 Gaussian IRC .out/.log" extensions={['out', 'log']} onChange={(fp) => updateStep(idx, { irc_file: fp })} />
                <FileDropSlot label="反向" value={st.irc_reverse_file} placeholder="可选：拆分反向 IRC .out/.log" extensions={['out', 'log']} onChange={(fp) => updateStep(idx, { irc_reverse_file: fp })} />
                {st.irc_file && (
                  <button
                    type="button"
                    onClick={() =>
                      void loadIrcTrajectoryTo3D({
                        irc_file: st.irc_file!,
                        irc_reverse_file: st.irc_reverse_file,
                        reactant_file: st.reactant.file_path,
                        product_file: st.product.file_path
                      })
                    }
                    className="flex w-full items-center justify-center gap-1.5 rounded bg-sky-900/50 py-1 text-[10px] font-medium text-sky-200 ring-1 ring-sky-600/50 hover:bg-sky-800/60"
                  >
                    <Film className="h-3 w-3" /> 3D 视口播放 IRC 轨迹
                  </button>
                )}
              </div>
            )}

            {/* TS (optional) */}
            <div className="space-y-1">
              <div className="flex items-center gap-1">
                <input
                  value={st.ts?.label ?? ''}
                  onChange={(e) => updatePoint(idx, 'ts', { label: e.target.value })}
                  placeholder={`TS${idx + 1}`}
                  className="w-14 rounded border border-ws-border bg-ws-surface px-1.5 py-0.5 text-[10px] text-ws-text"
                />
                <div className="min-w-0 flex-1">
                  <FileDropSlot label="TS" value={st.ts?.file_path} placeholder="可选（Freq/TS 结构与能量）" onChange={(fp) => updatePoint(idx, 'ts', { file_path: fp })} />
                </div>
              </div>
              {st.kind === 'plateau' && (
                <div className="flex items-center gap-1 pl-[60px]">
                  <span className="text-[10px] text-ws-muted">手动能量 ({cfg.unit}):</span>
                  <input
                    type="number"
                    step={0.1}
                    value={st.ts?.manual_energy ?? ''}
                    placeholder="留空=无能垒"
                    onChange={(e) => updatePoint(idx, 'ts', { manual_energy: e.target.value === '' ? null : Number(e.target.value) })}
                    className="w-24 rounded border border-ws-border bg-ws-bg px-1.5 py-0.5 font-mono text-[10px] text-ws-text"
                  />
                </div>
              )}
              <PointRotEditor pt={st.ts} onPatch={(p) => updatePoint(idx, 'ts', p)} />
            </div>

            {/* Product */}
            <div className="space-y-1">
              <div className="flex items-center gap-1">
                <input
                  value={st.product.label}
                  onChange={(e) => updatePoint(idx, 'product', { label: e.target.value })}
                  placeholder="P"
                  className="w-14 rounded border border-ws-border bg-ws-surface px-1.5 py-0.5 text-[10px] text-ws-text"
                />
                <div className="min-w-0 flex-1">
                  <FileDropSlot label="P" required={st.kind === 'irc'} value={st.product.file_path} onChange={(fp) => updatePoint(idx, 'product', { file_path: fp })} />
                </div>
              </div>
              {st.kind === 'plateau' && (
                <div className="flex items-center gap-1 pl-[60px]">
                  <span className="text-[10px] text-ws-muted">手动能量 ({cfg.unit}):</span>
                  <input
                    type="number"
                    step={0.1}
                    value={st.product.manual_energy ?? ''}
                    placeholder="可选"
                    onChange={(e) => updatePoint(idx, 'product', { manual_energy: e.target.value === '' ? null : Number(e.target.value) })}
                    className="w-20 rounded border border-ws-border bg-ws-bg px-1.5 py-0.5 font-mono text-[10px] text-ws-text"
                  />
                </div>
              )}
              <PointRotEditor pt={st.product} onPatch={(p) => updatePoint(idx, 'product', p)} />
            </div>
          </div>
        ))}
      </div>

      {/* Stitch Buttons */}
      <div className="grid grid-cols-2 gap-1.5">
        <button
          type="button"
          onClick={() => appendStep('irc')}
          className="flex items-center justify-center gap-1 rounded bg-ws-surface py-1.5 text-[10px] font-medium text-sky-300 ring-1 ring-sky-700/50 hover:bg-ws-hover"
        >
          <Plus className="h-3 w-3" /> 拼接下一步 (IRC)
        </button>
        <button
          type="button"
          onClick={() => appendStep('plateau')}
          className="flex items-center justify-center gap-1 rounded bg-ws-surface py-1.5 text-[10px] font-medium text-indigo-300 ring-1 ring-indigo-700/50 hover:bg-ws-hover"
        >
          <Plus className="h-3 w-3" /> 拼接下一步 (阶梯)
        </button>
      </div>

      {/* Global Plot Options */}
      <div className="grid grid-cols-2 gap-2 rounded-md border border-ws-border bg-ws-bg/50 p-2 text-[11px]">
        <div>
          <label className="mb-0.5 block text-[10px] text-ws-muted">能量类型</label>
          <select value={cfg.energy_type} onChange={(e) => patchCfg({ energy_type: e.target.value as ReactionProfileRequest['energy_type'] })} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text">
            <option value="scf">SCF 电子能 (ΔE)</option>
            <option value="g">吉布斯自由能 (ΔG)</option>
            <option value="zpe">零点校正能 (ΔE_ZPE)</option>
            <option value="h">焓 (ΔH)</option>
          </select>
        </div>
        <div>
          <label className="mb-0.5 block text-[10px] text-ws-muted">单位</label>
          <select value={cfg.unit} onChange={(e) => patchCfg({ unit: e.target.value as ReactionProfileRequest['unit'] })} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text">
            <option value="kcal/mol">kcal/mol</option>
            <option value="eV">eV (电化学常用)</option>
          </select>
        </div>
        <div>
          <label className="mb-0.5 block text-[10px] text-ws-muted">结构排布</label>
          <select value={cfg.structure_layout} onChange={(e) => patchCfg({ structure_layout: e.target.value as ReactionProfileRequest['structure_layout'] })} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text">
            <option value="strip_top">顶部画廊 (防重叠)</option>
            <option value="inline">曲线旁内嵌</option>
          </select>
        </div>
        <div>
          <label className="mb-0.5 block text-[10px] text-ws-muted">期刊预设</label>
          <select value={cfg.journal_preset} onChange={(e) => patchCfg({ journal_preset: e.target.value as ReactionProfileRequest['journal_preset'] })} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text">
            <option value="acs_double">ACS 双栏</option>
            <option value="acs_single">ACS 单栏</option>
            <option value="nature_double">Nature 双栏</option>
            <option value="rsc_double">RSC 双栏</option>
          </select>
        </div>
        <div className="col-span-2">
          <input value={cfg.title ?? ''} onChange={(e) => patchCfg({ title: e.target.value || null })} placeholder="可选图题（例如：SN2 Reaction Profile）" className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1 text-[10px] text-ws-text" />
        </div>
        <label className="flex cursor-pointer items-center gap-1 text-[10px] text-ws-text">
          <input type="checkbox" checked={cfg.show_structures} onChange={(e) => patchCfg({ show_structures: e.target.checked })} />
          嵌入 3D 结构图
        </label>
        <label className="flex cursor-pointer items-center gap-1 text-[10px] text-ws-text">
          <input type="checkbox" checked={cfg.show_barriers} onChange={(e) => patchCfg({ show_barriers: e.target.checked })} />
          标注能垒箭头
        </label>
        {cfg.show_structures && (
          <label className="col-span-2 flex cursor-pointer items-center gap-1 text-[10px] text-rose-200">
            <input type="checkbox" checked={cfg.show_ts_bond_lengths ?? true} onChange={(e) => patchCfg({ show_ts_bond_lengths: e.target.checked })} />
            标注 TS 活性键长 (Å)
          </label>
        )}
        {cfg.show_structures && (
          <div className="col-span-2 space-y-2 rounded border border-ws-border/70 bg-ws-surface/40 p-2">
            <div className="flex items-center justify-between text-[10px]">
              <span className="font-semibold text-ws-text">结构渲染引擎</span>
              <div className="flex gap-1">
                <button
                  type="button"
                  onClick={() => patchCfg({ structure_renderer: 'python_fast' })}
                  className={`rounded px-1.5 py-0.5 ${
                    structureRenderer === 'python_fast' ? 'bg-ws-accent text-white' : 'bg-ws-bg text-ws-muted hover:text-ws-text'
                  }`}
                >
                  快速预览 (Python)
                </button>
                <button
                  type="button"
                  onClick={() => patchCfg({ structure_renderer: 'vmd_raytrace' })}
                  className={`rounded px-1.5 py-0.5 ${
                    structureRenderer === 'vmd_raytrace' ? 'bg-indigo-600 text-white' : 'bg-ws-bg text-ws-muted hover:text-ws-text'
                  }`}
                >
                  VMD 光追 (终稿)
                </button>
              </div>
            </div>
            {structureRenderer === 'vmd_raytrace' && !probes?.vmd_ok && (
              <div className="text-[10px] text-amber-300">未检测到 VMD，渲染时将自动回退为 Python</div>
            )}
            <div className="space-y-1">
              <div className="flex items-center justify-between text-[10px]">
                <span className="text-ws-muted">全局视角旋转 (°)</span>
                <button
                  type="button"
                  onClick={() => patchCfg({ structure_rot_x: 0, structure_rot_y: 0, structure_rot_z: 0 })}
                  className="text-sky-400 hover:underline"
                >
                  重置
                </button>
              </div>
              {(
                [
                  ['X', rotX, 'structure_rot_x'],
                  ['Y', rotY, 'structure_rot_y'],
                  ['Z', rotZ, 'structure_rot_z']
                ] as const
              ).map(([axis, val, key]) => (
                <div key={axis} className="flex items-center gap-1.5 text-[10px]">
                  <span className="w-3 font-mono text-ws-muted">{axis}</span>
                  <input
                    type="range"
                    min={-180}
                    max={180}
                    step={15}
                    value={val}
                    onChange={(e) => patchCfg({ [key]: Number(e.target.value) })}
                    className="h-1 flex-1 accent-sky-500"
                  />
                  <span className="w-9 text-right font-mono text-ws-text">{val}°</span>
                </div>
              ))}
            </div>
          </div>
        )}
        <div className="col-span-2 flex items-center justify-between text-[10px]">
          <span className="text-ws-muted">PNG 分辨率</span>
          <div className="flex gap-1">
            {([300, 600] as const).map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => patchCfg({ dpi: d })}
                className={`rounded px-2 py-0.5 font-mono ${cfg.dpi === d ? 'bg-ws-accent text-white' : 'bg-ws-surface text-ws-muted'}`}
              >
                {d} DPI
              </button>
            ))}
          </div>
        </div>
      </div>

      {validationError && (
        <div className="rounded border border-amber-700/60 bg-amber-950/50 px-2 py-1.5 text-[10px] text-amber-200">
          {validationError}
        </div>
      )}

      <button
        type="button"
        onClick={handleRender}
        disabled={busy || Boolean(validationError)}
        className="flex w-full items-center justify-center gap-1.5 rounded bg-sky-600 py-1.5 text-xs font-semibold text-white hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-55"
      >
        {busy ? (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> 正在生成反应路径图…
          </>
        ) : (
          <>
            <Play className="h-3.5 w-3.5" /> 绘制反应路径 / IRC 能垒图
          </>
        )}
      </button>

      {warnings.length > 0 && (
        <div className="space-y-1 rounded border border-amber-600/60 bg-amber-950/40 p-2 text-[10px] text-amber-200">
          <div className="flex items-center gap-1 font-semibold">
            <AlertTriangle className="h-3 w-3 text-amber-400" /> 校验与回退提示
          </div>
          {warnings.map((w, i) => (
            <p key={i} className="leading-relaxed">
              • {w}
            </p>
          ))}
        </div>
      )}
    </div>
  )
}
