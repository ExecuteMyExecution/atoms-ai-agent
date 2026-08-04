from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class SandboxFile(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    content: str


class RunRequest(BaseModel):
    files: list[SandboxFile] = Field(max_length=200)
    command: list[str] = Field(min_length=1, max_length=32)
    timeout_seconds: int = Field(default=30, ge=1, le=120)

    @model_validator(mode="after")
    def validate_command_parts(self) -> "RunRequest":
        if any(not part or len(part) > 500 or "\x00" in part for part in self.command):
            raise ValueError("Command arguments must be non-empty and at most 500 characters")
        return self


class RunResponse(BaseModel):
    status: Literal["succeeded", "failed", "timed_out"]
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int


class RunJobResponse(BaseModel):
    id: str
    status: Literal["queued", "running", "succeeded", "failed", "timed_out", "cancelled"]
    result: RunResponse | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
