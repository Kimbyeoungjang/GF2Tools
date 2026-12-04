"""Special basis integration never promotes a nominal basis to actual damage."""
from copy import deepcopy
from fractions import Fraction

import pytest

from test_combat_acid_resolved_schedule import klukai_inventory, klukai_plan, klukai_schedule, fill


def event(n, kind, **fields):
    return dict(turn=1,after_action=1,receipt=dict(event=kind,occurrence=n,isolated_observed=True,**fields))


def setup():
    b=klukai_inventory()
    s=klukai_schedule()
    initial=klukai_plan(b,s)['joint_schedule']
    variants=[v['variant_id'] for v in initial['state_replay']['variants']]
    events=[event(1,'acid_grant',target_id=1,source_id=1,trigger='own_active_damage',stacks_before=0,stacks_after=1),
            event(2,'acid_tick',target_id=1,action_id=1,attack=1000,stacks_observed=1,raw_operands=None,observed_basis=None),
            event(3,'toxic_grant',target_id=1,source_id=1,buff_id=340701),
            event(4,'toxic_burst',target_id=1,source_id=1,trigger='death',skill_id=None,attack=1000,
                  candidates=[dict(target_id=1,distance=0),dict(target_id=2,distance=1)],
                  hits=[dict(target_id=2,observed_basis=None)])]
    s['special_plan']=dict(declared_complete=True,variants=[dict(variant_id=v,events=deepcopy(events)) for v in variants])
    return b,s


def test_integrated_special_totals():
    b,s=setup()
    p=klukai_plan(b,s)['joint_schedule']
    assert p['special_damage']['all_bases_available']
    cases=fill(s,p)
    r=klukai_plan(b,s,cases)
    assert r['joint_evaluation']['status']=='blocked_special_damage_formula'
    assert not r['joint_evaluation']['unanimous_best_variant_ids']
    assert r['direct_only_joint_evaluation']['status']=='evaluated_research_models'
    special=r['joint_schedule']['special_damage']
    assert not special['damage_scoring']
    assert len(special['combined_nominal_round_totals'])==2
    for mixed,direct in zip(special['combined_nominal_round_totals'],r['joint_schedule']['round_totals'],strict=True):
        assert mixed['exact_special_basis']=='720'
        assert all(Fraction(n)-Fraction(direct['exact_expected_totals'][m])==720 for m,n in mixed['exact_mixed_research_totals'].items())


@pytest.mark.parametrize('mode',['missing_hit','unresolved','incomplete','unmatched'])
def test_incomplete_special_no_mixed_total(mode):
    b,s=setup()
    config=s['special_plan']
    if mode=='incomplete':
        config['declared_complete']=False
    elif mode=='unmatched':
        config['variants'][1]['events'].pop()
    else:
        for v in config['variants']:
            if mode=='missing_hit':
                v['events'][-1]['receipt']['hits'].pop()
            else:
                v['events'].append(event(5,'tusk',target_id=2,attack=None))
    p=klukai_plan(b,s)['joint_schedule']
    r=klukai_plan(b,s,fill(s,p))
    assert not r['joint_schedule']['special_damage']['all_bases_available']
    assert not r['joint_schedule']['special_damage']['combined_nominal_round_totals']
    assert not r['joint_evaluation']['variants']


@pytest.mark.parametrize('field,value',[('stacks_observed',2),('observed_basis',120),('raw_operands',[1,2,3,4]),('attack',0)])
def test_invalid_tick(field,value):
    b,s=setup()
    s['special_plan']['variants'][0]['events'][1]['receipt'][field]=value
    with pytest.raises(ValueError):
        klukai_plan(b,s)


def test_token_binds_special_attack():
    b,s=setup()
    cases=fill(s,klukai_plan(b,s)['joint_schedule'])
    s['special_plan']['variants'][0]['events'][1]['receipt']['attack']=1001
    with pytest.raises(ValueError,match='토큰'):
        klukai_plan(b,s,cases)


def test_invalid_anchor():
    b,s=setup()
    s['special_plan']['variants'][0]['events'][0]['after_action']=12
    with pytest.raises(ValueError,match='시간축'):
        klukai_plan(b,s)


def test_dead_center_not_a_damage_target():
    b,s=setup()
    s['special_plan']['variants'][0]['events'][-1]['receipt']['hits'].append(dict(target_id=1,observed_basis=None))
    with pytest.raises(ValueError,match='사망 중심'):
        klukai_plan(b,s)


def test_wrong_grant_anchor():
    b,s=setup()
    s['special_plan']['variants'][0]['events'][0]['receipt']['target_id']=99
    with pytest.raises(ValueError,match='선행 공격'):
        klukai_plan(b,s)


@pytest.mark.parametrize('rank,dream,include,valid',[(4,1,True,True),(6,1,True,True),(3,1,True,False),(4,0,True,False),(4,1,False,False)])
def test_fixed_damage_gate(rank,dream,include,valid):
    from gfl2tool.services.doll_combat.acid_schedule_special import compile_special_schedule
    a=dict(turn=1,action_index=1,doll_id=1051,resolved_skill_id=10510502,nominal_state=dict(mechty_dream_remaining=dream))
    replay=dict(actions=[a],round_boundaries=[dict(turn=1)],status='legal_under_supplied_rules')
    members=dict(current={1051:dict(rank=rank)})
    mapping=[dict(variant_id='current',turn=1,action_index=1,target_id=1,hit_source='declared_cast',cast_executed_under_rules=True)]
    events=[event(1,'mechty_fixed',target_id=1,attack='1001')] if include else []
    config=dict(declared_complete=True,variants=[dict(variant_id='current',events=events)])
    if include and not valid:
        with pytest.raises(ValueError,match='고정 피해'):
            compile_special_schedule(config,dict(current=replay),members,mapping,1)
        return
    r=compile_special_schedule(config,dict(current=replay),members,mapping,1)
    assert r['all_bases_available']==valid
    if valid:
        assert r['variants'][0]['exact_known_basis_totals']=={'1':'1001/2'}
    else:
        assert r['variants'][0]['missing_fixed_targets']==[(1,1,1)]
