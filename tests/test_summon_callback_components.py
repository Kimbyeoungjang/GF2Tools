from copy import deepcopy
from fractions import Fraction as F

import pytest

from gfl2tool.services.doll_combat.callback_components import (
    reviewed_single_callback_reference, observed_single_callback_component,
)
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_observed_summon_callbacks import REV, LOTTA, replay, turn
from test_observed_damage_callbacks import CTX, independent
from test_team_sequence import regular, event
from test_team_search import action, config, hit
from test_team_resources import init
from test_team_survival import m, start
from test_batch_search import round_plan, tololo_config

# Independent expected rank-bound skill/buff references transcribed from the
# grade/skill/buff source records. Never derive expected values from the module.
CASES = []
for rank in range(7):
    CASES.extend([
        (1008,rank,100808011,100801011,800),
        (1009,rank,100908016,100908012,800),
        (1024,rank,102404011,102404012,800),
        (1028,rank,102808011,102808011,800),
        (1035,rank,100508014 if rank==0 else 100508024,100501011 if rank==0 else 100501013,450),
        (1036,rank,103608012 if rank<2 else 103608022 if rank<4 else 103608032,
         103608011 if rank<2 else 103608021 if rank<4 else 103608031,800),
        (1023,rank,10230401 if rank<5 else 10230403,102304011 if rank<5 else 102304031,800),
        (1033,rank,10330801 if rank<4 else 10330802 if rank<6 else 10330803,103308011 if rank<4 else 103308021 if rank<6 else 103308033,800),
        (1039,rank,103908015 if rank<2 else 103908025 if rank<5 else 103908035,103908011 if rank<5 else 103908031,800),
        (1050,rank,105008012 if rank==0 else 105008022 if rank<5 else 105008036,105008012 if rank==0 else 105008022 if rank<5 else 105008032,800),
    ])


def observed(n=3, **kw):
    return event(n,'doll_callback_observed',unit_id=1,trigger_hit=2,target_id=9,
                 buff_id=100808011,skill_id=100801011,effective_attack='1000.125',activation_observed=True) | kw


@pytest.mark.parametrize('did,rank,buff,skill,raw', CASES)
@pytest.mark.parametrize('attack_value',['0','1000.125','1234.56789'])
def test_callback_rank_component(did,rank,buff,skill,raw,attack_value):
    reference = reviewed_single_callback_reference(revision=REV,doll_id=did,rank=rank)
    assert (reference['buff_id'],reference['skill_id'],reference['raw_pow'])==(buff,skill,raw)
    assert not reference['runtime_activation_confirmed']
    assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['observed_single_callback_reference']==reference
    component = observed_single_callback_component(revision=REV,doll_id=did,rank=rank,buff_id=buff,
                        skill_id=skill,effective_attack=attack_value,activation_observed=True,
                        **({"damage_context": CTX} if F(attack_value)>0 else {}))
    assert F(component['nominal_attack_component'])==F(attack_value)*raw/1000
    assert component['activation_observed'] and not component['runtime_activation_confirmed']
    if F(attack_value)>0:
        assert tuple(F(component['modeled_damage'][k]) for k in ('normal_hit','critical_hit','expected_damage'))==independent(attack_value,raw,CTX)
    else:
        assert 'modeled_damage' not in component


@pytest.mark.parametrize('did,rank,buff,skill,raw', CASES)
def test_callback_replay_not_ranked(did,rank,buff,skill,raw):
    ms=[dict(unit_id=1,doll_id=did,rank=rank),LOTTA]
    es=[turn(),regular(2,u=2),observed(buff_id=buff,skill_id=skill,damage_context=CTX)]
    original=deepcopy(es)
    out=replay(es,ms)
    row=out['observed_callback_attacks'][0]
    assert row['trigger_hit']==2 and row['unit_id']==1
    assert F(out['callback_nominal_attack_total'])==F('1000.125')*raw/1000
    assert F(out['observed_attack_damage_summary']['modeled_expected_subtotal'])==independent('1000.125',raw,CTX)[2]
    assert out['expected_total']==replay(es[:2],ms)['expected_total']
    assert es==original


@pytest.mark.parametrize('change',[{'activation_observed':False},{'activation_observed':1},
    {'unit_id':2},{'target_id':8},{'target_id':2},{'trigger_hit':1},{'skill_id':10080101},
    {'buff_id':100908016},{'effective_attack':-1},{'effective_attack':'NaN'},{'damage_context':None},
    {'effective_attack':0,'damage_context':CTX},
    {'damage_context':CTX|{'skill_multiplier':1}}])
def test_callback_invalid_observation(change):
    with pytest.raises(ValueError):
        replay([turn(),regular(2,u=2),observed(**change)],[m(1,1008),LOTTA])


@pytest.mark.parametrize('es',[
    [turn(),regular(2,u=2,attack_type='area'),observed()],
    [turn(),regular(2,u=2),observed(),observed(4)],
    [turn(),regular(2,u=2),turn(3,2),observed(4)],
    [turn(),regular(2,u=1,sid=10080101),observed()],
    [turn(),event(2,'ally_state_start',unit_id=1,max_hp=100,hp=100,shield=0),
     event(3,'ally_damage_observed',unit_id=1,hp_lost=100,shield_consumed=0),regular(4,u=2),observed(5,trigger_hit=4)],
])
def test_bad_cause(es):
    with pytest.raises(ValueError):
        replay(es,[m(1,1008),LOTTA])


@pytest.mark.parametrize('did,rank,buff,skill',[(1036,0,103608032,103608031),(1036,6,103608012,103608011),
    (1035,0,100508024,100501013),(1035,1,100508014,100501011),(1022,0,102207011,102207012),
    (1027,0,102708013,102701011),(1021,0,102108014,102108011)])
def test_no_historical_or_unreviewed_reference(did,rank,buff,skill):
    with pytest.raises(ValueError):
        observed_single_callback_component(revision=REV,doll_id=did,rank=rank,buff_id=buff,skill_id=skill,
                                         effective_attack=1000,activation_observed=True)


def search_config(with_callback):
    a=action('lotta',1,0,0,[hit(1,10410101,target=99)])
    a['candidate']['skill_id']=10410101
    b=action('nemesis',2,0,0,[hit(2,10080101,target=99)])
    b['candidate']['skill_id']=10080101
    if with_callback:
        obs=observed(unit_id=2,target_id=99,damage_context=CTX)
        a['events'].append({k:v for k,v in obs.items() if k not in ('occurrence','trigger_hit')}|dict(trigger_hit_index=0))
    args=config([a,b])
    args.update(members=[m(1,1041),m(2,1008)],events=[init(1,1,[(10410101,0)]),init(2,2,[(10080101,0)]),start(3)])
    return args


@pytest.mark.parametrize('multi',[False,True])
def test_callback_search_same_scores(multi):
    def run(with_callback):
        args=search_config(with_callback)
        if multi:
            actions=args.pop('actions')
            args.pop('action_count')
            args['rounds']=[round_plan(actions,2),round_plan(actions,2)]
            return search_team_rounds(**args)
        return search_team_orders(**args)
    actual,baseline=run(True),run(False)
    assert actual['ranked_orders']==baseline['ranked_orders']==(4 if multi else 2)
    assert [r['modeled_delta'] for r in actual['branches']]==[r['modeled_delta'] for r in baseline['branches']]
    leaves=[r for r in actual['branches'] if len(r['path'])==(4 if multi else 2)]
    assert len(leaves)==(4 if multi else 2)
    for row in leaves:
        s=row['snapshot']['observed_attack_damage_summary']
        assert s['modeled_count']==(2 if multi else 1)
        assert F(s['modeled_expected_subtotal'])==independent('1000.125',800,CTX)[2]*(2 if multi else 1)
        assert not s['ranking_included']


@pytest.mark.parametrize('points',[0,6])
def test_tololo_followup(points):
    args=tololo_config(2,points)
    args['members'].append(m(2,1035,1))
    for a in args['rounds'][0]['actions'][0]['tololo_attacks']:
        obs=observed(unit_id=2,buff_id=100508024,skill_id=100501013,target_id=a['hit']['target_id'],damage_context=CTX)
        a['followups']=[{k:v for k,v in obs.items() if k not in ('occurrence','trigger_hit')}]
    result=search_team_rounds(**args)
    assert result['ranked_orders']==1
    snap=result['branches'][-1]['snapshot']['observed_attack_damage_summary']
    assert snap['modeled_count']==(1 if points==0 else 2)
    assert F(snap['modeled_expected_subtotal'])==independent('1000.125',450,CTX)[2]*snap['modeled_count']
    assert not snap['ranking_included']
