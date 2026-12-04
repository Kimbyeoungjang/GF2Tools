"""Pro target continuity and independent provider/recipient shield observations."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_makiatto_variant import pro_case, run as run_pro
from test_combat_makiatto_targets import values, state
from test_combat_makiatto_sequence import ev, run, start
from test_combat_makiatto_alva_counter import counter, damage, shield_state


def pro_events(rank, hp=500, shield=100, critical=False):
    es = pro_case(rank, 0, 4)
    es[2]['occurrence'] = 4
    es[3].update(occurrence=5, cast_occurrence=4)
    es.insert(2, state(3, 91, values(hp+200, shield, 9)))
    es[3]['receipt']['observed_critical'] = critical
    es[3]['pro_damage_observation'] = damage(650, hp, shield, critical)
    es[3]['target_after'] = values(200, 0, 7)
    return es


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('critical', [False, True])
@pytest.mark.parametrize('hp,shield', [(0,0),(0,100),(500,100),(650,0)])
def test_pro_continuity(rank, critical, hp, shield, did=1034):
    es = pro_events(rank, hp, shield, critical)
    saved = deepcopy(es)
    out = run_pro(es, rank, pro=True, points=0)
    hit = out['observations'][3]
    r = hit['target_receipt']
    assert r['hp_lost'] == hp and r['shield_consumed'] == shield
    assert r['nominal_stability_damage'] == 2 and r['observed_stability_delta'] == -2
    assert out['target_ledger']['targets'][91] == values(200, 0, 7)
    assert out['vitals']['current_points'] == 4
    assert hit['ice_receipt']['damage_offered'] == 650
    assert es == saved and not out['damage_scoring']


@pytest.mark.parametrize('bad', ['missing_loss','missing_after','wrong_hp','wrong_shield','wrong_offered','wrong_critical','unknown_critical','missing_initial','dead','unrelated','null','overkill','wrong_rank','wrong_key'])
def test_pro_invalid(bad, did=1034):
    es = pro_events(4)
    hit = es[3]
    kwargs = dict(pro=True, points=0)
    if bad == 'missing_loss': del hit['pro_damage_observation']
    elif bad == 'missing_after': del hit['target_after']
    elif bad == 'wrong_hp': hit['target_after']['hp'] += 1
    elif bad == 'wrong_shield': hit['target_after']['shield'] += 1
    elif bad == 'wrong_offered': hit['pro_damage_observation']['damage_offered'] += 1
    elif bad == 'wrong_critical': hit['pro_damage_observation']['critical_observed'] = True
    elif bad == 'unknown_critical': hit['pro_damage_observation']['critical_observed'] = None
    elif bad == 'missing_initial': es.pop(2)
    elif bad == 'dead': es[2]['after']['hp'] = 0
    elif bad == 'unrelated': es[2]['pro_damage_observation'] = hit.pop('pro_damage_observation')
    elif bad == 'null': hit['pro_damage_observation'] = None
    elif bad == 'overkill': hit['pro_damage_observation']['hp_lost'] = 651
    elif bad == 'wrong_rank': hit['receipt']['skill_id'] = 10340711
    elif bad == 'wrong_key': kwargs['pro'] = False
    with pytest.raises(ValueError): run_pro(es, 4, **kwargs)


def own_state(n, rank, before=None, after=1750, iid=21):
    return dict(shield_state(n,rank,before,after,iid), recipient_id=1)


def dual_case(rank, key=0, stacks=2, reverse=False):
    c = counter(5,rank)
    c['receipt']['ice_effect_observation'] = dict(confirmed_pre_effect_inputs=True,
        target_shield_type_observed=True,target_command_buff_id=106505012,
        self_crit_command_buff_id=106505014 if rank<4 else 106505024,
        vulnerability_command_buff_id=None,shield_stacks=dict(key_count=key,damage_stacks=stacks,
        crit_stacks=stacks if rank>=3 else None,confirmed_mapping=True))
    es = [ev(1,'turn_start',turn=1),own_state(2,rank),shield_state(3,rank),start(4),c,
          ev(6,'alva_counter_damage',counter_occurrence=5,target_id=91,damage=damage())]
    rate = 200 if rank<4 else 300
    for n, recipient in enumerate(([2,1] if reverse else [1,2]),7):
        old, iid = (1750,21) if recipient==1 else (1000,1)
        cap = 3000 if rank==6 else 2000
        es.append(ev(n,'alva_shield_conversion',damage_occurrence=6,recipient_id=recipient,
            before=old,after=min(cap,old+rate),instance_id=iid,initial_attack=1000))
    es.append(ev(9,'enemy_action_end',action_id=1,outcome='executed'))
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('key',[0,1])
@pytest.mark.parametrize('stacks',[1,2,4])
@pytest.mark.parametrize('reverse',[False,True])
def test_dual_shield(rank,key,stacks,reverse,did=1065):
    es=dual_case(rank,key,stacks,reverse); saved=deepcopy(es)
    out=run(es); bridge=out['alva_bridge']; hit=bridge['counters'][0]; p=hit['ice_effect_projection']
    assert p['shield_stack_proof']['exact_shield']=='1750'
    assert Fraction(p['shield_stack_proof']['damage_stacks']['exact_raw_count'])==Fraction(1750,1000-500*key)
    assert p['damage_bonus_permille']==200+stacks*(30 if rank==6 else 15)
    assert p['crit_damage_bonus_permille']==stacks*(20 if rank==6 else 10 if rank>=3 else 0)
    assert p['crit_rate_bonus_permille']==200
    assert bridge['provider_shield']['instance_id']==21 and bridge['recipient_shield']['instance_id']==1
    rate=200 if rank<4 else 300
    assert Fraction(bridge['provider_shield']['amount'])==min(3000 if rank==6 else 2000,1750+rate)
    assert Fraction(bridge['recipient_shield']['amount'])==1000+rate
    assert 'before_effect_comparison' in out['observations'][5]
    assert es==saved and not out['damage_scoring']


@pytest.mark.parametrize('bad',['missing_own','wrong_before','duplicate_conversion','stale_conversion','wrong_recipient','wrong_rank','no_mapping','bad_crit','wrong_id','decrease'])
def test_dual_invalid(bad,did=1065):
    es=dual_case(6)
    if bad=='missing_own': es.pop(1)
    elif bad=='wrong_before': es[6]['before']=1000
    elif bad=='duplicate_conversion': es[7]=dict(es[6],occurrence=8)
    elif bad=='stale_conversion': es[7]['damage_occurrence']=5
    elif bad=='wrong_recipient': es[6]['recipient_id']=3
    elif bad=='wrong_rank': es[1]['provider_rank']=5
    elif bad=='no_mapping': es[4]['receipt']['ice_effect_observation']['shield_stacks']['confirmed_mapping']=False
    elif bad=='bad_crit': es[4]['receipt']['ice_effect_observation']['self_crit_command_buff_id']=106505014
    elif bad=='wrong_id': es[6]['instance_id']=22
    elif bad=='decrease': es[6]['after']=1000
    with pytest.raises(ValueError): run(es)


def test_own_retired_and_independent(did=1065):
    es=[ev(1,'turn_start',turn=1),own_state(2,6),shield_state(3,6),own_state(4,6,1750,0,None)]
    with pytest.raises(ValueError): run(es+[own_state(5,6,0,500,21)])
    out=run(es+[own_state(5,6,0,500,22)])['alva_bridge']
    assert out['provider_shield']['amount']=='500' and out['recipient_shield']['amount']=='1000'


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('reverse',[False,True])
def test_next_counter_uses_updated_own_shield(rank,reverse,did=1065):
    es=dual_case(rank,reverse=reverse)
    second=counter(11,rank,action=2)
    second['receipt']['ice_effect_observation']=deepcopy(es[4]['receipt']['ice_effect_observation'])
    es += [start(10,action=2),second,ev(12,'alva_counter_damage',counter_occurrence=11,target_id=91,damage=damage()),
           ev(13,'enemy_action_end',action_id=2,outcome='executed')]
    out=run(es)['alva_bridge']
    expected=min(3000 if rank==6 else 2000,1750+(200 if rank<4 else 300))
    assert Fraction(out['counters'][1]['ice_effect_projection']['shield_stack_proof']['exact_shield'])==expected
    assert out['counters'][1]['used_this_turn']==2


@pytest.mark.parametrize('rank',range(7))
def test_pro_kill_then_no_enemy_action(rank,did=1034):
    es=pro_events(rank)
    es[2]['after']['hp']=500
    es[3]['target_after']['hp']=0
    out=run_pro(es,rank,pro=True,points=0)
    assert out['target_ledger']['targets'][91]['hp']==0
    with pytest.raises(ValueError): run_pro(es+[start(6)],rank,pro=True,points=0)
