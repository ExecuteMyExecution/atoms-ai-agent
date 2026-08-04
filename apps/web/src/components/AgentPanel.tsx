import {
  ArrowUp,
  Bot,
  Check,
  ClipboardCheck,
  Code2,
  Crown,
  GitFork,
  LoaderCircle,
  Network,
  Palette,
  Waypoints,
} from 'lucide-react'
import { FormEvent, useEffect, useMemo, useState } from 'react'
import { streamAgent, streamTeam } from '../lib/api'
import type { AgentEvent, AgentRole, AgentTask, Patch } from '../types'

type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
  agentRole?: AgentRole
  taskId?: string
}

type Mode = 'team' | 'single'
export type AgentStatus = 'idle' | 'running' | 'completed' | 'failed'
export type AgentOverview = {
  statuses: Record<AgentRole, AgentStatus>
  completedTasks: number
  totalTasks: number
}

export const roleMeta: Record<AgentRole, { name: string; short: string; icon: typeof Crown; color: string }> = {
  team_leader: { name: 'Team Leader', short: 'Lead', icon: Crown, color: 'text-violet' },
  product_manager: { name: 'Product Manager', short: 'PM', icon: Waypoints, color: 'text-amber-300' },
  architect: { name: 'Architect', short: 'Arch', icon: Network, color: 'text-cyan-300' },
  ui_designer: { name: 'UI/UX Designer', short: 'UI/UX', icon: Palette, color: 'text-pink-300' },
  engineer: { name: 'Engineer', short: 'Eng', icon: Code2, color: 'text-acid' },
  qa_engineer: { name: 'QA Engineer', short: 'QA', icon: ClipboardCheck, color: 'text-blue-300' },
}

const id = () => Math.random().toString(36).slice(2)

export function AgentPanel({ projectId, onApply, onOverviewChange }: { projectId: string; onApply: (patch: Patch) => Promise<void>; onOverviewChange?: (overview: AgentOverview) => void }) {
  const [mode, setMode] = useState<Mode>('team')
  const [messages, setMessages] = useState<Message[]>([
    { id: id(), role: 'assistant', content: 'Describe the outcome. The six-agent team will plan, design the architecture and experience, implement, validate, and review one safe patch.', agentRole: 'team_leader' },
  ])
  const [tasks, setTasks] = useState<AgentTask[]>([])
  const [prompt, setPrompt] = useState('')
  const [pendingPatch, setPendingPatch] = useState<Patch | null>(null)
  const [streaming, setStreaming] = useState(false)
  const [applying, setApplying] = useState(false)

  const roleStatus = useMemo(() => {
    const result = {} as Record<AgentRole, AgentStatus>
    ;(Object.keys(roleMeta) as AgentRole[]).forEach((role) => {
      const roleTasks = tasks.filter((task) => task.role === role)
      result[role] = roleTasks.some((task) => task.status === 'running')
        ? 'running'
        : roleTasks.some((task) => task.status === 'failed')
          ? 'failed'
          : roleTasks.length > 0 && roleTasks.every((task) => task.status === 'completed')
            ? 'completed'
            : 'idle'
    })
    return result
  }, [tasks])

  useEffect(() => {
    onOverviewChange?.({
      statuses: roleStatus,
      completedTasks: tasks.filter((task) => task.status === 'completed').length,
      totalTasks: tasks.length,
    })
  }, [onOverviewChange, roleStatus, tasks])

  const appendDelta = (taskId: string, role: AgentRole, delta: string) => {
    setMessages((current) => {
      const index = current.findIndex((message) => message.taskId === taskId)
      if (index === -1) return [...current, { id: id(), role: 'assistant', content: delta, agentRole: role, taskId }]
      const next = [...current]
      next[index] = { ...next[index], content: next[index].content + delta }
      return next
    })
  }

  const handleTeamEvent = (incoming: AgentEvent) => {
    if (incoming.event === 'task.created') setTasks((current) => [...current, incoming.data as unknown as AgentTask])
    if (incoming.event === 'task.status') {
      const task = incoming.data as unknown as AgentTask
      setTasks((current) => current.map((item) => item.id === task.id ? task : item))
    }
    if (incoming.event === 'agent.message.delta') {
      appendDelta(String(incoming.data.task_id), incoming.data.role as AgentRole, String(incoming.data.delta ?? ''))
    }
    if (incoming.event === 'patch.proposed') setPendingPatch(incoming.data as Patch)
    if (incoming.event === 'team.error') {
      setMessages((current) => [...current, { id: id(), role: 'assistant', content: `Team error: ${incoming.data.message}`, agentRole: 'team_leader' }])
    }
  }

  const handleSingleEvent = (incoming: AgentEvent) => {
    if (incoming.event === 'message.delta') appendDelta('single-agent', 'engineer', String(incoming.data.delta ?? ''))
    if (incoming.event === 'patch.proposed') setPendingPatch(incoming.data as Patch)
    if (incoming.event === 'stream.error') {
      setMessages((current) => [...current, { id: id(), role: 'assistant', content: `Agent error: ${incoming.data.message}`, agentRole: 'engineer' }])
    }
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const value = prompt.trim()
    if (!value || streaming) return
    setPrompt('')
    setTasks([])
    setPendingPatch(null)
    setMessages((current) => [...current, { id: id(), role: 'user', content: value }])
    setStreaming(true)
    try {
      if (mode === 'team') await streamTeam(projectId, value, handleTeamEvent)
      else await streamAgent(projectId, value, handleSingleEvent)
    } catch (cause) {
      setMessages((current) => [...current, { id: id(), role: 'assistant', content: cause instanceof Error ? cause.message : 'Agent request failed', agentRole: 'team_leader' }])
    } finally {
      setStreaming(false)
    }
  }

  const apply = async () => {
    if (!pendingPatch) return
    setApplying(true)
    try {
      await onApply(pendingPatch)
      setPendingPatch(null)
      setMessages((current) => [...current, { id: id(), role: 'assistant', content: 'Patch applied. The shared VFS created a new snapshot.', agentRole: 'team_leader' }])
    } finally {
      setApplying(false)
    }
  }

  return (
    <aside className="relative z-20 flex h-full min-h-0 min-w-0 flex-col overflow-hidden border-r border-line bg-panel">
      <header className="border-b border-line px-3 py-2.5">
        <div className="flex items-center gap-2">
          <span className="grid size-7 place-items-center rounded-lg bg-violet/15 text-violet"><Bot size={15} /></span>
          <div><div className="text-xs font-semibold">Agent Studio</div><div className="text-[10px] text-slate-500">Conversation</div></div>
          <div className="ml-auto flex rounded-lg bg-ink p-0.5 text-[9px]">
            <button onClick={() => setMode('team')} className={`rounded-md px-2 py-1.5 ${mode === 'team' ? 'bg-white/[0.08] text-white' : 'text-slate-500'}`}><GitFork size={10} className="mr-1 inline" /> Team</button>
            <button onClick={() => setMode('single')} className={`rounded-md px-2 py-1.5 ${mode === 'single' ? 'bg-white/[0.08] text-white' : 'text-slate-500'}`}><Bot size={10} className="mr-1 inline" /> Single</button>
          </div>
          <span className="ml-1 size-1.5 rounded-full bg-acid shadow-[0_0_8px_#b6ff6a]" title="online" />
        </div>
      </header>

      <div className="scrollbar-thin flex-1 space-y-3 overflow-y-auto p-3">
        {messages.map((message) => {
          const content = message.content.split('```atoms-patch')[0].trim()
          const meta = message.agentRole ? roleMeta[message.agentRole] : null
          return (
            <div key={message.id} className={message.role === 'user' ? 'ml-6 rounded-2xl rounded-br-md bg-violet/15 p-3 text-sm text-slate-200' : 'mr-1 rounded-xl border border-transparent bg-white/[0.015] p-2.5 text-xs leading-5 text-slate-300'}>
              {meta && <div className={`mb-1 flex items-center gap-1 text-[9px] font-semibold uppercase tracking-wide ${meta.color}`}><meta.icon size={10} /> {meta.name}</div>}
              {content || (streaming ? 'Thinking...' : '')}
            </div>
          )
        })}

        {pendingPatch && (
          <div className="rounded-2xl border border-acid/20 bg-acid/[0.04] p-3">
            <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-acid"><Check size={13} /> Team patch ready</div>
            <div className="mb-3 space-y-1 font-mono text-[10px] text-slate-400">
              {pendingPatch.operations.map((operation, index) => <div key={`${operation.path}-${index}`}>{operation.type.toUpperCase()} · {operation.path}</div>)}
            </div>
            <button onClick={apply} disabled={applying} className="flex w-full items-center justify-center gap-2 rounded-lg bg-acid px-3 py-2 text-xs font-bold text-[#142008] disabled:opacity-50">
              {applying && <LoaderCircle size={13} className="animate-spin" />} Apply reviewed patch
            </button>
          </div>
        )}
      </div>

      <form onSubmit={submit} className="border-t border-line p-3">
        <div className="rounded-xl border border-line bg-ink p-2 focus-within:border-violet/60">
          <textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} rows={3} placeholder={mode === 'team' ? 'Give the team a product goal...' : 'Describe a code change...'} className="w-full resize-none bg-transparent px-1 text-sm text-slate-200 outline-none placeholder:text-slate-600" />
          <div className="flex items-center justify-between px-1"><span className="text-[10px] text-slate-600">Enter to send · Shift+Enter for newline</span><button disabled={streaming || !prompt.trim()} className="grid size-7 place-items-center rounded-lg bg-violet text-white disabled:opacity-30" aria-label="Send prompt">{streaming ? <LoaderCircle size={14} className="animate-spin" /> : <ArrowUp size={15} />}</button></div>
        </div>
      </form>
    </aside>
  )
}
