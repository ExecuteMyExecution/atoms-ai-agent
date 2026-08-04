from contextlib import asynccontextmanager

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
from atoms_api.services.agent import AgentService
from atoms_api.services.auth import DevelopmentAuthenticator, SupabaseJWTAuthenticator
from atoms_api.services.build import BuildService
from atoms_api.services.conversations import ConversationStore
from atoms_api.services.deployment import (
    InMemoryArtifactStore,
    MinioArtifactStore,
    ResilientArtifactStore,
    StaticDeploymentService,
)
from atoms_api.services.event_bus import (
    MemoryEventPublisher,
    RedisEventPublisher,
    ResilientEventPublisher,
)
from atoms_api.services.llm import DeepSeekChatProvider, DemoProvider, OpenAIResponsesProvider
from atoms_api.services.repair import BuildRepairService
from atoms_api.services.repair_jobs import BuildRepairJobManager
from atoms_api.services.runner import DisabledRunnerClient, HttpRunnerClient, RunnerClient
from atoms_api.services.shared_context import SharedContextStore
from atoms_api.services.team import TeamOrchestrator
from atoms_api.services.usage import MeteredLLMProvider, UsageMeter
from atoms_api.services.vfs import InMemoryVFS


def create_app(
    settings: Settings | None = None,
    runner_client: RunnerClient | None = None,
) -> FastAPI:
    active_settings = settings or get_settings()
    vfs = InMemoryVFS()

    if active_settings.llm_provider == "openai":
        if not active_settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        base_provider = OpenAIResponsesProvider(
            api_key=active_settings.openai_api_key,
            model=active_settings.openai_model,
        )
        provider_model = active_settings.openai_model
    elif active_settings.llm_provider == "deepseek":
        if not active_settings.deepseek_api_key:
            raise RuntimeError("DEEPSEEK_API_KEY is required when LLM_PROVIDER=deepseek")
        base_provider = DeepSeekChatProvider(
            api_key=active_settings.deepseek_api_key,
            model=active_settings.deepseek_model,
            base_url=active_settings.deepseek_base_url,
        )
        provider_model = active_settings.deepseek_model
    else:
        base_provider = DemoProvider()
        provider_model = "demo"

    usage_meter = UsageMeter(monthly_limit=active_settings.token_monthly_limit)
    provider = MeteredLLMProvider(
        provider=base_provider,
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
    context_store = SharedContextStore()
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
    app.state.conversations = ConversationStore(active_settings.conversation_store_path)
    agent_service = AgentService(vfs=vfs, provider=provider)
    app.state.agent = agent_service
    app.state.context_store = context_store
    app.state.event_publisher = publisher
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
    )
    app.state.builds = BuildService(vfs=vfs, runner=runner)
    app.state.build_repairs = BuildRepairService(
        vfs=vfs,
        builds=app.state.builds,
        agent=agent_service,
        publisher=publisher,
    )
    app.state.build_repair_jobs = BuildRepairJobManager(
        repairs=app.state.build_repairs,
        publisher=publisher,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if not (await vfs.list_projects(tenant_id=active_settings.dev_tenant_id)):
            await vfs.create_project(
                "Welcome project", tenant_id=active_settings.dev_tenant_id
            )
        yield
        await app.state.build_repair_jobs.close()
        await publisher.close()

    app.router.lifespan_context = lifespan
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AtomsError)
    async def atoms_error_handler(_: Request, error: AtomsError) -> JSONResponse:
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
