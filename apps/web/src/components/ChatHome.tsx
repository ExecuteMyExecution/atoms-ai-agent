import { ArrowUp, Sparkles } from 'lucide-react'
import { FormEvent, useState } from 'react'
import type { ConversationRecord } from '../types'
import { ConversationSidebar } from './ConversationSidebar'

const suggestions = [
  '帮我设计并实现一个产品落地页',
  '检查当前项目并修复最重要的问题',
  '为现有页面补充登录和用户系统',
]

export function ChatHome({
  conversations,
  loading,
  starting,
  deletingConversationId,
  onStart,
  onOpen,
  onDelete,
}: {
  conversations: ConversationRecord[]
  loading: boolean
  starting: boolean
  deletingConversationId?: string | null
  onStart: (prompt: string) => Promise<void>
  onOpen: (conversation: ConversationRecord) => void
  onDelete: (conversation: ConversationRecord) => void
}) {
  const [prompt, setPrompt] = useState('')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const value = prompt.trim()
    if (!value || starting) return
    void onStart(value)
  }

  return (
    <main className="grid h-dvh min-h-0 grid-cols-[260px_minmax(0,1fr)] overflow-hidden bg-ink text-slate-100 max-md:grid-cols-1">
      <ConversationSidebar conversations={conversations} loading={loading} deletingConversationId={deletingConversationId} onHome={() => setPrompt('')} onNew={() => setPrompt('')} onOpen={onOpen} onDelete={onDelete} />

      <section className="relative flex min-h-0 flex-col overflow-y-auto">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_34%,rgba(140,124,255,.10),transparent_36%)]" />
        <div className="relative mx-auto flex min-h-full w-full max-w-3xl flex-col justify-center px-6 py-12">
          <div className="mb-9 text-center">
            <span className="mx-auto mb-5 grid size-12 place-items-center rounded-2xl border border-violet/20 bg-violet/10 text-violet"><Sparkles size={22} /></span>
            <h1 className="text-3xl font-semibold tracking-[-.035em] text-slate-100 sm:text-4xl">今天想构建什么？</h1>
            <p className="mt-3 text-sm text-slate-500">描述目标，Team Leader 会选择合适的 Agent 规划、实现并验证。</p>
          </div>

          <form onSubmit={submit} className="rounded-2xl border border-line bg-panel/95 p-3 shadow-[0_24px_80px_#0008] focus-within:border-violet/50">
            <textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} rows={4} maxLength={17_000} autoFocus placeholder="告诉 Atoms 你想设计、修改或构建什么…" className="w-full resize-none bg-transparent px-2 py-1 text-[16px] leading-7 text-slate-200 outline-none placeholder:text-slate-600" />
            <div className="flex items-center justify-between px-1 pt-2">
              <span className="text-[11px] text-slate-600">Enter 发送 · Shift+Enter 换行</span>
              <button disabled={!prompt.trim() || starting} className="grid size-9 place-items-center rounded-xl bg-violet text-white shadow-[0_8px_24px_rgba(140,124,255,.25)] disabled:opacity-30" aria-label="开始对话">
                <ArrowUp size={17} />
              </button>
            </div>
          </form>

          <div className="mt-5 flex flex-wrap justify-center gap-2">
            {suggestions.map((suggestion) => <button key={suggestion} onClick={() => setPrompt(suggestion)} className="rounded-full border border-line bg-white/[0.018] px-3 py-2 text-xs text-slate-500 hover:border-violet/30 hover:text-slate-300">{suggestion}</button>)}
          </div>
        </div>
      </section>
    </main>
  )
}
