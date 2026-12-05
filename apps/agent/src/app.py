"""FastAPI application factory for the intervona agent API."""

from __future__ import annotations

from fastapi import Depends, FastAPI

from api import coach as coach_api
from api import prep as prep_api
from api import score as score_api
from api import session as session_api
from api import traces as traces_api
from api.auth import require_internal_secret
from core.config import get_settings


def create_app() -> FastAPI:

    app = FastAPI(title="intervona Agent API")

    @app.get("/")
    async def index() -> dict[str, str]:
        return {"message": "intervona agent API is running."}

    @app.get("/health")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    # Live-result writes enforce auth on the route; session reads use the session ID.
    guarded = [Depends(require_internal_secret)]
    app.include_router(prep_api.router, dependencies=guarded)
    app.include_router(score_api.router, dependencies=guarded)
    app.include_router(coach_api.router, dependencies=guarded)
    app.include_router(session_api.router)
    # Trace reads expose prompt previews only when TRACE_INCLUDE_PROMPTS is enabled.
    app.include_router(traces_api.router)
    return app


app = create_app()


def main() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(app, host="0.0.0.0", port=settings.agent_api_port)


if __name__ == "__main__":
    main()
