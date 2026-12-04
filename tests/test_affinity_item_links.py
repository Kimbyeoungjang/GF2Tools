import json

import pytest

from gfl2tool.affinity import affinity_items
from gfl2tool.services.affinity_item_links import AffinityItemLinkStore


def test_link_store_is_explicit_and_persistent(tmp_path):
    name1, name2 = (item.name for item in affinity_items()[3:5])
    store = AffinityItemLinkStore(tmp_path)
    assert store.load() == {}
    store.save({name1: 202, name2: 228})
    assert AffinityItemLinkStore(tmp_path).load() == {name1: 202, name2: 228}
    assert json.loads(store.path.read_text(encoding="utf-8"))["schema"] == 1


def test_ambiguous_or_unknown_links_not_accepted(tmp_path):
    name1, name2 = (item.name for item in affinity_items()[3:5])
    store = AffinityItemLinkStore(tmp_path)
    with pytest.raises(ValueError):
        store.save({name1: 202, name2: 202})
    with pytest.raises(ValueError):
        store.save({"임의로 추측한 이름": 999})
    with pytest.raises(ValueError):
        store.save({name1: True})
    assert store.load() == {}


def test_quantities_do_not_assume_absent_is_zero(tmp_path):
    name1, name2 = (item.name for item in affinity_items()[3:5])
    stock, missing = AffinityItemLinkStore.quantities_for_links(
        {name1: 202, name2: 228}, {"202": {"item_id": 202, "quantity": 1000000}}
    )
    assert stock == {name1: 99999}
    assert missing == [name2]


def test_stored_data_ignores_broken_entries(tmp_path):
    name1, name2 = (item.name for item in affinity_items()[3:5])
    store = AffinityItemLinkStore(tmp_path)
    store.path.write_text(json.dumps({"schema": 1, "links": {name1: 202, name2: 202, "fake": 30}}), encoding="utf-8")
    assert store.load() == {name1: 202}
    assert AffinityItemLinkStore.quantities_for_links({name1: 202}, {"202": {"item_id": 999, "quantity": 3}}) == ({}, [name1])
