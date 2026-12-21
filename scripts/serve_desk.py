"""Run the portal: plain http, and https next to it when KARKAS_HTTPS_PORT is set.

Both listeners serve the same app in one process (one job queue, one set of locks); only
the http one runs the app's startup and shutdown. The https certificate comes from the
server's own CA (services/local_tls.py) and covers every address the portal is reached by.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import signal
from collections.abc import Iterator

import uvicorn

from karkas_ai.config import Settings
from karkas_ai.services import team
from karkas_ai.services.auth import parse_tokens
from karkas_ai.services.local_tls import detect_hosts, ensure_certificates
from karkas_ai.services.object_template import load_template
from karkas_ai.services.pascal_gateway import create_gateway


class _Server(uvicorn.Server):
    """A uvicorn server that leaves signal handling to the caller (two run side by side)."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


async def _serve(host: str, port: int, https_port: int | None, settings: Settings) -> None:
    servers = [_Server(uvicorn.Config("karkas_ai.app:app", host=host, port=port))]
    if https_port:
        hosts = settings.tls_hosts_list() or detect_hosts()
        tls = ensure_certificates(settings.tls_dir, hosts)
        print(f"HTTPS on port {https_port} for: {', '.join(tls.hosts)}", flush=True)
        servers.append(
            _Server(
                uvicorn.Config(
                    "karkas_ai.app:app",
                    host=host,
                    port=https_port,
                    ssl_certfile=str(tls.cert),
                    ssl_keyfile=str(tls.key),
                    lifespan="off",
                )
            )
        )
        if settings.pascal_port:
            # The stock Pascal editor behind the portal sign-in, on its own https port
            gateway = create_gateway(
                upstream=settings.pascal_upstream,
                project=settings.pascal_project,
                tokens=parse_tokens(settings.auth_tokens),
                auth_enabled=not settings.auth_disabled,
                portal_port=https_port,
                session=team.principal_for_session,
                may_edit=lambda who: team.may_edit_model(
                    who, load_template(settings.object_template_path).model_sections
                ),
            )
            print(f"Pascal editor on port {settings.pascal_port} -> {settings.pascal_upstream}")
            servers.append(
                _Server(
                    uvicorn.Config(
                        gateway,
                        host=host,
                        port=settings.pascal_port,
                        ssl_certfile=str(tls.cert),
                        ssl_keyfile=str(tls.key),
                    )
                )
            )
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):

        def stop() -> None:
            for server in servers:
                server.should_exit = True

        loop.add_signal_handler(sig, stop)
    await asyncio.gather(*(server.serve() for server in servers))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    settings = Settings()
    asyncio.run(_serve(args.host, args.port, settings.https_port, settings))


if __name__ == "__main__":
    main()
