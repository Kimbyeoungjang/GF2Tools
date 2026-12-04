"""Per-hit ice, terrain and critical branch binding in the unified ledger."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_makiatto_sequence import ev, receipt, run, scenario
from test_combat_makiatto_direct import proof
from test_combat_makiatto_ice import buff


def occupancy(n, high=False, tile=10):
    return receipt(n, 'imprint', 'terrain_occupancy', tile_id=tile, high_ground_observed=high)


def hit(n, rank, *, before=0, after=1, high=False, bid=330101, crit=False, first=None):
    spec = dict(proof(attack=before, imprint=True, high=high), chain_stacks_after=after)
    if bid is not None:
        spec['passive_target_buff_id'] = bid
    return ev(n, 'chain_first_hit' if first is None else 'chain_second_hit', unit_id=2, target_id=91,
              skill_id=10340502 if rank else 10340501, effective_attack=1000,
              damage_context=dict(target_defense=1000, weakness_count=0, cover_multiplier=1,
                                  crit_rate_percent=30, crit_damage_percent=150, damage_bonus_percent=0),
              direct_effects=spec, occupancy_occurrence=n-1, hit_observed=True, critical_observed=crit,
              hp_lost=100, shield_consumed=0, target_hp_after=100,
              **({} if first is None else dict(first_hit=first)))


def case(rank, crit=False, high=False, before=0, changed=True):
    es = [ev(1, 'turn_start', turn=1), receipt(2, 'ice', 'state_observed', target_id=91, buffs=[buff(330101)]),
          occupancy(3), hit(4, rank, before=before, after=min(3,before+1), crit=crit)]
    if rank:
        if high:
            es.append(receipt(5,'imprint','terrain_spawn',attack_occurrence=4,terrain_id=1,tile_id=10,
                              candidates=[dict(id=10,distance=1,empty=True)],complete_candidates_observed=True))
        if changed:
            es.append(receipt(6,'ice','external_change_observed',target_id=91,buffs_after=[buff(330201)],reason='external_grant'))
        es += [occupancy(7,high), hit(8,rank,before=min(3,before+1),after=min(3,before+2),high=high,
                    bid=330201 if changed else 330101,first=4)]
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('crit',[False,True,None])
@pytest.mark.parametrize('before',[0,2,3])
@pytest.mark.parametrize('high',[False,True])
@pytest.mark.parametrize('changed',[False,True])
def test_hit_calculation(rank,crit,before,high,changed,did=1034):
    es=case(rank,crit,high,before,changed); saved=deepcopy(es); out=run(es,rank)
    rows={r['occurrence']:r for r in out['observations']}
    a=1000*Fraction(13+before,10)
    mult=Fraction(8,5) if rank==0 else 1
    raw=a*a/(a+700)*mult*Fraction(13 if rank>=5 else 12,10)
    f=rows[4]['chain_hit']
    assert f['damage']['normal_hit']==ceil(raw)
    assert f['damage']['critical_hit']==ceil(raw*(Fraction(18,10) if not rank else Fraction(15,10)))
    assert f['chain_stack_comparison']['observed_minus_nominal']==0
    if rank:
        second=rows[8]['chain_hit']; a=1000*Fraction(13+min(3,before+1),10)
        raw=a*a/(a+700)*Fraction(10+8*high+(3 if changed or rank>=5 else 2),10)
        branches=second['conditional_branches']
        assert branches['if_first_normal']['normal_hit']==ceil(raw)
        assert branches['if_first_normal']['critical_hit']==ceil(raw*Fraction(15+3*high,10))
        assert branches['if_first_critical']['critical_hit']==ceil(raw*Fraction(23+3*high,10))
        assert branches['if_first_critical']['critical_probability_used']==1
        assert second['selected_branch']==(None if crit is None else 'if_first_critical' if crit else 'if_first_normal')
        assert second['chain_stack_comparison']['observed_minus_nominal']==0
        assert rows[8]['ice_receipt']['nominal_effect']==second['proof']['passive_target_effect']
        assert rows[8]['occupancy_receipt']['generated_high_ground']==high
    assert out['pending_chain_first_hit'] is None and not out['damage_scoring'] and es==saved


@pytest.mark.parametrize('bad',['owner','rank','target','stack','first_ref','occupancy_ref','occupancy_state','condition','ambiguous',
                                'missing_state','miss_loss','critical_type','dead_second','turn_pending','new_first','key_variant',
                                'generated_conflict','unobserved_terrain','duplicate_second','skip_alive','missing_after','pending_enemy'])
def test_reject(bad,did=1034):
    es=case(4,high=True); by={r['occurrence']:r for r in es}; keys=None
    if bad=='owner': by[8]['unit_id']=3
    elif bad=='rank': by[8]['skill_id']=10340501
    elif bad=='target': by[8]['target_id']=92
    elif bad=='stack': by[8]['direct_effects']['chain_attack_stacks']=0
    elif bad=='first_ref': by[8]['first_hit']=3
    elif bad=='occupancy_ref': by[8]['occupancy_occurrence']=3
    elif bad=='occupancy_state': by[8]['direct_effects']['high_ground_observed']=False
    elif bad=='condition': by[8]['direct_effects']['passive_target_buff_id']=330101
    elif bad=='ambiguous': by[6]['receipt']['buffs_after'].append(buff(330101))
    elif bad=='missing_state': es.remove(by[2])
    elif bad=='miss_loss': by[4]['hit_observed']=False
    elif bad=='critical_type': by[4]['critical_observed']=1
    elif bad=='dead_second': by[4]['target_hp_after']=0
    elif bad=='turn_pending': es=es[:4]+[ev(5,'turn_start',turn=2)]
    elif bad=='new_first': es=es[:4]+[occupancy(5),hit(6,4)]
    elif bad=='key_variant': keys=[921034,92103401,203401]
    elif bad=='generated_conflict': by[7]['receipt']['high_ground_observed']=False; by[8]['direct_effects']['high_ground_observed']=False
    elif bad=='unobserved_terrain': es.remove(by[7])
    elif bad=='duplicate_second': es += [occupancy(9),dict(by[8],occurrence=10,occupancy_occurrence=9)]
    elif bad=='skip_alive': es=es[:4]+[ev(5,'chain_second_skipped',first_hit=4,target_id=91,skip_observed=True)]
    elif bad=='missing_after': del by[4]['direct_effects']['chain_stacks_after']
    elif bad=='pending_enemy': es=es[:4]+[scenario(4)[3] | dict(occurrence=5)]
    with pytest.raises(ValueError): run(es,keys=keys)


def test_pending_and_skip(did=1034):
    es=case(4)[:4]; assert run(es)['pending_chain_first_hit']==4
    es[-1]['target_hp_after']=0
    es.append(ev(5,'chain_second_skipped',first_hit=4,target_id=91,skip_observed=True))
    assert run(es)['pending_chain_first_hit'] is None


@pytest.mark.parametrize('observed,shield',[(False,0),(True,0),(True,100)])
def test_no_inferred_stack(observed,shield,did=1034):
    es=case(0); es[-1].update(hit_observed=observed,hp_lost=0,shield_consumed=shield)
    cmp=run(es,0)['observations'][-1]['chain_hit']['chain_stack_comparison']
    assert cmp['nominal_after']==(1 if shield else None)


@pytest.mark.parametrize('high',[True,False])
def test_ambush_occupancy(high,did=1034):
    es=scenario(4,nested=False)[:4]
    attack=scenario(4,nested=False)[4]; attack['occurrence']=6
    attack['occupancy_occurrence']=5; attack['makiatto_ambush_effects']['high_ground_observed']=high
    es += [occupancy(5,high),attack]
    row=run(es)['observations'][-1]
    assert row['occupancy_receipt']['high_ground_observed']==high
    attack['makiatto_ambush_effects']['high_ground_observed']=not high
    with pytest.raises(ValueError,match='고지대'): run(es)


def test_missing_condition_not_complete(did=1034):
    es=case(0); del es[-1]['direct_effects']['passive_target_buff_id']
    row=run(es,0)['observations'][-1]['chain_hit']
    assert not row['ice_condition_complete'] and row['nominal_damage_for_observed_critical'] is None


def test_forced_critical_disagreement(did=1034):
    row=run(case(4,crit=True))['observations'][-1]['chain_hit']
    assert row['selected_branch']=='if_first_critical' and row['critical_probability_conflict'] is True


def test_chain_then_ambush(did=1034):
    from test_combat_makiatto_sequence import start, ambush
    es=case(4,high=True)
    attack=ambush(11,4,bid=330201)
    attack['occupancy_occurrence']=10
    attack['makiatto_ambush_effects']['high_ground_observed']=True
    es += [start(9),occupancy(10,True),attack,ev(12,'ambush_hit_confirmed',ambush_occurrence=11,hit_observed=True),
           ev(13,'enemy_action_end',action_id=1,outcome='executed')]
    out=run(es)
    assert out['observations'][-3]['ice_receipt']['selected_condition_id']==330201
    assert out['observations'][-3]['occupancy_receipt']['generated_high_ground']
    assert out['open_action_ids']==[]
