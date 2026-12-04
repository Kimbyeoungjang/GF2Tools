"""Shield/absorption ordering and Alva damage conversion, observations only."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.support_alva import compare_damage_shield, SHIELD_EFFECT_BY_RANK
from test_combat_hit_records import welrod_case
from test_combat_welrod_hypotheses import absorb_spec
from test_team_survival import REV, m, ally, e
from test_team_sequence import regular, turn
from test_combat_enemy_state import start, loss
from test_combat_observed_lifecycle import instance, change


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('instance_mode', [False, True])
@pytest.mark.parametrize('key', [0, 1])
@pytest.mark.parametrize('order', ['shield_first', 'absorption_first'])
def test_welrod_order(rank, instance_mode, key, order, did=1063):
    args, rec, _ = welrod_case(instance_mode, 'hp_lost')
    args['members'][0]['rank'] = rank
    offered = 1000
    rate = Fraction(7+2*key,10)
    shield_loss = 200 if order == 'shield_first' else min(200, offered-offered*rate)
    absorb_input = offered-shield_loss if order == 'shield_first' else offered
    gain = absorb_input*rate
    hp_loss = offered-shield_loss-gain
    event = args['events'][-1]
    event['hp_lost'] = int(hp_loss)
    if instance_mode:
        event['changes'] = [change(11,200,int(200-shield_loss))]
    else:
        event['shield_consumed'] = int(shield_loss)
    row = rec['transitions'][1]
    del row['hurt_source']
    row.update(amount=int(gain), after=200+int(gain), absorption_comparison=absorb_spec(key, int(absorb_input)))
    row['absorption_comparison']['shield_order_comparison'] = dict(damage_before_both=offered, confirmed_no_other_mitigation=True)
    saved = deepcopy((args,rec))
    result = replay_team_sequence(**args,record_observations=rec)
    comp = result.pop('record_formula_ledger')['transitions'][1]['absorption_comparison']['shield_order_comparison']
    assert comp['candidates'][order]['exact_match']
    other = 'shield_first' if order == 'absorption_first' else 'absorption_first'
    assert not comp['candidates'][other]['exact_match']
    assert comp['distinguishable'] and not comp['order_confirmed'] and not comp['damage_scoring']
    assert result == replay_team_sequence(**args) and saved == (args,rec)


@pytest.mark.parametrize('bad', ['unconfirmed','negative','pre_absorption_too_high','applied_too_high','mixed_record','mixed_reverse','mixed_formula'])
def test_welrod_order_reject(bad,did=1063):
    args, rec, _ = welrod_case(False,'hp_lost')
    row=rec['transitions'][1]
    legacy=row.pop('hurt_source')
    spec=absorb_spec(damage=1000)
    spec['shield_order_comparison']=order=dict(damage_before_both=1200,confirmed_no_other_mitigation=True)
    row['absorption_comparison']=spec
    if bad=='unconfirmed':
        order['confirmed_no_other_mitigation']=1
    elif bad=='negative':
        order['damage_before_both']=-1
    elif bad=='pre_absorption_too_high':
        order['damage_before_both']=999
    elif bad=='applied_too_high':
        order['damage_before_both']=129
        spec['damage_before_absorption']=100
    elif bad in ('mixed_record','mixed_reverse'):
        rec['transitions'].insert(1,dict(rec['transitions'][0],record_scope_id=10))
        legacy_row=dict(row,record_scope_id=10,hurt_source=legacy)
        del legacy_row['absorption_comparison']
        rec['transitions'].insert(2 if bad=='mixed_record' else 3,legacy_row)
    else:
        row['formula_comparison']=dict(formula_id=106307121,other_operands={'2:1:10630702':1},confirmed_mapping=True)
    with pytest.raises(ValueError):
        replay_team_sequence(**args,record_observations=rec)


@pytest.mark.parametrize('capacity,shield,hp,damage', [(0,0,500,1000),(300,200,50,1000),(1000,0,50,1000),(1000,1000,50,100)])
def test_welrod_order_boundaries(capacity,shield,hp,damage,did=1063):
    from gfl2tool.services.doll_combat.bulwark_welrod import compare_shield_order
    rate=Fraction(7,10)
    result=compare_shield_order(rate,Fraction(capacity),0,0,
                dict(damage_before_both=damage,confirmed_no_other_mitigation=True),
                dict(before=dict(shield=shield,hp=hp),observed_hp_lost=0,observed_shield_consumed=0))
    for model in result['candidates'].values():
        p={k:Fraction(v) for k,v in model['exact_prediction'].items()}
        assert p['record_gain']<=capacity and p['shield_loss']<=shield and p['hp_loss']<=hp
        assert p['record_gain']+p['shield_loss']+p['hp_loss']+Fraction(model['exact_unapplied_hp'])==damage
    assert result['distinguishable']==bool(shield)


def alva_case(rank, fid, old=0, after=240, two=True):
    bid=SHIELD_EFFECT_BY_RANK[rank][0]
    events=[turn(),ally(2,2,shield=old),e(3,'ally_shield_instances_start',unit_id=2,instances=[instance(11,old,buff=bid)] if old else [])]
    if two:
        events.extend([ally(4,3,shield=0),e(5,'ally_shield_instances_start',unit_id=3,instances=[])])
    n=len(events)+1
    events.extend([start(n),regular(n+1,sid=10650501 if rank<4 else 10650502,rank=rank,element='ice'),
                   dict(loss(n+2,n+1,hp=1000,shield=100),damage_offered='1200.125')])
    link=dict(formula_id=fid,initial_attack=1000,confirmed_mapping=True)
    events.append(e(n+3,'ally_shield_instance_grant',unit_id=2,instance=instance(11,after,buff=bid),amount_before=old,nominal_from_previous_hit=link))
    if two:
        events.append(e(n+4,'ally_shield_instance_grant',unit_id=3,instance=instance(12,after,buff=bid),amount_before=0,nominal_from_previous_hit=dict(link)))
    return dict(revision=REV,members=[m(1,1065,rank),m(2,1022),m(3,1022)],model=SEQUENCE_MODEL,tololo_initial=[],events=events)


PATHS=[(r,106505015 if r<4 else 106505025) for r in range(7)]+[(r,106504122) for r in range(4,7)]


@pytest.mark.parametrize('rank,fid',PATHS)
@pytest.mark.parametrize('old,after',[(0,240),(1900,2000),(2990,3200)])
def test_alva_conversion(rank,fid,old,after,did=1065):
    args=alva_case(rank,fid,old,after)
    saved=deepcopy(args)
    result=replay_team_sequence(**args)
    grants=result['shield_instance_ledger']['transitions'][-2:]
    rate=Fraction(3,10) if fid==106505025 else Fraction(1,5)
    cap=3000 if rank==6 else 2000
    for i, grant in enumerate(grants):
        comp=grant['nominal_comparison']['alva_conversion']
        before=old if i==0 else 0
        for basis, damage in [('offered',Fraction('1200.125')),('applied',Fraction(1100))]:
            nominal=damage*rate
            limited=min(nominal,max(0,cap-before))
            actual=comp['candidates'][basis]
            assert Fraction(actual['exact_raw_return'])==nominal*1000
            assert Fraction(actual['exact_capped_gain'])==limited
            assert Fraction(actual['exact_observed_minus_capped'])==after-before-limited
        assert comp['observed_above_cap']==(after>cap)
        assert not comp['conversion_order_confirmed'] and not comp['damage_scoring']
        assert grant['nominal_comparison']['alva_hit_record_link']['recipients']==[2,3][:i+1]
    assert args==saved
    baseline=deepcopy(args)
    for event in baseline['events'][-2:]:
        del event['nominal_from_previous_hit']
    assert result['expected_total']==replay_team_sequence(**baseline)['expected_total']


@pytest.mark.parametrize('bad',['rank','buff','formula','unconfirmed','different_input','different_formula','duplicate_target','stale','no_offered','other_shield','wrong_provider','initial_zero'])
def test_alva_conversion_reject(bad,did=1065):
    args=alva_case(6,106505025)
    events=args['events']
    link=events[-1]['nominal_from_previous_hit']
    if bad=='rank':
        args['members'][0]['rank']=5
        events[-4]['hit']['selection']['rank']=5
    elif bad=='buff':
        events[-1]['instance']['buff_id']=10650802
    elif bad=='formula':
        link['formula_id']=106505015
    elif bad=='unconfirmed':
        link['confirmed_mapping']=False
    elif bad=='different_input':
        link['initial_attack']=1200
    elif bad=='different_formula':
        link['formula_id']=106504122
    elif bad=='duplicate_target':
        events[-1]['unit_id']=2
    elif bad=='stale':
        events.insert(-1,turn(events[-1]['occurrence'],2))
        events[-1]['occurrence']+=1
    elif bad=='no_offered':
        del events[-3]['damage_offered']
    elif bad=='other_shield':
        events[1]['shield']=100
        events[2]['instances']=[instance(99,100,buff=10650803)]
    elif bad=='wrong_provider':
        events[-1]['instance']['source_id']=2
    else:
        link['initial_attack']=0
    saved=deepcopy(args)
    with pytest.raises(ValueError):
        replay_team_sequence(**args)
    assert args==saved


def test_alva_cap_discriminates(did=1065):
    result=compare_damage_shield(0,10650801,106505015,1000,1999,2000,1000,900)
    assert not result['distinguishable']
    assert all(c['exact_match'] for c in result['candidates'].values())
