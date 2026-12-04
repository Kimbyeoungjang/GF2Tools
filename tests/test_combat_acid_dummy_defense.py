"""Isolated strong-acid defense hypotheses with explicit account and counter scope."""
from copy import deepcopy
from fractions import Fraction as F
import json

import pytest

from gfl2tool.services.doll_combat.acid_account_experiments import _skills
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_template, effect_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_workbench import parse_statistical_input, StatisticalWorkbench
from gfl2tool.services.doll_combat.acid_matrix_dynamic import compile_dynamic_preview
from gfl2tool.services.doll_combat.acid_dummy_hypotheses import prepare_acid_hypothesis_plan
from test_combat_acid_dummy_effects import setup
from test_combat_acid_dummy_statistics import csv_rows

OPTS = dict(confirm_fixed_sequence=True, assume_independent_runs=True)
ASSUMPTIONS = dict(assume_base_defense_excludes_strong_acid=True, assume_action_start_snapshot=True)
MODES = ['none', 'single_percent', 'per_stack_percent']


def configured(*, leap=True, stacks=2, rank=2, support=True):
    r, rows, turns, old = setup(leap=leap, support=support)
    member = next(m for m in r['members'] if m['doll_id']==1052)
    member.update(rank=rank, skills=_skills(1052, rank))
    if rank>=3:
        rows[1]['skill_id'] = 10520403 if rank==6 else 10520402
    e = effect_template(r, rows, turns, support=support, acid=True)
    e.update(confirmed_effect_scope=True, confirmed_resources=True, confirmed_effective_operands=True)
    for unit in e['units']:
        unit.update(point_cap=6, initial_points=6, turn_gain=0, turn_cooldown_tick=1)
        for sk in unit['skills']:
            sk.update(initial_cooldown=0, cost=0, gain=0, cooldown=0)
    e['support'] = old['support']
    e['acid'].update(initial_counter=0, initial_stacks=stacks, defense_research=dict(ASSUMPTIONS))
    return r, rows, turns, e


def input_data(args, **kwargs):
    return parse_statistical_input(effect_editor_bytes(*args, **OPTS, **kwargs))


def preview(data, mode):
    s = deepcopy(data['experiments'][0]['scenario'])
    s['checkpoint'] = tuple(s['checkpoint'])
    if mode is not None:
        s['config']['research_modes'] = dict(nominal_defense=mode)
    return compile_dynamic_preview(**s)


def selected(report):
    return next(m for m in report['pairs'][0]['models'] if m['model']=='additive_ceil' and m['break_timing']=='immediate_zero')


def test_exact_snapshot_support_and_legacy_parity():
    args = configured()
    saved = deepcopy(args)
    data = input_data(args)
    assert [v['research_modes']['nominal_defense'] for v in data['variants']] == MODES
    legacy = deepcopy(args)
    legacy[-1]['acid']['defense_research'] = None
    old = preview(input_data(legacy), None)
    for mode, expected in zip(MODES, ['8493/2','8499/2','8533/2']):
        out = preview(data, mode)
        m = selected(out)
        assert m['complete'] and len(m['paths'])==32
        assert m['conditional_expectations']['predicted_damage']==expected
        assert sum(F(p['probability']) for p in m['paths'])==1
        for path in m['paths']:
            hits = [h for a in path['actions'] for h in a['hits']]
            assert [h['skill_id'] for h in hits]==[10510501,102109081,10520401,102108011,10210501]
            assert [h['target_modifier_hypothesis']['strong_acid_stacks'] for h in hits]==[2,2,6,6,9]
            for hit, stacks in zip(hits, [2,2,6,6,9]):
                mod = hit['target_modifier_hypothesis']
                reduction = 0 if mode=='none' else 10 if mode=='single_percent' else 10*stacks
                assert mod['defense_reduction_permille']==reduction
                assert F(mod['effective_defense'])==100*(1-F(reduction,1000))
                assert mod['toxic_active_attack_bonus_permille']==0 and not mod['actual_application_confirmed']
        assert not out['skill_policy']['klukai_resource']['nominal_defense_research']['actual_application_confirmed']
        if mode=='none':
            for a,b in zip(out['pairs'][0]['models'], old['pairs'][0]['models']):
                assert a['conditional_expectations']==b['conditional_expectations']
                assert [p['probability'] for p in a['paths']]==[p['probability'] for p in b['paths']]
    assert args==saved


@pytest.mark.parametrize('rank', [2,3,5,6])
def test_rank_and_zero_start(rank):
    out = preview(input_data(configured(rank=rank, stacks=0, support=False)), 'per_stack_percent')
    for path in selected(out)['paths']:
        hit = path['actions'][0]['hits'][0]
        assert hit['target_modifier_hypothesis']['effective_defense']=='100'
        assert hit['target_modifier_hypothesis']['toxic_active_attack_bonus_permille']==0


@pytest.mark.parametrize('change', [{'assume_base_defense_excludes_strong_acid':False}, {'assume_action_start_snapshot':1}, {'defense_mode':'auto'}])
def test_invalid_assumptions(change):
    args = configured()
    args[-1]['acid']['defense_research'].update(change)
    with pytest.raises(ValueError):
        input_data(args)


def test_rank_one_rejected():
    with pytest.raises(ValueError):
        input_data(configured(rank=1))


@pytest.mark.parametrize('mode', ['invalid', True])
def test_invalid_central_mode(mode):
    with pytest.raises(ValueError):
        preview(input_data(configured()),mode)


def test_missing_and_duplicate_central_mode():
    data = input_data(configured())
    with pytest.raises(ValueError):
        preview(data,None)
    data['experiments'][0]['scenario']['config']['skill_policy']['klukai_resource']['strong_acid']['defense_research']['defense_mode']='none'
    with pytest.raises(ValueError):
        preview(data,'per_stack_percent')


def test_plan_preview_and_scoped_measurement():
    args = configured()
    raw = effect_editor_bytes(*args, **OPTS)
    w = StatisticalWorkbench(raw)
    assert len(w.plan['candidates'])==54 and w.plan['total_requested_runs']>0
    p = w.plan['nominal_defense_previews'][0]
    assert len(p['candidates'])==54
    for c in p['candidates']:
        assert not c['assumptions']['actual_application_confirmed']
        for receipt in c['receipts']:
            assert F(receipt['absent_probability'])+sum(F(s['probability']) for s in receipt['states'])==1
    w.verify_record(json.dumps(w.plan).encode())
    exp=w.plan['experiments'][0]
    w.attach(exp['label'],csv_rows([exp['distribution_groups'][0]['outcomes'][0]['damage']]*exp['fixed_runs']))
    assert w.compare()['complete']
    scoped = StatisticalWorkbench(effect_editor_bytes(*args, **OPTS,damage_filter={'source':'hypothetical_peritya_support'}))
    assert scoped.plan['total_requested_runs']==0 and len(scoped.plan['nominal_defense_previews'][0]['candidates'])==54
    assert scoped.plan['scoped_damage_previews'][0]['receipt_scope_requires_game_counter_check']


def test_budget_overflow_preserves_preview(monkeypatch):
    import gfl2tool.services.doll_combat.acid_dummy_statistics as stat
    monkeypatch.setattr(stat,'MAX_CONTRASTS',1)
    w = StatisticalWorkbench(effect_editor_bytes(*configured(),**OPTS))
    assert w.plan['total_requested_runs']==0 and w.plan['per_test_alpha'] is None
    assert any(s['reason']=='nominal_defense_contrast_budget_exceeded' for s in w.plan['skipped'])
    assert w.plan['nominal_defense_previews'][0]['distribution_groups']


def test_omitted_support_probability():
    args=configured()
    r, rows, turns, effects=args
    for row in rows:
        row['hp']='1300'
    effects['sequence_token']=effect_template(r,rows,turns,support=True,acid=True)['sequence_token']
    data=input_data(args)
    entry=data['experiments'][0]
    plan=prepare_acid_hypothesis_plan(protocol=entry['protocol'],scenario=entry['scenario'],variants=data['variants'])
    for c in plan['candidates']:
        if c['complete']:
            for receipt in c['nominal_defense_states']:
                assert F(receipt['absent_probability'])+sum(F(s['probability']) for s in receipt['states'])==1
    assert any(F(rec['absent_probability'])>0 for c in plan['candidates'] if c['complete'] for rec in c['nominal_defense_states'])
