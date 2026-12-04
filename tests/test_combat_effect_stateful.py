from copy import deepcopy
from decimal import Decimal
import json
import pytest
from gfl2tool.services.combat_effect_rules import REVISION, compare_effect_scenarios, required_effect_state_fields
from gfl2tool.services.combat_effect_sequence import compare_effect_sequence
from test_combat_effect_extended import resolve, amount
from test_combat_effect_rules import context, state
from test_combat_scenarios import panel, group, effects


@pytest.mark.parametrize('stage',range(1,7))
def test_movement_allies_stability_and_hp(stage):
    for move in (0,1,8):
        assert amount(resolve(5100060+stage,moved_tiles=move))==(12+3*stage if move==0 else 0)
    per=(5,6,7,8,9,15)[stage-1];cap=3 if stage<6 else 2
    for allies in range(6):
        r=resolve(5100040+stage,nearby_allies_5=allies)
        assert amount(r)==amount(r,'release_heal')==per*min(allies,cap)
    limit=(10,10,10,10,8,6)[stage-1]
    for value in (limit-1,limit,limit+1):
        assert amount(resolve(5110470+stage,self_stability=value))==((20,25,30,35,40,40)[stage-1] if value>limit else 0)
    for full in (True,False):
        r=resolve(5110560+stage,self_stability_full=full)
        assert amount(r)==amount(r,'release_heal')==((20,25,30,35,40,40)[stage-1] if full else 0)
    for value in (0,1,999,1000):
        assert amount(resolve(5100070+stage,target_stability_permille=value))==(12+3*stage if value in (0,1000) else 0)
    for hp in (0,499,500,501,1000):
        assert amount(resolve(5100050+stage,hp_permille=500,target_hp_permille=hp),'target_damage_taken')==(12+3*stage if hp<500 or hp==1000 else 0)


@pytest.mark.parametrize('stage',range(1,7))
def test_damage_stacks_and_ready_effects(stage):
    for active in (True,False):
        for kind in ('single','area'):
            for ready in (True,False):
                r=resolve(5110200+stage,active_skill=active,resonance_ready=ready,damage_kind=kind)
                assert amount(r)==((10,15,20,20,20,20)[stage-1] if active and ready else 0)
                assert amount(r,'aoe_dam')==((10,10,10,15,20,20)[stage-1] if active and ready and kind=='area' else 0)
        for stacks in range(9):
            assert amount(resolve(5110380+stage,active_skill=active,patrol_stacks=stacks))==((4 if stage==1 else 5)*min(stacks,(5,5,6,7,8,8)[stage-1]) if active else 0)
        r=resolve(5103430+stage,active_attack=active,elimination_ready=True,element='ice')
        assert amount(r,'element_add_ice')==8+2*stage and amount(r)==(8+2*stage if active else 0)
    for stacks in range(6):
        for element in ('acid','physical'):
            r=resolve(5105230+stage,acid_damage_stacks=stacks,element=element,damage_kind='area')
            assert amount(r)==Decimal(16+4*stage)*stacks/10
            assert amount(r,'aoe_dam')==13+2*stage
    for stacks in range(4):
        assert amount(resolve(5107130+stage,summon_count_stacks=stacks,element='acid'))==10+(3+2*stage)*stacks
        assert amount(resolve(5107130+stage,summon_count_stacks=stacks,element='physical'))==0


@pytest.mark.parametrize('stage',range(1,7))
def test_tile_fire_debuff_and_normal_attack(stage):
    n=8+2*stage
    for water in (True,False):
        r=resolve(5107730+stage,target_water_tile=water)
        assert amount(r)==n*(1+water) and amount(r,'crit_mult')==n*water
    for debuff in (True,False):
        for support in (True,False):
            for kind in ('single','area'):
                r=resolve(5104430+stage,target_fire_debuff=debuff,target_overheat=True,support_attack=support,damage_kind=kind,element='fire')
                assert amount(r)==2*n*debuff+5*(support and kind=='single')
    for normal in (True,False):
        r=resolve(5107230+stage,element='water',normal_attack=normal)
        assert amount(r)==16+4*stage and amount(r,'crit_mult')==(12+3*stage)*normal


def test_new_sets():
    for stacks in range(5):
        for ultimate in (True,False):
            r=resolve(s=1001,ultimate_stacks=stacks,ultimate_hit=ultimate)
            assert all(x['percent']==5*stacks and x['active']==(ultimate and stacks>0) for x in r)
    assert amount(resolve(s=1020,own_summon_present=True))==20
    assert amount(resolve(s=1020,own_summon_present=False))==0
    for elem in ('physical','fire'):
        r=resolve(s=1004,element=elem,active_skill=True,phase_amplification_active=True,hit_weakness_count=2)
        assert amount(r)==(10 if elem=='fire' else 0)
        assert amount(r,'target_damage_taken')==10
    assert set(required_effect_state_fields(5100051,1004))=={'target_hp_permille','active_skill','phase_amplification_active','hit_weakness_count'}


def test_weakness_consistency_and_action_state():
    with pytest.raises(ValueError):resolve(5107231,normal_attack=True,active_skill=True)
    with pytest.raises(ValueError):resolve(s=1001,ultimate_hit=True,active_skill=False,ultimate_stacks=1)
    hit=group(weakness_count=1,before_context=context(s=1004,active_skill=True,phase_amplification_active=True,hit_weakness_count=2),after_context=context())
    with pytest.raises(ValueError):compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(),after=panel(),hits=[hit])
    hit['before']=effects(weakness_count=2)
    assert compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(),after=panel(),hits=[hit])['hit_count']==1


def sequence():
    eq={'before':dict(weapon_skill_id=5105236,set_skill_id=1001,initial_counters=dict(acid_damage_stacks=0,ultimate_stacks=1)),
        'after':dict(weapon_skill_id=5107136,set_skill_id=0,initial_counters=dict(summon_count_stacks=0))}
    hits=[]
    for i in range(8):
        hits.append(group(target_defense=0,before_state=state(element='acid',ultimate_hit=True),after_state=state(element='acid'),
                          before_events=[] if i==0 else ['acid_damage_stack_gained','ultimate_stack_gained'],after_events=[] if i==0 else ['summon_stack_gained']))
    return dict(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),equipment=eq,hits=hits)


def test_event_replay_saturation_and_no_input_mutation():
    data=sequence();original=deepcopy(data);r=compare_effect_sequence(**data)
    for i,t in enumerate(r['counter_trace']):
        assert t['before']['pre_hit']==dict(acid_damage_stacks=min(i,5),ultimate_stacks=min(i+1,4))
        assert t['after']['pre_hit']==dict(summon_count_stacks=min(i,3))
        assert r['groups'][i]['before']['normal_hit']==100+4*min(i,5)+5*min(i+1,4)
        assert r['groups'][i]['after']['normal_hit']==110+15*min(i,3)
    assert data==original


@pytest.mark.parametrize('bad',('event','duplicate','count','initial','unknown','bool','events_type'))
def test_event_replay_fail_closed(bad):
    d=sequence()
    if bad=='event':d['hits'][0]['before_events']=['summon_stack_gained']
    if bad=='duplicate':d['hits'][0]['before_state']['acid_damage_stacks']=1
    if bad=='count':d['hits'][0]['count']=2
    if bad=='initial':del d['equipment']['before']['initial_counters']['ultimate_stacks']
    if bad=='unknown':d['equipment']['before']['initial_counters']['other']=0
    if bad=='bool':d['equipment']['before']['initial_counters']['ultimate_stacks']=True
    if bad=='events_type':d['hits'][0]['before_events']='acid_damage_stack_gained'
    with pytest.raises(ValueError):compare_effect_sequence(**d)


def test_event_cli_no_database(tmp_path,capsys):
    from gfl2tool.cli import main
    path=tmp_path/'sequence.json';path.write_text(json.dumps(sequence()))
    db=tmp_path/'unused.db';main(['--db',str(db),'combat-effect-sequence',str(path)])
    r=json.loads(capsys.readouterr().out)
    assert len(r['counter_trace'])==8 and not db.exists()
