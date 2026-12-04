"""File-only GUI controller and CLI input parity, without native Qt."""
import json
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.acid_dummy_workbench import (
    StatisticalWorkbench, parse_statistical_input, read_limited, MAX_INPUT_BYTES,
)
from gfl2tool.services.doll_combat.acid_dummy_statistics import prepare_acid_statistical_plan
from test_combat_acid_dummy_statistics import OPTS, csv_rows
from test_combat_acid_dummy_experiments import experiment_inputs


def inputs():
    cases, variants = experiment_inputs()
    return json.dumps(dict(experiments=cases, variants=variants, statistics=OPTS)).encode()


@pytest.fixture(scope='module')
def raw():
    return inputs()


def recorded(raw):
    session = StatisticalWorkbench(raw)
    session.verify_record(json.dumps(session.plan).encode())
    return session


def test_saved_plan_and_cli_parity(raw):
    session = StatisticalWorkbench(raw)
    assert session.plan == prepare_acid_statistical_plan(**parse_statistical_input(raw))
    assert not session.recorded
    with pytest.raises(ValueError, match='계획 기록'):
        session.attach('high', csv_rows([438]))
    session.verify_record(json.dumps(session.plan).encode())
    assert session.recorded
    session.attach('high', csv_rows([438]))
    result = session.compare()
    assert result['complete'] and len(result['statistically_rejected_candidate_ids']) == 18
    assert not result['rule_identified']


def test_blank_template_not_accepted(raw):
    session = recorded(raw)
    template = session.template('high')
    assert template.decode('utf-8-sig').splitlines() == [session.plan['experiments'][0]['csv_header'], '1,,,1,,']
    with pytest.raises(ValueError):
        session.attach('high', template)
    assert session.attached_labels == ()


def test_replace_remove_and_invalid_attachment(raw):
    session = recorded(raw)
    session.attach('high', csv_rows([438]))
    first = session.compare()
    with pytest.raises(ValueError):
        session.attach('high', csv_rows([438, 440]))
    assert session.result == first
    session.attach('high', csv_rows([440]))
    assert session.result is None
    second = session.compare()
    assert second['statistically_rejected_candidate_ids'] != first['statistically_rejected_candidate_ids']
    session.remove('high')
    assert session.result is None and not session.attached_labels
    with pytest.raises(ValueError):
        session.compare()


def test_saved_record_mismatch(raw):
    session = StatisticalWorkbench(raw)
    report = dict(session.plan, plan_token='other')
    with pytest.raises(ValueError, match='불일치'):
        session.verify_record(json.dumps(report).encode())
    assert not session.recorded
    with pytest.raises(ValueError, match='계획에 없는'):
        session.template('absent')


def test_input_snapshot_not_changed_by_source_file(raw, tmp_path):
    path = tmp_path/'input.json'
    path.write_bytes(raw)
    session = recorded(read_limited(path, MAX_INPUT_BYTES))
    path.write_bytes(b'{}')
    session.attach('high', csv_rows([438]))
    assert session.compare()['complete']


@pytest.mark.parametrize('bad', [b'{}', b'[]', b'{', b' '* (MAX_INPUT_BYTES+1)])
def test_invalid_input(bad):
    with pytest.raises(ValueError):
        parse_statistical_input(bad)


def test_parser_decimal_id_and_token(raw):
    data = json.loads(raw)
    data['statistics']['error_probability'] = 0.05
    parsed = parse_statistical_input(json.dumps(data).encode())
    assert parsed['statistics']['error_probability'] == Decimal('0.05')
    assert all(isinstance(k, int) for k in parsed['experiments'][0]['scenario']['states'])
    data['plan_token'] = 'token'
    assert parse_statistical_input(json.dumps(data).encode(), comparing=True)['plan_token'] == 'token'
    with pytest.raises(ValueError):
        parse_statistical_input(json.dumps(data).encode())
    data['experiments'][0]['scenario']['states']['01'] = {}
    with pytest.raises(ValueError, match='ID 맵'):
        parse_statistical_input(json.dumps(data).encode(), comparing=True)


def test_file_bound(tmp_path):
    path = tmp_path/'x'
    path.write_bytes(b'123')
    assert read_limited(path, 3) == b'123'
    with pytest.raises(ValueError):
        read_limited(path, 2)
