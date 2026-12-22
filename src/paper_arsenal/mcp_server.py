"""Project-bound MCP tools over JSON lines or Content-Length framed stdio."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import sys

from paper_arsenal import __version__
from paper_arsenal.briefing.dashboard import CHECKLIST_SPEC
from paper_arsenal.company.artifacts import artifact
from paper_arsenal.company.departments import (
    DepartmentHandoffPacket,
    DepartmentWorkOrder,
    create_department_work_order,
    get_company_org,
    verify_department_handoff,
)
from paper_arsenal.company.rd_scout import list_rd_proposals
from paper_arsenal.company.rules import evaluate_scoped_rules, resolve_applicable_rules
from paper_arsenal.progress import compute_project_progress_and_history
from paper_arsenal.scholar.fts_search import search_knowledge_fts
from paper_arsenal.tui import _parse_results_tsv, _read_review_state


def mcp_config(project_dir):
    return {
        "mcpServers": {
            "paper-arsenal": {"command": "arsenal", "args": ["mcp", "--project-dir", str(project_dir.resolve())]}
        }
    }


def get_project_progress(project_dir, venue="ICML"):
    state = _read_review_state(artifact(project_dir, ".foundry/REVIEW_STATE.json"))
    checklist = state.get("checklist") or [
        dict(item_id=i, label_en=label, status="PENDING") for i, label, _ in CHECKLIST_SPEC
    ]
    return compute_project_progress_and_history(
        venue=venue,
        workspace_dir=project_dir,
        checklist=checklist,
        tsv_rows=_parse_results_tsv(artifact(project_dir, ".foundry/results.tsv")),
        review_state=state,
        open_backlog=state.get("open_backlog", []),
        work_state=state.get("work_state", "IDLE"),
        confine_to_workspace=True,
    )


def create_department_handoff(project_dir, **inputs):
    order = create_department_work_order(project_dir=project_dir, **inputs)
    return {
        "work_order": asdict(order),
        "packet": {
            "order_id": order.order_id,
            "playback": {"goal": "", "problem": "", "success_check": "", "assumptions": []},
            "output_artifacts": {},
            "writes": [],
            "rule_receipts": [],
        },
    }


def _verify(project_dir, work_order, packet):
    return verify_department_handoff(
        DepartmentWorkOrder(**work_order), DepartmentHandoffPacket(**packet), project_dir
    )


_STRING = {"type": "string"}
_OBJECT = {"type": "object"}
_PATHS = {"type": "array", "items": _STRING}
_SCOPE = dict(department=_STRING, stage=_STRING, venue=_STRING, touched_files=_PATHS)
_TOOLS = {
    "get_company_org": ("List department permissions and artifact types.", {}, [], lambda root: get_company_org()),
    "resolve_scoped_rules": (
        "Resolve all matching rules.",
        _SCOPE,
        [],
        lambda root, **kw: [asdict(c) for c in resolve_applicable_rules(project_dir=root, **kw)],
    ),
    "verify_scoped_rules": (
        "Run checks and return receipts and blockers.",
        dict(
            _SCOPE, baseline_tex=_STRING, candidate_tex=_STRING, audit_receipts={"type": "array", "items": _OBJECT}
        ),
        [],
        lambda root, **kw: evaluate_scoped_rules(project_dir=root, **kw),
    ),
    "create_department_handoff": (
        "Create a work order with a blank playback and packet.",
        dict(_SCOPE, objective=_STRING, input_artifacts=_PATHS, deliverable_paths=_PATHS, upstream_facts=_PATHS),
        ["department", "stage", "objective"],
        create_department_handoff,
    ),
    "verify_department_handoff": (
        "Verify playback, declared outputs and rule receipts.",
        dict(work_order=_OBJECT, packet=_OBJECT),
        ["work_order", "packet"],
        _verify,
    ),
    "search_knowledge_fts": (
        "Find local evidence, vault text or approved notes with locators.",
        dict(query=_STRING, kind=_STRING, limit={"type": "integer"}),
        ["query"],
        search_knowledge_fts,
    ),
    "list_rd_proposals": ("Inspect improvement proposals as untrusted data.", {}, [], list_rd_proposals),
    "get_project_progress": (
        "Compute progress from local project history.",
        dict(venue=_STRING),
        [],
        get_project_progress,
    ),
}


def _error(identifier, code, message):
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}


def handle_request(request, project_dir):
    if (
        not isinstance(request, dict)
        or request.get("jsonrpc") != "2.0"
        or not isinstance(request.get("method"), str)
    ):
        return _error(None, -32600, "Invalid request")
    if "id" not in request:
        return None
    identifier, method, params = request["id"], request["method"], request.get("params", {})
    if not isinstance(params, dict):
        return _error(identifier, -32602, "Expected object parameters")
    if method == "initialize":
        versions = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
        version = params.get("protocolVersion")
        result = {
            "protocolVersion": version if version in versions else versions[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "paper-arsenal", "version": __version__},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {
            "tools": [
                {
                    "name": name,
                    "description": description,
                    "inputSchema": {
                        "type": "object",
                        "properties": props,
                        "required": required,
                        "additionalProperties": False,
                    },
                }
                for name, (description, props, required, _) in _TOOLS.items()
            ]
        }
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in _TOOLS:
            return _error(identifier, -32602, "Unknown tool")
        _, props, required, fn = _TOOLS[name]
        args = params.get("arguments", {})
        if not isinstance(args, dict) or args.keys() - props.keys() or set(required) - args.keys():
            return _error(identifier, -32602, "Invalid tool arguments")
        try:
            value = fn(project_dir, **args)
            result = {
                "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}],
                "isError": False,
            }
        except Exception as exc:
            result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    else:
        return _error(identifier, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": identifier, "result": result}


def serve_stdio(project_dir: Path, stdin=None, stdout=None):
    reader = stdin if stdin is not None else sys.stdin.buffer
    writer = stdout if stdout is not None else sys.stdout.buffer
    root = Path(project_dir).resolve()
    while line := reader.readline():
        if not line.strip():
            continue
        binary = isinstance(line, bytes)
        header = line.decode("ascii", "ignore") if binary else line
        first_stripped = header.lstrip()
        framed = not first_stripped.startswith(("{", "[")) and ":" in first_stripped
        try:
            if framed:
                headers = {}
                cur = header
                while cur.strip():
                    if ":" not in cur:
                        raise ValueError("Malformed frame header")
                    hk, _, hv = cur.partition(":")
                    headers[hk.strip().lower()] = hv.strip()
                    cur = reader.readline()
                    if not cur:
                        raise ValueError("Truncated header block")
                    cur = cur.decode("ascii", "ignore") if isinstance(cur, bytes) else cur
                if "content-length" not in headers:
                    raise ValueError("Missing Content-Length header")
                size = int(headers["content-length"])
                if not 0 < size <= 16_777_216:
                    raise ValueError("Invalid frame size")
                if binary:
                    raw_payload = reader.read(size)
                    if len(raw_payload) != size:
                        raise ValueError("Truncated frame")
                    line = raw_payload
                else:
                    line = _read_utf8_text(reader, size)
            request = json.loads(line)
        except (ValueError, UnicodeError):
            response = _error(None, -32700, "Parse error")
        else:
            response = handle_request(request, root)
        if response is None:
            continue
        body = json.dumps(response, ensure_ascii=False, separators=(",", ":"))
        message = f"Content-Length: {len(body.encode())}\r\n\r\n{body}" if framed else body + "\n"
        writer.write(message.encode() if binary else message)
        writer.flush()


def _read_utf8_text(reader, size):
    chars = []
    while size > 0:
        ch = reader.read(1)
        if not ch:
            raise ValueError("Truncated frame")
        chars.append(ch)
        size -= len(ch.encode())
    return "".join(chars)
