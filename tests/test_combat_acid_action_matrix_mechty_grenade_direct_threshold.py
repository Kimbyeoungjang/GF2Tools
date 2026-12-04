"""Direct occurrence thresholds before support, with no provisional resource commit."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_acid_action_matrix_mechty_grenade_threshold import setup, execute, enable_threshold, NEW, GEO
from test_combat_acid_action_matrix_mechty_grenade_occurrence_threshold import enable_occurrences
from test_combat_acid_action_matrix_mechty_grenade_support_refresh import FLAG as REFRESH
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades

FLAG = 'assume_direct_threshold_before_existing_support'


@pytest.mark.parametrize('counter',[0,1,2])
@pytest.mark.parametrize('initial',[0,1,8,14,15])
@pytest.mark.parametrize('support_key',[False,True])
def test_direct_threshold_before_support(counter,initial,support_key):
    p,sid,ult,raw=setup(initial)
    p['klukai_resource'].update(initial_counter=counter,support_key=support_key)
    enable_occurrences(raw)
    raw['intra_grenade_acid'][FLAG]=True
    saved=deepcopy(p)
    result=execute(p,sid,ult)
    assert result['complete'] and saved==p
    del raw['intra_grenade_acid'][FLAG]
    baseline=execute(p,sid,ult)
    assert baseline['complete']
    for path,old in zip(result['paths'],baseline['paths']):
        a=path['actions'][0]; b=old['actions'][0]; h=a['hits'][-1]
        receipt=h['direct_threshold_before_support_research']
        n=min(15,initial+2+int(counter==2)) if initial else 0
        assert h['target_modifier_hypothesis']['strong_acid_stacks']==n
        assert h['predicted_damage']==int(Fraction(6500,200-n))
        assert h['predicted_damage']>=b['hits'][-1]['predicted_damage']
        assert a['hits'][:-1]==b['hits'][:-1]
        assert receipt['resource_events']==a['klukai_resource']['events'][:1]
        assert len(receipt['threshold_events'])==int(counter==2 and initial>0)
        assert a['klukai_resource']==b['klukai_resource']
        assert a['strong_acid']==b['strong_acid']
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']


@pytest.mark.parametrize('bad',[False,1,'no_refresh','no_threshold'])
def test_guard(bad):
    *_,raw=setup()
    if bad!='no_threshold': enable_threshold(raw)
    raw['intra_grenade_acid'][FLAG]=True
    if bad=='no_refresh': del raw['intra_grenade_acid'][REFRESH]
    elif bad!='no_threshold': raw['intra_grenade_acid'][FLAG]=bad
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)


def test_death_branch_and_other_target():
    p,sid,ult,raw=setup(8)
    p['klukai_resource'].update(initial_counter=2,support_key=True)
    p['klukai_resource']['strong_acid']['initial_stacks'].append(dict(target_id=2,stacks=3,duration=2))
    enable_occurrences(raw); raw['intra_grenade_acid'][FLAG]=True
    result=execute(p,sid,ult,hp=170,critical=None)
    assert result['complete'] and result['total_probability']=='1'
    for path in result['paths']:
        a=path['actions'][0]; h=a['hits'][-1]; r=h['direct_threshold_before_support_research']
        if a['hits'][0]['assumed_critical']:
            assert h['target_id']==2 and 1 not in r['stacks_after']
            assert h['target_modifier_hypothesis']['strong_acid_stacks']==6
        else:
            assert h['target_id']==1 and h['target_modifier_hypothesis']['strong_acid_stacks']==11
        assert all(e['cause']=='ally_acid_damage' for e in r['resource_events'])


def test_zero_primary_still_positive_area():
    p,sid,ult,raw=setup(8)
    p['klukai_resource'].update(initial_counter=2,support_key=True)
    enable_occurrences(raw); raw['intra_grenade_acid'][FLAG]=True
    result=execute(p,sid,ult,zero=True)
    assert result['complete']
    for path in result['paths']:
        a=path['actions'][0]; r=a['hits'][-1]['direct_threshold_before_support_research']
        assert a['hits'][0]['predicted_damage']==0
        assert len(r['resource_events'])==1
        assert r['stacks_after'][1]==9
