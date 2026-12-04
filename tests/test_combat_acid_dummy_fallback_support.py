"""Explicit target-local support in first-living replay."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_editor_bytes, effect_template
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from test_combat_acid_dummy_fallback import configured
from test_combat_acid_dummy_effects import scenario, model
from test_combat_acid_dummy_lifecycle import OPTS


def setup(*, hp=1, leap=False, enabled=True, original=True):
    r, rows, turns, e = configured(hp=hp, support=True)
    op = deepcopy(e['support']['rules'][1]['normal'])
    c = e['acid']['multi_target']['fallback']['choices'][0]
    c['support'] = dict(enabled=enabled)
    if enabled:
        c['support'].update(moved_before=True, normal=op)
    if not original:
        for rule in e['support']['rules']:
            rule['enabled'] = False
    if leap:
        member = next(m for m in r['members'] if m['doll_id']==1021)
        member['loadout']['other_key_ids'] = [921021]
        e['sequence_token'] = effect_template(r,rows,turns,support=True,acid=True,lifecycle=True,target_count=2)['sequence_token']
        e['support'].update(leap=True, initial_used=2)
        for rule in e['support']['rules']:
            rule['leap'] = deepcopy(rule['normal'])
        if enabled:
            c['support']['leap'] = deepcopy(op)
    return r, rows, turns, e


def test_target_local_support_and_immutable():
    args = setup()
    before = deepcopy(args)
    m = model(scenario(*args))
    assert m['complete'] and sum(Fraction(p['probability']) for p in m['paths']) == 1
    for p in m['paths']:
        a = p['actions'][1]
        assert [(h['target_id'],h['case_id']) for h in a['hits']] == [(2,31),(2,51)]
        assert a['peritya_support']['fired'] and a['peritya_support']['used_after']==1
        receipt_ledger(p)
    assert args==before


def test_leap_counter_uses_selected_target():
    m = model(scenario(*setup(leap=True)))
    assert m['complete']
    for p in m['paths']:
        a = p['actions'][1]
        assert a['hits'][1]['skill_id']==102109081
        assert a['hits'][1]['case_id']==71
        assert a['peritya_support']['used_before']==2 and a['peritya_support']['used_after']==3
        receipt_ledger(p)


def test_declined_fallback_support_does_not_copy_original():
    m = model(scenario(*setup(enabled=False)))
    assert m['complete']
    assert all(len(p['actions'][1]['hits'])==1 and p['actions'][1]['peritya_support']['reason']=='not_declared' for p in m['paths'])


def test_fallback_only_scope_and_joint_selection():
    args = setup(original=False)
    w = StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'hypothetical_peritya_support','turn':1}))
    assert w.plan['total_requested_runs']==0
    for candidate in w.plan['nominal_effect_previews'][0]['candidates']:
        assert sum(Fraction(s['probability']) for s in candidate['states'])==1
        for state in candidate['states']:
            assert len(state['target_selections'])==3
            assert state['target_selections'][1]['fallback_used']
            assert state['support_selections'][1]['fired']
            assert state['support_selections'][1]['case_id']==51


def test_original_survives_and_keeps_original_support():
    m = model(scenario(*setup(hp=100000)))
    assert m['complete']
    for p in m['paths']:
        a = p['actions'][1]
        assert [(h['target_id'],h['case_id']) for h in a['hits']]==[(1,2),(1,102)]


@pytest.mark.parametrize('mutation',['missing','bad_bool','missing_normal','bad_move','extra_leap','disabled_extra','bad_profile'])
def test_invalid_alt_support(mutation):
    args=setup(); c=args[-1]['acid']['multi_target']['fallback']['choices'][0]
    s=c['support']
    if mutation=='missing': del c['support']
    elif mutation=='bad_bool': s['enabled']=1
    elif mutation=='missing_normal': del s['normal']
    elif mutation=='bad_move': s['moved_before']=None
    elif mutation=='extra_leap': s['leap']=deepcopy(s['normal'])
    elif mutation=='disabled_extra': s['enabled']=False
    elif mutation=='bad_profile': s['normal'][0]['final_attack']=''
    with pytest.raises(ValueError): scenario(*args)


def test_critical_branch_target_and_support_are_joint():
    args=setup(hp=100000)
    args[-1]['support']['rules'][0]['enabled']=False
    first=model(scenario(*args))
    hp=max(p['actions'][0]['hits'][0]['predicted_damage'] for p in first['paths'])
    args=setup(hp=hp)
    args[-1]['support']['rules'][0]['enabled']=False
    m=model(scenario(*args))
    assert m['complete']
    masses={}
    for p in m['paths']:
        a=p['actions'][1]
        target=a['hits'][0]['target_id']
        assert all(h['target_id']==target for h in a['hits'])
        if a['peritya_support']['fired']:
            assert a['hits'][1]['case_id']==(51 if target==2 else 102)
        masses[target]=masses.get(target,Fraction(0))+Fraction(p['probability'])
        receipt_ledger(p)
    assert masses=={1:Fraction(3,4),2:Fraction(1,4)}


def test_support_cap_blocks_alternative_support():
    args=setup()
    args[-1]['support']['initial_used']=6
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        a=p['actions'][1]
        assert len(a['hits'])==1 and a['peritya_support']['reason']=='nominal_turn_cap'
        assert a['peritya_support']['used_after']==6


def test_alternate_support_has_independent_defense_operands():
    from test_combat_acid_dummy_lifecycle_defense import setup_rank,run
    args=setup_rank(setup())
    acid=args[-1]['acid']
    acid['multi_target']['secondary'][0]['initial_stacks']=3
    acid['multi_target']['secondary'][0]['lifecycle']['initial_acid_duration']=2
    c=acid['multi_target']['fallback']['choices'][0]
    for op in c['operands']:
        op['target_defense']='300'
    for op in c['support']['normal']:
        op['target_defense']='700'
    m=run(args,'per_stack_percent')
    assert m['complete']
    for p in m['paths']:
        a=p['actions'][1]
        assert [h['target_modifier_hypothesis']['base_defense'] for h in a['hits']]==['300','700']
        assert all(h['target_modifier_hypothesis']['effective_defense'] in ('291','679') for h in a['hits'])
        receipt_ledger(p)


def test_lethal_alternate_direct_hit_never_fires_support():
    args=setup()
    p=args[-1]['acid']['multi_target']
    p['secondary'][0]['hp']=101
    m=model(scenario(*args))
    assert m['complete']
    for path in m['paths']:
        a=path['actions'][1]
        assert len(a['hits'])==1 and a['peritya_support']['reason']=='direct_target_dead'
        assert a['peritya_support']['used_after']==0
        receipt_ledger(path)
