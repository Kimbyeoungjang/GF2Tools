"""Nominal attack-local buff compiler and joint research integration."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.acid_schedule_buffs import compile_schedule_buffs
from test_combat_acid_resolved_schedule import support_inventory,support_schedule,support_plan,fill,expanded_fact
from test_combat_acid_schedule_nominal import rules,unit,cast
from gfl2tool.services.doll_combat.acid_schedule_state import replay_schedule_state


def config(vid='current',zeal=None,**kwargs):
    return dict(dict(variant_id=vid,initial_zeal=zeal,boss_hits=[],support_movement=[],acid_debuff_counts=[]),**kwargs)


def support_config(s,leap=False):
    s['attack_buff_plan']=dict(variants=[config(v['variant_id'],support_movement=[dict(turn=1,support_index=n,remaining_movement=n) for n in (1,2) if leap or n<3]+([] if leap else [dict(turn=1,support_index=3,remaining_movement=3)]),
        acid_debuff_counts=[dict(case_id=c,debuff_count=i) for c,i in zip((6,7,8) if v['variant_id']=='current' else (14,15,16),(0,2,7))] if leap else []) for v in s['state_models']])


@pytest.mark.parametrize('rank',range(7))
def test_normal_support_auto_terms(rank):
    b=support_inventory(rank)
    s=support_schedule(False)
    for m in s['state_models']:
        m['nominal']['facts'][0]['support_hit_targets']=[[1],[2],[3]]
    support_config(s)
    p=support_plan(b,s)['joint_schedule']
    assert not p['attack_buffs']['unresolved_case_ids']
    c=fill(s,p)
    result=support_plan(b,s,c)
    assert result['joint_evaluation']['status']=='evaluated_research_models'
    cases=result['research']['cases']
    supports=[r for r in cases if r['account_provenance']['doll_id']==1021]
    bid=102108013 if rank<5 else 102108023 if rank<6 else 102108033
    assert [r['account_provenance']['nominal_attack_buff_terms'] for r in supports]==[[dict(buff_id=bid,scalar='hit_damage',raw_permille=n*100)] for n in (1,2,3)*2]
    old=deepcopy(s); old.pop('attack_buff_plan'); old.pop('input_schedule_token')
    baseline=support_plan(b,old,fill(old,support_plan(b,old)['joint_schedule']))
    assert float(supports[0]['models']['additive_floor']['exact_normal_hit']) > float(baseline['research']['cases'][3]['models']['additive_floor']['exact_normal_hit'])


def test_enhanced_support_unknown_and_per_target_terms():
    b=support_inventory(); s=support_schedule(); support_config(s,True)
    p=support_plan(b,s)['joint_schedule']
    assert p['attack_buffs']['unresolved_case_ids']==[6,7,8,14,15,16]
    assert [r['terms'] for r in p['attack_buffs']['cases'][5:8]]==[[],[dict(buff_id=102109082,scalar='hit_damage',raw_permille=100)],[dict(buff_id=102109082,scalar='hit_damage',raw_permille=250)]]
    r=support_plan(b,s,fill(s,p))
    assert r['joint_evaluation']['status']=='blocked_unresolved_attack_buffs'
    assert not r['joint_evaluation']['variants'] and not r['joint_schedule']['round_totals']
    assert r['planned_count']==10


def test_duplicate_and_stale_token():
    b=support_inventory(); s=support_schedule(False)
    for m in s['state_models']:
        m['nominal']['facts'][0]['support_hit_targets']=[[1],[2],[3]]
    support_config(s)
    p=support_plan(b,s)['joint_schedule']; cases=fill(s,p)
    cases[0]['other_damage_terms']=[dict(buff_id=102108013,scalar='hit_damage',raw_permille=100)]
    with pytest.raises(ValueError,match='중복'):
        support_plan(b,s,cases)
    cases[0]['other_damage_terms']=[]
    s['attack_buff_plan']['variants'][0]['support_movement'][0]['remaining_movement']=0
    with pytest.raises(ValueError,match='토큰'):
        support_plan(b,s,cases)


@pytest.mark.parametrize('mutate',[lambda c:c['support_movement'].pop(),lambda c:c['support_movement'][0].update(remaining_movement=True),lambda c:c['support_movement'][0].update(support_index=3),lambda c:c.update(initial_zeal=0),lambda c:c.update(boss_hits=[dict(turn=1,action_index=1,boss_hit=False)])])
def test_invalid_support_facts(mutate):
    b=support_inventory(); s=support_schedule(False)
    for m in s['state_models']:
        m['nominal']['facts'][0]['support_hit_targets']=[[1],[2],[3]]
    support_config(s); mutate(s['attack_buff_plan']['variants'][0])
    with pytest.raises(ValueError):
        support_plan(b,s)


def klukai(rank,zeal,keys=(),boss=False,targets=(1,2),positive=True):
    sid=10520401 if rank<3 else 10520402 if rank<6 else 10520403
    a=[cast(1051,10510501,1),cast(1052,sid,2),cast(1052,10520101,1,turn=2)]
    roster={1052:dict(rank=rank,loadout=dict(other_key_ids=list(keys))),1051:dict(rank=0)}
    m=dict(variant_id='current',units=[unit(1052,[sid,10520101]),unit(1051,[10510501])],effects=[],nominal=rules(klukai_counter=0,facts=[expanded_fact(1,(1,) if positive else ()),expanded_fact(2,tuple(dict.fromkeys(targets)) if positive else ()),expanded_fact(1,turn=2)]))
    target_map={(1,1):[1],(1,2):list(targets),(2,1):[1]}
    replay=replay_schedule_state([m],['current'],roster,a,2,targets=target_map,resolve_hits=True)['variants'][0]
    mapping=[]
    for row in replay['actions']:
        k=row['turn'],row['action_index']
        for t in target_map[k]:
            mapping.append(dict(case_id=len(mapping)+1,variant_id='current',turn=k[0],action_index=k[1],doll_id=row['doll_id'],skill_id=row['resolved_skill_id'],target_id=t))
    p=dict(variants=[config(zeal=zeal,boss_hits=[dict(turn=1,action_index=2,boss_hit=boss)] if rank>=3 else [])])
    return compile_schedule_buffs(p,{'current':replay},{'current':roster},mapping,[m])


@pytest.mark.parametrize('rank',range(7))
def test_zeal_is_once_per_cast_and_physical_excluded(rank):
    p=klukai(rank,3,keys=(205205,205202))
    terms=p['cases'][1]['terms']
    assert terms==p['cases'][2]['terms']
    assert terms[0]==dict(buff_id=10520801 if rank<2 else 10520802,scalar='element_add_poison',raw_permille=150 if rank<2 else 200)
    assert terms[1]['raw_permille']==(400 if rank==6 else 200)
    assert len(terms)==(2 if rank<3 else 3)
    assert p['cases'][-1]['terms']==[]
    assert p['variants'][0]['final_zeal']==5


def test_boss_single_target_bonus_and_cap():
    p=klukai(6,12,keys=(205205,205202),boss=True,targets=(1,))
    assert [t['raw_permille'] for t in p['cases'][1]['terms']]==[600,400,500,300]
    assert p['variants'][0]['final_zeal']==12


def test_no_positive_damage_does_not_gain_rank2():
    p=klukai(2,3,positive=False)
    assert p['variants'][0]['final_zeal']==3


def test_duplicate_target_is_unresolved():
    p=klukai(6,3,targets=(1,1))
    assert p['unresolved_case_ids']==[2,3]
