"""Account-bound experiments with synthetic post-import fixtures only."""
from copy import deepcopy
import json

import pytest

from gfl2tool.services.doll_combat.acid_account_experiments import (
    account_acid_experiment_templates, plan_account_acid_experiments, _skills)
from test_team_account import equipped, synthetic, REV


def bundle():
    b, _ = equipped()
    b.archive_sha256 = 'a'*64
    return b


def plan(b, cases=(), observations=(), **kwargs):
    options = dict(revision=REV, doll_ids=[1051], compare_intermediate=True,
                   cases=list(cases), observations=list(observations))
    options.update(kwargs)
    return plan_account_acid_experiments(b, **options)


def condition(b, **kwargs):
    member = plan(b)['templates']['members'][0]
    c = deepcopy(member['template'])
    c.update(case_id=1, skill_id=10510501, confirmed_loadout=True, confirmed_no_overlap=True,
             other_damage_terms=[])
    c['operands'].update(final_attack='1000.125', target_defense='500.125', base_bonus_percent=20,
                         crit_rate_percent=50, crit_damage_percent=150, effective_resistance_raw=0,
                         weakness_count=1, cover_reduction_permille=600)
    c['state'].update(hp_permille=1000, out_of_turn=False, shielded=False, melee=False,
                      damage_kind='area', target_stability_broken=False, nearby_allies_5=2)
    c.update(kwargs)
    return c


def test_template_and_no_instance_leak():
    b = bundle()
    before = deepcopy(b.rows)
    r = plan(b)
    m = r['templates']['members'][0]
    assert m['status'] == 'current_loadout_candidate' and not m['reasons']
    assert m['loadout']['other_key_ids'] == [921051]
    assert m['template']['operands']['final_attack'] is None
    assert m['template']['state']['nearby_allies_5'] is None
    assert r['research'] is None and r['planned_count'] == 0
    assert '987654321' not in json.dumps(r) and b.rows == before
    assert r == plan(b)


def test_candidate_and_explicit_terms():
    b = bundle()
    c = condition(b, other_damage_terms=[dict(buff_id=1051072, scalar='hit_damage', raw_permille=300)])
    old = deepcopy(c)
    r = plan(b,[c])
    assert c == old and r['planned_count'] == 1 and not r['blocked']
    h = r['research']['cases'][0]
    assert h['element'] == 'acid' and h['exact_operands']['coefficient_permille'] == '1300'
    assert len(h['models']) == 27 and h['account_provenance']['skill']['skill_id'] == 10510501
    assert h['terms'][0] == dict(scalar='hit_damage',raw_permille=300)
    assert h['observation_template']['case_token'] == h['account_provenance']['case_token']
    assert not r['game_realizability_confirmed'] and not r['damage_scoring'] and not r['account_mutated']


@pytest.mark.parametrize('did',[1021,1051,1052])
@pytest.mark.parametrize('rank',range(7))
def test_rank_skills(did,rank):
    rows = _skills(did,rank)
    assert rows and all(r['skill_id']//10000 == did for r in rows)
    assert len({r['position'] for r in rows}) == len(rows)
    assert all(r['coefficient_permille'] > 0 for r in rows)
    if did == 1052:
        assert next(r for r in rows if r['position']==2)['execution_skill_id'] % 10 == 1
    if did == 1021:
        assert next(r for r in rows if r['position']==4)['element'] == 'acid'


@pytest.mark.parametrize('field,value',[('confirmed_loadout',False),('confirmed_no_overlap',False),('other_damage_terms',None)])
def test_explicit_confirmation_blocks(field,value):
    b = bundle()
    c = condition(b, **{field:value})
    r = plan(b,[c])
    assert r['planned_count'] == 0 and r['blocked'][0]['case_id'] == 1


@pytest.mark.parametrize('operand',['final_attack','target_defense','effective_resistance_raw'])
def test_missing_operands_block(operand):
    b = bundle()
    c = condition(b)
    c['operands'][operand] = None
    assert plan(b,[c])['blocked'][0]['reasons'] == ['missing_effective_operand_or_trigger_state']


def test_missing_gear_blocks():
    b = bundle()
    b.rows['weapon_slot_observations.csv'].pop()
    r = plan(b)
    m = r['templates']['members'][0]
    assert m['status'] == 'blocked' and m['template'] is None


def test_unknown_gear_not_zero():
    b = synthetic()
    b.archive_sha256 = 'a'*64
    assert plan(b)['templates']['members'][0]['status'] == 'blocked'


@pytest.mark.parametrize('field,value',[('skill_id',10510502),('doll_id',1052),('case_id',True),('confirmed_loadout',1)])
def test_invalid_cases(field,value):
    b = bundle()
    c = condition(b, **{field:value})
    with pytest.raises(ValueError):
        plan(b,[c])


def test_duplicates_and_wrong_element():
    b = bundle()
    c = condition(b)
    with pytest.raises(ValueError):
        plan(b,[c,c])
    c['state']['element'] = 'physical'
    with pytest.raises(ValueError):
        plan(b,[c])


def test_physical_hit_excludes_acid_terms():
    b = bundle()
    c = condition(b, skill_id=10510101, other_damage_terms=[dict(buff_id=1051091815,scalar='element_add_poison',raw_permille=50)])
    c['state']['damage_kind'] = 'single'
    h = plan(b,[c])['research']['cases'][0]
    assert h['element'] == 'physical' and h['exact_operands']['coefficient_permille'] == '800'
    assert all(t['scalar'] != 'element_add_poison' for t in h['terms'])


def test_token_and_followup():
    b = bundle()
    c = condition(b)
    h = plan(b,[c])['research']['cases'][0]
    obs = dict(h['observation_template'], actual_operands_confirmed=True, observed_critical=True,
               damage_offered=h['models']['additive_floor']['exact_critical_hit'])
    r = plan(b,[c],[obs])
    assert 'additive_floor' in r['followup']['surviving_models']
    assert not r['followup']['formula_selection_confirmed']
    c['operands']['final_attack'] = 999
    with pytest.raises(ValueError,match='토큰'):
        plan(b,[c],[obs])
    c['operands']['final_attack'] = '1000.125'
    b.archive_sha256 = 'b'*64
    with pytest.raises(ValueError,match='토큰'):
        plan(b,[c],[obs])


def test_no_exact_match_not_promoted():
    b = bundle()
    c = condition(b)
    h = plan(b,[c])['research']['cases'][0]
    obs = dict(h['observation_template'],actual_operands_confirmed=True, observed_critical=False,damage_offered=99999999)
    assert plan(b,[c],[obs])['followup']['status'] == 'no_exact_model'
    obs['observed_critical'] = None
    assert plan(b,[c],[obs])['followup'] is None


def test_revision_digest_and_roster_validation():
    b = bundle()
    for ids in ([1051,1051], [True], [1001], []):
        with pytest.raises(ValueError):
            account_acid_experiment_templates(b,revision=REV,doll_ids=ids)
    b.archive_sha256 = ''
    with pytest.raises(ValueError):
        plan(b)


def test_owned_key_and_remolding_terms():
    from test_account_traits import key, owner
    b = bundle()
    key(b,1,901027,1051)
    uid = '987654399'
    b.rows['doll_core_slots.csv'][0]['uid'] = uid
    b.rows['remolding_details.csv'].append(dict(uid=uid,model_reference_status='catalog_consistent'))
    b.rows['remolding_options.csv'].append(dict(uid=uid,position='1',option_id='2400301',feature_group_id='24003',option_level='1',option_reference_status='catalog_consistent'))
    owner(b,'remolding',uid,1051)
    c = condition(b)
    c['state']['out_of_turn'] = True
    c['key_confirmations'] = {'901027:10270907':True}
    r = plan(b,[c])
    h = r['research']['cases'][0]
    assert h['terms'] == [dict(scalar='hit_damage',raw_permille=100),
                          dict(scalar='outround_dam',raw_permille=70),
                          dict(scalar='element_add_poison',raw_permille=2)]
    assert uid not in json.dumps(r)
    c['other_damage_terms'] = [dict(buff_id=10270907,scalar='outround_dam',raw_permille=70)]
    with pytest.raises(ValueError,match='중복'):
        plan(b,[c])
    c['other_damage_terms'] = []
    c['key_confirmations']['901027:10270907'] = None
    assert plan(b,[c])['blocked'][0]['reasons'] == ['missing_key_or_other_effect_confirmation']


def test_partial_owned_key_blocks():
    from test_account_traits import key
    b = bundle()
    key(b,1,901001,1051)
    c = condition(b)
    c['key_confirmations'] = {'901001:100109071':True}
    r = plan(b,[c])
    assert r['research'] is None and r['blocked'][0]['unresolved'][0]['id'] == 901001
