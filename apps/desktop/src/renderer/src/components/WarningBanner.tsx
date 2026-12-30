import { AlertTriangle, X } from 'lucide-react'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'

export function WarningBanner() {
  const warning = useWorkspaceStore((s) => s.nonAsciiWarning)
  const dismiss = useWorkspaceStore((s) => s.dismissWarning)
  if (!warning) return null

  return (
    <div className="flex items-center justify-between gap-3 border-b border-ws-warnBorder bg-ws-warnBg px-3 py-1.5 text-xs text-ws-warnText">
      <div className="flex items-center gap-2">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
        <span>{warning}</span>
      </div>
      <button
        onClick={dismiss}
        className="rounded p-0.5 hover:bg-amber-500/20"
        title="关闭提示"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  )
}
