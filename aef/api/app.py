"""The review page. It listens on this machine only, and every decision needs the passphrase."""

from __future__ import annotations

from pathlib import Path
from threading import Lock
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from aef.core.governance.decisions import LEVELS, IntegrityError
from aef.core.governance.keys import WrongPassphrase
from aef.service import Service

STATIC = Path(__file__).parent / "static"


class Key(BaseModel):
    passphrase: str = Field(min_length=10, max_length=500)


class Decision(BaseModel):
    action: Literal["approve", "reject", "revoke"]
    content_hash: str
    passphrase: str = Field(max_length=500)
    reason: str = Field(default="", max_length=500)


def build(service: Service, port: int) -> FastAPI:
    app = FastAPI(title="AEF", docs_url=None, redoc_url=None, openapi_url=None)
    origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    one_at_a_time = Lock()  # Opening the key is slow on purpose. This keeps guesses in single file.

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        if request.method != "GET" and request.headers.get("origin") not in origins:
            return JSONResponse({"error": "Requests from other pages are refused."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    # Added last so it runs first: a name that is not this machine never reaches the app.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(WrongPassphrase)
    async def wrong(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"error": str(error)}, 403)

    @app.exception_handler(ValueError)
    @app.exception_handler(IntegrityError)
    async def refused(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"error": str(error)}, 409)

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        return service.overview() | {"levels": LEVELS}

    @app.get("/api/proposals/{proposal_id}")
    def proposal(proposal_id: str) -> dict[str, Any]:
        return service.proposal(proposal_id)

    @app.post("/api/proposals/{proposal_id}/decide")
    def decide(proposal_id: str, body: Decision) -> dict[str, Any]:
        with one_at_a_time:
            return service.decide(proposal_id, body.action, body.passphrase, body.content_hash, body.reason)

    @app.post("/api/key")
    def key(body: Key) -> dict[str, str]:
        with one_at_a_time:
            return service.create_key(body.passphrase)

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
