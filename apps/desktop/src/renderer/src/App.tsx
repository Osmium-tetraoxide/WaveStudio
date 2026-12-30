import { useEffect, useState } from 'react'
import { Panel, PanelGroup, PanelResizeHandle } from 'react-resizable-panels'
import { BatchModal } from '@/components/BatchModal'
import { BottomDock } from '@/components/BottomDock'
import { CenterViewport } from '@/components/CenterViewport'
import { LeftSidebar } from '@/components/LeftSidebar'
import { McpModal } from '@/components/McpModal'
import { PanelComposerModal } from '@/components/PanelComposerModal'
import { RightInspector } from '@/components/RightInspector'
import { SettingsModal } from '@/components/SettingsModal'
import { TopBar } from '@/components/TopBar'
import { WarningBanner } from '@/components/WarningBanner'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'

export function App() {
  const bootstrap = useWorkspaceStore((s) => s.bootstrap)
  const loadFile = useWorkspaceStore((s) => s.loadFile)
  const undo = useWorkspaceStore((s) => s.undo)
  const redo = useWorkspaceStore((s) => s.redo)
  const connected = useWorkspaceStore((s) => s.connected)
  const connectionError = useWorkspaceStore((s) => s.connectionError)
  const probes = useWorkspaceStore((s) => s.probes)
  const lastRunOutputDir = useWorkspaceStore((s) => s.lastRunOutputDir)
  const toast = useWorkspaceStore((s) => s.toast)

  const [dragging, setDragging] = useState(false)

  useEffect(() => {
    void bootstrap()
  }, [bootstrap])

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (document.activeElement?.tagName || '').toUpperCase()
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if ((e.ctrlKey || e.metaKey) && !e.altKey) {
        if (e.key.toLowerCase() === 'z' && !e.shiftKey) {
          e.preventDefault()
          undo()
        } else if (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey)) {
          e.preventDefault()
          redo()
        }
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [undo, redo])

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault()
    if (!dragging) setDragging(true)
  }

  const handleDragLeave = (e: React.DragEvent) => {
    if (e.currentTarget.contains(e.relatedTarget as Node)) return
    setDragging(false)
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragging(false)
    const file = e.dataTransfer.files?.[0]
    if (!file) return
    const realPath = window.wavestudio?.getPathForFile(file) || ''
    if (realPath) {
      void loadFile(realPath)
    }
  }

  return (
    <div
      className="relative flex h-screen w-screen flex-col overflow-hidden bg-ws-bg text-ws-text"
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <TopBar />
      <WarningBanner />

      {connectionError && (
        <div className="border-b border-rose-800 bg-rose-950/90 px-3 py-1.5 text-xs text-rose-200">
          后端未连接：{connectionError}
        </div>
      )}

      {/* Main four-pane resizable workbench */}
      <div className="min-h-0 flex-1">
        <PanelGroup direction="horizontal" autoSaveId="ws-horiz-v2">
          <Panel defaultSize={21} minSize={16} maxSize={32}>
            <LeftSidebar />
          </Panel>
          <PanelResizeHandle className="w-1" />

          <Panel defaultSize={54} minSize={30}>
            <PanelGroup direction="vertical" autoSaveId="ws-vert-v2">
              <Panel defaultSize={72} minSize={35}>
                <CenterViewport />
              </Panel>
              <PanelResizeHandle className="h-1" />
              <Panel defaultSize={28} minSize={14} collapsible>
                <BottomDock />
              </Panel>
            </PanelGroup>
          </Panel>

          <PanelResizeHandle className="w-1" />
          <Panel defaultSize={25} minSize={19} maxSize={36}>
            <RightInspector />
          </Panel>
        </PanelGroup>
      </div>

      {/* Status Bar */}
      <footer className="flex h-7 shrink-0 items-center justify-between border-t border-ws-border bg-ws-panel px-3 font-mono text-xs text-ws-muted">
        <div className="flex items-center gap-3 truncate">
          <span>隔离输出: {lastRunOutputDir || '未创建'}</span>
        </div>
        <div className="flex items-center gap-3">
          <span>Multiwfn: {probes?.multiwfn_ok ? '就绪' : '未配置'}</span>
          <span>VMD: {probes?.vmd_ok ? `${probes.vmd_version ?? ''} (${probes.vmd_renderer})` : '未配置'}</span>
          <span>formchk: {probes?.formchk_ok ? '就绪' : '可选'}</span>
          <span className={connected ? 'text-emerald-400' : 'text-rose-400'}>
            {connected ? '● 后端在线' : '○ 离线'}
          </span>
        </div>
      </footer>

      {/* Drag & drop overlay */}
      {dragging && (
        <div className="pointer-events-none fixed inset-0 z-40 flex items-center justify-center bg-blue-950/70 backdrop-blur-sm">
          <div className="rounded-xl border-2 border-dashed border-blue-400 bg-ws-panel/90 px-10 py-8 text-center shadow-2xl">
            <p className="text-base font-semibold text-white">释放鼠标导入量化文件</p>
            <p className="mt-1 text-xs text-blue-200">支持 .chk / .fch / .fchk / .wfx / .molden / .out / .log / .mwproj</p>
          </div>
        </div>
      )}

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-9 right-4 z-50 rounded-md border border-ws-border bg-ws-surface px-3.5 py-2 text-xs text-ws-text shadow-xl">
          {toast}
        </div>
      )}

      <BatchModal />
      <PanelComposerModal />
      <SettingsModal />
      <McpModal />
    </div>
  )
}
