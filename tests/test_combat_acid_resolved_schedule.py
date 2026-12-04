"""Opt-in nominal hit expansion, token binding and incomplete-comparison guards."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_account_joint_experiments import plan_account_acid_joint_experiments
from test_combat_acid_joint_schedule import action, plan, prepared
from test_combat_acid_schedule_state import schedule
from test_combat_acid_schedule_nominal import fact, rules, unit
from test_combat_acid_account_auto_experiments import options
from test_owned_weapons import inventory, REV
from test_team_account import synthetic
from gf2_account_import.doll_growth_catalog import core_models


def expanded_fact(n, targets=(1,), support=(), positive=(), hits=(), turn=1):
    return dict(fact(n, targets, support, positive, turn), support_hit_targets=[list(t) for t in hits])


def support_inventory(rank=0):
    b,_=inventory(extras=2)
    other=synthetic(1021,rank,None)
    other.rows['dolls.csv'][0]['weapon_uid']='987654322'
    b.rows['weapons.csv'][1].update(item_id='10006',equipped_doll_id='1021',owner_reference_status='verified')
    other.rows['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',
        core_model_id=str(core_models()[1021]),core_level='60')
    other.rows['doll_core_slots.csv']=[dict(doll_id='1021',slot=str(i),uid='0') for i in range(1,7)]
    for name,rows in other.rows.items():
        b.rows[name].extend(rows)
    return b


def support_schedule(leap=True):
    s=schedule()
    s['resolve_nominal_hits']=True
    s['rounds']=[[action([1,2,3])]]
    for m in s['state_models']:
        m['units'].append(unit(1021,[]))
        m['nominal']=rules(peritya_leap=leap,facts=[expanded_fact(1,(1,2,3),(1,2,3),(1,2,3),((1,),(2,),(3,4,5)))])
    return s


def support_plan(b,s,cases=(),**kwargs):
    return plan_account_acid_joint_experiments(b,revision=REV,doll_ids=[1051,1021],compare_intermediate=True,
        auto_search=options(['weapon'],cap=4),cases=list(cases),schedule=s,**kwargs)


def fill(s, report):
    s['input_schedule_token']=report['schedule_token']
    cases=deepcopy(report['case_templates'])
    for c, row in zip(cases,report['mapping'],strict=True):
        c['operands'].update(final_attack=1000,target_defense=500,base_bonus_percent=20,crit_rate_percent=50,
            crit_damage_percent=150,effective_resistance_raw=0,weakness_count=1,cover_reduction_permille=0)
        c['state'].update(hp_permille=1000,shielded=False,melee=False,damage_kind='single' if row['skill_id'] in (10510101,10510102) else 'area',
            target_stability_broken=False,moved_tiles=0,out_of_turn=row['kind']=='support',nearby_allies_5=2)
        c['key_confirmations']={k:False for k in c['key_confirmations']}
        c.update(confirmed_loadout=True,confirmed_no_overlap=True,other_damage_terms=[])
    return cases


@pytest.mark.parametrize('rank',range(7))
def test_support_mapping_full_prediction(rank):
    b=support_inventory(rank)
    s=support_schedule()
    initial=support_plan(b,s)
    p=initial['joint_schedule']
    assert initial['joint_evaluation']['status']=='blocked_unpriced_support'
    rows=[r for r in p['mapping'] if r['variant_id']=='current']
    normal=102108031 if rank==6 else 102108011
    assert [r['skill_id'] for r in rows]==[10510501]*3+[normal]*2+[102109081]*3
    assert [r['target_id'] for r in rows]==[1,2,3,1,2,3,4,5]
    cases=fill(s,p)
    result=support_plan(b,s,cases)
    assert result['planned_count']==16, result['blocked']
    assert result['joint_evaluation']['status']=='evaluated_research_models'
    state=result['joint_schedule']['state_replay']
    assert not state['unpriced_nominal_support']
    for variant in state['variants']:
        assert [len(e['damage_case_ids']) for e in variant['nominal']['support_candidates']]==[1,1,3]
        assert all(e['damage_priced'] for e in variant['nominal']['support_candidates'])
        assert variant['final_state']['1021']['points']==(6 if rank>=5 else 3)
    for case in result['research']['cases']:
        if case['account_provenance']['doll_id']==1021:
            assert case['exact_operands']['coefficient_permille']=='500'
            assert case['element']==('acid' if case['account_provenance']['skill']['skill_id']==102109081 else 'physical')
    for v in result['joint_evaluation']['variants']:
        assert v['exact_expected_totals']==next(r['exact_expected_totals'] for r in result['joint_schedule']['round_totals'] if r['variant_id']==v['variant_id'])
        for model,total in v['exact_expected_totals'].items():
            assert Fraction(total)==sum(Fraction(r['models'][model]['exact_expected_damage']) for r in result['research']['cases'] if r['case_id'] in v['case_ids'])


def test_missing_secondary_hit_blocks_rank():
    b=support_inventory()
    s=support_schedule()
    cases=fill(s,support_plan(b,s)['joint_schedule'])
    r=support_plan(b,s,cases[:-1])
    assert r['joint_evaluation']['status']=='blocked_unpriced_support'
    assert not r['joint_evaluation']['variants'] and not r['joint_schedule']['round_totals']
    assert r['joint_schedule']['state_replay']['variants'][1]['nominal']['support_candidates'][-1]['damage_priced'] is False


def test_unmatched_support_topology_blocks_even_if_filled():
    b=support_inventory()
    s=support_schedule()
    s['state_models'][1]['nominal']['facts'][0]['support_hit_targets'][-1]=[3]
    cases=fill(s,support_plan(b,s)['joint_schedule'])
    r=support_plan(b,s,cases)
    assert not r['joint_schedule']['matched_nominal_hit_schedule']
    assert r['joint_evaluation']['status']=='blocked_unmatched_nominal_schedule'
    assert not r['joint_evaluation']['variants']


def test_token_changes_on_secondary_target():
    b=support_inventory()
    s=support_schedule()
    cases=fill(s,support_plan(b,s)['joint_schedule'])
    s['state_models'][0]['nominal']['facts'][0]['support_hit_targets'][-1]=[3,4,6]
    with pytest.raises(ValueError,match='토큰'):
        support_plan(b,s,cases)


@pytest.mark.parametrize('hits',[[],[[1],[2],[4]],[[1],[2],[3,3]],[[1],[2],[3,True]],[[1],[2],list(range(3,13))]])
def test_invalid_hit_coverage(hits):
    b=support_inventory()
    s=support_schedule()
    s['state_models'][0]['nominal']['facts'][0]['support_hit_targets']=hits
    with pytest.raises(ValueError):
        support_plan(b,s)


def test_mechty_variant_expiry_and_gain():
    b,_=inventory()
    s=schedule()
    s['resolve_nominal_hits']=True
    s['rounds']=[[action(skill_position=1)],[action(skill_position=1)]]
    for m in s['state_models']:
        m['units']=[unit(1051,[10510101])]
        m['nominal']=rules(mechty_dream_remaining=1,facts=[expanded_fact(1),expanded_fact(1,turn=2)])
    p=plan(b,s)['joint_schedule']
    assert [r['skill_id'] for r in p['mapping']]==[10510102,10510101]*2
    cases=fill(s,p)
    r=plan(b,s,cases)
    assert r['joint_evaluation']['status']=='evaluated_research_models'
    assert [x['element'] for x in r['research']['cases']]==['acid','physical']*2
    assert all(v['final_state']['1051']['points']==1 for v in r['joint_schedule']['state_replay']['variants'])


def test_support_wrong_case_kind_rejected():
    b=support_inventory()
    s=support_schedule()
    cases=fill(s,support_plan(b,s)['joint_schedule'])
    cases[3]['state']['damage_kind']='single'
    with pytest.raises(ValueError,match='범위'):
        support_plan(b,s,cases)


def test_unbound_support_id_not_allowed_in_manual_mode():
    from test_combat_acid_account_experiments import condition
    b=support_inventory()
    with pytest.raises(ValueError,match='직접 스킬'):
        support_plan(b,None,[condition(b,variant_id='current',doll_id=1021,skill_id=102109081)])


def test_opt_in_requires_state_model():
    b,_=inventory()
    s=schedule()
    s.pop('state_models')
    s['resolve_nominal_hits']=True
    with pytest.raises(ValueError,match='상태 모델'):
        plan(b,s)


def recast_state(rank, hits, kills, bosses, *, key=False, cost=0, initial_points=3):
    from gfl2tool.services.doll_combat.acid_schedule_state import replay_schedule_state
    from test_combat_acid_schedule_nominal import cast
    sid=10520401 if rank<3 else 10520402 if rank<6 else 10520403
    u=unit(1052,[sid],points=initial_points)
    u['skills'][0].update(cost=2,cooldown=5)
    casts=[cast(1052,sid,1),cast(1052,sid,2,kind='recast')]
    recast=dict(turn=1,action_index=2,confirmed_complete_hits=True,hit_targets=hits,killed_targets=kills,boss_targets=bosses,
                cost=cost,gain=0,cooldown_after='keep')
    m=dict(variant_id='current',units=[u],effects=[],nominal=rules(klukai_counter=0,klukai_recasts=[recast],
        facts=[expanded_fact(1,tuple(hits)),expanded_fact(2,(3,))]))
    roster={1052:dict(rank=rank,loadout=dict(other_key_ids=[205205] if key else []))}
    return replay_schedule_state([m],['current'],roster,casts,1,targets={(1,1):[1,2],(1,2):[3]},resolve_hits=True)['variants'][0]


@pytest.mark.parametrize('rank',range(7))
def test_klukai_recast_threshold_and_no_extra_credit(rank):
    result=recast_state(rank,[1,2],[1,2],[],key=True)
    assert result['status']=='legal_under_supplied_rules'
    assert result['actions'][1]['kind']=='recast'
    assert result['actions'][1]['before']['extra_actions']==0
    assert result['actions'][1]['before']['cooldowns'][str(result['actions'][0]['skill_id'])]==5
    assert result['actions'][1]['nominal_recast']['permission_confirmed'] is False
    assert result['actions'][0]['resolved_skill_id']==result['actions'][0]['skill_id']+10
    assert result['actions'][1]['resolved_skill_id']==result['actions'][0]['resolved_skill_id']
    assert result['final_state']['1052']['points']==1
    for targets,boss in (([1,2],[]),([1],[1])):
        r=recast_state(rank,targets,[],boss)
        assert (r['status']=='legal_under_supplied_rules')==(rank>=3)
        if rank<3:
            assert r['blocked_action']['reasons']==['nominal_recast_not_eligible']


def test_klukai_recast_cost_still_required():
    r=recast_state(6,[1],[ ],[1],cost=2)
    assert r['blocked_action']['reasons']==['insufficient_points']


def test_klukai_recast_one_nonboss_not_eligible():
    r=recast_state(6,[1],[],[])
    assert r['blocked_action']['reasons']==['nominal_recast_not_eligible']


def klukai_inventory():
    b,_=inventory()
    other=synthetic(1052,0,None)
    other.rows['dolls.csv'][0]['weapon_uid']='987654322'
    b.rows['weapons.csv'][1].update(equipped_doll_id='1052',owner_reference_status='verified')
    other.rows['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',
        core_model_id=str(core_models()[1052]),core_level='60')
    other.rows['doll_core_slots.csv']=[dict(doll_id='1052',slot=str(i),uid='0') for i in range(1,7)]
    for name,rows in other.rows.items():
        b.rows[name].extend(rows)
    return b


def klukai_plan(b,s,cases=()):
    return plan_account_acid_joint_experiments(b,revision=REV,doll_ids=[1051,1052],compare_intermediate=True,
        auto_search=options(['weapon'],cap=4),cases=list(cases),schedule=s)


def klukai_schedule():
    s=schedule()
    s['resolve_nominal_hits']=True
    s['rounds']=[[action([1,2],doll_id=1052,skill_position=2),action([3],doll_id=1052,skill_position=2,kind='recast')]]
    for m in s['state_models']:
        u=unit(1052,[10520401],points=3)
        u['skills'][0].update(cost=2,cooldown=5)
        m['units']=[unit(1051,[]),u]
        m['nominal']=rules(klukai_counter=0,facts=[expanded_fact(1,(1,2)),expanded_fact(2,(3,))],klukai_recasts=[
            dict(turn=1,action_index=2,confirmed_complete_hits=True,hit_targets=[1,2],killed_targets=[1,2],boss_targets=[],cost=0,gain=0,cooldown_after='keep')])
    return s


def test_klukai_recast_integrated_and_no_regrant():
    b=klukai_inventory()
    s=klukai_schedule()
    p=klukai_plan(b,s)['joint_schedule']
    assert [r['kind'] for r in p['mapping']]==['primary','primary','recast']*2
    cases=fill(s,p)
    r=klukai_plan(b,s,cases)
    assert r['joint_evaluation']['status']=='evaluated_research_models', r['blocked']
    assert all(x['exact_operands']['coefficient_permille']=='1000' for x in r['research']['cases'])
    s.pop('input_schedule_token')
    s['rounds'][0].append(action([4],doll_id=1052,skill_position=2,kind='recast'))
    with pytest.raises(ValueError,match='직전'):
        klukai_plan(b,s)


def test_dead_target_cannot_be_recast_target():
    b=klukai_inventory()
    s=klukai_schedule()
    s['rounds'][0][-1]['target_ids']=[1]
    s['state_models'][0]['nominal']['facts'][-1]['positive_targets']=[1]
    s['state_models'][1]['nominal']['facts'][-1]['positive_targets']=[1]
    with pytest.raises(ValueError,match='처치 대상'):
        klukai_plan(b,s)
