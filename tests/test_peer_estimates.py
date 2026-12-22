import json
from pathlib import Path

import pytest

from paper_arsenal.progress import compute_project_progress_and_history, lookup_venue_base_rate


def test_peer_model_is_separate_from_revision_history(tmp_path):
    reviews = tmp_path / "reviews"
    reviews.mkdir()
    path = reviews / "positioning.json"
    data = {
        "cohort": {"venue_code": "ICLR", "cohort_sha256": "sample"},
        "standing": {
            "tier_mode": "C",
            "composite_standing": {"peer_win_fraction": 0.8},
            "calibrated_conference_probability": {"p_accept": 0.68},
        },
    }

    def progress(venue):
        return compute_project_progress_and_history(
            venue=venue, workspace_dir=tmp_path, checklist=[], review_state={}, open_backlog=[],
            tsv_rows=[{"status": "seed"}, {"status": "keep"}, {"status": "discard"}],
        )

    before = progress("ICLR")
    path.write_text(json.dumps(data), encoding="utf-8")
    after = progress("ICLR")
    assert after["p_accept_series"] == before["p_accept_series"] == [31.0, 31.0]
    assert after["peer_comparison"]["estimated_p_accept"] == 0.68
    assert progress("ICML")["peer_comparison"] is None
    data["cohort"]["venue_code"] = "MANAGEMENT-SCIENCE"
    path.write_text(json.dumps(data), encoding="utf-8")
    peer = progress("Management Science")["peer_comparison"]
    assert peer["composite_standing"] == 0.8
    assert peer["estimated_p_accept"] is None
    assert lookup_venue_base_rate("unlisted workshop") == 0.24


def test_peer_rankings_and_frozen_comparison(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "skills/peer-anchor/scripts"))
    from pa_core.broker import build_stage_b_tasks
    from pa_core.stats import compare_frozen_cohort_runs, summarize_rankings_and_duels
    from pa_core.venues import get_venue, load_tier_c_calibrator

    slots = {str(i): {} for i in range(7)}
    prompts = set()
    for name in ("ICML", "JASA-TM", "Management Science", "SIAM/ASA JUQ", "NSF-DMS-STAT", "ICLR"):
        code, meta = get_venue(name, allow_remote_lookup=False)
        tasks = build_stage_b_tasks(slots, meta["name"], meta["kind"], venue_code=code)
        prompts.add(tasks[0]["user_prompt"].splitlines()[0])
        result = summarize_rankings_and_duels(
            "0", [{"aspect": "value", "ranking": list(slots)},
                  {"aspect": "credibility", "ranking": list(reversed(slots))}],
            [], {}, {"slot_to_internal": slots}, meta, meta["tier_mode"], load_tier_c_calibrator(),
        )
        assert result["composite_standing"]["peer_win_fraction"] == 0.25
        model = result["calibrated_conference_probability"]
        assert (model is not None) == (name == "ICLR")
        if model:
            assert model["borda_win_share_input"] == 0.5
    assert len(prompts) == 5
    run = {"cohort": {"venue_code": "ICML", "cohort_sha256": "a", "peers": [{"id": "one"}]}}
    assert compare_frozen_cohort_runs(run, run, strict_frozen=True)["cohort_frozen"]
    with pytest.raises(ValueError):
        compare_frozen_cohort_runs(run, {"cohort": dict(run["cohort"], cohort_sha256="b")}, strict_frozen=True)


def test_progress_flags_an_audit_for_a_different_venue(tmp_path):
    reports = tmp_path / ".foundry" / "reports"
    reports.mkdir(parents=True)
    report = {"audit_scope": {"venue": "ICML"}, "proposals": [{"severity": "must_fix", "title": "Example"}]}
    (reports / "harmonized_review.json").write_text(json.dumps(report), encoding="utf-8")
    args = dict(workspace_dir=tmp_path, checklist=[], review_state={}, open_backlog=[], tsv_rows=[])
    assert compute_project_progress_and_history(venue="icml", **args)["active_must_fix"] == 1
    other = compute_project_progress_and_history(venue="JASA", **args)
    assert other["active_must_fix"] == 0
    assert "another venue" in other["remaining_steps"][0]


def test_judge_harshness_is_shift_invariant_and_separate_from_rankings(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "skills/peer-anchor/scripts"))
    from pa_core.broker import build_score_tasks, collect_scores
    from pa_core.stats import summarize_rankings_and_duels

    docs = [{"doc_id": str(i), "blinded_text": f"{i} blinded text" + "x" * i} for i in range(7)]
    cohort = dict(cohort_sha256="fixed", venue_name="ICML", venue_code="ICML", venue_kind="conference")
    tasks = build_score_tasks(docs, cohort, ["judge", "tie"])
    assert len({len(t["user_prompt"]) for t in tasks}) == 1
    slots = [d["doc_id"] for d in docs]
    ranks = [{"aspect": "value", "ranking": slots}, {"aspect": "credibility", "ranking": slots[::-1]}]

    def run(shift):
        cache = {}
        responses = {}
        for t in tasks:
            score = [7, 4, 5, 6, 6, 7, 8][int(t["doc_id"])] if t["model"] == "judge" else 6
            responses[t["task_id"]] = dict(model=t["model"], score=score + shift,
                                           verdict="BORDERLINE_REJECT" if score + shift <= 6 else "ACCEPT")
        _, scores = collect_scores(tasks, "0", cache, responses)
        standing = summarize_rankings_and_duels(
            "0", ranks, [], {}, {"slot_to_internal": dict.fromkeys(slots)}, {}, "A", judge_scores=scores,
        )
        pending, _ = collect_scores(tasks, "0", cache)
        assert [t["doc_id"] for t in pending] == ["0", "0"]
        other = build_score_tasks(docs, dict(cohort, cohort_sha256="different"), ["judge"])
        assert len(collect_scores(other, "0", cache)[0]) == 7
        return standing

    original, harsh = run(0), run(-2)
    for aspect in ("scientific_value", "evidence_credibility"):
        assert original[aspect]["peer_win_fraction"] == harsh[aspect]["peer_win_fraction"]
    judge, tie = original["judge_harshness"]
    assert judge["peer_median"] == 6 and judge["peer_iqr"] == 1.5
    assert judge["peer_reject_fraction"] == pytest.approx(4 / 6)
    assert harsh["judge_harshness"][0]["peer_median"] == 4
    assert judge["candidate_percentile"] == harsh["judge_harshness"][0]["candidate_percentile"] == 75
    assert tie["candidate_percentile"] == 50 and tie["peer_iqr"] == 0
    assert harsh["calibrated_conference_probability"] is None


def test_revision_curve_joins_only_measurements_on_the_same_draft(tmp_path):
    from paper_arsenal.autopilot.worktree import update_aris_review_state

    update_aris_review_state(tmp_path, round_score=9, draft_sha256="old")
    state = update_aris_review_state(tmp_path, resolved_epoch_id="new")
    assert state["score_source"] == "inherited"
    state["score_history"].append(dict(score=8, draft_sha256="new", score_source="imputed"))
    rows = [dict(status="seed", draft_sha256="old")]
    rows += [dict(status="keep", draft_sha256="new", review_score_num=9, score_source=source)
             for source in ("inherited", "imputed", "missing")]
    progress = compute_project_progress_and_history(venue="ICLR", workspace_dir=tmp_path, checklist=[],
                                                     review_state=state, open_backlog=[], tsv_rows=rows)
    assert [m["review_score"] for m in progress["milestones"]] == [9, None, None, None]
    assert progress["p_accept_series"][1:] == [31.0] * 3


def test_optional_judge_cli_reports_and_reuses_only_peer_scores(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "skills/peer-anchor/scripts"))
    from pa_core.fetchers import compute_cohort_sha256
    from peer_anchor_cli import main

    def save(name, payload):
        (tmp_path / name).write_text(json.dumps(payload), encoding="utf-8")

    def tasks(name):
        return json.loads((tmp_path / f"tasks_{name}.json").read_text(encoding="utf-8"))["tasks"]

    peers = [dict(id=str(i), title=f"Study {i}", abstract="A matched paper.") for i in range(6)]
    save("cohort.json", dict(venue_code="ICML", venue_kind="conference", venue_name="ICML", selected_k=6,
                             candidate_title="Study X", candidate_sha256="draft", tier_mode="A", peers=peers,
                             cohort_sha256=compute_cohort_sha256(peers)))
    save(".sealed_cohort_cache.json", dict(candidate_sha256="draft", candidate_text="An anonymous paper."))
    save("taste_card.json", dict(taste_card={}, veto_flags=[]))
    work = ["--work-dir", str(tmp_path)]
    plan = ["plan", *work, "--stage", "A", "--score-model", "judge"]
    assert main(plan) == 0
    assert len(tasks("scores")) == 7
    save("responses_scores.json", {t["task_id"]: dict(model="judge", score=5, verdict="WEAK_REJECT")
                                   for t in tasks("scores")})
    save("responses_stageA.json", {t["task_id"]: dict(problem="Problem", central_contribution="Result")
                                   for t in tasks("stageA")})
    assert main(["plan", *work, "--stage", "B"]) == 0
    save("responses_stageB.json", {t["task_id"]: dict(ranking=t["presented_order"]) for t in tasks("stageB")})
    assert main(["ingest", *work]) == 0
    assert "empirical percentile 50.0" in (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "peer_reject_fraction" in (tmp_path / "dashboard.html").read_text(encoding="utf-8")
    assert main(plan) == 0
    assert len(tasks("scores")) == 1
