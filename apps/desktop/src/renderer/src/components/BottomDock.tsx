import { useMemo, useState } from 'react'
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState
} from '@tanstack/react-table'
import { FolderOpen, Square, Table2, Terminal, ListChecks } from 'lucide-react'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'

export function BottomDock() {
  const [sorting, setSorting] = useState<SortingState>([])

  const tab = useWorkspaceStore((s) => s.bottomTab)
  const setTab = useWorkspaceStore((s) => s.setBottomTab)
  const lastTableKind = useWorkspaceStore((s) => s.lastTableKind)
  const scene = useWorkspaceStore((s) => s.scene)
  const applyChargesTo3D = useWorkspaceStore((s) => s.applyChargesTo3D)
  const applyCdftTo3D = useWorkspaceStore((s) => s.applyCdftTo3D)
  const toggleAtomValueLabel = useWorkspaceStore((s) => s.toggleAtomValueLabel)
  const applyBondOrdersTo3D = useWorkspaceStore((s) => s.applyBondOrdersTo3D)
  const toggleBondOrderLabel = useWorkspaceStore((s) => s.toggleBondOrderLabel)
  const setOnlyBondOrderLabel = useWorkspaceStore((s) => s.setOnlyBondOrderLabel)
  const clearValueLabels = useWorkspaceStore((s) => s.clearValueLabels)
  const tableColumns = useWorkspaceStore((s) => s.tableColumns)
  const tableRows = useWorkspaceStore((s) => s.tableRows)
  const selectedRowIndex = useWorkspaceStore((s) => s.selectedRowIndex)
  const setSelectedRowIndex = useWorkspaceStore((s) => s.setSelectedRowIndex)
  const tasks = useWorkspaceStore((s) => s.tasks)
  const logs = useWorkspaceStore((s) => s.logs)
  const cancelTask = useWorkspaceStore((s) => s.cancelTask)
  const exportTable = useWorkspaceStore((s) => s.exportTable)

  const taskList = useMemo(() => Object.values(tasks).reverse(), [tasks])

  const columns = useMemo<Array<ColumnDef<Record<string, unknown>>>>(() => {
    const dataCols: Array<ColumnDef<Record<string, unknown>>> = tableColumns.map((col) => ({
      accessorKey: col,
      header: col,
      cell: (info) => {
        const val = info.getValue()
        if (typeof val === 'number') return Number.isInteger(val) ? String(val) : val.toFixed(4)
        if (typeof val === 'boolean') return val ? '★' : ''
        return String(val ?? '')
      }
    }))

    if (lastTableKind === 'mayer' || lastTableKind === 'lbo') {
      const field = lastTableKind === 'lbo' ? 'lbo' : 'mayer_bo'
      const color = lastTableKind === 'lbo' ? '#0D9488' : '#0284C7'
      const actionCol: ColumnDef<Record<string, unknown>> = {
        id: '__bond_label',
        header: '3D 标注',
        enableSorting: false,
        cell: ({ row }) => {
          const r = row.original
          const a = Number(r.atom_a_idx)
          const b = Number(r.atom_b_idx)
          const v = r[field]
          if (!Number.isFinite(a) || !Number.isFinite(b) || typeof v !== 'number') return null
          const marked = scene.bond_value_labels.some(
            (l) => (l.atom_a === a && l.atom_b === b) || (l.atom_a === b && l.atom_b === a)
          )
          return (
            <button
              onClick={(e) => {
                e.stopPropagation()
                toggleBondOrderLabel(a, b, v.toFixed(2), color)
              }}
              className={`rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                marked
                  ? 'bg-teal-600 text-white hover:bg-teal-500'
                  : 'bg-ws-surface text-ws-muted ring-1 ring-ws-border hover:bg-ws-hover hover:text-ws-text'
              }`}
            >
              {marked ? '✓ 已标' : '+ 标此键'}
            </button>
          )
        }
      }
      return [actionCol, ...dataCols]
    }

    if (lastTableKind === 'cdft' || lastTableKind === 'charges') {
      const metric = lastTableKind === 'cdft' ? 'cdd' : 'adch'
      const label = lastTableKind === 'cdft' ? 'CDD' : 'ADCH'
      const actionCol: ColumnDef<Record<string, unknown>> = {
        id: '__atom_label',
        header: '3D 标注',
        enableSorting: false,
        cell: ({ row }) => {
          const r = row.original
          const idx1 = Number(r.atom_index)
          const v = r[metric]
          if (!Number.isFinite(idx1) || idx1 < 1 || typeof v !== 'number') return null
          const key = String(idx1 - 1)
          const marked = key in scene.atom_value_labels
          const txt = v >= 0 ? `+${v.toFixed(3)}` : v.toFixed(3)
          return (
            <button
              onClick={(e) => {
                e.stopPropagation()
                toggleAtomValueLabel(idx1 - 1, txt)
              }}
              className={`rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                marked
                  ? 'bg-sky-600 text-white hover:bg-sky-500'
                  : 'bg-ws-surface text-ws-muted ring-1 ring-ws-border hover:bg-ws-hover hover:text-ws-text'
              }`}
            >
              {marked ? '✓ 已标' : `+ 标 ${label}`}
            </button>
          )
        }
      }
      return [actionCol, ...dataCols]
    }

    return dataCols
  }, [tableColumns, lastTableKind, scene.bond_value_labels, scene.atom_value_labels, toggleBondOrderLabel, toggleAtomValueLabel])

  const table = useReactTable({
    data: tableRows,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel()
  })

  return (
    <section className="flex h-full flex-col border-t border-ws-border bg-ws-panel text-[13px]">
      {/* Header tabs + quick export */}
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-ws-border bg-ws-bg/70 px-2.5">
        <div className="flex items-center gap-1.5">
          <button
            onClick={() => setTab('table')}
            className={`flex items-center gap-1 rounded px-2.5 py-1 text-xs font-medium ${
              tab === 'table' ? 'bg-ws-surface text-ws-text' : 'text-ws-muted hover:text-ws-text'
            }`}
          >
            <Table2 className="h-3.5 w-3.5" /> 结构化数据表 ({tableRows.length})
          </button>
          <button
            onClick={() => setTab('tasks')}
            className={`flex items-center gap-1 rounded px-2.5 py-1 text-xs font-medium ${
              tab === 'tasks' ? 'bg-ws-surface text-ws-text' : 'text-ws-muted hover:text-ws-text'
            }`}
          >
            <ListChecks className="h-3.5 w-3.5" /> 任务队列 ({taskList.length})
          </button>
          <button
            onClick={() => setTab('logs')}
            className={`flex items-center gap-1 rounded px-2.5 py-1 text-xs font-medium ${
              tab === 'logs' ? 'bg-ws-surface text-ws-text' : 'text-ws-muted hover:text-ws-text'
            }`}
          >
            <Terminal className="h-3.5 w-3.5" /> 运行日志 ({logs.length})
          </button>
        </div>

        {tab === 'table' && (
          <div className="flex items-center gap-1">
            {lastTableKind === 'charges' && tableRows.length > 0 && (
              <>
                <button
                  onClick={() => applyChargesTo3D('adch')}
                  className="rounded bg-sky-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-sky-600"
                >
                  标 ADCH 到 3D
                </button>
                <button
                  onClick={() => applyChargesTo3D('cm5')}
                  className="rounded bg-sky-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-sky-600"
                >
                  标 CM5 到 3D
                </button>
                <button
                  onClick={() => applyChargesTo3D('hirshfeld')}
                  className="rounded bg-sky-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-sky-600"
                >
                  标 Hirshfeld 到 3D
                </button>
              </>
            )}
            {lastTableKind === 'cdft' && tableRows.length > 0 && (
              <>
                <button onClick={() => applyCdftTo3D('cdd')} className="rounded bg-fuchsia-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-fuchsia-600">
                  标 CDD 到 3D
                </button>
                <button onClick={() => applyCdftTo3D('f_plus')} className="rounded bg-fuchsia-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-fuchsia-600">
                  标 f+
                </button>
                <button onClick={() => applyCdftTo3D('f_minus')} className="rounded bg-fuchsia-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-fuchsia-600">
                  标 f−
                </button>
                <button onClick={() => applyCdftTo3D('f0')} className="rounded bg-fuchsia-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-fuchsia-600">
                  标 f0
                </button>
              </>
            )}
            {(lastTableKind === 'mayer' || lastTableKind === 'lbo') && tableRows.length > 0 && (
              <>
                {selectedRowIndex !== null && tableRows[selectedRowIndex] && (
                  <button
                    onClick={() => {
                      const r = tableRows[selectedRowIndex]
                      const field = lastTableKind === 'lbo' ? 'lbo' : 'mayer_bo'
                      const color = lastTableKind === 'lbo' ? '#0D9488' : '#0284C7'
                      const a = Number(r.atom_a_idx)
                      const b = Number(r.atom_b_idx)
                      const v = r[field]
                      if (Number.isFinite(a) && Number.isFinite(b) && typeof v === 'number') {
                        setOnlyBondOrderLabel(a, b, v.toFixed(2), color)
                      }
                    }}
                    className="rounded bg-emerald-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-emerald-600"
                  >
                    仅标选中键
                  </button>
                )}
                <button
                  onClick={() => applyBondOrdersTo3D()}
                  className="rounded bg-teal-700/80 px-2 py-0.5 text-[10px] font-medium text-white hover:bg-teal-600"
                >
                  全部标到 3D
                </button>
              </>
            )}
            {(Object.keys(scene.atom_value_labels).length > 0 || scene.bond_value_labels.length > 0) && (
              <button
                onClick={clearValueLabels}
                className="rounded bg-rose-900/60 px-2 py-0.5 text-[10px] text-rose-200 ring-1 ring-rose-700/60 hover:bg-rose-800/70"
              >
                清除 3D 数值
              </button>
            )}
            {(['csv', 'xlsx', 'latex'] as const).map((fmt) => (
              <button
                key={fmt}
                onClick={() => void exportTable(fmt)}
                className="rounded bg-ws-surface px-2 py-0.5 font-mono text-[10px] uppercase text-ws-muted ring-1 ring-ws-border hover:bg-ws-hover hover:text-ws-text"
              >
                {fmt}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto">
        {tab === 'table' && (
          tableRows.length === 0 ? (
            <div className="flex h-full items-center justify-center text-ws-muted">
              运行 ESP 表面分析或载入波函数后，此处自动展示极值点 / 轨道能级数据表
            </div>
          ) : (
            <table className="w-full border-collapse text-left font-mono text-xs">
              <thead className="sticky top-0 bg-ws-surface text-ws-muted">
                {table.getHeaderGroups().map((hg) => (
                  <tr key={hg.id}>
                    {hg.headers.map((h) => (
                      <th
                        key={h.id}
                        onClick={h.column.getToggleSortingHandler()}
                        className="cursor-pointer border-b border-ws-border px-3 py-1.5 font-medium hover:text-ws-text"
                      >
                        {flexRender(h.column.columnDef.header, h.getContext())}
                      </th>
                    ))}
                  </tr>
                ))}
              </thead>
              <tbody>
                {table.getRowModel().rows.map((row) => (
                  <tr
                    key={row.id}
                    onClick={() => setSelectedRowIndex(row.index)}
                    className={`cursor-pointer border-b border-ws-border/40 ${
                      selectedRowIndex === row.index ? 'bg-ws-accent/20 text-white' : 'hover:bg-ws-hover/60'
                    }`}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} className="whitespace-nowrap px-3 py-1.5">
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )
        )}

        {tab === 'tasks' && (
          <div className="space-y-1 p-2">
            {taskList.length === 0 ? (
              <p className="py-6 text-center text-ws-muted">暂无任务</p>
            ) : (
              taskList.map((t) => (
                <div
                  key={t.task_id}
                  className="flex items-center justify-between gap-3 rounded border border-ws-border bg-ws-surface/60 px-2.5 py-1.5"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 font-mono text-[11px]">
                      <span className="font-semibold text-ws-text">{t.workflow_id}</span>
                      <span className="text-ws-muted">{t.step}</span>
                      <span
                        className={`rounded px-1.5 py-0.2 text-[10px] ${
                          t.status === 'completed'
                            ? 'bg-emerald-900/60 text-emerald-300'
                            : t.status === 'failed'
                              ? 'bg-rose-900/60 text-rose-300'
                              : 'bg-blue-900/60 text-blue-300'
                        }`}
                      >
                        {t.status}
                      </span>
                    </div>
                    <div className="mt-1 h-1 w-full overflow-hidden rounded bg-ws-bg">
                      <div className="h-full bg-ws-accent transition-all" style={{ width: `${t.progress}%` }} />
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    {typeof t.summary?.output_dir === 'string' && (
                      <button
                        onClick={() => void window.wavestudio?.openPathInExplorer(String(t.summary.output_dir))}
                        className="rounded p-1 text-ws-muted hover:bg-ws-hover hover:text-ws-text"
                        title="打开隔离输出目录"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                      </button>
                    )}
                    {(t.status === 'running' || t.status === 'queued') && (
                      <button
                        onClick={() => void cancelTask(t.task_id)}
                        className="rounded p-1 text-rose-400 hover:bg-rose-900/40"
                        title="强杀进程树"
                      >
                        <Square className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {tab === 'logs' && (
          <div className="p-2 font-mono text-[11px] leading-relaxed">
            {logs.length === 0 ? (
              <p className="py-6 text-center text-ws-muted">暂无日志</p>
            ) : (
              logs.map((l) => (
                <div
                  key={l.id}
                  className={
                    l.stream === 'stderr'
                      ? 'text-rose-300'
                      : l.stream === 'info'
                        ? 'text-blue-300'
                        : 'text-slate-300'
                  }
                >
                  <span className="mr-2 text-slate-500">[{l.ts}]</span>
                  <span>{l.line}</span>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </section>
  )
}
