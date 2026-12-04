from collections import defaultdict
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction

import pytest

from gfl2tool.services.combat_effect_rules import supported_effect_rules, required_effect_state_fields, resolve_combat_effects
from gfl2tool.services.combat_remolding_effects import supported_remolding_hit_rules
from gfl2tool.services.doll_combat.team_equipment import TeamEquipment
from test_team_survival import e, m, start, run, hit, ally
from test_team_keys import load, confirm

REV = '1216453'
BASE = dict(hp_permille=1000, out_of_turn=False, shielded=False, melee=False)
RULES = supported_effect_rules()
REM = supported_remolding_hit_rules()
DIRECT = dict.fromkeys(('hit_damage', 'outround_dam', 'aoe_dam', 'element_add_ice', 'element_add_poison', 'element_add_electric', 'target_damage_taken'), 'damage_bonus_percent') | dict(crit_mult='crit_damage_bonus_pp', crit_rate='crit_rate_bonus_pp', attack_buff='attack_buff_percent')


def gear(n=1, u=1, w=0, s=0, ids=()):
    return e(n, 'team_equipment_loadout', unit_id=u, weapon_skill_id=w, set_skill_id=s, rolled_option_ids=list(ids))


def receipt(n=4, u=1, h=3, **kw):
    return e(n, 'team_equipment_hit', unit_id=u, hit_occurrence=h, state=BASE | kw, confirmed_no_overlap=True)


@pytest.mark.parametrize('sid', sorted(RULES))
@pytest.mark.parametrize('high', [False, True])
def test_each_equipment_id(sid, high):
    w, s = (sid, 0) if RULES[sid]['kind']=='weapon' else (0, sid)
    eq = TeamEquipment(REV, {1:m(1,1022)})
    eq.apply(gear(w=w,s=s),0,{})
    required = required_effect_state_fields(w,s)
    extra = {k:False if lo is None else hi if high else lo for k, (_,lo,hi) in required.items() if k!='hit_weakness_count'}
    # Hit properties are supplied by the hit, not by the gear event.
    h = hit(3,1)['hit'] | dict(weakness_count=2 if high else 0, element='ice' if high else 'physical', attack_type='area' if high else 'single')
    ctx = BASE | dict(hp_permille=1000 if high else 0, out_of_turn=high, shielded=high, melee=high) | extra
    event = receipt() | dict(state=ctx)
    out = eq.apply(event,1,{3:dict(hit=h,turn=1,index=0)})
    expected_ctx = ctx | dict(element=h['element'],damage_kind=h['attack_type'])
    if 'hit_weakness_count' in required:
        expected_ctx['hit_weakness_count'] = h['weakness_count']
    rows = resolve_combat_effects(revision=REV,weapon_skill_id=w,set_skill_id=s,state=expected_ctx)
    totals = defaultdict(Fraction, damage_bonus_percent=Fraction(0), crit_damage_bonus_pp=Fraction(0))
    ignore = Fraction(0)
    for row in rows:
        if row['active']:
            if row['channel'] in DIRECT:
                totals[DIRECT[row['channel']]] += Fraction(row['percent'])
            elif row['channel']=='defense_ignore':
                ignore += Fraction(row['percent'])
    assert out['applied_effects']==dict(totals)
    assert out['defense_ignore_percent']==ignore
    assert out['equipment_effects']==rows


@pytest.mark.parametrize('oid',sorted(REM))
@pytest.mark.parametrize('active',[False,True])
def test_each_remolding_id(oid,active):
    rule=REM[oid]
    eq=TeamEquipment(REV,{1:m(1,1022)})
    eq.apply(gear(ids=[oid]),0,{})
    condition,value=next(iter(rule['condition'].items()))
    h=hit(3,1)['hit']
    extra={}
    if condition=='element': h['element']=value if active else ('ice' if value!='ice' else 'fire')
    elif condition=='damage_kind': h['attack_type']=value if active else ('area' if value=='single' else 'single')
    elif condition=='target_within_3': extra['target_distance']=3 if active else 4
    elif condition=='target_outside_6': extra['target_distance']=7 if active else 6
    elif condition=='active_attack': extra['active_skill']=active
    else: extra[condition]=active
    r=eq.apply(receipt(**extra),1,{3:dict(hit=h,turn=1,index=0)})
    assert r['applied_effects'][rule['channel']]==Fraction(rule['units_tenth_percent']*active,10)
    assert r['remolding_effects']['effects'][0]['active'] is active


def test_integrated_gear_and_cap():
    es=[gear(w=5100011,s=1010,ids=[1400304,1400304,1200306,2300701]),start(2),hit(3,1),receipt()]
    original=deepcopy(es)
    out=run(es,[m(1,1022)])
    rec=out['hits'][0]['equipment_receipt']
    assert rec['applied_effects']==dict(damage_bonus_percent=Decimal('40.5'),crit_damage_bonus_pp=Decimal(5))
    assert rec['remolding_effects']['unmodeled_option_ids']==[2300701]
    assert any(r['channel']=='release_heal' for r in rec['excluded_active_effects'])
    assert out['team_equipment_loadouts'][1]['remolding_levels'][1]['overcap']==2
    assert es==original
    # Direct expected damage using independent rational arithmetic.
    from math import ceil
    base=Fraction(1000)*Fraction(out['hits'][0]['skill_multiplier'])*Fraction(1405,1000)
    expected=Fraction(4,5)*ceil(base)+Fraction(1,5)*ceil(base*Fraction(155,100))
    assert out['expected_total']==dict(before=expected,after=expected)


@pytest.mark.parametrize('bad', ['missing','duplicate','late_load','wrong_unit','wrong_turn','overlap','derived','unknown_id','wrong_kind','unknown_remolding','shield','stability'])
def test_invalid(bad):
    es=[gear(s=1010),start(2),hit(3,1),receipt()]
    if bad=='missing':es.pop()
    elif bad=='duplicate':es.append(receipt(5))
    elif bad=='late_load':es=[start(),hit(2,1),gear(3),receipt(4,h=2)]
    elif bad=='wrong_unit':es[-1]['unit_id']=2
    elif bad=='wrong_turn':es[-1:]=[start(4,2),receipt(5)]
    elif bad=='overlap':es[-1]['confirmed_no_overlap']=False
    elif bad=='derived':es[-1]['state']['element']='ice'
    elif bad=='unknown_id':es[0]['weapon_skill_id']=999
    elif bad=='wrong_kind':es[0]['weapon_skill_id']=1010
    elif bad=='unknown_remolding':es[0]['rolled_option_ids']=[999]
    elif bad=='shield':es=[gear(),start(2),ally(3,1,shield=1),hit(4,1),receipt(5,h=4)]
    elif bad=='stability':es=[gear(ids=[2400902]),start(2),e(3,'stability_start',target_id=99,maximum=10,current=0,broken=True),hit(4,1),receipt(5,h=4,target_stability_broken=False)]
    with pytest.raises(ValueError):run(es,[m(1,1022),m(2,1022)])


def test_snapshot_not_receipt_time():
    es=[gear(),start(2),ally(3,1,shield=1),hit(4,1),e(5,'ally_shield_observed',unit_id=1,shield_after=0),receipt(6,h=4,shielded=True)]
    assert run(es,[m(1,1022)])['hits'][0]['equipment_receipt']['state']['shielded'] is True


def test_loadout_only():
    assert run([gear()],[m(1,1022)])['expected_total']==dict(before=0,after=0)


def test_key_weapon_and_buff_defense():
    h=hit(5,1)
    h['hit'].update(selection=dict(rank=0,skill_id=10370101),target_base_defense=500)
    es=[gear(w=5100021),load(2,1,203702),start(3),e(4,'observe_active',source_unit_id=2,skill_id=10170701,source_skill_id=10170701,command_index=1,buff_id=202202,recipient_id=99,observed_stacks=1,remaining_confirmed_ticks=None),h,confirm(6,1,5,{'203702:103709051':True}),receipt(7,h=5,moved_tiles=2)]
    out=run(es,[m(1,1037),m(2,1017)])['hits'][0]
    assert out['key_adjusted_base_defense']==350
    assert out['combined_adjusted_base_defense']==300
    assert out['projected_target_defense']==390
    from math import ceil
    for side,d in [('before',300),('after',390)]:
        raw=Fraction(1000**2,1000+d)*Fraction(out['skill_multiplier'])
        assert Fraction(out[side]['expected_damage'])==Fraction(4,5)*ceil(raw)+Fraction(1,5)*ceil(raw*Fraction(3,2))


def test_key_and_gear_guard_conflict():
    es=[gear(),load(2,1,901027),start(3),hit(4,1),confirm(5,1,4,{'901027:10270907':True},out_of_turn=True),receipt(6,h=4)]
    with pytest.raises(ValueError,match='타격 조건 관측 불일치'):run(es,[m(1,1022)])


def test_maki_weapon_key_and_buff_first_probability():
    from test_team_followup_mechanics import maki, critbuff
    # Synthetic loadout tests the arithmetic path, not weapon compatibility.
    sid=5104031
    extra=dict(active_attack=True,support_crit_stacks=2)
    es=[gear(w=sid),load(2,1,901055),start(3),critbuff(4),maki(5,5),confirm(6,1,5,{'901055:105509071':True}),receipt(7,h=5,**extra),maki(8,5,5),confirm(9,1,8,{'901055:105509071':False}),receipt(10,h=8,**extra)]
    out=run(es,[m(1,1034,5),m(2,1070)])
    rate=out['hits'][0]['equipment_receipt']['applied_effects']['crit_rate_bonus_pp']
    assert rate==20
    branches=out['hits'][1]['conditional_critical_branches']
    assert branches['before']['first_critical_probability']==min(Decimal(1),Decimal('.3')+rate/100)
    assert branches['after']['first_critical_probability']==min(Decimal(1),Decimal('.5')+rate/100)
