import hashlib
import json
from unittest.mock import Mock

import pytest

from paper_arsenal.autopilot.engine import (
    ClosedLoopBudget,
    _build_author_action_prompt,
    _handle_experiment_execution,
    _load_ground_truth_metrics,
    _record_scientific_failure_with_autonomous_recovery,
    _verified_headlines,
    _verify_experiment_results,
    audit_prose_claim_and_numeric_integrity,
    discover_gaps_via_three_models,
    harvest_completed_slurm_experiments,
    refresh_project_backlog_from_incumbent,
    run_order_swapped_blind_duel,
)
from paper_arsenal.autopilot.worktree import load_aris_review_state
from paper_arsenal.gates import GateResult


def _response(payload):
    return GateResult("review", "PASS", "ok", evidence={"output": json.dumps(payload)})


def test_gap_sweep_does_not_impute_missing_scores(tmp_path):
    ledger = Mock()
    ledger.vendor_health.return_value = {}
    ledger.effective_controls.return_value = {"paused": False}
    ledger.reserve_project_budget.return_value = {"allowed": True}
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / "main.tex").write_text("A draft.")
    result = discover_gaps_via_three_models(
        ledger, "paper", tmp_path, worktree, "ICML", ClosedLoopBudget(),
        lambda *_: _response({"converged": True}), ["judge"],
    )
    assert result["all_voted_converged"] and result["mean_score"] is None
    state = load_aris_review_state(tmp_path)
    assert state["latest_score"] is None and state["score_history"] == []


PREFERENCE = dict(category="PREFERENCE", locator="Discussion", critique="shorter heading")
ERROR = dict(category="FACTUAL_ERROR", locator="Table 2", critique="Wrong denominator")


def _duel(tmp_path, objections, winners=("B", "A"), *, status="HOLD", critique="shorter heading",
          trial="New text", truth="n=20", incumbent="Old text", headlines=None):
    votes = iter(winners)

    def judge(*_):
        ballot = dict(winner=next(votes), status=status, critique=critique)
        if objections is not None:
            ballot["objections"] = objections
        return _response(ballot)

    return run_order_swapped_blind_duel(
        venue="ICML", backlog_item={"problem_statement": "Correct Table 2."},
        incumbent_excerpt=incumbent, trial_excerpt=trial, ground_truth_summary=truth, headlines=headlines,
        judge_roles=["judge"], sandbox_dir=tmp_path, invoke_fn=judge,
    )


def test_retry_separates_suggestions_from_objections_and_critique(tmp_path):
    duel = _duel(tmp_path, [PREFERENCE, ERROR], critique="Recheck the analysis")
    assert not duel["approved"]
    item = dict(item_id="item", action_type="REVISE_PROSE_CLAIM", anchor_locator="Table 2",
                target_rel_path="main.tex", problem_statement="Correct Table 2.")
    ledger = Mock()
    ledger.can_apply_backlog_failure.return_value = (True, item)
    _record_scientific_failure_with_autonomous_recovery(
        ledger, "paper", item, "; ".join(duel["hold_critiques"]), "", optional_suggestions=duel["optional_suggestions"],
    )
    note = ledger.record_backlog_attempt.call_args.kwargs["hold_critique"]
    item["hold_history_json"] = json.dumps([note, "Another required fix"])
    prompt = _build_author_action_prompt("ICML", item, tmp_path, {}, {})
    required, optional = prompt.split("Optional suggestions (you may ignore these)")
    assert all(msg in required for msg in ("Wrong denominator", "Table 2", "Recheck the analysis", "Another required fix"))
    assert "shorter heading" not in required and optional.count("shorter heading") == 1


def test_preference_is_advisory_but_swap_still_required(tmp_path):
    duel = _duel(tmp_path, [PREFERENCE])
    assert duel["approved"] and duel["hold_critiques"] == []
    assert duel["optional_suggestions"] == ["shorter heading"]
    assert all(v["preferences"] == [PREFERENCE] for v in duel["votes"])
    assert not _duel(tmp_path, [PREFERENCE], ("A", "A"))["approved"]
    assert _duel(tmp_path, [dict(PREFERENCE, critique="Shorten heading for Theorem 2")],
                 critique="Mention the metric in heading 2")["approved"]


def test_bound_numeric_error_overrides_judges(tmp_path):
    truth = {"results/a.json#/coverage": 0.60}
    (tmp_path / "a.json").write_text('{"coverage": 0.60}')
    for trial in ("Coverage was 0.90.", "Coverage = 90\\%.", "Coverage is 0.90001."):
        (tmp_path / "main.tex").write_text(trial)
        assert not audit_prose_claim_and_numeric_integrity(tmp_path)["passed"]
        duel = _duel(tmp_path, [PREFERENCE], status="APPROVE", trial=trial, truth=json.dumps(truth))
        assert not duel["approved"] and "coverage" in duel["hold_critiques"][0].lower()


@pytest.mark.parametrize("category", ["FACTUAL_ERROR", "REGRESSION", "EVIDENCE_CONFLICT", "TARGET_NOT_ADDRESSED", "OTHER"])
def test_sign_reversal_blocks_without_numbers_or_locator(tmp_path, category):
    objection = dict(category=category, critique="The sign of the estimated effect is reversed")
    duel = _duel(tmp_path, [objection])
    assert not duel["approved"] and any(objection["critique"] in msg for msg in duel["hold_critiques"])


def test_malformed_objection_preserves_located_veto(tmp_path):
    unknown = dict(category="OTHER", critique="Check evidence")
    for bad in (unknown, None):
        duel = _duel(tmp_path, [bad, ERROR, PREFERENCE], status="APPROVE")
        assert not duel["approved"]
        assert any("Table 2" in c and "Wrong denominator" in c for c in duel["hold_critiques"])
        assert all(v["preferences"] == [PREFERENCE] for v in duel["votes"])
    assert not _duel(tmp_path, [unknown], status="APPROVE")["approved"]


@pytest.mark.parametrize("objections", [None, []])
def test_hold_requires_explicit_preferences(tmp_path, objections):
    duel = _duel(tmp_path, objections, critique="The direction is reversed")
    assert not duel["approved"] and "direction is reversed" in duel["hold_critiques"][0]
    assert _duel(tmp_path, objections, status="APPROVE")["approved"]


def test_only_explicit_attributions_bind_grouped_numbers(tmp_path):
    (tmp_path / "chart.json").write_text('{"figure": 1, "n": 1000}')
    (tmp_path / "folds.json").write_text('{"scores": [0.3, 0.4, 0.5]}')
    metrics, _ = _load_ground_truth_metrics(tmp_path)
    trial = "Figure 2 shows 50 samples. 2 of 10 subjects were excluded. n = 1,000."
    (tmp_path / "main.tex").write_text(trial)
    assert audit_prose_claim_and_numeric_integrity(tmp_path)["passed"]
    assert _duel(tmp_path, [], status="APPROVE", trial=trial, truth=json.dumps(metrics))["approved"]
    for wrong in ("n = 1,001", "folds.json#/scores/2 = 0.9"):
        assert not _duel(tmp_path, [], status="APPROVE", trial=wrong, truth=json.dumps(metrics))["approved"]


@pytest.mark.parametrize("trial, approved", [
    ("accuracy = 0.60, recall = 0.80", True),    # One error fixed.
    ("accuracy = 0.70, recall = 0.80", True),    # One error reduced.
    ("accuracy = 0.60, recall = 0.95", False),   # One error worsened.
    ("accuracy = 0.60, recall = 0.70, n = 4", False),  # Fewer errors, new metric.
])
def test_numeric_veto_compares_error_identity(tmp_path, trial, approved):
    duel = _duel(tmp_path, [], status="APPROVE", incumbent="accuracy = 0.90, recall = 0.80",
                 trial=trial, truth='{"accuracy":0.60,"recall":0.70,"n":5}')
    assert duel["approved"] is approved
    if not approved:
        assert duel["votes"] == []


@pytest.mark.parametrize("prefix", ["From missing.json, coverage", "missing.json#/coverage"])
def test_unknown_source_blocks_but_unique_basename_resolves(tmp_path, prefix):
    truth = '{"results/a.json#/coverage":0.60}'
    duel = _duel(tmp_path, [], status="APPROVE", trial=f"{prefix} was 0.60.", truth=truth)
    assert not duel["approved"] and "Unknown source missing.json" in duel["hold_critiques"][0]
    for value, approved in [("0.60", True), ("0.90", False)]:
        trial = f"{prefix.replace('missing', 'a')} was {value}."
        assert _duel(tmp_path, [], status="APPROVE", trial=trial, truth=truth)["approved"] is approved


CLAIM = dict(pointer="/groups/0/effect", metric="effect", denominator=50, tolerance=0.001)
MANIFEST = dict(output_json_rel="a.json", estimand="mean difference", headline_claims=[CLAIM])


def _result(value=0.0, denominator=50, estimand="mean difference"):
    return {"groups": [dict(effect=value, denominator=denominator, estimand=estimand)],
            "null_or_negative_result": True}


@pytest.mark.parametrize("data", [{}, {"null_or_negative_result": True}, {"result": ["missing", None]}])
def test_empty_or_nonnumeric_output_fails(data):
    with pytest.raises(ValueError, match="numeric"):
        _verify_experiment_results(data, data, MANIFEST, "a.json")


def test_nested_recomputation_checks_identity_and_tolerance():
    for second in (_result(0.01), _result(denominator=40), _result(estimand="median difference")):
        with pytest.raises(ValueError):
            _verify_experiment_results(_result(), second, MANIFEST, "a.json")
    with pytest.raises(ValueError, match="denominator"):
        _verify_experiment_results(_result(denominator=40), _result(denominator=40), MANIFEST, "a.json")
    with pytest.raises(ValueError, match="path"):
        _verify_experiment_results(_result(), _result(), MANIFEST, "b.json")


@pytest.mark.parametrize("attribution", ["0.60 (48 of 80)", r"60\% (48 of 80)", "48 of 80"])
def test_attributed_denominator_must_match_selected_record(tmp_path, attribution):
    headlines = _verified_headlines([dict(status="COMPLETED_VERIFIED", manifest_json=json.dumps(MANIFEST),
                                          result_json=json.dumps(_result(0.60)))])
    trial = f"Effect was {attribution}."
    duel = _duel(tmp_path, [], status="APPROVE", trial=trial, headlines=headlines)
    assert not duel["approved"]
    assert "Wrong denominator" in duel["hold_critiques"][0] and "mean difference" in duel["hold_critiques"][0]
    assert _duel(tmp_path, [], status="APPROVE", trial=trial.replace("48 of 80", "30 of 50"),
                 headlines=headlines)["approved"]


def test_matching_null_claim_keeps_source_and_exact_zero():
    claims = _verify_experiment_results(_result(), _result(0.0005), MANIFEST, "a.json")
    assert claims == [dict(CLAIM, value=0, source="a.json", estimand="mean difference")]


def test_equivalent_selector_paths_bind_worktree_metric(tmp_path):
    (tmp_path / "results").mkdir()
    (tmp_path / "results/a.json").write_text(json.dumps(_result(0.60)))
    for source in ("./results/a.json", r"results\a.json", "results//./a.json"):
        manifest = dict(MANIFEST, output_json_rel=source)
        headlines = _verified_headlines([dict(status="COMPLETED_VERIFIED", manifest_json=json.dumps(manifest),
                                              result_json=json.dumps(_result(0.60)))])
        (tmp_path / "main.tex").write_text("Effect was 0.90.")
        assert audit_prose_claim_and_numeric_integrity(tmp_path, headlines=headlines)["rounding_mismatches"]
        (tmp_path / "main.tex").write_text(f"From {source}, effect was 0.6009.")
        assert audit_prose_claim_and_numeric_integrity(tmp_path, headlines=headlines)["passed"]


def test_percentage_of_cases_checks_denominator_once(tmp_path):
    headlines = {"a.json#/coverage": dict(value=0.01, denominator=100, tolerance=0.001, estimand="coverage")}
    for attribution, approved in [(r"1\% of 100 cases", True), (r"100\% of 100 cases", False),
                                  (r"1\% of 50 cases", False), ("1 of 100 cases", True)]:
        duel = _duel(tmp_path, [], status="APPROVE", trial=f"Coverage was {attribution}.", headlines=headlines)
        assert duel["approved"] is approved


def test_supporting_fraction_matches_claim_and_record(tmp_path):
    headlines = {"a.json#/coverage": dict(value=0.60, denominator=50, tolerance=0.001, estimand="coverage")}
    for attribution, approved in [("0.60 (40 of 50)", False), ("0.6009 (30 of 50)", True)]:
        duel = _duel(tmp_path, [], status="APPROVE", trial=f"Coverage was {attribution}.", headlines=headlines)
        assert duel["approved"] is approved


def test_ground_truth_names_are_file_scoped(tmp_path):
    for name, value in (("a", 1), ("b", 2)):
        (tmp_path / f"{name}.json").write_text(json.dumps(_result(value)))
    metrics, denoms = _load_ground_truth_metrics(tmp_path)
    assert "effect" not in metrics and denoms == {50}
    assert metrics["a.json#/groups/0/effect"] == 1
    assert metrics["b.json#/groups/0/effect"] == 2


def test_only_unique_or_file_qualified_metrics_bind(tmp_path):
    (tmp_path / "a.json").write_text('{"coverage": 0.60}')
    other = tmp_path / "b.json"
    other.write_text('{"coverage": 0.90}')
    text = tmp_path / "main.tex"
    for prefix in ("From a.json, coverage", "a.json#/coverage"):
        text.write_text(f"{prefix} was 0.60.")
        assert audit_prose_claim_and_numeric_integrity(tmp_path)["passed"]
        text.write_text(f"{prefix} was 0.90.")
        assert audit_prose_claim_and_numeric_integrity(tmp_path)["rounding_mismatches"]
    text.write_text("Coverage was 0.60.")
    assert audit_prose_claim_and_numeric_integrity(tmp_path)["passed"]


def test_verified_selector_binds_prose_before_slurm_result_is_copied(tmp_path, monkeypatch):
    ledger = Mock()
    ledger.consume_queued_directives.return_value = []
    exp = dict(status="NULL_OR_NEGATIVE_VERIFIED", manifest_json=json.dumps(MANIFEST),
               result_json=json.dumps(_result(0.6)))
    ledger.list_projects.return_value = [dict(project_id="paper", experiments=[exp])]
    monkeypatch.setattr("paper_arsenal.autopilot.engine.run_harmonized_cross_repo_check", lambda *_a, **_kw: {})
    for value, expected in (("0.90", 1), ("0.6009", 0), ("0.602", 1)):
        (tmp_path / "main.tex").write_text(f"Effect was {value}.")
        audit = refresh_project_backlog_from_incumbent(ledger, "paper", tmp_path, "ICML")
        assert audit["factual_defects"] == expected


@pytest.mark.parametrize("case, expected", [
    ("different", "RECOMPUTE_MISMATCH"), ("no_write", "RECOMPUTE_MISMATCH"),
    ("wrong_path", "MISSING_OUTPUT"), ("matching", "NULL_OR_NEGATIVE_VERIFIED"),
    ("receipt_only", "RECOMPUTE_MISMATCH"), ("receipt_mismatch", "RECOMPUTE_MISMATCH"),
    ("receipt_matching", "NULL_OR_NEGATIVE_VERIFIED"), ("legacy_receipt", "NULL_OR_NEGATIVE_VERIFIED"),
])
def test_slurm_recomputes_registered_output_from_trial_root(tmp_path, case, expected):
    root = tmp_path / "trial/worktree"
    (root / "results").mkdir(parents=True)
    (root / "scripts").mkdir()
    output = root / "results/a.json"
    manifest = dict(MANIFEST, output_json_rel="results/a.json", script_rel="scripts/run.py")
    script = root / manifest["script_rel"]
    second = _result(0.9 if case in ("different", "receipt_mismatch") else 0)
    code = ("from pathlib import Path\n"
            "Path('results').mkdir(exist_ok=True)\n"
            f"Path('results/a.json').write_text({json.dumps(second)!r})\n")
    script.write_text("pass\n" if case == "no_write" else code)
    original = root / "a.json" if case == "wrong_path" else output
    original.write_text(json.dumps(_result()))
    if "receipt" in case:
        manifest["verify_on_compute"] = True
        output.with_suffix(".json.verified").write_text(hashlib.sha256(output.read_bytes()).hexdigest())
        if case in ("legacy_receipt", "receipt_only"):
            script.unlink()
        if case == "legacy_receipt":
            del manifest["headline_claims"]
    # A stale sibling script must never replace the registered script.
    (original.parent / "run.py").write_text("pass\n")
    job = dict(job_key="job", state="COMPLETED", epoch_id="trial", script_path=str(root / "run.sbatch"))
    exp = dict(exp_id="exp", execution_mode="slurm", slurm_job_key="job", status="RUNNING",
               backlog_item_id="task", manifest_json=json.dumps(manifest))
    ledger = Mock()
    ledger.list_projects.return_value = [dict(project_id="paper", slurm_jobs=[job], experiments=[exp])]
    ledger._harvest_slurm_group.return_value = {"backlog_applied": True}
    harvest_completed_slurm_experiments(ledger, "paper", tmp_path / "base/worktree")
    assert ledger._harvest_slurm_group.call_args.kwargs["new_exp_status"] == expected
    assert json.loads(original.read_bytes()) == _result()
    assert not (root / "results/results").exists()


@pytest.mark.parametrize("first, second", [
    ({"folds": [0.4, 0.6]}, {"folds": [0.6, 0.4]}),
    ({"mean": 0.5}, {"mean": 0.5, "verification_seed": 42}),
    ({"stats": {"mean": 0.5}}, {"stats": {"mean": 0.7}}),
    ({}, {}),
])
def test_legacy_verification_only_compares_first_pass_top_level_numbers(first, second):
    assert _verify_experiment_results(first, second, {}, "a.json") == []
    with pytest.raises(ValueError, match="mismatch"):
        _verify_experiment_results({"mean": 0.5}, {"mean": 0.7}, {}, "a.json")


def test_legacy_local_verifier_can_read_first_output(tmp_path):
    ledger = Mock()
    ledger.vendor_health.return_value = {}
    ledger.effective_controls.return_value = {"paused": False}
    ledger.list_projects.return_value = []
    ledger.can_apply_backlog_failure.return_value = (True, {})
    ledger.claim_local_experiment_execution.return_value = {"allowed": True, "claim_token": "token"}
    ledger.atomic_finalize_local_experiment.return_value = {}
    ledger.begin_local_promotion_phase.return_value = False  # Stop before any Git operation.
    root = tmp_path / "trial/worktree"
    root.mkdir(parents=True)
    spec = dict(preregistration=dict(hypothesis="Stable mean", estimand="mean"), output_json_rel="a.json",
                script_code="""import sys
from pathlib import Path
p = Path('a.json')
data = p.read_text() if '--shuffle-verify' in sys.argv else '{"mean": 0.5}'
p.write_text(data)
""")
    _handle_experiment_execution(
        ledger=ledger, project_id="paper", p_dir=tmp_path, venue="ICML",
        item=dict(item_id="task", fingerprint="mean"), inc_epoch_id="base", trial_epoch_id="trial",
        trial_dir=root.parent, trial_wt=root, spec=spec, judge_roles=["judge"],
        invoke_fn=lambda *_: _response({"approved": True}), budget=ClosedLoopBudget(),
        profile=Mock(), baseline_orig_sha="", git_mgr=Mock(discard_reset=Mock(return_value="")),
        inc_must_fix=0, review_score=None,
    )
    assert ledger.begin_local_promotion_phase.called, ledger.atomic_finalize_local_experiment.call_args
