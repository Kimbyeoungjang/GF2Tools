"""Night-cast nominal life cycle, healing and research integration."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_schedule_mechty import compile_mechty_schedule
from gfl2tool.services.doll_combat.acid_schedule_state import replay_schedule_state
from test_combat_acid_schedule_nominal import cast, rules, unit
from test_combat_acid_resolved_schedule import expanded_fact, fill
from test_combat_acid_schedule_state import schedule
from test_combat_acid_joint_schedule import action, plan
from test_owned_weapons import inventory


def vital(did=1051,hp=100,max_hp=1001,stability=0):
    return dict(doll_id=did,hp=hp,max_hp=max_hp,stability=stability,stability_cap=8)


def night(turn=1,index=1,rec=1051,bid=105107,heal=None):
    return dict(turn=turn,action_index=index,recipients=[dict(doll_id=rec,parent_buff_id=bid)],ally_heal_target=heal)


def trigger(turn,index,eligible=True):
    return dict(turn=turn,action_index=index,eligible=eligible)


def config(vid='current',**kw):
    return dict(dict(variant_id=vid,initial_vitals=[vital()],night_casts=[night()],activations=[trigger(1,2),trigger(2,1)]),**kw)


def scenario(rank=0,bid=105107,rec=1051,second_night=False):
    sid=10510701 if rank<3 else 10510702
    roster={1051:dict(rank=rank),1052:dict(rank=0)}
    casts=[cast(1051,sid,1,utility=True),cast(1051,10510501,2,kind='extra'),cast(1052,10520101,3),cast(1051,10510501,1,turn=2),cast(1051,10510501,1,turn=3)]
    if second_night:
        casts[3:4]=[cast(1051,sid,1,turn=2,utility=True),cast(1051,10510501,2,turn=2,kind='extra')]
    facts=[expanded_fact(a['action_index'],turn=a['turn']) for a in casts if not a['utility']]
    targets={(a['turn'],a['action_index']):[1] for a in casts if not a['utility']}
    m=dict(variant_id='current',units=[unit(1051,[sid,10510501]),unit(1052,[10520101])],effects=[],nominal=rules(mechty_dream_remaining=3,facts=facts))
    replay=replay_schedule_state([m],['current'],roster,casts,3,targets=targets,resolve_hits=True)['variants'][0]
    mapping=[dict(case_id=i,variant_id='current',turn=a['turn'],action_index=a['action_index'],doll_id=a['doll_id'],skill_id=a['skill_id'],target_id=1) for i,a in enumerate([a for a in casts if not a['utility']],1)]
    acts=([trigger(1,2),trigger(2,2 if second_night else 1)]+([trigger(3,1)] if bid==10510712 or second_night else [])) if rec==1051 else [trigger(1,3)]
    n=[night(rec=rec,bid=bid,heal=1052 if rank>=3 else None)]
    if second_night: n.append(night(2,rec=rec,bid=bid,heal=1052 if rank>=3 else None))
    cfg=config(initial_vitals=[vital(),vital(1052,900)],night_casts=n,activations=acts)
    return dict(variants=[cfg]),{'current':replay},{'current':roster},mapping


@pytest.mark.parametrize('rank',range(7))
def test_rank_recovery_and_expiration(rank):
    p=compile_mechty_schedule(*scenario(rank))
    terms=p['cases'][0]['terms']
    assert [t['raw_permille'] for t in terms]==[300,100 if rank<3 else 200]
    assert p['cases'][1]['terms']==[] and p['cases'][-1]['terms']==[]
    v=p['variants'][0]; assert v['final_sweet_sleep_stacks']==0
    assert v['heals'][0]['exact_nominal_hp']==('0' if rank<3 else '3003/10')
    assert v['heals'][0]['stability_after']==6
    if rank>=3:
        assert v['heals'][1]['exact_nominal_hp']=='3003/20'
        assert v['heals'][1]['exact_capped_hp']=='101'
        assert v['heals'][1]['exact_overflow_hp']=='983/20'


def test_three_turn_parent_and_self_stack_expiry():
    p=compile_mechty_schedule(*scenario(bid=10510712))
    assert [t['raw_permille'] for t in p['cases'][-1]['terms']]==[300]


def test_ally_parent_is_not_self():
    p=compile_mechty_schedule(*scenario(rec=1052))
    assert [t['raw_permille'] for t in p['cases'][0]['terms']]==[100]
    assert [t['raw_permille'] for t in p['cases'][1]['terms']]==[300]


def test_stacks_cap_refresh_and_healing_continuity():
    p=compile_mechty_schedule(*scenario(rank=3,second_night=True))
    assert [t['raw_permille'] for t in p['cases'][2]['terms']]==[300,300]
    assert p['variants'][0]['heals'][2]['exact_hp_before']=='4003/10'
    assert p['variants'][0]['heals'][2]['stability_after']==8


@pytest.mark.parametrize('change',[lambda c:c['activations'].pop(),lambda c:c['activations'][0].update(eligible=1),lambda c:c['night_casts'].clear(),lambda c:c['night_casts'][0]['recipients'].append(c['night_casts'][0]['recipients'][0]),lambda c:c['initial_vitals'][0].update(hp=0),lambda c:c['night_casts'][0].update(ally_heal_target=1052),lambda c:c['activations'].append(trigger(1,3))])
def test_invalid_plan(change):
    args=scenario(); change(args[0]['variants'][0])
    with pytest.raises(ValueError): compile_mechty_schedule(*args)


def test_support_trigger_unresolved():
    args=scenario(rec=1052)
    args[3].append(dict(case_id=5,variant_id='current',turn=1,action_index=2,doll_id=1052,skill_id=102108011,target_id=1,support_index=1))
    p=compile_mechty_schedule(*args)
    assert p['unresolved_case_ids']==[5]


def integrated():
    b,_=inventory(); s=schedule(); s['resolve_nominal_hits']=True
    s['rounds']=[[action(skill_position=4,target_ids=[]),action(kind='extra')],[action()]]
    for m in s['state_models']:
        m['units']=[unit(1051,[10510701,10510501])]
        m['nominal']=rules(mechty_dream_remaining=3,facts=[expanded_fact(2),expanded_fact(1,turn=2)])
    s['mechty_buff_plan']=dict(variants=[config(m['variant_id']) for m in s['state_models']])
    return b,s


def test_joint_research_merge_and_token():
    from test_combat_acid_schedule_buffs import config as attack_config
    b,s=integrated()
    s['attack_buff_plan']=dict(variants=[attack_config(m['variant_id']) for m in s['state_models']])
    report=plan(b,s)['joint_schedule']; cases=fill(s,report)
    r=plan(b,s,cases)
    assert r['joint_evaluation']['status']=='evaluated_research_models'
    assert [t['raw_permille'] for t in r['research']['cases'][0]['account_provenance']['nominal_attack_buff_terms']]==[300,100]
    cases[0]['other_damage_terms']=[dict(buff_id=1051072,scalar='hit_damage',raw_permille=300)]
    with pytest.raises(ValueError,match='중복'): plan(b,s,cases)
    cases[0]['other_damage_terms']=[]
    s['mechty_buff_plan']['variants'][0]['activations'][0]['eligible']=False
    with pytest.raises(ValueError,match='토큰'): plan(b,s,cases)


def test_mechty_only_preserves_nonmanaged_effect():
    b,s=integrated(); cases=fill(s,plan(b,s)['joint_schedule'])
    cases[0]['other_damage_terms']=[dict(buff_id=10520801,scalar='element_add_poison',raw_permille=50)]
    assert plan(b,s,cases)['planned_count']==4
