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

export type Snapshot = {
  id: string
  version: number
  message: string
  created_at: string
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
  started_at?: string | null
  completed_at?: string | null
}

export type ConversationMessage = {
  role: 'user' | 'assistant'
  content: string
}

export type ConversationRecordMessage = ConversationMessage & {
  id: string
  agent_role?: AgentRole | null
  created_at: string
}

export type ConversationRecord = {
  id: string
  tenant_id: string
  title: string
  project_id?: string | null
  messages: ConversationRecordMessage[]
  created_at: string
  updated_at: string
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
    | 'team.answer'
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
  artifact_durable?: boolean
  domain: string
  url: string
  artifact_key: string
  created_at: string
}

export type BuildResult = {
  id: string
  tenant_id: string
  project_id: string
  project_version: number
  status: 'succeeded' | 'failed' | 'timed_out'
  command: string[]
  exit_code: number | null
  stdout: string
  stderr: string
  duration_ms: number
  created_at: string
}

export type BuildRepairAttempt = {
  attempt: number
  build: BuildResult
  agent_message?: string | null
  proposed_patch?: Patch | null
  applied_version?: number | null
  error?: string | null
}

export type BuildRepairRun = {
  id: string
  tenant_id: string
  project_id: string
  initial_version: number
  current_version: number
  status: 'succeeded' | 'exhausted' | 'blocked'
  max_attempts: number
  attempts: BuildRepairAttempt[]
  created_at: string
  completed_at: string
}

export type BuildRepairJobStatus =
  | 'queued'
  | 'running'
  | 'cancelling'
  | 'cancelled'
  | 'succeeded'
  | 'exhausted'
  | 'blocked'
  | 'failed'

export type BuildRepairJob = {
  id: string
  tenant_id: string
  project_id: string
  status: BuildRepairJobStatus
  run?: BuildRepairRun | null
  error?: string | null
  created_at: string
  updated_at: string
}
