#!/usr/bin/env python3
"""peer-anchor CLI: Blind peer-anchored positioning for journals, conferences, and grants."""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from pa_core import __version__
from pa_core.blinding import create_blinded_cohort
from pa_core.broker import (
    build_score_tasks,
    collect_scores,
    build_stage_a_tasks,
    build_stage_b_tasks,
    build_stage_c_duel_tasks,
    select_stratified_anchors,
    validate_stage_a_responses,
    validate_stage_b_responses,
    validate_stage_c_responses,
)
from pa_core.dashboard import (
    build_dashboard_html,
    export_bottlenecks_to_workbench,
    render_markdown_report,
    validate_dashboard_html,
)
from pa_core.fetchers import build_matched_cohort, compute_cohort_sha256, download_peer_arxiv_tex_sources, read_local_manuscript_text
from pa_core.overhaul_gate import ingest_head_to_head_overhaul_duel, plan_head_to_head_overhaul_duel
from pa_core.routing_and_voice import analyze_topical_routing_channels, build_private_coauthor_style_profile
from pa_core.stats import compare_frozen_cohort_runs, summarize_rankings_and_duels
from pa_core.taste_card import compute_taste_card_and_vetoes
from pa_core.tex_fingerprint import build_peer_tex_fingerprint, compare_candidate_to_peer_fingerprint
from pa_core.venues import get_venue, load_tier_c_calibrator, load_venues


def _configure_utf8() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def _strip_heavy_peer_fields_for_public_cohort(cohort: dict) -> tuple[dict, dict[str, str]]:
    """Separate long local comparison_text/full_text into hidden .sealed_cohort_cache.json."""
    peer_texts: dict[str, str] = {}
    clean_peers: list[dict] = []
    for p in cohort.get("peers") or []:
        p_copy = dict(p)
        p_copy.pop("local_path", None)
        comp_txt = p_copy.pop("comparison_text", None) or p_copy.pop("full_text", None)
        if comp_txt:
            peer_texts[str(p_copy.get("id") or p_copy.get("title") or "")] = str(comp_txt)
        clean_peers.append(p_copy)
    pub_cohort = dict(cohort)
    pub_cohort["peers"] = clean_peers
    return pub_cohort, peer_texts


def cmd_venues(_args: argparse.Namespace) -> int:
    venues = load_venues()
    print(f"{'Code':<18s} | {'Kind':<10s} | {'Tier':<4s} | {'Prior':<9s} | Name")
    print("-" * 92)
    for code, meta in sorted(venues.items()):
        br = f"{meta['base_rate']:.1%}" if meta.get("base_rate") else "n/a"
        print(f"{code:<18s} | {meta.get('kind', ''):<10s} | {meta.get('tier_mode', 'A'):<4s} | {br:<9s} | {meta.get('name', '')}")
    return 0


def cmd_fetch_cohort(args: argparse.Namespace) -> int:
    v_code, v_meta = get_venue(
        args.venue,
        custom_name=args.custom_name,
        custom_kind=args.custom_kind,
        base_rate=args.base_rate,
    )
    cand_fp = pathlib.Path(args.candidate)
    if not cand_fp.is_file():
        print(f"Error: candidate file not found: {cand_fp}", file=sys.stderr)
        return 3
    local_dir = pathlib.Path(args.local_dir) if args.local_dir else None
    freeze_fp = pathlib.Path(args.freeze_from) if args.freeze_from else None
    if freeze_fp is not None and not freeze_fp.is_file():
        print(f"Error: --freeze-from file not found: {freeze_fp}", file=sys.stderr)
        return 3

    raw_cohort = build_matched_cohort(
        candidate_path=cand_fp,
        venue_code=v_code,
        venue_meta=v_meta,
        k=args.k,
        year_from=args.year_from,
        year_to=args.year_to,
        topic_override=args.topic,
        local_dir=local_dir,
        resolve_arxiv=not args.no_arxiv,
        freeze_from=freeze_fp,
    )
    cand_txt = read_local_manuscript_text(cand_fp)
    taste_card, vetoes = compute_taste_card_and_vetoes(cand_txt, raw_cohort, v_meta)

    pub_cohort, peer_full_texts = _strip_heavy_peer_fields_for_public_cohort(raw_cohort)
    # If freezing from v1, carry over any cached local peer full texts from v1's .sealed_cohort_cache.json
    if freeze_fp is not None:
        v1_cache_fp = freeze_fp.parent / ".sealed_cohort_cache.json"
        if v1_cache_fp.is_file():
            v1_cache = json.loads(v1_cache_fp.read_text(encoding="utf-8"))
            for pk, pv in (v1_cache.get("peer_texts") or {}).items():
                peer_full_texts.setdefault(pk, pv)

    out_dir = pathlib.Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if freeze_fp is not None:
        scores = freeze_fp.parent / ".sealed_peer_scores.json"
        if scores.is_file():
            (out_dir / scores.name).write_bytes(scores.read_bytes())

    # Collect or download matched peer `.tex` sources (`tex_src/`) for 23-feature section calibration!
    tex_sources: list[pathlib.Path] = []
    tex_src_dir = out_dir / "tex_src"
    if freeze_fp is not None and (freeze_fp.parent / "tex_src").is_dir():
        tex_src_dir = freeze_fp.parent / "tex_src"

    if args.fetch_tex and freeze_fp is None and not args.no_arxiv:
        download_peer_arxiv_tex_sources(
            raw_cohort.get("peers") or [],
            tex_src_dir,
            prefer_v1=(v_meta.get("kind") == "journal"),
        )
        pub_cohort, _ = _strip_heavy_peer_fields_for_public_cohort(raw_cohort)

    if tex_src_dir.is_dir():
        tex_sources.extend(_discover_peer_tex_sources(tex_src_dir))
    if local_dir is not None and local_dir.is_dir():
        for ls in _discover_peer_tex_sources(local_dir):
            if ls not in tex_sources:
                tex_sources.append(ls)

    tex_cal: dict | None = None
    if len(tex_sources) >= 3:
        peer_fp = build_peer_tex_fingerprint(tex_sources, venue=v_code, year_window=(args.year_from, args.year_to))
        (out_dir / "peer_tex_fingerprint.json").write_text(
            json.dumps(peer_fp, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        taste_card["peer_tex_sources_calibrated"] = peer_fp.get("k_effective", 0)
        if cand_fp.suffix.lower() in {".tex", ".ltx"}:
            tex_cal = compare_candidate_to_peer_fingerprint(cand_fp, peer_fp)
            (out_dir / "tex_calibration.json").write_text(
                json.dumps(tex_cal, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            taste_card["candidate_tex_outliers"] = tex_cal.get("outliers", [])
            taste_card["candidate_tex_directives"] = tex_cal.get("directives", [])

    (out_dir / "cohort.json").write_text(json.dumps(pub_cohort, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "taste_card.json").write_text(
        json.dumps({"taste_card": taste_card, "veto_flags": vetoes}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / ".sealed_cohort_cache.json").write_text(
        json.dumps(
            {
                "candidate_sha256": pub_cohort["candidate_sha256"],
                "candidate_text": cand_txt,
                "peer_texts": peer_full_texts,
                "venue_meta": v_meta,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(
        f"[COHORT READY] {pub_cohort['venue_code']} ({v_meta['kind']}, Tier {pub_cohort['tier_mode']}) | "
        f"pool={pub_cohort['eligible_pool_size']} -> selected={pub_cohort['selected_k']} "
        f"(arXiv v1={pub_cohort['arxiv_v1_resolved_count']}) | saved to {out_dir}"
    )
    return 0


def _load_candidate_and_hydrated_peers(work_dir: pathlib.Path, cohort: dict, cand_override: str | None) -> tuple[str, str, list[dict]]:
    cache_fp = work_dir / ".sealed_cohort_cache.json"
    cache = json.loads(cache_fp.read_text(encoding="utf-8")) if cache_fp.is_file() else {}
    peer_texts = cache.get("peer_texts") or {}

    if cand_override:
        cfp = pathlib.Path(cand_override)
        cand_sha = hashlib.sha256(cfp.read_bytes()).hexdigest()
        cand_txt = read_local_manuscript_text(cfp)
    elif cache.get("candidate_text") and cache.get("candidate_sha256") == cohort.get("candidate_sha256"):
        cand_sha = str(cache["candidate_sha256"])
        cand_txt = str(cache["candidate_text"])
    else:
        c_rel = pathlib.Path(cohort["candidate_path"])
        cfp = c_rel if c_rel.is_file() else (work_dir / c_rel.name)
        if not cfp.is_file():
            raise FileNotFoundError(
                f"Candidate manuscript {cohort['candidate_path']!r} not found in cache or CWD; pass --candidate <path>."
            )
        cand_sha = hashlib.sha256(cfp.read_bytes()).hexdigest()
        cand_txt = read_local_manuscript_text(cfp)

    hydrated_peers: list[dict] = []
    for p in cohort.get("peers") or []:
        p_copy = dict(p)
        pk = str(p_copy.get("id") or p_copy.get("title") or "")
        if pk in peer_texts:
            p_copy["comparison_text"] = peer_texts[pk]
        hydrated_peers.append(p_copy)
    if cohort.get("cohort_sha256") != compute_cohort_sha256(hydrated_peers):
        raise ValueError("Peer text or metadata changed. Restore the original cohort and sealed cache.")
    return cand_txt, cand_sha, hydrated_peers


def cmd_plan(args: argparse.Namespace) -> int:
    if args.permutations < 1:
        print("Error: --permutations must be >= 1.", file=sys.stderr)
        return 2

    work_dir = pathlib.Path(args.work_dir)
    cohort = json.loads((work_dir / "cohort.json").read_text(encoding="utf-8"))
    cand_txt, cand_sha, hydrated_peers = _load_candidate_and_hydrated_peers(work_dir, cohort, args.candidate)
    cohort_sha = cohort.get("cohort_sha256", "")

    blind_file = work_dir / "blinded_docs.json"
    sealed_file = work_dir / ".sealed_manifest.json"

    need_reblind = True
    if blind_file.is_file() and sealed_file.is_file():
        existing_sealed = json.loads(sealed_file.read_text(encoding="utf-8"))
        if (
            existing_sealed.get("candidate_sha256") == cand_sha
            and existing_sealed.get("cohort_sha256") == cohort_sha
            and (args.seed is None or existing_sealed.get("seed") == args.seed)
        ):
            need_reblind = False
            blinded_docs = json.loads(blind_file.read_text(encoding="utf-8"))
            sealed = existing_sealed

    if need_reblind:
        blinded_docs, sealed = create_blinded_cohort(
            cohort["candidate_title"],
            cand_txt,
            hydrated_peers,
            seed=args.seed,
            candidate_sha256=cand_sha,
            cohort_sha256=cohort_sha,
        )
        blind_file.write_text(json.dumps(blinded_docs, indent=2, ensure_ascii=False), encoding="utf-8")
        sealed_file.write_text(json.dumps(sealed, indent=2, ensure_ascii=False), encoding="utf-8")

    blinded_map = {d["doc_id"]: d for d in blinded_docs}
    active_seed = int(sealed["seed"])

    if args.stage == "A":
        tasks = build_stage_a_tasks(blinded_docs, cohort["venue_name"], cohort["venue_kind"])
        out_f = work_dir / "tasks_stageA.json"
        plan = {"stage": "A", "tasks": tasks}
        if args.score_model:
            plan["score_models"] = args.score_model
            cache_fp = work_dir / ".sealed_peer_scores.json"
            cache = json.loads(cache_fp.read_text(encoding="utf-8")) if cache_fp.is_file() else {}
            scoring = build_score_tasks(blinded_docs, cohort, args.score_model)
            pending, _ = collect_scores(scoring, sealed["candidate_slot"], cache)
            (work_dir / "tasks_scores.json").write_text(json.dumps({"tasks": pending}, indent=2), encoding="utf-8")
            print(f"Wrote {len(pending)} isolated scoring tasks to tasks_scores.json")
        out_f.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {len(tasks)} blinded Stage A skeleton tasks to {out_f}")
        return 0

    if args.stage == "B":
        resp_a = json.loads((work_dir / "responses_stageA.json").read_text(encoding="utf-8"))
        skeletons, warns = validate_stage_a_responses(resp_a, blinded_map)
        for w in warns:
            print(f"[STAGE A NOTE] {w}")
        tasks_b = build_stage_b_tasks(
            skeletons,
            cohort["venue_name"],
            cohort["venue_kind"],
            venue_code=cohort["venue_code"],
            permutations=args.permutations,
            seed=active_seed,
        )
        out_f = work_dir / "tasks_stageB.json"
        out_f.write_text(json.dumps({"stage": "B", "tasks": tasks_b}, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {len(tasks_b)} isolated Value/Credibility Stage B tasks to {out_f}")
        return 0

    if args.stage == "C":
        tasks_b_obj = json.loads((work_dir / "tasks_stageB.json").read_text(encoding="utf-8"))
        resp_b = json.loads((work_dir / "responses_stageB.json").read_text(encoding="utf-8"))
        val_b = validate_stage_b_responses(tasks_b_obj["tasks"], resp_b, set(blinded_map.keys()))
        cand_slot = sealed["candidate_slot"]
        peer_ranks: dict[str, list[float]] = {s: [] for s in blinded_map if s != cand_slot}
        for rec in val_b:
            for idx_r, sid in enumerate(rec["ranking"], start=1):
                if sid in peer_ranks:
                    peer_ranks[sid].append(float(idx_r))
        mean_pr = {s: sum(v) / max(1, len(v)) for s, v in peer_ranks.items()}
        anchors = select_stratified_anchors(mean_pr, max_anchors=3)
        tasks_c, duel_key = build_stage_c_duel_tasks(
            cand_slot, anchors, blinded_map, cohort["venue_name"], seed=active_seed
        )
        sealed["stage_c_duels"] = duel_key
        sealed_file.write_text(json.dumps(sealed, indent=2, ensure_ascii=False), encoding="utf-8")
        out_f = work_dir / "tasks_stageC.json"
        out_f.write_text(json.dumps({"stage": "C", "tasks": tasks_c}, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {len(tasks_c)} zero-leak bidirectional Stage C duel tasks across {len(anchors)} stratified anchors to {out_f}")
        return 0

    return 2


def cmd_ingest(args: argparse.Namespace) -> int:
    work_dir = pathlib.Path(args.work_dir)
    cohort = json.loads((work_dir / "cohort.json").read_text(encoding="utf-8"))
    tc_data = json.loads((work_dir / "taste_card.json").read_text(encoding="utf-8"))
    cache_fp = work_dir / ".sealed_cohort_cache.json"
    cached_vmeta = (json.loads(cache_fp.read_text(encoding="utf-8")).get("venue_meta")) if cache_fp.is_file() else None
    if cached_vmeta:
        v_meta = cached_vmeta
    else:
        _, v_meta = get_venue(
            cohort["venue_code"],
            custom_name=cohort.get("venue_name"),
            custom_kind=cohort.get("venue_kind"),
            base_rate=(tc_data.get("taste_card") or {}).get("historical_base_rate"),
        )

    tier_mode = cohort.get("tier_mode", "A")
    if tier_mode == "D" or args.taste_card_only:
        standing = {
            "tier_mode": "D",
            "k_peers": cohort.get("selected_k", 0),
            "positioning_band": "Descriptive Taste Card Only (Tier D)",
            "bottlenecks": [],
        }
    else:
        blinded_docs = json.loads((work_dir / "blinded_docs.json").read_text(encoding="utf-8"))
        sealed = json.loads((work_dir / ".sealed_manifest.json").read_text(encoding="utf-8"))
        if (
            cohort.get("candidate_sha256")
            and sealed.get("candidate_sha256")
            and cohort["candidate_sha256"] != sealed["candidate_sha256"]
        ):
            raise ValueError("Stale blinded_docs.json / .sealed_manifest.json: candidate_sha256 does not match cohort.json.")

        blinded_map = {d["doc_id"]: d for d in blinded_docs}
        resp_a = json.loads((work_dir / "responses_stageA.json").read_text(encoding="utf-8"))
        _, a_warns = validate_stage_a_responses(resp_a, blinded_map)

        tasks_b = json.loads((work_dir / "tasks_stageB.json").read_text(encoding="utf-8"))["tasks"]
        resp_b = json.loads((work_dir / "responses_stageB.json").read_text(encoding="utf-8"))
        val_b = validate_stage_b_responses(tasks_b, resp_b, set(blinded_map.keys()))

        tasks_c_fp = work_dir / "tasks_stageC.json"
        resp_c_fp = work_dir / "responses_stageC.json"
        tasks_c: list[dict] = []
        resp_c: dict[str, dict] = {}
        if tasks_c_fp.is_file() and not args.skip_stage_c:
            tasks_c = json.loads(tasks_c_fp.read_text(encoding="utf-8"))["tasks"]
            if not resp_c_fp.is_file():
                raise FileNotFoundError(
                    f"Stage C tasks exist at {tasks_c_fp}, but {resp_c_fp} is missing (complete Stage C or pass --skip-stage-c)."
                )
            raw_resp_c = json.loads(resp_c_fp.read_text(encoding="utf-8"))
            resp_c = validate_stage_c_responses(tasks_c, raw_resp_c)

        if tier_mode == "C" and (cohort["venue_code"] != "ICLR" or cohort["venue_kind"] != "conference"):
            raise ValueError("The bundled conference model is specific to ICLR.")
        cal = load_tier_c_calibrator() if tier_mode == "C" else None
        scores = {}
        plan_fp = work_dir / "tasks_stageA.json"
        models = json.loads(plan_fp.read_text(encoding="utf-8")).get("score_models") if plan_fp.is_file() else None
        if models:
            if sealed["cohort_sha256"] != cohort["cohort_sha256"] or set(blinded_map) != set(sealed["slot_to_internal"]):
                raise ValueError("Stale or incomplete scoring cohort.")
            cache_fp = work_dir / ".sealed_peer_scores.json"
            cache = json.loads(cache_fp.read_text(encoding="utf-8")) if cache_fp.is_file() else {}
            responses = json.loads((work_dir / "responses_scores.json").read_text(encoding="utf-8"))
            scoring = build_score_tasks(blinded_docs, cohort, models)
            _, scores = collect_scores(scoring, sealed["candidate_slot"], cache, responses)
            cache_fp.write_text(json.dumps(cache, indent=2), encoding="utf-8")
        standing = summarize_rankings_and_duels(
            candidate_slot=sealed["candidate_slot"],
            stage_b_records=val_b,
            stage_c_tasks=tasks_c,
            stage_c_responses=resp_c,
            sealed_manifest=sealed,
            venue_meta=v_meta,
            tier_mode=tier_mode,
            calibrator=cal,
            include_prior_scenarios=args.include_prior_scenarios,
            judge_scores=scores,
        )
        standing["stage_a_warnings"] = a_warns

    positioning = {
        "schema_version": "pa.positioning/1",
        "tool_version": __version__,
        "cohort": cohort,
        "taste_card": tc_data["taste_card"],
        "veto_flags": tc_data["veto_flags"],
        "standing": standing,
    }

    pos_fp = work_dir / "positioning.json"
    md_fp = work_dir / "report.md"
    html_fp = work_dir / "dashboard.html"
    wb_fp = work_dir / "bottlenecks.review.json"

    pos_fp.write_text(json.dumps(positioning, indent=2, ensure_ascii=False), encoding="utf-8")
    md_fp.write_text(render_markdown_report(positioning), encoding="utf-8")
    html_str = build_dashboard_html(positioning)
    errs = validate_dashboard_html(html_str)
    if errs:
        raise RuntimeError(f"Dashboard HTML validation failed: {errs}")
    html_fp.write_text(html_str, encoding="utf-8")
    wb_fp.write_text(json.dumps(export_bottlenecks_to_workbench(positioning), indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[POSITIONING COMPLETE] Band: {standing.get('positioning_band')}")
    print(f"  JSON:      {pos_fp}")
    print(f"  Markdown:  {md_fp}")
    print(f"  Dashboard: {html_fp}")
    print(f"  Workbench: {wb_fp}")
    return 0


def _discover_peer_tex_sources(root_dir: pathlib.Path) -> list[pathlib.Path]:
    children = sorted(root_dir.iterdir())
    subdirs = [c for c in children if c.is_dir() and not c.name.startswith(".")]
    archives = [c for c in children if c.is_file() and c.name.lower().endswith((".tar.gz", ".tgz", ".tar", ".gz"))]
    tex_files = [c for c in children if c.is_file() and c.name.lower().endswith((".tex", ".ltx"))]
    return subdirs + archives + tex_files


def cmd_tex_fingerprint(args: argparse.Namespace) -> int:
    tex_dir = pathlib.Path(args.tex_dir)
    if not tex_dir.is_dir():
        print(f"Error: --tex-dir directory not found: {tex_dir}", file=sys.stderr)
        return 3
    sources = _discover_peer_tex_sources(tex_dir)
    peer_fp = build_peer_tex_fingerprint(sources, venue=args.venue)
    if args.out:
        out_p = pathlib.Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(peer_fp, indent=2, ensure_ascii=False), encoding="utf-8")

    result: dict = {"peer_fingerprint": peer_fp}
    if args.candidate:
        cand_p = pathlib.Path(args.candidate)
        if not cand_p.is_file():
            print(f"Error: --candidate file not found: {cand_p}", file=sys.stderr)
            return 3
        before_p = pathlib.Path(args.before) if args.before else None
        cal = compare_candidate_to_peer_fingerprint(cand_p, peer_fp, before_source=before_p)
        result["candidate_calibration"] = cal
        if args.calibration_out:
            cal_p = pathlib.Path(args.calibration_out)
            cal_p.parent.mkdir(parents=True, exist_ok=True)
            cal_p.write_text(json.dumps(cal, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def cmd_routing_check(args: argparse.Namespace) -> int:
    spec = json.loads(pathlib.Path(args.input_json).read_text(encoding="utf-8-sig"))
    rep = analyze_topical_routing_channels(
        title=str(spec.get("title", "")),
        abstract=str(spec.get("abstract", "")),
        keywords=list(spec.get("keywords") or []),
        cited_titles=list(spec.get("cited_titles") or []),
        area_exemplars=dict(spec.get("areas") or {}),
    )
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0


def cmd_coauthor_profile(args: argparse.Namespace) -> int:
    folder = pathlib.Path(args.tex_dir)
    if not folder.is_dir():
        print(f"Error: --tex-dir directory not found: {folder}", file=sys.stderr)
        return 3
    sources = _discover_peer_tex_sources(folder)
    rep = build_private_coauthor_style_profile(sources)
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0


def cmd_compare_runs(args: argparse.Namespace) -> int:
    r1 = json.loads(pathlib.Path(args.run_v1).read_text(encoding="utf-8"))
    r2 = json.loads(pathlib.Path(args.run_v2).read_text(encoding="utf-8"))
    delta = compare_frozen_cohort_runs(r1, r2, strict_frozen=args.strict_frozen)
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(delta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(delta, indent=2, ensure_ascii=False))
    return 0


def cmd_compare_drafts(args: argparse.Namespace) -> int:
    wd = pathlib.Path(args.work_dir)
    if args.responses:
        resp_obj = json.loads(pathlib.Path(args.responses).read_text(encoding="utf-8"))
        rec = ingest_head_to_head_overhaul_duel(
            wd,
            resp_obj,
            v0_archive_id=args.archive_id,
            v0_scientifically_invalid=args.v0_invalid,
        )
        print(json.dumps(rec, indent=2, ensure_ascii=False))
        return 0 if rec["approved_for_phase2_ratchet_rebaseline"] else 1
    if not args.v0 or not args.candidate:
        print("Error: `compare-drafts` planning mode requires `--v0` and `--candidate`.", file=sys.stderr)
        return 2
    plan_rep = plan_head_to_head_overhaul_duel(
        pathlib.Path(args.v0),
        pathlib.Path(args.candidate),
        venue=args.venue,
        work_dir=wd,
        seed=args.seed,
    )
    print(json.dumps(plan_rep, indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    _configure_utf8()
    parser = argparse.ArgumentParser(description="peer-anchor: Blind peer-anchored positioning for journals, conferences & grants.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ven = sub.add_parser("venues", help="List built-in journals, conferences, and funding programs")
    p_ven.set_defaults(func=cmd_venues)

    p_fc = sub.add_parser("fetch-cohort", help="Retrieve K matched accepted papers/awards and compute Venue Taste Card")
    p_fc.add_argument("--candidate", required=True, help="Path to draft (.tex, .md, .pdf)")
    p_fc.add_argument("--venue", required=True, help="Target venue/program code (e.g. JASA-TM, AOS, SIAM-JUQ, ICLR, NSF-DMS-STAT)")
    p_fc.add_argument("--k", type=int, default=10, help="Target peer cohort size (default: 10)")
    p_fc.add_argument("--year-from", type=int, default=2024)
    p_fc.add_argument("--year-to", type=int, default=2026)
    p_fc.add_argument("--topic", help="Optional explicit short domain topic keywords (never auto-extracted from draft)")
    p_fc.add_argument("--local-dir", help="Optional directory of local reference peer PDFs/.tex files")
    p_fc.add_argument("--freeze-from", help="Path to baseline v1 cohort.json to lock peers across revisions with zero network calls")
    p_fc.add_argument("--custom-name", help="Custom venue display name (for ad-hoc venues with --local-dir)")
    p_fc.add_argument("--custom-kind", choices=["journal", "conference", "grant"], help="Custom venue kind")
    p_fc.add_argument("--base-rate", type=float, help="Optional historical acceptance/funding rate in (0, 1)")
    p_fc.add_argument("--no-arxiv", action="store_true", help="Skip arXiv v1 preprint lookup")
    p_fc.add_argument("--fetch-tex", action="store_true", help="Download matched peers' arXiv .tex e-print bundles and compute 23-feature peer_tex_fingerprint.json")
    p_fc.add_argument("--out-dir", required=True, help="Workspace folder for cohort & evaluation artifacts")
    p_fc.set_defaults(func=cmd_fetch_cohort)

    p_pl = sub.add_parser("plan", help="Generate blinded Stage A, B, or C subagent task packets")
    p_pl.add_argument("--work-dir", required=True)
    p_pl.add_argument("--stage", required=True, choices=["A", "B", "C"])
    p_pl.add_argument("--score-model", action="append", help="Stage A only. Plan isolated harshness diagnostics per model.")
    p_pl.add_argument("--candidate", help="Optional path to candidate file if moved since fetch-cohort")
    p_pl.add_argument("--permutations", type=int, default=3)
    p_pl.add_argument("--seed", type=int, default=None, help="Optional integer seed (defaults to cryptographic random seed)")
    p_pl.set_defaults(func=cmd_plan)

    p_in = sub.add_parser("ingest", help="Validate responses and compile positioning.json, report.md, and dashboard.html")
    p_in.add_argument("--work-dir", required=True)
    p_in.add_argument("--taste-card-only", action="store_true", help="Compile deterministic Taste Card & Veto report without LLM rankings")
    p_in.add_argument("--skip-stage-c", action="store_true", help="Ingest Stage A + Stage B rankings without Stage C duels")
    p_in.add_argument("--include-prior-scenarios", action="store_true", help="Include opt-in illustrative Bayes prior-odds sensitivity table")
    p_in.set_defaults(func=cmd_ingest)

    p_cmp = sub.add_parser("compare-runs", help="Compare v1 vs. v2 positioning.json on a frozen peer cohort")
    p_cmp.add_argument("run_v1", help="Baseline positioning.json")
    p_cmp.add_argument("run_v2", help="Revised positioning.json")
    p_cmp.add_argument("--strict-frozen", action="store_true", help="Fail if peer IDs or full-text cohort_sha256 changed")
    p_cmp.add_argument("--out", help="Optional output JSON path")
    p_cmp.set_defaults(func=cmd_compare_runs)

    p_cd = sub.add_parser("compare-drafts", help="Blind order-swapped head-to-head `v0` vs. `Overhaul` Prosecutor/Defender gate")
    p_cd.add_argument("--work-dir", required=True, help="Directory for blinded overhaul duel packets & receipt")
    p_cd.add_argument("--v0", help="Path to archived v0 .tex manuscript (for planning)")
    p_cd.add_argument("--candidate", help="Path to overhauled candidate .tex manuscript (for planning)")
    p_cd.add_argument("--venue", default="ICML", help="Target venue")
    p_cd.add_argument("--seed", type=int, default=None)
    p_cd.add_argument("--responses", help="Path to completed responses JSON (for ingestion & receipt emission)")
    p_cd.add_argument("--archive-id", default="archived-v0", help="Verified v0 archive snapshot ID")
    p_cd.add_argument("--v0-invalid", action="store_true", help="Set if archived v0 had a documented scientific/data bug")
    p_cd.set_defaults(func=cmd_compare_drafts)

    p_tf = sub.add_parser("tex-fingerprint", help="Compute 23-feature section-scoped peer_tex_fingerprint.json and audit a .tex draft against real accepted .tex sources")
    p_tf.add_argument("--tex-dir", required=True, help="Folder containing peer .tex files, subdirectories, or .tar.gz/.gz e-prints (e.g. reviews/peers/tex_src)")
    p_tf.add_argument("--venue", default="target venue", help="Target venue label (e.g. ICML, JASA-TM, AOS)")
    p_tf.add_argument("--candidate", help="Optional candidate .tex draft to calibrate against peer cohort")
    p_tf.add_argument("--before", help="Optional pre-revision .tex draft for anti-displacement scaffolding mass check")
    p_tf.add_argument("--out", help="Optional path to save peer_tex_fingerprint.json")
    p_tf.add_argument("--calibration-out", help="Optional path to save candidate tex_calibration.json")
    p_tf.set_defaults(func=cmd_tex_fingerprint)

    p_rt = sub.add_parser("routing-check", help="Offline 3-channel TPMS/SPECTER topical routing check (Title+Abstract vs Keywords vs Bibliography)")
    p_rt.add_argument("input_json", help="JSON with title, abstract, keywords, cited_titles, and >=2 candidate areas")
    p_rt.add_argument("--out", help="Optional output JSON path")
    p_rt.set_defaults(func=cmd_routing_check)

    p_ca = sub.add_parser("coauthor-profile", help="Build private SHA-256-deduplicated collaborator .tex style habit prior (zero names exported)")
    p_ca.add_argument("--tex-dir", required=True, help="Local folder of a collaborator's .tex works")
    p_ca.add_argument("--out", help="Optional output JSON path")
    p_ca.set_defaults(func=cmd_coauthor_profile)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
