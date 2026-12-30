import { Copy, Check, X } from 'lucide-react'
import { useState } from 'react'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'

export function McpModal() {
  const open = useWorkspaceStore((s) => s.mcpOpen)
  const setOpen = useWorkspaceStore((s) => s.setMcpOpen)
  const mcpUrl = useWorkspaceStore((s) => s.mcpUrl)
  const authToken = useWorkspaceStore((s) => s.authToken)
  const [copied, setCopied] = useState(false)

  if (!open) return null

  const snippet = JSON.stringify(
    {
      mcpServers: {
        wavestudio: {
          url: mcpUrl,
          headers: {
            Authorization: `Bearer ${authToken}`
          }
        }
      }
    },
    null,
    2
  )

  const handleCopy = async () => {
    await window.wavestudio?.copyText(snippet)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-sm">
      <div className="w-[560px] max-w-[92vw] rounded-lg border border-ws-border bg-ws-panel shadow-2xl">
        <div className="flex items-center justify-between border-b border-ws-border px-4 py-3">
          <h2 className="text-sm font-semibold text-ws-text">内置 MCP 接口配置（Streamable HTTP）</h2>
          <button onClick={() => setOpen(false)} className="rounded p-1 text-ws-muted hover:bg-ws-hover hover:text-ws-text">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 p-4 text-xs">
          <p className="text-ws-muted">
            将下方配置粘贴到 Antigravity 或其他支持 Streamable HTTP 的 AI Agent 中，即可直接读取当前分子状态、微调视口视角、快检截图并在终稿光追后自检。
          </p>
          <pre className="max-h-64 overflow-auto rounded-md border border-ws-border bg-ws-bg p-3 font-mono text-[11px] text-emerald-300">
            {snippet}
          </pre>
        </div>

        <div className="flex justify-end gap-2 border-t border-ws-border px-4 py-3">
          <button
            onClick={() => void handleCopy()}
            className="flex items-center gap-1.5 rounded bg-ws-accent px-4 py-1.5 text-xs font-semibold text-white hover:bg-ws-accentHover"
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
            {copied ? '已复制' : '一键复制 JSON 配置'}
          </button>
        </div>
      </div>
    </div>
  )
}
