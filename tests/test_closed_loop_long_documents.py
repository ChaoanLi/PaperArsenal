import json
from pathlib import Path
import threading
from types import SimpleNamespace
import paper_arsenal.autopilot.engine as loop
import paper_arsenal.autopilot.engine as ex

def test_large_paper_and_swapped_diff(tmp_path: Path):
    path=tmp_path / 'paper/main.tex'
    path.parent.mkdir()
    left = "A" * 1100 + "\n" + "old text\n" * 4000 + "original conclusion\n"
    right=left.replace("original conclusion", "revised conclusion")
    path.write_text(left)
    item=dict(target_rel_path='paper/main.tex', action_type='REVISE_PROSE_CLAIM',problem_statement="conclusion")
    prompt=loop._build_author_action_prompt("ACL",item,tmp_path,{},{})
    assert "A"*1000 in prompt
    seen=[]
    def referee(role,prompt,folder):
        seen.append(prompt)
        return SimpleNamespace(status='PASS', evidence={'output': json.dumps(dict(winner="B" if len(seen)==1 else "A",status='APPROVE'))})
    verdict=loop.run_order_swapped_blind_duel(venue="ACL",backlog_item=item,incumbent_excerpt=left,
        trial_excerpt=right,ground_truth_summary="",judge_roles=['astra','carbon'],sandbox_dir=tmp_path,invoke_fn=referee)
    assert verdict["approved"] and len(seen)==2
    assert seen[0].index("original conclusion")<seen[0].index("revised conclusion")
    assert seen[1].index("original conclusion")>seen[1].index("revised conclusion")

def test_parallel_isolation(tmp_path: Path,monkeypatch):
    seen=[]
    barrier=threading.Barrier(2, timeout=5)
    class Fake:
        def list_projects(self):
            return [dict(project_id=s) for s in ["p","q"]]
        def upsert_autopilot_meta(self,pid,**kw):seen.append(kw["work_state"])
    def step(db,pid,**kw):
        barrier.wait()
        if pid=='p':raise ValueError("bad input")
        return dict(project_id=pid,work_state='ACTIVE_ITERATING',promoted=True)
    monkeypatch.setattr(loop,'execute_single_closed_loop_step',step)
    monkeypatch.setattr(ex,'render_multi_project_portal_html',lambda *a,**kw:None)
    r=loop.run_continuous_autonomous_team(Fake(),tmp_path,tmp_path,budget=loop.ClosedLoopBudget(parallel_projects=2,max_cycles=1))
    assert r['promotions_this_run']==1 and seen==['FAILED']

def test_percent_grouping_and_unrelated_metric(tmp_path: Path):
    (tmp_path/'paper').mkdir()
    (tmp_path/'results.json').write_text('{"test_error":0.148,"ridge_penalty_frozen":0.05}')
    p=tmp_path/'paper/main.tex'
    p.write_text(r'1,200 of 1,600 simulation runs (75.0\%). For $1/2$, $o(1)$. The test error varies. The cut-off is 0.2.')
    assert loop.audit_prose_claim_and_numeric_integrity(tmp_path)['passed']
    p.write_text(r'1,200 of 1,600 simulation runs (68.0\%). The test_error was 0.2.')
    assert loop.audit_prose_claim_and_numeric_integrity(tmp_path)['factual_defects_count']==2
