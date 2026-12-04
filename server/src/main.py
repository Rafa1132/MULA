from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from .common import database
from .common import config
from .features.claude_code import service as claude_service
from .features.claude_code.runner import TurnError
from .features.auth import router as auth_router
from .features.operator import router as operator_router
from .features.voice import router as voice_router
from .features.memory.routes import router as memory_router
from .features.workspaces.routes import router as workspaces_router
from .features.orchestrator.routes import router as orchestrator_router
from .features.board.routes import router as board_router
from .features.cli_adapters.routes import router as cli_router
from .features.chats.routes import router as chats_router
from .features.connect.routes import router as connect_router
from .features.claude_code.routes import router as claude_router
from .features.icm.routes import icm_router, icm_workspaces_router, inventory_router
from .features.channels.whatsapp.routes import router as whatsapp_router
from .features.knowledge.routes import router as knowledge_router
from .features.support.routes import router as support_router
from .features.workspace_mcp.tools import ProjectPath, gateway as workspace_mcp_gateway
from .features.workspace_mcp.routes import router as agent_connections_router
from .features.workspace_mcp.oauth_routes import router as mcp_oauth_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The schema is owned by the migration step (server/scripts/migrate.py), which runs with the
    # table owner's login before the app starts. The app's own login may only read and write rows,
    # so here it only checks that the schema is current and refuses to serve otherwise.
    try:
        database.ensure_current()
    except (database.DatabaseNotConfigured, database.SchemaFromOldMigrations, database.SchemaNotCurrent) as error:
        raise RuntimeError(str(error)) from error
    except Exception as error:
        raise RuntimeError(f"The application database is not reachable: {type(error).__name__}. Check MULA_DATABASE_URL and that PostgreSQL is running.") from error
    # A mounted app's own lifespan does not run, so start the workspace tools here.
    async with workspace_mcp_gateway.running():
        try:
            yield
        finally:
            database.close()


app = FastAPI(title="LARAS AI Backend", version="0.2.0", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(operator_router)
app.include_router(voice_router)
app.include_router(memory_router)
app.include_router(board_router)
app.include_router(cli_router)
app.include_router(chats_router)
app.include_router(connect_router)
app.include_router(claude_router)
app.include_router(icm_workspaces_router)
app.include_router(inventory_router)
app.include_router(icm_router)
app.include_router(agent_connections_router)
app.include_router(mcp_oauth_router)
app.include_router(knowledge_router)
app.include_router(support_router)
app.include_router(whatsapp_router)
app.include_router(workspaces_router)
app.include_router(orchestrator_router)
# Project workspaces for outside coding agents (Codex, Claude Code), signed in with a Mula Connect key.
app.mount("/workspace-mcp", workspace_mcp_gateway)
app.add_middleware(ProjectPath)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    # Credential validation responses must not echo the submitted password.
    if request.url.path.startswith("/api/auth/"):
        return JSONResponse(status_code=422, content={
            "detail": "Use a valid username (3–40 characters) and a password of 10–128 characters."
        })
    if request.url.path.startswith("/api/memory"):
        return JSONResponse(status_code=422, content={"detail": "Choose a valid memory file, content and revision, or a search question of up to 1,000 characters."})
    if request.url.path.startswith("/api/board"):
        # Card text stays out of the answer, like chat messages.
        return JSONResponse(status_code=422, content={"detail": "Use a card title of 1–200 characters, notes up to 4,000, a comment of 1–2,000, a column of To do, In progress, Review or Done, and one of the project's teammates, or nobody."})
    if request.url.path.startswith("/api/claude"):
        return JSONResponse(status_code=422, content={"detail": "Give a folder's full path (or none for the private folder), or allow or deny."})
    if request.url.path.startswith(("/api/workspaces", "/api/inventory", "/api/icm")):
        return JSONResponse(status_code=422, content={"detail": "Choose an agent by its name (lowercase letters, digits and hyphens) and a chat of this project."})
    if request.url.path.startswith("/api/cli"):
        # Task text is untrusted and may hold business data; never echo it back.
        return JSONResponse(status_code=422, content={"detail": "Choose a backend and use a task of 1–8,000 characters."})
    if request.url.path.startswith(("/api/channels", "/api/knowledge", "/api/support")):
        # Field names and rules only: never the submitted values (an access token, app secret, or
        # customer and knowledge text).
        problems = []
        for item in error.errors():
            field = ".".join(str(part) for part in item.get("loc", ())[1:]) or "request"
            problems.append(f"{field}: {str(item.get('msg', 'invalid')).removeprefix('Value error, ')}")
        return JSONResponse(status_code=422, content={"detail": "Check these fields. " + "; ".join(problems[:6])})
    if request.url.path.startswith("/api/agents/"):
        # Validation errors must not echo uploaded business rows to clients/logs.
        return JSONResponse(status_code=422, content={
            "detail": "Use a message of 1–8,000 characters and, optionally, one UTF-8 CSV up to 50 KB with a filename of at most 120 characters."
        })
    return await request_validation_exception_handler(request, error)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "runtime": "claude-code"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    # Chat is what readiness gates: the Claude Code CLI being installed and logged in.
    try:
        await claude_service.readiness()
    except TurnError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"status": "ok", "runtime": "claude-code"}
