from copy import deepcopy
from decimal import Decimal as D
from itertools import product
from types import SimpleNamespace
import pytest
from gfl2tool.services.combat_effect_rules import (REVISION, REFERENCE_SHA256, ELEMENTS,
    supported_effect_rules, resolve_combat_effects, compare_effect_scenarios)
from gfl2tool.services.formation_loadouts import FormationLoadouts
from test_combat_scenarios import panel, group


def state(**kwargs):
    return dict(hp_permille=1000,out_of_turn=False,damage_kind='single',element='physical',shielded=False,melee=False)|kwargs


def context(w=0,s=0,**kwargs):
    return dict(weapon_skill_id=w,set_skill_id=s,state=state(**kwargs))


def resolve(w=0,s=0,**kwargs):
    return resolve_combat_effects(revision=REVISION,**context(w,s,**kwargs))


def test_rule_coverage_and_detached_copy():
    rules=supported_effect_rules()
    assert len(rules)==821
    assert sum(len(v['effects']) for v in rules.values())==1426
    rules[5100011]['effects'][0]['units']=0
    assert supported_effect_rules()[5100011]['effects'][0]['units']==150


@pytest.mark.parametrize('stage',range(1,7))
def test_hp_boundaries(stage):
    cutoff=1000 if stage==1 else 1101-100*stage
    for hp,active in ((cutoff-1,False),(cutoff,True),(1000,True)):
        r=resolve(5100010+stage,hp_permille=hp)
        assert len(r)==2 and all(x['active']==active and x['percent']==15+3*(stage-1) for x in r)


@pytest.mark.parametrize('stage',range(1,7))
def test_out_of_turn_and_hp(stage):
    for hp,turn in product((800,801),(False,True)):
        r=resolve(5103420+stage,hp_permille=hp,out_of_turn=turn)
        assert r[0]['active']==(hp>=801 and turn)
        assert r[0]['percent']==10+2*(stage-1)


@pytest.mark.parametrize('sid,element',zip(range(1010,1016),('physical','fire','ice','acid','electric','water')))
def test_element_sets(sid,element):
    for e in ELEMENTS:
        r=resolve(s=sid,element=e)
        assert r[0]['active']==(e==element) and r[0]['percent']==20


def test_separate_channels_and_melee():
    r=resolve(5110106,1018,shielded=True)
    assert [(x['channel'],x['percent']) for x in r if x['active']]==[('behit_damage',-6),('behit_damage',-15),('accept_heal',15)]
    assert sum(x['percent'] for x in resolve(s=1019,melee=True) if x['active'])==36
    assert sum(x['percent'] for x in resolve(s=1019) if x['active'])==12


def test_compare_and_manual_effects_no_mutation():
    g=group(target_defense=0,count=2,before_context=context(5100011,1010),after_context=context(5110096,1010))
    original=deepcopy(g)
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,100),after=panel(110,100),hits=[g])
    assert r['effect_trace'][0]['before']['assumed_additive_damage_percent']==35
    assert r['effect_trace'][0]['after']['assumed_additive_damage_percent']==26
    assert r['expected_total']=={'before':D(406),'after':D(416)}
    assert g==original


def test_non_damage_channels_never_added_to_damage():
    g=group(target_defense=0,before_context=context(5110086,1018,shielded=True),after_context=context(5110106,1018,shielded=True))
    r=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(),after=panel(),hits=[g])
    assert r['difference']==0
    assert r['effect_trace'][0]['before']['assumed_additive_damage_percent']==0


@pytest.mark.parametrize('bad',[dict(weapon_skill_id=1001),dict(weapon_skill_id=None),dict(set_skill_id=5100011),dict(set_skill_id=1001),dict(weapon_skill_id=True),dict(revision='old'),dict(state=state(hp_permille=1001)),dict(state=state(out_of_turn=1)),dict(state=state(element='unknown'))])
def test_fail_closed(bad):
    with pytest.raises(ValueError):resolve_combat_effects(**(dict(revision=REVISION)|context()|bad))


def test_require_explicit_stacking_hypothesis():
    with pytest.raises(ValueError):compare_effect_scenarios(revision=REVISION,stacking_model='verified',before=panel(),after=panel(),hits=[])


def test_selection_binding_and_unconfirmed_set():
    engine=SimpleNamespace(identity=REFERENCE_SHA256,combat_weapon_skill=lambda uid:5100011,
        set_summary=lambda row: ([(7,3,3,'test')],0),set_effects=lambda:{7:(3,1010,'test')})
    row={'weapon':'w'}
    assert FormationLoadouts.combat_effect_selection(engine,row)=={'weapon_skill_id':5100011,'set_skill_id':1010}
    engine.set_summary=lambda row: ([],1)
    assert 'reason' in FormationLoadouts.combat_effect_selection(engine,row)
    engine.set_summary=lambda row: ([],0)
    engine.combat_weapon_skill=lambda uid:0
    assert FormationLoadouts.combat_effect_selection(engine,row)=={'weapon_skill_id':0,'set_skill_id':0}
    engine.identity='old'
    assert 'reason' in FormationLoadouts.combat_effect_selection(engine,row)


@pytest.mark.parametrize('stage',range(1,7))
def test_extended_weapon_conditions(stage):
    for hp in (749,750,999,1000):
        assert resolve(5105320+stage,hp_permille=hp)[0]['active']==(hp<750)
        assert resolve(5106320+stage,hp_permille=hp)[0]['active']==(hp==1000)
    for turn,element,shield,melee in product((False,True),ELEMENTS,(False,True),(False,True)):
        assert resolve(5104920+stage,out_of_turn=turn,element=element)[0]['active']==(turn and element=='acid')
        assert resolve(5106820+stage,out_of_turn=turn,element=element)[0]['active']==(turn and element=='fire')
        assert resolve(5106520+stage,shielded=shield)[0]['active']==shield
        r=resolve(5107320+stage,element=element,melee=melee)
        assert [x['active'] for x in r]==[element=='electric',melee]
        assert all(x['percent']==4+stage for x in r)
