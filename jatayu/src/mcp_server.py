"""JATAYU MCP server (stdio, no third-party dependencies).

Implements the parts of the Model Context Protocol that Kiro needs for tools:
``initialize``, ``tools/list`` and ``tools/call``, over newline-delimited JSON-RPC.

Tools:
    query_osv          Known vulnerabilities for one package version (OSV database).
    list_failed_runs   Recent failed GitHub Actions runs for a public repository.

Run it from the repository root:  ``python -m src.mcp_server``  (from ``jatayu/``).
Configured for Kiro in ``.kiro/settings/mcp.json``.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

from src.api.exceptions import JataayuError
from src.validation import parse_github_repo

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "jatayu-forensics", "version": "0.1.0"}
OSV_URL = "https://api.osv.dev/v1/query"
GITHUB_API = os.getenv("JATAYU_GITHUB_API_BASE", "https://api.github.com")
TIMEOUT = 20
ECOSYSTEMS = {"npm", "PyPI", "Go", "crates.io", "Maven", "RubyGems", "NuGet", "Packagist"}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "query_osv",
        "description": "List known vulnerabilities (OSV) affecting one package version.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "package": {"type": "string", "description": "Package name, e.g. express"},
                "ecosystem": {"type": "string", "enum": sorted(ECOSYSTEMS)},
                "version": {"type": "string", "description": "Exact version, e.g. 3.21.2"},
            },
            "required": ["package", "ecosystem", "version"],
        },
    },
    {
        "name": "list_failed_runs",
        "description": "List recent failed GitHub Actions runs for a public repository.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "owner/name or a github.com URL"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 30, "default": 10},
            },
            "required": ["repo"],
        },
    },
]


def _http_json(request: urllib.request.Request) -> Any:
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - fixed https hosts
        return json.loads(response.read().decode("utf-8"))


def query_osv(package: str, ecosystem: str, version: str) -> dict[str, Any]:
    """Query OSV for one package version."""
    if ecosystem not in ECOSYSTEMS:
        raise ValueError(f"ecosystem must be one of {sorted(ECOSYSTEMS)}")
    if not package or len(package) > 214 or not version or len(version) > 100:
        raise ValueError("package and version are required and must be reasonably short")
    body = json.dumps({"package": {"name": package, "ecosystem": ecosystem}, "version": version}).encode()
    request = urllib.request.Request(OSV_URL, data=body, headers={"Content-Type": "application/json"})
    vulns = _http_json(request).get("vulns", [])
    return {
        "package": package,
        "ecosystem": ecosystem,
        "version": version,
        "count": len(vulns),
        "vulnerabilities": [
            {"id": v.get("id"), "summary": v.get("summary", ""), "aliases": v.get("aliases", [])} for v in vulns[:25]
        ],
    }


def list_failed_runs(repo: str, limit: int = 10) -> dict[str, Any]:
    """List recent failed workflow runs."""
    owner, name = parse_github_repo(repo)
    limit = max(1, min(int(limit), 30))
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.getenv("JATAYU_GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"{GITHUB_API}/repos/{owner}/{name}/actions/runs?status=failure&per_page={limit}"
    runs = _http_json(urllib.request.Request(url, headers=headers)).get("workflow_runs", [])
    return {
        "repo": f"{owner}/{name}",
        "count": len(runs),
        "runs": [
            {
                "id": run.get("id"),
                "name": run.get("name"),
                "conclusion": run.get("conclusion"),
                "created_at": run.get("created_at"),
                "url": run.get("html_url"),
            }
            for run in runs
        ],
    }


HANDLERS = {"query_osv": query_osv, "list_failed_runs": list_failed_runs}


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Run a tool and return an MCP ``tools/call`` result. Errors are reported, not raised."""
    handler = HANDLERS.get(name)
    if handler is None:
        return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
    try:
        result = handler(**arguments)
    except (ValueError, TypeError, JataayuError) as exc:
        return {"content": [{"type": "text", "text": f"Invalid input: {exc}"}], "isError": True}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"content": [{"type": "text", "text": f"Upstream unavailable: {exc}"}], "isError": True}
    return {"content": [{"type": "text", "text": json.dumps(result, indent=2)}], "isError": False}


def handle(message: dict[str, Any]) -> dict[str, Any] | None:
    """Handle one JSON-RPC message. Returns None for notifications."""
    method = message.get("method")
    request_id = message.get("id")
    if request_id is None:  # notification, for example notifications/initialized
        return None
    if method == "initialize":
        result: Any = {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        }
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = message.get("params") or {}
        result = call_tool(str(params.get("name", "")), params.get("arguments") or {})
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main() -> None:
    """Serve JSON-RPC over stdin and stdout, one message per line."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply: dict[str, Any] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        else:
            reply = handle(message) if isinstance(message, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
