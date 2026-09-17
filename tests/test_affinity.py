from __future__ import annotations

from gfl2tool.affinity import (
    affinity_items,
    effective_item_points,
    needs_pact,
    normalize_doll_name,
    preference_names,
    preference_profile,
    required_affinity,
    stage_capacity,
)


def _item(name: str):
    return next(item for item in affinity_items() if item.name == name)


def test_level_requirements_match_reference_table():
    assert [stage_capacity(level) for level in range(1, 9)] == [
        840,
        1960,
        3920,
        5880,
        700,
        1400,
        2800,
        24000,
    ]
    assert required_affinity(1, 9) == 41500
    assert required_affinity(1, 2, 100) == 740
    assert required_affinity(5, 6) == 700
    assert required_affinity(8, 9) == 24000
    assert required_affinity(9, 9) == 0


def test_pact_gate_is_only_crossing_level_five():
    assert needs_pact(1, 9)
    assert needs_pact(5, 6)
    assert not needs_pact(6, 9)
    assert not needs_pact(5, 5)


def test_ram_never_receives_preference_multiplier():
    ram = _item("차세대 RAM")
    assert ram.category is None
    assert effective_item_points(ram, "치타") == 100
    assert effective_item_points(ram, "네메시스-연광") == 100


def test_preferred_gifts_apply_doll_multiplier():
    assert effective_item_points(_item("최신형 통신기"), "치타") == 175
    assert effective_item_points(_item("외장 배터리"), "치타") == 90
    assert effective_item_points(_item("흑요 토끼 인형"), "치타") == 50
    assert effective_item_points(_item("전시회 티켓"), "치타") == 100


def test_linked_nemesis_name_variants_share_preference_profile():
    expected, known = preference_profile("네메시스-연광")
    assert known
    assert expected == (1.25, 1.75, 1.0, 1.5, 1.0)

    for alias in ("네메시스·연광", "네메시스 연광", "네메시스-연광"):
        profile, alias_known = preference_profile(alias)
        assert alias_known
        assert profile == expected

    assert normalize_doll_name("네메시스·연광") == normalize_doll_name("네메시스-연광")


def test_all_reference_rows_are_well_formed():
    items = affinity_items()
    assert len(items) == 43
    assert sum(item.category is None for item in items) == 3
    assert sum(item.category is not None for item in items) == 40
    assert {item.base for item in items} == {40, 60, 100}

    names = preference_names()
    assert len(names) == 65
    for name in names:
        profile, known = preference_profile(name)
        assert known
        assert len(profile) == 5
        assert set(profile) <= {1.0, 1.25, 1.5, 1.75}
        assert profile.count(1.75) == 1


def test_current_program_dolls_all_have_preference_profiles():
    import json
    from importlib import resources

    path = resources.files("gfl2tool.reference_data").joinpath("program_dolls.json")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    missing = []
    for row in payload.get("items") or []:
        name = str(row.get("name_ko") or "").strip()
        if name and not preference_profile(name)[1]:
            missing.append(name)
    assert missing == []


def test_sop_and_legacy_typo_aliases_resolve_to_same_profile():
    expected = (1.25, 1.75, 1.5, 1.0, 1.0)
    assert preference_profile("소프") == (expected, True)
    assert preference_profile("쇼프") == (expected, True)

    alias_pairs = {
        "드세브니": "드셰브니",
        "사크리": "샤크리",
        "엘바": "앨바",
        "보이마치나": "보이마스티나",
        "사이엘": "샤이엔",
        "루시": "류시",
        "이클레타": "이글레타",
    }
    for old_name, canonical_name in alias_pairs.items():
        canonical, known = preference_profile(canonical_name)
        assert known
        assert preference_profile(old_name) == (canonical, True)
