"""Observed imprint, summon health and overflow damage continuity."""
from fractions import Fraction

import pytest
from test_combat_springfield_direct import scenario
from test_combat_springfield_eagle import sample, renumber
from test_combat_springfield_cycle import scenario as cycle
from test_combat_springfield_talis import run


def imprint_sample(rank=6, start=1):
    s = scenario(rank, mode='basic', keys=(901047,))
    s['ally_stability'][0]['before'] = start
    s['events'].insert(0, dict(event='talis', receipt=dict(event='turn_start', turn=1)))
    s['events'].insert(1, dict(event='imprint_grant', instance_id=81, buff_id=301901, isolated_observed=True))
    s['events'].insert(-1, dict(event='imprint_recover', instance_id=81, buff_id=301901, action_id=1, before=start, after=min(10,start+2), isolated_observed=True))
    return renumber(s)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('start',[0,1,8,9])
def test_imprint(rank,start):
    r=run(rank,imprint_sample(rank,start),'cycle')
    assert r['final_ally_stability']['1']['value']==min(10,start+2)
    assert r['observations'][-2]['imprint']['candidate_error']==0
    assert r['imprint_active_instance_id']==81


@pytest.mark.parametrize('field,value',[('instance_id',82),('buff_id',301902),('action_id',2),('before',2),('after',0),('isolated_observed',False)])
def test_imprint_invalid(field,value):
    s=imprint_sample()
    s['events'][-2][field]=value
    with pytest.raises(ValueError):
        run(6,s,'cycle')


def test_imprint_requires_key_and_missing_stability():
    for s in (imprint_sample(start=10),imprint_sample()):
        if s['ally_stability'][0]['before']!=10:
            s['key_ids']=[]
        with pytest.raises(ValueError):
            run(6,s,'cycle')


def test_imprint_remove_duplicate_and_insight():
    s=imprint_sample()
    s['events'].insert(2,dict(event='insight_grant',buff_id=301502,isolated_observed=True))
    s['events'].append(dict(event='imprint_remove',instance_id=81,buff_id=301901,isolated_observed=True))
    r=run(6,renumber(s),'cycle')
    assert r['imprint_active_instance_id'] is None and r['insight_active']
    s['events'].append(dict(s['events'][-1]))
    with pytest.raises(ValueError):
        run(6,renumber(s),'cycle')


def health(before=None,maximum=None,after=1500,cap=2000):
    return dict(event='eagle_hp_state',instance_id=8,hp_before=before,max_hp_before=maximum,hp_after=after,max_hp_after=cap,isolated_observed=True)


@pytest.mark.parametrize('cap',[1000,2000,3000])
@pytest.mark.parametrize('tracked',[True,False])
def test_eagle_health(cap,tracked):
    s=sample(tracked=tracked)
    s['events'].insert(-1,health(after=1000,cap=cap))
    s['events'][-1].update(summon_max_hp=cap,damage_basis_observed=cap*(95 if tracked else 65)//100)
    r=run(6,renumber(s),'cycle')
    assert r['eagle']['health']==dict(hp='1000',max_hp=str(cap))
    assert r['observations'][-1]['eagle']['exact_damage_basis_error']=='0'


@pytest.mark.parametrize('before,maximum,after,cap',[(1499,2000,1000,2000),(1500,2001,1000,2000),(1500,2000,2001,2000),(1500,2000,0,2000),(1500,2000,1000,3000)])
def test_eagle_health_conflict(before,maximum,after,cap):
    s=sample()
    s['events'][-1:-1]=[health(),health(before,maximum,after,cap)]
    with pytest.raises(ValueError):
        run(6,renumber(s),'cycle')


def test_eagle_death_remove():
    s=sample()
    s['events'][-1:]=[health(),health(1500,2000,0),dict(event='eagle_remove',instance_id=8,isolated_observed=True)]
    r=run(6,renumber(s),'cycle')
    assert r['eagle']['health'] is None and r['eagle']['active_instance_id'] is None


def damage(recipient=2,instance=9,element='water',mode='external',hit=123,target=91):
    return dict(event='overflow_damage',recipient_id=recipient,instance_id=instance,target_id=target,element=element,source_kind=mode,hit_id=hit,base_damage=1000,observed_damage=1100,isolated_observed=True)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('element',['water','physical','ice','acid','fire','electric'])
def test_overflow_damage(rank,element):
    s=cycle(rank)
    s['events'].insert(7,damage(element=element))
    r=run(rank,renumber(s),'cycle')['observations'][7]['overflow_damage']
    expected=Fraction(1000)*(1+(Fraction(10,3) if rank==0 else 10)/100) if element=='water' else Fraction(1000)
    assert Fraction(r['models']['display_continuous']['exact_damage_candidate'])==expected
    assert not r['source_identity_verified']


@pytest.mark.parametrize('field,value',[('recipient_id',1),('instance_id',8),('target_id',2),('source_kind','direct'),('element','unknown'),('base_damage',-1),('isolated_observed',False)])
def test_overflow_invalid(field,value):
    s=cycle(6)
    d=damage()
    d[field]=value
    s['events'].insert(7,d)
    with pytest.raises(ValueError):
        run(6,renumber(s),'cycle')


def test_overflow_lifecycle():
    for position in (5,14):
        s=cycle(6)
        s['events'].insert(position,damage())
        with pytest.raises(ValueError):
            run(6,renumber(s),'cycle')
    s=cycle(6)
    s['events'][7:7]=[damage(),damage()]
    with pytest.raises(ValueError):
        run(6,renumber(s),'cycle')


def test_direct_overflow_link():
    s=scenario(6,mode='info')
    c=cycle(6)
    receipt=dict(c['events'][6]['receipt'],hp_before=2500,hp_after=2650,max_hp=3000,record_after=150)
    s['events'][:0]=[dict(event='overflow_grant',recipient_id=1,instance_id=9,isolated_observed=True),dict(event='overflow',recipient_id=1,instance_id=9,receipt=receipt)]
    s['events'].insert(4,damage(recipient=1,mode='direct',hit=4))
    r=run(6,renumber(s),'cycle')['observations'][4]['overflow_damage']
    assert r['source_identity_verified'] and r['models']['display_whole_steps']['exact_signed_error']=='0'
    s['events'][4]['element']='physical'
    with pytest.raises(ValueError):
        run(6,s,'cycle')
