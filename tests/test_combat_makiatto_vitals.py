"""Own shield and gauge observations in the Makiatto sequence."""
from copy import deepcopy
from fractions import Fraction
import json
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_makiatto_sequence import ev, receipt, start, ambush
from test_combat_makiatto_chain import occupancy, hit
from test_combat_makiatto_ice import buff


def run(es, rank=6, *, points=6, shield=0, effect=False):
    return resolve_doll_mechanics(revision='1216453', doll_id=1034, rank=rank,
        mechanic='makiatto_sequence_observations', state=dict(owner_id=2,key_ids=[921034,92103401],events=es,
        vitals=dict(point_cap=6,initial_points=points,initial_shield=shield,shield_effect_observed=effect)))['result']


def shield_cast(n, rank, before=6, after=6, attack=1000, hp=1000, old=0, new=800, active=False):
    return ev(n,'shield_cast',unit_id=2,skill_id=10340401 if rank<2 else 10340402 if rank<6 else 10340403,
              points_before=before,points_after=after,spent_points=before-after,initial_attack=attack,max_hp=hp,
              shield_before=old,shield_after=new,effect_before=active,effect_after=True,isolated_grant_observed=True)


def chain_cast(n, rank, before=6, after=3):
    return ev(n,'chain_cast',unit_id=2,skill_id=10340501 if not rank else 10340502,
              points_before=before,points_after=after,spent_points=before-after)


def change(n, old, new, active=True, after=False, aid=None):
    return ev(n,'shield_change',unit_id=2,shield_before=old,shield_after=new,effect_before=active,effect_after=after,
              reason='external_change' if aid is None else 'enemy_damage',enemy_action_id=aid,
              shield_consumed=None if aid is None else old-new)


def gain(n, ref, before, after):
    return ev(n,'leap_refund',unit_id=2,cast_occurrence=ref,points_before=before,points_after=after,isolated_gain_observed=True)


def end(n, aid, ref=None, before=0, after=0):
    return ev(n,'own_action_end',unit_id=2,action_id=aid,gain=None if ref is None else dict(cast_occurrence=ref,
              points_before=before,points_after=after,isolated_gain_observed=True))


def scenario(rank=6, spent=3, after=6):
    es=[ev(1,'turn_start',turn=1),receipt(2,'ice','state_observed',target_id=91,buffs=[buff(330101)]),
        chain_cast(3,rank,6,6-spent),occupancy(4),hit(5,rank,crit=True)]
    if rank:
        es += [occupancy(6),hit(7,rank,before=1,after=2,crit=True,first=5)]
    amount=600 if rank<2 else 800
    es += [shield_cast(8,rank,6-spent,6-spent,new=amount),gain(9,8,6-spent,after),
           start(10),ambush(11,rank),ev(12,'enemy_action_end',action_id=1,outcome='executed'),
           change(13,amount,0,aid=1)]
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('attack',[0,'1000.125',3000])
@pytest.mark.parametrize('hp',[1,'1000.25',3000])
@pytest.mark.parametrize('old',[0,100])
def test_shield_formula(rank,attack,hp,old,did=1034):
    nominal=min(Fraction(attack)*(Fraction(65,100) if rank<2 else Fraction(8,10)),Fraction(hp)*(Fraction(6,10) if rank<2 else Fraction(8,10)))
    es=[ev(1,'turn_start',turn=1),shield_cast(2,rank,attack=attack,hp=hp,old=old,new=10,active=bool(old))]
    original=deepcopy(es); result=run(es,rank,shield=old,effect=bool(old))['vitals']; row=result['observations'][0]
    assert Fraction(row['shield_formula']['targets'][0]['base_capped_without_other_modifiers'])==nominal
    assert row['observed_minus_nominal']==(None if old else 10-nominal)
    assert result['current_shield']==10 and result['shield_effect_observed'] and es==original


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('spent',range(7))
def test_linked_refund_and_ambush(rank,spent,did=1034):
    es=scenario(rank,spent); original=deepcopy(es); result=run(es,rank); v=result['vitals']; rows={r['occurrence']:r for r in result['observations']}
    assert rows[5]['cast_occurrence']==3
    proof=rows[9]['vitals_receipt']['gain']
    assert proof['refund_cast_occurrences']==[3] and proof['display_nominal_gain']==spent and proof['observed_minus_display']==0
    assert proof['observed_minus_raw']==max(0,spent-2)
    assert rows[11]['vitals_receipt']['latest_shield_cast_occurrence']==8
    assert v['current_shield']==0 and not v['shield_effect_observed'] and v['current_points']==6
    assert v['pending_cast_occurrence'] is None and not v['damage_scoring'] and es==original


@pytest.mark.parametrize('before',range(7))
def test_action_end(before,did=1034):
    rank=6
    es=[ev(1,'turn_start',turn=1),shield_cast(2,rank,before,before),end(3,1,2,before,min(6,before+2)),
        ev(4,'turn_start',turn=2),end(5,2,2,min(6,before+2),min(6,before+4))]
    v=run(es,rank,points=before)['vitals']
    assert v['current_points']==min(6,before+4)
    assert all(r['observed_minus_display']==0 for r in v['resource']['observations'])
    with pytest.raises(ValueError): run(es+[end(6,3,2,v['current_points'],6)],rank,points=before)


@pytest.mark.parametrize('bad',['wrong_owner','wrong_rank','spend','point_gap','shield_gap','effect_gap','no_cast','wrong_cast',
    'second_cast','pending_turn','pending_enemy','raw_bypass','refund_ref','refund_duplicate','refund_gap','refund_unisolated',
    'ambush_inactive','damage_target','damage_cancelled','damage_stale','damage_amount','damage_duplicate','effect_type','shield_bool',
    'external_damage','wrong_action_ref','chain_pending','action_wrong_rank','action_duplicate','action_ref'])
def test_reject(bad,did=1034):
    es=scenario(); by={r['occurrence']:r for r in es}; rank=6
    if bad=='wrong_owner': by[8]['unit_id']=9
    elif bad=='wrong_rank': by[8]['skill_id']=10340402
    elif bad=='spend': by[3]['spent_points']=2
    elif bad=='point_gap': by[8]['points_before']=4
    elif bad=='shield_gap': by[8]['shield_before']=1
    elif bad=='effect_gap': by[8]['effect_before']=True
    elif bad=='no_cast': es.remove(by[3])
    elif bad=='wrong_cast': by[3]['skill_id']=10340501
    elif bad=='second_cast': es=es[:3]+[chain_cast(4,6,3,2)]
    elif bad=='pending_turn': es=es[:3]+[ev(4,'turn_start',turn=2)]
    elif bad=='pending_enemy': es=es[:3]+[start(4)]
    elif bad=='raw_bypass': es=es[:2]+[receipt(3,'imprint','attack',skill_id=10340502,target_id=91,hit_observed=True)]
    elif bad=='refund_ref': by[9]['cast_occurrence']=3
    elif bad=='refund_duplicate': es.insert(es.index(by[10]),gain(10,8,6,6)); es=es[:es.index(by[10])]
    elif bad=='refund_gap': by[9]['points_before']=2
    elif bad=='refund_unisolated': by[9]['isolated_gain_observed']=False
    elif bad=='ambush_inactive': by[8]['effect_after']=False
    elif bad=='damage_target': by[10]['attack_target_id']=3
    elif bad=='damage_cancelled': by[12]['outcome']='cancelled'
    elif bad=='damage_stale': es.insert(-1,ev(13,'turn_start',turn=2)); by[13]['occurrence']=14
    elif bad=='damage_amount': by[13]['shield_consumed']=799
    elif bad=='damage_duplicate': es.append(change(14,0,0,False,False,1))
    elif bad=='effect_type': by[8]['effect_after']=1
    elif bad=='shield_bool': by[8]['shield_after']=True
    elif bad=='external_damage': by[13]['reason']='external_change'
    elif bad=='wrong_action_ref': by[13]['enemy_action_id']=2
    elif bad=='chain_pending': es=es[:5]+[shield_cast(6,6,3,3)]
    elif bad=='action_wrong_rank': rank=4; es=[ev(1,'turn_start',turn=1),shield_cast(2,rank),end(3,1,2,6,6)]
    elif bad=='action_duplicate': es=[ev(1,'turn_start',turn=1),end(2,1),end(3,1)]
    elif bad=='action_ref': es=[ev(1,'turn_start',turn=1),end(2,1,1,6,6)]
    with pytest.raises(ValueError): run(es,rank)


def test_effect_not_inferred_from_amount(did=1034):
    es=[ev(1,'turn_start',turn=1),receipt(2,'ice','state_observed',target_id=91,buffs=[]),start(3),ambush(4,6,bid=None)]
    with pytest.raises(ValueError): run(es,shield=800,effect=False)
    assert run(es,shield=0,effect=True)['observations'][-1]['vitals_receipt']['shield_amount_observed']==0


def test_explicit_external_gap(did=1034):
    es=[ev(1,'turn_start',turn=1),ev(2,'resource_change',unit_id=2,points_before=6,points_after=1,reason='other_observed'),
        shield_cast(3,6,1,0),change(4,800,500,after=True)]
    v=run(es)['vitals']
    assert v['current_points']==0 and v['current_shield']==500 and v['observations'][0]['nominal_gain'] is None


def test_cli(tmp_path,capsys,did=1034):
    from gfl2tool.cli import main
    p=tmp_path/'input.json'
    p.write_text(json.dumps(dict(revision='1216453',doll_id=1034,rank=6,mechanic='makiatto_sequence_observations',
        state=dict(owner_id=2,key_ids=[921034,92103401],events=scenario(),vitals=dict(point_cap=6,initial_points=6,
        initial_shield=0,shield_effect_observed=False)))),encoding='utf-8')
    main(['combat-doll-mechanics',str(p)])
    assert 'current_points' in capsys.readouterr().out


def test_spent_shield_and_reactivation(did=1034):
    es=scenario()+[start(14,2),ambush(15,6,2)]
    with pytest.raises(ValueError,match='보호막 효과 활성'): run(es)
    es=scenario()+[change(14,0,500,False,True),start(15,2),ambush(16,6,2)]
    assert run(es)['observations'][-1]['vitals_receipt']['shield_amount_observed']==500


def test_two_casts_one_turn(did=1034):
    es=scenario(0,2)[:5]+[chain_cast(6,0,4,1),occupancy(7),hit(8,0,before=1,after=2),
        shield_cast(9,0,1,1,new=600),gain(10,9,1,6)]
    row=run(es,0)['vitals']['resource']['observations'][0]
    assert row['refund_cast_occurrences']==[3,6] and row['display_nominal_gain']==5


def test_unisolated_shield_no_nominal_difference(did=1034):
    cast=shield_cast(2,6); cast['isolated_grant_observed']=False
    assert run([ev(1,'turn_start',turn=1),cast])['vitals']['observations'][0]['observed_minus_nominal'] is None
