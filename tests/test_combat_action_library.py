"""Exact variant readiness and reusable explicitly supplied round templates."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds, expand_action_library
from test_team_survival import m, start, run
from test_team_readiness import candidate, query
from test_combat_confirmed_cast_terms import enrolled, terms, SID
from test_combat_variant_casts import CASES, replace
from test_team_resources import h
from test_batch_search import single, round_plan, tick
from test_combat_resource_variant_outcome import SPRING, variant_stream


def review(sid, *inputs):
    return dict(query(3,1,*inputs), include_registered_variants=True)


@pytest.mark.parametrize('did,rank,record,sid,variant,raw_before,raw_after', CASES)
def test_exact_alternatives(did,rank,record,sid,variant,raw_before,raw_after):
    replacement=replace(rank,record,sid,variant)
    a=candidate(sid,None,None,True)
    b=dict(a,replacement=replacement)
    es=[enrolled(sid,[terms(sid,1,2),terms(sid,2,3,replacement=replacement)]),start(2),review(sid,a,b)]
    original=deepcopy(es)
    rows=[r for r in run(es,[m(1,did,rank)])['team_action_reviews'][0]['candidates'] if r['skill_id']==sid]
    assert [r['actual_skill_id'] for r in rows]==[sid,variant]
    assert [r['spent_points'] for r in rows]==[1,2]
    assert [r['cooldown_on_use'] for r in rows]==[2,3]
    assert all(r['status']=='receipt_ready' for r in rows)
    assert rows[1]['receipt_preview']['replacement']==replacement
    assert rows[1]['actual_source_fields'] is not None
    assert es==original
    es[-1]=review(sid,a)
    rows=[r for r in run(es,[m(1,did,rank)])['team_action_reviews'][0]['candidates'] if r['skill_id']==sid]
    assert rows[1]['status']=='unknown' and rows[1]['missing']==['other_requirements']
    es[0]['initial_cooldowns'][0]['remaining']=1
    es[-1]=review(sid,a,b)
    rows=[r for r in run(es,[m(1,did,rank)])['team_action_reviews'][0]['candidates'] if r['skill_id']==sid]
    assert all(r['status']=='blocked' and 'cooldown_active' in r['blockers'] for r in rows)


@pytest.mark.parametrize('did,rank,sid,amount',SPRING)
def test_summon_alternatives(did,rank,sid,amount):
    es=variant_stream(rank,sid)
    replacement=es[2]['receipt']['replacement']
    es=[dict(es[0],cast_terms=[terms(sid,1,2,replacement=replacement)]),start(2),review(sid)]
    rows=[r for r in run(es,[m(1,did,rank)])['team_action_reviews'][0]['candidates'] if r['skill_id']==sid]
    assert rows[0]['replacement'] is None and rows[1]['replacement']==replacement
    assert rows[1]['status']=='unknown' and rows[1]['missing']==['other_requirements']


def test_variant_mode_validation():
    a=candidate(SID,None,None)
    for q in (review(SID,a,a),dict(review(SID,a),include_registered_variants=1)):
        with pytest.raises(ValueError):
            run([enrolled(),start(2),q],[m(1,1021)])


def scenario():
    args=single(1021,0,SID,[dict(event='confirmed_hit',hit=h(1,1,SID)['hit'])])
    args['events'][0]['cast_terms']=[terms(SID,1,1)]
    actions=args.pop('actions');args.pop('action_count')
    actions[0]['candidate'].update(spent_points=None,cooldown_on_use=None)
    args['rounds']=[round_plan(actions),round_plan(actions,before=[tick(sid=SID)])]
    return args


def compact(args):
    out=deepcopy(args)
    out['action_library']=deepcopy(out['rounds'][0]['actions'])
    for r in out['rounds']:
        r['action_ids']=[a['id'] for a in r.pop('actions')]
    return out


def test_library_exact_replay_parity():
    args=scenario();short=compact(args);original=deepcopy(short)
    assert search_team_rounds(**args)==search_team_rounds(**short)
    assert short==original
    best=search_team_rounds(**short)['best_orders'][0]
    assert search_team_rounds(**short,selected_path=best)['selected_path']['status']=='replayed'


def test_library_rechecks_readiness_each_round():
    args=compact(scenario())
    args['rounds'][1]['before']=[]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==0
    assert out['branches'][-1]['status']=='blocked'
    assert out['branches'][-1]['readiness']['blockers']==['cooldown_active']
    assert out['branches'][-1]['readiness']['receipt_preview'] is None


@pytest.mark.parametrize('mode',['empty','duplicate','unknown','duplicate_ref','mixed','unused','invalid_id'])
def test_library_rejects_ambiguous_inputs(mode):
    args=compact(scenario());lib=args['action_library'];rounds=args['rounds']
    if mode=='empty': lib.clear()
    elif mode=='duplicate':lib.append(deepcopy(lib[0]))
    elif mode=='unknown':rounds[0]['action_ids']=['missing']
    elif mode=='duplicate_ref':rounds[0]['action_ids']*=2
    elif mode=='mixed':rounds[0]['actions']=lib
    elif mode=='unused':lib.append(dict(lib[0],id='unused'))
    else:rounds[0]['action_ids']=[[]]
    with pytest.raises(ValueError):search_team_rounds(**args)


def test_expanded_library_has_independent_rounds():
    args=compact(scenario());rows=expand_action_library(args['rounds'],args['action_library'])
    rows[0]['actions'][0]['candidate']['spent_points']=3
    assert rows[1]['actions'][0]['candidate']['spent_points'] is None
    assert args['action_library'][0]['candidate']['spent_points'] is None


def test_dummy_path_range_compact_parity():
    from gfl2tool.services.doll_combat.dummy_validation import inspect_dummy_path_range
    args=scenario()
    assert inspect_dummy_path_range(scenario=args)==inspect_dummy_path_range(scenario=compact(args))


def test_account_preparation_library_parity():
    from test_integrated_search import account_input
    from gfl2tool.services.doll_combat.team_account import search_account_rounds
    bundle,args=account_input()
    assert search_account_rounds(bundle,**args)==search_account_rounds(bundle,**compact(args))


def test_loadout_comparison_library_parity():
    from test_loadout_compare import example
    from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
    args=example()
    for i,r in enumerate(args['scenario']['rounds']):
        for a in r['actions']:
            a['id']=f"{a['id']}_{i}"
    short=deepcopy(args)
    short['scenario']['action_library']=[a for r in short['scenario']['rounds'] for a in r['actions']]
    for r in short['scenario']['rounds']:
        r['action_ids']=[a['id'] for a in r.pop('actions')]
    assert compare_team_loadouts(**args)==compare_team_loadouts(**short)


def test_dummy_selected_path_library_parity():
    from gfl2tool.services.doll_combat.dummy_validation import select_dummy_path
    from test_combat_dummy_validation import fixture
    args=scenario()
    path=search_team_rounds(**args)['best_orders'][0]
    protocol=fixture(turns=2)['protocol']
    assert select_dummy_path(scenario=args,path=path,protocol=protocol)==select_dummy_path(scenario=compact(args),path=path,protocol=protocol)


def test_library_reports_unknown_terms_separately_from_blocked():
    args=compact(scenario())
    args['events'][0]['cast_terms'][0]['spent_points']=None
    result=search_team_rounds(**args)
    assert result['ranked_orders']==0
    assert result['branches'][0]['readiness']['missing']==['spent_points']
    assert result['branches'][0]['status']=='unknown'


def test_cli_round_library(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    args=compact(scenario())
    path=tmp_path/'scenario.json'
    path.write_text(json.dumps(args),encoding='utf-8')
    main(['combat-team-round-search',str(path)])
    result=json.loads(capsys.readouterr().out)
    assert result['ranked_orders']==1
