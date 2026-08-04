export type FileRecord = {
  path: string
  content: string
  sha256: string
}

export type Project = {
  id: string
  tenant_id: string
  name: string
  version: number
  files: FileRecord[]
}

export type ProjectSummary = {
  id: string
  tenant_id: string
  name: string
  version: number
  file_count: number
}

export type CreateOperation = { type: 'create'; path: string; content: string }
export type ReplaceOperation = { type: 'replace'; path: string; old_text: string; new_text: string }
export type DeleteOperation = { type: 'delete'; path: string; expected_sha256?: string }
export type PatchOperation = CreateOperation | ReplaceOperation | DeleteOperation

export type Patch = {
  base_version: number
  message?: string
  operations: PatchOperation[]
}

export type AgentRole =
  | 'team_leader'
  | 'product_manager'
  | 'architect'
  | 'ui_designer'
  | 'engineer'
  | 'qa_engineer'
export type TaskStatus = 'pending' | 'running' | 'completed' | 'failed'

export type AgentTask = {
  id: string
  title: string
  role: AgentRole
  dependencies: string[]
  status: TaskStatus
  result?: string | null
}

export type AgentEvent = {
  event:
    | 'stream.started'
    | 'message.delta'
    | 'patch.proposed'
    | 'stream.done'
    | 'stream.error'
    | 'team.started'
    | 'task.created'
    | 'task.status'
    | 'agent.started'
    | 'agent.message.delta'
    | 'agent.message'
    | 'agent.communication'
    | 'team.done'
    | 'team.error'
  data: Record<string, unknown>
}

export type UsageSummary = {
  tenant_id: string
  period: string
  input_tokens: number
  output_tokens: number
  total_tokens: number
  monthly_limit: number
  remaining_tokens: number
}

export type Deployment = {
  id: string
  tenant_id: string
  project_id: string
  project_version: number
  status: 'published' | 'failed'
  domain: string
  url: string
  artifact_key: string
  created_at: string
}
