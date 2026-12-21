"""A minimal client of the local Pascal MCP service (karkas-pascal.service).

Pascal's own commands edit its projects; every command is a revision in Pascal's store. The
service writes its address and bearer token to ~/.pascal/run when it starts (loopback only).
Used by the build scripts and by the portal (own models placed into the master project).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx

# A second Pascal (the check instance, scripts/dev_desk.py) runs under its own home.
RUN_DIR = Path(os.environ.get("KARKAS_PASCAL_RUN_DIR") or Path.home() / ".pascal" / "run")


class PascalMcpError(RuntimeError):
    """The Pascal MCP service is not reachable or refused a command."""


class PascalMcp:
    """A minimal client of Pascal's MCP service (streamable HTTP, JSON-RPC)."""

    def __init__(self, run_dir: Path = RUN_DIR) -> None:
        try:
            info = json.loads((run_dir / "mcp.json").read_text(encoding="utf-8"))
            token = (run_dir / "mcp-token").read_text(encoding="utf-8").strip()
        except (OSError, ValueError) as exc:
            raise PascalMcpError("Pascal MCP is not running (karkas-pascal.service).") from exc
        self._url = info["url"]
        self._headers = {
            "content-type": "application/json",
            "accept": "application/json, text/event-stream",
            "authorization": f"Bearer {token}",
        }
        self._client = httpx.Client(timeout=httpx.Timeout(600.0))
        self._id = 0
        self._rpc(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "karkas-desk", "version": "1"},
            },
        )
        self._rpc("notifications/initialized", notify=True)

    def _rpc(
        self, method: str, params: dict[str, Any] | None = None, *, notify: bool = False
    ) -> Any:
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        if not notify:
            self._id += 1
            message["id"] = self._id
        reply = self._client.post(self._url, json=message, headers=self._headers)
        reply.raise_for_status()
        if "mcp-session-id" in reply.headers:
            self._headers["mcp-session-id"] = reply.headers["mcp-session-id"]
        if notify or not reply.text.strip():
            return None
        if reply.text.lstrip().startswith("{"):
            return json.loads(reply.text)
        for line in reply.text.splitlines():  # an event stream: the answer to this request
            if line.startswith("data:"):
                data = json.loads(line[5:])
                if data.get("id") == message["id"]:
                    return data
        raise PascalMcpError(f"{method}: no answer")

    def call(self, name: str, arguments: dict[str, Any]) -> Any:
        answer = self._rpc("tools/call", {"name": name, "arguments": arguments})
        if "error" in answer:
            raise PascalMcpError(f"{name}: {answer['error']}")
        result = answer["result"]
        text = "".join(part.get("text", "") for part in result.get("content", []))
        if result.get("isError"):
            raise PascalMcpError(f"{name} refused: {text[:2000]}")
        try:
            return json.loads(text)
        except ValueError:
            return text

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PascalMcp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
