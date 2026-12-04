"""RC570: regressions for live Windows feedback, no account data in fixtures."""
import base64
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from gfl2tool.services.remote_catalog import _verified_json_bytes
from gfl2tool.services.integrated_formation_revision import _stable_file_digest
from gfl2tool.services.calculator_account_state import affinity_state, food_state, ingredient_stock, possible_cook_count
from gfl2tool.affinity import level_requirements
from gfl2tool.services.optimizer import EquipmentOptimizer
from gfl2tool.models import Remolding, RemoldingSlot
from gfl2tool.repository import Repository


def test_actual_api_newline_regression():
    # Public API file at the reported revision, not private account material.
    data = base64.b64decode('eyJzY2hlbWFfdmVyc2lvbiI6MSwic291cmNlX3RhYmxlX3ZlcnNpb24iOiIxMjE2NDUzIiwiY291bnQiOjYsInNvdXJjZV90YWJsZSI6Ik1vZFBvbGFyaXR5UGxhbkRhdGEuYnl0ZXMiLCJjbGFzc2lmaWNhdGlvbiI6InVudmVyaWZpZWQiLCJpdGVtcyI6W3siaWQiOjEsImdyb3VwIjoxLCJzbG90IjoxfSx7ImlkIjoyLCJncm91cCI6MSwic2xvdCI6Mn0seyJpZCI6MywiZ3JvdXAiOjEsInNsb3QiOjN9LHsiaWQiOjQsImdyb3VwIjoxLCJzbG90Ijo0fSx7ImlkIjo1LCJncm91cCI6MSwic2xvdCI6NX0seyJpZCI6NiwiZ3JvdXAiOjIsInNsb3QiOjJ9XX0K')
    metadata = {'bytes': 316, 'sha256': '6f0863168d95a9ad1849330b6a13075035dbaf9a66bd4bc2e3679559d8a22010'}
    recovered = _verified_json_bytes(data, metadata, 'polarity')
    assert len(data) == 315 and recovered == data.replace(b'\n', b'\r\n')
    assert hashlib.sha256(recovered).hexdigest() == metadata['sha256']
    with pytest.raises(ValueError, match='SHA-256'):
        _verified_json_bytes(data.replace(b'"id":1', b'"id":9'), metadata, 'polarity')
    with pytest.raises(ValueError):
        _verified_json_bytes(data, {**metadata, 'bytes': 317}, 'polarity')


def test_windows_path_and_handle_stat_identity_can_differ(tmp_path, monkeypatch):
    path = tmp_path / 'source.json'
    path.write_bytes(b'{"value":1}')
    original = os.fstat

    def windows_handle(fd):
        st = original(fd)
        return SimpleNamespace(st_dev=st.st_dev + 10, st_ino=0, st_size=st.st_size,
                               st_mtime_ns=st.st_mtime_ns, st_ctime_ns=st.st_ctime_ns + 1)

    monkeypatch.setattr(os, 'fstat', windows_handle)
    assert _stable_file_digest(path) == 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()


def test_read_twice_detects_same_metadata_content_change(tmp_path, monkeypatch):
    path = tmp_path / 'source.json'
    path.write_bytes(b'aaaa')
    original = Path.open
    calls = 0

    def change_on_second_open(self, *args, **kwargs):
        nonlocal calls
        if self == path and args == ('rb',):
            calls += 1
            if calls == 2:
                with original(self, 'wb') as stream:
                    stream.write(b'bbbb')
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', change_on_second_open)
    with pytest.raises(RuntimeError):
        _stable_file_digest(path)


def _session(level=5, progress=12, flag=False, xp=29):
    minimum = sum(level_requirements()[i] for i in range(1, level))
    return {'rows': {'doll_progress.csv': [{'doll_id':'1', 'affinity_level':str(level),
                'affinity_cumulative_xp':str(minimum+progress), 'affinity_reference_status':'threshold_consistent'}],
                'items.csv': [{'item_id':'1731001','quantity':'7'}, {'item_id':'1690104','quantity':'999'},
                              {'item_id':'1731010','quantity':'4'}]},
            'calculator_states':{1:{'oath_candidate':flag}},
            'panel':{'private_results':{1:{'affinity_gate_candidate':{'vowed_candidate':flag},
                'food_state_candidate':{'status':'observed', 'attack_xp':xp,'defense_xp':0,'hp_xp':0,'element_xp':5},
                'element_food_candidate':{'group_candidate':3}}}}}


def test_affinity_current_state_and_oath_from_validated_projection():
    s = _session()
    assert affinity_state(s, 1) == {'level':5, 'progress':12, 'xp':sum(level_requirements()[i] for i in range(1,5))+12, 'oath':False}
    assert affinity_state(_session(flag=True), 1)['oath'] is True
    assert affinity_state(_session(level=6, flag=True), 1)['oath'] is True
    s['panel']['private_results'][1]['affinity_gate_candidate']['status']='conflict'
    assert affinity_state(s,1)['oath'] is None
    s['rows']['doll_progress.csv'][0]['affinity_reference_status']='xp_absent'
    assert affinity_state(s,1) is None
    assert affinity_state(None,1) is None


@pytest.mark.parametrize('xp,expected', [(0,(0,0)),(4,(0,4)),(10,(1,0)),(24,(1,14)),(25,(2,0)),(49,(2,24)),(50,(3,0))])
def test_food_levels(xp, expected):
    state = food_state(_session(xp=xp), 1, '공격력')
    assert (state['level'],state['progress']) == expected


def test_food_element_and_missing_evidence():
    s = _session()
    assert food_state(s,1,'빙결 보너스')['xp'] == 5
    assert food_state(s,1,'모든 위상 속성 보너스') is None
    assert food_state(s,1,'연소 보너스') is None
    s['panel']['private_results'][1]['food_state_candidate']['unmapped_nonzero'] = True
    assert food_state(s,1,'공격력') is None
    s['panel']['private_results'][1]['food_state_candidate']={'status':'field_absent','initial_zero_corroborated':True}
    assert food_state(s,1,'공격력')['xp'] == 0


def test_cooking_stock_uses_exact_ids_and_duplicate_ingredients():
    stock = ingredient_stock(_session())
    assert stock['토마토'] == 4
    assert stock['합성 어육'] == 7
    assert stock['양파'] is None
    assert possible_cook_count(['합성 어육','합성 어육','토마토'], stock) == 3
    assert possible_cook_count(['양파'], stock) is None


def test_explicit_remolding_exhaustive_search_and_count(tmp_path):
    with Repository(tmp_path/'account.db') as repo:
        pieces = [Remolding(f'{f}{i}', rid, '', [RemoldingSlot('x', key, option_key=key, factor_type=f)])
                  for f,rid,key in [('sentinel',985401,'sentinel_1'),('vanguard',985201,'vanguard_1')]
                  for i in range(6)]
        repo.replace_remoldings(pieces)
        optimizer = EquipmentOptimizer(repo)
        keys = ['nemesis','daiyan']
        assert optimizer.estimate_remolding_allocations(keys) == 225
        assert optimizer.estimate_remolding_allocations(keys, cap=100) == 101
        from gfl2tool.qtui.jobs.remolding_optimizer import estimate_owned_remolding_allocations
        from gfl2tool.qtui.jobs.revision import result_is_current
        token = repo.state_token()
        request, before, after, count = estimate_owned_remolding_allocations(str(repo.path), keys, token)
        assert count == 225 and result_is_current(request, before, after, repo.state_token())
        with pytest.raises(ValueError, match='한도'):
            optimizer.allocate_remoldings(keys, exhaustive_limit=224)
        result = optimizer.allocate_remoldings(keys, exhaustive_limit=225)
        assert result['solver']['backend'] == 'exhaustive'
        assert result['missing_slots'] == 0
        assert len({piece['uid'] for row in result['rows'] for piece in row['pieces']}) == 12
