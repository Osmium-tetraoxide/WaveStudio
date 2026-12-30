import { useEffect, useState } from 'react'
import { ArrowDown, ArrowUp, Download, LayoutGrid, Loader2, Plus, Trash2, X } from 'lucide-react'
import { api } from '@/lib/api'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'
import type { PanelComposeRequest, PanelComposeResult } from '@/types'

function basename(p: string): string {
  return p.split(/[\\/]/).pop() || p
}

export function PanelComposerModal() {
  const open = useWorkspaceStore((s) => s.panelComposerOpen)
  const setOpen = useWorkspaceStore((s) => s.setPanelComposerOpen)
  const items = useWorkspaceStore((s) => s.panelItems)
  const addPanelItem = useWorkspaceStore((s) => s.addPanelItem)
  const removePanelItem = useWorkspaceStore((s) => s.removePanelItem)
  const movePanelItem = useWorkspaceStore((s) => s.movePanelItem)
  const updatePanelItem = useWorkspaceStore((s) => s.updatePanelItem)
  const clearPanelItems = useWorkspaceStore((s) => s.clearPanelItems)
  const latestRenderPath = useWorkspaceStore((s) => s.latestRenderPath)
  const reactionProfileArtifacts = useWorkspaceStore((s) => s.reactionProfileArtifacts)
  const captureCurrentPlot2DToPanel = useWorkspaceStore((s) => s.captureCurrentPlot2DToPanel)
  const captureLatestRenderToPanel = useWorkspaceStore((s) => s.captureLatestRenderToPanel)
  const setToast = useWorkspaceStore((s) => s.setToast)

  const [layout, setLayout] = useState<PanelComposeRequest['layout']>('auto')
  const [preset, setPreset] = useState<PanelComposeRequest['journal_preset']>('acs_double')
  const [labelStyle, setLabelStyle] = useState<PanelComposeRequest['label_style']>('(a)')
  const [labelPos, setLabelPos] = useState<PanelComposeRequest['label_position']>('top_left_outside')
  const [dpi, setDpi] = useState<300 | 600>(300)
  const [paddingPx, setPaddingPx] = useState(28)
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<PanelComposeResult | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl)
    }
  }, [previewUrl])

  if (!open) return null

  const handleAddLocal = async () => {
    const p = await window.wavestudio?.openFileDialog([
      { name: 'Images', extensions: ['png', 'jpg', 'jpeg', 'tif', 'tiff', 'webp'] }
    ])
    if (p) addPanelItem({ path: p, caption: basename(p).replace(/\.[^.]+$/, '') })
  }

  const handleCompose = async () => {
    if (items.length === 0) {
      setToast('请先添加至少 1 张子图')
      return
    }
    setBusy(true)
    try {
      const res = await api.composePanels({
        items: items.map((it) => ({
          path: it.path,
          label: it.label || null,
          caption: it.caption || null
        })),
        layout,
        journal_preset: preset,
        label_style: labelStyle,
        label_position: labelPos,
        dpi,
        padding_px: paddingPx,
        background_color: '#FFFFFF',
        title: title.trim() || null
      })
      setResult(res)
      const blob = await api.fetchArtifactBlob(res.artifacts.png)
      if (previewUrl) URL.revokeObjectURL(previewUrl)
      setPreviewUrl(URL.createObjectURL(blob))
      setToast(`已生成 ${res.rows}×${res.cols} 论文拼版图`)
    } catch (e) {
      setToast(`拼版失败：${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setBusy(false)
    }
  }

  const handleExport = async (fmt: 'png' | 'pdf' | 'svg') => {
    if (!result) return
    try {
      const blob = await api.fetchArtifactBlob(result.artifacts[fmt])
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `wavestudio_panel.${fmt}`
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      setToast(`已导出拼版图 (${fmt.toUpperCase()})`)
    } catch (e) {
      setToast(`导出失败：${e instanceof Error ? e.message : String(e)}`)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="flex h-[82vh] w-[960px] max-w-[95vw] flex-col rounded-lg border border-ws-border bg-ws-panel shadow-2xl">
        <div className="flex items-center justify-between border-b border-ws-border px-4 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-ws-text">
            <LayoutGrid className="h-4 w-4 text-sky-400" />
            论文多子图一键拼版器 (a)(b)(c)(d)
          </h2>
          <button onClick={() => setOpen(false)} className="rounded p-1 text-ws-muted hover:bg-ws-hover hover:text-ws-text">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="grid min-h-0 flex-1 grid-cols-12 gap-4 overflow-hidden p-4 text-xs">
          {/* Left: Item queue */}
          <div className="col-span-5 flex min-h-0 flex-col space-y-2.5">
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={captureLatestRenderToPanel}
                disabled={!latestRenderPath}
                className="flex items-center gap-1 rounded bg-ws-surface px-2 py-1 text-[11px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover disabled:opacity-45"
              >
                <Plus className="h-3 w-3 text-indigo-400" /> 当前光追图
              </button>
              <button
                type="button"
                onClick={() => void captureCurrentPlot2DToPanel()}
                disabled={!reactionProfileArtifacts?.png}
                className="flex items-center gap-1 rounded bg-ws-surface px-2 py-1 text-[11px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover disabled:opacity-45"
              >
                <Plus className="h-3 w-3 text-sky-400" /> 当前反应路径图
              </button>
              <button
                type="button"
                onClick={() => void handleAddLocal()}
                className="flex items-center gap-1 rounded bg-ws-surface px-2 py-1 text-[11px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
              >
                <Plus className="h-3 w-3 text-emerald-400" /> 从本地选图
              </button>
            </div>

            <div className="flex items-center justify-between text-[11px] text-ws-muted">
              <span>已选子图 ({items.length}/12)</span>
              {items.length > 0 && (
                <button type="button" onClick={clearPanelItems} className="text-rose-400 hover:underline">
                  清空
                </button>
              )}
            </div>

            <div className="min-h-0 flex-1 space-y-2 overflow-y-auto rounded border border-ws-border bg-ws-bg/70 p-2">
              {items.length === 0 ? (
                <p className="py-8 text-center text-[11px] text-ws-muted">
                  暂无子图。点击上方按钮添加，或直接在 2D 视口 / 光追对比视图点击「+ 拼版」。
                </p>
              ) : (
                items.map((it, idx) => (
                  <div key={it.id} className="space-y-1.5 rounded border border-ws-border bg-ws-surface/70 p-2">
                    <div className="flex items-center gap-1.5">
                      <span className="w-7 shrink-0 font-mono text-[11px] font-bold text-sky-300">
                        {labelStyle === 'none' ? `${idx + 1}.` : labelStyle === '(a)' ? `(${String.fromCharCode(97 + idx)})` : labelStyle === '(A)' ? `(${String.fromCharCode(65 + idx)})` : labelStyle === 'A' ? String.fromCharCode(65 + idx) : String.fromCharCode(97 + idx)}
                      </span>
                      <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-ws-text" title={it.path}>
                        {basename(it.path)}
                      </span>
                      <button type="button" onClick={() => movePanelItem(it.id, -1)} disabled={idx === 0} className="text-ws-muted hover:text-ws-text disabled:opacity-30">
                        <ArrowUp className="h-3.5 w-3.5" />
                      </button>
                      <button type="button" onClick={() => movePanelItem(it.id, 1)} disabled={idx === items.length - 1} className="text-ws-muted hover:text-ws-text disabled:opacity-30">
                        <ArrowDown className="h-3.5 w-3.5" />
                      </button>
                      <button type="button" onClick={() => removePanelItem(it.id)} className="text-ws-muted hover:text-rose-400">
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <input
                      value={it.caption ?? ''}
                      onChange={(e) => updatePanelItem(it.id, { caption: e.target.value })}
                      placeholder="可选子图说明（例如 HOMO / ESP）"
                      className="w-full rounded border border-ws-border bg-ws-bg px-2 py-0.5 text-[10px] text-ws-text"
                    />
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Right: Options & live preview */}
          <div className="col-span-7 flex min-h-0 flex-col space-y-3">
            <div className="grid grid-cols-3 gap-2 rounded border border-ws-border bg-ws-bg/60 p-2.5 text-[11px]">
              <div>
                <label className="mb-0.5 block text-[10px] text-ws-muted">网格布局</label>
                <select value={layout} onChange={(e) => setLayout(e.target.value as PanelComposeRequest['layout'])} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text">
                  <option value="auto">自动适配</option>
                  <option value="1x2">1×2 (横排)</option>
                  <option value="2x1">2×1 (竖排)</option>
                  <option value="1x3">1×3</option>
                  <option value="3x1">3×1</option>
                  <option value="2x2">2×2</option>
                  <option value="2x3">2×3</option>
                  <option value="3x2">3×2</option>
                </select>
              </div>
              <div>
                <label className="mb-0.5 block text-[10px] text-ws-muted">期刊宽幅</label>
                <select value={preset} onChange={(e) => setPreset(e.target.value as PanelComposeRequest['journal_preset'])} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text">
                  <option value="acs_double">ACS 双栏 (17.5 cm)</option>
                  <option value="nature_double">Nature 双栏 (18.3 cm)</option>
                  <option value="rsc_double">RSC 双栏 (17.1 cm)</option>
                  <option value="acs_single">ACS 单栏 (8.3 cm)</option>
                </select>
              </div>
              <div>
                <label className="mb-0.5 block text-[10px] text-ws-muted">序号样式</label>
                <select value={labelStyle} onChange={(e) => setLabelStyle(e.target.value as PanelComposeRequest['label_style'])} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text">
                  <option value="(a)">(a) (b) (c)</option>
                  <option value="a">a b c</option>
                  <option value="A">A B C</option>
                  <option value="(A)">(A) (B) (C)</option>
                  <option value="none">不标注</option>
                </select>
              </div>
              <div>
                <label className="mb-0.5 block text-[10px] text-ws-muted">序号位置</label>
                <select value={labelPos} onChange={(e) => setLabelPos(e.target.value as PanelComposeRequest['label_position'])} className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text">
                  <option value="top_left_outside">左上外侧</option>
                  <option value="top_left_inside">左上内侧</option>
                </select>
              </div>
              <div>
                <label className="mb-0.5 block text-[10px] text-ws-muted">DPI / 间距</label>
                <div className="flex gap-1">
                  <select value={dpi} onChange={(e) => setDpi(Number(e.target.value) as 300 | 600)} className="w-1/2 rounded border border-ws-border bg-ws-bg px-1 py-1 text-[10px] text-ws-text">
                    <option value={300}>300</option>
                    <option value={600}>600</option>
                  </select>
                  <input type="number" min={0} max={120} value={paddingPx} onChange={(e) => setPaddingPx(Number(e.target.value) || 0)} className="w-1/2 rounded border border-ws-border bg-ws-bg px-1 py-1 font-mono text-[10px] text-ws-text" title="间距像素" />
                </div>
              </div>
              <div>
                <label className="mb-0.5 block text-[10px] text-ws-muted">总标题（可选）</label>
                <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Figure 1" className="w-full rounded border border-ws-border bg-ws-bg px-1.5 py-1 text-[10px] text-ws-text" />
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={busy || items.length === 0}
                onClick={() => void handleCompose()}
                className="flex flex-1 items-center justify-center gap-1.5 rounded bg-sky-600 py-1.5 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
              >
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <LayoutGrid className="h-3.5 w-3.5" />}
                生成论文拼版
              </button>
              {result && (
                <>
                  <button type="button" onClick={() => void handleExport('png')} className="flex items-center gap-1 rounded bg-slate-800 px-2.5 py-1.5 text-[11px] font-medium text-white hover:bg-slate-700">
                    <Download className="h-3 w-3" /> PNG
                  </button>
                  <button type="button" onClick={() => void handleExport('pdf')} className="flex items-center gap-1 rounded bg-slate-800 px-2.5 py-1.5 text-[11px] font-medium text-white hover:bg-slate-700">
                    <Download className="h-3 w-3" /> PDF
                  </button>
                  <button type="button" onClick={() => void handleExport('svg')} className="flex items-center gap-1 rounded bg-slate-800 px-2.5 py-1.5 text-[11px] font-medium text-white hover:bg-slate-700">
                    <Download className="h-3 w-3" /> SVG
                  </button>
                </>
              )}
            </div>

            <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto rounded border border-ws-border bg-white p-3">
              {previewUrl ? (
                <img src={previewUrl} alt="Composed Panel Preview" className="max-h-full max-w-full object-contain" />
              ) : (
                <span className="text-xs text-slate-400">生成后在此预览整版论文拼图</span>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
