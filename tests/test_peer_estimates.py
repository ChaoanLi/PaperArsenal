import json
from pathlib import Path

import pytest

from foundry.progress import compute_project_progress_and_history, lookup_venue_base_rate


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
