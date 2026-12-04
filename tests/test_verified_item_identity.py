import pytest

from gfl2tool.services.affinity_item_links import AffinityItemLinkStore, CONFIRMED_RAM_IDS
from gfl2tool.services.item_identity import item_identity


def test_ram_is_verified_not_inferred():
    assert CONFIRMED_RAM_IDS == {'평범한 RAM': 300003, '대용량 RAM': 300004, '차세대 RAM': 300005}
    for name, uid in CONFIRMED_RAM_IDS.items():
        item = item_identity(uid)
        assert item and item.status == 'user_verified' and item.name == name


def test_table_verified_names_are_not_labeled_candidates():
    assert item_identity(300024).label == "정교한 손거울"
    assert item_identity(300024).status == "table_verified"
    assert item_identity(1234567) is None


def test_confirmed_ram_link_is_merged_with_manual_gifts(tmp_path):
    store = AffinityItemLinkStore(tmp_path)
    store.save({'캠핑 세트': 300019})
    assert store.resolved_links()['캠핑 세트'] == 300019
    assert len(store.resolved_links()) == 43
    with pytest.raises(ValueError):
        store.save({'평범한 RAM': 120})
    with pytest.raises(ValueError):
        store.save({'캠핑 세트': 300003})


def test_corrupt_legacy_conflict_does_not_hide_ram(tmp_path):
    store = AffinityItemLinkStore(tmp_path)
    store.path.write_text('{"schema":1,"links":{"캠핑 세트":300003}}', encoding='utf8')
    assert all(store.resolved_links()[name] == uid for name, uid in CONFIRMED_RAM_IDS.items())
    assert len(store.resolved_links()) == 43


def test_verified_ram_sync_uses_csv_item_counts(tmp_path):
    store = AffinityItemLinkStore(tmp_path)
    counts, missing = store.quantities_for_links(
        store.resolved_links(),
        {'300003': {'item_id': 300003, 'quantity': 13577},
         '300004': {'item_id': 300004, 'quantity': 6114},
         '300005': {'item_id': 300005, 'quantity': 459}},
    )
    assert counts == {'평범한 RAM': 13577, '대용량 RAM': 6114, '차세대 RAM': 459}
    assert len(missing) == 40


def test_legacy_invalid_manual_ram_is_skipped_on_load(tmp_path):
    store = AffinityItemLinkStore(tmp_path)
    store.path.write_text('{"schema":1,"links":{"평범한 RAM":999,"캠핑 세트":300019}}', encoding='utf8')
    assert store.load() == {'캠핑 세트':300019}
    assert store.resolved_links()['캠핑 세트'] == 300019
    assert len(store.resolved_links()) == 43


def test_verified_bundle_covers_every_gift_and_ignores_old_incorrect_manual_link(tmp_path, monkeypatch):
    from gfl2tool.affinity import affinity_items
    from gfl2tool import reference
    monkeypatch.setattr(reference, "account_reference", lambda: {"items": []})
    store = AffinityItemLinkStore(tmp_path)
    store.save({"합성 조미료": 300029, "소체 보수액": 300028})
    links = store.resolved_links()
    assert set(links) == {a.name for a in affinity_items()}
    assert len(set(links.values())) == 43
    assert links["합성 조미료"] == 300028 and links["소체 보수액"] == 300029
    for item in affinity_items():
        assert item_identity(links[item.name]).gift_base == item.base
    assert not store.screenshot_link_candidates({}, {str(i): {} for i in links.values()})


def test_item_identity_reuses_preloaded_catalog(monkeypatch):
    from gfl2tool.services import item_identity as service
    catalog = service.item_identities()
    def unexpected_reload():
        raise AssertionError("catalog was reloaded")
    monkeypatch.setattr(service, "item_identities", unexpected_reload)
    assert service.item_identity(300024, identities=catalog) == catalog[300024]
    assert service.item_identity(1234567, identities=catalog) is None
