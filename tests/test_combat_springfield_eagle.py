"""Leap summon, Wet and observed peck continuity."""
import pytest
from test_combat_springfield_direct import scenario
from test_combat_springfield_talis import run, attack


def renumber(s):
    for i,e in enumerate(s['events'],1):
        e['occurrence']=i
    return s


def sample(rank=6, stacks=3, tracked=True, trigger='provider_end'):
    s=scenario(rank,keys=(921047,))
    s['events'].insert(0,dict(event='talis',receipt=dict(event='turn_start',turn=1)))
    s['events'].insert(3,dict(event='talis',receipt=dict(event='summon',instance_id=7,target_id=91,distance=9,duration=2 if rank<5 else 3,isolated_observed=True)))
    s['events'].insert(-1,dict(event='eagle_summon',instance_id=8,action_id=1,summon_id=10470908,isolated_observed=True))
    target=91 if tracked else 92
    for i in range(stacks):
        s['events'].append(dict(event='eagle_wet',instance_id=8,target_id=target,wet_before=i,wet_after=i+1,source_kind='allied_summon',source_instance_id=9,hit_id=100+i,element='water',isolated_observed=True))
    s['events'].append(dict(event='eagle_peck',instance_id=8,target_id=target,wet_before=stacks,wet_after=0,trigger=trigger,trigger_id=1,enemy_actor_id=None if trigger=='provider_end' else target,eligible_enemies=[dict(target_id=target,distance=2),dict(target_id=93,distance=3)] if trigger=='provider_end' else None,complete_candidates_observed=trigger=='provider_end',summon_max_hp=2000,damage_basis_observed=(800 if tracked else 500)*2+100*stacks,stability_before=5,stability_after=3,isolated_observed=True))
    return renumber(s)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('tracked',[True,False])
@pytest.mark.parametrize('stacks',[0,1,3])
def test_peck(rank,tracked,stacks):
    r=run(rank,sample(rank,stacks,tracked),'cycle')
    p=r['observations'][-1]['eagle']
    assert p['exact_damage_basis_error']=='0'
    assert p['coefficient_permille']==(800 if tracked else 500)+50*stacks
    assert p['wet_consumed']==stacks and p['stability_candidate_error']==0
    assert r['eagle']['wet_by_target'][str(p['target_id'])]==0


@pytest.mark.parametrize('field,value',[('instance_id',7),('wet_before',4),('wet_after',1),('trigger_id',2),('enemy_actor_id',91),('summon_max_hp',0),('complete_candidates_observed',False),('eligible_enemies',[dict(target_id=91,distance=2),dict(target_id=92,distance=1)]),('isolated_observed',1)])
def test_invalid_peck(field,value):
    s=sample()
    s['events'][-1][field]=value
    with pytest.raises(ValueError):
        run(6,s,'cycle')


@pytest.mark.parametrize('field,value',[('source_instance_id',8),('source_kind','talis'),('source_instance_id',7),('element','ice'),('wet_after',4),('isolated_observed',False)])
def test_invalid_gain(field,value):
    s=sample()
    s['events'][-2][field]=value
    with pytest.raises(ValueError):
        run(6,s,'cycle')


def test_enemy_end():
    s=sample(trigger='enemy_end')
    assert run(6,s,'cycle')['observations'][-1]['eagle']['tracked']
    s['events'][-1]['enemy_actor_id']=92
    with pytest.raises(ValueError):
        run(6,s,'cycle')


def test_talis_wet():
    s=sample(stacks=1)
    a=attack(6)
    del a['occurrence']
    a.update(hp_before=1000)
    s['events'].insert(-2,dict(event='talis',receipt=a))
    renumber(s)
    s['events'][-2].update(source_kind='talis',source_instance_id=7,hit_id=s['events'][-3]['occurrence'])
    assert run(6,s,'cycle')['observations'][-2]['eagle']['external_source_verified']
    s['events'][-2]['hit_id']=1
    with pytest.raises(ValueError):
        run(6,s,'cycle')


def test_removed_and_duplicate():
    s=sample()
    s['events'].append(dict(s['events'][-1],wet_before=0,damage_basis_observed=1600))
    with pytest.raises(ValueError):
        run(6,renumber(s),'cycle')
    s=sample()
    s['events'].insert(-1,dict(event='eagle_remove',instance_id=8,isolated_observed=True))
    with pytest.raises(ValueError):
        run(6,renumber(s),'cycle')


def test_key_and_sync():
    s=sample()
    s['key_ids']=[]
    with pytest.raises(ValueError):
        run(6,s,'cycle')
    s=sample()
    s['events'].insert(-1,dict(event='eagle_wet_sync',instance_id=8,target_id=91,wet_before=3,wet_after=1,isolated_observed=True))
    s['events'][-1].update(wet_before=1,damage_basis_observed=1700)
    assert run(6,renumber(s),'cycle')['observations'][-1]['eagle']['exact_damage_basis_error']=='0'


@pytest.mark.parametrize('source,mode',[(8,'eagle'),(9,'allied_summon')])
@pytest.mark.parametrize('base,observed',[(100,150),(101,151),(0,0)])
def test_summon_bonus(source,mode,base,observed):
    from fractions import Fraction
    s=sample()
    event=dict(event='eagle_summon_bonus',instance_id=8,source_instance_id=source,hit_id=999,source_kind=mode,base_damage=base,observed_damage=observed,isolated_observed=True)
    s['events'].append(event)
    row=run(6,renumber(s),'cycle')['observations'][-1]['eagle']
    assert Fraction(row['exact_candidate_error'])==observed-Fraction(base*3,2)
    s['events'].append(dict(event))
    with pytest.raises(ValueError):
        run(6,renumber(s),'cycle')


def test_target_independence_and_raw_cap():
    s=sample(stacks=1)
    s['events'].insert(-1,dict(event='eagle_wet',instance_id=8,target_id=92,wet_before=99,wet_after=99,source_kind='allied_summon',source_instance_id=9,hit_id=101,element='water',isolated_observed=True))
    result=run(6,renumber(s),'cycle')
    assert result['eagle']['wet_by_target']=={'91':0,'92':99}


def test_duplicate_wet_hit():
    s=sample(stacks=1)
    s['events'].insert(-1,dict(s['events'][-2],wet_before=1,wet_after=2))
    s['events'][-1]['wet_before']=2
    with pytest.raises(ValueError):
        run(6,renumber(s),'cycle')
