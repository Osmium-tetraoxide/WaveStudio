import { useEffect, useState } from 'react'
import {
  Download,
  FolderOpen,
  LayoutGrid,
  Pause,
  Play,
  Save,
  SkipBack,
  SkipForward,
  SlidersHorizontal,
  X,
  ZoomIn,
  ZoomOut
} from 'lucide-react'
import { useWorkspaceStore } from '@/stores/useWorkspaceStore'
import { ThreeViewport } from '@/viewport/ThreeViewport'

function IrcPlayerBar() {
  const traj = useWorkspaceStore((s) => s.ircTrajectory)
  const idx = useWorkspaceStore((s) => s.ircFrameIndex)
  const playing = useWorkspaceStore((s) => s.ircPlaying)
  const fps = useWorkspaceStore((s) => s.ircFps)
  const setIdx = useWorkspaceStore((s) => s.setIrcFrameIndex)
  const setPlaying = useWorkspaceStore((s) => s.setIrcPlaying)
  const setFps = useWorkspaceStore((s) => s.setIrcFps)
  const close = useWorkspaceStore((s) => s.closeIrcTrajectory)
  const exportXyz = useWorkspaceStore((s) => s.exportCurrentIrcFrameXyz)

  useEffect(() => {
    if (!playing || !traj || traj.n_frames <= 1) return
    const timer = window.setInterval(() => {
      const cur = useWorkspaceStore.getState().ircFrameIndex
      const next = cur + 1 >= traj.n_frames ? 0 : cur + 1
      useWorkspaceStore.getState().setIrcFrameIndex(next)
    }, Math.max(40, Math.round(1000 / Math.max(fps, 1))))
    return () => window.clearInterval(timer)
  }, [playing, traj, fps])

  if (!traj) return null
  const frame = traj.frames[idx] ?? traj.frames[0]

  return (
    <div className="pointer-events-auto absolute bottom-3 left-1/2 z-20 flex max-w-[94%] -translate-x-1/2 items-center gap-2 rounded-full border border-sky-500/40 bg-slate-900/90 px-3 py-1.5 text-[11px] text-white shadow-2xl backdrop-blur-md">
      <button
        type="button"
        onClick={() => setIdx(Math.max(0, idx - 1))}
        className="rounded p-1 hover:bg-white/10"
        title="上一帧"
      >
        <SkipBack className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        onClick={() => setPlaying(!playing)}
        className="flex h-6 w-6 items-center justify-center rounded-full bg-sky-600 hover:bg-sky-500"
        title={playing ? '暂停' : '播放'}
      >
        {playing ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3 translate-x-[0.5px]" />}
      </button>
      <button
        type="button"
        onClick={() => setIdx(Math.min(traj.n_frames - 1, idx + 1))}
        className="rounded p-1 hover:bg-white/10"
        title="下一帧"
      >
        <SkipForward className="h-3.5 w-3.5" />
      </button>

      <input
        type="range"
        min={0}
        max={Math.max(0, traj.n_frames - 1)}
        value={idx}
        onChange={(e) => {
          setPlaying(false)
          setIdx(Number(e.target.value))
        }}
        className="w-36 accent-sky-400"
      />

      <span className="whitespace-nowrap font-mono text-[10px] text-sky-200">
        {idx + 1}/{traj.n_frames} · s={frame.rxcoord.toFixed(2)} · ΔE={frame.rel_energy_kcal.toFixed(2)}
      </span>

      <button
        type="button"
        onClick={() => {
          setPlaying(false)
          setIdx(traj.ts_index)
        }}
        className="rounded bg-rose-700/80 px-1.5 py-0.5 text-[10px] font-semibold hover:bg-rose-600"
        title="跳转至过渡态 (TS)"
      >
        TS
      </button>

      <select
        value={fps}
        onChange={(e) => setFps(Number(e.target.value))}
        className="rounded border border-slate-600 bg-slate-800 px-1 py-0.5 font-mono text-[10px] text-white"
        title="播放速度"
      >
        <option value={4}>0.5×</option>
        <option value={8}>1×</option>
        <option value={16}>2×</option>
      </select>

      <button
        type="button"
        onClick={() => void exportXyz()}
        className="flex items-center gap-1 rounded bg-slate-700 px-2 py-0.5 text-[10px] hover:bg-slate-600"
        title="导出当前帧为 .xyz"
      >
        <Download className="h-3 w-3" /> XYZ
      </button>

      <button
        type="button"
        onClick={close}
        className="rounded p-0.5 text-slate-400 hover:bg-white/10 hover:text-white"
        title="关闭轨迹播放器"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  )
}

function Plot2DViewer() {
  const svgUrl = useWorkspaceStore((s) => s.svgUrl)
  const plot2dError = useWorkspaceStore((s) => s.plot2dError)
  const plot2d = useWorkspaceStore((s) => s.plot2dSettings)
  const lastTableKind = useWorkspaceStore((s) => s.lastTableKind)
  const reactionProfileArtifacts = useWorkspaceStore((s) => s.reactionProfileArtifacts)
  const refreshPlot2D = useWorkspaceStore((s) => s.refreshPlot2D)
  const downloadPlot2D = useWorkspaceStore((s) => s.downloadPlot2D)
  const downloadReactionArtifact = useWorkspaceStore((s) => s.downloadReactionArtifact)
  const captureCurrentPlot2DToPanel = useWorkspaceStore((s) => s.captureCurrentPlot2DToPanel)
  const [zoom, setZoom] = useState(1.0)
  const isReaction = lastTableKind === 'reaction_profile' && Boolean(reactionProfileArtifacts)

  const handleDownloadSvg = () => {
    if (isReaction) {
      void downloadReactionArtifact('svg')
      return
    }
    if (!svgUrl) return
    const a = document.createElement('a')
    a.href = svgUrl
    a.download = `wavestudio_${plot2d.kind}_${plot2d.journal_preset}.svg`
    a.click()
  }

  return (
    <div className="relative flex h-full w-full flex-col items-center justify-center bg-[#F8FAFC] p-6">
      {svgUrl ? (
        <>
          <div className="absolute right-3 top-3 flex items-center gap-1.5 rounded-md border border-slate-200 bg-white/95 px-2.5 py-1.5 shadow-sm">
            <span className="mr-2 font-mono text-xs text-slate-600">
              {isReaction ? 'reaction_profile' : plot2d.journal_preset}
            </span>
            <button onClick={() => setZoom((z) => Math.max(0.5, z - 0.15))} className="rounded p-1 text-slate-700 hover:bg-slate-100">
              <ZoomOut className="h-4 w-4" />
            </button>
            <span className="w-11 text-center font-mono text-xs text-slate-700">{Math.round(zoom * 100)}%</span>
            <button onClick={() => setZoom((z) => Math.min(2.4, z + 0.15))} className="rounded p-1 text-slate-700 hover:bg-slate-100">
              <ZoomIn className="h-4 w-4" />
            </button>
            <button
              onClick={handleDownloadSvg}
              className="ml-1 flex items-center gap-1 rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-700"
            >
              <Download className="h-3.5 w-3.5" /> SVG
            </button>
            <button
              onClick={() => void (isReaction ? downloadReactionArtifact('pdf') : downloadPlot2D('pdf'))}
              className="flex items-center gap-1 rounded bg-slate-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-600"
            >
              <Download className="h-3.5 w-3.5" /> PDF
            </button>
            {isReaction && (
              <button
                onClick={() => void downloadReactionArtifact('png')}
                className="flex items-center gap-1 rounded bg-indigo-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-indigo-600"
              >
                <Download className="h-3.5 w-3.5" /> PNG
              </button>
            )}
            <button
              onClick={() => void captureCurrentPlot2DToPanel()}
              className="flex items-center gap-1 rounded bg-sky-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-sky-500"
              title="将当前 2D 图加入论文多图拼版器"
            >
              <LayoutGrid className="h-3.5 w-3.5" /> + 拼版
            </button>
          </div>
          <div className="flex max-h-full max-w-full items-center justify-center overflow-auto rounded-lg border border-slate-200 bg-white p-4 shadow-md">
            <img
              src={svgUrl}
              alt="2D Vector Spectrum"
              style={{ transform: `scale(${zoom})`, transformOrigin: 'center center' }}
              className="max-h-[75vh] transition-transform"
            />
          </div>
        </>
      ) : (
        <div className="max-w-md rounded-lg border border-dashed border-slate-300 bg-white px-6 py-5 text-center text-slate-600 shadow-sm">
          <p className="text-sm font-semibold text-slate-800">{plot2dError ? '2D 矢量图生成失败' : '尚未生成 2D 矢量图'}</p>
          <p className={`mt-1 text-xs ${plot2dError ? 'font-mono text-rose-600' : ''}`}>
            {plot2dError ?? '请在左侧选择 UV-Vis / ECD / IR / TDOS 工作流并在右侧运行'}
          </p>
          <button
            onClick={() => void refreshPlot2D()}
            className="mt-3 rounded bg-ws-accent px-3 py-1 text-xs font-medium text-white hover:bg-ws-accentHover"
          >
            刷新绘图
          </button>
        </div>
      )}
    </div>
  )
}

function CompareSplitView() {
  const latestRenderUrl = useWorkspaceStore((s) => s.latestRenderUrl)
  const latestRenderPath = useWorkspaceStore((s) => s.latestRenderPath)
  const split = useWorkspaceStore((s) => s.compareSplit)
  const setSplit = useWorkspaceStore((s) => s.setCompareSplit)
  const saveLatestRenderCopy = useWorkspaceStore((s) => s.saveLatestRenderCopy)
  const openLatestRenderFolder = useWorkspaceStore((s) => s.openLatestRenderFolder)
  const captureLatestRenderToPanel = useWorkspaceStore((s) => s.captureLatestRenderToPanel)

  return (
    <div className="relative h-full w-full overflow-hidden bg-ws-bg">
      <div className="absolute inset-0">
        <ThreeViewport />
      </div>

      {latestRenderUrl ? (
        <>
          <div
            className="pointer-events-none absolute inset-0 overflow-hidden bg-ws-bg"
            style={{ clipPath: `inset(0 0 0 ${split}%)` }}
          >
            <img src={latestRenderUrl} alt="VMD Tachyon Render" className="h-full w-full object-contain" />
          </div>
          <div
            className="pointer-events-none absolute inset-y-0 w-0.5 bg-ws-accent shadow"
            style={{ left: `${split}%` }}
          />
          <div className="absolute left-3 top-3 rounded bg-black/55 px-2 py-0.5 text-[11px] font-medium text-white">
            Three.js 实时正交预览
          </div>
          <div className="absolute right-3 top-3 rounded bg-indigo-600/85 px-2 py-0.5 text-[11px] font-medium text-white">
            VMD 2.0 TachyonInternal 光追终稿
          </div>
          <div className="absolute bottom-8 left-1/2 flex -translate-x-1/2 items-center gap-2 rounded-full bg-black/65 px-3 py-1 text-[11px] text-white backdrop-blur-sm">
            <SlidersHorizontal className="h-3.5 w-3.5 text-ws-accent" />
            <input
              type="range"
              min={0}
              max={100}
              value={split}
              onChange={(e) => setSplit(Number(e.target.value))}
              className="w-40 accent-blue-500"
            />
            <span className="w-8 font-mono">{split}%</span>
          </div>
          {latestRenderPath && (
            <div className="absolute bottom-8 right-3 flex items-center gap-1.5">
              <button
                onClick={captureLatestRenderToPanel}
                className="flex items-center gap-1 rounded bg-sky-700/85 px-2.5 py-1 text-[11px] text-white backdrop-blur-sm hover:bg-sky-600"
              >
                <LayoutGrid className="h-3 w-3" /> + 拼版
              </button>
              <button
                onClick={() => void saveLatestRenderCopy()}
                className="flex items-center gap-1 rounded bg-black/70 px-2.5 py-1 text-[11px] text-white backdrop-blur-sm hover:bg-black/90"
              >
                <Save className="h-3 w-3" /> 另存图片
              </button>
              <button
                onClick={() => void openLatestRenderFolder()}
                className="flex items-center gap-1 rounded bg-black/70 px-2.5 py-1 text-[11px] text-white backdrop-blur-sm hover:bg-black/90"
              >
                <FolderOpen className="h-3 w-3" /> 打开目录
              </button>
            </div>
          )}
        </>
      ) : (
        <div className="pointer-events-none absolute inset-x-0 top-6 flex justify-center">
          <div className="rounded bg-slate-900/80 px-4 py-2 text-xs text-slate-200 shadow">
            尚未生成光追终稿 — 请在右侧「出图与导出」点击「VMD 光追出图」后再对比
          </div>
        </div>
      )}
    </div>
  )
}

export function CenterViewport() {
  const viewMode = useWorkspaceStore((s) => s.viewMode)
  if (viewMode === '2d') return <Plot2DViewer />
  if (viewMode === 'compare') return <CompareSplitView />
  return (
    <div className="relative h-full w-full overflow-hidden">
      <ThreeViewport />
      <IrcPlayerBar />
    </div>
  )
}
