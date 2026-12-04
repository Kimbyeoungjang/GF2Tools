"""Exact reference support planning and optional private V35 roundtrip."""
from copy import deepcopy
from itertools import combinations
import os
from pathlib import Path

import pytest

from gf2_account_import.reference_data import baseline
from gfl2tool.services.support_allocation import suggest_support_layout
from gfl2tool.services.support_observations import SupportObservations
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.repository import Repository
from test_support_allocation import fixture


def test_capacity_layout_matches_exhaustive_small_pool():
    doc, ref = fixture()
    before = deepcopy(doc)
    # Three compatible candidates for two existing slots and two empty slots;
    # one other-frame candidate. The second formation's strong chip is protected.
    for limit in (12, 18, 24, 30):
        result = suggest_support_layout(doc, ref, 1, limit, weights=(1,0,0,0,0,0))
        assert result['status'] == 'ok'
        candidates = [10,20,40,888]  # tier 2 costs 12, others cost 6
        best = max(sum(candidates[i] for i in picked)
                   for n in range(5) for picked in combinations(range(4), n)
                   if sum(12 if i==3 else 6 for i in picked) <= limit)
        assert result['suggested_total'] == best
        assert result['suggested_capacity'] <= limit
        assert result['suggested_total'] >= result['current_total']
        assert all(r['new_uid'] not in ('102','104') for r in result['changes'])
        assert len([r['new_uid'] for r in result['changes'] if r['new_uid']]) == len({r['new_uid'] for r in result['changes'] if r['new_uid']})
    assert doc == before


def test_capacity_layout_unknown_and_inconsistent_rejected():
    doc, ref = fixture()
    assert suggest_support_layout(doc, ref, 1, None)['status']=='missing_capacity'
    assert suggest_support_layout(doc, ref, 1, 6)['status']=='missing_capacity'
    doc['sections']['support_formations']['formations'][0]['used_capacity']=None
    assert suggest_support_layout(doc, ref, 1, 180)['status']=='missing_capacity'
    doc['sections']['support_formations']['formations'][0]['used_capacity']=13
    assert suggest_support_layout(doc, ref, 1, 180)['status']=='capacity_mismatch'


def test_no_changes_when_equal_score_and_same_capacity():
    doc, ref = fixture()
    owned = doc['sections']['support_chips']['normal']
    owned['103']['attributes']=[10,0,0,0,0,0]
    owned['105']['attributes']=[0,0,0,0,0,0]
    result=suggest_support_layout(doc,ref,1,12)
    assert result['changes']==[]
    assert result['current_attributes']==result['suggested_attributes']


def test_snapshot_mismatch_rejected_before_display():
    with pytest.raises(ValueError,match='참조 팩'):
        SupportObservations({'reference_data':{'schema':'gf2-reference-csv-1','sha256':'0'*64}},baseline())


def test_actual_support_views_and_optimizer(tmp_path):
    path = os.environ.get('GF2_V35_TEST_ZIP')
    if not path:
        pytest.skip('external private fixture not supplied')
    with Repository(tmp_path/'test.db') as repo:
        import_user_csv_bundle(repo, Path(path))
        view = SupportObservations.from_repo(repo)
        assert view is not None
        assert len(view.chips)==len(view.rows['support_chips.csv'])
        assert len(view.forms)==len(view.rows['support_formations.csv'])
        assert len(view.reference['support_slots'])==42
        assert all(view.chip_name(kind,uid) for kind,uid in view.chips)
        assert all(not view.special_effects(r) for r in view.chip_rows('special') if not r['player_amplification_level'])
        before=deepcopy(view.rows)
        for pos,form in view.forms.items():
            for unit in view.units[pos]:
                if unit['present']=='1':
                    assert view.unit_detail(unit)['name']
            result=view.suggest(pos)
            assert result['status']=='ok'
            if form['used_capacity']:
                full=view.suggest(pos,full_layout=True)
                assert full['status']=='ok'
                assert full['suggested_capacity']<=full['capacity_limit']
                assert full['suggested_total']>=result['suggested_total']
            else:
                assert view.suggest(pos,full_layout=True)['status']=='missing_capacity'
        assert view.rows==before
        # A stale core inventory cannot expose previous account observations.
        repo.replace_dolls([])
        assert SupportObservations.from_repo(repo) is None


def test_special_effect_labels_cover_approved_catalog_without_guessing_values():
    import csv, io
    from gf2_account_import.reference_data import load_index
    from gfl2tool.services.support_observations import special_effect_lines
    path = Path(__file__).parents[1] / 'src/gfl2tool/reference_data/approved_reference/reference_data.json'
    snapshot = load_index(path)
    effects = list(csv.DictReader(io.StringIO(snapshot.data['static_tables/support_skill_effect_candidates.csv'].decode('utf-8-sig'))))
    assert len(effects) == 293
    lines = special_effect_lines(effects)
    assert len(lines) == 14 and '기타 효과' not in lines
    assert all('%' not in line and '인자' not in line for line in lines)
    assert len(special_effect_lines(effects, developer=True)) == 293
    assert special_effect_lines([]) == []
    assert special_effect_lines([{'property_name':'new_unknown_property'}])[0] == '기타 효과'


def test_unknown_support_reference_ids_hidden_in_normal_mode():
    from gfl2tool.services.support_observations import reference_name
    assert reference_name('정밀', 1) == '정밀'
    assert reference_name('', 1234) == '이름 없음'
    assert reference_name('', 1234, developer=True) == '1234'
    o = SupportObservations.__new__(SupportObservations)
    o.chips = {('normal','999'):{'model_id':'87654'}}
    o.names = {}
    o.texts = {}
    o.assignments = {}
    assert o.chip_name('normal','999',developer=False) == '이름 없음'
    assert o.chip_name('normal','999',developer=True) == '87654'
    assert o.chip_name('normal','',developer=False) == '빈 슬롯'
    assert o.attr_name(987,developer=False) == '이름 없음'
