import { Clock3, MessageSquare, Plus, Sparkles } from 'lucide-react'
import type { ConversationRecord } from '../types'

export function ConversationSidebar({
  conversations,
  loading,
  activeConversationId,
  onHome,
  onNew,
  onOpen,
}: {
  conversations: ConversationRecord[]
  loading: boolean
  activeConversationId?: string | null
  onHome: () => void
  onNew: () => void
  onOpen: (conversation: ConversationRecord) => void
}) {
  return (
    <aside className="flex min-h-0 flex-col border-r border-line bg-[#0b0e13] max-md:hidden">
      <button onClick={onHome} className="flex h-14 w-full items-center gap-2.5 px-4 text-left hover:bg-white/[0.025]" title="返回首页" aria-label="返回首页">
        <span className="grid size-8 place-items-center rounded-xl bg-acid text-ink"><Sparkles size={17} strokeWidth={2.5} /></span>
        <span className="text-[15px] font-bold tracking-tight text-slate-100">atoms</span>
      </button>

      <div className="px-3 pb-3">
        <button onClick={onNew} className="flex w-full items-center gap-2 rounded-xl border border-line bg-white/[0.025] px-3 py-2.5 text-left text-sm text-slate-300 hover:bg-white/[0.05]">
          <Plus size={15} className="text-acid" /> 新对话
        </button>
      </div>

      <div className="px-4 pb-2 text-[11px] font-semibold uppercase tracking-[.14em] text-slate-600">历史聊天</div>
      <div className="scrollbar-thin min-h-0 flex-1 space-y-1 overflow-y-auto px-2 pb-4">
        {loading && <div className="px-3 py-4 text-xs text-slate-600">正在加载记录…</div>}
        {!loading && conversations.length === 0 && <div className="px-3 py-4 text-xs leading-5 text-slate-600">还没有历史聊天。开始一次对话后会保存在这里。</div>}
        {conversations.map((conversation) => {
          const active = conversation.id === activeConversationId
          return (
            <button
              key={conversation.id}
              onClick={() => onOpen(conversation)}
              className={`group flex w-full items-start gap-2.5 rounded-lg px-3 py-2.5 text-left transition-colors ${active ? 'bg-violet/10' : 'hover:bg-white/[0.045]'}`}
              aria-current={active ? 'page' : undefined}
            >
              <MessageSquare size={14} className={`mt-0.5 shrink-0 ${active ? 'text-violet' : 'text-slate-600 group-hover:text-violet'}`} />
              <span className="min-w-0 flex-1">
                <span className={`block truncate text-[13px] ${active ? 'text-slate-100' : 'text-slate-300'}`}>{conversation.title}</span>
                <span className="mt-1 flex items-center gap-1 text-[10px] text-slate-600"><Clock3 size={10} />{new Date(conversation.updated_at).toLocaleDateString('zh-CN')}</span>
              </span>
            </button>
          )
        })}
      </div>
    </aside>
  )
}
