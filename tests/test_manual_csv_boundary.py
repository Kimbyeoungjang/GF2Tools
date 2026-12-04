"""The manual panel/hit scripts must share strict CSV parsing rules."""
from __future__ import annotations

import pytest

from gfl2tool.services.manual_observation_csv import read_manual_observation_csv

FIELDS = {'a', 'b'}


def test_utf8_bom_and_quoted_newline(tmp_path):
    source = tmp_path / 'observations.csv'
    source.write_text('a,b\n"한글\n기록",2\n', encoding='utf-8-sig')
    assert read_manual_observation_csv(source, FIELDS) == [{'a': '한글\n기록', 'b': '2'}]


@pytest.mark.parametrize('text', [
    'a,a\n1,2\n', 'a,b,private_uid\n1,2,3\n',
    'a,b\n1,2,3\n', 'a,b\n"unclosed,2\n',
    '\na,b\n', 'a,b\n1,2\x00\n',
])
def test_rejects_ambiguous_or_malformed_csv(tmp_path, text):
    source = tmp_path / 'bad.csv'
    source.write_text(text, encoding='utf8')
    with pytest.raises(ValueError):
        read_manual_observation_csv(source, FIELDS)


def test_oversized_file_is_rejected_before_csv_parse(tmp_path):
    source = tmp_path / 'large.csv'
    source.write_bytes(b'\x20' * (128 * 1024 + 1))
    with pytest.raises(ValueError, match='크기'):
        read_manual_observation_csv(source, FIELDS)


def test_fewer_values_remain_empty_and_model_must_validate(tmp_path):
    source = tmp_path / 'partial.csv'
    source.write_text('a,b\n1\n', encoding='utf8')
    assert read_manual_observation_csv(source, FIELDS) == [{'a': '1', 'b': None}]
