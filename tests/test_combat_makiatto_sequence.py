"""Cross-ledger action identity and observed taunt/ambush/imprint ordering."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_makiatto_ice import buff
from test_combat_makiatto_effects import effects


def ev(n, kind, **kw):
    return dict(event=kind, occurrence=n, **kw)


def receipt(n, stream, kind, **kw):
    return ev(n,stream,receipt=dict(event=kind,**kw))


def start(n, action=1, enemy=91, target=2, ref=None, parent=None, active=True):
    return ev(n,'enemy_action_start',action_id=action,enemy_id=enemy,attack_target_kind='other' if ref is None else 'summon',
              attack_target_id=target,taunt_pulse_occurrence=ref,parent_action_id=parent,active_attack_observed=active)


def ambush(n, rank, action=1, enemy=91, bid=330101, distance=3):
    proof=effects(); proof.update(imprint_observed=True)
    if bid is not None: proof['passive_target_buff_id']=bid
    return ev(n,'makiatto_ambush_observed',unit_id=2,target_id=enemy,skill_id=103404011,
              buff_id=10340401 if rank<2 else 10340402 if rank<6 else 10340403,enemy_action_id=action,
              distance=distance,effective_attack=1000,activation_observed=True,before_enemy_active_attack=True,shield_effect_observed=True,
              damage_context=dict(target_defense=1000,weakness_count=0,cover_multiplier=1,crit_rate_percent=30,crit_damage_percent=150,damage_bonus_percent=0),
              makiatto_ambush_effects=proof)


def scenario(rank, bid=330101, distance=3, nested=True):
    return [ev(1,'turn_start',turn=1),receipt(2,'ice','state_observed',target_id=91,buffs=[buff(bid,2 if bid in (330101,330102) else 1)]),
            receipt(3,'ice','state_observed',target_id=92,buffs=[]),start(4),ambush(5,rank,bid=bid,distance=distance),
            ev(6,'ambush_hit_confirmed',ambush_occurrence=5,hit_observed=True),
            receipt(7,'imprint','summon_spawn',attack_occurrence=5,summon_id=7,model_id=103409,tile_id=20),
            receipt(8,'imprint','summon_pulse',summon_id=7,phase='spawn',action_id=None,targets=[dict(id=91,distance=1),dict(id=92,distance=3)],complete_targets_observed=True,buff_targets=[91,92],immediate_targets=[92])]+(
            [start(9,2,92,7,8,1),ambush(10,rank,2,92,None),ev(11,'enemy_action_end',action_id=2,outcome='executed')] if nested else [])+[
            ev(12,'enemy_action_end',action_id=1,outcome='executed'),ev(13,'enemy_ice_end',action_id=1,buffs_after=[buff(330201)],isolated_observed=True)]


def run(es,rank=4,keys=None,did=1034):
    return resolve_doll_mechanics(revision='1216453',doll_id=did,rank=rank,mechanic='makiatto_sequence_observations',
        state=dict(owner_id=2,key_ids=[921034,92103401] if keys is None else keys,events=es))['result']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('bid',[330101,330102,330201])
@pytest.mark.parametrize('distance',[0,9])
@pytest.mark.parametrize('nested',[False,True])
def test_chain(rank,bid,distance,nested,did=1034):
    es=scenario(rank,bid,distance,nested); original=deepcopy(es); out=run(es,rank)
    rows={r['occurrence']:r for r in out['observations']}
    h=rows[5]['ambush']; ice=rows[5]['ice_receipt']
    assert h['makiatto_effect_proof']['passive_target_effect']==ice['nominal_effect']
    assert rows[8]['receipt']['spawn_immediate_exception_matches']
    assert rows[13]['ice_receipt']['conversion_matches'] is (None if bid==330201 else True)
    if nested:
        assert rows[10]['taunt']['pulse_occurrence']==8 and rows[10]['ambush']['used_this_turn']==2
        assert rows[10]['ice_receipt']['active_condition_ids']==[]
    assert out['open_action_ids']==[] and out['imprint']['summons'][7]['active']
    assert not out['damage_scoring'] and not out['automatic_activation'] and es==original


@pytest.mark.parametrize('bad',['keys','owner','enemy','nonactive','distance','false_hit','unknown_summon','bad_pulse','wrong_parent','not_immediate','cleansed_taunt','removed_summon','duplicate_action','wrong_end','turn_mid','wrong_ice','unbound_ice','wrong_condition','nested_occurrence','fake_ambush','unconfirmed_hit','cancelled_end','late_spawn_pulse','after_action_spawn','ally_effect','state_after'])
def test_invalid(bad,did=1034):
    es=scenario(4); keys=None; by={e['occurrence']:e for e in es}
    if bad=='keys': keys=[921034]
    elif bad=='owner': by[5]['unit_id']=3
    elif bad=='enemy': by[5]['target_id']=92
    elif bad=='nonactive': by[4]['active_attack_observed']=False
    elif bad=='distance': by[5]['distance']=10
    elif bad=='false_hit': by[6]['hit_observed']=False
    elif bad=='unknown_summon': by[9]['attack_target_id']=8
    elif bad=='bad_pulse': by[9]['taunt_pulse_occurrence']=7
    elif bad=='wrong_parent': by[9]['parent_action_id']=None
    elif bad=='not_immediate': by[8]['receipt']['immediate_targets']=[]
    elif bad in ('cleansed_taunt','removed_summon'):
        for e in es:
            if e['occurrence']>=9: e['occurrence']+=1
        es.insert(8,receipt(9,'imprint','taunt_status',summon_id=7,target_id=92,active_observed=False) if bad=='cleansed_taunt' else receipt(9,'imprint','summon_remove',summon_id=7))
    elif bad=='duplicate_action': by[9]['action_id']=1
    elif bad=='wrong_end': by[11]['action_id']=1
    elif bad=='turn_mid': by[9].clear(); by[9].update(ev(9,'turn_start',turn=2))
    elif bad=='wrong_ice': by[13]['action_id']=2
    elif bad=='unbound_ice': by[13].clear(); by[13].update(receipt(13,'ice','target_action_end',target_id=91,buffs_after=[],isolated_observed=True))
    elif bad=='wrong_condition': by[5]['makiatto_ambush_effects']['passive_target_buff_id']=330201
    elif bad=='nested_occurrence': by[2]['receipt']['occurrence']=2
    elif bad=='fake_ambush': by[5].clear(); by[5].update(receipt(5,'imprint','attack',skill_id=103404011,target_id=91,hit_observed=True))
    elif bad=='unconfirmed_hit': es.remove(by[6])
    elif bad=='cancelled_end': by[12]['outcome']='cancelled'
    elif bad=='late_spawn_pulse': by[8].clear(); by[8].update(receipt(8,'ice','passive_probe',target_id=91,element='ice',selected_buff_id=330101)); es.insert(8,receipt(9,'imprint','summon_pulse',summon_id=7,phase='spawn',action_id=None,targets=[],complete_targets_observed=True,buff_targets=[],immediate_targets=[])); es=es[:9]
    elif bad=='after_action_spawn': es=es[:6]+[ev(7,'enemy_action_end',action_id=1,outcome='executed'),dict(by[7],occurrence=8)]
    elif bad=='ally_effect': by[5]['alva_ally_ice_observation']={}
    elif bad=='state_after': by[5]['observed_state_after']={}
    with pytest.raises(ValueError): run(es,keys=keys)


def test_incomplete_is_not_auto_trigger(did=1034):
    es=scenario(4)[:4]; out=run(es)
    assert out['open_action_ids']==[1] and out['imprint']['summons']=={} and len(out['observations'])==4


def test_nonactive_taunt_not_automatic(did=1034):
    es=scenario(4)[:9]; es[-1]['active_attack_observed']=False
    out=run(es); assert out['open_action_ids']==[1,2] and out['actions'][2]['taunt'] is not None


def test_unknown_hit_not_miss(did=1034):
    out=run(scenario(4)[:5]); assert out['observations'][-1]['hit_observed'] is None
    assert not out['imprint']['observations']


def test_immediate_reuse(did=1034):
    es=scenario(4)[:11]
    es.append(start(12,3,92,7,8,1))
    with pytest.raises(ValueError,match='미사용'): run(es)


def test_ambiguous_ice(did=1034):
    es=scenario(4)[:5]; es[1]['receipt']['buffs'].append(buff(330201))
    with pytest.raises(ValueError,match='우선순위'): run(es)


def test_stale_terrain(did=1034):
    es=scenario(4)[:10]
    es.append(receipt(11,'imprint','terrain_spawn',attack_occurrence=5,terrain_id=1,tile_id=10,candidates=[dict(id=10,distance=1,empty=True)],complete_candidates_observed=True))
    with pytest.raises(ValueError,match='직전 공격'): run(es)
