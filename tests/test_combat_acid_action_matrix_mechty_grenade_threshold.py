"""Prefix resource thresholds alter provisional damage, not committed counters."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_grenade_support_refresh import setup, execute
from test_combat_acid_action_matrix_mechty_grenade_intra_acid import GEO
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades
from gfl2tool.services.doll_combat.acid_matrix_skill_policy import _strong_acid_threshold_grants

OLD = 'assume_direct_grants_before_grenades_threshold_deferred'
NEW = 'assume_direct_and_prefix_threshold_grants_before_grenades'


def enable_threshold(raw):
    opts = raw['intra_grenade_acid']
    del opts[OLD]
    opts[NEW] = True


@pytest.mark.parametrize('counter',[0,1,2])
@pytest.mark.parametrize('support_key',[False,True])
@pytest.mark.parametrize('initial',[0,1,14,15])
def test_prefix_threshold(counter,support_key,initial):
    p,sid,ult,raw=setup(initial)
    p['klukai_resource'].update(initial_counter=counter,support_key=support_key)
    enable_threshold(raw)
    saved=deepcopy(p)
    result=execute(p,sid,ult)
    assert result['complete'] and p==saved
    opts=raw['intra_grenade_acid']
    del opts[NEW]
    opts[OLD]=True
    baseline=execute(p,sid,ult)
    assert baseline['complete']
    for x,y in zip(result['paths'],baseline['paths']):
        a,b=x['actions'][0],y['actions'][0]
        prefix=a['mechty_grenades']['direct_acid_prefix_research']
        events=a['klukai_resource']['events']
        pre=[e for e in events if 'grenade_index' not in e]
        assert prefix['prefix_resource_events']==pre
        threshold=(counter+len(pre))//3
        stacks=min(15,initial+2+threshold) if initial else 0
        assert prefix['before_grenades']==({1:stacks} if stacks else {})
        assert len(prefix['prefix_threshold_events'])==threshold*bool(initial)
        assert a['mechty_grenades']['events'][0]['hits'][0]['formula_research']['strong_acid_defense']['stacks']==stacks
        assert prefix['grenade_threshold_grants_deferred'] and not prefix['threshold_grants_deferred']
        assert a['hits']==b['hits']
        assert a['klukai_resource']==b['klukai_resource']
        assert x['projected_strong_acid_stacks']==y['projected_strong_acid_stacks']
        assert x['projected_strong_acid_durations']==y['projected_strong_acid_durations']
        assert x['predicted_damage']==x['effective_hp_loss']+x['overkill']


@pytest.mark.parametrize('rank',[0,1,2,6])
def test_threshold_shared_rule(rank):
    cfg=dict(cap=15 if rank>=2 else 10,nominal_duration=2,threshold_grants=rank>=2)
    initial={1:1,2:cfg['cap']}
    counts,events=_strong_acid_threshold_grants(cfg,initial,[dict(thresholds=0),dict(thresholds=2)])
    assert counts=={1:3 if rank>=2 else 1,2:cfg['cap']}
    assert len(events)==(4 if rank>=2 else 0)
    assert initial[1]==1
    assert _strong_acid_threshold_grants(cfg,{},[dict(thresholds=1)])==({},[])


@pytest.mark.parametrize('bad',[False,1,'both'])
def test_config_guard(bad):
    *_,raw=setup()
    enable_threshold(raw)
    if bad=='both':
        raw['intra_grenade_acid'][OLD]=True
    else:
        raw['intra_grenade_acid'][NEW]=bad
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)


def test_critical_death_prefix_branch():
    p,sid,ult,raw=setup(8)
    p['klukai_resource']['initial_counter']=2
    enable_threshold(raw)
    result=execute(p,sid,ult,hp=190,critical=None)
    assert result['complete'] and result['total_probability']=='1'
    for path in result['paths']:
        a=path['actions'][0]
        prefix=a['mechty_grenades']['direct_acid_prefix_research']
        if a['hits'][0]['assumed_critical']:
            assert 1 not in prefix['before_grenades']
            assert not prefix['prefix_threshold_events']
        else:
            assert prefix['before_grenades'][1]==11
