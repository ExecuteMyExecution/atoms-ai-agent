import { Check, Clock3, LoaderCircle, MessageSquare, PanelLeftClose, PanelLeftOpen, Plus, Sparkles, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import type { ConversationRecord } from '../types'

const COLLAPSE_KEY = 'atoms.sidebar.collapsed'

// The sidebar remounts when the app switches between home and a conversation, so the
// collapsed choice lives in localStorage instead of a parent component's state.
const readCollapsed = () => {
  try {
    return window.localStorage.getItem(COLLAPSE_KEY) === '1'
  } catch {
    return false
  }
}

const writeCollapsed = (collapsed: boolean) => {
  try {
    window.localStorage.setItem(COLLAPSE_KEY, collapsed ? '1' : '0')
  } catch {
    // A blocked storage quota must not break the toggle.
  }
}

export function ConversationSidebar({
  conversations,
  loading,
  activeConversationId,
  deletingConversationId,
  runningConversationIds = [],
  onHome,
  onNew,
  onOpen,
  onDelete,
}: {
  conversations: ConversationRecord[]
  loading: boolean
  activeConversationId?: string | null
  deletingConversationId?: string | null
  runningConversationIds?: string[]
  onHome: () => void
  onNew: () => void
  onOpen: (conversation: ConversationRecord) => void
  onDelete: (conversation: ConversationRecord) => void
}) {
  // Deletion is irreversible, so the trash icon only arms the row; a second click confirms.
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null)
  const [collapsed, setCollapsed] = useState(readCollapsed)

  const toggleCollapsed = () => setCollapsed((value) => {
    writeCollapsed(!value)
    return !value
  })

  if (collapsed) {
    return (
      <aside className="flex w-14 min-h-0 flex-col items-center border-r border-line bg-[#0b0e13] max-md:hidden">
        <button onClick={onHome} className="grid h-14 w-full place-items-center hover:bg-white/[0.025]" title="返回首页" aria-label="返回首页">
          <span className="grid size-8 place-items-center rounded-xl bg-acid text-ink"><Sparkles size={17} strokeWidth={2.5} /></span>
        </button>
        <button onClick={toggleCollapsed} className="grid size-9 place-items-center rounded-lg text-slate-400 hover:bg-white/[0.06] hover:text-slate-200" title="展开侧边栏" aria-label="展开侧边栏" aria-expanded={false}>
          <PanelLeftOpen size={16} />
        </button>
        <button onClick={onNew} className="mt-2 grid size-9 place-items-center rounded-lg text-acid hover:bg-white/[0.06]" title="新对话" aria-label="新对话">
          <Plus size={17} />
        </button>
      </aside>
    )
  }

  return (
    <aside className="flex w-[260px] min-h-0 flex-col border-r border-line bg-[#0b0e13] max-md:hidden">
      <div className="flex h-14 items-center">
        <button onClick={onHome} className="flex h-full min-w-0 flex-1 items-center gap-2.5 px-4 text-left hover:bg-white/[0.025]" title="返回首页" aria-label="返回首页">
          <span className="grid size-8 place-items-center rounded-xl bg-acid text-ink"><Sparkles size={17} strokeWidth={2.5} /></span>
          <span className="text-[15px] font-bold tracking-tight text-slate-100">atoms</span>
        </button>
        <button onClick={toggleCollapsed} className="mr-2 grid size-8 shrink-0 place-items-center rounded-lg text-slate-400 hover:bg-white/[0.06] hover:text-slate-200" title="折叠侧边栏" aria-label="折叠侧边栏" aria-expanded>
          <PanelLeftClose size={16} />
        </button>
      </div>

      <div className="px-3 pb-3">
        <button onClick={onNew} className="flex w-full items-center gap-2 rounded-xl border border-line bg-white/[0.025] px-3 py-2.5 text-left text-sm text-slate-300 hover:bg-white/[0.05]">
          <Plus size={15} className="text-acid" /> 新对话
        </button>
      </div>

      <div className="px-4 pb-2 text-[11px] font-semibold uppercase tracking-[.14em] text-slate-400">历史聊天</div>
      <div className="scrollbar-thin min-h-0 flex-1 space-y-1 overflow-y-auto px-2 pb-4">
        {loading && <div className="px-3 py-4 text-xs text-slate-400">正在加载记录…</div>}
        {!loading && conversations.length === 0 && <div className="px-3 py-4 text-xs leading-5 text-slate-400">还没有历史聊天。开始一次对话后会保存在这里。</div>}
        {conversations.map((conversation) => {
          const active = conversation.id === activeConversationId
          const pending = conversation.id === pendingDeleteId
          const deleting = conversation.id === deletingConversationId
          const running = runningConversationIds.includes(conversation.id)
          return (
            <div
              key={conversation.id}
              className={`group flex items-start rounded-lg transition-colors ${active ? 'bg-violet/10' : 'hover:bg-white/[0.045]'} ${deleting ? 'opacity-40' : ''}`}
            >
              <button
                onClick={() => { setPendingDeleteId(null); onOpen(conversation) }}
                disabled={deleting}
                className="flex min-w-0 flex-1 items-start gap-2.5 px-3 py-2.5 text-left"
                aria-current={active ? 'page' : undefined}
              >
                {running
                  ? <LoaderCircle size={14} className="mt-0.5 shrink-0 animate-spin text-violet" aria-label="正在处理" />
                  : deleting
                    ? <LoaderCircle size={14} className="mt-0.5 shrink-0 animate-spin text-red-300" aria-label="正在删除" />
                    : <MessageSquare size={14} className={`mt-0.5 shrink-0 ${active ? 'text-violet' : 'text-slate-400 group-hover:text-violet'}`} />}
                <span className="min-w-0 flex-1">
                  <span className={`block truncate text-[13px] ${active ? 'text-slate-100' : 'text-slate-300'}`}>{conversation.title}</span>
                  {/* Date alone made every conversation from today look identical. */}
                  <span className="mt-1 flex items-center gap-1 text-[10px] text-slate-400">
                    <Clock3 size={10} />
                    {deleting ? '正在删除…' : new Date(conversation.updated_at).toLocaleString('zh-CN', {
                      month: 'numeric',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </span>
                </span>
              </button>

              <span className="flex shrink-0 items-center gap-0.5 self-center pr-1.5">
                {pending ? (
                  <>
                    <button
                      onClick={() => { setPendingDeleteId(null); onDelete(conversation) }}
                      disabled={deleting}
                      className="grid size-7 place-items-center rounded-md text-red-300 hover:bg-red-400/15"
                      title="确认删除"
                      aria-label={`确认删除对话「${conversation.title}」`}
                    >
                      <Check size={14} />
                    </button>
                    <button
                      onClick={() => setPendingDeleteId(null)}
                      className="grid size-7 place-items-center rounded-md text-slate-400 hover:bg-white/[0.06] hover:text-slate-300"
                      title="取消"
                      aria-label="取消删除"
                    >
                      <X size={14} />
                    </button>
                  </>
                ) : (
                  <button
                    onClick={() => setPendingDeleteId(conversation.id)}
                    disabled={deleting}
                    className="grid size-7 place-items-center rounded-md text-slate-400 hover:bg-white/[0.06] hover:text-red-300"
                    title="删除对话"
                    aria-label={`删除对话「${conversation.title}」`}
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </span>
            </div>
          )
        })}
      </div>
    </aside>
  )
}
