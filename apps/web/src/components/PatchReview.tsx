import { Check, FileMinus2, FilePen, FilePlus2, LoaderCircle, X } from 'lucide-react'
import type { Patch, PatchOperation } from '../types'

// A proposal can rewrite a whole file; showing every line would bury the decision.
const MAX_PREVIEW_LINES = 40

const operationMeta = {
  create: { label: '新建', icon: FilePlus2, tone: 'text-acid' },
  replace: { label: '修改', icon: FilePen, tone: 'text-violet' },
  delete: { label: '删除', icon: FileMinus2, tone: 'text-red-300' },
} as const

function DiffLines({ text, sign }: { text: string; sign: '+' | '-' }) {
  const lines = text.split('\n')
  const shown = lines.slice(0, MAX_PREVIEW_LINES)
  const hidden = lines.length - shown.length
  const tone = sign === '+' ? 'bg-acid/[0.07] text-acid/90' : 'bg-red-400/[0.07] text-red-300/90'
  return (
    <div className={`overflow-x-auto rounded-lg px-2 py-1.5 font-mono text-[11px] leading-5 ${tone}`}>
      {shown.map((line, index) => (
        <div key={index} className="whitespace-pre">
          <span className="mr-2 select-none opacity-50">{sign}</span>{line || ' '}
        </div>
      ))}
      {hidden > 0 && <div className="mt-1 text-[10px] text-slate-500">… 还有 {hidden} 行未显示</div>}
    </div>
  )
}

function OperationBody({ operation }: { operation: PatchOperation }) {
  if (operation.type === 'create') return <DiffLines text={operation.content} sign="+" />
  if (operation.type === 'delete') {
    return <div className="rounded-lg bg-red-400/[0.07] px-2.5 py-2 text-[11px] text-red-300/90">整个文件会被删除。</div>
  }
  return (
    <div className="space-y-1.5">
      <DiffLines text={operation.old_text} sign="-" />
      <DiffLines text={operation.new_text} sign="+" />
    </div>
  )
}

/**
 * Review gate for a proposed patch.
 *
 * Patches used to be applied the moment a run finished, so the first time a user saw the
 * change was after it had already been written to the workspace. Nothing touches files
 * until 应用 is pressed here.
 */
export function PatchReview({
  patch,
  applying,
  error,
  onApply,
  onDiscard,
}: {
  patch: Patch
  applying: boolean
  error: string | null
  onApply: () => void
  onDiscard: () => void
}) {
  return (
    <section className="rounded-2xl border border-acid/25 bg-acid/[0.04] p-4" aria-label="待确认的代码补丁">
      <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-acid">
        {applying ? <LoaderCircle size={15} className="animate-spin" /> : <Check size={15} />}
        {applying ? '正在应用补丁…' : `代码补丁待确认 · ${patch.operations.length} 个文件`}
      </div>
      <p className="mb-3 text-[11px] text-slate-500">
        {applying ? '正在写入工作区' : '确认后才会写入工作区；应用后仍可通过快照回滚。'}
      </p>

      <div className="mb-3 space-y-1.5">
        {patch.operations.map((operation, index) => {
          const meta = operationMeta[operation.type]
          const Icon = meta.icon
          return (
            <details key={`${operation.path}-${index}`} open={index === 0} className="group rounded-xl border border-line/80 bg-black/20">
              <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2 text-[12px] text-slate-300">
                <Icon size={13} className={meta.tone} />
                <span className={`font-semibold ${meta.tone}`}>{meta.label}</span>
                <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-slate-400">{operation.path}</span>
                <span className="shrink-0 text-[10px] text-slate-600 group-open:hidden">展开</span>
              </summary>
              <div className="border-t border-line/70 p-2.5">
                <OperationBody operation={operation} />
              </div>
            </details>
          )
        })}
      </div>

      {error && <div className="mb-3 rounded-lg bg-red-400/10 px-3 py-2 text-xs text-red-300">{error}</div>}

      <div className="flex gap-2">
        <button
          onClick={onApply}
          disabled={applying}
          className="flex flex-1 items-center justify-center gap-2 rounded-lg bg-acid px-3 py-2.5 text-sm font-bold text-[#142008] disabled:opacity-50"
        >
          {applying ? <LoaderCircle size={14} className="animate-spin" /> : <Check size={14} />}
          {error ? '重试应用' : '应用补丁'}
        </button>
        <button
          onClick={onDiscard}
          disabled={applying}
          className="flex items-center justify-center gap-1.5 rounded-lg border border-line px-3 py-2.5 text-sm text-slate-400 hover:bg-white/[0.04] hover:text-slate-200 disabled:opacity-50"
        >
          <X size={14} /> 丢弃
        </button>
      </div>
    </section>
  )
}
