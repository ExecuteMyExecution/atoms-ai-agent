import type { AgentEvent, BuildRepairJob, ConversationMessage, ConversationRecord, ConversationRecordMessage, Deployment, Patch, Project, ProjectSummary, Snapshot, UsageSummary } from '../types'
import { tenantHeaders } from './tenant'

const API_URL = import.meta.env.VITE_API_URL ?? '/api/v1'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...tenantHeaders(), ...init?.headers },
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new Error(payload?.error?.message ?? `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

// DELETE /conversations/{id} answers 204 with an empty body, so it cannot go through request().
async function requestNoContent(path: string, init?: RequestInit): Promise<void> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...tenantHeaders(), ...init?.headers },
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new Error(payload?.error?.message ?? `Request failed (${response.status})`)
  }
}

export const api = {
  listProjects: () => request<ProjectSummary[]>('/projects'),
  createProject: (name: string) =>
    request<Project>('/projects', { method: 'POST', body: JSON.stringify({ name }) }),
  getProject: (id: string) => request<Project>(`/projects/${id}`),
  applyPatch: (id: string, patch: Patch) =>
    request<Project>(`/projects/${id}/patches`, {
      method: 'POST',
      body: JSON.stringify(patch),
    }),
  listSnapshots: (id: string) => request<Snapshot[]>(`/projects/${id}/snapshots`),
  rollback: (id: string, snapshotId: string) =>
    request<Project>(`/projects/${id}/snapshots/${snapshotId}/rollback`, { method: 'POST' }),
  getUsage: () => request<UsageSummary>('/usage'),
  deploy: (projectId: string, expectedVersion: number) =>
    request<Deployment>('/deployments', {
      method: 'POST',
      body: JSON.stringify({ project_id: projectId, expected_version: expectedVersion }),
    }),
  startRepairJob: (projectId: string, expectedVersion: number, scriptPath: string) =>
    request<BuildRepairJob>('/build-repair-jobs', {
      method: 'POST',
      body: JSON.stringify({
        project_id: projectId,
        expected_version: expectedVersion,
        command: ['node', '--check', scriptPath],
        timeout_seconds: 30,
        max_attempts: 2,
      }),
    }),
  getRepairJob: (jobId: string) => request<BuildRepairJob>(`/build-repair-jobs/${jobId}`),
  cancelRepairJob: (jobId: string) =>
    request<BuildRepairJob>(`/build-repair-jobs/${jobId}`, { method: 'DELETE' }),
  listConversations: () => request<ConversationRecord[]>('/conversations'),
  createConversation: (title: string, projectId?: string) =>
    request<ConversationRecord>('/conversations', {
      method: 'POST',
      body: JSON.stringify({ title, project_id: projectId ?? null }),
    }),
  updateConversation: (id: string, title: string, messages: ConversationRecordMessage[], projectId?: string) =>
    request<ConversationRecord>(`/conversations/${id}`, {
      method: 'PUT',
      body: JSON.stringify({ title, messages, project_id: projectId ?? null }),
    }),
  deleteConversation: (id: string) =>
    requestNoContent(`/conversations/${id}`, { method: 'DELETE' }),
}

export async function streamAgent(
  projectId: string,
  message: string,
  history: ConversationMessage[],
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return streamEndpoint('/agent/chat', projectId, message, history, onEvent, signal)
}

export async function streamTeam(
  projectId: string,
  message: string,
  history: ConversationMessage[],
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return streamEndpoint('/agent/team', projectId, message, history, onEvent, signal)
}

async function streamEndpoint(
  path: string,
  projectId: string,
  message: string,
  history: ConversationMessage[],
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${API_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...tenantHeaders() },
    body: JSON.stringify({ project_id: projectId, message, history }),
    signal,
  })
  if (!response.ok || !response.body) throw new Error(`Agent request failed (${response.status})`)

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    buffer += decoder.decode(value, { stream: !done })
    const frames = buffer.split('\n\n')
    buffer = frames.pop() ?? ''
    for (const frame of frames) {
      const eventLine = frame.split('\n').find((line) => line.startsWith('event: '))
      const dataLines = frame
        .split('\n')
        .filter((line) => line.startsWith('data: '))
        .map((line) => line.slice(6))
      if (!eventLine || !dataLines.length) continue
      onEvent({
        event: eventLine.slice(7) as AgentEvent['event'],
        data: JSON.parse(dataLines.join('\n')) as Record<string, unknown>,
      })
    }
    if (done) break
  }
}
