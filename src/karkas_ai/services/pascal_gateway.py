"""The stock Pascal editor behind the portal's sign-in.

Pascal's own server (`pascal start`, the official runtime, unchanged) listens on loopback only
with `PASCAL_AUTH=proxy`: it trusts whoever reaches it. This gateway is that "whoever": it
answers on its own https port, reads the portal session cookie and forwards to Pascal.

- ГИП: the whole editor (edit, export, share).
- Прораб, гость: read only — the project's viewer (`/embed/<id>`) and the static files it
  loads; any other page opens the viewer instead, and nothing can be written.
- Not signed in: the portal's sign-in, which comes back here afterwards.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from urllib.parse import quote, urlsplit

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Route

from karkas_ai.services import activity
from karkas_ai.services.auth import SESSION_COOKIE, Principal, lookup_token

# What Pascal's viewer page loads besides itself: Next's bundles and the files of its public/
# folder (the same list as the runtime's own auth matcher in apps/editor/proxy.ts).
_VIEWER_FILES = re.compile(
    r"^/(?:_next/|(?:audios|demos|fonts|hdri|icons|items|material)/|favicon\.ico$|[^/]+\.svg$)"
)
_VIEWER_PAGE = re.compile(r"^/embed/[^/]+/?$")
# Models a scene refers to (`artifact://<sha256>`: scans, imported models), content-addressed.
_VIEWER_ARTIFACT = re.compile(r"^/api/artifacts/[0-9a-f]{64}$")
# Hop-by-hop headers are the connection's own, never forwarded.
_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}


def viewer_may_open(method: str, path: str) -> bool:
    """Whether a read-only person (прораб, гость) may make this request."""
    return method in ("GET", "HEAD") and bool(
        _VIEWER_PAGE.match(path) or _VIEWER_FILES.match(path) or _VIEWER_ARTIFACT.match(path)
    )


def _own_page(origin: str, host: str) -> bool:
    page = urlsplit(origin)
    return page.scheme == "https" and bool(host) and page.netloc.lower() == host.lower()


def create_gateway(
    *,
    upstream: str,
    project: str,
    tokens: dict[str, Principal],
    auth_enabled: bool,
    portal_port: int,
    transport: httpx.AsyncBaseTransport | None = None,
    session: Callable[[str | None], Principal | None] | None = None,
    may_edit: Callable[[Principal], bool] | None = None,
) -> Starlette:
    """The gateway app. `portal_port`: the portal's https port on the same host (sign-in).

    `session` resolves a team member's portal session (services/team.py); `may_edit` says
    who gets the whole editor (default: the lead engineer only), the rest the viewer.
    """
    editor = may_edit or (lambda who: who.role == "gip")
    client = httpx.AsyncClient(
        base_url=upstream, timeout=httpx.Timeout(60.0, read=None), transport=transport
    )
    local = Principal(name="Локальный режим (без авторизации)", role="gip")

    async def principal_of(request: Request) -> Principal | None:
        if not auth_enabled:
            return local
        cookie = request.cookies.get(SESSION_COOKIE)
        who = lookup_token(tokens, cookie)
        if who is None and session is not None:
            who = await run_in_threadpool(session, cookie)
        return who

    async def forward(request: Request) -> Response:
        path = request.url.path
        who = await principal_of(request)
        if who is None:
            back = f"/go/pascal{path}" + (f"?{request.url.query}" if request.url.query else "")
            portal = f"https://{request.url.hostname}:{portal_port}"
            return RedirectResponse(f"{portal}/?next={quote(back, safe='')}", status_code=302)
        activity.touch(who)
        if not editor(who) and not viewer_may_open(request.method, path):
            if request.method in ("GET", "HEAD") and not path.startswith("/api/"):
                return RedirectResponse(f"/embed/{project}", status_code=302)
            return JSONResponse(
                {"detail": "Править модель может ведущий объекта или раздела дизайна."},
                status_code=403,
            )
        if path == "/" and request.method == "GET":
            return RedirectResponse(f"/project/{project}", status_code=302)

        headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
        headers.pop("cookie", None)  # the portal session stays with the portal
        headers["x-forwarded-proto"] = "https"
        headers["x-forwarded-host"] = request.headers.get("host", "")
        # Pascal writes only for a page of its own address, and it knows itself by the loopback
        # one. The check is made here, against the address people use: a page of this gateway
        # passes as Pascal's own, any other site's keeps its origin and is refused by Pascal.
        origin = headers.get("origin")
        if origin is not None and _own_page(origin, request.headers.get("host", "")):
            headers["origin"] = upstream
        upstream_request = client.build_request(
            request.method,
            path,
            params=request.url.query,
            headers=headers,
            # scene saves are whole JSON documents: read, then forwarded in one piece
            content=None if request.method in ("GET", "HEAD") else await request.body(),
        )
        try:
            reply = await client.send(upstream_request, stream=True)
        except httpx.ConnectError:
            return JSONResponse(
                {"detail": "Редактор 3D-модели не запущен. Сообщите ГИП."}, status_code=502
            )
        out = [(k, v) for k, v in reply.headers.multi_items() if k.lower() not in _HOP]
        response = StreamingResponse(
            reply.aiter_raw(),
            status_code=reply.status_code,
            background=BackgroundTask(reply.aclose),
        )
        response.raw_headers = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in out]
        return response

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        yield
        await client.aclose()

    methods = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    return Starlette(routes=[Route("/{path:path}", forward, methods=methods)], lifespan=lifespan)
