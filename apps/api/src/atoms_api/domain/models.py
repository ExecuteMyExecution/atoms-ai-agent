from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator


class CreateOperation(BaseModel):
    type: Literal["create"]
    path: str
    content: str


class ReplaceOperation(BaseModel):
    type: Literal["replace"]
    path: str
    old_text: str = Field(min_length=1)
    new_text: str


class DeleteOperation(BaseModel):
    type: Literal["delete"]
    path: str
    expected_sha256: str | None = None


PatchOperation = Annotated[
    CreateOperation | ReplaceOperation | DeleteOperation,
    Field(discriminator="type"),
]


class PatchRequest(BaseModel):
    base_version: int = Field(ge=1)
    # Operations apply in array order and several may target the same file: three small
    # edits to one index.html is the natural shape for "add a theme toggle". Rejecting
    # duplicate paths made those patches unparseable, after which the platform only said
    # "no patch" while the model believed it had delivered. Contradictory sequences
    # (creating an existing file, editing a deleted one) are still rejected where the
    # patch is applied.
    operations: list[PatchOperation] = Field(min_length=1, max_length=100)
    message: str = Field(default="Apply incremental patch", max_length=200)


class FileRecord(BaseModel):
    path: str
    content: str
    sha256: str


class ProjectResponse(BaseModel):
    id: str
    tenant_id: str
    name: str
    version: int
    files: list[FileRecord]


class ProjectSummary(BaseModel):
    id: str
    tenant_id: str
    name: str
    version: int
    file_count: int


class CreateProjectRequest(BaseModel):
    name: str = Field(default="Untitled project", min_length=1, max_length=80)


class SnapshotResponse(BaseModel):
    id: str
    version: int
    message: str
    created_at: datetime


class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=6_000)


class ChatRequest(BaseModel):
    project_id: str
    message: str = Field(min_length=1, max_length=20_000)
    history: list[ConversationTurn] = Field(default_factory=list, max_length=16)


class AgentRole(StrEnum):
    TEAM_LEADER = "team_leader"
    PRODUCT_MANAGER = "product_manager"
    ARCHITECT = "architect"
    UI_DESIGNER = "ui_designer"
    ENGINEER = "engineer"
    QA_ENGINEER = "qa_engineer"


class ConversationMessageRecord(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)
    agent_role: AgentRole | None = None
    created_at: datetime


class CreateConversationRequest(BaseModel):
    title: str = Field(default="新对话", min_length=1, max_length=80)
    project_id: str | None = Field(default=None, max_length=80)


class UpdateConversationRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    messages: list[ConversationMessageRecord] = Field(default_factory=list, max_length=200)
    # Omitted by ordinary message saves; only sent when a workspace is bound.
    project_id: str | None = Field(default=None, max_length=80)


class ConversationResponse(BaseModel):
    id: str
    tenant_id: str
    title: str
    # Each conversation owns its own workspace; older records predate the field.
    project_id: str | None = None
    messages: list[ConversationMessageRecord]
    created_at: datetime
    updated_at: datetime


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentTaskResponse(BaseModel):
    id: str
    title: str
    role: AgentRole
    dependencies: list[str]
    status: TaskStatus = TaskStatus.PENDING
    result: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class AgentMessageResponse(BaseModel):
    role: AgentRole
    task_id: str
    content: str
    created_at: datetime


class TeamRunRequest(BaseModel):
    project_id: str
    message: str = Field(min_length=1, max_length=20_000)
    history: list[ConversationTurn] = Field(default_factory=list, max_length=16)


class TeamRunResponse(BaseModel):
    id: str
    tenant_id: str
    project_id: str
    user_request: str
    status: Literal["running", "completed", "failed"]
    tasks: list[AgentTaskResponse]
    messages: list[AgentMessageResponse]
    created_at: datetime
    completed_at: datetime | None = None


class UsageRecordResponse(BaseModel):
    id: str
    tenant_id: str
    project_id: str | None
    provider: str
    model: str
    operation: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated: bool
    created_at: datetime


class UsageSummaryResponse(BaseModel):
    tenant_id: str
    period: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    monthly_limit: int
    remaining_tokens: int


class CreateDeploymentRequest(BaseModel):
    project_id: str
    expected_version: int = Field(ge=1)


class DeploymentResponse(BaseModel):
    id: str
    tenant_id: str
    project_id: str
    project_version: int
    status: Literal["published", "failed"]
    # False when the artifact only reached the in-process fallback because object
    # storage was unavailable; the deployment will not survive a restart.
    artifact_durable: bool = True
    domain: str
    url: str
    artifact_key: str
    created_at: datetime


class CreateBuildRequest(BaseModel):
    project_id: str
    expected_version: int = Field(ge=1)
    command: list[str] = Field(min_length=1, max_length=32)
    timeout_seconds: int = Field(default=30, ge=1, le=120)

    @model_validator(mode="after")
    def validate_command_parts(self) -> "CreateBuildRequest":
        if any(not part or len(part) > 500 or "\x00" in part for part in self.command):
            raise ValueError("Command arguments must be non-empty and at most 500 characters")
        return self


class BuildResponse(BaseModel):
    id: str
    tenant_id: str
    project_id: str
    project_version: int
    status: Literal["succeeded", "failed", "timed_out"]
    command: list[str]
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    created_at: datetime


class CreateBuildRepairRequest(CreateBuildRequest):
    max_attempts: int = Field(default=2, ge=1, le=3)


class BuildRepairAttemptResponse(BaseModel):
    attempt: int
    build: BuildResponse
    agent_message: str | None = None
    proposed_patch: PatchRequest | None = None
    applied_version: int | None = None
    error: str | None = None


class BuildRepairRunResponse(BaseModel):
    id: str
    tenant_id: str
    project_id: str
    initial_version: int
    current_version: int
    status: Literal["succeeded", "exhausted", "blocked"]
    max_attempts: int
    attempts: list[BuildRepairAttemptResponse]
    created_at: datetime
    completed_at: datetime


class BuildRepairJobResponse(BaseModel):
    id: str
    tenant_id: str
    project_id: str
    status: Literal[
        "queued",
        "running",
        "cancelling",
        "cancelled",
        "succeeded",
        "exhausted",
        "blocked",
        "failed",
    ]
    run: BuildRepairRunResponse | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
