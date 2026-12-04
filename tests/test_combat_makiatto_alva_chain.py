"""Per-hit support snapshots in the independent Makiatto sequence."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.support_alva import SHIELD_EFFECT_BY_RANK
from test_combat_makiatto_chain import case
from test_combat_makiatto_sequence import run, scenario
from test_combat_makiatto_variant import variant_events

FIELD = 'alva_support_snapshot'


def snapshot(e, rank, amount=1500, stacks=2, target=True, vulnerability=106507232):
    return dict(hit_occurrence=e['occurrence'], recipient_id=2, target_id=e['target_id'], provider_rank=rank,
                provider_hp=100, recipient_hp=100, already_applied_buff_ids=[],
                shield_instances=[dict(instance_id=1, source_id=1, buff_id=SHIELD_EFFECT_BY_RANK[rank][0], amount=amount)] if amount else [],
                effect=dict(provider_id=1, provider_buff_id=10650501 if rank<4 else 10650502,
                    confirmed_pre_effect_inputs=True, target_shield_type_observed=target,
                    target_command_buff_id=106505012 if target else None, vulnerability_command_buff_id=vulnerability,
                    shield_stacks=dict(key_count=0, damage_stacks=stacks, crit_stacks=stacks if rank>=3 else None, confirmed_mapping=True)))


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('alva_rank',range(7))
@pytest.mark.parametrize('first_crit',[False,True,None])
@pytest.mark.parametrize('variant',[False,True])
def test_chain_support(rank,alva_rank,first_crit,variant,did=1034):
    es=case(rank,crit=first_crit,high=bool(rank),changed=True)
    keys=[921034,92103401]
    if variant:
        es=variant_events(es); keys.append(203401)
    baseline=run(es,rank,keys=keys)
    for e in es:
        if e['event']=='chain_first_hit': e[FIELD]=snapshot(e,alva_rank)
        if e['event']=='chain_second_hit': e[FIELD]=snapshot(e,alva_rank,amount=500,stacks=1,target=False,vulnerability=None)
    original=deepcopy(es)
    result=run(es,rank,keys=keys)
    assert es==original and not result['damage_scoring'] and not result['team_ledger_integrated']
    for a,b in zip(result['observations'],baseline['observations']):
        if 'chain_hit' not in a: continue
        h=a['chain_hit']; p=h['alva_ally_ice_projection']; old=b['chain_hit']
        assert h['damage']==old['damage'] and h['conditional_branches']==old['conditional_branches']
        second=a['event']=='chain_second_hit'
        _,_,_,rate,crit=SHIELD_EFFECT_BY_RANK[alva_rank]
        stacks=1 if second else 2
        damage=rate*stacks+(0 if second else 600)
        critical=crit*stacks
        assert p['damage_bonus_permille']==damage and p['crit_damage_bonus_permille']==critical and p['crit_rate_bonus_permille']==0
        attack=Fraction(h['projected_attack']); proof=h['proof']; defense=1000*Fraction(1000-proof['defense_ignore_permille'],1000)
        raw=attack*attack/(attack+defense)*Fraction(h['coefficient_permille'],1000)*Fraction(1000+proof['damage_bonus_permille']+damage,1000)
        c=Fraction(1500+proof['crit_damage_bonus_permille']+critical+(300 if not rank else 0),1000)
        if second:
            assert p['after_branches']['if_first_normal']['normal_hit']==ceil(raw)
            assert p['after_branches']['if_first_normal']['critical_hit']==ceil(raw*c)
            assert p['after_branches']['if_first_critical']['critical_hit']==ceil(raw*(c+Fraction(8,10)))
            assert p['after'] is None if first_crit is None else p['after']==p['after_branches'][p['selected_branch']]
        else:
            assert p['after']['normal_hit']==ceil(raw) and p['after']['critical_hit']==ceil(raw*c)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('alva_rank',[0,3,6])
def test_ambush_support(rank,alva_rank,did=1034):
    es=scenario(rank,nested=True); baseline=run(es,rank)
    for e in es:
        if e['event']=='makiatto_ambush_observed': e[FIELD]=snapshot(e,alva_rank)
    result=run(es,rank)
    for a,b in zip(result['observations'],baseline['observations']):
        if 'ambush' in a:
            h=a['ambush']; p=h['alva_ally_ice_projection']
            assert h['research_damage']==b['ambush']['research_damage']==p['before']
            assert p['after']['normal_hit']>p['before']['normal_hit']
            assert p['after']['critical_probability_used']==p['before']['critical_probability_used']
            assert p['ice_condition_complete'] and p['target_id']==h['target_id']
    assert result['imprint']==baseline['imprint'] and result['actions']==baseline['actions']


@pytest.mark.parametrize('bad',['occurrence','recipient','target','provider_dead','recipient_dead','self','rank','overlap','preincluded','wrong_source','wrong_shield','duplicate','negative','zero','no_shield','bad_crit','bad_command','non_hit','stale_copy'])
def test_reject(bad,did=1034):
    es=case(4); e=es[3]; s=snapshot(e,3); e[FIELD]=s
    if bad=='occurrence': s['hit_occurrence']=3
    elif bad=='recipient': s['recipient_id']=3
    elif bad=='target': s['target_id']=92
    elif bad=='provider_dead': s['provider_hp']=0
    elif bad=='recipient_dead': s['recipient_hp']=0
    elif bad=='self': s['effect']['provider_id']=2
    elif bad=='rank': s['provider_rank']=7
    elif bad=='overlap': s['already_applied_buff_ids']=[106508221]
    elif bad=='preincluded': s['effect']['confirmed_pre_effect_inputs']=False
    elif bad=='wrong_source': s['shield_instances'][0]['source_id']=3
    elif bad=='wrong_shield': s['shield_instances'][0]['buff_id']=10650803
    elif bad=='duplicate': s['shield_instances']*=2
    elif bad=='negative': s['shield_instances'][0]['amount']=-1
    elif bad=='zero': s['shield_instances'][0]['amount']=0
    elif bad=='no_shield': s['shield_instances']=[]
    elif bad=='bad_crit': s['effect']['shield_stacks']['crit_stacks']=None
    elif bad=='bad_command': s['effect']['target_command_buff_id']=106505011
    elif bad=='non_hit': es[0][FIELD]=s
    elif bad=='stale_copy': es[-1][FIELD]=deepcopy(s)
    with pytest.raises(ValueError): run(es)


def test_incomplete_ice_support(did=1034):
    es=case(0); h=es[-1]; del h['direct_effects']['passive_target_buff_id']; h[FIELD]=snapshot(h,6)
    p=run(es,0)['observations'][-1]['chain_hit']['alva_ally_ice_projection']
    assert not p['ice_condition_complete'] and p['nominal_damage_for_observed_critical'] is None


@pytest.mark.parametrize('change',['rank','provider'])
def test_provider_identity_continuity(change,did=1034):
    es=case(4); first, second=es[3],es[-1]
    first[FIELD]=snapshot(first,3); second[FIELD]=snapshot(second,4 if change=='rank' else 3)
    if change=='provider':
        second[FIELD]['effect']['provider_id']=3
        second[FIELD]['shield_instances'][0]['source_id']=3
    with pytest.raises(ValueError,match='단일 앨바'): run(es)


def test_unrelated_shield_does_not_count(did=1034):
    es=case(0); h=es[-1]; h[FIELD]=snapshot(h,6,amount=0,stacks=0,target=False,vulnerability=None)
    h[FIELD]['shield_instances']=[dict(instance_id=1,source_id=2,buff_id=10340401,amount=2500)]
    p=run(es,0)['observations'][-1]['chain_hit']['alva_ally_ice_projection']
    assert p['before']==p['after'] and p['shield_stack_proof']['exact_shield']=='0'


@pytest.mark.parametrize('crit',[False,True,None])
def test_offered_damage_comparison(crit,did=1034):
    es=case(4,crit=crit); h=es[-1]; h[FIELD]=snapshot(h,6)
    h[FIELD]['damage_offered']=2000
    p=run(es,4)['observations'][-1]['chain_hit']['alva_ally_ice_projection']
    cmp=p['damage_comparison']['after']
    if crit is None:
        for name, comparison in cmp.items():
            assert Fraction(comparison['exact_observed_minus_normal'])==2000-p['after_branches'][name]['normal_hit']
    else:
        assert Fraction(cmp['exact_observed_minus_normal'])==2000-p['after']['normal_hit']
    h[FIELD]['damage_offered']=99
    with pytest.raises(ValueError): run(es,4)
