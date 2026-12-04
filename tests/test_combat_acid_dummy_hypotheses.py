"""Same-input hypothesis contrasts and exact distribution equivalence."""
from copy import deepcopy
from fractions import Fraction
import json
import pytest

from gfl2tool.services.doll_combat.acid_dummy_hypotheses import (
    prepare_acid_hypothesis_plan, compare_acid_hypothesis_runs, _diagnostics)
from test_combat_acid_dummy_validation import inputs, csv


def variants(*modes):
    return [dict(label=f'case{i}',research_modes=m) for i,m in enumerate(modes,1)]


def death_inputs():
    from test_combat_acid_action_matrix_toxic import combined, chain
    from test_combat_acid_action_matrix_death_dynamic import dynamic
    from test_combat_acid_action_matrix_dynamic import config, condition
    from test_combat_acid_action_matrix_retarget import share
    from test_combat_acid_action_matrix_leap_resource import B
    from test_combat_acid_action_matrix_stability import _hit
    from test_combat_acid_vitals import state
    p,_=inputs(damage_filter={})
    policy=combined(acid=((1,2,2),(2,5,2)),initial=((1,2),),rank=2)
    policy['klukai_resource']['initial_counter']=2
    f=dynamic()
    for row in f['rows']:
        for phase in ('unbroken','broken'):
            row[phase].update(final_attack=1000,target_defense=1000)
    ch=dict(chain(active=(1,),damages=()),formula=f)
    s=dict(config=config([condition(1,attack=100)],critical_branching=share(),skill_policy=policy,
                          assume_no_death_effects=False,death_chain=ch),
           states={1:state(10,30),2:state(1000,30),3:state(1000,30)},alternatives=[dict(pair_id=1)],
           timelines={1:[_hit(B,cid=1,action=2,tid=1)]},checkpoint=(1,1),
           future_actions={1:[dict(turn=1,action_index=2,doll_id=B//10000,skill_id=B,kind='primary')]},
           compare_intermediate=False,chain_rank=2)
    return p,s


def test_default_formula_groups_and_exact_errors():
    p,s=inputs(); v=variants({}); saved=deepcopy((p,s,v))
    plan=prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=v)
    assert sum(len(g['candidate_ids']) for g in plan['distribution_groups'])==len(plan['candidates'])
    assert any(c['same_distribution'] for c in plan['one_axis_contrasts'])
    r=compare_acid_hypothesis_runs(protocol=p,scenario=s,variants=v,plan_token=plan['plan_token'],raw_csv=csv('1,true,true,1,230,true','2,true,true,1,280,true'))
    assert r['observed']['mean']=='255'
    assert all(Fraction(c['absolute_mean_error'])==abs(Fraction(c['expected'])-255) for c in r['candidates'])
    assert (p,s,v)==saved and not r['rule_identified']


def test_death_snapshot_mode_contrast_and_source():
    p,s=death_inputs(); v=variants({'death_snapshot':'boundary'},{'death_snapshot':'direct'})
    saved=deepcopy((p,s,v))
    result=prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=v)
    edges=[c for c in result['one_axis_contrasts'] if c['changed_axis']=='death_snapshot']
    assert edges and any(Fraction(c['expected_delta'])!=0 for c in edges)
    for edge in edges:
        assert sum(Fraction(d['expected_delta']) for d in edge['whole_battle_source_deltas'])==Fraction(edge['expected_delta'])
    assert any(d['source']=='toxic_death_burst' for edge in edges for d in edge['whole_battle_source_deltas'])
    assert (p,s,v)==saved


def test_equal_mean_distinct_distribution():
    def row(name,outcomes):
        return dict(model=name,break_timing='immediate_zero',complete=True,complete_probability='1',expected='100',outcomes=outcomes)
    a=row('a',[dict(damage=100,probability='1')]); b=row('b',[dict(damage=90,probability='1/2'),dict(damage=110,probability='1/2')])
    c=row('c',[dict(damage=90,probability='1/2'),dict(damage=110,probability='1/2')])
    result=_diagnostics([dict(label='case',research_modes={},plan=dict(pairs=[dict(models=[a,b,c])]))])
    assert [g['candidate_ids'] for g in result['distribution_groups']]==[[1],[2,3]]
    e=result['one_axis_contrasts'][0]
    assert e['same_mean'] and not e['same_distribution'] and e['total_variation']=='1'


@pytest.mark.parametrize('bad',[[],[{}],variants({},{}),variants({}, {'death_snapshot':'direct'}),variants({'bogus':'x'}),variants({'death_snapshot':True}),[dict(label='x',research_modes={'death_snapshot':'direct'},extra=1)]])
def test_bad_variants(bad):
    p,s=inputs()
    with pytest.raises(ValueError): prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=bad)


def test_common_scenario_constraints():
    p,s=inputs(); s['config']['research_modes']={'death_snapshot':'direct'}
    with pytest.raises(ValueError,match='분리'): prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=variants({}))
    del s['config']['research_modes']; s['alternatives'].append(dict(pair_id=2))
    with pytest.raises(ValueError,match='단일'): prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=variants({}))


def test_token_and_scope_exclusions():
    p,s=inputs(damage_filter={'skill_id':99999999}); v=variants({})
    plan=prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=v)
    assert not plan['distribution_groups'] and all(e['reason']=='missing_receipt_scope' for e in plan['excluded_candidates'])
    p['setup_label']='different'
    with pytest.raises(ValueError,match='토큰'):
        compare_acid_hypothesis_runs(protocol=p,scenario=s,variants=v,plan_token=plan['plan_token'],raw_csv=csv('1,true,true,1,0,true'))


def test_incomplete_and_auto_not_ranked():
    p,s=inputs(mode='auto'); v=variants({}); s['config']['conditions'].pop()
    plan=prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=v)
    r=compare_acid_hypothesis_runs(protocol=p,scenario=s,variants=v,plan_token=plan['plan_token'],raw_csv=csv('1,true,true,1,100,true'))
    assert not r['distribution_groups'] and not r['one_axis_contrasts']
    assert all(e['reason']=='incomplete_model' for e in r['excluded_candidates'])
    assert 'automatic_policy_not_confirmed' in r['coverage_flags']


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    p,s=inputs(); data=dict(protocol=p,scenario=s,variants=variants({}))
    f=tmp_path/'suite.json'; f.write_text(json.dumps(data),encoding='utf8')
    main(['combat-acid-hypothesis-plan',str(f)])
    plan=json.loads(capsys.readouterr().out); data['plan_token']=plan['plan_token']; f.write_text(json.dumps(data),encoding='utf8')
    obs=tmp_path/'runs.csv'; obs.write_bytes(csv('1,true,true,1,230,true'))
    main(['combat-acid-hypothesis-compare',str(f),'--runs-csv',str(obs)])
    r=json.loads(capsys.readouterr().out)
    assert r['observed']['mean']=='230' and not r['optimizer_changed']


def test_two_variants_share_observations_without_certification():
    p,s=death_inputs(); v=variants({'death_snapshot':'boundary'},{'death_snapshot':'direct'})
    plan=prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=v)
    r=compare_acid_hypothesis_runs(protocol=p,scenario=s,variants=v,plan_token=plan['plan_token'],raw_csv=csv('1,true,true,1,440,true','2,true,true,1,440,true'))
    assert len(r['distribution_groups'])==2 and len(r['candidates'])==36
    for c in r['candidates']:
        if c['variant']=='case1':
            assert c['expected']=='438' and c['absolute_mean_error']=='2' and c['outside_conditional_support_run_ids']==[1,2]
        else:
            assert c['expected']=='440' and c['absolute_mean_error']=='0' and c['outside_conditional_support_run_ids']==[]
    assert r['observed']['count']==2 and not r['rule_identified']


def test_auto_complete_no_support_certification():
    p,s=inputs(mode='auto'); v=variants({})
    plan=prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=v)
    r=compare_acid_hypothesis_runs(protocol=p,scenario=s,variants=v,plan_token=plan['plan_token'],raw_csv=csv('1,true,true,1,999,true'))
    assert all(c['outside_conditional_support_run_ids'] is None and c['checked_count']==0 for c in r['candidates'])
    assert 'automatic_policy_not_confirmed' in r['coverage_flags']


def test_scoped_contrast_distinguishes_whole_battle_source():
    p,s=death_inputs(); p['damage_filter']={'source':'declared_cast'}
    v=variants({'death_snapshot':'boundary'},{'death_snapshot':'direct'})
    r=prepare_acid_hypothesis_plan(protocol=p,scenario=s,variants=v)
    edges=[c for c in r['one_axis_contrasts'] if c['changed_axis']=='death_snapshot']
    assert all(c['same_distribution'] and c['expected_delta']=='0' for c in edges)
    assert any(c['whole_battle_source_deltas']==[dict(source='toxic_death_burst',expected_delta='2')] for c in edges)
