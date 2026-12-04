"""Explicit multi-ally health and selected heal target research."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat import roster_springfield as sf, roster_search as rs
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_talis_multi import multi_case, replay
from test_combat_roster_overflow import cfg
from test_combat_roster_mechanics import action


def case(rank=6):
    d=multi_case(rank); s=d['templates'][1]; sid=sf.overflow_skill(rank)
    s['actions'].append(action(sid,[],name='heal'))
    s['resource']['initial_cooldowns'].append(dict(skill_id=sid,remaining=0))
    s[sf.OVERFLOW_FIELD]=cfg() | {sf.FRIENDSHIP_FIELD:dict.fromkeys(sf.FRIENDSHIP_FLAGS,True)|dict(provider_initial_hp=19000),
        sf.MULTI_HEALTH_FIELD:dict.fromkeys(sf.MULTI_HEALTH_FLAGS,True)|dict(recipient_panels=[dict(doll_id=1025,initial_hp=8000,max_hp=10000),dict(doll_id=1055,initial_hp=10000,max_hp=12000)])}
    return d


def compile_case(d):
    sc,m=rs._compile(d['pool'],{a['doll_id']:a for a in d['templates']},d['target'],d['turns'],d.get('turn_boundary'))
    return dict(revision=d['revision'],members=m,**sc)


def test_targets_and_replay():
    d=case(); orig=deepcopy(d); sc=compile_case(d)
    assert {a['id'] for a in sc['rounds'][0]['actions'] if a['id'].startswith('1047:heal')}=={'1047:heal@1025','1047:heal@1055'}
    r=rs.search_roster(**d,path_budget=32,path_strategy='guided')['results'][0]
    assert r['status']=='ranked',r
    q=replay(d,r); assert q['expected_total']['after']==r['expected_damage'] and d==orig
    f=q['springfield_friendship_research']['recipients']
    assert f[1]['exact_recipient_max_hp']=='20000' and f[3]['exact_recipient_max_hp']=='24000'
    assert all(x['exact_provider_max_hp']=='40000' for x in f.values())


def test_target_selection_and_independent_records():
    d=case(); s=d['templates'][1]; s['actions']=[a for a in s['actions'] if a['id']=='heal' or a['id']=='summon']
    sc=compile_case(d)
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    for did,uid in [(1025,1),(1055,3)]:
        path=[dict(turn=1,action_id=f'1047:heal@{did}',unit_id=2),dict(turn=1,action_id='1025:a0',unit_id=1),dict(turn=1,action_id='1055:basic',unit_id=3)]
        # Resolve actual IDs, not assumed labels.
        for item in path[1:]: item['action_id']=next(a['id'] for a in sc['rounds'][0]['actions'] if a['unit_id']==item['unit_id'])
        r=search_team_rounds(**sc,selected_path=path,selected_path_only=True)
        assert r['best_replay_events'],r
        q=replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=sc['members'],tololo_initial=sc['tololo_initial'],events=r['best_replay_events'])
        rec=q['springfield_overflow_research']['recipients']
        assert len(rec[uid]['cast_occurrences'])==1 and rec[4-uid]['cast_occurrences']==[]
        assert rec[4-uid]['exact_active_record']=='0'


@pytest.mark.parametrize('fault',['duplicate','overmax','flag'])
def test_invalid_panels(fault):
    d=case(); c=d['templates'][1][sf.OVERFLOW_FIELD][sf.MULTI_HEALTH_FIELD]
    if fault=='duplicate': c['recipient_panels'].append(c['recipient_panels'][0])
    elif fault=='overmax': c['recipient_panels'][0]['initial_hp']=10001
    else: c[sf.MULTI_HEALTH_FLAGS[0]]=False
    with pytest.raises(ValueError):rs.search_roster(**d)


def test_missing_panel_blocks_team():
    d=case();d['templates'][1][sf.OVERFLOW_FIELD][sf.MULTI_HEALTH_FIELD]['recipient_panels'].pop()
    assert rs.search_roster(**d)['results'][0]['status']=='not_evaluated'


def test_branch_equivalence():
    sc=compile_case(case()); a=rs._evaluate_paths(sc,8,'guided',_reuse_branches=False); b=rs._evaluate_paths(sc,8,'guided',_reuse_branches=True)
    assert a['best_replay_events']==b['best_replay_events'] and a['best_unit_damage_delta']==b['best_unit_damage_delta']


def two_turn_case(attack):
    d=case(); d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    s=d['templates'][1]; s.pop(sf.FIELD); s['actions']=[a for a in s['actions'] if a['id'] in ('heal','summon')]
    t=d['templates'][0]; t['actions']=t['actions'][:1]; t['tololo']['initial_points']=0; t['actions'][0]['tololo_extra_ids']=['a0']
    for a in s['actions']:
        if a['id']=='heal': a['candidate']['cooldown_on_use']=2
    for c in s['resource']['initial_cooldowns']:
        if c['skill_id']==sf.talis_skill(6): c['remaining']=1
    d['templates'][2]['actions'][0]['events'][0]['hit']['panel']['attack']=attack
    return d


@pytest.mark.parametrize('attack,recipient',[(1000,1025),(10000,1055)])
def test_auto_recipient_changes_with_damage(attack,recipient):
    d=two_turn_case(attack); r=rs.search_roster(**d,path_budget=32,path_strategy='guided')['results'][0]
    assert r['status']=='ranked',r
    assert r['best_orders'][0][0]['action_id']==f'1047:heal@{recipient}'
    assert r['mechanic_coverage']['springfield_multi_health_hypothesis']
    assert {a['recipient_doll_id'] for a in r['action_catalog'] if 'recipient_doll_id' in a}=={1025,1055}
    q=replay(d,r); assert q['expected_total']['after']==r['expected_damage']
    assert (1047,1055,sf.OVERFLOW_FIELD) in rs._support_opportunities(d['pool'],{a['doll_id']:a for a in d['templates']})
    events=deepcopy(r['best_replay_events']); idx=next(i for i,e in enumerate(events) if e['event']==sf.OVERFLOW_SELECT)
    for bad in (dict(events[idx],recipient_id=2),dict(events[idx],cast_occurrence=1),None):
        altered=events[:idx]+([bad] if bad is not None else [])+events[idx+1:]
        with pytest.raises(ValueError):replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=r['members'],tololo_initial=r['tololo_initial'],events=altered)


@pytest.mark.parametrize('rank',range(7))
def test_independent_health_expiry(rank):
    sc=compile_case(case(rank)); start=next(e for e in sc['events'] if e['event']==sf.OVERFLOW_START); talis=next(e for e in sc['events'] if e['event']==sf.TALIS_START)
    state=sf.multi_health_init({k:start[k] for k in sf.overflow_fields(start)},2,1,99,rank,{k:talis[k] for k in sf.talis_fields(talis)},{m['unit_id']:m for m in sc['members']})
    sf.multi_friendship(state,sf.friendship_grant,1,100)
    assert [s['maximum'] for s in state['multi'].values()]==[20000,24000]
    sf.overflow_grant(state['multi'][1],1,101)
    sf.friendship_support_heal(state['multi'][3],400,1,102)
    assert state['multi'][1]['record']==0 and state['multi'][3]['record']==0
    expiry=4 if rank>=5 else 3
    assert sf.multi_friendship(state,sf.friendship_tick,expiry-1,103) is None
    sf.multi_friendship(state,sf.friendship_tick,expiry,104)
    assert [s['maximum'] for s in state['multi'].values()]==[10000,12000]


@pytest.mark.parametrize('mode',['four','cycle','no_tololo'])
def test_integrated_variants(mode):
    from test_combat_roster_springfield_cycle import enable
    from test_combat_roster_mechanics import qiongjiu
    d=case(); s=d['templates'][1]
    if mode=='four':
        d['templates'].append(qiongjiu([10550701,10250702])); d['pool'].append(1027); d['pool'].sort(); d['team_size']=4
        s[sf.OVERFLOW_FIELD][sf.MULTI_HEALTH_FIELD]['recipient_panels'].append(dict(doll_id=1027,initial_hp=7000,max_hp=9000))
    elif mode=='cycle':
        enable(d); s[sf.CYCLE_FIELD][sf.SELF_HEAL_FLAG]=True
    else:
        d['templates'].pop(0); d['pool'].remove(1025); d['team_size']=2
    r=rs.search_roster(**d,path_budget=32,path_strategy='guided')['results'][0]
    assert r['status']=='ranked',r
    q=replay(d,r); assert q['expected_total']['after']==r['expected_damage']
    f=q['springfield_friendship_research']['recipients']
    assert len(f)==d['team_size']-1 and len({x['exact_provider_hp'] for x in f.values()})==1
    if mode=='four':
        assert any(h['sequence_kind']=='qiongjiu_support_if_available' for h in q['hits'])
        assert f[2]['exact_recipient_max_hp']=='18000'
    if mode=='cycle':
        assert any('conditional_followup_recipient_doll_id' in a for a in r['action_catalog'])
        assert any('nominal_talis_self_heal' in e for e in q['trace'])
