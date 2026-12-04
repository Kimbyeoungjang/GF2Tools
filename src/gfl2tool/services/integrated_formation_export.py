"""Human-readable, read-only exports of *already audited* formation previews.

Exports are local files only. Saved reports hide physical UIDs by default.
Explicit unmasked exports and any shared report still require user review.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from ..atomic_io import atomic_text_writer

FIELDS = (
    '제대', '우선순위', '구분', '인형 ID', '인형 이름', '항목',
    '기존 UID', '추천 UID', '이전 평가', '이후 평가', '평가 차이', '설명', '주의',
)


def _validate(result: dict[str, Any]) -> None:
    if not isinstance(result, dict) or result.get('schema') != 1:
        raise ValueError('지원하지 않는 통합 추천 결과 형식입니다.')
    if not (isinstance(result.get('audit'), dict)
            and result['audit'].get('not_written_to_account') is True
            and result['audit'].get('distinct_within_each_category') is True
            and isinstance(result['audit'].get('ownership_replay'), dict)
            and type(result['audit']['ownership_replay'].get('keys_checked')) is int
            and type(result['audit']['ownership_replay'].get('part_slots_checked')) is int):
        raise ValueError('소유권 검사에 통과하지 않은 추천은 저장할 수 없습니다.')
    for field in ('order', 'names', 'keys', 'parts', 'remoldings', 'assumptions', 'warnings'):
        if field not in result:
            raise ValueError('통합 추천 결과에 필수 정보가 누락됐습니다.')


def _str(value: Any) -> str:
    return '' if value is None else str(value)


def _lines(result: dict[str, Any], *, hide_uids: bool = False) -> list[dict[str, str]]:
    names = result['names']
    ranks = {str(did): str(rank) for rank, did in enumerate(result['order'], 1)}
    rows: list[dict[str, str]] = []

    def masked(value: str) -> str:
        return '숨김' if hide_uids and value else value

    def append(section: str, did: Any, slot: str, old: str, new: str,
               before: Any = None, after: Any = None, gain: Any = None,
               note: str = '') -> None:
        rows.append(dict(zip(FIELDS, (
            _str(result.get('plan_name')), ranks.get(str(did), ''),
            section, _str(did), _str(names.get(str(did), did)), slot,
            masked(old), masked(new), _str(before), _str(after), _str(gain), note,
            '읽기 전용 가상 추천; 분류별 평가 단위 다름; 실제 전투 공식 미확정',
        ))))

    def labels(kind, uids):
        names_by_uid = result.get('display_names', {}).get(kind, {})
        return ' / '.join(names_by_uid.get(str(uid), '이름 미등록') for uid in uids)

    for key in result['keys'].get('rows', []):
        old = [_str(uid) for uid in key['old_uids']]
        new = [_str(uid) for uid in key['new_uids']]
        # Keys are unordered sets; do not fabricate old→new per-slot pairs.
        append('키', key['doll_id'], '장착 UID 집합', '; '.join(old), '; '.join(new),
               key.get('before'), key.get('after'), key.get('gain'),
               f'키 교체 {key.get("changes", 0)}개 (대응 슬롯 미확정) · {labels("keys", old)} → {labels("keys", new)}'
               + (' · 교환 키를 먼저 해제한 뒤 장착' if result['keys'].get('joint_exchange') else ''))
    for item in result['parts'].get('rows', []):
        for slot in item.get('rows', []):
            append('파츠', item['doll_id'], _str(slot['slot_name']),
                   _str(slot['old_uid']), _str(slot['new_uid']),
                   item.get('before'), item.get('after'), item.get('gain'),
                   ('모델/효과 동일' if slot.get('same_model_effect', False)
                    else '모델/효과 일치 미확인') +
                   f' · {labels("parts", [slot["old_uid"]])} → {labels("parts", [slot["new_uid"]])}'
                   + (' · 교환 파츠를 먼저 해제한 뒤 장착' if result['parts'].get('joint_exchange') else ''))
    for member in (result['remoldings'] or {}).get('members', {}).values():
        did = member['doll_id']
        for uid in member.get('remolding_uids') or []:
            append('리몰딩', did, '목표 추천 UID', '', _str(uid),
                   note='기존 장착품과 1:1 교체를 의미하지 않음 · ' + result.get('remolding_labels', {}).get(str(uid), '옵션 정보 없음'))
    return rows


def _csv_text(value: Any, *, is_uid: bool = False) -> str:
    """Prevent spreadsheet formula execution and numeric UID precision loss.

    A single leading apostrophe instructs common spreadsheet apps to treat
    account UIDs as literal text. The *unmodified* UID is in Markdown reports.
    """
    raw = _str(value).replace('\x00', '')
    if is_uid and raw and raw != '숨김':
        return "'" + raw
    if raw.lstrip().startswith(('=', '+', '-', '@')) or raw[:1] in ('\t', '\r', '\n'):
        return "'" + raw
    return raw


def format_csv(result: dict[str, Any], *, hide_uids: bool = False) -> str:
    """CSV is UTF-8 with BOM for Korean Excel imports; no side effects."""
    _validate(result)
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\r\n')
    writer.writerow(FIELDS)
    for row in _lines(result, hide_uids=hide_uids):
        writer.writerow([_csv_text(row[field], is_uid=(field in ('기존 UID', '추천 UID')))
                         for field in FIELDS])
    return '\ufeff' + stream.getvalue()


def _markdown_cell(value: Any) -> str:
    return (_str(value).replace('\\', '\\\\').replace('|', '\\|')
            .replace('<', '&lt;').replace('>', '&gt;')
            .replace('\r', ' ').replace('\n', ' ').replace('\x00', ''))


def format_markdown(result: dict[str, Any], *, hide_uids: bool = False) -> str:
    """Export traceable recommendations without claiming a single score."""
    _validate(result)
    names = result['names']
    out = [f'# {_markdown_cell(result.get("plan_name", "제대"))} — 통합 추천', '',
           '**읽기 전용:** 게임 장착/계정 DB에 변경 사항을 저장하지 않습니다.',
           ('**주의:** UID는 숨겼지만 제대 이름 등 계정 정보가 남아 있을 수 있습니다.'
            if hide_uids else
            '**주의:** 인형 이름과 물리 UID가 포함된 개인 계정 자료입니다. 외부 공유 전 검토하세요.'), '',
           '우선순위: ' + ' → '.join(_markdown_cell(names.get(str(did), did))
                                    for did in result['order']), '',
           '## 추천 상세', '',
           '| 구분 | 인형 | 항목 | 기존 UID | 추천 UID | 이전 평가 | 이후 평가 | 차이 | 설명 |',
           '| --- | --- | --- | --- | --- | ---: | ---: | ---: | --- |']
    lines = _lines(result, hide_uids=hide_uids)
    for row in lines:
        out.append('| ' + ' | '.join(_markdown_cell(row[field]) for field in (
            '구분', '인형 이름', '항목', '기존 UID', '추천 UID',
            '이전 평가', '이후 평가', '평가 차이', '설명')) + ' |')
    if not lines:
        out.append('| - | - | 추천 결과 없음 | - | - | - | - | - | - |')
    out += ['', '## 계산 조건', '']
    for key, label in (
        ('assume_key_to_part', '추천 키 능력치 파츠 평가 연동 (잠정)'),
        ('assume_calibration', '파츠 교정량 추정 공식 사용 (잠정)'),
        ('include_remoldings', '리몰딩 추천 포함'),
    ):
        out.append(f'- {label}: {"예" if result["assumptions"].get(key) else "아니요"}')
    if result['assumptions'].get('calculated_key_to_part_count'):
        out.append(f'- 전체 능력치 기반 추천 키 연동: {result["assumptions"]["calculated_key_to_part_count"]}명')
    out += ['', '## 검증 및 제한', '']
    audit = result['audit']
    out.append(f'- 제대 내 물리 UID: 키 {audit.get("key_uids", 0)}개 / 파츠 {audit.get("part_uids", 0)}개 / 리몰딩 {audit.get("remolding_uids", 0)}개')
    replay = audit.get('ownership_replay', {})
    out.append(f'- 계정 소유권 재생: 키 {replay.get("keys_checked", 0)}명, 파츠 슬롯 {replay.get("part_slots_checked", 0)}개')
    out.extend('- ' + _markdown_cell(warning) for warning in result['warnings'])
    return '\n'.join(out) + '\n'


def save_formation_preview(path: str | Path, result: dict[str, Any], *, output_format: str,
                           hide_uids: bool = True) -> Path:
    """Save to an explicit local path using same-directory atomic replacement."""
    if output_format not in ('csv', 'md'):
        raise ValueError('지원하지 않는 내보내기 형식입니다.')
    content = (format_csv(result, hide_uids=hide_uids) if output_format == 'csv'
               else format_markdown(result, hide_uids=hide_uids))
    target = Path(path)
    if not target.name or target.suffix.lower() != f'.{output_format}':
        raise ValueError(f'저장 파일은 .{output_format} 확장자를 사용해야 합니다.')
    with atomic_text_writer(target, encoding='utf-8', newline='') as fp:
        fp.write(content)
    return target
