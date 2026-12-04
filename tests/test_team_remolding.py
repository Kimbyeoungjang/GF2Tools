from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.combat_remolding_dynamic import dynamic_remolding_rules
from test_team_survival import e, m, start, run, hit, ally
from test_team_equipment import gear, receipt

RULES = dynamic_remolding_rules()


def init(n=2, u=1, attack=1000, hp=3000):
    return e(n, 'team_remolding_start', unit_id=u, initial=dict(attack=attack, max_hp=hp))


def trig(n, kind, u=1, **kw):
    return e(n, 'team_remolding_event', unit_id=u, trigger=kind, confirmed_eligible=True, **kw)


def observed(n=5, u=1):
    return e(n, 'ally_damage_observed', unit_id=u, hp_lost=100, shield_consumed=0)


def state(es, members=None, u=1):
    return run(es, members or [m(1,1022)])['team_dynamic_remolding_states'][u]


@pytest.mark.parametrize('oid', sorted(RULES))
def test_every_dynamic_level(oid):
    rule = RULES[oid]
    kind, channel, rate = rule['event'], rule['channel'], rule['amount']
    es = [gear(ids=[oid]), init(), start(3)]
    if kind == 'initial':
        expected = Fraction((3000 if channel=='flat_attack' else 1000)*rate,1000)
        assert state(es)['initial_conversion'][channel] == expected
        return
    if kind == 'eligible_received_hit':
        es += [ally(4,1), observed(), trig(6,kind,source_occurrence=5,attack=123,max_hp=3000)]
        expected = min(Fraction(3000*rate,1000),123)
    elif kind in ('eligible_attack','eligible_first_damage'):
        kw = {'attack':123} if kind=='eligible_attack' else {}
        es += [hit(4,1),receipt(5,h=4),trig(6,kind,source_occurrence=4,**kw)]
        expected = Fraction(123*rate,1000) if kw else rate
    elif kind == 'eligible_action_end':
        es += [trig(4,kind,max_hp=3333)]
        expected = rate if rule['units']=='points' else Fraction(3333*rate,1000)
    else:
        es += [trig(4,kind)]
        expected = Fraction(rate,10)
    original = deepcopy(es)
    out = state(es)
    assert out['receipts'][-1]['effects'] == [dict(option_id=oid,channel=channel,amount=expected)]
    if channel in out['nominal_totals']:
        assert out['nominal_totals'][channel] == expected
    assert es == original


def test_combined_nominal_vs_observed_and_damage():
    es = [gear(ids=[2101103,2200902,2201103,2300902,2301003,2300703,2300703,2300805,2301103]),init(),start(3),ally(4,1),observed(),
          trig(6,'eligible_received_hit',source_occurrence=5,attack=1000,max_hp=3000),hit(7,1),receipt(8,h=7),
          trig(9,'eligible_attack',source_occurrence=7,attack=1000),trig(10,'eligible_first_damage',source_occurrence=7),
          hit(11,1),receipt(12,h=11),trig(13,'eligible_first_damage',source_occurrence=11),
          trig(14,'eligible_action_end',max_hp=3000),trig(15,'eligible_action_end',max_hp=3000),trig(16,'eligible_ally_cleanse'),
          trig(17,'full_turn_elapsed'),start(18,2),trig(19,'eligible_action_end',max_hp=3000),trig(20,'full_turn_elapsed')]
    out = run(es,[m(1,1022)])
    s = out['team_dynamic_remolding_states'][1]
    assert s['initial_conversion']==dict(flat_attack=30,flat_max_hp=10)
    assert s['nominal_totals']==dict(reflected_fixed_damage=180,extra_stability_damage=2,self_heal=150,self_stability_recovery=4)
    assert s['receipts'][3]['once_per_turn_skipped']==[2200902]
    assert set(s['receipts'][5]['once_per_turn_skipped'])=={2300902,2301003}
    assert s['cleanse_buff_remaining']==s['cleanse_buff_percent']==0
    assert out['ally_survival_states'][1]['hp']==1700
    assert out['expected_total']==dict(before=1760,after=1760)


def test_per_unit_independent_and_no_implicit_tick():
    es=[gear(1,1,ids=[2301103]),gear(2,2,ids=[2301101]),init(3,1),init(4,2),start(5),
        trig(6,'eligible_ally_cleanse',1),trig(7,'eligible_ally_cleanse',2),trig(8,'full_turn_elapsed',1),start(9,5)]
    out=run(es,[m(1,1022),m(2,1022)])['team_dynamic_remolding_states']
    assert (out[1]['cleanse_buff_remaining'],out[2]['cleanse_buff_remaining'])==(1,2)
    assert (out[1]['cleanse_buff_percent'],out[2]['cleanse_buff_percent'])==(3,1)
    es += [trig(10,'eligible_ally_cleanse',1),trig(11,'clear_cleanse_buff',2)]
    out=run(es,[m(1,1022),m(2,1022)])['team_dynamic_remolding_states']
    assert (out[1]['cleanse_buff_remaining'],out[2]['cleanse_buff_remaining'])==(2,0)


@pytest.mark.parametrize('es', [
    [init()], [gear(),init()], [gear(ids=[2201101]),init(),init(3)],
    [gear(ids=[2201101]),start(2),hit(3,1),init(4)],
    [gear(ids=[2101101]),start(2),ally(3,1),observed(4),init(5)],
    [gear(ids=[2301001]),init(),trig(3,'eligible_action_end',max_hp=100)],
    [gear(ids=[2301001]),init(),start(3),trig(4,'eligible_action_end',max_hp=-1)],
    [gear(ids=[2301001]),init(),start(3),trig(4,'eligible_ally_cleanse')],
    [gear(ids=[2301001]),init(),start(3),trig(4,'eligible_action_end',max_hp=100)|dict(confirmed_eligible=1)],
    [gear(ids=[2301001]),init(),start(3),ally(4,1,hp=0),trig(5,'eligible_action_end',max_hp=100)],
    [gear(ids=[2201101]),init(),start(3),trig(4,'eligible_attack',source_occurrence=3,attack=100)],
    [gear(ids=[2201101]),init(),start(3),hit(4,1),trig(5,'eligible_attack',source_occurrence=4,attack=100),trig(6,'eligible_attack',source_occurrence=4,attack=100)],
    [gear(ids=[2201101]),init(),start(3),hit(4,1),receipt(5,h=4),start(6,2),trig(7,'eligible_attack',source_occurrence=4,attack=100)],
    [gear(ids=[2101101]),init(),start(3),hit(4,1),trig(5,'eligible_received_hit',source_occurrence=4,attack=100,max_hp=100)],
    [gear(ids=[2301101]),init(),start(3),trig(4,'full_turn_elapsed'),trig(5,'full_turn_elapsed')],
    [gear(ids=[2301101]),init(attack=True)],
])
def test_invalid(es):
    with pytest.raises(ValueError):
        state(es)


def test_wrong_unit_source():
    es=[gear(ids=[2201101]),init(),start(3),hit(4,2),trig(5,'eligible_attack',source_occurrence=4,attack=100)]
    with pytest.raises(ValueError, match='원인'):
        state(es,[m(1,1022),m(2,1022)])


def test_zero_state_for_previous_sequence():
    assert run([start(),hit(2,1)],[m(1,1022)])['team_dynamic_remolding_states']=={}


def heal(n=7, u=1, source=6, amount=75, no_overlap=True):
    return e(n,'team_remolding_heal_observed',unit_id=u,receipt_occurrence=source,hp_recovered=amount,
             confirmed_no_overlap=no_overlap)


def heal_prefix():
    return [gear(ids=[2301003]),init(),start(3),ally(4,1),trig(6,'eligible_action_end',max_hp=3000)]


def test_observed_healing_separate_from_nominal():
    es=heal_prefix()+[heal()]
    out=run(es,[m(1,1022)])
    s=out['team_dynamic_remolding_states'][1]
    assert s['nominal_totals']['self_heal']==45
    assert s['heal_observations']==[dict(occurrence=7,receipt_occurrence=6,target_id=1,hp_before=1800,hp_after=1875,observed_hp_recovered=75)]
    assert out['ally_survival_states'][1]['hp']==1875
    assert out['expected_total']==dict(before=0,after=0)


@pytest.mark.parametrize('extra',[[heal(amount=1201)],[heal(amount=-1)],[heal(no_overlap=False)],
    [heal(),heal(8)],[heal(source=4)],[start(7,2),heal(8)],
    [trig(7,'eligible_action_end',max_hp=3000),heal(8,source=7)],
    [e(7,'ally_damage_observed',unit_id=1,hp_lost=1800,shield_consumed=0),heal(8)]])
def test_invalid_healing_observation(extra):
    with pytest.raises(ValueError):
        state(heal_prefix()+extra)
