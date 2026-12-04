"""Account-bound drafts never manufacture effective combat operands."""
from copy import deepcopy
import json

import pytest

from gfl2tool.services.doll_combat.acid_dummy_account import (
    build_account_dummy_draft, export_draft_input, _draft, read_account_dummy_draft,
)
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench, parse_statistical_input
from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan
from gfl2tool.services.doll_combat.acid_account_experiments import ACID_DOLLS, _skills
from gfl2tool.services.doll_combat.acid_schedule_vitals import _nominal_stability
from test_combat_acid_account_experiments import bundle
from test_calculated_panel import complete


def report():
    return build_account_dummy_draft(bundle())


def test_owned_draft_only_and_no_raw_identifiers():
    b = bundle()
    before = deepcopy(b.rows)
    r = build_account_dummy_draft(b)
    assert [m['doll_id'] for m in r['members']] == list(ACID_DOLLS)
    ready = [m for m in r['members'] if m['draft_label']]
    assert len(ready) == 1 and ready[0]['doll_id'] == 1051
    assert ready[0]['rank'] == 0 and ready[0]['selected_skill_id'] == 10510101
    assert ready[0]['loadout']['weapon_skill_id'] is not None
    assert ready[0]['loadout']['other_key_ids'] == [921051]
    assert len(r['statistical_input']['experiments']) == 1
    assert b.rows == before and '987654321' not in json.dumps(r)
    assert not r['ready_for_statistical_plan'] and not r['account_mutated']
    assert r == build_account_dummy_draft(b)


def test_unfilled_draft_and_confirmations_not_accepted():
    r = report()
    data = export_draft_input(r)
    e = data['experiments'][0]
    assert e['protocol']['coverage_confirmed'] is False
    assert e['scenario']['config']['conditions'][0]['operands']['final_attack'] is None
    assert e['scenario']['config']['conditions'][0]['operands']['effective_resistance_raw'] == ''
    assert not data['statistics']['assume_independent_runs']
    with pytest.raises(ValueError):
        StatisticalWorkbench(json.dumps(data).encode())
    assert data == r['statistical_input']


def test_account_panel_exact_prefill_is_opt_in_and_partial():
    s = complete(base=203, rate='12.2', emblem=1)
    s['panel']['private_results'][1051] = s['panel']['private_results'].pop(1)
    before = deepcopy(s)
    r = build_account_dummy_draft(bundle(), panel_session=s)
    row = next(m for m in r['members'] if m['doll_id'] == 1051)
    assert row['panel_candidates']['final_attack'] == dict(status='calculated_not_game_verified', candidate='228.766')
    assert row['panel_candidates']['crit_rate_percent']['candidate'] is None
    assert row['panel_candidates']['crit_damage_percent']['candidate'] is None
    original = deepcopy(r)
    plain = export_draft_input(r)
    filled = export_draft_input(r, use_panel_candidates=True)
    def operands(data):
        return data['experiments'][0]['scenario']['config']['conditions'][0]['operands']
    assert operands(plain)['final_attack'] is None
    assert operands(filled)['final_attack'] == '228.766'
    assert operands(filled)['crit_rate_percent'] is None
    assert operands(filled)['target_defense'] is None
    assert not filled['experiments'][0]['protocol']['coverage_confirmed']
    assert r == original and s == before
    with pytest.raises(ValueError):
        export_draft_input(r, use_panel_candidates=1)


def test_unverified_panel_and_mismatch():
    s = complete()
    s['panel']['private_results'][1051] = s['panel']['private_results'].pop(1)
    s['sidecar_status']['equipment_state'] = 'absent'
    r = build_account_dummy_draft(bundle(), panel_session=s)
    assert next(m for m in r['members'] if m['doll_id']==1051)['panel_candidates']['final_attack']['candidate'] is None
    s['bundle_sha256'] = 'b'*64
    with pytest.raises(ValueError, match='원본 불일치'):
        build_account_dummy_draft(bundle(), panel_session=s)


@pytest.mark.parametrize('did', ACID_DOLLS)
@pytest.mark.parametrize('rank', range(7))
def test_rank_specific_draft_skill(did, rank):
    skill = next(s for s in _skills(did, rank) if _nominal_stability(s['skill_id']) is not None)
    e = _draft(dict(doll_id=did), skill, 'a'*64)
    s = e['scenario']
    assert s['future_actions']['1'][0]['skill_id'] == s['timelines']['1'][0]['skill_id'] == skill['skill_id']
    assert s['future_actions']['1'][0]['doll_id'] == did
    assert len(e['protocol']['setup_label']) <= 100


def complete_draft(data):
    e = data['experiments'][0]
    e['protocol'].update(stage='dummy', game_build='synthetic', coverage_confirmed=True)
    s = e['scenario']
    s['states']['1'].update(hp=10000, stability=10, broken=False)
    cfg = s['config']
    cfg.update(assume_no_external_changes=True, assume_no_death_effects=True)
    cfg['critical_branching']['assume_independent_conditional_hits'] = True
    condition = cfg['conditions'][0]
    condition['broken'] = False
    condition['operands'].update(final_attack=1000, target_defense=100, weakness_count=0,
        cover_reduction_permille=0, base_bonus_percent=0, terms=[], effective_resistance_raw=None,
        crit_rate_percent=25, crit_damage_percent=150)
    data['statistics']['assume_independent_runs'] = True
    return data


def test_filled_draft_workbench_round_trip():
    data = complete_draft(export_draft_input(report()))
    raw = json.dumps(data).encode()
    e = parse_statistical_input(raw)['experiments'][0]
    p = prepare_acid_dummy_plan(protocol=e['protocol'], scenario=e['scenario'])
    assert all(m['complete'] for m in p['pairs'][0]['models'])
    assert p['pairs'][0]['models'][0]['outcomes'] == [dict(damage=728, probability='3/4'),dict(damage=1091, probability='1/4')]
    session = StatisticalWorkbench(raw)
    assert session.plan['total_requested_runs'] > 0 and not session.recorded
    session.verify_record(json.dumps(session.plan).encode())
    assert session.recorded


def test_capture_change_and_read_only_import(monkeypatch, tmp_path):
    b = bundle()
    s = complete()
    original = build_account_dummy_draft(b)['capture_token']
    b.archive_sha256 = 'b'*64
    assert build_account_dummy_draft(b)['capture_token'] != original
    b.archive_sha256 = 'a'*64
    path = tmp_path/'account.zip'
    calls = []
    def read(p, *, include_bundle):
        calls.append((p, include_bundle))
        return s, b
    monkeypatch.setattr('gfl2tool.services.account_reference_bridge.read_application_session', read)
    assert read_account_dummy_draft(path)['capture_token'] == original
    assert calls == [(path, True)] and not path.exists()
