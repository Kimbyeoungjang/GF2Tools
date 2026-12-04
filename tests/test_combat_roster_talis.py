"""Bounded nominal Talis support search, explicit hypotheses only."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat import roster_springfield as sf
from gfl2tool.services.doll_combat.roster_search import search_roster, _compile, _evaluate_paths
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_springfield import scenario, replay
from test_combat_roster_mechanics import action


def talis_case(rank=3, turns=1, points=6, hp=20000):
    d=scenario(rank,turns=turns,points=points)
    t,s=d['templates']; sid=sf.talis_skill(rank)
    s['actions'].append(action(sid,[],name='summon'))
    s['resource']['initial_cooldowns'].append(dict(skill_id=sid,remaining=0))
    s[sf.TALIS_FIELD]=dict.fromkeys(sf.TALIS_FLAGS,True)|dict(provider_max_hp=hp,crit_rate=0,crit_damage=150,
        weakness_count=0,cover_multiplier=1,eligible_tololo_skill_ids=sorted({a['candidate']['skill_id'] for a in t['actions']}))
    return d


@pytest.mark.parametrize('rank',range(7))
def test_ranked_support(rank):
    d=talis_case(rank); original=deepcopy(d)
    row=search_roster(**d)['results'][0]; assert row['status']=='ranked',row
    r=replay(d,row); assert d==original and r['expected_total']['after']==row['expected_damage']
    hits=[h for h in r['hits'] if h['sequence_kind']==sf.TALIS_SUPPORT]
    assert len(hits)==int(rank>=3)
    if hits:
        assert row['best_orders'][0][0]['action_id']=='1047:summon'
        assert hits[0]['after']['expected_damage']==(8000 if rank==6 else 4000)
        assert hits[0]['mechanic_receipt']["provider_max_hp"]==20000
        assert r['springfield_talis_research']['remaining_turns']==(3 if rank>=5 else 2)
        assert not hits[0]['mechanic_receipt']['actual_application_confirmed']
    else:
        assert row['best_orders'][0][0]['action_id']=='1047:basic'


@pytest.mark.parametrize('rank,limit',[(3,2),(5,2),(6,4)])
def test_cap_expiry_and_reset(rank,limit):
    d=talis_case(rank,points=0)
    row=search_roster(**d)['results'][0]; assert row['status']=='ranked'
    events=deepcopy(row['best_replay_events']); cast=next(e for e in events if e.get('receipt',{}).get('skill_id')==sf.talis_skill(rank) and e['receipt']['event']=='confirmed_skill_cast')
    stream=[e for e in events if e['occurrence']<=cast['occurrence']]
    attack=next(e for e in events if e['event']=='tololo_attack' and e['hit']['element']=='water')
    def run():return replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'],events=stream)
    def add(kind,**fields):
        stream.append(dict(event=kind,occurrence=stream[-1]['occurrence']+1,**fields))
    def fire():
        state=run()['tololo_states'][1]
        add('tololo_action_start',unit_id=1,extra_action=state['extra_action_pending'])
        add('tololo_attack',**{k:deepcopy(v) for k,v in attack.items() if k not in ('event','occurrence')})
        add(sf.TALIS_SUPPORT,unit_id=2,trigger_hit=stream[-1]['occurrence'])
    for _ in range(limit+1):fire()
    r=run();assert r['springfield_talis_research']['turn_support_count']==limit
    assert r['trace'][-1]['skipped']=='limit'
    # Finish a possible pending extra action before moving to the next turn.
    while run()['tololo_states'][1]['extra_action_pending']:fire()
    add('confirmed_turn_start',turn=2);fire()
    assert run()['springfield_talis_research']['turn_support_count']==1
    while run()['tololo_states'][1]['extra_action_pending']:fire()
    add('confirmed_turn_start',turn=3 if rank<5 else 4);fire()
    r=run();assert r['springfield_talis_research']['remaining_turns']==0 and r['trace'][-1]['skipped']=='inactive'


@pytest.mark.parametrize('fault',['flag','zero_hp','duplicate_skill','basic_skill','key','missing_summon','summon_hit'])
def test_invalid_config(fault):
    d=talis_case();s=d['templates'][1];cfg=s[sf.TALIS_FIELD]
    if fault=='flag':cfg[sf.TALIS_FLAGS[0]]=False
    elif fault=='zero_hp':cfg['provider_max_hp']=0
    elif fault=='duplicate_skill':cfg['eligible_tololo_skill_ids']*=2
    elif fault=='basic_skill':cfg['eligible_tololo_skill_ids']=[10250101]
    elif fault=='key':s['resource']['key_ids']=[204701]
    elif fault=='missing_summon':s['actions'].pop()
    else:s['actions'][-1]['events']=deepcopy(s['actions'][0]['events'])
    with pytest.raises(ValueError):search_roster(**d)


def test_duplicate_trigger_rejected():
    d=talis_case();row=search_roster(**d)['results'][0];events=deepcopy(row['best_replay_events']);e=next(e for e in events if e['event']==sf.TALIS_SUPPORT)
    events=events[:events.index(e)+1]+[dict(e,occurrence=e['occurrence']+1)]
    with pytest.raises(ValueError):replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'],events=events)


def test_checkpoint_equivalence():
    d=talis_case(6,turns=2,points=0)
    sc,members=_compile(d['pool'],{a['doll_id']:a for a in d['templates']},d['target'],d['turns'],d['turn_boundary'])
    args=dict(revision=d['revision'],members=members,**sc)
    a=_evaluate_paths(args,8,'adaptive',_reuse_branches=False)
    b=_evaluate_paths(args,8,'adaptive',_reuse_branches=True)
    assert a['best_orders']==b['best_orders'] and a['best_unit_damage_delta']==b['best_unit_damage_delta'] and a['best_replay_events']==b['best_replay_events']


def test_hp_basis_not_attack_buff():
    from gfl2tool.services.doll_combat.buff_damage import _compare_team_buff_damage, MODEL
    from test_team_sequence import hit
    h=hit(u=1,sid=104708010,rank=3,element='water',panel=dict(attack=10000,crit_rate=0,crit_damage=150),after_occurrence=0)
    h['other_effects']['attack_buff_percent']=50
    receipt=dict(selection=dict(mode='nominal_talis_max_hp',components=[Decimal('0.2')],damage_bonus_percent=Decimal(0),source=None),effects={},provenance={})
    r=_compare_team_buff_damage(revision='1216453',members=[dict(unit_id=1,doll_id=1047,rank=3)],model=MODEL,events=[],hits=[h],resolved={0:receipt})
    assert r['expected_total']['after']==2000


def test_lower_hp_keeps_direct_attack_and_support_edge():
    from gfl2tool.services.doll_combat.roster_search import _support_opportunities
    d=talis_case(4,hp=10000)
    row=search_roster(**d)['results'][0]
    assert row['expected_damage']==Decimal('5608.55')
    assert row['best_orders'][0][0]['action_id']=='1047:basic'
    assert (1047,1025,sf.TALIS_FIELD) in _support_opportunities(d['pool'],{x['doll_id']:x for x in d['templates']})


def test_two_water_hits_and_independent_damage():
    d=talis_case(6)
    d['templates'][0]['actions'][0]['tololo_extra_ids']=['a0']
    row=search_roster(**d)['results'][0]
    r=replay(d,row)
    assert row['expected_damage']==r['expected_total']['after']
    assert r['springfield_talis_research']['turn_support_count']==2
    assert sum(h['after']['expected_damage'] for h in r['hits'] if h['sequence_kind']==sf.TALIS_SUPPORT)==16000
