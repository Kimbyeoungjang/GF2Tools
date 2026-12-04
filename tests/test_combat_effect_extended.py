from copy import deepcopy
from decimal import Decimal as D
from itertools import product
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.combat_effect_rules import (
    REVISION, ELEMENTS, resolve_combat_effects, required_effect_state_fields,
    compare_effect_scenarios, supported_effect_rules,
)
from test_combat_scenarios import panel, group, effects
from test_combat_effect_rules import context, state


def resolve(w=0,s=0,**kw):
    return resolve_combat_effects(revision=REVISION,**context(w,s,**kw))


def amount(rows,channel='hit_damage'):
    return sum(r['percent'] for r in rows if r['active'] and r['channel']==channel)


@pytest.mark.parametrize('stage',range(1,7))
def test_stage_specific_boundaries(stage):
    rad=(4,4,3,3,3,2)[stage-1]
    for dist in (rad-1,rad,rad+1,9999):
        assert amount(resolve(5100030+stage,nearest_other_enemy_distance=dist))==(12+3*stage if dist>rad else 0)
    hp=(900,700,500,300,300,300)[stage-1]
    for value in (hp-1,hp,hp+1,1000):
        assert amount(resolve(5110140+stage,target_hp_permille=value))==((10,12,15,15,18,20)[stage-1] if value>hp else 0)
    moved=(6,6,6,5,4,3)[stage-1]
    for value in (moved-1,moved,moved+1):
        assert amount(resolve(5110070+stage,moved_tiles=value))==(8+2*stage if value>moved else 0)


@pytest.mark.parametrize('stage',range(1,7))
def test_stack_state_caps_and_nonmatching_hit(stage):
    for stacks in range(6):
        assert amount(resolve(5104830+stage,element='fire',fire_damage_stacks=stacks))==9+stage+(1+stage)*stacks
        assert amount(resolve(5104830+stage,element='acid',fire_damage_stacks=stacks))==0
    for count in range(10):
        expected=(3,4,5,7,8,9)[stage-1]*min(count,6 if stage<=3 else 5)
        assert amount(resolve(5105930+stage,element='acid',target_debuff_count=count))==expected+10
        assert amount(resolve(5105930+stage,target_debuff_count=count))==expected
    for stacks in range(3):
        assert amount(resolve(5106830+stage,element='fire',out_of_turn_stacks=stacks,out_of_turn=True))==12+3*stage+(6+stage)*stacks
        assert amount(resolve(5106830+stage,element='fire',out_of_turn_stacks=stacks))==12+3*stage
    # Explicit stacks are not silently incremented by group count.
    hit=group(count=4,before_context=context(5104830+stage,element='fire',fire_damage_stacks=2),after_context=context())
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(),after=panel(),hits=[hit])
    assert r['effect_trace'][0]['before']['effects'][1]['stack_count']==2


@pytest.mark.parametrize('stage',range(1,7))
def test_element_melee_union_and_separate_crit(stage):
    n=8+2*stage
    for elem,melee,shield in product(ELEMENTS,(False,True),(False,True)):
        r=resolve(5107330+stage,element=elem,melee=melee)
        assert amount(r)==amount(r,'crit_mult')==(n if elem=='electric' or melee else 0)
        r=resolve(5106530+stage,element=elem,shielded=shield)
        assert amount(r,'crit_mult')==(n if elem=='ice' else 0)
        assert amount(r)==(n if elem=='ice' and shield else 0)
        assert amount(resolve(5103330+stage,element=elem))==(0 if elem=='physical' else 2*n if elem=='electric' else n)
    for active in (True,False):
        r=resolve(5104930+stage,element='acid',ally_skill_crit_effect_active=active)
        assert amount(r)==22+3*stage and amount(r,'crit_mult')==(3+2*stage if active else 0)


@pytest.mark.parametrize('stage',range(1,7))
def test_distance_cover_buff_and_target_channels(stage):
    n=8+2*stage
    for dist in (0,3,4,7,8):
        assert amount(resolve(5104330+stage,target_distance=dist))==n*(1+(dist<=3))
        assert amount(resolve(5107020+stage,target_distance=dist))==(n if dist>=8 else 0)
    for active in (True,False):
        assert amount(resolve(5103320+stage,target_element_debuff=active),'target_damage_taken')==(n if active else 0)
        assert amount(resolve(5104320+stage,target_defense_debuff=active))==(n if active else 0)
        assert amount(resolve(5103720+stage,target_cover_protected=active))==(0 if active else n)
        assert amount(resolve(5107120+stage,self_acid_tile=active),'target_damage_taken')==(n if active else 0)
        assert amount(resolve(5107720+stage,target_water_tile=active))==(n if active else 0)
        assert amount(resolve(5106220+stage,element='fire',active_or_normal_attack=active))==(n if active else 0)
        assert amount(resolve(5107920+stage,self_water_buff=active))==(n if active else 0)
        assert amount(resolve(5110430+stage,received_buff_effect_active=active))==(n if active else 0)
    assert amount(resolve(5107220+stage))==5+2*stage
    assert amount(resolve(5106920+stage,self_buff=True,self_fire_buff=True))==8+2*stage
    assert amount(resolve(5106920+stage,self_buff=True,self_fire_buff=False))==4+stage


def test_set_target_vs_self_and_cover_branches():
    for near,kind in product((True,False),('single','area')):
        assert amount(resolve(s=1002,target_near_cover=near,damage_kind=kind))==(10 if near==(kind=='area') else 0)
    assert amount(resolve(s=1003,target_element_debuff=True),'target_damage_taken')==15
    assert amount(resolve(s=1003,target_element_debuff=False),'target_damage_taken')==0
    assert amount(resolve(s=1003,target_element_debuff=True),'behit_damage')==0


def test_explicit_state_contract_and_missing_rejected():
    assert set(required_effect_state_fields(5105931,1002))=={'target_debuff_count','target_near_cover'}
    assert required_effect_state_fields(5100011,1010)=={}
    for missing in ({},{'target_debuff_count':False},{'target_debuff_count':-1},{'target_debuff_count':10000},{'target_debuff_count':1,'target_near_cover':None}):
        with pytest.raises(ValueError): resolve(5105931,1002,**missing)
    with pytest.raises(ValueError):resolve(5106921,self_buff=False,self_fire_buff=True)
    with pytest.raises(ValueError):resolve(5104831,fire_damage_stacks=6)
    with pytest.raises(ValueError):resolve(5106631,unknown=True)


def test_crit_penetration_and_target_damage_with_exact_oracle():
    hit=group(target_defense=250,count=3,before_context=context(5106636,1003,target_element_debuff=True),after_context=context(5107336,1010,melee=True))
    original=deepcopy(hit)
    p=panel(100,50,150)
    result=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=p,after=p,hits=[hit])
    # Before: 20% physical and 15% target vulnerability, 45% ignore.
    a=Fraction(100*100,1)/(100+Fraction(250*55,100))*Fraction(135,100)
    # After: 20% melee plus 20% physical set, +20pp critical damage.
    b=Fraction(100*100,350)*Fraction(140,100)
    assert result['expected_total']=={'before':D(3*(ceil(a)+ceil(a*Fraction(3,2))))/2,'after':D(3*(ceil(b)+ceil(b*Fraction(17,10))))/2}
    assert result['effect_trace'][0]['before']['assumed_defense_ignore_percent']==45
    assert result['effect_trace'][0]['after']['assumed_crit_damage_bonus_pp']==20
    assert hit==original


def test_defense_override_and_nonphysical_no_ignore():
    hit=group(target_defense=100,before=effects(target_defense=200),before_context=context(5106631),after_context=context(5106631,element='fire'))
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),hits=[hit])
    assert r['expected_total']=={'before':43,'after':50}


def test_every_rule_accepts_neutral_explicit_state():
    for i,row in supported_effect_rules().items():
        ids=(i,0) if row['kind']=='weapon' else (0,i)
        extra={k:False if lo is None else lo for k,(_,lo,hi) in required_effect_state_fields(*ids).items()}
        assert len(resolve(*ids,**extra))==len(row['effects'])


def test_cli_rule_inventory_does_not_open_db(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    db=tmp_path/'never-created.db'
    main(['--db',str(db),'combat-effect-rules'])
    data=json.loads(capsys.readouterr().out)
    assert data['revision']==REVISION and len(data['rules'])==821
    assert set(data['rules']['5105931']['required_extra_state'])=={'target_debuff_count'}
    assert not db.exists()
