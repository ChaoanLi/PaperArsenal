"""CLI plumbing for the same operations exposed over MCP."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import sys

from . import departments, rd_scout, rules
from paper_arsenal.scholar.fts_search import search_knowledge_fts


def add_company_commands(sub):
    def command(group, name, help_text):
        parser = group.add_parser(name, help=help_text)
        parser.add_argument("--project-dir", type=Path, default=Path("."))
        parser.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
        parser.set_defaults(company_handler=run_company_command)
        return parser

    def scope(parser, required=False):
        parser.add_argument("--department", required=required, default="*")
        parser.add_argument("--stage", required=required, default="*")
        parser.add_argument("--venue", default="ICML" if required else "*")
        parser.add_argument("--file", "--touched-file", dest="touched_files", action="append")

    group = sub.add_parser("rules", help="Inspect and execute scoped policy").add_subparsers(
        dest="action", required=True
    )
    command(group, "list", "List all registered cards")
    scope(command(group, "resolve", "Select by department, stage, venue and files"))
    verify = command(group, "verify", "Run applicable checks")
    scope(verify)
    verify.set_defaults(venue="ICML")
    verify.add_argument("--baseline-tex", type=Path)
    verify.add_argument("--candidate-tex", type=Path)
    verify.add_argument("--audit-receipts", type=Path)

    group = sub.add_parser("company", help="Department responsibilities and handoffs").add_subparsers(
        dest="action", required=True
    )
    command(group, "org", "Show capabilities and deliverables")
    order = command(group, "work-order", "Snapshot inputs and rule scope")
    scope(order, True)
    order.add_argument("--objective", required=True)
    order.add_argument("--input", action="append")
    order.add_argument("--output", action="append")
    order.add_argument("--fact", action="append")
    handoff = command(group, "verify-handoff", "Verify a completed packet")
    handoff.add_argument("--work-order", type=Path, required=True)
    handoff.add_argument("--packet", type=Path, required=True)

    group = sub.add_parser("rd", help="Quarantined research improvements").add_subparsers(
        dest="action", required=True
    )
    command(group, "status", "Check local availability and counts")
    scout = command(group, "scout", "Collect public signals with explicit network opt-in")
    scout.add_argument("query")
    scout.add_argument("--channel", action="append", choices=("github", "openalex"))
    scout.add_argument("--allow-network", action="store_true")
    command(group, "propose", "Submit a JSON proposal").add_argument("--spec-json", type=Path, required=True)
    command(group, "evaluate", "Run positive and negative fixtures").add_argument("rfc_id")
    approve = command(group, "approve", "Promote a tested proposal")
    approve.add_argument("rfc_id")
    approve.add_argument("--approver", default="PI")
    command(group, "rollback", "Remove a promoted rule").add_argument("rule_id")

    search = command(sub, "search", "Search the local evidence and vault index")
    search.add_argument("query")
    search.add_argument("--kind", choices=("evidence", "vault", "rd", "playbook"))
    search.add_argument("--limit", type=int, default=10)
    command(sub, "mcp", "Serve project tools over stdio").add_argument("--print-config", action="store_true")


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _dispatch(args, root, scratch):
    if args.cmd == "search":
        return search_knowledge_fts(root, args.query, args.kind, args.limit, vault_dir=scratch / "foundry/vault")
    if args.cmd == "mcp":
        from paper_arsenal.mcp_server import mcp_config, serve_stdio

        return mcp_config(root) if args.print_config else serve_stdio(root)
    action = args.action
    if action in ("resolve", "verify", "work-order"):
        scope = dict(
            project_dir=root,
            department=args.department,
            stage=args.stage,
            venue=args.venue,
            touched_files=args.touched_files,
        )
    if args.cmd == "rules":
        if action == "verify":
            return rules.evaluate_scoped_rules(
                **scope,
                baseline_tex=args.baseline_tex.read_text(encoding="utf-8") if args.baseline_tex else "",
                candidate_tex=args.candidate_tex.read_text(encoding="utf-8") if args.candidate_tex else "",
                audit_receipts=_json(args.audit_receipts) if args.audit_receipts else [],
            )
        return [
            asdict(c)
            for c in rules.resolve_applicable_rules(**(scope if action == "resolve" else {"project_dir": root}))
        ]
    if args.cmd == "company":
        if action == "org":
            return departments.get_company_org()
        if action == "work-order":
            return asdict(
                departments.create_department_work_order(
                    **scope,
                    objective=args.objective,
                    input_artifacts=args.input,
                    deliverable_paths=args.output,
                    upstream_facts=args.fact,
                )
            )
        return departments.verify_department_handoff(
            departments.DepartmentWorkOrder(**_json(args.work_order)),
            departments.DepartmentHandoffPacket(**_json(args.packet)),
            root,
        )
    if action == "status":
        return rd_scout.rd_status(root)
    if action == "scout":
        return rd_scout.scout_external_signals(
            root, args.query, args.channel or ("github", "openalex"), args.allow_network
        )
    if action == "propose":
        return rd_scout.propose_improvement_rfc(root, **_json(args.spec_json))
    if action == "evaluate":
        return rd_scout.evaluate_improvement_rfc(root, args.rfc_id)
    if action == "approve":
        return rd_scout.approve_improvement_rfc(root, args.rfc_id, args.approver)
    return rd_scout.rollback_promoted_rule(root, args.rule_id)


def run_company_command(args, scratch):
    try:
        result = _dispatch(args, args.project_dir.resolve(), scratch)
    except (KeyError, TypeError, ValueError, AttributeError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    if result is not None:
        print(json.dumps(result, indent=2))
    return int(
        isinstance(result, dict) and (result.get("passed") is False or result.get("status") == "EVALUATION_FAILED")
    )
