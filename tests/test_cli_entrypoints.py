import json
from pathlib import Path
import pytest
from paper_arsenal.align import write_alignment_contract
from paper_arsenal.ledger.store import FoundryLedger
from paper_arsenal.autopilot.engine import onboard_project_to_foundry
from paper_arsenal.cli import main
from paper_arsenal.tui import build_dashboard_snapshot
from paper_arsenal.hpc.deploy import install_bundled_skills_to_agent_homes

def sample(tmp):
    p=tmp/'workspace'/'demo'
    p.mkdir(parents=True)
    (p/'main.tex').write_text(r'\documentclass{article}\begin{document}Test\end{document}')
    db=FoundryLedger(tmp/'ledger.sqlite',tmp/'events')
    profile=dict(project_dir=str(p),project_id='demo',inferred_venue='ICML',title_inferred='Demo',inferred_stage='draft',candidate_protected_paths=[])
    return db,p,dict(discovered_projects=[profile])

def test_preserve_registered_scope_and_identity(tmp_path):
    db,p,d=sample(tmp_path)
    onboard_project_to_foundry(db,p,'JASA',project_id='existing',scope='layout_only')
    before=db.list_projects()
    result=write_alignment_contract(p.parent,d,ledger=db)
    assert db.list_projects()==before
    row=result['aligned_projects'][0]
    assert (row['project_id'],row['target_venue'],row['scope'])==('existing','JASA','layout_only')

def test_same_id_cannot_reset_checklist(tmp_path):
    db,p,d=sample(tmp_path)
    onboard_project_to_foundry(db,p,'JASA',project_id='demo',scope='layout_only')
    db.upsert_checklist_item('demo','C1_empirical_peer_tex','PASS','already done')
    before=db.list_projects()
    write_alignment_contract(p.parent,d,ledger=db)
    assert db.list_projects()==before

def test_colliding_id_different_path_fails_before_writes(tmp_path):
    db,p,d=sample(tmp_path)
    other=tmp_path/'other'
    other.mkdir()
    onboard_project_to_foundry(db,other,'ACL',project_id='demo')
    before=db.list_projects()
    with pytest.raises(ValueError):
        write_alignment_contract(p.parent,d,ledger=db)
    assert db.list_projects()==before

def test_explicit_none_selected_and_no_spend(tmp_path):
    db,p,d=sample(tmp_path)
    x=write_alignment_contract(p.parent,d,dict(active_projects=[],max_gpu_hours_per_project=0,max_agent_calls_per_project=0),db)
    assert not db.list_projects()
    assert set(json.loads(Path(x['alignment_json']).read_text())['budget'].values())=={0}

def test_dashboard_reads_real_fields(tmp_path,monkeypatch):
    db,p,d=sample(tmp_path)
    onboard_project_to_foundry(db,p,'ACL',project_id='demo')
    monkeypatch.setattr('paper_arsenal.tui._probe_live_squeue',lambda:[])
    state=p/'.foundry'
    (state/'results.tsv').write_text('status\treview_score\nseed\t0.00\nkeep\t0.00\n')
    (state/'REVIEW_STATE.json').write_text('{"score_history":[{"score":7.5}]}')
    row=build_dashboard_snapshot(db,tmp_path,tmp_path)['projects'][0]
    assert row['keep_count']==1
    assert row['score_history']==[7.5]
    assert row['original_sha256']==db.list_projects()[0]['autopilot']['baseline_tree_sha256'][:16]

def test_unmanaged_legacy_link_survives(tmp_path):
    legacy = tmp_path / '.agents/skills/research-foundry'
    legacy.parent.mkdir(parents=True)
    custom = tmp_path / 'custom'
    custom.mkdir()
    used_symlink = False
    try:
        legacy.symlink_to(custom, target_is_directory=True)
        used_symlink = True
    except OSError:
        legacy.mkdir()
        (legacy / 'custom_note.txt').write_text('keep', encoding='utf-8')
    install_bundled_skills_to_agent_homes(tmp_path, apply_install=True)
    if used_symlink:
        assert legacy.is_symlink()
    else:
        assert (legacy / 'custom_note.txt').read_text(encoding='utf-8') == 'keep'

def test_long_inline_answers_no_ledger(tmp_path):
    home=tmp_path/'empty'
    rc=main(['--home',str(home),'--scratch',str(tmp_path/'scratch'),'align','--dir',str(tmp_path),'--answers-json',json.dumps({'immediate_goal':'x'*300}),'--no-register'])
    assert rc==0
    assert not (home/'.foundry/state/ledger.sqlite').exists()

@pytest.mark.parametrize('answers', [
    {'max_agent_calls_per_project': True}, {'max_agent_calls_per_project': 0.5},
    {'max_gpu_hours_per_project': float('nan')}, {'max_gpu_hours_per_project': -1},
    {'project_scopes': {'demo': 'layout-only'}}, {'project_scopes': {'typo': 'full'}},
    {'strict_layout_only': True, 'project_scopes': {'demo': 'full'}},
])
def test_fail_before_registration(tmp_path,answers):
    db,p,d=sample(tmp_path)
    with pytest.raises(ValueError):
        write_alignment_contract(p.parent,d,answers,db)
    assert not db.list_projects()

def test_legacy_id_and_scope_across_tiers(tmp_path):
    db,p,d=sample(tmp_path)
    onboard_project_to_foundry(db,p,'ACL',project_id='stable',scope='layout_only')
    result=write_alignment_contract(p.parent,d,dict(active_projects=['stable'],strict_layout_only=True,autonomy_tier='overnight'),db)
    assert result['aligned_projects'][0]['scope']=='layout_only'
    with pytest.raises(ValueError):
        write_alignment_contract(p.parent,d,dict(project_scopes={'stable':'full'}),db)

def test_reject_second_controller(tmp_path,monkeypatch):
    monkeypatch.setattr('paper_arsenal.cli.get_daemon_status',lambda h: {'daemon_running':True})
    assert main(['--home',str(tmp_path),'autopilot','--continuous'])==2
