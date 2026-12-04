from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.profile import _rank_catalog, reviewed_cast_skills
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.team_resources import DEDICATED
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_team_survival import REV, e, m, start, run, ally
from test_team_resources import init, cast, receipt


def candidate(sid, cost=0, cooldown=4, other=True):
    return dict(skill_id=sid, spent_points=cost, cooldown_on_use=cooldown, other_requirements_confirmed=other)


def query(n, unit=1, *items):
    return e(n, 'team_action_review', unit_id=unit, candidate_inputs=list(items))


def find(out, sid, review=-1):
    return next(r for r in out['team_action_reviews'][review]['candidates'] if r['skill_id']==sid)


def reviewed_cases():
    grades, _ = _rank_catalog()
    return [(d, rank, sid) for (d, rank), rows in grades.items() if d not in DEDICATED
            for sid in sorted({r['skill_id'] for r in rows} & reviewed_cast_skills(BY_DOLL[d]))]


@pytest.mark.parametrize('did,rank,sid', reviewed_cases())
def test_preview_matches_actual_cast(did, rank, sid):
    spend_all = BY_DOLL[did].SKILL_TERMS.get(sid, (None,))[0]=='spend_all'
    events = [init(1, 1, [(sid, 0)], points=4), start(2), query(3, 1, candidate(sid, None if spend_all else 1))]
    members = [m(1, did, rank)]
    original = deepcopy(events)
    before = run(events, members)
    row = find(before, sid)
    assert row['status']=='receipt_ready' and not row['missing'] and not row['blockers']
    preview = row['receipt_preview']
    assert preview['spent_points']==(4 if spend_all else 1)
    after = run(events+[e(4,'team_resource_event',unit_id=1,receipt=preview), query(5, 1, candidate(sid, None if spend_all else 1))],members)
    assert after['team_resource_states'][1]['remaining_points']==(0 if spend_all else 3)
    assert find(after,sid)['status']=='blocked' and 'cooldown_active' in find(after,sid)['blockers']
    assert find(after,sid,0)==row and before['team_resource_states'][1]['remaining_points']==4
    assert events==original


@pytest.mark.parametrize('did,rank', sorted(_rank_catalog()[0]))
def test_rank_catalog_and_missing_state(did,rank):
    members = [m(1,did,rank)]
    ti = [dict(unit_id=1,initial_points=3,initial_stacks=2)] if did==1025 else []
    out = replay_team_sequence(revision=REV,members=members,model=SEQUENCE_MODEL,tololo_initial=ti,events=[start(),query(2)])
    rev = out['team_action_reviews'][0]
    assert {row['skill_id'] for row in rev['candidates']}=={row['skill_id'] for row in _rank_catalog()[0][did,rank]}
    assert all(row['receipt_preview'] is None for row in rev['candidates'])
    assert all(row['status']=='dedicated_path' for row in rev['candidates']) if did in DEDICATED else all(row['status'] in ('unknown','unreviewed_cast') for row in rev['candidates'])
    assert rev['remaining_points'] is None
    assert out['expected_total']==dict(before=0,after=0)


SID=10210701
MEMBERS=[m(1,1021)]


@pytest.mark.parametrize('inputs,reason,status', [
    (candidate(SID,None), 'spent_points','unknown'),
    (candidate(SID,0,None), 'cooldown_on_use','unknown'),
    (candidate(SID,0,4,None), 'other_requirements','unknown'),
    (candidate(SID,0,4,False), 'other_requirements_failed','blocked'),
    (candidate(SID,4), 'insufficient_points','blocked'),
])
def test_unknown_vs_blocked(inputs,reason,status):
    row=find(run([init(1,1,[(SID,0)]),start(2),query(3,1,inputs)],MEMBERS),SID)
    assert row['status']==status and reason in row['missing']+row['blockers'] and row['receipt_preview'] is None


def test_unobserved_cooldown_not_zero():
    row=find(run([init(1,1),start(2),query(3,1,candidate(SID))],MEMBERS),SID)
    assert row['status']=='unknown' and row['remaining_cooldown'] is None


def test_turn_and_death_and_no_implicit_tick():
    events=[init(1,1,[(SID,2)]),query(2,1,candidate(SID)),start(3),start(4,2),query(5,1,candidate(SID)),
            receipt(6,1,'confirmed_cooldown_elapsed',skill_id=SID,units=2),query(7,1,candidate(SID))]
    out=run(events,MEMBERS)
    assert 'turn_not_started' in find(out,SID,0)['blockers']
    assert find(out,SID,1)['remaining_cooldown']==2
    assert find(out,SID,2)['status']=='receipt_ready'
    dead=run([init(1,1,[(SID,0)]),start(2),ally(3,1,hp=0),query(4,1,candidate(SID))],MEMBERS)
    assert 'unit_dead' in find(dead,SID)['blockers']


@pytest.mark.parametrize('bad', [candidate(10170701),candidate(SID,True),candidate(SID,-1),candidate(SID,0,False),candidate(SID,0,4,1),dict(skill_id=SID)])
def test_bad_inputs(bad):
    with pytest.raises(ValueError):
        run([query(1,1,bad)],MEMBERS)


def test_duplicate_and_unknown_unit():
    for q in [query(1,1,candidate(SID),candidate(SID)),query(1,2)]:
        with pytest.raises(ValueError):
            run([q],MEMBERS)


def test_dedicated_status_is_not_generic_gauge():
    members=[m(1,1027),m(2,1025),m(3,1058)]
    events=[start(1),e(2,'lainie_state_start',unit_id=3,initial_points=2,point_cap=6,initial_summon_present=False),query(3,1),query(4,2),query(5,3)]
    out=replay_team_sequence(revision=REV,members=members,model=SEQUENCE_MODEL,tololo_initial=[dict(unit_id=2,initial_points=4,initial_stacks=3)],events=events)
    q,t,l=[r['dedicated_state'] for r in out['team_action_reviews']]
    assert q['support_remaining']==3 and q['nominal_point_gain']==0
    assert t['points']==4 and t['stacks']==3 and not t['extra_action_pending']
    assert l['points']==2 and l['summon_present'] is False
    assert out['team_resource_states']=={}


def test_query_does_not_close_cast_outcome_window():
    sid=10170701
    events=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),query(4),receipt(5,1,'confirmed_skill_cast_gain',skill_id=sid,cast_occurrence=3,recipient_count=2)]
    out=run(events,[m(1,1017)])
    assert out['team_resource_states'][1]['remaining_points']==5
    assert len(out['team_resource_states'][1]['events'])==2


def test_followup_snapshots_do_not_change_damage():
    from test_team_followup_mechanics import maki, recast_parent, recast, end
    for did, rank, before, after in [(1034,1,[maki(2,1)],[maki(4,1,2)]),
                                    (1052,3,[recast_parent(2,3),recast(3,3)],[end(5)])]:
        n=before[-1]['occurrence']+1
        es=[start(),*before,query(n),*after,query(after[-1]['occurrence']+1)]
        out=run(es,[m(1,did,rank)])
        assert all('unfinished_followup' in row['blockers'] for row in out['team_action_reviews'][0]['candidates'])
        assert all('unfinished_followup' not in row['blockers'] for row in out['team_action_reviews'][1]['candidates'])
        assert out['expected_total']==run([start(),*before,*after],[m(1,did,rank)])['expected_total']


def test_tololo_and_qiongjiu_snapshots_after_events():
    from test_team_sequence import run as dedicated_run, event, turn, regular, action, attack, support
    es=[event(1,'tololo_battle_start',unit_id=3),turn(2),query(3,3),action(4),query(5,3),attack(6),query(7,3),
        query(8,2),support(9,6),query(10,2),action(11,True),attack(12,buffs=2,element='physical'),query(13,3)]
    out=dedicated_run(es)
    states=[r['dedicated_state'] for r in out['team_action_reviews']]
    assert states[0]['points']==6 and not states[0]['action_open']
    assert states[1]['action_open']
    assert states[2]['extra_action_pending'] and states[2]['points']==0
    assert states[3]['support_remaining']==3 and states[4]['support_remaining']==2
    assert states[4]['nominal_point_gain']==1 and not states[5]['extra_action_pending']
    assert out['expected_total']==dedicated_run([x for x in es if x['event']!='team_action_review'])['expected_total']
