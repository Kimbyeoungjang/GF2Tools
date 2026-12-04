"""Makiatto: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1034, "sentinel_makiatto", rank)


@pytest.mark.parametrize('rank',range(1,7))
@pytest.mark.parametrize('rate',[0,20,50,100,120])
def test_fixed_replay_joint_critical_moments(rank,rate):
    from fractions import Fraction as F
    from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
    from test_team_followup_mechanics import REV, SEQUENCE_MODEL, member, turn, maki
    panel=dict(attack=1000,crit_rate=rate,crit_damage=150)
    out=replay_damage_ledger(revision=REV,members=[member(1,1034,rank)],model=SEQUENCE_MODEL,
                             tololo_initial=[],events=[turn(),maki(2,rank,panel=panel),maki(3,rank,2,panel=panel)])
    # Independent joint-outcome oracle for reviewed rank>=1 chain:
    # first critical forces second critical, adds 80pp critical damage.
    p=min(F(1),F(rate,100))
    outcomes=[(2000,(1-p)**2),(2500,(1-p)*p),(3800,p)]
    mean=sum(v*w for v,w in outcomes)
    variance=sum((v-mean)**2*w for v,w in outcomes)
    h=out['critical_only_hypothesis']['engine_hits']
    assert F(h['expected'])==mean and F(h['variance'])==variance
    assert h['conditional_pairs']==1
    assert h['minimum_outcome']==min(v for v,w in outcomes if w)
    assert h['maximum_outcome']==max(v for v,w in outcomes if w)


@pytest.mark.parametrize('rank',range(1,7))
@pytest.mark.parametrize('rate',[0,20,50,100,120])
def test_joint_outcome_distribution_and_observed_hits(rank,rate):
    from fractions import Fraction as F
    from gfl2tool.services.doll_combat.dummy_hit_validation import inspect_dummy_distribution
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_hit_validation import masses, check, obs
    from test_team_followup_mechanics import member,turn,maki
    panel=dict(attack=1000,crit_rate=rate,crit_damage=150)
    args=fixture([turn(),maki(2,rank,panel=panel),maki(3,rank,2,panel=panel)],[member(1,1034,rank)])
    p=min(F(1),F(rate,100))
    expected={k:v for k,v in [(2000,(1-p)**2),(2500,(1-p)*p),(3800,p)] if v}
    assert masses(inspect_dummy_distribution(**args)['distribution'])==expected
    if p>0:
        out=check(args,[obs(n=2,damage=1500,critical=True),obs(n=3,damage=2300,critical=True)])
        assert out['status_counts']['exact_match']==2
        out=check(args,[obs(n=2,damage=1500,critical=True),obs(n=3,damage=1000,critical=False)])
        assert out['status_counts']['impossible_critical_state']==1
    if 0<p<1:
        assert check(args,[obs(n=3,damage=1500,critical=True)])['results'][0]['possible_modeled_damage']==[1500,2300]


@pytest.mark.parametrize('rank',range(1,7))
def test_first_damage_restricts_joint_critical_branch(rank):
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_hit_validation import check, obs
    from test_team_followup_mechanics import member,turn,maki
    args=fixture([turn(),maki(2,rank),maki(3,rank,2)],[member(1,1034,rank)])
    out=check(args,[obs(n=2,damage=1500,critical=None),obs(n=3,damage=1500,critical=True)])
    assert out['results'][1]['possible_modeled_damage']==[2300]
    assert out['conditional_pair_diagnostics'][0]['status']=='incompatible_joint_outcome'
    out=check(args,[obs(n=2,damage=1500,critical=None),obs(n=3,damage=2300,critical=True)])
    assert out['conditional_pair_diagnostics'][0]['joint_compatible_first_flags']==[True]
    out=check(args,[obs(n=2,damage=999,critical=None),obs(n=3,damage=2300,critical=True)])
    assert out['results'][1]['status']=='compatible_alternative'
    assert out['conditional_pair_diagnostics'][0]['first_compatible_critical_flags']==[]


@pytest.mark.parametrize('rank',range(7))
def test_dedicated_stability_source(rank):
    from test_team_followup_mechanics import member,turn,maki,run
    from test_team_stability import gauge,loss
    events=[turn(),gauge(target=9),maki(3,rank),loss(current_after=7)]
    if rank:
        events.extend([maki(5,rank,3),loss(6,trigger_hit=5,current_after=6)])
    result=run(events,[member(1,1034,rank)])
    refs=[r['nominal_receipt']['source_skill_id'] for r in result['stability_receipts']]
    assert refs==([10340501] if rank==0 else [10340502,103405021])
    assert result['stability_states'][9]['current']==(6 if rank else 7)


def test_stability_reading_cannot_be_backdated_across_second_hit():
    from test_team_followup_mechanics import member,turn,maki,run
    from test_team_stability import gauge,loss
    with pytest.raises(ValueError,match='다음 동일 대상'):
        run([turn(),gauge(target=9),maki(3,1),maki(4,1,3),loss(5,trigger_hit=3)], [member(1,1034,1)])


@pytest.mark.parametrize('rank',range(1,7))
def test_observed_dead_target_chain_closure(rank):
    from test_team_followup_mechanics import member,turn,maki,run,event
    from test_combat_enemy_state import start,loss
    base=[turn(),start(),maki(3,rank),loss(hp=1000)]
    skip=event(5,'makiatto_second_hit_skipped_observed',unit_id=1,first_hit=3)
    out=run(base+[skip,turn(6,2)],[member(1,1034,rank)])
    assert not out['makiatto_pending_first_hits'] and len(out['hits'])==1
    assert out['trace'][-2]['skipped']=='target_dead'
    for invalid in (base+[maki(5,rank,3)],base+[skip,skip|dict(occurrence=6)],base[:3]+[loss(hp=100),skip],base+[skip|dict(first_hit=2)]):
        with pytest.raises(ValueError): run(invalid,[member(1,1034,rank)])
