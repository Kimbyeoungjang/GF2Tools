"""Klukai passive/Tusk chronology and precision damage receipts."""
from copy import deepcopy
import pytest

from test_combat_klukai_acid import calc, event, fixture


def passive(rank=6, leap=True):
    acid = fixture(rank)
    acid['keys'] = [921052] if leap else []
    for r in acid['events']:
        r['occurrence'] += 10
    events = []
    if rank>=2:
        events.append(event(1,'battle_start',source_id=1,skill_id=None,zeal_after=3))
    events.append(event(2,'own_active_damage',source_id=2,skill_id=10520501 if rank<4 else 10520502,zeal_after=0 if rank<2 else 4))
    if rank<2:
        events.append(event(3,'skill_end',source_id=2,skill_id=10520501,zeal_after=1))
    if leap:
        events.extend([event(15,'tusk_counter',source_occurrence=14,counter_after=1),
            event(16,'tusk_attack',source_occurrence=2,child_skill_id=105209081,attack='1000.125',counter_observed=1,
                  candidates=[dict(target_id=i,distance=d) for i,d in [(91,2),(92,3),(93,4),(94,4)]],
                  hits=[dict(target_id=i,observed_basis='1100.1375') for i in (91,92,94)])])
    return dict(acid=acid,initial_zeal=0,initial_tusk_counter=0,events=events)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('leap',[False,True])
def test_passive(rank,leap):
    s=passive(rank,leap)
    original=deepcopy(s)
    r=calc(s,rank,'klukai_passive_observations')
    zeal=1 if rank<2 else 4
    assert r['final_zeal']==zeal and r['acid_damage_bonus_percent']==zeal*5
    assert r['zeal_cap']==(8 if rank<2 else 12)
    d=r['acid_tick_projections'][0]
    assert d['leap_display_candidate']['exact_permille']==str((120+10*zeal*leap)*(2 if rank<2 else 3))
    assert not d['outgoing_bonus_applied'] and s==original
    if leap:
        assert r['final_tusk_counter']==1
        assert all(h['exact_error']=='0' for h in r['events'][-1]['detail']['hits'])


@pytest.mark.parametrize('rank',range(7))
def test_zeal_cap(rank):
    s=passive(rank,False)
    s['acid']['events']=[]
    s['events']=[]
    cap=8 if rank<2 else 12
    s['initial_zeal']=cap-1
    for n in range(1,4):
        s['events'].append(event(n,'skill_end' if rank<2 else 'ally_acid_damage',source_id=n,skill_id=10520501 if rank<2 else None,zeal_after=cap))
    assert calc(s,rank,'klukai_passive_observations')['final_zeal']==cap


@pytest.mark.parametrize('field,value',[('counter_observed',0),('source_occurrence',14),('child_skill_id',105209082),('isolated_observed',False),('hits',[])])
def test_bad_tusk(field,value):
    s=passive()
    s['events'][-1][field]=value
    with pytest.raises(ValueError):
        calc(s,6,'klukai_passive_observations')


@pytest.mark.parametrize('issue',['collision','future','duplicate','no_key','nonnearest','dead','invalid_zeal','wrong_skill'])
def test_invalid_passive(issue):
    s=passive()
    if issue=='collision':
        s['events'][-1]['occurrence']=14
    elif issue=='future':
        s['events'][-2]['source_occurrence']=16
    elif issue=='duplicate':
        s['events'].append(dict(s['events'][-1],occurrence=17))
    elif issue=='no_key':
        s['acid']['keys']=[]
    elif issue=='nonnearest':
        s['events'][-1]['candidates'][0]['distance']=5
    elif issue=='dead':
        s['acid']['events'].append(event(15,'provider_death'))
        s['events'][-2]['occurrence']=16
        s['events'][-1]['occurrence']=17
    elif issue=='invalid_zeal':
        s['events'][1]['zeal_after']=5
    elif issue=='wrong_skill':
        s['events'][1]['skill_id']=10520101
    with pytest.raises(ValueError):
        calc(s,6,'klukai_passive_observations')


def precision(rank, kill=False):
    return dict(skill_id=10520501 if rank<4 else 10520502,target_id=91,cast_distance=8,attack='1000.125',
                primary=dict(observed_basis=None,killed=False),candidate_list_complete=True,
                candidates=[dict(target_id=91,distance=0),dict(target_id=92,distance=3),dict(target_id=93,distance=4)],
                hits=[dict(target_id=91,acid_stacks=3,observed_basis=None,killed=False),dict(target_id=92,acid_stacks=5,observed_basis=None,killed=kill)],
                cooldown_before=3,cooldown_after=2 if kill else 3,observed_gain=2 if kill else 0)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('kill',[False,True])
def test_precision(rank,kill):
    s=precision(rank,kill)
    r=calc(s,rank,'klukai_precision_observations')
    assert r['primary']['exact_permille']==('800' if rank<4 else '1000')
    assert r['secondary_hits'][1]['exact_permille']==('600' if rank<4 else '850')
    assert r['nominal_gain']==2*kill and r['gain_error']==0 and r['cooldown_error']==0
    assert r['no_kill_acid_grant_candidate']==(not kill)
    assert not r['automatic_movement']


@pytest.mark.parametrize('issue',['missing','outside','duplicate','dead_primary','wrong_rank','distance','bad_stacks','incomplete_candidates'])
def test_precision_invalid(issue):
    s=precision(6)
    if issue in ('missing','incomplete_candidates'):
        if issue=='missing':
            s['hits'].pop()
        else:
            s['candidate_list_complete']=False
        r=calc(s,6,'klukai_precision_observations')
        assert r['nominal_gain'] is None and not r['no_kill_acid_grant_candidate']
        return
    if issue=='outside':
        s['hits'][-1]['target_id']=93
    elif issue=='duplicate':
        s['hits'][-1]['target_id']=91
    elif issue=='dead_primary':
        s['primary']['killed']=True
    elif issue=='wrong_rank':
        s['skill_id']=10520501
    elif issue=='distance':
        s['cast_distance']=9
    elif issue=='bad_stacks':
        s['hits'][-1]['acid_stacks']=16
    with pytest.raises(ValueError):
        calc(s,6,'klukai_precision_observations')


@pytest.mark.parametrize('trigger',['death','forced'])
def test_tusk_burst_source(trigger):
    s=passive()
    s['acid']['events'].append(event(15,'toxic_burst',target_id=91,source_id=15,trigger=trigger,
        skill_id=None if trigger=='death' else 10520703,attack=1000,
        candidates=[dict(target_id=91,distance=0),dict(target_id=92,distance=2)],
        hits=[dict(target_id=92,observed_basis=800)]))
    s['events'][-2]['occurrence']=16
    s['events'][-1]['occurrence']=18
    s['events'][-1]['counter_observed']=2
    s['events'][-1]['candidates']=[dict(target_id=i,distance=d) for i,d in [(92,3),(93,4),(94,4)]]
    s['events'][-1]['hits']=[dict(target_id=i,observed_basis='1200.15') for i in (92,93,94)]
    s['events'].insert(-1,event(17,'tusk_counter',source_occurrence=15,counter_after=2))
    if trigger=='forced':
        with pytest.raises(ValueError):
            calc(s,6,'klukai_passive_observations')
    else:
        assert calc(s,6,'klukai_passive_observations')['final_tusk_counter']==2


def test_tick_uses_prior_zeal_not_final():
    s=passive(6,False)
    s['events'].append(event(15,'ally_acid_damage',source_id=15,skill_id=None,zeal_after=5))
    r=calc(s,6,'klukai_passive_observations')
    assert r['acid_tick_projections'][0]['zeal']==4 and r['final_zeal']==5


def test_precision_exact_fraction_and_observed_disagreement():
    s=precision(6,True)
    s['primary']['observed_basis']='1000.125'
    s['hits'][0]['observed_basis']='750.09375'
    s['hits'][1]['observed_basis']='850.10625'
    s['cooldown_after']=3
    s['observed_gain']=1
    r=calc(s,6,'klukai_precision_observations')
    assert r['primary']['exact_error']=='0'
    assert all(h['exact_error']=='0' for h in r['secondary_hits'])
    assert r['cooldown_error']==1 and r['gain_error']==-1
