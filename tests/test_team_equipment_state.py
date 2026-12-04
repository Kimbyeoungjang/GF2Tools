from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.combat_effect_rules import supported_effect_rules, required_effect_state_fields, resolve_combat_effects
from gfl2tool.services.combat_effect_sequence import _COUNTERS, _TIMERS, _side
from gfl2tool.services.doll_combat.team_equipment import TeamEquipment
from gfl2tool.services.combat_remolding_auxiliary import auxiliary_remolding_rules
from test_team_survival import e, m, start, run, hit, ally
from test_team_equipment import gear, receipt, BASE, REV


def cases():
    for sid, rule in supported_effect_rules().items():
        w, s = (sid, 0) if rule['kind'] == 'weapon' else (0, sid)
        required = required_effect_state_fields(w, s)
        counters = required.keys() & _COUNTERS.keys()
        timers = required.keys() & _TIMERS.keys()
        if counters or timers:
            yield w, s, sorted(counters), sorted(timers)


def initialize(n, u, counters, timers):
    return e(n, 'team_equipment_state_start', unit_id=u, initial_counters=counters, initial_timers=timers)


def transition(n, u, name):
    return e(n, 'team_equipment_state_event', unit_id=u, transition=name)


@pytest.mark.parametrize('w,s,counter_keys,timer_keys', list(cases()))
def test_all_dynamic_equipment_ids(w, s, counter_keys, timer_keys):
    eq = TeamEquipment(REV, {1:m(1,1022)})
    eq.apply(gear(w=w,s=s), 0, {})
    initial = initialize(2, 1, dict.fromkeys(counter_keys,0), dict.fromkeys(timer_keys,0))
    eq.apply(initial, 0, {})
    _,_,caps,_ = _side(dict(weapon_skill_id=w,set_skill_id=s,initial_counters=initial['initial_counters'],initial_timers=initial['initial_timers']))
    n=3
    for k in counter_keys:
        for _ in range(caps[k]+2):
            eq.apply(transition(n,1,_COUNTERS[k][0]),1,{})
            n+=1
        assert eq.snapshot(1)[k]==caps[k]
    for k in timer_keys:
        eq.apply(transition(n,1,_TIMERS[k][0]+'_applied'),1,{})
        n+=1
        assert eq.snapshot(1)[k] is True
    snap=eq.snapshot(1)
    required=required_effect_state_fields(w,s)
    extra={k:False if lo is None else lo for k,(_,lo,hi) in required.items() if k not in snap and k!='hit_weakness_count'}
    h=hit(n,1)['hit']
    origin=dict(hit=h,turn=1,index=0,equipment_state_snapshot=snap)
    for k in counter_keys:
        eq.apply(transition(n+1,1,_COUNTERS[k][0].removesuffix('_gained')+'_consumed'),1,{})
        assert eq.snapshot(1)[k]==caps[k]-1
        eq.apply(transition(n+2,1,_COUNTERS[k][0].removesuffix('_gained')+'_reset'),1,{})
        assert eq.snapshot(1)[k]==0
    for k in timer_keys:
        for _ in range(_TIMERS[k][1]):
            eq.apply(transition(n+1,1,_TIMERS[k][0]+'_tick'),1,{})
        assert eq.snapshot(1)[k] is False
        eq.apply(transition(n+2,1,_TIMERS[k][0]+'_applied'),1,{})
        eq.apply(transition(n+3,1,_TIMERS[k][0]+'_removed'),1,{})
        assert eq.snapshot(1)[k] is False
    record=eq.apply(receipt(n+4,h=n,**extra),1,{n:origin})
    ctx=BASE|extra|snap|dict(element='physical',damage_kind='single')
    if 'hit_weakness_count' in required:
        ctx['hit_weakness_count']=0
    assert record['equipment_effects']==resolve_combat_effects(revision=REV,weapon_skill_id=w,set_skill_id=s,state=ctx)
    assert all(record['state'][k]==v for k,v in snap.items())


def test_team_snapshot_and_rank_specific_charge():
    es=[gear(w=5110446),gear(2,u=2,w=5110441),initialize(3,1,{'support_ready_stacks':0},{}),initialize(4,2,{'support_ready_stacks':0},{}),start(5),transition(6,1,'support_ready_confirmed_buff_received'),hit(7,1),transition(8,1,'support_ready_stack_consumed'),receipt(9,h=7,support_attack=True),hit(10,1),receipt(11,h=10,support_attack=True),hit(12,2),receipt(13,u=2,h=12,support_attack=True)]
    original=deepcopy(es)
    out=run(es,[m(1,1022),m(2,1022)])
    assert [r['equipment_receipt']['state']['support_ready_stacks'] for r in out['hits']]==[2,1,0]
    assert out['team_equipment_states'][1]['counters']['support_ready_stacks']==1
    assert es==original


@pytest.mark.parametrize('change', ['missing','duplicate','late','manual','wrong_transition','underflow','no_turn','bad_timer','bad_counter'])
def test_state_rejections(change):
    es=[gear(w=5110446),initialize(2,1,{'support_ready_stacks':0},{}),start(3),hit(4,1),receipt(5,h=4,support_attack=True)]
    if change=='missing': es[1]['initial_counters']={}
    elif change=='duplicate': es.insert(2,initialize(3,1,{'support_ready_stacks':0},{}))
    elif change=='late': es=[es[0],start(2),hit(3,1),initialize(4,1,{'support_ready_stacks':0},{})]
    elif change=='manual': es[-1]['state']['support_ready_stacks']=0
    elif change=='wrong_transition': es.insert(3,transition(4,1,'acid_damage_stack_gained'))
    elif change=='underflow': es.insert(3,transition(4,1,'support_ready_stack_consumed'))
    elif change=='no_turn': es.insert(2,transition(3,1,'support_ready_stack_gained'))
    elif change=='bad_timer': es[1]['initial_timers']={'morale_buff_active':1}
    elif change=='bad_counter': es[1]['initial_counters']['support_ready_stacks']=5
    for i,row in enumerate(es,1): row['occurrence']=i
    with pytest.raises(ValueError): run(es,[m(1,1022)])


@pytest.mark.parametrize('oid', [i for i,r in auxiliary_remolding_rules().items() if r['scope']=='nonstacking_ally_aura'])
def test_every_ally_aura(oid):
    rule=auxiliary_remolding_rules()[oid]
    eq=TeamEquipment(REV,{1:m(1,1022),2:m(2,1022)})
    eq.apply(gear(),0,{})
    eq.apply(gear(2,u=2,ids=[oid]),0,{})
    h=hit(3,1)['hit']
    h['element']=rule['condition'].get('element','physical')
    origin=dict(hit=h,turn=1,index=0,equipment_aura_candidates=eq.aura_candidates(1,{}))
    rec=eq.apply(receipt()|dict(aura_providers={str(oid//100):2}),1,{3:origin})
    assert rec['ally_aura_receipts'][0]['channels']==rule['channels']
    assert rec['applied_effects']['damage_bonus_percent']==Decimal(rule['channels'].get('damage_bonus_percent',0))/10


def test_nonstacking_selection_and_wrong_element():
    es=[gear(),gear(2,u=2,ids=[2300601]),gear(3,u=3,ids=[2300605]),start(4),hit(5,1),receipt(6,h=5)|dict(aura_providers={'23006':2}),hit(7,1),receipt(8,h=7)|dict(aura_providers={'23006':3})]
    out=run(es,[m(1,1022),m(2,1022),m(3,1022)])
    assert [r['equipment_receipt']['applied_effects']['damage_bonus_percent'] for r in out['hits']]==[Decimal('0.1'),Decimal('0.9')]
    # Unit-level receipt validates off-element without assuming the doll's skill can change element.
    eq=TeamEquipment(REV,{1:m(1,1022),2:m(2,1022)})
    eq.apply(gear(),0,{})
    eq.apply(gear(2,u=2,ids=[2300605]),0,{})
    h=hit(3,1)['hit']|dict(element='fire')
    rec=eq.apply(receipt()|dict(aura_providers={'23006':2}),1,{3:dict(hit=h,turn=1,index=0,equipment_aura_candidates=eq.aura_candidates(1,{}))})
    assert rec['applied_effects']['damage_bonus_percent']==0


@pytest.mark.parametrize('source', [1,3,True,0])
def test_unavailable_aura_provider(source):
    es=[gear(ids=[2300605]),gear(2,u=2,ids=[2300601]),start(3),hit(4,1),receipt(5,h=4)|dict(aura_providers={'23006':source})]
    with pytest.raises(ValueError): run(es,[m(1,1022),m(2,1022),m(3,1022)])


def test_dead_provider_and_late_loadout():
    for prior in (True,False):
        es=[gear(),start(2),ally(3,2,hp=0 if prior else 1800),hit(4,1),gear(5,u=2,ids=[2300605]),receipt(6,h=4)|dict(aura_providers={'23006':2})]
        if prior:
            es[3],es[4]=es[4],es[3]
            es[3]['occurrence'],es[4]['occurrence']=4,5
            es[-1]['hit_occurrence']=5
        with pytest.raises(ValueError): run(es,[m(1,1022),m(2,1022)])


def test_explicit_timer_and_turn_change():
    es=[gear(w=5106931),initialize(2,1,{}, {'morale_buff_active':0}),start(3),transition(4,1,'morale_buff_applied'),hit(5,1),receipt(6,h=5,fire_special_buff_active=False),start(7,2),hit(8,1),transition(9,1,'morale_buff_tick'),transition(10,1,'morale_buff_tick'),receipt(11,h=8,fire_special_buff_active=False),hit(12,1),receipt(13,h=12,fire_special_buff_active=False)]
    out=run(es,[m(1,1022)])
    assert [r['equipment_receipt']['state']['morale_buff_active'] for r in out['hits']]==[True,True,False]
    assert [r['equipment_receipt']['applied_effects'].get('attack_buff_percent',0) for r in out['hits']]==[15,15,0]
    assert out['team_equipment_states'][1]['timers']['morale_buff_active']==0
    assert [r['after']['expected_damage'] for r in out['hits']]==[1012,1012,880]
