"""Long team paths preserve receipts, bounds and standalone validation."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from gfl2tool.services.combat_replay_limits import TEAM_EVENT_LIMIT, replay_event_limit, team_replay_scope
from gfl2tool.services.combat_key_timeline import replay_key_timeline
from gfl2tool.services.doll_combat.profile import replay_doll_timeline
from gfl2tool.services.doll_combat.roster_search import search_roster, _compile
from gfl2tool.services.doll_combat.roster_templates import search_reviewed_account_roster
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.receipts import _events
from test_combat_roster_acid_resources import configured
from test_combat_roster_adaptive import large_data
from test_team_sequence import run, turn, regular, MEMBERS
from test_team_survival import run as resource_run, m, start
from test_team_resources import init, receipt

BOUNDARY = dict(cooldowns_tick=True,buffs_tick=True,external_gains=[])


@pytest.mark.parametrize('turns,expected,count', [(2,'6959.105',74),(3,'10018.040',110),(4,'13076.975',146)])
def test_full_acid_account_cycle(turns,expected,count):
    b,s,d=configured()
    d.update(team_size=3,turns=turns,path_strategy='adaptive',turn_boundary=deepcopy(BOUNDARY))
    old=deepcopy(d)
    out=search_reviewed_account_roster(b,**d,panel_session=s)
    row=out['results'][0]
    assert d==old and out['ranking']==[[1021,1051,1052]]
    assert row['status']=='ranked' and row['expected_damage']==Decimal(expected)
    assert row['best_event_count']==len(row['best_replay_events'])==count
    assert count<=row['max_replay_events']<=out['event_limit']==TEAM_EVENT_LIMIT
    assert [t['event_count'] for t in row['best_turns']]==list(range(38,count+1,36))
    assert row['evaluated_orders']==12 and not row['path_coverage_complete']
    r=replay_team_sequence(revision=d['revision'],members=row['members'],model=SEQUENCE_MODEL,
                           tololo_initial=[],events=row['best_replay_events'])
    assert (r['expected_total']['after']+r['nominal_acid_tick_total']+
            r['nominal_mechty_grenade_total']+r['nominal_toxic_burst_total'])==row['expected_damage']
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']
    assert replay_event_limit()==64


@pytest.mark.parametrize('size,count',[(4,68),(5,84),(6,100)])
def test_large_four_turn_roster(size,count):
    d=large_data()
    d.update(team_size=size,required=d['pool'][:size],turns=4,path_budget=2,path_strategy='adaptive',turn_boundary=deepcopy(BOUNDARY))
    out=search_roster(**d)
    row=out['results'][0]
    assert row['status']=='ranked' and row['best_event_count']==count
    assert len(row['best_orders'][0])==4*size and row['evaluated_orders']==2
    assert not row['path_coverage_complete']
    replay=replay_team_sequence(revision=d['revision'],members=row['members'],model=SEQUENCE_MODEL,
                                tololo_initial=[],events=row['best_replay_events'])
    assert replay['expected_total']['after']==row['expected_damage']


def test_full_capacity_and_monotonic_occurrences():
    events=[turn()]+[regular(i) for i in range(2,TEAM_EVENT_LIMIT+1)]
    old=deepcopy(events)
    r=run(events,MEMBERS[:2],[])
    assert events==old and len(r['hits'])==TEAM_EVENT_LIMIT-1
    assert r['expected_total']['after']==Decimal(880)*(TEAM_EVENT_LIMIT-1)
    with pytest.raises(ValueError,match='512'):
        run(events+[regular(TEAM_EVENT_LIMIT+1)],MEMBERS[:2],[])
    events[-1]['occurrence']=events[-2]['occurrence']
    with pytest.raises(ValueError,match='번호'):
        run(events,MEMBERS[:2],[])
    assert replay_event_limit()==64


def test_resource_history_over_64_and_standalone_limits():
    raw=[dict(event='confirmed_external_gain',points=1,occurrence=i) for i in range(3,83)]
    es=[init(1,1,points=0),start(2)]+[receipt(i,1,'confirmed_external_gain',points=1) for i in range(3,83)]
    r=resource_run(es,[m(1,1021)])['team_resource_states'][1]
    assert r['remaining_points']==6 and r['wasted_gain']==74
    kw=dict(revision='1216453',key_ids=[],initial_points=0,point_cap=6,initial_cooldowns=[])
    with pytest.raises(ValueError,match='64'):
        replay_doll_timeline(**kw,doll_id=1021,rank=0,events=raw)
    with pytest.raises(ValueError,match='64'):
        replay_key_timeline(**kw,events=[{k:v for k,v in e.items() if k!='occurrence'} for e in raw])
    with pytest.raises(ValueError,match='64'):
        list(_events(es))


def test_scope_reset_after_exception_and_thread_isolation():
    with pytest.raises(RuntimeError):
        with team_replay_scope():
            assert replay_event_limit()==512
            with team_replay_scope():
                assert replay_event_limit()==512
            with ThreadPoolExecutor(max_workers=1) as pool:
                assert pool.submit(replay_event_limit).result()==64
            raise RuntimeError('test')
    assert replay_event_limit()==64


def test_round_capacity_error_is_not_ranked():
    d=large_data()
    did=d['pool'][0]
    scenario,members=_compile([did],{t['doll_id']:t for t in d['templates']},d['target'])
    es=scenario['events']
    last=es[-1]['occurrence']
    es.extend(receipt(last+i,1,'confirmed_external_gain',points=1) for i in range(1,TEAM_EVENT_LIMIT-len(es)+1))
    assert len(es)==TEAM_EVENT_LIMIT
    with pytest.raises(ValueError,match='512'):
        search_team_rounds(revision=d['revision'],members=members,**scenario)
    assert replay_event_limit()==64
