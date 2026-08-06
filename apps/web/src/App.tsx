import { Box, CloudUpload, Code2, Coins, Eye, GitBranch, LoaderCircle, PanelBottom, Play, Save, ShieldCheck, Sparkles, Square, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { roleMeta, type AgentOverview } from './agentMeta'
import { AgentPanel } from './components/AgentPanel'
import { ChatHome } from './components/ChatHome'
import { CodeEditor } from './components/CodeEditor'
import { ConversationSidebar } from './components/ConversationSidebar'
import { FileTree } from './components/FileTree'
import { Preview } from './components/Preview'
import { SnapshotList } from './components/SnapshotList'
import { TerminalPanel } from './components/TerminalPanel'
import { Toasts } from './components/Toasts'
import { useProject } from './state/useProject'
import { useResizablePanel } from './state/useResizablePanel'
import { useToasts } from './state/useToasts'
import { api } from './lib/api'
import { isRepairJobTerminal } from './lib/repair'
import { previewBlockers, resolveEntry } from './lib/preview'
import { nextMountedConversations } from './lib/panels'
import type { AgentRole, BuildRepairJob, BuildRepairRun, ConversationRecord, ConversationRecordMessage, Deployment, Patch, PatchOperation, UsageSummary } from './types'

type WorkspacePanel = 'code' | 'preview' | null

const idleStatuses = Object.fromEntries(
  (Object.keys(roleMeta) as AgentRole[]).map((role) => [role, 'idle']),
) as AgentOverview['statuses']

const statusDot = {
  idle: 'bg-slate-700',
  running: 'bg-violet shadow-[0_0_7px_#8c7cff]',
  completed: 'bg-acid',
  failed: 'bg-red-400',
}

const statusLabel = {
  idle: '空闲',
  running: '进行中',
  completed: '已完成',
  failed: '失败',
}

const compactNumber = (value: number) => value >= 1_000_000 ? `${(value / 1_000_000).toFixed(1)}m` : value >= 1_000 ? `${(value / 1_000).toFixed(1)}k` : String(value)


const byRecency = (left: ConversationRecord, right: ConversationRecord) => right.updated_at.localeCompare(left.updated_at)


export default function App() {
  const [terminalOpen, setTerminalOpen] = useState(true)
  const [agentOverview, setAgentOverview] = useState<AgentOverview>({
    statuses: idleStatuses,
    completedTasks: 0,
    totalTasks: 0,
  })
  const [usage, setUsage] = useState<UsageSummary | null>(null)
  const [deployment, setDeployment] = useState<Deployment | null>(null)
  const [deploying, setDeploying] = useState(false)
  const [repairing, setRepairing] = useState(false)
  const [repairJob, setRepairJob] = useState<BuildRepairJob | null>(null)
  const [repairRun, setRepairRun] = useState<BuildRepairRun | null>(null)
  const { toasts, notify, dismiss } = useToasts()
  const [conversations, setConversations] = useState<ConversationRecord[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [startingConversation, setStartingConversation] = useState(false)
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null)
  // Every conversation opened in this session stays mounted so a team run keeps
  // streaming while the user reads another conversation.
  const [openedConversationIds, setOpenedConversationIds] = useState<string[]>([])
  // The open workspace panel belongs to the conversation, so switching away and back
  // restores what the user last had open.
  const [panelByConversation, setPanelByConversation] = useState<Record<string, WorkspacePanel>>({})
  const [runningConversationIds, setRunningConversationIds] = useState<string[]>([])
  const [workspaceProjectId, setWorkspaceProjectId] = useState<string | null>(null)
  const [initialConversationPrompt, setInitialConversationPrompt] = useState<string | null>(null)
  const [deletingConversationId, setDeletingConversationId] = useState<string | null>(null)
  const conversationSaveTimers = useRef(new Map<string, number>())
  const runningIds = useRef(new Set<string>())


  const workspace = useProject(workspaceProjectId)
  const { project } = workspace
  const {
    width: splitWidth,
    containerRef: splitContainerRef,
    onPointerDown: onSplitPointerDown,
    onKeyDown: onSplitKeyDown,
    min: splitMin,
    max: splitMax,
  } = useResizablePanel()

  const activePanel = activeConversationId ? panelByConversation[activeConversationId] ?? null : null
  const setActivePanel = (panel: WorkspacePanel) => {
    if (!activeConversationId) return
    setPanelByConversation((current) => ({ ...current, [activeConversationId]: panel }))
  }

  const markConversationRunning = useCallback((conversationId: string, running: boolean) => {
    if (running) runningIds.current.add(conversationId)
    else runningIds.current.delete(conversationId)
    setRunningConversationIds((current) => running
      ? current.includes(conversationId) ? current : [...current, conversationId]
      : current.filter((id) => id !== conversationId))
  }, [])

  // Mounted panels are what keep a background run alive, so eviction skips anything that
  // is streaming or on screen and drops the oldest idle panels instead.
  const mountConversation = useCallback((conversationId: string) => {
    setOpenedConversationIds((current) =>
      nextMountedConversations(current, conversationId, runningIds.current))
  }, [])

  const refreshUsage = () => api.getUsage().then(setUsage).catch(() => undefined)

  useEffect(() => {
    void refreshUsage()
    api.listConversations()
      .then(setConversations)
      .catch(() => notify('error', '无法读取历史聊天'))
      .finally(() => setHistoryLoading(false))
  }, [notify])

  useEffect(() => {
    const timers = conversationSaveTimers.current
    return () => timers.forEach((timer) => window.clearTimeout(timer))
  }, [])

  useEffect(() => {
    if (agentOverview.totalTasks > 0 && agentOverview.completedTasks === agentOverview.totalTasks) {
      void refreshUsage()
    }
  }, [agentOverview.completedTasks, agentOverview.totalTasks])

  useEffect(() => {
    const listener = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault()
        void workspace.save()
      }
    }
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [workspace])

  // A save or patch failure used to sit truncated in the header with no way to dismiss it
  // or read the rest; toasts already keep errors until they are closed.
  useEffect(() => {
    if (workspace.error) notify('error', workspace.error)
  }, [workspace.error, notify])

  const persistConversation = useCallback((conversationId: string, messages: ConversationRecordMessage[]) => {
    const firstUser = messages.find((message) => message.role === 'user')
    const title = firstUser?.content.replace(/\s+/g, ' ').slice(0, 36) || '新对话'
    const updatedAt = new Date().toISOString()
    setConversations((current) => current
      .map((conversation) => conversation.id === conversationId
        ? { ...conversation, title, messages, updated_at: updatedAt }
        : conversation)
      .sort(byRecency))
    const pending = conversationSaveTimers.current.get(conversationId)
    if (pending !== undefined) window.clearTimeout(pending)
    conversationSaveTimers.current.set(conversationId, window.setTimeout(() => {
      conversationSaveTimers.current.delete(conversationId)
      void api.updateConversation(conversationId, title, messages)
        .then((saved) => setConversations((current) => current
          .map((conversation) => conversation.id === saved.id ? saved : conversation)
          .sort(byRecency)))
        .catch(() => notify('error', '历史聊天保存失败'))
    }, 300))
  }, [notify])

  const activeConversation = conversations.find((item) => item.id === activeConversationId) ?? null

  // Conversations created before workspaces were per-conversation get one on first open.
  // The same path recovers a conversation whose project vanished when the API restarted,
  // since the VFS is still in-process memory.
  const adoptWorkspace = async (conversation: ConversationRecord) => {
    try {
      const created = await api.createProject(conversation.title)
      const saved = await api.updateConversation(conversation.id, conversation.title, conversation.messages, created.id)
      setConversations((current) => current.map((item) => item.id === saved.id ? saved : item).sort(byRecency))
      setWorkspaceProjectId(saved.project_id ?? created.id)
    } catch {
      setWorkspaceProjectId(null)
    }
  }

  const startConversation = async (prompt: string) => {
    setStartingConversation(true)
    try {
      const title = prompt.replace(/\s+/g, ' ').slice(0, 36) || '新对话'
      // The workspace must exist before the conversation so the record can own it.
      const createdProject = await api.createProject(title)
      const created = await api.createConversation(title, createdProject.id)
      setConversations((current) => [created, ...current])
      mountConversation(created.id)
      setInitialConversationPrompt(prompt)
      setActiveConversationId(created.id)
      setWorkspaceProjectId(created.project_id ?? createdProject.id)
    } catch (error) {
      notify('error', error instanceof Error ? error.message : '无法创建对话')
    } finally {
      setStartingConversation(false)
    }
  }

  const bindWorkspace = async (conversation: ConversationRecord) => {
    if (conversation.project_id) {
      try {
        await api.getProject(conversation.project_id)
        setWorkspaceProjectId(conversation.project_id)
        return
      } catch {
        // Fall through: the bound project is gone, so this conversation needs a new one.
      }
    }
    await adoptWorkspace(conversation)
  }

  const openConversation = (conversation: ConversationRecord) => {
    setInitialConversationPrompt(null)
    setActiveConversationId(conversation.id)
    mountConversation(conversation.id)
    // Drop the previous conversation's workspace before the new binding resolves,
    // otherwise its files stay on screen under the newly opened conversation.
    if (conversation.project_id !== workspaceProjectId) setWorkspaceProjectId(null)
    void bindWorkspace(conversation)
  }

  const returnHome = () => {
    setActiveConversationId(null)
    setInitialConversationPrompt(null)
  }

  const deleteConversation = async (conversation: ConversationRecord) => {
    if (deletingConversationId) return
    setDeletingConversationId(conversation.id)
    // A debounced save for this conversation would 404 after the delete lands.
    const pending = conversationSaveTimers.current.get(conversation.id)
    if (pending !== undefined) {
      window.clearTimeout(pending)
      conversationSaveTimers.current.delete(conversation.id)
    }
    try {
      await api.deleteConversation(conversation.id)
      setConversations((current) => current.filter((item) => item.id !== conversation.id))
      setOpenedConversationIds((current) => current.filter((id) => id !== conversation.id))
      setPanelByConversation((current) => Object.fromEntries(Object.entries(current).filter(([id]) => id !== conversation.id)))
      markConversationRunning(conversation.id, false)
      if (conversation.id === activeConversationId) returnHome()
    } catch (error) {
      notify('error', error instanceof Error ? error.message : '删除对话失败')
    } finally {
      setDeletingConversationId(null)
    }
  }

  // A background conversation owns a different project than the visible workspace.
  const applyPatchTo = async (targetProjectId: string, patch: Patch) => {
    if (workspace.hostedDemo || !project || targetProjectId === project.id) {
      await workspace.applyPatch(patch)
      return
    }
    await api.applyPatch(targetProjectId, patch)
  }

  // File management reuses the versioned patch endpoint, so a rename is one atomic patch
  // and every change still produces a snapshot that 版本历史 can roll back.
  const applyFilePatch = async (message: string, operations: PatchOperation[]) => {
    if (!project) return
    try {
      await workspace.applyPatch({ base_version: project.version, message, operations })
      notify('success', `${message} 已完成`)
    } catch (error) {
      notify('error', error instanceof Error ? error.message : '文件操作失败')
    }
  }

  const createFile = (path: string) => {
    void applyFilePatch(`新建 ${path}`, [{ type: 'create', path, content: '' }]).then(() => workspace.selectFile(path))
  }

  const renameFile = (from: string, to: string) => {
    const file = project?.files.find((item) => item.path === from)
    if (!file) return
    void applyFilePatch(`重命名 ${from} → ${to}`, [
      { type: 'create', path: to, content: file.content },
      { type: 'delete', path: from },
    ]).then(() => {
      if (workspace.selectedPath === from) workspace.selectFile(to)
    })
  }

  const deleteFile = (path: string) => {
    void applyFilePatch(`删除 ${path}`, [{ type: 'delete', path }]).then(() => {
      if (workspace.selectedPath !== path) return
      const next = project?.files.find((item) => item.path !== path)
      if (next) workspace.selectFile(next.path)
    })
  }

  const deploy = async () => {
    if (!project) return
    // Publishing inlines the same way the preview does, so the same limits apply.
    if (previewBlockers(project.files).length) {
      notify('error', '这个工作区需要构建，发布出来的页面会是空白的。先看「页面」面板里的说明。')
      setActivePanel('preview')
      return
    }
    setDeploying(true)
    try {
      const published = await api.deploy(project.id, project.version)
      setDeployment(published)
      if (published.artifact_durable === false) {
        notify('error', '对象存储不可用，产物只写入了内存，重启后该发布会失效')
      } else {
        notify('success', `已发布版本 ${published.project_version}`)
      }
      setActivePanel('preview')
    } catch (error) {
      notify('error', error instanceof Error ? error.message : '发布失败')
    } finally {
      setDeploying(false)
    }
  }
  const verifyAndRepair = async () => {
    if (!project) return
    // Verify used to hard-code src/main.js; the script now comes from the actual workspace.
    const scriptPath = resolveEntry(project.files).scripts[0]
    if (!scriptPath) {
      notify('info', '工作区里还没有 JavaScript 文件，没有可验证的内容')
      return
    }
    setRepairing(true)
    setActivePanel('code')
    setTerminalOpen(true)
    try {
      let job = await api.startRepairJob(project.id, project.version, scriptPath)
      setRepairJob(job)
      while (!isRepairJobTerminal(job.status)) {
        await new Promise((resolve) => window.setTimeout(resolve, 400))
        job = await api.getRepairJob(job.id)
        setRepairJob(job)
      }
      if (job.run) {
        setRepairRun(job.run)
        await workspace.reload()
      }
      if (job.status !== 'succeeded' && job.status !== 'cancelled') {
        notify('error', job.error ?? `验证与修复 ${job.status}，共尝试 ${job.run?.attempts.length ?? 0} 次`)
      }
    } catch (error) {
      notify('error', error instanceof Error ? error.message : '验证与修复失败')
    } finally {
      setRepairing(false)
    }
  }
  const cancelRepair = async () => {
    if (!repairJob || isRepairJobTerminal(repairJob.status)) return
    try {
      setRepairJob(await api.cancelRepairJob(repairJob.id))
    } catch (error) {
      notify('error', error instanceof Error ? error.message : '无法取消修复任务')
    }
  }
  const toggleTerminal = () => {
    if (activePanel !== 'code') {
      setActivePanel('code')
      setTerminalOpen(true)
      return
    }
    setTerminalOpen((value) => !value)
  }

  return (
    <main className="grid h-dvh min-h-0 grid-cols-[auto_minmax(0,1fr)] overflow-hidden bg-ink text-slate-100 max-md:grid-cols-1">
      <ConversationSidebar conversations={conversations} loading={historyLoading} activeConversationId={activeConversationId} deletingConversationId={deletingConversationId} runningConversationIds={runningConversationIds} onHome={returnHome} onNew={returnHome} onOpen={openConversation} onDelete={deleteConversation} />

      <div className="relative isolate flex min-h-0 min-w-0 flex-col overflow-hidden">
        {!activeConversation && <ChatHome starting={startingConversation} onStart={startConversation} />}

        <div className={activeConversation ? 'flex min-h-0 flex-1 flex-col overflow-hidden' : 'hidden'}>
          <header className="flex h-12 shrink-0 items-center gap-2 overflow-hidden border-b border-line bg-[#0b0e13] px-3">
            <button onClick={returnHome} className="mr-3 hidden shrink-0 items-center gap-2 max-md:flex" title="返回首页" aria-label="返回首页">
              <span className="grid size-7 place-items-center rounded-lg bg-acid text-ink"><Sparkles size={15} strokeWidth={2.5} /></span>
              <span className="text-sm font-bold tracking-tight">atoms</span>
              <span className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">TEAM</span>
              {workspace.hostedDemo && <span className="rounded bg-acid/10 px-1.5 py-0.5 font-mono text-[10px] text-acid" title="静态托管演示；配置 VITE_API_URL 可接入完整平台">HOSTED DEMO</span>}
            </button>
            <div className="hidden min-w-0 items-center gap-2 text-xs text-slate-400 xl:flex">
              <Box size={13} className="shrink-0" /><span className="truncate text-slate-200">{project?.name ?? '正在打开工作区…'}</span><span className="text-slate-400">/</span><GitBranch size={12} /><span>main</span>
            </div>

            <div className="ml-auto flex shrink-0 items-center gap-1.5">
              <div className="mr-1 flex items-center gap-1 rounded-lg border border-line bg-panel/70 p-1" aria-label="Agent 团队状态">
                {(Object.entries(roleMeta) as [AgentRole, typeof roleMeta[AgentRole]][]).map(([role, meta]) => {
                  const Icon = meta.icon
                  const status = agentOverview.statuses[role]
                  return (
                    <span key={role} title={`${meta.name}：${statusLabel[status]}`} className={`relative grid size-6 place-items-center rounded-md ${status === 'running' ? 'bg-violet/15' : 'bg-white/[0.025]'}`}>
                      <Icon size={11} className={`${meta.color} ${status === 'running' ? 'animate-pulse' : ''}`} />
                      <span className={`absolute -bottom-0.5 -right-0.5 size-1.5 rounded-full ring-2 ring-panel ${statusDot[status]}`} />
                    </span>
                  )
                })}
                <span className="ml-1 px-1 font-mono text-[10px] text-slate-400">{agentOverview.totalTasks ? `${agentOverview.completedTasks}/${agentOverview.totalTasks}` : '未开始'}</span>
              </div>

              {usage && <span title={`本月已用 ${usage.total_tokens} / ${usage.monthly_limit} tokens`} className="flex items-center gap-1 rounded-md px-2 py-1 font-mono text-[10px] text-slate-400"><Coins size={11} />{compactNumber(usage.total_tokens)}/{compactNumber(usage.monthly_limit)}</span>}
              <button onClick={() => setActivePanel('code')} aria-pressed={activePanel === 'code'} className={`top-action ${activePanel === 'code' ? 'bg-white/5 text-white' : ''}`}><Code2 size={13} /> 代码</button>
              <button onClick={() => setActivePanel('preview')} aria-pressed={activePanel === 'preview'} className={`top-action ${activePanel === 'preview' ? 'bg-white/5 text-white' : ''}`}><Eye size={13} /> 页面</button>
              <button onClick={toggleTerminal} aria-pressed={terminalOpen && activePanel === 'code'} className={`top-action ${terminalOpen && activePanel === 'code' ? 'text-white' : ''}`}><PanelBottom size={13} /> 终端</button>
              <button onClick={() => void workspace.save()} disabled={!workspace.dirty} className="top-action disabled:opacity-30" title={workspace.dirty ? '保存当前文件（⌘/Ctrl + S）' : '没有未保存的改动'}><Save size={13} /> 保存</button>
              {repairing ? (
                <button onClick={() => void cancelRepair()} disabled={!repairJob || repairJob.status === 'cancelling'} className="top-action text-amber-300 disabled:opacity-30" title="取消正在进行的修复与隔离沙箱"><Square size={12} fill="currentColor" /> {repairJob?.status === 'cancelling' ? '正在取消' : '取消'}</button>
              ) : (
                <button onClick={() => void verifyAndRepair()} disabled={!project || workspace.hostedDemo || workspace.dirty} className="top-action disabled:opacity-30" title={workspace.dirty ? '请先保存改动再验证' : '在隔离沙箱中做语法检查，失败时由 Agent 修复'}><ShieldCheck size={13} /> 验证</button>
              )}
              <button onClick={() => void deploy()} disabled={deploying || !project || workspace.hostedDemo} className="top-action disabled:opacity-50" title={workspace.hostedDemo ? '连接后端 API 后才能发布' : deployment?.url ?? '发布不可变静态产物'}>{deploying ? <LoaderCircle size={13} className="animate-spin" /> : <CloudUpload size={13} />} 发布</button>
              <button onClick={() => setActivePanel('preview')} className="ml-1 flex items-center gap-1.5 rounded-lg bg-acid px-3 py-1.5 text-xs font-bold text-[#132008]"><Play size={12} fill="currentColor" /> 运行</button>
            </div>
          </header>

          <div ref={splitContainerRef} className="relative z-0 flex min-h-0 flex-1 overflow-hidden">
            <div
              className={`min-h-0 min-w-0 shrink-0 overflow-hidden ${activePanel ? 'min-w-[320px]' : 'w-full max-w-[760px] transition-[width] duration-200'}`}
              style={activePanel ? { width: `${splitWidth}%` } : undefined}
            >
              {openedConversationIds.map((conversationId) => {
                const conversation = conversations.find((item) => item.id === conversationId)
                if (!conversation) return null
                const isActive = conversationId === activeConversationId
                // Falling back to the visible project would let this conversation's agent
                // write into another conversation's workspace, so an unbound conversation
                // waits for bindWorkspace/adoptWorkspace instead.
                const conversationProjectId = conversation.project_id ?? (workspace.hostedDemo ? project?.id : undefined)
                if (!conversationProjectId) {
                  return isActive
                  ? <div key={conversationId} className="grid h-full place-items-center text-sm text-slate-400">
                      <span className="flex items-center gap-2"><LoaderCircle size={14} className="animate-spin text-violet" /> 正在准备这个对话的工作区…</span>
                    </div>
                    : null
                }
                return (
                  <div key={conversationId} className={isActive ? 'h-full' : 'hidden'}>
                    <AgentPanel
                      projectId={conversationProjectId}
                      active={isActive}
                      initialMessages={conversation.messages}
                      initialPrompt={isActive ? initialConversationPrompt ?? undefined : undefined}
                      onInitialPromptConsumed={() => setInitialConversationPrompt(null)}
                      onConversationChange={(messages) => persistConversation(conversationId, messages)}
                      onApply={(patch) => applyPatchTo(conversationProjectId, patch)}
                      onOverviewChange={isActive ? setAgentOverview : undefined}
                      onStreamingChange={(streaming) => markConversationRunning(conversationId, streaming)}
                    />
                  </div>
                )
              })}
            </div>

            {activePanel && (
              <div
                role="separator"
                aria-orientation="vertical"
                aria-label="调整对话与工作区的宽度"
                aria-valuenow={Math.round(splitWidth)}
                aria-valuemin={splitMin}
                aria-valuemax={splitMax}
                tabIndex={0}
                onPointerDown={onSplitPointerDown}
                onKeyDown={onSplitKeyDown}
                className="group relative w-1 shrink-0 cursor-col-resize bg-line hover:bg-violet/60"
                title="拖动调整宽度，或用方向键微调"
              >
                <span className="absolute inset-y-0 -left-1 -right-1" />
              </div>
            )}

            {activePanel && (
              <section className="workspace-panel-enter relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden border-l border-line bg-[#0b0e13]">
                <header className="flex h-11 shrink-0 items-center border-b border-line bg-panel px-3">
                  {activePanel === 'code' ? <Code2 size={14} className="mr-2 text-violet" /> : <Eye size={14} className="mr-2 text-violet" />}
                  <span className="text-sm font-semibold text-slate-300">{activePanel === 'code' ? '代码工作区' : '页面预览'}</span>
                  <span className="ml-3 truncate font-mono text-[11px] text-slate-400">{activePanel === 'code' ? workspace.selectedPath : `preview.atoms.local · v${project?.version ?? 0}`}</span>
                  <button onClick={() => setActivePanel(null)} className="ml-auto grid size-7 place-items-center rounded-md text-slate-400 hover:bg-white/5 hover:text-slate-200" aria-label={`关闭${activePanel === 'code' ? '代码工作区' : '页面预览'}面板`}><X size={14} /></button>
                </header>

                <div className="relative min-h-0 flex-1 overflow-hidden">
                  {!project && (
                    <div className="grid h-full place-items-center text-sm text-slate-400">
                      <span className="flex items-center gap-2"><LoaderCircle size={14} className="animate-spin text-violet" /> 正在打开工作区…</span>
                    </div>
                  )}

                  {project && activePanel === 'code' && (
                    <div className="grid h-full min-h-0 grid-cols-[220px_minmax(0,1fr)]">
                      <aside className="flex min-h-0 min-w-0 flex-col overflow-hidden border-r border-line bg-[#0b0e13]">
                        <div className="flex h-10 shrink-0 items-center px-3 text-[11px] font-semibold uppercase tracking-[.14em] text-slate-400">文件 <span className="ml-auto font-mono normal-case tracking-normal">{project.files.length}</span></div>
                        <div className="min-h-0 flex-1 overflow-y-auto px-1"><FileTree
                            files={project.files}
                            selected={workspace.selectedPath}
                            onSelect={workspace.selectFile}
                            onCreate={workspace.hostedDemo ? undefined : createFile}
                            onRename={workspace.hostedDemo ? undefined : renameFile}
                            onDelete={workspace.hostedDemo ? undefined : deleteFile}
                          /></div>
                        <SnapshotList
                          projectId={project.id}
                          currentVersion={project.version}
                          onRestored={(version) => {
                            void workspace.reload()
                            notify('success', `已回滚，当前为 v${version}`)
                          }}
                          onError={(message) => notify('error', message)}
                        />
                      </aside>

                      <div className={`grid min-h-0 min-w-0 ${terminalOpen ? 'grid-rows-[minmax(0,1fr)_150px]' : 'grid-rows-1'}`}>
                        <div className="relative z-0 flex min-h-0 min-w-0 flex-col overflow-hidden">
                          <div className="flex h-9 shrink-0 items-center border-b border-line bg-[#0b0e13] px-3 text-xs text-slate-400"><Code2 size={12} className="mr-2 text-violet" /><span className="truncate">{workspace.selectedPath}</span>{workspace.dirty && <span className="ml-2 size-1.5 rounded-full bg-acid" />}</div>
                          <div className="min-h-0 flex-1">
                            {workspace.selectedPath
                              ? <CodeEditor path={workspace.selectedPath} value={workspace.draft} onChange={workspace.setDraft} />
                              : <div className="grid h-full place-items-center px-6 text-center text-sm leading-6 text-slate-400">这个工作区还没有文件。<br />告诉 Agent 你想构建什么，或用左侧「新建」自己开一个文件。</div>}
                          </div>
                        </div>
                        {terminalOpen && <div className="min-h-0 border-t border-line bg-[#090b10]"><TerminalPanel version={project.version} fileCount={project.files.length} repairJob={repairJob} repairRun={repairRun} /></div>}
                      </div>
                    </div>
                  )}

                  {project && activePanel === 'preview' && <Preview files={project.files} version={project.version} publishedUrl={deployment?.project_version === project.version ? deployment.url : undefined} />}
                </div>
              </section>
            )}
          </div>
        </div>
      </div>
      <Toasts toasts={toasts} onDismiss={dismiss} />
    </main>
  )
}
