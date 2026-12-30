import { useEffect, useState } from 'react'
import { CheckCircle2, FolderOpen, FolderSearch, HardDrive, Trash2, X, XCircle } from 'lucide-react'
import { api } from '@/lib/api'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'
import type { EngineConfig, RunsStorageSummary } from '@/types'

function fmtBytes(b: number): string {
  if (b < 1024) return `${b} B`
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`
  if (b < 1024 * 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1)} MB`
  return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

function StatusPill({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
        ok ? 'bg-emerald-950 text-emerald-300 ring-1 ring-emerald-700/60' : 'bg-rose-950 text-rose-300 ring-1 ring-rose-700/60'
      }`}
    >
      {ok ? <CheckCircle2 className="h-3 w-3" /> : <XCircle className="h-3 w-3" />}
      {label}
    </span>
  )
}

export function SettingsModal() {
  const open = useWorkspaceStore((s) => s.settingsOpen)
  const setOpen = useWorkspaceStore((s) => s.setSettingsOpen)
  const config = useWorkspaceStore((s) => s.config)
  const probes = useWorkspaceStore((s) => s.probes)
  const saveConfig = useWorkspaceStore((s) => s.saveConfig)
  const setToast = useWorkspaceStore((s) => s.setToast)

  const [draft, setDraft] = useState<EngineConfig | null>(null)
  const [storage, setStorage] = useState<RunsStorageSummary | null>(null)
  const [cleanDays, setCleanDays] = useState(7)
  const [cubesOnly, setCubesOnly] = useState(true)
  const [cleaning, setCleaning] = useState(false)

  useEffect(() => {
    if (open && config) setDraft({ ...config })
    if (open) {
      api.getRunsStorageSummary().then(setStorage).catch(() => setStorage(null))
    }
  }, [open, config])

  const handleCleanup = async () => {
    setCleaning(true)
    try {
      const res = await api.cleanupRunsStorage({ older_than_days: cleanDays, clean_cubes_only: cubesOnly })
      setStorage(res.summary)
      setToast(`已清理 ${res.deleted_files} 个临时文件，释放 ${fmtBytes(res.freed_bytes)}`)
    } catch (e) {
      setToast(`清理失败：${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setCleaning(false)
    }
  }

  if (!open || !draft) return null

  const browseExe = async (field: keyof EngineConfig) => {
    const p = await window.wavestudio?.openFileDialog([{ name: 'Executable', extensions: ['exe'] }])
    if (p) setDraft((d) => (d ? { ...d, [field]: p } : d))
  }

  const browseDir = async (field: keyof EngineConfig) => {
    const p = await window.wavestudio?.openDirectoryDialog()
    if (p) setDraft((d) => (d ? { ...d, [field]: p } : d))
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-sm">
      <div className="w-[620px] max-w-[92vw] rounded-lg border border-ws-border bg-ws-panel shadow-2xl">
        <div className="flex items-center justify-between border-b border-ws-border px-4 py-3">
          <h2 className="text-sm font-semibold text-ws-text">BYOB 外部引擎路径设置与体检</h2>
          <button onClick={() => setOpen(false)} className="rounded p-1 text-ws-muted hover:bg-ws-hover hover:text-ws-text">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 p-4 text-xs">
          {probes && (!probes.multiwfn_ok || !probes.vmd_ok) && (
            <div className="rounded-md border border-amber-600/70 bg-amber-950/60 px-3 py-2 text-[11px] leading-relaxed text-amber-200">
              欢迎使用 WaveStudio！遵循 BYOB 版权零风险原则，本软件不内置外部量化引擎。请先指定本机的 <strong>Multiwfn.exe</strong> 与 <strong>vmd.exe</strong>（可选配 G16W 目录自动启用 formchk / cubegen 加速）。
            </div>
          )}
          {probes && (
            <div className="flex flex-wrap gap-1.5 rounded border border-ws-border bg-ws-bg p-2">
              <StatusPill ok={probes.multiwfn_ok} label={`Multiwfn (${probes.multiwfn_arch})`} />
              <StatusPill ok={probes.vmd_ok} label={`VMD ${probes.vmd_version ?? ''} (${probes.vmd_renderer})`} />
              <StatusPill ok={probes.formchk_ok} label={`formchk (${probes.formchk_arch})`} />
              <StatusPill ok={probes.cubegen_ok} label={`cubegen (${probes.cubegen_arch})`} />
            </div>
          )}

          {(
            [
              ['multiwfn_exe', 'Multiwfn.exe 路径', 'exe'],
              ['vmd_exe', 'vmd.exe 路径（推荐 VMD 2.0 / 1.9.4 Win64）', 'exe'],
              ['g16w_dir', 'Gaussian 工具目录（自动识别 formchk / cubegen）', 'dir'],
              ['tachyon_exe', '外部 tachyon.exe（仅老旧 VMD 1.9.3 可选）', 'exe']
            ] as const
          ).map(([field, label, mode]) => (
            <div key={field}>
              <label className="mb-1 block text-[11px] text-ws-muted">{label}</label>
              <div className="flex gap-1.5">
                <input
                  value={String(draft[field] ?? '')}
                  onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
                  className="flex-1 rounded border border-ws-border bg-ws-bg px-2.5 py-1.5 font-mono text-[11px] text-ws-text outline-none focus:border-ws-accent"
                />
                <button
                  onClick={() => void (mode === 'exe' ? browseExe(field) : browseDir(field))}
                  className="rounded bg-ws-surface px-2.5 text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
                >
                  <FolderSearch className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}

          <div>
            <label className="mb-1 block text-[11px] text-ws-muted">默认输出与缓存目录 (runs_dir)</label>
            <div className="flex gap-1.5">
              <input
                value={String(draft.runs_dir ?? '')}
                onChange={(e) => setDraft({ ...draft, runs_dir: e.target.value })}
                className="flex-1 rounded border border-ws-border bg-ws-bg px-2.5 py-1.5 font-mono text-[11px] text-ws-text outline-none focus:border-ws-accent"
              />
              <button
                onClick={() => void browseDir('runs_dir')}
                title="选择输出目录"
                className="rounded bg-ws-surface px-2.5 text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
              >
                <FolderSearch className="h-3.5 w-3.5" />
              </button>
              <button
                onClick={() => void window.wavestudio?.openPathInExplorer(String(draft.runs_dir ?? ''))}
                title="在资源管理器中打开"
                className="rounded bg-ws-surface px-2.5 text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
              >
                <FolderOpen className="h-3.5 w-3.5" />
              </button>
            </div>
            <p className="mt-1 text-[10px] text-ws-muted">
              建议选择空间充足的纯英文路径（例如 <span className="font-mono">E:\WaveStudio_Runs</span>），避免大分子 .cub 占用 C 盘。
            </p>
          </div>

          <div className="w-40">
            <label className="mb-1 block text-[11px] text-ws-muted">并行线程数 (nthreads)</label>
            <input
              type="number"
              min={1}
              max={64}
              value={draft.nthreads}
              onChange={(e) => setDraft({ ...draft, nthreads: Number(e.target.value) })}
              className="w-full rounded border border-ws-border bg-ws-bg px-2.5 py-1 font-mono text-ws-text"
            />
          </div>

          {/* C1: runs/ disk usage & safe cache cleanup */}
          <div className="space-y-2 rounded-md border border-ws-border bg-ws-bg/60 p-3">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-[11px] font-semibold text-ws-text">
                <HardDrive className="h-3.5 w-3.5 text-sky-400" /> 缓存与磁盘空间管理
              </span>
              {storage && (
                <span className="font-mono text-[10px] text-ws-muted">
                  总占用 <b className="text-ws-text">{fmtBytes(storage.total_bytes)}</b>（{storage.run_folders} 个任务）
                </span>
              )}
            </div>
            {storage && (
              <div className="flex items-center justify-between text-[10px] text-ws-muted">
                <span>可清理临时格点 (.cub/.tga/.dat): <b className="text-amber-300">{fmtBytes(storage.temp_grid_bytes)}</b>（{storage.temp_grid_files} 个）</span>
                <span>成品图/表格: <b className="text-emerald-300">{fmtBytes(storage.final_artifact_bytes)}</b></span>
              </div>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
              <div className="flex items-center gap-2 text-[10px]">
                <select
                  value={cleanDays}
                  onChange={(e) => setCleanDays(Number(e.target.value))}
                  className="rounded border border-ws-border bg-ws-panel px-1.5 py-1 text-ws-text"
                >
                  <option value={0}>全部（含今天）</option>
                  <option value={3}>3 天前</option>
                  <option value={7}>7 天前</option>
                  <option value={30}>30 天前</option>
                </select>
                <label className="flex cursor-pointer items-center gap-1 text-ws-text">
                  <input type="checkbox" checked={cubesOnly} onChange={(e) => setCubesOnly(e.target.checked)} />
                  仅删临时格点（保留成品图）
                </label>
              </div>
              <button
                type="button"
                disabled={cleaning}
                onClick={() => void handleCleanup()}
                className="flex items-center gap-1 rounded bg-rose-700/85 px-2.5 py-1 text-[10px] font-semibold text-white hover:bg-rose-600 disabled:opacity-50"
              >
                <Trash2 className="h-3 w-3" /> {cleaning ? '清理中…' : '清理临时缓存'}
              </button>
            </div>
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t border-ws-border px-4 py-3">
          <button
            onClick={() => setOpen(false)}
            className="rounded px-3 py-1.5 text-xs text-ws-muted hover:bg-ws-hover hover:text-ws-text"
          >
            取消
          </button>
          <button
            onClick={() => void saveConfig(draft)}
            className="rounded bg-ws-accent px-4 py-1.5 text-xs font-semibold text-white hover:bg-ws-accentHover"
          >
            保存并体检
          </button>
        </div>
      </div>
    </div>
  )
}
