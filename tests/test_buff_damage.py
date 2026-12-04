from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.buff_damage import compare_team_buff_damage, MODEL, _project
from gfl2tool.services.doll_combat.buff_active_data import ACTIVE_SCALARS
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.damage import _selection
REV='1216453'
MEMBERS=[dict(unit_id=1,doll_id=1041,rank=0),dict(unit_id=2,doll_id=1017,rank=0),dict(unit_id=3,doll_id=1043,rank=0)]
ZERO=dict(attack_buff_percent=0,crit_rate_bonus_pp=0,crit_damage_bonus_pp=0,damage_bonus_percent=0,fixed_damage=0)
def event(n,unit,sid,j,bid,recipient,**extra):
    return dict(event='observe_active',occurrence=n,source_unit_id=unit,skill_id=sid,source_skill_id=sid,command_index=j,buff_id=bid,recipient_id=recipient,observed_stacks=1,remaining_confirmed_ticks=2)|extra

def hit(n=0,**extra):
    return dict(after_occurrence=n,attacker_id=1,target_id=9,selection=dict(rank=0,skill_id=10410101),component_index=0,element='physical',attack_type='single',panel=dict(attack=1000,crit_rate=20,crit_damage=150),target_base_defense=500,weakness_count=0,cover_multiplier=1,other_effects=ZERO.copy())|extra

def run(events,hits,members=MEMBERS):
    return compare_team_buff_damage(revision=REV,members=members,model=MODEL,events=events,hits=hits)

def oracle(a,d,m,b):
    raw=Fraction(a)**2/(a+d)*Fraction(m)*(1+Fraction(b,100))
    return Fraction(4,5)*ceil(raw)+Fraction(1,5)*ceil(raw*Fraction(3,2))

def test_multi_doll_history_and_target_defense_and_element():
    events=[event(1,1,10410701,1,201103,1),event(2,2,10170701,1,202202,9),event(3,3,10430501,0,10430501,9,observed_stacks=8),dict(event='observe_remove',occurrence=4,recipient_id=1,buff_id=201103)]
    hits=[hit(0),hit(1),hit(2),hit(3),hit(3,element='fire'),hit(4)]
    original=deepcopy((events,hits)); result=run(events,hits); assert (events,hits)==original
    for row,(a,d,b) in zip(result['hits'],[(1000,500,0),(1100,500,0),(1100,650,0),(1100,650,30),(1100,650,0),(1000,650,30)]):
        assert Fraction(row['after']['expected_damage'])==oracle(a,d,Fraction(4,5),b)
        assert Fraction(row['before']['expected_damage'])==oracle(1000,500,Fraction(4,5),0)
        assert row['projected_target_defense']==d
    assert result['hits'][3]['applied_scalars'][-1]['source_unit_id']==3
    assert result['hits'][4]['excluded_scalars'][-1]['buff_id']==10430501
    assert result['difference']==result['expected_total']['after']-result['expected_total']['before']

def test_unresolved_conflicts_and_unrelated_targets():
    a=event(1,1,10410701,1,201103,1,observed_stacks=2)
    with pytest.raises(ValueError,match='미해석'):run([a],[hit(1)])
    assert run([a|dict(recipient_id=8)],[hit(1)])['difference']==0
    member=dict(unit_id=4,doll_id=1054,rank=1)
    b=event(2,4,10540402,1,201202,1)
    with pytest.raises(ValueError,match='충돌'):run([a|dict(observed_stacks=1),b],[hit(2)],MEMBERS+[member])

@pytest.mark.parametrize('change',[dict(after_occurrence=1),dict(attacker_id=9),dict(target_id=1),dict(attacker_id=True),dict(selection=dict(rank=1,skill_id=10410101)),dict(selection=dict(rank=0,skill_id=10170101)),dict(component_index=1),dict(element='auto'),dict(attack_type='support'),dict(target_base_defense=-1),dict(other_effects=ZERO|dict(skill_multiplier=5)),dict(panel=dict(attack=0,crit_rate=20,crit_damage=150))])
def test_validation(change):
    with pytest.raises(ValueError):run([],[hit(**change)])

def test_time_order_and_expiration():
    a=event(1,1,10410701,1,201103,1,remaining_confirmed_ticks=1)
    tick=dict(event='confirmed_duration_tick',occurrence=3,recipient_id=1,buff_id=201103)
    with pytest.raises(ValueError):run([a,tick],[hit(3),hit(1)])
    result=run([a,tick],[hit(1),hit(3)])
    assert result['hits'][0]['after']['expected_damage']>result['hits'][0]['before']['expected_damage']
    assert result['hits'][1]['before']==result['hits'][1]['after']

@pytest.mark.parametrize('bid',sorted(ACTIVE_SCALARS))
def test_scalar_projection_partition(bid):
    scalars=[dict(property_index=j,channel=c,value=Decimal(v)/d) for j,c,v,d in ACTIVE_SCALARS[bid][-1]]
    row=dict(recipient_id=1,additive_scalar_subset={s['channel']:s['value'] for s in scalars},active_buffs=[dict(buff_id=bid,source_unit_id=5,scalar_subset=scalars)])
    for role in ('attacker','target'):
        for element in ('physical','fire','ice','acid','water','electric'):
            for attack_type in ('single','area'):
                totals,applied,excluded=_project(row,role=role,element=element,attack_type=attack_type)
                assert sorted(x['property_index'] for x in applied+excluded)==sorted(x['property_index'] for x in scalars)
                for x in applied:
                    ch=x['channel']; dest=x['destination']
                    assert totals[dest]==sum(y['value'] for y in applied if y['destination']==dest)
                    if role=='attacker':assert ch in ('attack_percent','critical_rate_pp','critical_damage_pp','outgoing_damage_percent',f'outgoing_{element}_percent')
                    else:assert ch in ('defense_percent','incoming_damage_percent',f'incoming_{element}_percent',f'incoming_{attack_type}_damage_percent')

def test_all_rank_profiles_neutral_and_attack_buff():
    grades,_=_rank_catalog(); count=0; dolls=set(); profiles=set()
    a=event(1,1,10410701,1,201103,7)
    for (d,r),skills in grades.items():
        members=[MEMBERS[0],dict(unit_id=7,doll_id=d,rank=r)]
        for skill in skills:
            selection=dict(rank=r,skill_id=skill['skill_id'])
            try:chosen=_selection(REV,d,selection)
            except ValueError:continue
            h=hit(0,attacker_id=7,selection=selection)
            result=run([a],[h,h|dict(after_occurrence=1)],members)
            assert result['hits'][0]['before']==result['hits'][0]['after']
            m=chosen['components'][0]
            assert Fraction(result['hits'][1]['after']['expected_damage'])==oracle(1100,500,m,0)
            count+=1;dolls.add(d);profiles.add((d,r))
    assert len(dolls)>=60 and len(profiles)>=420 and count>=900
    print(f'RC161 rank-bound cases: {count}, dolls: {len(dolls)}, profiles: {len(profiles)}')


def test_affine_terms_all_rank_variants():
    from gfl2tool.services.doll_combat.registry import BY_DOLL
    grades,_=_rank_catalog(); count=0; dolls=set(); profiles=set()
    a=event(1,1,10410701,1,201103,7)
    for (d,r),skills in grades.items():
        for skill in skills:
            sid=skill['skill_id']; rules=getattr(BY_DOLL[d],'AFFINE_RECEIPTS',{}).get(sid,())
            if not any(row[0]=='attack_coefficient' for row in rules):continue
            for n in (0,1,3):
                selection=dict(rank=r,skill_id=sid,source_buff_counts={str(row[2]):n for row in rules})
                h=hit(1,attacker_id=7,selection=selection)
                result=run([a],[h],[MEMBERS[0],dict(unit_id=7,doll_id=d,rank=r)])['hits'][0]
                k,f,b,base,step=next(row for row in rules if row[0]=='attack_coefficient')
                assert result['affine_source']['formula_id']==f
                assert result['affine_source']['raw_value']==base+step*n
                assert Fraction(result['after']['expected_damage'])==oracle(1100,500,Fraction(base+step*n,1000),0)
                count+=1; dolls.add(d); profiles.add((d,r))
    assert dolls=={1032,1082} and len(profiles)==14
    print(f'RC161 affine cases: {count}, profiles: {len(profiles)}')
