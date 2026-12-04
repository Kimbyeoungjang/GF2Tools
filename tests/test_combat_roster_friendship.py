"""Explicit friendship and Talis recovery integration; no in-game claims."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat import roster_springfield as sf
from gfl2tool.services.doll_combat.roster_search import search_roster, _compile, _evaluate_paths
from test_combat_roster_talis_water import case as talis_case
from test_combat_roster_overflow import cfg
from test_combat_roster_springfield import replay
from test_combat_roster_mechanics import action


def case(rank=6, turns=1, hp=10000, initial=10000):
    d=talis_case(rank,turns=turns,points=0,hp=hp)
    s=d['templates'][1]
    sid=sf.overflow_skill(rank)
    s['actions'].append(action(sid,[],name='heal'))
    s['resource']['initial_cooldowns'].append(dict(skill_id=sid,remaining=0))
    s[sf.OVERFLOW_FIELD]=cfg()
    s[sf.OVERFLOW_FIELD][sf.FRIENDSHIP_FIELD]=dict.fromkeys(sf.FRIENDSHIP_FLAGS,True)|dict(provider_initial_hp=initial)
    return d


def state(rank=6, recipient=8000, provider=9000):
    d=case(rank,initial=provider)
    s=d['templates'][1]; c=s[sf.OVERFLOW_FIELD]; c['recipient_initial_hp']=recipient
    return sf.overflow_init(c,2,1,99,rank,s[sf.TALIS_FIELD])


@pytest.mark.parametrize('rank',range(7))
def test_grant_refresh_expiry(rank):
    s=state(rank); f=s['friendship']
    sf.friendship_grant(s,1,10)
    assert s['maximum']==f['provider_maximum']==20000
    assert f['provider_hp']==20000
    assert s['hp']==(19000 if rank<2 else 19200)
    sf.friendship_grant(s,2,20)
    assert s['maximum']==20000 and f['provider_maximum']==20000 and s['hp']==20000
    expiry=2+(3 if rank>=5 else 2)
    assert sf.friendship_tick(s,expiry-1,30) is None
    assert sf.friendship_tick(s,expiry,31)['event']=='friendship_expire'
    assert s['hp']==s['maximum']==f['provider_hp']==f['provider_maximum']==10000
    assert sf.friendship_tick(s,expiry+1,32) is None


def test_recovery_and_active_record():
    s=state(recipient=1,provider=1)
    sf.friendship_grant(s,1,10)
    assert s['hp']==11201
    r=sf.friendship_support_heal(s,400,1,11)
    assert r['exact_offered']=='8000' and r['exact_overflow']=='0' and s['record']==0
    sf.overflow_grant(s,1,12)
    assert s['hp']==20000 and s['record']==0
    r=sf.friendship_support_heal(s,400,1,13)
    assert r['exact_overflow']=='8000' and s['record']==8000 and sf.overflow_bonus(s,1)==(70,70)
    sf.friendship_support_heal(s,400,3,14)
    assert sf.overflow_bonus(s,3)==(0,0) and s['record']==8000


@pytest.mark.parametrize('rank',[3,5,6])
def test_search_live_hp(rank):
    d=case(rank); original=deepcopy(d)
    row=search_roster(**d,path_budget=32)['results'][0]
    assert row['status']=='ranked',row
    assert row['mechanic_coverage']['springfield_friendship_hypothesis']
    r=replay(d,row); assert d==original and r['expected_total']['after']==row['expected_damage']
    f=r['springfield_friendship_research']
    assert f['exact_provider_max_hp']=='20000' and f['exact_recipient_max_hp']=='20000'
    hits=[h for h in r['hits'] if h['sequence_kind']==sf.TALIS_SUPPORT]
    assert hits and all(h['mechanic_receipt']['provider_max_hp']==20000 for h in hits)
    assert any(e.get('nominal_talis_heal',{}).get('exact_offered')==('8000' if rank==6 else '4000') for e in r['trace'])
    old=deepcopy(d); old['templates'][1][sf.OVERFLOW_FIELD].pop(sf.FRIENDSHIP_FIELD)
    old_row=search_roster(**old,path_budget=32)['results'][0]
    assert 'springfield_friendship_research' not in replay(old,old_row)
    assert row['expected_damage']>old_row['expected_damage']


@pytest.mark.parametrize('fault',['flag','missing_talis','overmax','bool','noninteger_max'])
def test_invalid(fault):
    d=case(); s=d['templates'][1]; f=s[sf.OVERFLOW_FIELD][sf.FRIENDSHIP_FIELD]
    if fault=='flag': f[sf.FRIENDSHIP_FLAGS[0]]=False
    elif fault=='missing_talis': s.pop(sf.TALIS_FIELD)
    elif fault=='overmax': f['provider_initial_hp']=10001
    elif fault=='bool': f['provider_initial_hp']=True
    else: s[sf.TALIS_FIELD]['provider_max_hp']='10000.5'
    with pytest.raises(ValueError): search_roster(**d)


def test_checkpoint():
    d=case(turns=2)
    sc,members=_compile(d['pool'],{a['doll_id']:a for a in d['templates']},d['target'],d['turns'],d['turn_boundary'])
    args=dict(revision=d['revision'],members=members,**sc)
    a=_evaluate_paths(args,8,'adaptive',_reuse_branches=False)
    b=_evaluate_paths(args,8,'adaptive',_reuse_branches=True)
    assert a['best_orders']==b['best_orders'] and a['best_replay_events']==b['best_replay_events'] and a['best_unit_damage_delta']==b['best_unit_damage_delta']


def test_two_turn_combined_recovery_and_search_coverage():
    d=case(6,turns=2); s=d['templates'][1]; s.pop(sf.FIELD)
    s['actions']=[a for a in s['actions'] if a['candidate']['skill_id'] in (sf.talis_skill(6),sf.overflow_skill(6))]
    for c in s['resource']['initial_cooldowns']:
        if c['skill_id']==sf.talis_skill(6): c['remaining']=1
    for a in s['actions']:
        if a['candidate']['skill_id']==sf.overflow_skill(6): a['candidate']['cooldown_on_use']=2
    row=search_roster(**d)['results'][0]
    assert row['path_coverage_complete'] and row['expected_damage']==Decimal('18953.04')
    r=replay(d,row)
    heals=[e['nominal_talis_heal'] for e in r['trace'] if 'nominal_talis_heal' in e]
    assert heals and heals[0]['exact_offered']=='8000' and heals[0]['overflow_buff_active']
    assert r['springfield_overflow_research']['bonus_percent']==70
    # A limited search must not be presented as exhaustive even when it misses the best order.
    limited=search_roster(**d,path_budget=32)['results'][0]
    assert not limited['path_coverage_complete'] and limited['expected_damage']<=row['expected_damage']
