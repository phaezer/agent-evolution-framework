"""The review page. It listens on this machine only, and every decision needs the passphrase or a passkey."""

from __future__ import annotations

import secrets
from pathlib import Path
from threading import Lock
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from aef import view
from aef.core.governance.decisions import LEVELS, IntegrityError
from aef.core.governance.keys import Passkey, Unlock, WrongPassphrase
from aef.page import identity
from aef.service import Service

STATIC = Path(__file__).parent / "static"


class Key(BaseModel):
    passphrase: str = Field(min_length=10, max_length=500)


class PasskeyBody(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,1400}$")
    secret: str = Field(pattern=r"^[0-9a-f]{64}$")

    def value(self) -> Passkey:
        return Passkey(self.id, self.secret)


class Unlocked(BaseModel):
    """Exactly one of the two."""

    passphrase: str | None = Field(default=None, max_length=500)
    passkey: PasskeyBody | None = None

    @model_validator(mode="after")
    def one(self) -> Unlocked:
        if (self.passphrase is None) == (self.passkey is None):
            raise ValueError("Send the passphrase or a passkey.")
        return self

    def unlock(self) -> Unlock:
        return self.passkey.value() if self.passkey else self.passphrase or ""


class NewPasskey(Unlocked):
    new: PasskeyBody
    input: str = Field(pattern=r"^[0-9a-f]{64}$")


class RemovePasskey(Unlocked):
    remove: str = Field(max_length=1400)


class NewPassphrase(Unlocked):
    new: str = Field(min_length=10, max_length=500)


class Decision(Unlocked):
    action: Literal["approve", "reject", "revoke"]
    content_hash: str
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

    @app.get("/api/page")
    def which() -> dict[str, Any]:
        return identity(service.home)

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        data = service.overview()
        return data | {"levels": LEVELS, "view": view.overview(data)}

    @app.get("/api/proposals/{proposal_id}")
    def proposal(proposal_id: str) -> dict[str, Any]:
        found = service.proposal(proposal_id)
        return found | {"view": view.card(found)}

    @app.post("/api/proposals/{proposal_id}/decide")
    def decide(proposal_id: str, body: Decision) -> dict[str, Any]:
        with one_at_a_time:
            return service.decide(proposal_id, body.action, body.unlock(), body.content_hash, body.reason)

    @app.post("/api/key")
    def key(body: Key) -> dict[str, str]:
        with one_at_a_time:
            return service.create_key(body.passphrase)

    @app.post("/api/passkeys/begin")
    def begin(body: Unlocked) -> dict[str, str]:
        """Checked first, so a wrong passphrase leaves no useless passkey on the device."""
        with one_at_a_time:
            service.key.unlock(body.unlock())
        return {"input": secrets.token_hex(32)}

    @app.post("/api/passkeys")
    def add(body: NewPasskey) -> dict[str, bool]:
        with one_at_a_time:
            service.add_passkey(body.unlock(), body.new.value(), body.input)
        return {"ok": True}

    @app.post("/api/passkeys/remove")
    def remove(body: RemovePasskey) -> dict[str, bool]:
        with one_at_a_time:
            service.remove_passkey(body.unlock(), body.remove)
        return {"ok": True}

    @app.post("/api/passphrase")
    def passphrase(body: NewPassphrase) -> dict[str, bool]:
        with one_at_a_time:
            service.set_passphrase(body.unlock(), body.new)
        return {"ok": True}

    @app.get("/", response_model=None)
    def page(request: Request) -> Response:
        if request.url.hostname == "127.0.0.1":  # Browsers allow passkeys on a name, never on an address.
            return RedirectResponse(f"http://localhost:{port}/")
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
