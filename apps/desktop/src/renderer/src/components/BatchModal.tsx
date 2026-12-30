import { useState } from 'react'
import { FolderPlus, Layers, Play, Trash2, X } from 'lucide-react'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'

export function BatchModal() {
  const open = useWorkspaceStore((s) => s.batchOpen)
  const setOpen = useWorkspaceStore((s) => s.setBatchOpen)
  const submitBatch = useWorkspaceStore((s) => s.submitBatch)

  const [files, setFiles] = useState<string[]>([])
  const [workflowId, setWorkflowId] = useState<'module1_orbital' | 'module2_esp'>('module1_orbital')
  const [orbSelector, setOrbSelector] = useState('h')
  const [isovalue, setIsovalue] = useState(0.04)
  const [gridPreset, setGridPreset] = useState<'low' | 'medium' | 'high'>('medium')
  const [lockCamera, setLockCamera] = useState(true)
  const [autoRender, setAutoRender] = useState(true)
  const [outputDir, setOutputDir] = useState<string | null>(null)

  if (!open) return null

  const handleAddFiles = async () => {
    const picked = (await window.wavestudio?.openMultipleFilesDialog()) ?? []
    if (picked.length > 0) {
      setFiles((prev) => Array.from(new Set([...prev, ...picked])))
    }
  }

  const handlePickOutput = async () => {
    const dir = await window.wavestudio?.openDirectoryDialog()
    if (dir) setOutputDir(dir)
  }

  const handleStart = async () => {
    if (files.length === 0) return
    const params =
      workflowId === 'module1_orbital'
        ? { orbital_selector: orbSelector, isovalue, grid_quality: 2 }
        : { grid_preset: gridPreset }
    await submitBatch({
      inputFiles: files,
      workflowId,
      params,
      lockCamera,
      autoRender,
      outputDir
    })
    setOpen(false)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-sm">
      <div className="w-[620px] max-w-[92vw] rounded-lg border border-ws-border bg-ws-panel shadow-2xl">
        <div className="flex items-center justify-between border-b border-ws-border px-4 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-ws-text">
            <Layers className="h-4 w-4 text-ws-accent" /> 同系物批处理与统一模板出图
          </h2>
          <button onClick={() => setOpen(false)} className="rounded p-1 text-ws-muted hover:bg-ws-hover hover:text-ws-text">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 p-4 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-ws-muted">已选体系（{files.length}）</span>
            <button
              onClick={() => void handleAddFiles()}
              className="flex items-center gap-1 rounded bg-ws-surface px-2.5 py-1 text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
            >
              <FolderPlus className="h-3.5 w-3.5" /> 添加量化文件…
            </button>
          </div>

          <div className="max-h-40 overflow-y-auto rounded-md border border-ws-border bg-ws-bg p-2">
            {files.length === 0 ? (
              <p className="py-5 text-center text-ws-muted">请点击右上角添加多个 .chk / .fch / .fchk 文件</p>
            ) : (
              <ul className="space-y-1 font-mono text-[11px]">
                {files.map((f) => (
                  <li key={f} className="flex items-center justify-between rounded bg-ws-surface/70 px-2 py-1">
                    <span className="truncate pr-2 text-ws-text">{f}</span>
                    <button
                      onClick={() => setFiles((prev) => prev.filter((x) => x !== f))}
                      className="text-ws-muted hover:text-rose-400"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-[11px] text-ws-muted">批处理模块</label>
              <select
                value={workflowId}
                onChange={(e) => setWorkflowId(e.target.value as 'module1_orbital' | 'module2_esp')}
                className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1.5 text-ws-text outline-none"
              >
                <option value="module1_orbital">模块 1：分子轨道 (HOMO/LUMO)</option>
                <option value="module2_esp">模块 2：表面静电势 (ESP)</option>
              </select>
            </div>
            {workflowId === 'module1_orbital' ? (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-ws-muted">轨道</label>
                  <input
                    value={orbSelector}
                    onChange={(e) => setOrbSelector(e.target.value)}
                    className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1.5 font-mono text-ws-text"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-ws-muted">阈值</label>
                  <input
                    type="number"
                    step={0.005}
                    value={isovalue}
                    onChange={(e) => setIsovalue(Number(e.target.value))}
                    className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1.5 font-mono text-ws-text"
                  />
                </div>
              </div>
            ) : (
              <div>
                <label className="mb-1 block text-[11px] text-ws-muted">cubegen 格点精度</label>
                <select
                  value={gridPreset}
                  onChange={(e) => setGridPreset(e.target.value as 'low' | 'medium' | 'high')}
                  className="w-full rounded border border-ws-border bg-ws-bg px-2 py-1.5 text-ws-text"
                >
                  <option value="low">低 (50)</option>
                  <option value="medium">中 (80，推荐)</option>
                  <option value="high">高 (120)</option>
                </select>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-4 rounded border border-ws-border bg-ws-surface/40 px-3 py-2 text-[11px] text-ws-muted">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={lockCamera} onChange={(e) => setLockCamera(e.target.checked)} />
              锁定当前视角与缩放比例
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={autoRender} onChange={(e) => setAutoRender(e.target.checked)} />
              自动调用 VMD 光追并导出 citations.bib
            </label>
          </div>

          <div className="flex items-center gap-2">
            <span className="truncate font-mono text-[11px] text-ws-muted flex-1">
              输出目录：{outputDir || '默认隔离批处理目录'}
            </span>
            <button
              onClick={() => void handlePickOutput()}
              className="rounded bg-ws-surface px-2.5 py-1 text-[11px] text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
            >
              选择目录…
            </button>
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t border-ws-border px-4 py-3">
          <button onClick={() => setOpen(false)} className="rounded px-3 py-1.5 text-xs text-ws-muted hover:bg-ws-hover hover:text-ws-text">
            取消
          </button>
          <button
            disabled={files.length === 0}
            onClick={() => void handleStart()}
            className="flex items-center gap-1.5 rounded bg-ws-accent px-4 py-1.5 text-xs font-semibold text-white hover:bg-ws-accentHover disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" /> 开始批量队列
          </button>
        </div>
      </div>
    </div>
  )
}
