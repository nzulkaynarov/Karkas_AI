"""Build the EH house in a Pascal project with Pascal's own commands.

    uv run python scripts/pascal_build_eh.py --scene yangibazar

1. `scripts/eh_table_to_pascal.py` (CAD runtime Python) turns the measurement table and the
   base model into Pascal arguments.
2. The local Pascal MCP service (karkas-pascal.service; its address and token are in
   ~/.pascal/run) clears the project and builds: `author_scene` (walls, openings, rooms),
   the storey height, `set_floor_foundation` (the raised floor), the lot, `create_roof`.
   Every command is a revision of the project in Pascal's own store.
3. The plot around the house goes back in (scripts/build_pascal_context.py; clearing the
   project removed it), unless --without-plot.
4. It prints what Pascal resolved (wall heights, floor, roof) and `verify_scene`'s issues.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
CAD_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")
RUN_DIR = Path.home() / ".pascal" / "run"


class PascalMcp:
    """A minimal client of Pascal's MCP service (streamable HTTP, JSON-RPC)."""

    def __init__(self) -> None:
        info = json.loads((RUN_DIR / "mcp.json").read_text(encoding="utf-8"))
        token = (RUN_DIR / "mcp-token").read_text(encoding="utf-8").strip()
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
                "clientInfo": {"name": "karkas-pascal-build", "version": "1"},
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
        raise RuntimeError(f"{method}: no answer")

    def call(self, name: str, arguments: dict[str, Any]) -> Any:
        answer = self._rpc("tools/call", {"name": name, "arguments": arguments})
        if "error" in answer:
            raise RuntimeError(f"{name}: {answer['error']}")
        result = answer["result"]
        text = "".join(part.get("text", "") for part in result.get("content", []))
        if result.get("isError"):
            raise RuntimeError(f"{name} refused: {text[:2000]}")
        try:
            return json.loads(text)
        except ValueError:
            return text


def build(scene: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "eh.json"
        subprocess.run(
            [str(CAD_PYTHON), str(ROOT / "scripts" / "eh_table_to_pascal.py"), str(out)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        gen = json.loads(out.read_text(encoding="utf-8"))

    pascal = PascalMcp()
    pascal.call("load_scene", {"id": scene})
    pascal.call(
        "clear_scene", {"reason": "rebuild the EH from the measurement table and base model"}
    )
    report = pascal.call("author_scene", {"payload": gen["author_scene"], "replace": True})
    defects = [d for d in report.get("defects", []) if d.get("code") != "compile_failed"]
    print("author_scene:", {k: report.get(k) for k in ("walls", "doors", "windows", "rooms")})
    if defects:
        raise RuntimeError(f"author_scene defects: {defects}")

    levels = pascal.call("list_levels", {})["levels"]
    level = next(item["id"] for item in levels if item["role"] == "occupied")
    nodes = pascal.call("get_scene", {})["nodes"]
    plate = next(
        n
        for n in nodes.values()
        if n["type"] == "slab" and n.get("plateRole") == "base" and n["parentId"] == level
    )
    walls = [n for n in nodes.values() if n["type"] == "wall" and n["parentId"] == level]
    # Pascal's storey height runs from the level base; its default floor top stands
    # `plate.elevation` above it. Walls as tall as the storey follow its plane, so a raised
    # floor keeps their tops where the table has them.
    body = max(w["height"] for w in walls)
    storey = round(body + plate["elevation"], 6)
    pascal.call(
        "apply_patch",
        {
            "patches": [
                {"op": "update", "id": level, "data": {"height": storey}},
                *(
                    {"op": "update", "id": w["id"], "data": {"height": storey}}
                    for w in walls
                    if abs(w["height"] - body) < 1e-6
                ),
            ]
        },
    )
    pascal.call("set_floor_foundation", {"slabId": plate["id"], "patch": gen["floor"]})
    site = next(n for n in nodes.values() if n["type"] == "site")
    polygon = {**site.get("polygon", {}), "type": "polygon", "points": gen["site"]}
    pascal.call(
        "apply_patch",
        {
            "patches": [
                {"op": "update", "id": site["id"], "data": {"polygon": polygon}},
            ]
        },
    )
    print("roof:", pascal.call("create_roof", {**gen["create_roof"], "levelId": level})["message"])

    resolved = pascal.call("get_walls", {"levelId": level})["walls"]
    print("wall body heights:", sorted({round(w["resolvedHeight"], 4) for w in resolved}))
    issues = pascal.call("verify_scene", {}).get("issues", [])
    for issue in issues:
        print(f"verify: {issue['type']} ({issue.get('severity', 'error')})")
    status = pascal.call("get_project_status", {"id": scene})
    print("version:", status["version"], "nodes:", status["nodeCount"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scene", required=True, help="Pascal project id, e.g. yangibazar")
    parser.add_argument("--without-plot", action="store_true", help="the house alone")
    args = parser.parse_args()
    build(args.scene)
    if not args.without_plot:
        sys.path[:0] = [str(ROOT)]
        from scripts.build_pascal_context import attach_plot_context

        attach_plot_context(args.scene)
    return 0


if __name__ == "__main__":
    sys.exit(main())
