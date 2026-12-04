"""Rank-bound Klukai acid and drift observation contracts."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics


def calc(state,rank=6,mechanic='klukai_acid_observations'):
    return resolve_doll_mechanics(revision='1216453',doll_id=1052,rank=rank,mechanic=mechanic,state=state)['result']


def event(n,kind,**kw):
    return dict(event=kind,occurrence=n,isolated_observed=True,**kw)


def fixture(rank):
    gain = 1 if rank<2 else 2
    bid = 340701 if rank==0 else 340702 if rank<5 else 340703
    return dict(keys=[],events=[event(1,'toxic_grant',target_id=91,source_id=1,buff_id=bid),
        event(2,'acid_grant',target_id=91,source_id=2,trigger='own_active_damage',stacks_before=0,stacks_after=gain),
        event(3,'acid_grant',target_id=91,source_id=3,trigger='toxic_action_end',stacks_before=gain,stacks_after=gain+1),
        event(4,'acid_tick',target_id=91,action_id=1,attack='1000.125',stacks_observed=gain+1,raw_operands=[gain+1,0,0,0],observed_basis=None)])


@pytest.mark.parametrize('rank',range(7))
def test_acid(rank):
    s=fixture(rank)
    original=deepcopy(s)
    r=calc(s,rank)
    stacks=2 if rank<2 else 3
    assert r['acid_stacks']=={91:stacks}
    d=r['events'][-1]['detail']
    assert d['models']['display']['exact_permille']==str(stacks*120)
    assert d['models']['display']==d['models']['raw']
    assert not r['damage_scoring'] and s==original


@pytest.mark.parametrize('rank',range(7))
def test_cap(rank):
    cap=10 if rank<2 else 15
    gain=1 if rank<2 else 2
    es=[]
    before=0
    for n in range(1,20):
        after=min(cap,before+gain)
        es.append(event(n,'acid_grant',target_id=91,source_id=n,trigger='ally_acid_damage',stacks_before=before,stacks_after=after))
        before=after
    assert calc(dict(keys=[],events=es),rank)['acid_stacks']=={91:cap}


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('trigger',['death','forced'])
def test_burst(rank,trigger):
    s=fixture(rank)
    sid=None if trigger=='death' else 10520702 if rank<5 else 10520703
    s['events'].append(event(5,'toxic_burst',target_id=91,source_id=5,trigger=trigger,skill_id=sid,attack=1000,
        candidates=[dict(target_id=91,distance=0),dict(target_id=92,distance=3),dict(target_id=93,distance=4)],
        hits=[dict(target_id=92,observed_basis=800 if rank>=5 else 600)]))
    if rank==0 and trigger=='forced':
        with pytest.raises(ValueError):
            calc(s,rank)
        return
    r=calc(s,rank)
    d=r['events'][-1]['detail']
    assert d['radius']==(4 if rank>=5 else 3) and d['observed_hits'][0]['exact_error']=='0'
    assert (91 in r['toxic_targets'])==(trigger=='forced')
    assert (91 in r['acid_stacks'])==(trigger=='forced')


@pytest.mark.parametrize('field,value',[('stacks_observed',1),('raw_operands',[1,2,3]),('raw_operands',[True,0,0,0]),('attack',0),('isolated_observed',False)])
def test_bad_tick(field,value):
    s=fixture(6)
    s['events'][-1][field]=value
    with pytest.raises(ValueError):
        calc(s)


def test_raw_mismatch():
    s=fixture(6)
    s['events'][-1].update(raw_operands=[3,1,2,3],observed_basis='360.045')
    d=calc(s)['events'][-1]['detail']
    assert d['models']['display']['exact_error']=='0'
    assert d['models']['raw']['exact_permille']=='510'
    assert d['models']['raw']['exact_error']!='0'
    assert not d['raw_operand_mapping_confirmed']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('narrowed',[False,True])
@pytest.mark.parametrize('hits,kills,boss',[(1,0,False),(2,2,False),(1,0,True),(5,0,False)])
def test_drift(rank,narrowed,hits,kills,boss):
    sid=10520401 if rank<3 else 10520402 if rank<6 else 10520403
    d=calc(dict(keys=[205202]+([205205] if narrowed else []),skill_id=sid+10*narrowed,hit_count=hits,kill_count=kills,boss_hit=boss,recast_used=False),rank,'klukai_drift_observations')
    assert d['nominal_width']==(3 if narrowed else 7 if rank==6 else 5)
    assert d['recast_eligible']==(kills>=2 if rank<3 else hits>=2 or boss)
    assert d['single_target_key_bonus_percent']==(30 if hits==1 else 0)
    assert d['narrowed_bonus_percent']==((40 if rank==6 else 20) if narrowed else 0)
    assert not d['raw_variant_selection_confirmed']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('counter',range(3))
def test_resources(rank,counter):
    expected=max(0,3-(1 if rank<2 else 2)*(counter==2))
    s=dict(keys=[],initial_counter=counter,initial_cooldown=3,events=[event(1,'ally_acid_damage',source_id=1,observed_gain=1,counter_after=(counter+1)%3,cooldown_after=expected)])
    r=calc(s,rank,'klukai_resource_observations')
    assert r['events'][0]['counter_error']==0 and r['events'][0]['cooldown_error']==0


def test_observed_resource_disagreement():
    s=dict(keys=[205201,205204],initial_counter=2,initial_cooldown=5,events=[
        event(1,'single_enemy_turn_start',source_id=1,observed_gain=2,counter_after=1,cooldown_after=4),
        event(2,'ally_support_attack',source_id=2,observed_gain=1,counter_after=2,cooldown_after=4)])
    r=calc(s,6,'klukai_resource_observations')
    assert r['events'][0]['cooldown_error']==1 and r['events'][1]['cooldown_before']==4


def test_provider_death():
    s=fixture(6)
    s['events'].append(event(5,'provider_death'))
    r=calc(s)
    assert not r['provider_alive'] and not r['toxic_targets'] and not r['acid_stacks']
    s['events'].append(event(6,'provider_death'))
    with pytest.raises(ValueError):
        calc(s)


def test_target_separation_and_expiration():
    s=fixture(6)
    s['events'] += [event(5,'acid_grant',target_id=92,source_id=2,trigger='own_active_damage',stacks_before=0,stacks_after=2),
                    event(6,'remove',target_id=91,effect='acid',reason='expired')]
    assert calc(s)['acid_stacks']=={92:2}
    s['events'][-1]['reason']='purified'
    with pytest.raises(ValueError):
        calc(s)


def test_duplicate_grant():
    s=fixture(6)
    s['events'].append(event(5,'acid_grant',target_id=91,source_id=2,trigger='own_active_damage',stacks_before=3,stacks_after=5))
    with pytest.raises(ValueError):
        calc(s)


def test_narrowed_requires_key():
    s=dict(keys=[],skill_id=10520413,hit_count=1,kill_count=0,boss_hit=True,recast_used=False)
    with pytest.raises(ValueError):
        calc(s,6,'klukai_drift_observations')
    s.update(keys=[205205],recast_used=True)
    assert not calc(s,6,'klukai_drift_observations')['recast_eligible']
