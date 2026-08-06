import { History, LoaderCircle, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { api } from '../lib/api'
import type { Snapshot } from '../types'

/**
 * Version history with a rollback action.
 *
 * The API has kept snapshots since the first patch, but nothing in the UI exposed them, so
 * an applied change could not be undone from the interface.
 */
export function SnapshotList({
  projectId,
  currentVersion,
  onRestored,
  onError,
}: {
  projectId: string
  currentVersion: number
  onRestored: (version: number) => void
  onError: (message: string) => void
}) {
  const [open, setOpen] = useState(false)
  const [snapshots, setSnapshots] = useState<Snapshot[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [restoringId, setRestoringId] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    try {
      setSnapshots(await api.listSnapshots(projectId))
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : '无法读取版本历史')
      setSnapshots([])
    } finally {
      setLoading(false)
    }
  }

  const toggle = () => {
    const next = !open
    setOpen(next)
    // Fetched on first open so an unused panel costs nothing.
    if (next && snapshots === null) void load()
  }

  const rollback = async (snapshot: Snapshot) => {
    setRestoringId(snapshot.id)
    try {
      const project = await api.rollback(projectId, snapshot.id)
      onRestored(project.version)
      await load()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : '回滚失败')
    } finally {
      setRestoringId(null)
    }
  }

  return (
    <div className="border-t border-line">
      <button
        onClick={toggle}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2.5 text-[11px] text-slate-400 hover:bg-white/[0.03] hover:text-slate-300"
      >
        <History size={12} />
        <span className="min-w-0 flex-1 truncate text-left">版本历史 · 当前 v{currentVersion}</span>
        <span className="shrink-0 text-[10px] text-slate-400">{open ? '收起' : '展开'}</span>
      </button>

      {open && (
        <div className="max-h-48 overflow-y-auto border-t border-line/70 px-2 py-1.5">
          {loading && (
            <div className="flex items-center gap-2 px-1 py-2 text-[11px] text-slate-400">
              <LoaderCircle size={11} className="animate-spin text-violet" /> 正在读取…
            </div>
          )}
          {!loading && snapshots?.length === 0 && <div className="px-1 py-2 text-[11px] text-slate-400">还没有快照。</div>}
          {snapshots?.map((snapshot) => (
            <div key={snapshot.id} className="flex items-center gap-2 rounded-md px-1 py-1.5 hover:bg-white/[0.03]">
              <span className="shrink-0 font-mono text-[10px] text-violet">v{snapshot.version}</span>
              <span className="min-w-0 flex-1 truncate text-[11px] text-slate-400" title={snapshot.message}>{snapshot.message}</span>
              <button
                onClick={() => void rollback(snapshot)}
                disabled={restoringId !== null || snapshot.version === currentVersion}
                className="flex shrink-0 items-center gap-1 rounded-md px-1.5 py-1 text-[10px] text-slate-400 hover:bg-white/[0.06] hover:text-slate-200 disabled:opacity-30"
                title={snapshot.version === currentVersion ? '这就是当前版本' : `回滚到 v${snapshot.version}（会生成新版本）`}
              >
                {restoringId === snapshot.id ? <LoaderCircle size={11} className="animate-spin" /> : <RotateCcw size={11} />}
                回滚
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
