"""Failure injection for mixed SQLite + JSON user bundle imports."""
from __future__ import annotations

import json

import pytest

from gfl2tool.models import Doll
from gfl2tool.repository import Repository
from gfl2tool.services import data_exchange


def test_later_json_write_error_restores_database_and_earlier_sidecars(tmp_path, monkeypatch):
    with Repository(tmp_path / 'source' / 'gfl2.db') as source:
        source.replace_dolls([Doll(1008, '네메시스', 60, 6)])
        root = source.path.parent / 'tactics'
        root.mkdir(parents=True)
        (root / 'library.json').write_text('{"tactics":["new"]}', encoding='utf8')
        (root / 'overlay_state.json').write_text('{"overlay":"new"}', encoding='utf8')
        archive = tmp_path / 'user.zip'
        data_exchange.export_user_data_bundle(source, archive, keys=['dolls', 'tactics'])

    with Repository(tmp_path / 'dest' / 'gfl2.db') as dest:
        dest.replace_dolls([Doll(1001, '캐롤릭', 20, 0)])
        root = dest.path.parent / 'tactics'
        root.mkdir(parents=True)
        (root / 'library.json').write_text('{"tactics":["old"]}', encoding='utf8')
        (root / 'overlay_state.json').write_text('{"overlay":"old"}', encoding='utf8')
        previous = [(root / name).read_bytes() for name in ('library.json', 'overlay_state.json')]
        original = data_exchange.atomic_write_json
        def fail_last_file(path, *args, **kwargs):
            if str(path).endswith('overlay_state.json'):
                raise OSError('simulated write failure')
            return original(path, *args, **kwargs)
        monkeypatch.setattr(data_exchange, 'atomic_write_json', fail_last_file)
        with pytest.raises(OSError, match='simulated'):
            data_exchange.import_user_data_bundle(dest, archive, keys=['dolls', 'tactics'])
        assert [r['doll_id'] for r in dest.rows('dolls')] == [1001]
        assert [(root / name).read_bytes() for name in ('library.json', 'overlay_state.json')] == previous


def test_import_with_new_sidecar_rolls_back_created_file(tmp_path, monkeypatch):
    with Repository(tmp_path / 'source' / 'gfl2.db') as source:
        directory = source.path.parent / 'tactics'
        directory.mkdir(parents=True)
        (directory / 'library.json').write_text('{"tactics":[]}', encoding='utf8')
        (directory / 'overlay_state.json').write_text('{"overlay":"new"}', encoding='utf8')
        bundle = tmp_path / 'user.zip'
        data_exchange.export_user_data_bundle(source, bundle, keys=['tactics'])
    with Repository(tmp_path / 'dest' / 'gfl2.db') as dest:
        original = data_exchange.atomic_write_json
        def fail_last_file(path, *args, **kwargs):
            if str(path).endswith('overlay_state.json'):
                raise OSError('simulated late failure')
            return original(path, *args, **kwargs)
        monkeypatch.setattr(data_exchange, 'atomic_write_json', fail_last_file)
        with pytest.raises(OSError, match='simulated'):
            data_exchange.import_user_data_bundle(dest, bundle, keys=['tactics'])
        assert not (dest.path.parent / 'tactics/library.json').exists()
        assert not (dest.path.parent / 'tactics/overlay_state.json').exists()
