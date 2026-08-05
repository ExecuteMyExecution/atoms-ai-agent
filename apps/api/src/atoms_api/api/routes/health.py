from fastapi import APIRouter, Request

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request) -> dict[str, object]:
    """Liveness plus dependency degradation.

    `status` stays "ok" while the process serves traffic and becomes "degraded" when a
    primary dependency has fallen back to in-process storage, so an outage that used to
    be invisible is now reportable. The response code is unchanged either way.
    """
    dependencies = [
        component.status()
        for component in (
            getattr(request.app.state, "event_publisher", None),
            getattr(request.app.state, "artifacts", None),
        )
        if component is not None and hasattr(component, "status")
    ]
    degraded = any(item["degraded"] for item in dependencies)
    return {"status": "degraded" if degraded else "ok", "dependencies": dependencies}
