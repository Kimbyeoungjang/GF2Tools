"""Opt-in Peritya leap target-local debuff snapshots, without score changes."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_peritya_spatial import configure, execute
from test_combat_acid_action_matrix_toxic import run, chain, event
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_support import P


def enable(p, counts=(0,0,0)):
    p['peritya_support']['debuff_state'] = dict(other_counts=[dict(target_id=i,count=n) for i,n in enumerate(counts,1)],
        assume_action_start_snapshot=True,assume_each_tracked_effect_once=True,
        assume_other_counts_static_exclude_tracked=True,assume_base_and_terms_exclude_debuff_bonus=True)
    return p


def support_hits(m):
    return m['paths'][0]['actions'][0]['hits'][1:]


@pytest.mark.parametrize('counts,expected', [((0,0,0),(65,65)),((0,1,4),(67,75)),((0,5,64),(77,77))])
def test_target_local_cap_and_movement(counts,expected):
    p,sid,g=configure(leap=True,used=2)
    enable(p,counts)
    before=deepcopy(p)
    m=execute(p,sid)
    assert m['complete'] and p==before
    hits=support_hits(m)
    assert tuple(h['predicted_damage'] for h in hits)==expected
    assert [h['target_modifier_hypothesis']['peritya_debuff_count'] for h in hits]==list(counts[1:])
    assert [h['target_modifier_hypothesis']['peritya_debuff_bonus_permille'] for h in hits]==[min(n,5)*50 for n in counts[1:]]
    assert m['paths'][0]['actions'][0]['peritya_support']['nominal_gain']==3


def test_tracked_stacks_count_as_one_each_and_precast_snapshot():
    p,sid,g=configure(leap=True,used=2)
    enable(p)
    acid=p['klukai_resource']['strong_acid']
    acid['initial_stacks']=[dict(target_id=2,stacks=15,duration=2)]
    acid['toxic_lifecycle']['initial_durations']=[dict(target_id=2,duration=2)]
    rr=[condition(i,attack=100) for i in (1,2,222,223)]
    m=model(run(p,rr=rr,slots=((1,sid,1),(1,P,3)),ch=chain(active=(2,),damages=())))
    assert m['complete']
    hits=support_hits(m)
    assert [h['target_modifier_hypothesis']['peritya_debuff_count'] for h in hits]==[2,0]
    assert [h['predicted_damage'] for h in hits]==[70,65]


def test_active_acid_uses_updated_snapshot_and_physical_support_excluded():
    p,sid,g=configure(leap=True,used=0)
    enable(p,(0,3,0))
    m=model(run(p,rr=[condition(i,attack=100) for i in (1,2,202)],slots=((1,sid,1),(1,P,2))))
    assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['hits'][1]['predicted_damage']==65
    assert 'peritya_debuff_bonus_permille' not in a['hits'][1]['target_modifier_hypothesis']
    mod=b['hits'][0]['target_modifier_hypothesis']
    assert mod['peritya_debuff_count']==5 # three external effects plus acid and toxic


@pytest.mark.parametrize('bad',['no_leap','duplicate','missing','negative','bool','flag','unknown'])
def test_invalid_inputs(bad):
    p,sid,g=configure(leap=bad!='no_leap',used=2)
    enable(p)
    d=p['peritya_support']['debuff_state']
    if bad=='duplicate': d['other_counts'][1]['target_id']=1
    if bad=='missing': d['other_counts'].pop()
    if bad=='negative': d['other_counts'][0]['count']=-1
    if bad=='bool': d['other_counts'][0]['count']=True
    if bad=='flag': d['assume_each_tracked_effect_once']=False
    if bad=='unknown': d['other_counts'][0]['target_id']=999
    with pytest.raises(ValueError): execute(p,sid)


@pytest.mark.parametrize('mode,expected', [('expiry',0),('cleanse',1),('provider_death',0)])
def test_lifecycle_changes_next_active(mode,expected):
    from test_combat_acid_action_matrix_removal import removal, event as removal_event
    p,sid,g=configure(leap=True,used=0)
    enable(p)
    a=p['klukai_resource']['strong_acid']
    a['initial_stacks']=[dict(target_id=3,stacks=2,duration=1)]
    a['toxic_lifecycle']['initial_durations']=[dict(target_id=3,duration=1)]
    if mode=='expiry':
        a['boundaries']=[event(2,3,1)]
    else:
        removal(p)
        a['boundaries']=[removal_event(mode,tid=3)]
    m=model(run(p,rr=[condition(i,attack=100) for i in (1,2,202)],slots=((1,sid,1),(2,P,3)),ch=chain(active=(3,),damages=())))
    assert m['complete']
    assert m['paths'][0]['actions'][1]['hits'][0]['target_modifier_hypothesis']['peritya_debuff_count']==expected
