from pydantic_settings import BaseSettings, SettingsConfigDict


class RunnerSettings(BaseSettings):
    executor_mode: str = "disabled"
    shared_token: str = ""
    sandbox_image: str = "node:22-alpine"
    allowed_programs: str = "node,npm,npx,pnpm"
    max_files: int = 200
    max_file_bytes: int = 1_000_000
    max_workspace_bytes: int = 10_000_000
    max_output_bytes: int = 1_000_000
    memory_bytes: int = 512 * 1024 * 1024
    nano_cpus: int = 1_000_000_000
    pids_limit: int = 128

    model_config = SettingsConfigDict(env_prefix="RUNNER_", env_file=".env", extra="ignore")

    @property
    def allowed_program_set(self) -> set[str]:
        return {item.strip() for item in self.allowed_programs.split(",") if item.strip()}
