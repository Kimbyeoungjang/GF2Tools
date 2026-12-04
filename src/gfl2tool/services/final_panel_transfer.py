"""Read-only manual transfer guide for a capture-bound final-panel result.

A weapon cycle is a checkpoint, not a promise that the game supports an
atomic swap or an unequipped weapon. Parts physically live on weapons.
"""
from .integrated_loadouts import _ProtectedPool
from .panel_expansion import allowed_weapon


def build_transfer_guide(engine, baseline, result):
    if result.get('binding') != engine._binding() or result.get('confirmed') is not False:
        raise ValueError('최적화 결과의 원본 확인 필요')
    before = engine.validate(baseline)
    after = engine.validate(result['loadouts'])
    if before != engine.current():
        raise ValueError('현재 장비와 원본 불일치')
    positions = list(before)
    changed_weapons = [p for p in positions if before[p]['weapon'] != after[p]['weapon']]
    owners = {row['weapon']:p for p,row in before.items() if row['weapon']}
    old_parts = {u for row in before.values() for u in row['parts'].values() if u}
    pool = _ProtectedPool(engine, before)
    steps = []

    def step(action, p, kind, slot, uid, weapon=None):
        steps.append(dict(action=action, position=p, kind=kind, slot=slot, uid=uid, weapon=weapon))

    for p in positions:
        a,b = before[p],after[p]
        if (p in result.get('skipped', {}) or p in result.get('locked_members', ())) and a != b:
            raise ValueError('보호 인형 장비 변경')
        if p in changed_weapons:
            if not a['weapon'] or not b['weapon'] or None in a['parts'].values():
                raise ValueError('무기 또는 부착물 원본 미확인')
            uid, did = a['weapon'], str(engine.members[p])
            weapon = engine.weapons[uid]
            linked = {u for u, row in engine.parts.items() if str(row.get('weapon_uid')) == uid}
            refs = [str(row['attachment_uid']) for row in engine.weapon_slots.get(uid, [])
                    if row.get('attachment_uid') not in ('', '0', 0, None)]
            if (weapon.get('owner_reference_status') != 'verified'
                    or str(weapon.get('equipped_doll_id')) != did
                    or {str(d) for d, row in engine.dolls.items() if str(row.get('weapon_uid')) == uid} != {did}
                    or linked != {u for u in a['parts'].values() if u}
                    or set(refs) != linked or len(refs) != len(linked)):
                raise ValueError('무기 또는 부착물 소유권 불일치')
            if b['weapon'] not in owners and not allowed_weapon(engine,a['weapon'],b['weapon'],static_only=True):
                raise ValueError('외부 또는 미확인 무기')
        for i,(old,new) in enumerate(zip(a['keys'],b['keys'])):
            if old == new or (not old and not new):
                continue
            if not old and (not result.get('fill_empty_keys') or i not in engine.observed_empty_key_slots(engine.members[p])):
                raise ValueError('빈 공용키 슬롯 확인 필요')
            if new and (new not in pool.choices(engine.members[p],'keys') or 911000 <= int(engine.keys[new]['key_id']) <= 911999):
                raise ValueError('공용키 소유권 또는 유형 오류')
            if old:
                step('remove',p,'keys',i,old)
        for slot,old in a['parts'].items():
            new = b['parts'][slot]
            if old == new and p not in changed_weapons:
                continue
            if old is None or new is None:
                raise ValueError('부착물 슬롯 원본 미확인')
            if new and new not in old_parts and engine.parts[new].get('weapon_uid') not in ('0',0):
                raise ValueError('외부 또는 미확인 부착물')
            if old:
                step('remove',p,'parts',slot,old,a['weapon'])
    # Remove changing parts before weapon changes (even if the part remains
    # with its doll). All other parts stay on their current physical weapon.
    pending = set(changed_weapons)
    while pending:
        free = next((p for p in positions if p in pending and after[p]['weapon'] not in owners),None)
        if free is not None:
            old,new = before[free]['weapon'],after[free]['weapon']
            step('replace',free,'weapon',None,new,old)
            owners.pop(old)
            owners[new] = free
            pending.remove(free)
            continue
        # With distinct desired UIDs, the remaining dependency graph is a
        # disjoint union of cycles, not a sequence of individually free moves.
        start = next(p for p in positions if p in pending)
        cycle = [start]
        cursor = owners.get(after[start]['weapon'])
        while cursor != start:
            if cursor not in pending or cursor in cycle:
                raise ValueError('무기 교환 경로 불일치')
            cycle.append(cursor)
            cursor = owners.get(after[cursor]['weapon'])
        steps.append({'action':'weapon_cycle','moves':[
            {'position':p,'old':before[p]['weapon'],'uid':after[p]['weapon']} for p in cycle]})
        for p in cycle:
            owners[after[p]['weapon']] = p
            pending.remove(p)
    for p in positions:
        a,b = before[p],after[p]
        for slot,new in b['parts'].items():
            if new and (a['parts'][slot] != new or p in changed_weapons):
                step('attach',p,'parts',slot,new,b['weapon'])
        for i,(old,new) in enumerate(zip(a['keys'],b['keys'])):
            if new and old != new:
                step('attach',p,'keys',i,new)
    return {'steps':steps,'weapon_cycles':sum(s['action']=='weapon_cycle' for s in steps),
            'reattached_parts':sum(bool(u) and u==after[p]['parts'][slot]
                for p in changed_weapons for slot,u in before[p]['parts'].items()),
            'manual_only':True}


def format_transfer_guide(engine, guide, names, label):
    """label(position, kind, slot, uid) is supplied by the existing UI."""
    lines = ['장착 변경 가이드 (수동 확인용)',
             '현재 CSV 장착 상태를 기준으로 합니다. 게임에서 상태가 바뀌었다면 재계산하세요.',
             '무기 교환은 게임에서 가능한 방법을 확인하세요. 자동 적용하지 않습니다.']
    if not guide['steps']:
        return '\n'.join(lines+['변경할 장비 없음'])
    for i,s in enumerate(guide['steps'],1):
        action = s['action']
        if action == 'weapon_cycle':
            lines.append(f'{i}. 무기 순환 교환 (수동 확인 필요)')
            for m in s['moves']:
                p = m['position']
                lines.append(f'    {names[p]}: {label(p,"weapon",None,m["old"])} → {label(p,"weapon",None,m["uid"])}')
            lines.append('    게임의 교환 기능 또는 호환 임시 무기 필요 여부를 확인하고, 위 목표가 모두 맞을 때 다음 단계로 진행하세요.')
            continue
        p,k,slot,uid = (s[x] for x in ('position','kind','slot','uid'))
        title = '무기' if k=='weapon' else f'공용키 {slot+1}' if k=='keys' else engine.slots(engine.members[p])[slot]
        item = label(p,k,slot,uid)
        verb = {'remove':'해제','attach':'장착','replace':'교체'}[action]
        if action == 'replace':
            item = label(p,k,slot,s['weapon'])+' → '+item
        elif k == 'parts':
            item += ' (무기: '+label(p,'weapon',None,s['weapon'])+')'
        lines.append(f'{i}. {names[p]} · {title} · {verb}: {item}')
    lines.append('마지막으로 모든 장착품과 세트 충족 여부를 게임에서 확인하세요.')
    return '\n'.join(lines)
