"""Shared observed action, damage, and recipient shield continuity."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_makiatto_sequence import ev, scenario, run, start, ambush
from test_combat_makiatto_alva_chain import snapshot, FIELD


def damage(offered=1000, hp=500, shield=100, crit=None):
    return dict(damage_offered=offered, hp_lost=hp, shield_consumed=shield, critical_observed=crit)


def counter(n, rank, action=1, target=91):
    return ev(n, 'alva_counter', provider_rank=rank, provider_hp=1000, receipt=dict(
        event='alva_counter_observed', unit_id=1, target_id=target, skill_id=106505111,
        buff_id=10650501 if rank<4 else 10650502, enemy_action_id=action, distance=8,
        effective_attack=1000, activation_observed=True, before_enemy_attack=True,
        damage_context=dict(target_defense=1000, weakness_count=0, cover_multiplier=1,
                            crit_rate_percent=20, crit_damage_percent=150, damage_bonus_percent=0)))


def shield_state(n, rank, before=None, after=1000, iid=1):
    return ev(n, 'alva_shield_state', provider_id=1, provider_rank=rank, recipient_id=2,
              before=before, after=after, instance_id=iid)


def bridge_case(rank, alva_rank, *, offered=1000, hp=500, shield=100, old=1000, gain=None):
    es = scenario(rank, nested=False)[:4]
    rate=Fraction(2 if alva_rank<4 else 3, 10)
    cap=3000 if alva_rank==6 else 2000
    if gain is None:
        gain=min(max(0,cap-old),int(offered*rate))
    new=old+gain
    es += [shield_state(5,alva_rank,after=old,iid=1 if old else None), counter(6,alva_rank),
           ev(7,'alva_counter_damage',counter_occurrence=6,target_id=91,damage=damage(offered,hp,shield)),
           ev(8,'alva_shield_conversion',damage_occurrence=7,recipient_id=2,before=old,after=new,
              instance_id=1 if new else None,initial_attack=1000),ambush(9,rank),
           ev(10,'ambush_hit_confirmed',ambush_occurrence=9,hit_observed=True,damage_observation=damage(1500,800,100,True)),
           ev(11,'enemy_action_end',action_id=1,outcome='executed')]
    es[8][FIELD]=snapshot(es[8],alva_rank,amount=new,stacks=(new+999)//1000,target=False,vulnerability=None)
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('alva_rank',range(7))
@pytest.mark.parametrize('old',[0,1000,1900,2900])
def test_counter_conversion_support(rank,alva_rank,old,did=1034):
    es=bridge_case(rank,alva_rank,old=old); original=deepcopy(es)
    result=run(es,rank); rows={r['occurrence']:r for r in result['observations']}
    c=rows[6]['counter']; cv=rows[8]['conversion_comparison']; a=rows[9]['ambush']; p=a['alva_ally_ice_projection']
    assert c['nominal_attack_component']==600 and c['nominal_stability_damage']==4 and c['used_this_turn']==1
    rate=Fraction(2 if alva_rank<4 else 3,10); cap=3000 if alva_rank==6 else 2000
    for basis, value in [('offered',1000),('applied',600)]:
        assert Fraction(cv['candidates'][basis]['exact_capped_gain'])==min(max(0,cap-old),value*rate)
    assert cv['candidates']['offered']['exact_match']
    assert p['shield_continuity_checked'] and Fraction(p['shield_stack_proof']['exact_shield'])==es[7]['after']
    assert Fraction(p['damage_comparison']['after']['exact_observed_minus_selected'])==1500-p['after']['critical_hit']
    assert Fraction(a['damage_comparison']['exact_observed_minus_selected'])==1500-p['before']['critical_hit']
    assert not result['damage_scoring'] and not result['team_ledger_integrated'] and es==original


@pytest.mark.parametrize('critical',[True,False,None])
@pytest.mark.parametrize('supported',[True,False])
def test_ambush_comparison(critical,supported,did=1034):
    es=scenario(4)[:6]; es[-1]['damage_observation']=damage(1234,500,100,critical)
    if supported: es[-2][FIELD]=snapshot(es[-2],6)
    h=run(es)['observations'][-2]['ambush']; c=h['damage_comparison']
    assert Fraction(c['exact_observed_minus_normal'])==1234-h['research_damage']['normal_hit']
    assert c['exact_observed_minus_selected'] is None if critical is None else Fraction(c['exact_observed_minus_selected'])==1234-h['research_damage']['critical_hit' if critical else 'normal_hit']
    assert ('alva_ally_ice_projection' in h)==supported


@pytest.mark.parametrize('bad',['wrong_target','wrong_action','bad_rank','dead','self','distance','phase','duplicate','stale_damage','damage_target','overkill','negative','bad_critical','wrong_recipient','wrong_before','wrong_ref','decrease','wrong_instance','wrong_snapshot_amount','wrong_snapshot_source','wrong_snapshot_id','missing_shield','provider_changed','rank_changed','missing_init','miss','stale_conversion','non_integer_id'])
def test_invalid_bridge(bad,did=1034):
    es=bridge_case(4,6); by={r['occurrence']:r for r in es}; p=by[6]['receipt']; s=by[9][FIELD]
    if bad=='wrong_target': p['target_id']=92
    elif bad=='wrong_action': p['enemy_action_id']=2
    elif bad=='bad_rank': p['buff_id']=10650501
    elif bad=='dead': by[6]['provider_hp']=0
    elif bad=='self': p['unit_id']=2
    elif bad=='distance': p['distance']=9
    elif bad=='phase': p['before_enemy_attack']=False
    elif bad=='duplicate': es=es[:6]+[counter(7,6)]
    elif bad=='stale_damage': by[7]['counter_occurrence']=5
    elif bad=='damage_target': by[7]['target_id']=92
    elif bad=='overkill': by[7]['damage']['damage_offered']=599
    elif bad=='negative': by[7]['damage']['hp_lost']=-1
    elif bad=='bad_critical': by[10]['damage_observation']['critical_observed']=1
    elif bad=='wrong_recipient': by[8]['recipient_id']=3
    elif bad=='wrong_before': by[8]['before']=999
    elif bad=='wrong_ref': by[8]['damage_occurrence']=6
    elif bad=='decrease': by[8]['after']=999
    elif bad=='wrong_instance': by[8]['instance_id']=2
    elif bad=='wrong_snapshot_amount': s['shield_instances'][0]['amount']+=1
    elif bad=='wrong_snapshot_source': s['shield_instances'][0]['source_id']=3
    elif bad=='wrong_snapshot_id': s['shield_instances'][0]['instance_id']=3
    elif bad=='missing_shield': s['shield_instances']=[]; s['effect'].pop('shield_stacks')
    elif bad=='provider_changed': p['unit_id']=3
    elif bad=='rank_changed': by[6]['provider_rank']=5
    elif bad=='missing_init': es.remove(by[5])
    elif bad=='miss': by[10]['hit_observed']=False
    elif bad=='stale_conversion': es=es[:8]+[dict(by[8],occurrence=9)]
    elif bad=='non_integer_id': by[7]['target_id']=True
    with pytest.raises(ValueError): run(es)


def test_ambush_incomplete_condition(did=1034):
    es=scenario(4)[:6]; es[-2]['makiatto_ambush_effects'].pop('passive_target_buff_id')
    es[-2][FIELD]=snapshot(es[-2],6); es[-1]['damage_observation']=damage()
    h=run(es)['observations'][-2]['ambush']
    assert h['damage_comparison'] is None and h['alva_ally_ice_projection']['damage_comparison'] is None


def test_counter_after_ambush(did=1034):
    es=scenario(4)[:6]+[counter(7,6),ev(8,'alva_counter_damage',counter_occurrence=7,target_id=91,damage=damage()),
                       ev(9,'enemy_action_end',action_id=1,outcome='executed')]
    out=run(es); assert out['alva_bridge']['counters'][0]['occurrence']==7 and not out['automatic_activation']


def test_counter_limit_turn_reset(did=1034):
    es=[ev(1,'turn_start',turn=1)]
    for i in range(3):
        n=2+i*3; es += [start(n,action=i+1,active=False),counter(n+1,6,i+1),ev(n+2,'enemy_action_end',action_id=i+1,outcome='executed')]
    fourth=[start(11,action=4),counter(12,6,4)]
    with pytest.raises(ValueError): run(es+fourth)
    out=run(es+[ev(11,'turn_start',turn=2),start(12,action=4),counter(13,6,4)])
    assert [c['used_this_turn'] for c in out['alva_bridge']['counters']]==[1,2,3,1]


def test_shield_external_continuity_and_retired_id(did=1034):
    es=[ev(1,'turn_start',turn=1),shield_state(2,6),shield_state(3,6,1000,0,None)]
    with pytest.raises(ValueError): run(es+[shield_state(4,6,0,500,1)])
    out=run(es+[shield_state(4,6,0,500,2)])
    assert out['alva_bridge']['recipient_shield']['instance_id']==2


def test_snapshot_without_stacks_still_checks_continuity(did=1034):
    es=bridge_case(4,6); s=es[8][FIELD]; s['effect'].pop('shield_stacks'); s['shield_instances'][0]['amount']=500
    with pytest.raises(ValueError,match='원장'): run(es)


@pytest.mark.parametrize('alva_rank',range(7))
@pytest.mark.parametrize('after',[0,500,1000])
def test_shield_change_between_chain_hits(alva_rank,after,did=1034):
    from test_combat_makiatto_chain import case
    es=case(4,changed=False)
    # Shift first occupancy and hit, leave room for an initial state.
    es[2]['occurrence']=4
    es[3].update(occurrence=5,occupancy_occurrence=4)
    es[-1]['first_hit']=5
    es.insert(2,shield_state(3,alva_rank))
    es.insert(5,shield_state(6,alva_rank,1000,after,1 if after else None))
    first,second=es[4],es[-1]
    first[FIELD]=snapshot(first,alva_rank,amount=1000,stacks=1)
    second[FIELD]=snapshot(second,alva_rank,amount=after,stacks=1 if after else 0)
    out=run(es); hits=[r['chain_hit'] for r in out['observations'] if 'chain_hit' in r]
    assert [Fraction(h['alva_ally_ice_projection']['shield_stack_proof']['exact_shield']) for h in hits]==[1000,after]
    assert all(h['alva_ally_ice_projection']['shield_continuity_checked'] for h in hits)


def test_conversion_mismatch_retains_observation(did=1034):
    es=bridge_case(4,6,gain=42)
    out=run(es); cv=out['observations'][7]['conversion_comparison']
    assert all(not v['exact_match'] for v in cv['candidates'].values())
    assert out['alva_bridge']['recipient_shield']['amount']=='1042'
    assert not cv['conversion_order_confirmed']
