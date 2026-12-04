"""Occurrence-local resource thresholds share the authoritative commit classifier."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_grenade_threshold import setup, execute, enable_threshold, NEW, GEO
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades
from gfl2tool.services.doll_combat.acid_matrix_skill_policy import _grenade_resource_causes

FLAG = 'assume_threshold_grants_before_next_occurrence'


def enable_occurrences(raw):
    enable_threshold(raw)
    opts=raw['intra_grenade_acid']
    del opts[NEW]
    opts[FLAG]=True


@pytest.mark.parametrize('counter',[0,1,2])
@pytest.mark.parametrize('support_key',[False,True])
@pytest.mark.parametrize('initial',[0,1,14,15])
def test_occurrence_commit_matches_and_timing(counter,support_key,initial):
    p,sid,ult,raw=setup(initial)
    p['klukai_resource'].update(initial_counter=counter,support_key=support_key)
    enable_occurrences(raw)
    saved=deepcopy(p)
    result=execute(p,sid,ult)
    assert result['complete'] and p==saved
    for path in result['paths']:
        a=path['actions'][0]; g=a['mechty_grenades']; prefix=g['direct_acid_prefix_research']
        counts=prefix['before_grenades']; all_events=list(prefix['prefix_resource_events'])
        running=all_events[-1]['counter_after'] if all_events else counter
        for e in g['events']:
            for hit in e['hits']:
                assert hit['formula_research']['strong_acid_defense']['stacks']==counts.get(hit['target_id'],0)
            for stage in ('grenade','support'):
                receipt=e[stage+'_threshold_research']
                if stage=='support':
                    for hit in e['support']['hits']:
                        assert hit['formula_research']['strong_acid_defense']['stacks']==counts.get(hit['target_id'],0)
                assert receipt['counter_before']==running
                running=receipt['counter_after']
                all_events.extend(receipt['resource_events'])
                source='mechty_grenade_acid_damage' if stage=='grenade' else 'mechty_grenade_acid_support_damage'
                for grant in e['intra_grenade_acid_grants']:
                    if grant['source']==source:
                        assert grant['stacks_before']==counts[grant['target_id']]
                        counts=dict(counts); counts[grant['target_id']]=grant['stacks_after']
                for grant in receipt['threshold_events']:
                    assert grant['stacks_before']==counts[grant['target_id']]
                    counts=dict(counts); counts[grant['target_id']]=min(15,counts[grant['target_id']]+1)
                assert counts==receipt['stacks_after']
        assert all_events==a['klukai_resource']['events']
        assert running==a['klukai_resource']['counter_after']
        assert counts==a['strong_acid']['stacks_after']
        assert not g['intra_grenade_acid_research']['grenade_threshold_grants_deferred']
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']


@pytest.mark.parametrize('skill,positive,key,expected',[(102108011,True,False,[]),(102108011,True,True,['ally_support_key']),(102109081,True,False,['ally_acid_support_damage']),(102109081,True,True,['ally_acid_support_damage','ally_support_key']),(102109081,False,True,[])])
def test_shared_support_occurrence_classification(skill,positive,key,expected):
    event=dict(acid_occurrence_positive=positive,support=dict(skill_id=skill,hits=[dict(assumed_damage=int(positive)),dict(assumed_damage=int(positive))]))
    assert _grenade_resource_causes(dict(support_key=key),event,'support')==expected
    assert _grenade_resource_causes(dict(support_key=key),event,'grenade')==(['ally_acid_damage'] if positive else [])


@pytest.mark.parametrize('bad',[False,1,'both'])
def test_guard(bad):
    *_,raw=setup(); enable_occurrences(raw)
    if bad=='both': raw['intra_grenade_acid'][NEW]=True
    else: raw['intra_grenade_acid'][FLAG]=bad
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)


def test_death_prunes_threshold_and_probability_branches():
    p,sid,ult,raw=setup(8); enable_occurrences(raw)
    p['klukai_resource'].update(initial_counter=2,support_key=True)
    result=execute(p,sid,ult,hp=190,critical=None)
    assert result['complete'] and result['total_probability']=='1'
    for path in result['paths']:
        a=path['actions'][0]; g=a['mechty_grenades']; events=list(g['direct_acid_prefix_research']['prefix_resource_events'])
        for e in g['events']:
            for stage in ('grenade','support'):
                receipt=e[stage+'_threshold_research']; events.extend(receipt['resource_events'])
                assert all(t['target_id'] in receipt['stacks_after'] for t in receipt['threshold_events'])
        assert events==a['klukai_resource']['events']
        assert all(tid in path['projected_strong_acid_stacks'] for tid in g['intra_grenade_acid_research']['provisional_stacks_after'])
