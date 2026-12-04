"""Source-bound Springfield overheal observations, exact rational candidates."""
from copy import deepcopy
from fractions import Fraction as F

import pytest

from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics


def scenario(rank, overflow=100, *, record=0, attack=1000):
    sid,bid = (10470701,104707011) if rank==0 else (10470702,104707021)
    e=dict(occurrence=1,trigger='after_skill',isolated_heal_observed=True,effective_healer_attack=attack,
           hp_before=900,hp_after=1000,max_hp=1000,heal_offered=100+overflow,record_before=record,
           record_after=record+overflow,display_attack_basis=attack,raw_attack_operand=attack,
           raw_record_operand=record+overflow,observed_bonus_percent=0)
    return dict(skill_id=sid,buff_id=bid,provider_id=1,recipient_id=2,instance_id=3,events=[e])


def run(rank,state):
    return resolve_doll_mechanics(revision='1216453',doll_id=1047,rank=rank,mechanic='springfield_overflow_observations',state=state)['result']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('overflow',[0,1,15,100,525,1050,1500])
def test_overflow_candidates(rank,overflow):
    s=scenario(rank,overflow); original=deepcopy(s); r=run(rank,s); row=r['observations'][0]; cap=35 if rank==0 else 70
    expected=min(cap,F(overflow,15)); assert F(row['models']['display_continuous']['exact_percent'])==expected
    assert F(row['models']['raw_formula']['exact_percent'])==expected
    assert F(row['models']['display_whole_steps']['exact_percent'])==min(cap,overflow//15)
    assert F(row['exact_nominal_heal'])==(50 if rank==0 else 150)
    assert F(row['exact_heal_overflow'])==overflow and F(row['exact_record_change_minus_overflow'])==0
    assert s==original and not r['automatic_activation'] and not r['damage_scoring']


def test_distinct_record_and_raw_basis():
    s=scenario(1,100); e=s['events'][0]; e.update(record_after=110,raw_record_operand=60,raw_attack_operand=2000,observed_bonus_percent=2)
    r=run(1,s)['observations'][0]; assert r['exact_record_change_minus_overflow']=='10'
    assert r['models']['display_continuous']['exact_percent']=='22/3'
    assert r['models']['raw_formula']==dict(exact_percent='2',exact_signed_error='0')


def test_continuity_and_missing_raw():
    s=scenario(6,15); e=deepcopy(s['events'][0]);e.update(occurrence=2,record_before=15,record_after=30,raw_record_operand=None,raw_attack_operand=None,observed_bonus_percent=None)
    s['events'].append(e); r=run(6,s)['observations'][1]
    assert r['models']==dict(display_continuous=dict(exact_percent='2',exact_signed_error=None),display_whole_steps=dict(exact_percent='2',exact_signed_error=None))
    e['record_before']=0
    with pytest.raises(ValueError,match='불연속'):run(6,s)


@pytest.mark.parametrize('patch',[dict(hp_after=999),dict(hp_before=0),dict(hp_before=1001),dict(max_hp=0),dict(heal_offered=-1),dict(record_after=-1),dict(record_before=999),dict(display_attack_basis=0),dict(raw_attack_operand=0),dict(raw_attack_operand=None),dict(raw_record_operand=True),dict(observed_bonus_percent=-1),dict(isolated_heal_observed=1),dict(trigger='unknown'),dict(occurrence=True)])
def test_invalid_observation(patch):
    s=scenario(1);s['events'][0].update(patch)
    with pytest.raises(ValueError):run(1,s)


@pytest.mark.parametrize('patch',[dict(skill_id=10470701),dict(buff_id=104707011),dict(recipient_id=0),dict(instance_id=True),dict(events=[])])
def test_rank_and_shape(patch):
    with pytest.raises(ValueError):run(1,scenario(1)|patch)
