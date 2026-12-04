"""Static ultimate footprints and bounded recast hypotheses in the account editor."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_account_experiments import _skills
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import ultimate_recast_template, effect_template, effect_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_editor import build_sequence_condition
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from test_combat_acid_dummy_effects import scenario, model
from test_combat_acid_dummy_multi import multi
from test_combat_acid_dummy_lifecycle import OPTS


def configured(rank=3, *, mode='normal_cost_ignore_cooldown', boss=False, secondary=True, hp=100000, count=2):
    r, rows, turns, e = multi(count=count,hp=hp)
    member=next(m for m in r['members'] if m['doll_id']==1052)
    member.update(rank=rank,skills=_skills(1052,rank))
    sid=10520401 if rank<3 else 10520402 if rank<6 else 10520403
    rows[1]['skill_id']=sid
    for row in rows:
        row['crit_rate_percent']='0'
    template=effect_template(r,rows,turns,support=False,acid=True,lifecycle=True,target_count=count)
    e['sequence_token']=template['sequence_token']
    e['acid']['rank']=rank
    u=next(u for u in e['units'] if u['doll_id']==1052)
    u['skills']=[dict(skill_id=sid,initial_cooldown=0,cost=1,gain=0,cooldown=8)]
    m=e['acid']['multi_target']; m['action_target_ids']=[count,1,count]
    op=build_sequence_condition(r,rows,turns,1,confirm_fixed_sequence=True)['scenario']['config']['conditions'][2]['operands']
    profile=ultimate_recast_template(rows)
    profile.update(assume_order_independent_operands=True,assume_required_normal_cost=True)
    profile['grants'][0].update(target_id=count,operands=[deepcopy(op),deepcopy(op)],recast_resource_mode=mode)
    area=profile['ultimate_area']
    area.update({k:True for k in area if k.startswith('assume_')})
    area.update(bonus_mode='additive',boss_ids=[1] if boss else [])
    for cast in area['casts']:
        cast['dash_distance']=4
    if secondary:
        area['casts'][0]['secondary_targets']=[dict(target_id=count,base_damage=100)]
    e['extra_actions']=profile
    return r,rows,turns,e


def test_rank_three_hit_recast_and_receipt():
    args=configured(); before=deepcopy(args)
    m=model(scenario(*args))
    assert m['complete'] and args==before
    assert m['ultimate_area_expectations']['recast_granted']=='1'
    assert m['ultimate_area_expectations']['recast_executed']=='1'
    for p in m['paths']:
        a,b=[a for a in p['actions'] if 'ultimate_area' in a]
        assert a['ultimate_area']['hit_target_ids']==[1,2]
        assert a['ultimate_area']['recast_granted'] and b['ultimate_area']['recast_executed']
        assert not b['ultimate_area']['recast_granted']
        assert b['action_index']==a['action_index']+1
        assert p['projected_resources'][1052]['points']==4
        assert receipt_ledger(p)[1,1052,10520402,'ultimate_secondary'][0]==120
    assert sum(Fraction(p['probability']) for p in m['paths'])==1


@pytest.mark.parametrize('rank,boss,secondary,expected',[(0,False,True,'0'),(2,True,False,'0'),(3,False,False,'0'),(5,True,False,'1')])
def test_rank_eligibility(rank,boss,secondary,expected):
    m=model(scenario(*configured(rank,boss=boss,secondary=secondary)))
    assert m['complete'] and m['ultimate_area_expectations']['recast_executed']==expected


def test_normal_cooldown_blocks_required_recast():
    m=model(scenario(*configured(mode='normal_cost')))
    assert not m['complete'] and Fraction(m['blocked_probability'])==1


def test_preview_scope_and_area_trace():
    args=configured()
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'ultimate_secondary'}))
    assert w.plan['total_requested_runs']==0
    for candidate in w.plan['nominal_effect_previews'][0]['candidates']:
        for state in candidate['states']:
            trace=state['extra_action_trace']['actions']
            assert any(a.get('ultimate_area',{}).get('recast_executed') for a in trace)
    with pytest.raises(ValueError):
        effect_editor_bytes(*args,**OPTS,damage_filter={'source':'ultimate_secondary'},assume_receipt_counter_matches=True)


@pytest.mark.parametrize('mutation',['rank6','resource','missing_area','wrong_skill','unconfirmed','geometry','defense'])
def test_invalid_recast(mutation):
    args=configured(6 if mutation=='rank6' else 3)
    e=args[-1]; profile=e['extra_actions']; grant=profile['grants'][0]
    if mutation=='resource': grant['recast_resource_mode']='free'
    elif mutation=='missing_area': del profile['ultimate_area']
    elif mutation=='wrong_skill': grant['skill_id']=10520401
    elif mutation=='unconfirmed': profile['assume_required_normal_cost']=False
    elif mutation=='geometry': profile['ultimate_area']['geometry']={}
    elif mutation=='defense': e['acid']['defense_research']=dict(assume_base_defense_excludes_strong_acid=True,assume_action_start_snapshot=True)
    with pytest.raises(ValueError): scenario(*args)


@pytest.mark.parametrize('rank',[0,2])
def test_two_direct_kills_grant_low_rank(rank):
    args=configured(rank,hp=1,count=3)
    p=args[-1]['extra_actions']
    p['ultimate_area']['casts'][0]['secondary_targets']=[dict(target_id=2,base_damage=100)]
    m=model(scenario(*args))
    assert m['complete'] and m['ultimate_area_expectations']['recast_executed']=='1'
    for path in m['paths']:
        a,b=[a for a in path['actions'] if 'ultimate_area' in a]
        assert a['ultimate_area']['direct_killed_target_ids']==[1,2]
        assert b['hits'][0]['target_id']==3
        receipt_ledger(path)


def test_support_uses_primary_target_on_both_casts():
    args=configured()
    r,rows,turns,e=args
    spec=effect_template(r,rows,turns,support=True,acid=True,lifecycle=True,target_count=2)
    e['sequence_token']=spec['sequence_token']
    e['support']=spec['support']
    e['support']['initial_used']=0
    op=e['extra_actions']['grants'][0]['operands']
    for rule in e['support']['rules']:
        rule.update(enabled=rule['source_case_id']==2,moved_before=False,normal=deepcopy(op))
    e['extra_actions']['grants'][0]['support']=dict(enabled=True,moved_before=False,normal=deepcopy(op))
    m=model(scenario(*args))
    assert m['complete']
    for path in m['paths']:
        a,b=[a for a in path['actions'] if 'ultimate_area' in a]
        assert [h['target_id'] for h in a['hits']]==[1,1]
        assert [h['target_id'] for h in b['hits']]==[2,2]
        assert path['projected_support_used']==0 # turn two resets
        receipt_ledger(path)


@pytest.mark.parametrize('mutation',['case','duplicate','same_target','flag','dash','missing','damage'])
def test_area_validation_before_scope(mutation):
    args=configured(); a=args[-1]['extra_actions']['ultimate_area']; cast=a['casts'][0]
    if mutation=='case': cast['case_id']=99
    elif mutation=='duplicate': a['casts'][1]=deepcopy(cast)
    elif mutation=='same_target': cast['secondary_targets'][0]['target_id']=1
    elif mutation=='flag': a['assume_fixed_secondary_base_damage']=False
    elif mutation=='dash': cast['dash_distance']=3
    elif mutation=='missing': a['casts'].pop()
    elif mutation=='damage': cast['secondary_targets'][0]['base_damage']=-1
    with pytest.raises(ValueError): effect_editor_bytes(*args,**OPTS,damage_filter={'source':'ultimate_secondary'})
