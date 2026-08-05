import {
  ArrowUp,
  AlertCircle,
  Bot,
  Check,
  CheckCircle2,
  ChevronRight,
  Circle,
  FileUp,
  GitFork,
  LoaderCircle,
  Square,
  X,
} from 'lucide-react'
import { FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import { roleMeta, type AgentOverview, type AgentStatus } from '../agentMeta'
import { streamAgent, streamTeam } from '../lib/api'
import { boundedConversationHistory, conversationContext, parseConversationFile } from '../lib/conversation'
import type { AgentEvent, AgentRole, AgentTask, ConversationRecordMessage, Patch } from '../types'
import { MarkdownContent } from './MarkdownContent'

type Message = {
  id: string
  turnId: string
  role: 'user' | 'assistant'
  content: string
  kind: 'message' | 'process'
  agentRole?: AgentRole
  taskId?: string
  imported?: boolean
  createdAt?: string
}

type Mode = 'team' | 'single'
type Activity = { label: string; role: AgentRole }

const id = () => Math.random().toString(36).slice(2)

const taskLabels: Record<string, string> = {
  leader_plan: '分析需求并选择合适的 Agent',
  product_spec: '梳理产品范围与验收标准',
  architecture: '设计技术架构与接口边界',
  ui_design: '设计界面结构与交互状态',
  implementation: '编写并生成增量代码补丁',
  qa_validation: '验证实现结果与回归风险',
}

function AgentAvatar({ role, compact = false }: { role: AgentRole; compact?: boolean }) {
  const meta = roleMeta[role]
  const Icon = meta.icon
  return (
    <span className={`grid shrink-0 place-items-center rounded-full border ${meta.avatar} ${meta.color} ${compact ? 'size-7' : 'size-9'}`} aria-hidden="true">
      <Icon size={compact ? 13 : 16} strokeWidth={2.1} />
    </span>
  )
}

const formatDuration = (ms: number) =>
  ms < 1000
    ? `${ms}ms`
    : ms < 60_000
      ? `${(ms / 1000).toFixed(1)}s`
      : `${Math.floor(ms / 60_000)}m${Math.round((ms % 60_000) / 1000)}s`

// The API stamps started_at/completed_at on every task transition; a running task is
// measured against the caller's clock tick so the elapsed time stays live.
const taskDuration = (task: AgentTask, now: number): number | null => {
  if (!task.started_at) return null
  const start = Date.parse(task.started_at)
  const end = task.completed_at ? Date.parse(task.completed_at) : now
  const elapsed = end - start
  return Number.isFinite(elapsed) && elapsed >= 0 ? elapsed : null
}

// Specialists can overlap in the DAG, so the run total is wall-clock span, not a sum.
const runDuration = (tasks: AgentTask[], now: number): number | null => {
  const starts = tasks.map((task) => task.started_at).filter((value): value is string => Boolean(value)).map(Date.parse)
  if (!starts.length) return null
  const start = Math.min(...starts)
  const end = tasks.every((task) => task.completed_at)
    ? Math.max(...tasks.map((task) => Date.parse(task.completed_at as string)))
    : now
  const elapsed = end - start
  return Number.isFinite(elapsed) && elapsed >= 0 ? elapsed : null
}

export function AgentPanel({
  projectId,
  active = true,
  initialMessages = [],
  initialPrompt,
  onInitialPromptConsumed,
  onConversationChange,
  onApply,
  onOverviewChange,
  onStreamingChange,
}: {
  projectId: string
  active?: boolean
  initialMessages?: ConversationRecordMessage[]
  initialPrompt?: string
  onInitialPromptConsumed?: () => void
  onConversationChange?: (messages: ConversationRecordMessage[]) => void
  onApply: (patch: Patch) => Promise<void>
  onOverviewChange?: (overview: AgentOverview) => void
  onStreamingChange?: (streaming: boolean) => void
}) {
  const welcomeTurn = useRef(id()).current
  const [mode, setMode] = useState<Mode>('team')
  const [messages, setMessages] = useState<Message[]>([
    {
      id: id(),
      turnId: welcomeTurn,
      role: 'assistant',
      kind: 'message',
      content: 'Describe the outcome you want. The Team Leader will choose only the specialists needed for this request.',
      agentRole: 'team_leader',
    },
    ...initialMessages.map((message) => ({
      id: message.id,
      turnId: message.id,
      role: message.role,
      kind: 'message' as const,
      content: message.content,
      agentRole: message.agent_role ?? undefined,
      createdAt: message.created_at,
    })),
  ])
  const [tasks, setTasks] = useState<AgentTask[]>([])
  const [taskRuns, setTaskRuns] = useState<Record<string, AgentTask[]>>({})
  const [prompt, setPrompt] = useState('')
  const [pendingPatch, setPendingPatch] = useState<Patch | null>(null)
  const [streaming, setStreaming] = useState(false)
  const [activity, setActivity] = useState<Activity | null>(null)
  const [applying, setApplying] = useState(false)
  const [applyError, setApplyError] = useState<string | null>(null)
  const [imported, setImported] = useState<{ name: string; context: string } | null>(null)
  const [importError, setImportError] = useState<string | null>(null)
  const [now, setNow] = useState(() => Date.now())
  const activeTurn = useRef<string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const scrollAnchor = useRef<HTMLDivElement>(null)
  const activeController = useRef<AbortController | null>(null)
  const applyingPatchKeys = useRef(new Set<string>())
  const pendingPatchRef = useRef<Patch | null>(null)
  const initialPromptSent = useRef(false)
  const messageTimestamps = useRef(new Map(initialMessages.map((message) => [message.id, message.created_at])))
  const persistedSignature = useRef<string | null>(
    JSON.stringify(initialMessages.map((message) => [message.id, message.role, message.content, message.agent_role ?? null])),
  )
  const deltaBuffer = useRef(new Map<string, { turnId: string; taskId: string; role: AgentRole; kind: Message['kind']; content: string }>())
  const flushTimer = useRef<number | null>(null)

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
    if (!active) return
    onOverviewChange?.({
      statuses: roleStatus,
      completedTasks: tasks.filter((task) => task.status === 'completed').length,
      totalTasks: tasks.length,
    })
  }, [active, onOverviewChange, roleStatus, tasks])

  useEffect(() => {
    if (!onConversationChange) return
    const persisted = messages
      .filter((message) => message.kind === 'message' && message.turnId !== welcomeTurn)
      .map((message) => {
        let createdAt = message.createdAt ?? messageTimestamps.current.get(message.id)
        if (!createdAt) {
          createdAt = new Date().toISOString()
          messageTimestamps.current.set(message.id, createdAt)
        }
        return {
          id: message.id,
          role: message.role,
          content: message.content,
          agent_role: message.agentRole ?? null,
          created_at: createdAt,
        }
      })
    // Reporting an unchanged transcript would bump the conversation's updated_at and
    // reorder the history sidebar, so merely opening a conversation must stay silent.
    const signature = JSON.stringify(persisted.map((message) => [message.id, message.role, message.content, message.agent_role]))
    if (signature === persistedSignature.current) return
    persistedSignature.current = signature
    onConversationChange(persisted)
  }, [messages, onConversationChange, welcomeTurn])

  useEffect(() => () => {
    activeController.current?.abort()
    if (flushTimer.current !== null) window.clearTimeout(flushTimer.current)
  }, [])

  useEffect(() => {
    onStreamingChange?.(streaming)
  }, [onStreamingChange, streaming])

  useEffect(() => {
    if (!streaming) {
      setNow(Date.now())
      return
    }
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [streaming])

  useEffect(() => {
    if (!active) return
    scrollAnchor.current?.scrollIntoView({ block: 'end', behavior: 'smooth' })
  }, [active, activity, messages, pendingPatch, tasks])

  const flushDeltas = () => {
    const buffered = [...deltaBuffer.current.values()]
    deltaBuffer.current.clear()
    flushTimer.current = null
    if (!buffered.length) return
    setMessages((current) => {
      const next = [...current]
      for (const item of buffered) {
        const index = next.findIndex((message) => message.turnId === item.turnId && message.taskId === item.taskId)
        if (index === -1) {
          next.push({ id: id(), turnId: item.turnId, role: 'assistant', content: item.content, kind: item.kind, agentRole: item.role, taskId: item.taskId })
        } else {
          next[index] = { ...next[index], content: next[index].content + item.content }
        }
      }
      return next
    })
  }

  const appendDelta = (
    taskId: string,
    role: AgentRole,
    delta: string,
    kind: Message['kind'],
  ) => {
    const turnId = activeTurn.current ?? id()
    const key = `${turnId}:${taskId}`
    const buffered = deltaBuffer.current.get(key)
    deltaBuffer.current.set(key, {
      turnId,
      taskId,
      role,
      kind,
      content: (buffered?.content ?? '') + delta,
    })
    if (flushTimer.current === null) {
      flushTimer.current = window.setTimeout(flushDeltas, 50)
    }
  }

  const applyPatch = async (patch: Patch) => {
    const patchKey = JSON.stringify(patch)
    if (applyingPatchKeys.current.has(patchKey)) return
    applyingPatchKeys.current.add(patchKey)
    setApplying(true)
    setApplyError(null)
    try {
      await onApply(patch)
      pendingPatchRef.current = null
      setPendingPatch((current) => current && JSON.stringify(current) === patchKey ? null : current)
      const turnId = activeTurn.current ?? id()
      setMessages((current) => [...current, {
        id: id(),
        turnId,
        role: 'assistant',
        kind: 'message',
        content: `代码补丁已自动应用，VFS 已创建版本 ${patch.base_version + 1} 快照。`,
        agentRole: 'team_leader',
      }])
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : 'Unable to apply patch'
      setApplyError(message)
      setPendingPatch(patch)
      const turnId = activeTurn.current ?? id()
      setMessages((current) => [...current, {
        id: id(),
        turnId,
        role: 'assistant',
        kind: 'message',
        content: `自动应用代码失败：${message}。项目文件没有改变，可以在补丁卡片中重试。`,
        agentRole: 'team_leader',
      }])
    } finally {
      applyingPatchKeys.current.delete(patchKey)
      setApplying(false)
    }
  }

  const handleTeamEvent = (incoming: AgentEvent) => {
    const turnId = activeTurn.current
    if (incoming.event === 'team.started') {
      setActivity({ label: 'Team Leader is analyzing the request and selecting specialists…', role: 'team_leader' })
    }
    if (incoming.event === 'task.created') {
      const task = incoming.data as unknown as AgentTask
      setTasks((current) => current.some((item) => item.id === task.id) ? current : [...current, task])
      if (turnId) setTaskRuns((current) => ({
        ...current,
        [turnId]: (current[turnId] ?? []).some((item) => item.id === task.id) ? current[turnId] : [...(current[turnId] ?? []), task],
      }))
    }
    if (incoming.event === 'task.status') {
      const task = incoming.data as unknown as AgentTask
      setTasks((current) => current.map((item) => item.id === task.id ? task : item))
      if (turnId) setTaskRuns((current) => ({
        ...current,
        [turnId]: (current[turnId] ?? []).map((item) => item.id === task.id ? task : item),
      }))
      if (task.status === 'running') {
        setActivity({ label: `${roleMeta[task.role].name} is working…`, role: task.role })
      }
    }
    if (incoming.event === 'agent.started') {
      const role = incoming.data.role as AgentRole
      setActivity({ label: `${roleMeta[role].name} is responding…`, role })
    }
    if (incoming.event === 'team.answer' && turnId) {
      setActivity(null)
      setMessages((current) => [...current, {
        id: id(),
        turnId,
        role: 'assistant',
        kind: 'message',
        content: String(incoming.data.content ?? ''),
        agentRole: incoming.data.role as AgentRole,
      }])
    }
    if (incoming.event === 'patch.proposed') {
      const patch = incoming.data as Patch
      pendingPatchRef.current = patch
      setPendingPatch(patch)
    }
    if (incoming.event === 'team.done' && pendingPatchRef.current) {
      void applyPatch(pendingPatchRef.current)
    }
    if (incoming.event === 'team.error' && turnId) {
      setActivity(null)
      setMessages((current) => [...current, { id: id(), turnId, role: 'assistant', kind: 'message', content: `Team error: ${incoming.data.message}`, agentRole: 'team_leader' }])
    }
  }

  const handleSingleEvent = (incoming: AgentEvent) => {
    const turnId = activeTurn.current
    if (incoming.event === 'message.delta') {
      setActivity({ label: 'Engineer is responding…', role: 'engineer' })
      appendDelta(`single-${turnId}`, 'engineer', String(incoming.data.delta ?? ''), 'message')
    }
    if (incoming.event === 'patch.proposed') {
      const patch = incoming.data as Patch
      pendingPatchRef.current = patch
      setPendingPatch(patch)
    }
    if (incoming.event === 'stream.done' && pendingPatchRef.current) {
      void applyPatch(pendingPatchRef.current)
    }
    if (incoming.event === 'stream.error' && turnId) {
      setActivity(null)
      setMessages((current) => [...current, { id: id(), turnId, role: 'assistant', kind: 'message', content: `Agent error: ${incoming.data.message}`, agentRole: 'engineer' }])
    }
  }

  const runPrompt = async (value: string) => {
    if (!value || streaming || applying) return
    const turnId = id()
    activeTurn.current = turnId
    setPrompt('')
    setTasks([])
    setTaskRuns((current) => ({ ...current, [turnId]: [] }))
    setPendingPatch(null)
    pendingPatchRef.current = null
    setApplyError(null)
    setMessages((current) => [
      ...current,
      { id: id(), turnId, role: 'user', content: value, kind: 'message' },
      ...(mode === 'team' ? [{ id: id(), turnId, role: 'assistant' as const, content: '', kind: 'process' as const, agentRole: 'team_leader' as const, taskId: 'workflow' }] : []),
    ])
    setStreaming(true)
    setActivity({
      label: mode === 'team' ? 'Connecting to Team Leader…' : 'Connecting to Engineer…',
      role: mode === 'team' ? 'team_leader' : 'engineer',
    })
    const controller = new AbortController()
    activeController.current = controller
    const history = boundedConversationHistory(
      messages
        .filter((message) => message.kind === 'message' && message.turnId !== welcomeTurn)
        .map((message) => ({ role: message.role, content: message.content })),
    )
    try {
      if (mode === 'team') await streamTeam(projectId, value, history, handleTeamEvent, controller.signal)
      else await streamAgent(projectId, value, history, handleSingleEvent, controller.signal)
    } catch (cause) {
      const aborted = cause instanceof DOMException && cause.name === 'AbortError'
      setMessages((current) => [...current, { id: id(), turnId, role: 'assistant', kind: 'message', content: aborted ? 'Generation stopped.' : cause instanceof Error ? cause.message : 'Agent request failed', agentRole: 'team_leader' }])
    } finally {
      if (activeController.current === controller) {
        activeController.current = null
        setActivity(null)
        setStreaming(false)
      }
    }
  }

  const submitPrompt = () => {
    const value = prompt.trim()
    if (value) void runPrompt(value)
  }

  const submit = (event: FormEvent) => {
    event.preventDefault()
    submitPrompt()
  }

  useEffect(() => {
    if (!initialPrompt || initialPromptSent.current) return
    initialPromptSent.current = true
    onInitialPromptConsumed?.()
    void runPrompt(initialPrompt)
    // The initial prompt belongs to this keyed conversation mount and must run once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const stop = () => activeController.current?.abort()

  const retryApply = () => {
    if (pendingPatch) void applyPatch(pendingPatch)
  }

  const importConversation = async (file: File | undefined) => {
    if (!file) return
    setImportError(null)
    try {
      if (file.size > 2_000_000) throw new Error('Conversation file must be smaller than 2 MB')
      const parsed = parseConversationFile(file.name, await file.text())
      const turnId = `import-${id()}`
      setMessages((current) => [
        ...current,
        ...parsed.map((message) => ({
          id: id(),
          turnId,
          role: message.role,
          content: message.content,
          kind: 'message' as const,
          imported: true,
        })),
      ])
      setImported({ name: file.name, context: conversationContext(parsed) })
    } catch (cause) {
      setImportError(cause instanceof Error ? cause.message : 'Could not read conversation file')
    } finally {
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  const renderMessage = (message: Message, index: number) => {
    if (message.kind === 'process') {
      const alreadyRendered = messages.slice(0, index).some((item) => item.turnId === message.turnId && item.kind === 'process')
      if (alreadyRendered) return null
      const running = streaming && activeTurn.current === message.turnId
      const runTasks = taskRuns[message.turnId] ?? []
      const completed = runTasks.filter((task) => task.status === 'completed').length
      const steps: AgentTask[] = runTasks.length ? runTasks : [{ id: 'leader_plan', title: 'Route request', role: 'team_leader', dependencies: [], status: running ? 'running' : 'completed' }]
      const total = runDuration(steps, now)
      return (
        <details key={`process-${message.turnId}`} className="group mr-2 rounded-xl border border-line/80 bg-black/15">
          <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 text-[12px] font-medium text-slate-400 hover:text-slate-200">
            {running ? <LoaderCircle size={14} className="animate-spin text-violet" /> : <CheckCircle2 size={14} className="text-acid" />}
            <span>{running ? `正在处理 · ${completed}/${steps.length} 步` : `已处理 ${steps.length} 步`}</span>
            {total !== null && <span className="font-mono text-[11px] text-slate-500">共 {formatDuration(total)}</span>}
            <ChevronRight size={14} className="ml-auto transition-transform group-open:rotate-90" />
          </summary>
          <div className="border-t border-line/70 px-3 py-2.5">
            {steps.map((task, stepIndex) => {
              const meta = roleMeta[task.role]
              const StatusIcon = task.status === 'completed' ? CheckCircle2 : task.status === 'failed' ? AlertCircle : Circle
              const duration = taskDuration(task, now)
              return (
                <div key={task.id} className="relative flex items-start gap-3 py-2.5">
                  {stepIndex < steps.length - 1 && <span className="absolute left-[13px] top-9 h-[calc(100%-20px)] border-l border-dashed border-line" />}
                  <AgentAvatar role={task.role} compact />
                  <div className="min-w-0 flex-1 pt-0.5">
                    <div className="flex items-center gap-2">
                      <span className={`text-[11px] font-semibold ${meta.color}`}>{meta.name}</span>
                      <StatusIcon size={12} className={task.status === 'completed' ? 'text-acid' : task.status === 'failed' ? 'text-red-300' : task.status === 'running' ? 'animate-pulse text-violet' : 'text-slate-600'} />
                      {duration !== null && <span className="font-mono text-[10px] text-slate-500" title="思考时间">{formatDuration(duration)}</span>}
                    </div>
                    <div className="mt-1 text-[13px] leading-5 text-slate-400">{taskLabels[task.id] ?? task.title}</div>
                  </div>
                </div>
              )
            })}
          </div>
        </details>
      )
    }

    if (message.role === 'user') {
      return <div key={message.id} className="ml-8 rounded-2xl rounded-br-md bg-violet/15 p-3.5 text-slate-200"><MarkdownContent value={message.content} /></div>
    }
    const agentRole = message.agentRole ?? 'team_leader'
    const agentMeta = roleMeta[agentRole]
    return (
      <div key={message.id} className="mr-2 flex items-start gap-3">
        <AgentAvatar role={agentRole} />
        <div className="min-w-0 flex-1">
          <div className="mb-1.5 flex items-center gap-2">
            <span className={`text-[12px] font-semibold ${agentMeta.color}`}>{agentMeta.name}</span>
            {message.imported && <span className="rounded bg-white/5 px-1.5 py-0.5 text-[10px] text-slate-500">imported</span>}
          </div>
          <div className="rounded-2xl rounded-tl-md border border-line/70 bg-white/[0.025] p-3.5">
            <MarkdownContent value={message.content} />
          </div>
        </div>
      </div>
    )
  }

  return (
    <aside className="relative z-20 flex h-full min-h-0 min-w-0 flex-col overflow-hidden border-r border-line bg-panel">
      <header className="border-b border-line px-4 py-3">
        <div className="flex items-center gap-2.5">
          <span className="grid size-8 place-items-center rounded-lg bg-violet/15 text-violet"><Bot size={17} /></span>
          <div><div className="text-sm font-semibold">Agent Studio</div><div className="text-[11px] text-slate-500">Adaptive team conversation</div></div>
          <div className="ml-auto flex rounded-lg bg-ink p-0.5 text-[11px]">
            <button onClick={() => setMode('team')} className={`rounded-md px-2.5 py-1.5 ${mode === 'team' ? 'bg-white/[0.08] text-white' : 'text-slate-500'}`}><GitFork size={11} className="mr-1 inline" /> Team</button>
            <button onClick={() => setMode('single')} className={`rounded-md px-2.5 py-1.5 ${mode === 'single' ? 'bg-white/[0.08] text-white' : 'text-slate-500'}`}><Bot size={11} className="mr-1 inline" /> Single</button>
          </div>
          <button onClick={() => fileInput.current?.click()} className="grid size-8 place-items-center rounded-lg text-slate-500 hover:bg-white/5 hover:text-slate-200" title="Import a local conversation file" aria-label="Import conversation"><FileUp size={15} /></button>
          <input ref={fileInput} type="file" accept=".json,.jsonl,.md,.txt" className="hidden" onChange={(event) => void importConversation(event.target.files?.[0])} />
        </div>
        {imported && (
          <div className="mt-2.5 flex items-center gap-2 rounded-lg border border-violet/20 bg-violet/[0.06] px-2.5 py-2 text-[11px] text-slate-400">
            <FileUp size={12} className="text-violet" /><span className="min-w-0 flex-1 truncate">Using {imported.name} as conversation context</span>
            <button onClick={() => setImported(null)} className="text-slate-500 hover:text-slate-200" aria-label="Remove imported conversation"><X size={12} /></button>
          </div>
        )}
        {importError && <div className="mt-2 text-[11px] text-red-300">{importError}</div>}
      </header>

      <div className="scrollbar-thin flex-1 space-y-3.5 overflow-y-auto p-4">
        {messages.map(renderMessage)}

        {pendingPatch && (
          <div className="rounded-2xl border border-acid/20 bg-acid/[0.04] p-4">
            <div className="mb-2.5 flex items-center gap-2 text-sm font-semibold text-acid">{applying ? <LoaderCircle size={15} className="animate-spin" /> : <Check size={15} />} {applying ? '正在自动应用代码…' : applyError ? '自动应用失败' : '代码补丁已生成'}</div>
            <div className="mb-3 space-y-1.5 font-mono text-[11px] text-slate-400">
              {pendingPatch.operations.map((operation, index) => <div key={`${operation.path}-${index}`}>{operation.type.toUpperCase()} · {operation.path}</div>)}
            </div>
            {applyError && <div className="mb-3 rounded-lg bg-red-400/10 px-3 py-2 text-xs text-red-300">{applyError}</div>}
            {applyError && <button onClick={retryApply} disabled={applying} className="flex w-full items-center justify-center gap-2 rounded-lg bg-acid px-3 py-2.5 text-sm font-bold text-[#142008] disabled:opacity-50">重试应用</button>}
          </div>
        )}
        {streaming && activity && (
          <div className="mr-2 flex items-center gap-2.5 rounded-xl border border-violet/20 bg-violet/[0.06] px-3.5 py-3 text-sm text-slate-300" role="status" aria-live="polite">
            <AgentAvatar role={activity.role} compact />
            <span className="min-w-0 flex-1"><strong className={roleMeta[activity.role].color}>{roleMeta[activity.role].name}</strong><span className="ml-2">{activity.label}</span></span>
            <LoaderCircle size={14} className="shrink-0 animate-spin text-violet" />
          </div>
        )}
        <div ref={scrollAnchor} aria-hidden="true" />
      </div>

      <form onSubmit={submit} className="border-t border-line p-4">
        <div className="rounded-xl border border-line bg-ink p-2.5 focus-within:border-violet/60">
          <textarea value={prompt} maxLength={17_000} onChange={(event) => setPrompt(event.target.value)} onKeyDown={(event) => { if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return; event.preventDefault(); submitPrompt() }} rows={3} placeholder={mode === 'team' ? 'Describe the outcome; TL will route the work…' : 'Describe a focused code change…'} className="w-full resize-none bg-transparent px-1 text-[15px] leading-6 text-slate-200 outline-none placeholder:text-slate-600" />
          <div className="flex items-center justify-between px-1"><span className="text-[11px] text-slate-600">Enter to send · Shift+Enter for newline</span><button type="button" onClick={() => streaming ? stop() : submitPrompt()} disabled={applying || (!streaming && !prompt.trim())} className="grid size-8 place-items-center rounded-lg bg-violet text-white disabled:opacity-30" aria-label={streaming ? 'Stop generation' : 'Send prompt'} title={streaming ? 'Stop generation' : undefined}>{streaming ? <Square size={13} fill="currentColor" /> : <ArrowUp size={16} />}</button></div>
        </div>
      </form>
    </aside>
  )
}
