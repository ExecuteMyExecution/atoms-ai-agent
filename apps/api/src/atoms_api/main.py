from contextlib import asynccontextmanager
from logging import getLogger
from time import perf_counter
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from atoms_api.api.routes import (
    agent,
    builds,
    conversations,
    deployments,
    health,
    projects,
    repair_jobs,
    repairs,
    usage,
)
from atoms_api.core.config import Settings, get_settings
from atoms_api.core.errors import AtomsError
from atoms_api.core.observability import configure_logging, request_id_var
from atoms_api.services.agent import AgentService
from atoms_api.services.auth import DevelopmentAuthenticator, SupabaseJWTAuthenticator
from atoms_api.services.build import BuildRepository, BuildService
from atoms_api.services.build_postgres import PostgresBuildRepository
from atoms_api.services.conversations import ConversationStore
from atoms_api.services.conversations_postgres import PostgresConversationStore
from atoms_api.services.db import Database
from atoms_api.services.deployment import (
    DeploymentRepository,
    InMemoryArtifactStore,
    InMemoryDeploymentRepository,
    MinioArtifactStore,
    ResilientArtifactStore,
    StaticDeploymentService,
)
from atoms_api.services.deployment_postgres import PostgresDeploymentRepository
from atoms_api.services.event_bus import (
    MemoryEventPublisher,
    RedisEventPublisher,
    ResilientEventPublisher,
)
from atoms_api.services.llm import (
    DeepSeekChatProvider,
    DemoProvider,
    OpenAIResponsesProvider,
    TimeBoundedProvider,
)
from atoms_api.services.repair import BuildRepairService
from atoms_api.services.repair_jobs import BuildRepairJobManager, RepairJobRepository
from atoms_api.services.repair_jobs_postgres import PostgresRepairJobRepository
from atoms_api.services.runner import DisabledRunnerClient, HttpRunnerClient, RunnerClient
from atoms_api.services.shared_context import SharedContextStore
from atoms_api.services.shared_context_postgres import PostgresSharedContextStore
from atoms_api.services.team import TeamOrchestrator
from atoms_api.services.usage import (
    InMemoryUsageRepository,
    MeteredLLMProvider,
    UsageMeter,
    UsageRepository,
)
from atoms_api.services.usage_postgres import PostgresUsageRepository
from atoms_api.services.vfs import InMemoryVFS
from atoms_api.services.vfs_postgres import PostgresVFS

access_logger = getLogger("atoms.access")


def create_app(
    settings: Settings | None = None,
    runner_client: RunnerClient | None = None,
) -> FastAPI:
    active_settings = settings or get_settings()
    configure_logging(
        level=active_settings.log_level, log_format=active_settings.log_format
    )
    active_settings.verify_environment()
    database: Database | None = None
    shared_context_recovery: Any = None
    repair_job_recovery: Any = None
    if active_settings.persistence_mode == "postgres":
        database = Database(active_settings.database_url)
        vfs = PostgresVFS(database)
        deployment_repository: DeploymentRepository = PostgresDeploymentRepository(database)
        usage_repository: UsageRepository = PostgresUsageRepository(database)
        conversations_store: Any = PostgresConversationStore(database)
        context_store: Any = PostgresSharedContextStore(database)
        build_repository: BuildRepository | None = PostgresBuildRepository(database)
        repair_job_repository: RepairJobRepository | None = PostgresRepairJobRepository(
            database
        )
        shared_context_recovery = context_store
        repair_job_recovery = repair_job_repository
    else:
        vfs = InMemoryVFS()
        deployment_repository = InMemoryDeploymentRepository()
        usage_repository = InMemoryUsageRepository()
        conversations_store = ConversationStore(active_settings.conversation_store_path)
        context_store = SharedContextStore()
        build_repository = None
        repair_job_repository = None

    if active_settings.llm_provider == "openai":
        if not active_settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        base_provider = OpenAIResponsesProvider(
            api_key=active_settings.openai_api_key,
            model=active_settings.openai_model,
            request_timeout=active_settings.llm_request_timeout,
            max_retries=active_settings.llm_max_retries,
        )
        provider_model = active_settings.openai_model
    elif active_settings.llm_provider == "deepseek":
        if not active_settings.deepseek_api_key:
            raise RuntimeError("DEEPSEEK_API_KEY is required when LLM_PROVIDER=deepseek")
        base_provider = DeepSeekChatProvider(
            api_key=active_settings.deepseek_api_key,
            model=active_settings.deepseek_model,
            base_url=active_settings.deepseek_base_url,
            request_timeout=active_settings.llm_request_timeout,
            max_retries=active_settings.llm_max_retries,
        )
        provider_model = active_settings.deepseek_model
    else:
        base_provider = DemoProvider()
        provider_model = "demo"

    usage_meter = UsageMeter(
        monthly_limit=active_settings.token_monthly_limit, repository=usage_repository
    )
    provider = MeteredLLMProvider(
        provider=TimeBoundedProvider(
            base_provider,
            first_token_timeout=active_settings.llm_first_token_timeout,
            idle_timeout=active_settings.llm_stream_idle_timeout,
        ),
        meter=usage_meter,
        provider_name=active_settings.llm_provider,
        model=provider_model,
        default_output_budget=active_settings.token_default_output_budget,
    )

    if active_settings.auth_mode == "supabase":
        authenticator = SupabaseJWTAuthenticator(
            jwks_url=(
                f"{active_settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
            ),
            issuer=active_settings.supabase_jwt_issuer,
            audience=active_settings.supabase_jwt_audience,
        )
    else:
        authenticator = DevelopmentAuthenticator(
            user_id=active_settings.dev_user_id,
            tenant_id=active_settings.dev_tenant_id,
        )

    memory_publisher = MemoryEventPublisher()
    if active_settings.event_bus_mode == "memory":
        publisher = memory_publisher
    else:
        publisher = ResilientEventPublisher(
            primary=RedisEventPublisher(active_settings.redis_url),
            fallback=memory_publisher,
            timeout_seconds=active_settings.event_publish_timeout,
        )
    memory_artifacts = InMemoryArtifactStore()

    if active_settings.artifact_store_mode == "minio":
        artifacts = ResilientArtifactStore(
            primary=MinioArtifactStore(
                endpoint=active_settings.s3_endpoint,
                access_key=active_settings.s3_access_key,
                secret_key=active_settings.s3_secret_key,
                bucket=active_settings.s3_bucket,
            ),
            fallback=memory_artifacts,
        )
    else:
        artifacts = memory_artifacts

    if runner_client is not None:
        runner = runner_client
    elif active_settings.runner_url:
        runner = HttpRunnerClient(
            base_url=active_settings.runner_url,
            token=active_settings.runner_shared_token,
            request_timeout=active_settings.runner_request_timeout,
        )
    else:
        runner = DisabledRunnerClient()

    app = FastAPI(title="Atoms Platform API", version="0.7.0")
    app.state.vfs = vfs
    app.state.authenticator = authenticator
    app.state.usage_meter = usage_meter
    app.state.conversations = conversations_store
    agent_service = AgentService(vfs=vfs, provider=provider)
    app.state.agent = agent_service
    app.state.context_store = context_store
    app.state.event_publisher = publisher
    app.state.artifacts = artifacts
    app.state.team = TeamOrchestrator(
        vfs=vfs,
        provider=provider,
        context_store=context_store,
        publisher=publisher,
    )
    app.state.deployments = StaticDeploymentService(
        vfs=vfs,
        artifacts=artifacts,
        base_url=active_settings.deployment_base_url,
        repository=deployment_repository,
    )
    app.state.builds = BuildService(vfs=vfs, runner=runner, repository=build_repository)
    app.state.build_repairs = BuildRepairService(
        vfs=vfs,
        builds=app.state.builds,
        agent=agent_service,
        publisher=publisher,
    )
    app.state.build_repair_jobs = BuildRepairJobManager(
        repairs=app.state.build_repairs,
        publisher=publisher,
        repository=repair_job_repository,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if database is not None:
            await database.migrate()
            # Work owned by the previous process cannot be resumed, so it is closed out
            # instead of being left permanently "running".
            interrupted_runs = await shared_context_recovery.recover_interrupted()
            interrupted_jobs = await repair_job_recovery.recover_interrupted()
            if interrupted_runs or interrupted_jobs:
                access_logger.warning(
                    "closed out work interrupted by a restart",
                    extra={"agent_runs": interrupted_runs, "repair_jobs": interrupted_jobs},
                )
            if isinstance(conversations_store, PostgresConversationStore):
                await conversations_store.import_legacy_file(
                    active_settings.conversation_store_path
                )
        if not (await vfs.list_projects(tenant_id=active_settings.dev_tenant_id)):
            await vfs.create_project(
                "Welcome project", tenant_id=active_settings.dev_tenant_id
            )
        yield
        await app.state.build_repair_jobs.close()
        await publisher.close()
        if database is not None:
            await database.close()

    app.router.lifespan_context = lifespan

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or uuid4().hex
        token = request_id_var.set(request_id)
        started = perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            # For a streaming response this measures time to first byte, not the whole stream.
            access_logger.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round((perf_counter() - started) * 1000, 2),
                },
            )
            return response
        except Exception:
            access_logger.exception(
                "request failed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round((perf_counter() - started) * 1000, 2),
                },
            )
            raise
        finally:
            # Reset last: resetting before the log line would drop the request id from it.
            request_id_var.reset(token)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AtomsError)
    async def atoms_error_handler(_: Request, error: AtomsError) -> JSONResponse:
        access_logger.warning(
            "domain error",
            extra={"code": error.code, "status": error.status_code, "detail": error.message},
        )
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    app.include_router(health.router, prefix="/api/v1")
    app.include_router(projects.router, prefix="/api/v1")
    app.include_router(conversations.router, prefix="/api/v1")
    app.include_router(agent.router, prefix="/api/v1")
    app.include_router(usage.router, prefix="/api/v1")
    app.include_router(deployments.router, prefix="/api/v1")
    app.include_router(builds.router, prefix="/api/v1")
    app.include_router(repairs.router, prefix="/api/v1")
    app.include_router(repair_jobs.router, prefix="/api/v1")
    return app


app = create_app()
