from collections import Counter
from copy import deepcopy
import re

from gf2_account_import.reference_data import baseline
from gfl2tool.services.support_observations import SupportObservations
from gfl2tool.services.equipment_descriptions import resolve_key_terms
from test_reference_resolution import bundled_catalog


def view():
    snapshot = baseline()
    return SupportObservations({'reference_data': snapshot.metadata(), 'rows': {}}, snapshot)


def account_row(stage):
    return {'model_id': stage['model_id'], 'player_amplification_level': stage['level'],
            'amplification_reference_status': 'catalog_consistent_explicit_stage',
            'amplification_break_record_id': stage['break_record_id'],
            'amplification_skill_group_id': stage['skill_group_id'],
            'amplification_skill_id': stage['skill_id']}


def test_key_terms_screen_corroborated_charge():
    row = next(r for r in bundled_catalog()['fixed_keys'] if r['id'] == 204505)
    raw = deepcopy(row)
    resolved = resolve_key_terms(row)['description']
    assert resolved == row['description'].replace('{0}', '음전하').replace('{1}', '치명률 상승').replace('{2}', '피해 상승')
    assert row == raw
    changed = dict(row, description=row['description'] + ' 변경')
    assert resolve_key_terms(changed) == changed


def test_all_special_stages_reference_coverage():
    o = view()
    results = {k: o.special_effect_detail(account_row(v)) for k, v in o.special_stages.items()}
    assert len(results) == 378
    assert Counter(r['status'] for r in results.values()) == {'linked_reference': 376, 'partial_reference': 2}
    assert {k for k,v in results.items() if v['status'] == 'partial_reference'} == {(2201401,3),(2211401,3)}
    assert all(r['effects'] for r in results.values())


def test_special_stage_mismatch_and_missing_are_not_empty_effects():
    o = view()
    row = account_row(o.special_stages[2201401,3])
    for key in ('model_id','player_amplification_level','amplification_break_record_id','amplification_skill_group_id','amplification_skill_id'):
        assert o.special_effect_detail(dict(row, **{key:'999999'})) == {'status':'stage_mismatch','effects':[]}
    assert o.special_effect_detail(dict(row, amplification_reference_status='field_absent')) == {'status':'unknown_stage','effects':[]}
    o.special_links.clear()
    assert o.special_effect_detail(row) == {'status':'missing_reference','effects':[]}


def test_display_skill_links_and_unknown_terms():
    o = view()
    visible, hidden = set(), set()
    for ident, links in o.battle_links.items():
        row = {'unit_id':'0','skill_id':str(ident),'formation_position':'1','slot_position':'1'}
        general = o.unit_detail(row, developer=False)['combat']
        debug = o.unit_detail(row, developer=True)['combat']
        expected = {int(r['battle_skill_id']) for r in links if r['display_present']=='1'}
        assert {int(r['skill_id']) for r in general} == expected
        assert all(r['name_ko'] for r in general)
        visible.update(expected)
        hidden.update(int(r['skill_id']) for r in debug if int(r['skill_id']) not in expected)
    assert len(visible) == 96 and len(hidden) == 38 and not (visible & hidden)
    assert Counter(r['name_ko'] for r in o.combat.values() if re.search(r'\{\d+\}',r['description_ko'])) == {'중화력 유탄':8,'용융 프로토콜':10,'전시안':10,'키네틱 비트':16}
