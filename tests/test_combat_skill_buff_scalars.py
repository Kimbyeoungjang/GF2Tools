"""Rank-bound conditional display projection, with independent arithmetic checks."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.active_buffs import _snapshot
from gfl2tool.services.doll_combat.buff_damage import _project
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.skill_sources import direct_skill_category
from gfl2tool.services.doll_combat.observed_attack_damage import project_callback_damage
from test_combat_reference_scalars import path, direct
from test_combat_buff_chains import events
from test_combat_buff_chain_bridges import run
from test_team_survival import m, REV, hit


@pytest.mark.parametrize('did,rank,bid',[(1051,r,1051090811 if r==0 else 1051090821 if r<5 else 1051090861) for r in range(7)])
@pytest.mark.parametrize('sid,category',[(10220101,3),(10220501,4),(10220701,5)])
def test_mechty_direct_rank_projection(did,rank,bid,sid,category):
    rows=path(did,rank,bid)
    ms=[m(1,did,rank),m(2,1022)]
    attack=hit(4)['hit']|dict(selection=dict(rank=0,skill_id=sid),after_occurrence=3,target_base_defense=500)
    original=deepcopy((rows,attack))
    result=direct(rows,[attack],ms)['hits'][0]
    prob=Fraction(1,2) if rank and category==3 else Fraction(1,5)
    raw=Fraction(1300)**2/1800*Fraction(result['skill_multiplier'])
    assert Fraction(result['after']['expected_damage'])==(1-prob)*ceil(raw)+prob*ceil(raw*Fraction(3,2))
    assert Fraction(result['critical_probability']['after'])==prob
    assert result['resolved_effects']['crit_rate_bonus_pp']==(30 if rank and category==3 else 0)
    assert (rows,attack)==original
    profile=doll_combat_profile(revision=REV,doll_id=did,rank=rank)
    assert [r['buff_id'] for r in profile['buff_chain_conditional_scalar_references']]==([bid] if rank else [])
    event=hit(4)|dict(hit={k:v for k,v in attack.items() if k!='after_occurrence'})
    replay=run(events(*rows,event),ms)
    assert replay['hits'][0]['after']==result['after']
    active=next(r for r in replay['team_active_buffs'] if r['recipient_id']==2)
    assert active['additive_scalar_subset']==dict(attack_percent=30,defense_percent=30)
    if rank:
        record=next(r for r in result['applied_scalars']+result['excluded_scalars'] if 'required_skill_category' in r)
        assert record['source_skill_category']==category and record['linked_raw_buff_id']==1051090823


@pytest.mark.parametrize('did,rank,bid',[(1034,r,1034050131) for r in range(7)])
@pytest.mark.parametrize('stacks',[1,2,3])
def test_makiatto_attack_stacks(did,rank,bid,stacks):
    rows=path(did,rank,bid)
    rows[-1]['observed_stacks']=stacks
    ms=[m(1,did,rank),m(2,1022)]
    attack=hit(4)['hit']|dict(after_occurrence=3,target_base_defense=500)
    result=direct(rows,[attack],ms)['hits'][0]
    a=1000+100*stacks
    raw=Fraction(a*a,a+500)*Fraction(result['skill_multiplier'])
    assert Fraction(result['after']['expected_damage'])==Fraction(4,5)*ceil(raw)+Fraction(1,5)*ceil(raw*Fraction(3,2))
    assert result['resolved_effects']['attack_buff_percent']==10*stacks
    profile=doll_combat_profile(revision=REV,doll_id=did,rank=rank)
    assert next(x for x in profile['buff_chain_scalar_references'] if x['buff_id']==bid)['stack_mode']=='per_stack'
    removed=rows+[dict(event='observe_remove',recipient_id=2,buff_id=bid)]
    assert direct(removed,[attack|dict(after_occurrence=4)],ms)['difference']==0
    rows[-1]['observed_stacks']=4
    with pytest.raises(ValueError,match='미해석'): direct(rows,[attack],ms)


@pytest.mark.parametrize('bid',[1051090821,1051090861])
def test_conditional_unknown_and_linked_child_block(bid):
    state={(1,bid):dict(stacks=1,source_unit_id=2)}
    row=_snapshot(state,'assume_additive')[0]
    for category in (None,0,1,6,16,True):
        with pytest.raises(ValueError,match='직접 스킬 분류'): _project(row,role='attacker',element='fire',attack_type='single',skill_category=category)
    assert _project(row,role='target',element='fire',attack_type='single')[0]=={'defense_percent':Decimal(30)}
    child=_snapshot(state|{(1,1051090823):dict(stacks=1,source_unit_id=2)},'assume_additive')[0]
    with pytest.raises(ValueError,match='미해석'): _project(child,role='attacker',element='fire',attack_type='single',skill_category=3)
    callback=dict(unit_id=1,target_id=9,effective_attack=1000,
        damage_context=dict(target_defense=500,weakness_count=0,cover_multiplier=1,crit_rate_percent=20,crit_damage_percent=150,damage_bonus_percent=0),
        active_buff_context=dict(element='fire',attack_type='single',confirmed_no_overlap=True))
    with pytest.raises(ValueError,match='후속 공격 상속'): project_callback_damage(dict(raw_pow=1000),callback,{1:row})


def test_category_identity():
    assert direct_skill_category(1022,0,dict(rank=0,skill_id=10220101))==3
    assert direct_skill_category(1022,0,dict(rank=0,skill_id=10220501))==4
    assert direct_skill_category(1022,0,dict(rank=1,skill_id=10220101)) is None
    assert direct_skill_category(1022,0,dict(rank=0,skill_id=10510101)) is None
    assert direct_skill_category(1022,0,dict(rank=0,skill_id=10220502)) is None
    assert direct_skill_category(1022,0,dict(rank=0,skill_id=10220101,replacement_record_id=1,replacement_confirmed=True)) is None


@pytest.mark.parametrize('did,rank,bid',[(1051,1,1051090821),(1051,5,1051090861)])
def test_search_order_conditional(did,rank,bid):
    from gfl2tool.services.doll_combat.team_search import search_team_orders
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from test_team_search import action, config
    from test_team_resources import init
    from test_team_survival import start
    from test_batch_search import round_plan
    # The buff is a caller-observed grant in the first action template.
    giver=action('grant',1,cost=0,cooldown=0,events=path(did,rank,bid))
    giver['candidate']['skill_id']=10510101
    attack=hit(4)['hit']
    attacker=action('basic',2,cost=0,cooldown=0,events=[dict(event='confirmed_hit',hit=attack)])
    attacker['candidate']['skill_id']=10220101
    args=config([giver,attacker],2,2)
    args.update(members=[m(1,did,rank),m(2,1022)],events=[init(1,1,[(10510101,0)]),init(2,2,[(10220101,0)]),start(3)])
    original=deepcopy(args)
    result=search_team_orders(**args)
    assert result['ranked_orders']==2 and args==original
    leaves={tuple(r['action_ids']):r['modeled_delta']['after'] for r in result['branches'] if r['leaf']}
    assert leaves['grant','basic']>leaves['basic','grant']
    args.pop('actions');args.pop('action_count')
    rounds=search_team_rounds(**args,rounds=[round_plan([giver,attacker],2)])
    assert rounds['ranked_orders']==2
    assert [r['action_id'] for r in rounds['best_orders'][0]]==['grant','basic']


@pytest.mark.parametrize('did,rank',[(1001,0),(1001,1)])
def test_actual_replacement_category(did,rank):
    from gfl2tool.services.doll_combat.skill_sources import replacement_references,raw_skill_source
    for ref in replacement_references(did,rank):
        for link in ref['field10_links']:
            sel=dict(rank=rank,skill_id=link['variant_skill_id'],source_skill_id=link['source_skill_id'],replacement_record_id=ref['record_id'],replacement_confirmed=True)
            assert direct_skill_category(did,rank,sel)==raw_skill_source(sel['skill_id'])['field5']
            assert direct_skill_category(did,rank,sel|dict(replacement_confirmed=False)) is None
            assert direct_skill_category(did,rank,sel|dict(replacement_record_id=-1)) is None
