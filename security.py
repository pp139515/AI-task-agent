"""Request checks shared by the tool server and the web UI.

Both servers can act on the user's real accounts, and any website open in the
user's browser can send requests to localhost. Requiring a JSON content type
makes browsers ask permission (a CORS preflight) before a cross-site request,
which these servers never grant. TrustedHostMiddleware covers DNS rebinding,
where a website points its own domain name at localhost.
"""
from fastapi import FastAPI, HTTPException, Request
from starlette.middleware.trustedhost import TrustedHostMiddleware

import config


def restrict_hosts(app: FastAPI) -> None:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


def require_json(request: Request) -> None:
    content_type = request.headers.get("content-type", "")
    if content_type.split(";")[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json.")
