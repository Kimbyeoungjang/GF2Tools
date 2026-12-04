"""Display-only recommendation snapshots; do not modify equipment scores."""
from __future__ import annotations

import json
from .. import reference
from .formation_loadouts import FIELD_LABELS
from .remolding_recommendation import RemoldingRecommendationService


def equipment_label(engine, kind, uid, hypotheses=False):
    label = engine.label(kind, uid)
    if not uid:
        return label
    name, _, _ = label.rpartition(' · #')
    name = name or label
    if name.isdecimal():
        name = '이름 미등록'
    values = (engine.part_contributions if kind == 'parts' else engine.key_contributions)(uid, hypotheses=hypotheses)
    stats = []
    for field, title in FIELD_LABELS.items():
        value = values.get(field)
        if value is not None and value != 0:
            stats.append(f'{title} {float(value):+,.3f}'.rstrip('0').rstrip('.') + ('%' if field in (29, 32, 30, 9, 10) else ''))
    if any(values.get(field) is None for field in FIELD_LABELS):
        stats.append('일부 수치 없음' if stats else '수치 없음')
    if not stats:
        stats.append('평가 능력치 없음')
    return name + ' · ' + ', '.join(stats) + f' · #{uid}'


def remolding_labels(rows, selected):
    selected = set(map(str, selected))
    labels = {}
    codes, options = reference.remolding_code_index(), reference.remolding_options()
    for row in rows:
        uid = str(row['uid'])
        if uid not in selected:
            continue
        try:
            slots = json.loads(row.get('slots_json') or '[]')
        except (TypeError, ValueError):
            slots = []
        names = []
        for slot in slots if isinstance(slots, list) else []:
            if not isinstance(slot, dict):
                continue
            meta = codes.get(str(slot.get('code') or '').lower(), {})
            name = (options.get(str(slot.get('option_key') or ''), {}).get('nameKR') or meta.get('name'))
            level = RemoldingRecommendationService.slot_level_contribution(slot)
            names.append(f'{name} {level}' if name and level else name or '옵션 정보 없음')
        labels[uid] = ' / '.join(names) or '옵션 정보 없음'
    return labels


def shown_remoldings(result, uids, hide_uids):
    labels = result.get('remolding_labels', {})
    return [labels.get(str(uid), '옵션 정보 없음') + ('' if hide_uids else f' · #{uid}') for uid in uids]


def equipment_choices(engine, kind, uids, *, developer=False):
    """UI labels with stable physical identity in item data, not visible text."""
    from collections import Counter
    rows = []
    for uid in uids:
        label = engine.label(kind, uid) if kind == 'weapon' else equipment_label(engine, kind, uid)
        if not developer:
            label = label.rsplit(' · #', 1)[0]
            name, sep, suffix = label.partition(' · ')
            if name.isdecimal():
                label = '이름 없음' + sep + suffix
        rows.append((label, uid))
    rows.sort(key=lambda row: (row[0], str(row[1])))
    counts = Counter(label for label, _ in rows)
    seen = Counter()
    result = []
    for label, uid in rows:
        seen[label] += 1
        if counts[label] > 1 and not developer:
            label = f'{label} · 동일 {seen[label]}/{counts[label]}'
        result.append((label, uid))
    return result


def draft_conflict_labels(engine, rows):
    """Describe editable slot conflicts without exposing physical identifiers."""
    claims = {}
    issues = []
    for pos, did in engine.members.items():
        row = rows.get(pos)
        if not isinstance(row, dict):
            continue
        parts = row.get('parts', {})
        slots = engine.slots(did)
        if not row.get('weapon') and any(parts.values()):
            issues.append(f'{pos}번 인형: 무기 없이 부착물 장착')
        entries = [('weapon', row.get('weapon'), '무기')]
        entries.extend(('parts', uid, slots.get(slot, '부착물')) for slot, uid in parts.items())
        entries.extend(('keys', uid, f'공용키 {i}') for i, uid in enumerate(row.get('keys', ()), 1))
        for kind, uid, label in entries:
            if isinstance(uid, str) and uid:
                claims.setdefault((kind, uid), []).append(f'{pos}번 인형 {label}')
    for labels in claims.values():
        if len(labels) > 1:
            issues.append('중복 장착: ' + ' ↔ '.join(labels))
    return issues


def equipment_search_indices(labels, query):
    """Return original combo indices; never infer identity from display text."""
    terms = str(query).casefold().split()
    return [i for i, label in enumerate(labels) if all(t in label.casefold() for t in terms)]
