"""Explicit cross-turn acid duration and independent exact nominal ticks."""
from copy import deepcopy
from fractions import Fraction

import pytest

from test_combat_acid_action_matrix_area_acid import acid, area, states
from test_combat_acid_action_matrix_leap_resource import policy, execute, rows, ULT, B, P, SLOTS
from test_combat_acid_action_matrix_dynamic import model, condition
from test_combat_acid_vitals import state


def event(turn,tid,bid,attack=None):
    e=dict(before_turn=turn,target_id=tid,boundary_id=bid,event='duration_step' if attack is None else 'target_action_end')
    if attack is not None: e['attack']=attack
    return e


def lifecycle(p=None,initial=((1,2,1),(2,4,2),(3,15,1)),boundaries=(),counter=0):
    p=acid(policy(reorder=False) if p is None else p,initial=(),counter=counter)
    p['units'][0]['skills'][0]['cost']=0
    cfg=p['klukai_resource']['strong_acid']
    del cfg['assume_same_turn_no_enemy_actions']
    cfg.update(initial_stacks=[dict(target_id=t,stacks=n,duration=d) for t,n,d in initial],boundaries=list(boundaries),
               assume_explicit_enemy_boundaries_complete=True,assume_threshold_refresh=True,assume_provider_alive=True)
    return p


def test_cross_turn_order_refresh_expiry_and_nominal_only():
    p=lifecycle(boundaries=[event(2,1,1,1001),event(2,1,1),event(2,2,1),event(2,3,1),event(2,3,2,1001),event(3,2,2),event(3,2,3,1001)])
    slots=(*SLOTS,(3,ULT,1)); r=rows(1,2,3,4,201); st=states(); before=deepcopy((p,r,st))
    report=execute(p,r,st,slots=slots); m=model(report); path=m['paths'][0]; a=path['actions'][-1]['strong_acid']
    assert m['complete'] and (p,r,st)==before
    assert [e['status'] for e in a['preceding_boundaries']]==['nominal_tick','decremented','decremented','decremented','nominal_tick','expired','inactive']
    assert a['preceding_boundaries'][0]['nominal_tick_basis']==str(Fraction(1001*9*120,1000))
    assert a['stacks_before']=={1:9,3:15} and a['durations_before']=={1:1,3:1}
    assert path['projected_strong_acid_stacks']=={1:11,3:15} and path['projected_strong_acid_durations']=={1:2,3:1}
    assert path['strong_acid_nominal_tick_basis_total']==m['strong_acid_nominal_tick_basis_expectation']=='72072/25'
    assert m['conditional_expectations']['effective_hp_loss']=='480'
    assert report['skill_policy']['klukai_resource']['explicit_lifecycle'] and not report['skill_policy']['klukai_resource']['tick_damage_in_objective']
    assert not report['damage_scoring']


def test_threshold_refresh_even_at_cap():
    p=lifecycle(initial=((1,15,1),(2,15,1)),boundaries=[event(2,1,1),event(2,2,1)],counter=2)
    m=model(execute(p,rows(1,2,3,4,201),states(),slots=(*SLOTS,(2,ULT,1))))
    a=m['paths'][0]['actions'][0]['strong_acid']
    assert a['durations_after']=={1:2,2:2}
    assert m['paths'][0]['actions'][-1]['strong_acid']['durations_before']=={1:1,2:1}


def test_critical_death_skips_tick_and_exact_expectation():
    p=lifecycle(initial=((1,2,1),(2,4,2)),boundaries=[event(2,2,1,1000)])
    st=states(); st[2]=state(125,0)
    r=[*rows(2,3,4,201),condition(1,attack=100,critical=None,rate=25)]
    # Direct/normal support on target 2 would kill it even on a normal hit;
    # use a separate target for the uncertain direct hit and omit that support.
    del p['peritya_support']
    m=model(execute(p,r[:3]+[r[-1]],st,slots=((1,ULT,2),(1,B,1),(1,P,1),(2,ULT,1))))
    assert m['complete']
    assert [x['actions'][-1]['strong_acid']['preceding_boundaries'][0]['status'] for x in m['paths']]==['nominal_tick','target_dead']
    assert m['strong_acid_nominal_tick_basis_expectation']=='630'


def test_reordered_turn_boundary_executed_once():
    p=lifecycle(policy(reorder=True),boundaries=[event(2,2,1,100)])
    m=model(execute(p,rows(1,2,3,4,5,201),states(),slots=(*SLOTS,(2,ULT,1),(2,B,2))))
    assert m['complete']
    assert sum(len(a['strong_acid']['preceding_boundaries']) for a in m['paths'][0]['actions'])==1


@pytest.mark.parametrize('bad',[lambda c:c.update(assume_provider_alive=False),lambda c:c.update(assume_threshold_refresh=False),
    lambda c:c['initial_stacks'][0].update(duration=0),lambda c:c['initial_stacks'][0].update(duration=True),
    lambda c:c['boundaries'].append(dict(c['boundaries'][0])),lambda c:c['boundaries'][0].update(before_turn=1),
    lambda c:c['boundaries'][0].update(before_turn=4),lambda c:c['boundaries'][0].update(target_id=999),
    lambda c:c['boundaries'][0].update(attack=True),lambda c:c['boundaries'].append(event(2,2,2)),
    lambda c:c['boundaries'][0].update(event='toxic_action_end')])
def test_invalid_boundaries(bad):
    p=lifecycle(boundaries=[event(3,1,1,100)]); bad(p['klukai_resource']['strong_acid'])
    with pytest.raises(ValueError): execute(p,rows(1,2,3,4,201),states(),slots=(*SLOTS,(3,ULT,1)))


def test_blocked_future_preserves_boundaries_but_no_expectation():
    p=lifecycle(boundaries=[event(2,2,1,1000)])
    # The first action comparison is atomically rejected if its continuation
    # lacks required inputs; no hypothetical future tick escapes that rejection.
    m=model(execute(p,rows(1,2,3,201),states(),slots=(*SLOTS,(2,ULT,1))))
    assert not m['complete'] and m['strong_acid_nominal_tick_basis_expectation'] is None
    assert m['paths'][0]['strong_acid_nominal_tick_basis_total']=='0'


def test_duration_order_and_gap_random_oracle():
    from random import Random
    from gfl2tool.services.doll_combat.acid_matrix_lifecycle import advance_lifecycle
    rng=Random(376)
    for _ in range(100):
        initial={i:(rng.randint(1,15),rng.randint(1,2)) for i in range(1,4)}
        expected=deepcopy(initial); events=[]; total=Fraction(0)
        for bid in range(1,20):
            tid=rng.randint(1,3); attack=rng.choice([None,101,1003]); events.append(event(2,tid,bid,attack))
            if tid in expected:
                n,d=expected[tid]
                if attack is None:
                    if d==1: del expected[tid]
                    else: expected[tid]=(n,d-1)
                else: total+=Fraction(attack*n*3,25)
        actual,receipts=advance_lifecycle(dict(boundaries=events),initial,states(),1,3)
        assert actual==expected
        assert sum((Fraction(x['nominal_tick_basis']) for x in receipts if x['nominal_tick_basis'] is not None),Fraction(0))==total
