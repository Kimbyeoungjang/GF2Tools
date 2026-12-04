"""Explicit file-only statistical workbench shared by the GUI and CLI."""
import json
from decimal import Decimal
from pathlib import Path

from .acid_dummy_statistics import prepare_acid_statistical_plan, compare_acid_statistical_runs, _samples
from .dummy_observation_csv import HEADER

MAX_INPUT_BYTES = 256 * 1024
MAX_REPORT_BYTES = 16 * 1024 * 1024


def read_limited(path, limit):
    with Path(path).open('rb') as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('파일 크기 제한 초과')
    return raw


def parse_statistical_input(raw, *, comparing=False):
    if not isinstance(raw, bytes) or len(raw) > MAX_INPUT_BYTES:
        raise ValueError('실측 시나리오 JSON 256 KiB 이하 필요')
    data = json.loads(raw, parse_float=Decimal)
    required = {'experiments', 'variants', 'statistics'} | ({'plan_token'} if comparing else set())
    if not isinstance(data, dict) or set(data) != required:
        raise ValueError('산성 실측 입력 항목 오류')
    if not isinstance(data['experiments'], list) or not 1 <= len(data['experiments']) <= 6:
        raise ValueError('실험 조건 1~6개 필요')
    for e in data['experiments']:
        scenario = e['scenario']
        for field in ('states', 'timelines', 'future_actions'):
            mapping = scenario[field]
            if not isinstance(mapping, dict) or any(not k.isascii() or not k.isdecimal() or len(k)>7 or str(int(k))!=k or not 1<=int(k)<=1000000 for k in mapping):
                raise ValueError('실측 ID 맵 오류')
            scenario[field] = {int(k): v for k, v in mapping.items()}
    return data


class StatisticalWorkbench:
    """One in-memory input snapshot, one plan, and explicitly selected CSVs."""
    def __init__(self, raw):
        self._raw = raw
        self.plan = prepare_acid_statistical_plan(**parse_statistical_input(raw))
        self._observations = {}
        self.recorded = False
        self.result = None

    def experiment(self, label):
        for e in self.plan['experiments']:
            if e['label'] == label:
                return e
        raise ValueError('계획에 없는 실험')

    def verify_record(self, raw):
        if not isinstance(raw, bytes) or len(raw) > MAX_REPORT_BYTES:
            raise ValueError('계획 기록 파일 크기 제한 초과')
        if json.dumps(json.loads(raw), sort_keys=True) != json.dumps(self.plan, sort_keys=True):
            raise ValueError('저장 계획과 현재 계산 계획 불일치')
        self.recorded = True

    def template(self, label):
        e = self.experiment(label)
        # Empty confirmation fields deliberately fail validation until manually filled.
        return (','.join(HEADER)+'\n'+''.join(f"{i},,,{e['protocol']['turns']},,\n" for i in range(1, e['fixed_runs']+1))).encode('utf-8-sig')

    def attach(self, label, raw):
        if not self.recorded:
            raise ValueError('먼저 계획 기록 저장 또는 확인 필요')
        e = self.experiment(label)
        _samples(raw, e['fixed_runs'], e['protocol']['turns'])
        self._observations[label] = raw
        self.result = None

    def remove(self, label):
        self._observations.pop(label, None)
        self.result = None

    @property
    def attached_labels(self):
        return tuple(sorted(self._observations))

    def compare(self):
        if not self.recorded or not self._observations:
            raise ValueError('계획 기록과 실측 CSV 필요')
        self.result = None
        self.result = compare_acid_statistical_runs(**parse_statistical_input(self._raw),
            plan_token=self.plan['plan_token'], observations=dict(self._observations))
        return self.result
