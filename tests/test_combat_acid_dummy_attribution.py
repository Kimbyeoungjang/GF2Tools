"""Disjoint model damage receipts and scoped manual observation comparisons."""
from copy import deepcopy
from fractions import Fraction
import pytest

from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger, attribution_distribution, METRICS
from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan
from test_combat_acid_dummy_validation import inputs, model, compare


def reconciled(m):
    assert m['complete']
    for path in m['paths']:
        ledger=receipt_ledger(path)
        for i,key in enumerate(METRICS):
            assert sum(r[i] for r in ledger.values())==path[key]
    for metric in METRICS[:2]:
        total,groups,present=attribution_distribution(m,metric,{})
        assert present
        assert total['expected']==m['conditional_expectations'][metric]
        for rows in groups.values():
            assert sum(Fraction(r['expected']) for r in rows)==Fraction(total['expected'])
            assert all(sum(Fraction(o['probability']) for o in r['outcomes'])==1 for r in rows)
    return groups


@pytest.mark.parametrize('selector,expected',[({},'485/2'),({'doll_id':1052},'225/2'),({'skill_id':10510501},'130'),({'turn':1,'doll_id':1052,'source':'declared_cast'},'225/2')])
def test_scoped_prediction(selector,expected):
    p,s=inputs(damage_filter=selector)
    saved=deepcopy((p,s))
    m=model(prepare_acid_dummy_plan(protocol=p,scenario=s))
    assert m['expected']==expected and m['total_expected']=='485/2' and m['receipt_reconciled']
    assert (p,s)==saved
    assert sum(Fraction(r['expected']) for r in m['receipt_breakdown']['doll_id'])==Fraction(485,2)


def test_scoped_observation():
    p,s=inputs(damage_filter={'doll_id':1052})
    r=compare(p,s,'1,true,true,1,100,true','2,true,true,1,150,true')
    assert model(r)['observed_minus_predicted']=='25/2'
    assert r['status']=='descriptive_only' and 'receipt_scope_not_game_counter_attribution' in r['coverage_flags']
    assert model(r)['outside_conditional_support_run_ids']==[]


def test_effective_damage_and_missing_group_zero():
    p,s=inputs(hp=100,damage_filter={'doll_id':1052},damage_scope='effective_hp_loss')
    m=model(prepare_acid_dummy_plan(protocol=p,scenario=s))
    assert m['expected']=='100'
    assert m['maximum']==100
    p['damage_filter']={'skill_id':99999999}
    missing=model(prepare_acid_dummy_plan(protocol=p,scenario=s))
    assert missing['expected']=='0' and not missing['receipt_filter_present']
    r=compare(p,s,'1,true,true,1,0,true')
    assert model(r)['observed_minus_predicted'] is None
    assert 'receipt_filter_not_present_in_model' in r['coverage_flags']


@pytest.mark.parametrize('bad',[None,{'turn':2},{'doll_id':True},{'source':'a b'},{'skill_id':0},{'target_id':1}])
def test_bad_filter(bad):
    p,s=inputs(damage_filter=bad)
    with pytest.raises(ValueError): prepare_acid_dummy_plan(protocol=p,scenario=s)


def test_incomplete_and_receipt_mismatch():
    from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
    p,s=inputs(damage_filter={})
    raw=compile_dynamic_preview(**s)['pairs'][0]['models'][0]['paths'][0]
    bad=deepcopy(raw); bad['predicted_damage']+=1
    with pytest.raises(ValueError,match='합계 불일치'): receipt_ledger(bad)
    s['config']['conditions'].pop()
    m=model(prepare_acid_dummy_plan(protocol=p,scenario=s))
    assert not m['complete'] and m['expected'] is None and 'receipt_breakdown' not in m


def test_area_and_support_ownership():
    from test_combat_acid_action_matrix_mechty_area import setup,execute
    p,sid,ult,_=setup(leap=True,used=2)
    m=execute(p,sid,ult)
    groups=reconciled(m)
    assert {r['value'] for r in groups['doll_id']}=={1051,1052,1021}
    assert any(r['value']=='hypothetical_peritya_support' for r in groups['source'])


def test_tick_death_chain_and_tusk():
    from test_combat_acid_action_matrix_toxic import combined,run,tick,chain
    from test_combat_acid_action_matrix_tick_damage import enable
    from test_combat_acid_action_matrix_tusk import tusk
    from test_combat_acid_action_matrix_dynamic import model as combat_model
    from test_combat_acid_action_matrix_leap_resource import B,ULT
    from test_combat_acid_vitals import state
    p=enable(combined(acid=((1,2,2),),initial=((1,2),),boundaries=[tick(2,1,1,targets=(1,))]))
    tusk(p,mode='conditional_hp',attack=100)
    m=combat_model(run(p,{1:state(100,1),2:state(50,0),3:state(1000,0)},slots=((1,B,3),(2,ULT,3)),ch=chain(active=(1,),damages=((1,2,60),(2,3,70)))))
    groups=reconciled(m)
    assert {'strong_acid_tick','toxic_death_burst','tusk'} <= {r['value'] for r in groups['source']}
    assert None in {r['value'] for r in groups['skill_id']}


def test_global_ultimate():
    from test_combat_acid_action_matrix_global_ultimate import global_setup
    from test_combat_acid_action_matrix_toxic import run
    from test_combat_acid_action_matrix_dynamic import model as combat_model
    p,sid=global_setup(initial=((1,1),),acid=((1,2,1),(2,3,2)))
    groups=reconciled(combat_model(run(p,slots=((1,sid,3),))))
    assert {'global_ultimate_tick','toxic_forced_burst'} <= {r['value'] for r in groups['source']}


def test_grenade_secondary_and_support():
    from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary,enable_extra,leap_config,multi_turn
    p,sid,ult,g,n=leap_config(); secondary(enable_extra(n))
    groups=reconciled(multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)]))
    assert {'grenade','grenade_fixed','grenade_support'} <= {r['value'] for r in groups['source']}


def test_terrain_conditional_extra_zero_mass():
    from test_combat_acid_action_matrix_terrain_projected import prepare,with_extra,projected_run
    from test_combat_acid_action_matrix_dynamic import condition
    from test_combat_acid_vitals import state
    p,sid,ult,t=prepare((1,4,(2,))); with_extra(p,sid,ult,'direct_target_killed')
    st={1:state(180,20),2:state(1000,20),3:state(1000,20)}
    rows=[condition(1,attack=100,critical=None,rate=25)]+[condition(i,attack=100) for i in (2,210,211,201,202,203,230)]
    m=projected_run(p,sid,ult,st,rows)
    groups=reconciled(m)
    terrain=next(r for r in groups['source'] if r['value']=='terrain_action_end')
    assert terrain['outcomes']==[dict(damage=0,probability='3/4'),dict(damage=51,probability='1/4')]


def test_precision_and_ultimate_secondary():
    from test_combat_acid_action_matrix_precision import setup,execute
    from test_combat_acid_action_matrix_ultimate_area import make
    from test_combat_acid_action_matrix_toxic import run
    from test_combat_acid_action_matrix_dynamic import model as combat_model
    g=reconciled(combat_model(execute(setup())))
    assert next(r for r in g['source'] if r['value']=='precision')['expected']=='150'
    p,sid=make(3)
    g=reconciled(combat_model(run(p,slots=((1,sid,1),))))
    assert next(r for r in g['source'] if r['value']=='ultimate_secondary')['expected']=='260'


def test_dream_fixed_and_unscored_nominal_tusk():
    from test_combat_acid_action_matrix_mechty_dream import setup,dream,execute
    from test_combat_acid_action_matrix_toxic import combined,run
    from test_combat_acid_action_matrix_tusk import tusk
    from test_combat_acid_action_matrix_dynamic import model as combat_model
    p,sid,ult,_=setup(); dream(p)
    g=reconciled(execute(p,sid,ult))
    assert next(r for r in g['source'] if r['value']=='dream_fixed')['expected']=='100'
    g=reconciled(combat_model(run(tusk(combined()))))
    assert 'tusk' not in {r['value'] for r in g['source']}


def test_filter_token_and_cli(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    from gfl2tool.services.doll_combat.acid_dummy_validation import compare_acid_dummy_runs
    from test_combat_acid_dummy_validation import csv
    p,s=inputs(damage_filter={'skill_id':10510501})
    plan=prepare_acid_dummy_plan(protocol=p,scenario=s)
    path=tmp_path/'plan.json'; path.write_text(json.dumps(dict(protocol=p,scenario=s)),encoding='utf-8')
    main(['combat-acid-dummy-plan',str(path)])
    from_cli=json.loads(capsys.readouterr().out)
    assert from_cli==plan
    path.write_text(json.dumps(dict(protocol=p,scenario=s,plan_token=plan['plan_token'])),encoding='utf-8')
    observations=tmp_path/'runs.csv'; observations.write_bytes(csv('1,true,true,1,130,true'))
    main(['combat-acid-dummy-compare',str(path),'--runs-csv',str(observations)])
    assert model(json.loads(capsys.readouterr().out))['observed_minus_predicted']=='0'
    p['damage_filter']={'skill_id':10520402}
    with pytest.raises(ValueError,match='토큰'):
        compare_acid_dummy_runs(protocol=p,scenario=s,plan_token=plan['plan_token'],raw_csv=observations.read_bytes())
