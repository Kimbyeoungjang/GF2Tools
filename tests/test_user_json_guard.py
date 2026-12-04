from datetime import date
import json

import pytest

from gfl2tool.services.checklist import ChecklistStore
from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
from gfl2tool.services.doll_skill_cycles import DollSkillCycleStore
from gfl2tool.services.formation_cycle_overlay import FormationCycleOverlayStateStore
from gfl2tool.services.doll_categories import DollCategoryStore
from gfl2tool.services.affinity_inventory import AffinityInventoryStore
from gfl2tool.services.affinity_item_links import AffinityItemLinkStore
from gfl2tool.services.remolding_allocation_priority import RemoldingAllocationPriorityStore
from gfl2tool.tactics import TacticStore


@pytest.mark.parametrize('factory,mutate', [
    (ChecklistStore, lambda s: s.reset_defaults()),
    (FormationMemberPreferenceStore, lambda s: s.set_skill_actions(1, 1, 101, ['A'])),
    (DollSkillCycleStore, lambda s: s.set_actions(101, ['A'])),
    (FormationCycleOverlayStateStore, lambda s: s.set_state(1, {'width': 500})),
    (DollCategoryStore, lambda s: s.save({'test': ['101']})),
    (AffinityInventoryStore, lambda s: s.save({'A': 2})),
    (AffinityItemLinkStore, lambda s: s.save({})),
    (RemoldingAllocationPriorityStore, lambda s: s.set_global_order(['101'])),
])
@pytest.mark.parametrize('damaged', [b'{broken', b'\xff\xfe', b'[]', b'{}', b'{"schema":1,"schema":1}'])
def test_user_file_preserved(tmp_path, factory, mutate, damaged):
    store = factory(tmp_path)
    store.path.write_bytes(damaged)
    store.load()
    assert store.path.read_bytes() == damaged
    with pytest.raises(ValueError, match='설정'):
        mutate(store)
    assert store.path.read_bytes() == damaged


@pytest.mark.parametrize('attribute,save', [('library_path', lambda s: s.save([])), ('overlay_state_path', lambda s: s.save_overlay_states({}))])
def test_tactic_direct_save_preserves_invalid(tmp_path, attribute, save):
    store = TacticStore(tmp_path)
    path = getattr(store, attribute)
    path.parent.mkdir()
    path.write_bytes(b'{broken')
    with pytest.raises(ValueError, match='설정'):
        save(store)
    assert path.read_bytes() == b'{broken'


@pytest.mark.parametrize('field,value', [('plans', []), ('equipment_plans', []), ('final_panel_presets', {'1': []}), ('schema_version', 2)])
def test_formation_nested_or_future_schema(tmp_path, field, value):
    store = FormationMemberPreferenceStore(tmp_path)
    payload = store.load()
    payload[field] = value
    store.path.write_text(json.dumps(payload))
    original = store.path.read_bytes()
    with pytest.raises(ValueError):
        store.remove_captured_formation(1)
    with pytest.raises(ValueError):
        store.save(store.load())
    assert store.path.read_bytes() == original


def test_checklist_calendar_does_not_replace_corruption(tmp_path):
    store = ChecklistStore(tmp_path)
    day = date(2026, 12, 3)
    payload = store.load(today=day)
    payload['items']['daily'][0]['checked'] = 'false'
    store.path.write_text(json.dumps(payload))
    original = store.path.read_bytes()
    store.load(today=date(2026, 12, 4))
    with pytest.raises(ValueError):
        store.merge_checks(payload['periods'], {}, today=day)
    assert store.path.read_bytes() == original
    # Explicit restoration of a valid file permits saving again.
    payload['items']['daily'][0]['checked'] = True
    store.path.write_text(json.dumps(payload))
    store.set_checked('daily', payload['items']['daily'][0]['id'], False, today=day)
    assert not store.load(today=day)['items']['daily'][0]['checked']


def test_guarded_atomic_failure_preserves_valid_file(tmp_path, monkeypatch):
    from gfl2tool import atomic_io
    store = FormationMemberPreferenceStore(tmp_path)
    store.set_skill_actions(1, 1, 101, ['A'])
    original = store.path.read_bytes()
    def fail(*args):
        raise OSError('simulated replacement failure')
    monkeypatch.setattr(atomic_io.os, 'replace', fail)
    with pytest.raises(OSError):
        store.set_skill_actions(1, 1, 101, ['B'])
    assert store.path.read_bytes() == original
    assert not list(tmp_path.glob('*.tmp'))


def test_oversized_library_is_readable_but_not_truncated_on_save(tmp_path):
    from gfl2tool.tactics import MAX_TACTICS, Tactic
    store = TacticStore(tmp_path)
    store.root.mkdir()
    store.library_path.write_text(json.dumps({'schema': 1, 'tactics': [Tactic(title=str(i)).to_dict() for i in range(MAX_TACTICS + 1)]}))
    original = store.library_path.read_bytes()
    loaded = store.load()
    assert len(loaded) == MAX_TACTICS
    with pytest.raises(ValueError):
        store.save(loaded)
    assert store.library_path.read_bytes() == original
