import csv
import json
import re
from collections import defaultdict
from importlib import resources

from gfl2tool.affinity import preference_profile
from gfl2tool.services.equipment_descriptions import resolve_key_terms, readable_key_description
from gfl2tool.services.inventory_presentation import key_family, item_category
from gfl2tool.services.tactic_equipment import TacticEquipmentCatalog
from gfl2tool.repository import Repository
from gfl2tool import reference


def bundled_catalog():
    return json.loads(resources.files('gfl2tool.reference_data').joinpath('tactic_equipment_catalog.json').read_text(encoding='utf-8'))


def test_all_67_reference_gift_groups_match_calculator():
    dolls = json.loads(resources.files('gfl2tool.reference_data').joinpath('program_dolls.json').read_text(encoding='utf-8'))
    names = {r['id']: r['name_ko'] for r in dolls['items']}
    # API Table 1216453 dolls.json, read 2026-11-26. The bundled older list lacks these IDs.
    names.update({1080:'아스테리아',1081:'이글레타',1082:'세실리아',1083:'에이전트',1084:'콜펜·도플갱어'})
    groups = defaultdict(lambda: defaultdict(set))
    tables = resources.files('gf2_account_import.static_tables')
    with tables.joinpath('gift_preference_bonuses.csv').open(encoding='utf-8-sig', newline='') as f:
        bonuses = {int(r['source_field']): int(r['bonus_percent']) for r in csv.DictReader(f)}
    with tables.joinpath('gift_preference_group_candidates.csv').open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            groups[int(r['doll_id'])][int(r['source_field'])].add(int(r['gift_item_id']))
    assert len(groups) == 67
    for doll_id, tiers in groups.items():
        values = [1.] * 5
        assert set(tiers) == set(bonuses)
        categories = set()
        for field, ids in tiers.items():
            assert len(ids) == 8
            category = (min(ids) - 300006) // 8
            assert 0 <= category < 5 and category not in categories
            assert ids == set(range(300006+8*category,300014+8*category))
            categories.add(category)
            values[category] = 1 + bonuses[field]/100
        assert preference_profile(names[doll_id]) == (tuple(values), True)


def test_key_terms_all_mapped_rows_exact_and_numeric_content_preserved():
    data = bundled_catalog()
    counts = {}
    for k in ('common_keys','fixed_keys','expansion_keys'):
        changed = 0
        for original in data[k]:
            before = dict(original)
            resolved = resolve_key_terms(original)
            assert original == before
            if resolved != original:
                changed += 1
                assert readable_key_description(resolved['description'])[1] == 0
                # Only template terms change, not existing numbers, markup or sentences.
                raw = re.sub(r'\{\d+\}', '', original['description'])
                assert re.findall(r'\d+(?:\.\d+)?', raw) == re.findall(r'\d+(?:\.\d+)?', re.sub(r'\{\d+\}', '', resolved['description']))
        counts[k] = changed
    assert counts == {'common_keys':9,'fixed_keys':204,'expansion_keys':38}


def test_key_terms_do_not_modify_updated_template_or_other_id():
    row = next(x for x in bundled_catalog()['common_keys'] if x['id']==901008)
    assert '통찰' in resolve_key_terms(row)['description']
    changed = dict(row, description=row['description'].replace('3칸','4칸'))
    assert resolve_key_terms(changed) == changed
    assert resolve_key_terms(dict(row, id=123))['description'] == row['description']


def test_catalog_load_resolves_names_without_mutating_installed_source(tmp_path):
    data = bundled_catalog()
    folder = tmp_path / 'reference_data'; folder.mkdir()
    path = folder / 'tactic_equipment_catalog.json'
    path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    original = path.read_bytes()
    try:
        with Repository(tmp_path/'gfl2.db') as repo:
            result = TacticEquipmentCatalog(repo).load()
            assert all(readable_key_description(row['description'])[1] == 0 for row in result['common_keys'])
            assert path.read_bytes() == original
    finally:
        reference.configure_override_root(None)


def test_offline_categories_and_key_type_fallback():
    assert key_family(None, 91001) == '파생키'
    assert key_family(None, 911001) == '결합키'
    assert item_category(None, 1, set()) == '재화'
    assert item_category(None, 300007, set()) == '선물'
    assert item_category('known', 1, set(), 174) == '요리'  # installed category wins


def test_reordered_and_repeated_tokens_are_resolved_by_index():
    rows = {r['id']: r for k in ('fixed_keys','expansion_keys') for r in bundled_catalog()[k]}
    assert '불덩이</color> 효과를 받을 때' in resolve_key_terms(rows[202202])['description']
    assert '긴급 지원</color>을' in resolve_key_terms(rows[202202])['description']
    assert resolve_key_terms(rows[202802])['description'].count('온열 회복') == 2
    assert resolve_key_terms(rows[921042])['description'].count('양전하') == 2
    assert '호승심' in resolve_key_terms(rows[921052])['description']
    updated = dict(rows[921052], description=rows[921052]['description'] + ' 변경')
    assert resolve_key_terms(updated) == updated


def test_repeated_terms_and_ambiguous_charge_remain_safe():
    rows = {r['id']: r for k in ('fixed_keys','expansion_keys') for r in bundled_catalog()[k]}
    assert resolve_key_terms(rows[921032])['description'].count('조율') == 3
    assert resolve_key_terms(rows[921021])['description'].count('행동 지원') == 2
    for key in (204504, 921045):
        assert readable_key_description(resolve_key_terms(rows[key])['description'])[1] == 0
    assert resolve_key_terms(dict(rows[202304], description=rows[202304]['description'] + ' 변경'))['description'].endswith(' 변경')


def test_multi_term_and_ambiguous_effects():
    rows = {r['id']: r for k in ('fixed_keys','expansion_keys') for r in bundled_catalog()[k]}
    assert resolve_key_terms(rows[921039])['description'].count('서리 보호막') == 3
    assert resolve_key_terms(rows[921051])['description'].count('몽유') == 3
    assert '범위 방어Ⅰ' in resolve_key_terms(rows[204305])['description']
    assert '젖음' in resolve_key_terms(rows[921047])['description']
    for key in (921045,):
        assert readable_key_description(resolve_key_terms(rows[key])['description'])[1] == 0
    updated = dict(rows[921048], description=rows[921048]['description'] + ' 변경')
    assert resolve_key_terms(updated) == updated


def test_repeated_and_reordered_effect_terms():
    rows = {r['id']: r for k in ('fixed_keys', 'expansion_keys') for r in bundled_catalog()[k]}
    assert resolve_key_terms(rows[205305])['description'].count('마비') == 2
    assert resolve_key_terms(rows[921053])['description'].count('공격적 투자') == 2
    nikita = resolve_key_terms(rows[921055])['description']
    assert nikita.index('정기') < nikita.index('반격') < nikita.index('쿨리치의 충성')
    lobelia = resolve_key_terms(rows[921057])['description']
    assert lobelia.index('찬란한 승화') < lobelia.index('추가 스킬') < lobelia.index('심층 통찰') < lobelia.index('약점 판명') < lobelia.index('서리밭')
    assert '음전하' in resolve_key_terms(rows[204505])['description']
    updated = dict(rows[921061], description=rows[921061]['description'] + ' 변경')
    assert resolve_key_terms(updated) == updated


def test_reordered_summon_and_tile_terms():
    rows = {r['id']: r for k in ('fixed_keys', 'expansion_keys') for r in bundled_catalog()[k]}
    florence = resolve_key_terms(rows[921064])['description']
    assert florence.index('실체 소환물') < florence.index('자극제') < florence.index('아리오스') < florence.index('광적 희열') < florence.index('적시기Ⅰ')
    alba = resolve_key_terms(rows[921065])['description']
    assert alba.count('혹한 보호막') == 2
    assert '액화질소 가시' in alba
    assert resolve_key_terms(rows[207004])['description'].count('불스아이') == 2
    basti = resolve_key_terms(rows[207106])['description']
    assert basti.index('“깜찍이”') < basti.index('독장')
    for key in (204504, 921045):
        assert readable_key_description(resolve_key_terms(rows[key])['description'])[1] == 0
    updated = dict(rows[921064], description=rows[921064]['description'] + ' 변경')
    assert resolve_key_terms(updated) == updated


def test_remaining_and_reordered_terms():
    rows = {r['id']: r for k in ('fixed_keys', 'expansion_keys') for r in bundled_catalog()[k]}
    unresolved = {k for k, r in rows.items() if readable_key_description(resolve_key_terms(r)['description'])[1]}
    assert unresolved == set()
    assert '우선 프로세스' in resolve_key_terms(rows[204903])['description']
    assert '상처' in resolve_key_terms(rows[921043])['description']
    assert resolve_key_terms(rows[207705])['description'].count('호영') == 3
    nemesis = resolve_key_terms(rows[207503])['description']
    assert nemesis.index('예언Ⅱ: 수페르니타스') < nemesis.index('은폐')
    colleda = resolve_key_terms(rows[207901])['description']
    assert colleda.count('크립터') == 2 and colleda.count('운동 에너지 회수') == 2
    updated = dict(rows[207901], description=rows[207901]['description'] + ' 변경')
    assert resolve_key_terms(updated) == updated


def test_all_five_screen_verified_terms_and_changed_template_guard():
    rows={r['id']:r for k in ('fixed_keys','expansion_keys') for r in bundled_catalog()[k]}
    expected={204504:'음전하</color> 보유자',204505:'음전하</color> 보유 중인 보스',
              207202:'단일</color> 1스택당',207902:'크립터</color>가 쓰러질 피해',
              921045:'양전하</color> 개수'}
    for ident,fragment in expected.items():
        row=rows[ident]
        assert fragment in resolve_key_terms(row)['description']
        changed=dict(row,description=row['description']+' 변경')
        assert resolve_key_terms(changed)==changed
    assert '상태에서' not in resolve_key_terms(rows[207902])['description']
    assert '치명률 상승Ⅰ' not in resolve_key_terms(rows[204505])['description']
