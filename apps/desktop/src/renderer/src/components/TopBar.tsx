import {
  Box,
  Cpu,
  FilePlus2,
  FolderOpen,
  History,
  Layers,
  LayoutGrid,
  Maximize2,
  Redo2,
  Save,
  Settings,
  Sparkles,
  Undo2,
  Upload
} from 'lucide-react'
import { useState } from 'react'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'

export function TopBar() {
  const [recentOpen, setRecentOpen] = useState(false)

  const summary = useWorkspaceStore((s) => s.moleculeSummary)
  const activeFile = useWorkspaceStore((s) => s.activeFile)
  const viewMode = useWorkspaceStore((s) => s.viewMode)
  const connected = useWorkspaceStore((s) => s.connected)
  const background = useWorkspaceStore((s) => s.background)
  const historyPast = useWorkspaceStore((s) => s.historyPast)
  const historyFuture = useWorkspaceStore((s) => s.historyFuture)
  const recentFiles = useWorkspaceStore((s) => s.recentFiles)

  const setViewMode = useWorkspaceStore((s) => s.setViewMode)
  const applyCameraPreset = useWorkspaceStore((s) => s.applyCameraPreset)
  const alignCameraToPrincipalAxes = useWorkspaceStore((s) => s.alignCameraToPrincipalAxes)
  const fitCameraToMolecule = useWorkspaceStore((s) => s.fitCameraToMolecule)
  const undo = useWorkspaceStore((s) => s.undo)
  const redo = useWorkspaceStore((s) => s.redo)
  const clearRecentFiles = useWorkspaceStore((s) => s.clearRecentFiles)
  const setBackground = useWorkspaceStore((s) => s.setBackground)
  const setMcpOpen = useWorkspaceStore((s) => s.setMcpOpen)
  const setBatchOpen = useWorkspaceStore((s) => s.setBatchOpen)
  const setPanelComposerOpen = useWorkspaceStore((s) => s.setPanelComposerOpen)
  const panelCount = useWorkspaceStore((s) => s.panelItems.length)
  const setSettingsOpen = useWorkspaceStore((s) => s.setSettingsOpen)
  const exportBlenderHandoff = useWorkspaceStore((s) => s.exportBlenderHandoff)
  const newProject = useWorkspaceStore((s) => s.newProject)
  const openProjectFile = useWorkspaceStore((s) => s.openProjectFile)
  const saveProjectFile = useWorkspaceStore((s) => s.saveProjectFile)
  const loadFile = useWorkspaceStore((s) => s.loadFile)

  const handleImport = async () => {
    const filePath = await window.wavestudio?.openFileDialog()
    if (filePath) await loadFile(filePath)
  }

  return (
    <header className="relative flex h-12 shrink-0 items-center justify-between gap-2 border-b border-ws-border bg-ws-panel px-3">
      {/* Left: Brand & Project I/O */}
      <div className="flex items-center gap-1.5">
        <div className="mr-1.5 flex items-center gap-1.5 text-[15px] font-semibold tracking-tight text-ws-text">
          <Box className="h-5 w-5 text-ws-accent" />
          <span>WaveStudio</span>
        </div>

        <button onClick={newProject} className="rounded p-1.5 text-ws-muted hover:bg-ws-hover hover:text-ws-text" title="新建工程">
          <FilePlus2 className="h-4 w-4" />
        </button>
        <button onClick={openProjectFile} className="rounded p-1.5 text-ws-muted hover:bg-ws-hover hover:text-ws-text" title="打开 .mwproj">
          <FolderOpen className="h-4 w-4" />
        </button>
        <button onClick={saveProjectFile} className="rounded p-1.5 text-ws-muted hover:bg-ws-hover hover:text-ws-text" title="保存 .mwproj">
          <Save className="h-4 w-4" />
        </button>
        <button
          onClick={undo}
          disabled={historyPast.length === 0}
          className="rounded p-1.5 text-ws-muted hover:bg-ws-hover hover:text-ws-text disabled:opacity-35"
          title="撤销 (Ctrl+Z)"
        >
          <Undo2 className="h-4 w-4" />
        </button>
        <button
          onClick={redo}
          disabled={historyFuture.length === 0}
          className="rounded p-1.5 text-ws-muted hover:bg-ws-hover hover:text-ws-text disabled:opacity-35"
          title="重做 (Ctrl+Y)"
        >
          <Redo2 className="h-4 w-4" />
        </button>
        <button
          onClick={handleImport}
          className="ml-1 flex items-center gap-1.5 rounded bg-ws-surface px-2.5 py-1 text-[13px] font-medium text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
        >
          <Upload className="h-3.5 w-3.5" />
          导入文件
        </button>

        {/* Recent files dropdown */}
        <div className="relative">
          <button
            onClick={() => setRecentOpen((v) => !v)}
            className="rounded p-1.5 text-ws-muted hover:bg-ws-hover hover:text-ws-text"
            title="最近打开"
          >
            <History className="h-4 w-4" />
          </button>
          {recentOpen && (
            <div
              className="absolute left-0 top-9 z-50 w-72 rounded-md border border-ws-border bg-slate-900 py-1 text-xs shadow-2xl"
              onMouseLeave={() => setRecentOpen(false)}
            >
              <div className="flex items-center justify-between border-b border-ws-border px-3 py-1.5 text-ws-muted">
                <span className="font-semibold text-ws-text">最近打开</span>
                {recentFiles.length > 0 && (
                  <button
                    onClick={() => { clearRecentFiles(); setRecentOpen(false) }}
                    className="text-rose-400 hover:underline"
                  >
                    清空
                  </button>
                )}
              </div>
              {recentFiles.length === 0 ? (
                <div className="px-3 py-3 text-ws-muted">暂无历史记录</div>
              ) : (
                recentFiles.map((fp) => (
                  <button
                    key={fp}
                    onClick={() => { setRecentOpen(false); void loadFile(fp) }}
                    className="flex w-full flex-col px-3 py-1.5 text-left hover:bg-ws-hover"
                    title={fp}
                  >
                    <span className="truncate font-medium text-ws-text">{fp.split(/[\\/]/).pop()}</span>
                    <span className="truncate font-mono text-[11px] text-ws-muted">{fp}</span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>

        {/* System badge */}
        <div
          className="ml-1 flex max-w-[28vw] items-center gap-1.5 truncate rounded bg-ws-bg px-2.5 py-1 font-mono text-xs text-ws-muted"
          title={activeFile ?? undefined}
        >
          {activeFile ? (
            <>
              <span className="max-w-[160px] truncate font-semibold text-ws-text">
                {activeFile.split(/[\\/]/).pop()}
              </span>
              {summary?.formula && (
                <>
                  <span>· {summary.formula}</span>
                  <span>· Q={summary.charge ?? 0}</span>
                  {summary.homo_index && <span>· H={summary.homo_index}</span>}
                </>
              )}
            </>
          ) : (
            <span>未载入体系</span>
          )}
        </div>
      </div>

      {/* Center: Mode switcher & quick camera presets */}
      <div className="flex items-center gap-2">
        <div className="flex rounded bg-ws-bg p-0.5 ring-1 ring-ws-border">
          {(
            [
              ['3d', '3D 视口'],
              ['2d', '2D 矢量'],
              ['compare', '成图对比']
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              onClick={() => setViewMode(id)}
              className={`rounded px-2.5 py-1 text-[13px] font-medium transition-colors ${
                viewMode === id ? 'bg-ws-accent text-white' : 'text-ws-muted hover:text-ws-text'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="hidden items-center gap-0.5 rounded bg-ws-bg p-0.5 ring-1 ring-ws-border xl:flex">
          <button
            onClick={() => applyCameraPreset([1, 0, 0], [0, 0, 1])}
            className="rounded px-1.5 py-0.5 font-mono text-xs text-ws-muted hover:bg-ws-hover hover:text-ws-text"
          >
            X
          </button>
          <button
            onClick={() => applyCameraPreset([0, 1, 0], [0, 0, 1])}
            className="rounded px-1.5 py-0.5 font-mono text-xs text-ws-muted hover:bg-ws-hover hover:text-ws-text"
          >
            Y
          </button>
          <button
            onClick={() => applyCameraPreset([0, 0, 1], [0, 1, 0])}
            className="rounded px-1.5 py-0.5 font-mono text-xs text-ws-muted hover:bg-ws-hover hover:text-ws-text"
          >
            Z
          </button>
          <button
            onClick={() => alignCameraToPrincipalAxes('top')}
            className="rounded px-1.5 py-0.5 text-xs text-sky-300 hover:bg-ws-hover"
            title="PCA 惯性主轴自动摆正（俯视分子平面）"
          >
            主轴俯
          </button>
          <button
            onClick={() => alignCameraToPrincipalAxes('front')}
            className="rounded px-1.5 py-0.5 text-xs text-sky-300 hover:bg-ws-hover"
            title="PCA 惯性主轴自动摆正（侧视）"
          >
            主轴侧
          </button>
          <button
            onClick={fitCameraToMolecule}
            className="rounded p-1 text-ws-muted hover:bg-ws-hover hover:text-ws-text"
            title="适配视图"
          >
            <Maximize2 className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={() =>
              setBackground({
                ...background,
                mode: background.mode === 'white' ? 'transparent' : background.mode === 'transparent' ? 'solid' : 'white',
                solid_color: background.solid_color || '#0F172A'
              })
            }
            className="rounded px-1.5 py-0.5 text-xs text-ws-muted hover:bg-ws-hover hover:text-ws-text"
            title="快速切换画布底色"
          >
            {background.mode === 'white' ? '白底' : background.mode === 'transparent' ? '透明' : '深底'}
          </button>
        </div>
      </div>

      {/* Right: MCP, Blender AI Handoff, Settings */}
      <div className="flex items-center gap-1.5">
        <button
          onClick={() => setMcpOpen(true)}
          className="flex items-center gap-1.5 rounded-full bg-ws-surface px-2.5 py-1 text-xs font-medium ring-1 ring-ws-border hover:bg-ws-hover"
        >
          <span className={`h-2 w-2 rounded-full ${connected ? 'bg-emerald-400' : 'bg-rose-500'}`} />
          <Cpu className="h-3.5 w-3.5 text-ws-muted" />
          <span>MCP</span>
        </button>

        <button
          onClick={() => setBatchOpen(true)}
          className="flex items-center gap-1 rounded bg-ws-surface px-2.5 py-1 text-[13px] font-medium text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
          title="同系物批量出图队列"
        >
          <Layers className="h-3.5 w-3.5 text-ws-accent" />
          <span>批处理</span>
        </button>

        <button
          onClick={() => setPanelComposerOpen(true)}
          className="flex items-center gap-1 rounded bg-ws-surface px-2.5 py-1 text-[13px] font-medium text-ws-text ring-1 ring-ws-border hover:bg-ws-hover"
          title="论文多子图一键拼版器 (a)(b)(c)(d)"
        >
          <LayoutGrid className="h-3.5 w-3.5 text-sky-400" />
          <span>拼版{panelCount > 0 ? ` (${panelCount})` : ''}</span>
        </button>

        <button
          onClick={exportBlenderHandoff}
          className="flex items-center gap-1 rounded bg-indigo-600/90 px-2.5 py-1 text-[13px] font-medium text-white hover:bg-indigo-500"
          title="导出 Blender AI 精修交接包与提示词"
        >
          <Sparkles className="h-3.5 w-3.5" />
          <span>AI精修包</span>
        </button>

        <button
          onClick={() => setSettingsOpen(true)}
          className="rounded p-1.5 text-ws-muted hover:bg-ws-hover hover:text-ws-text"
          title="引擎路径设置"
        >
          <Settings className="h-4 w-4" />
        </button>
      </div>
    </header>
  )
}
