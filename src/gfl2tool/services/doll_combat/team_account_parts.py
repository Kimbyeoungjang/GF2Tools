"""Offline joint weapon/attachment allocation using observed inventory only."""
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from gf2_account_import.panel_equipment import AFFIX_MAP
from gf2_account_import.reference_data import load_index, use_snapshot

from ..combat_effect_rules import required_effect_state_fields
from ..combat_scenarios import _panel
from ..loadout_reference import bundled_compatibility
from ..panel_calculation import AccountPanel
from ..part_exchange import part_vector
from .receipts import _int, _shape
from .team_account import _set_candidate, prepare_account_round_input
from .team_account_weapons import _account_weapon_pool, _rebase_panel
from .team_loadout_compare import compare_team_loadouts, MAX_VARIANTS


def _inventory(bundle, revision, doll_ids):
    weapons, private = _account_weapon_pool(bundle, revision=revision, doll_ids=doll_ids)
    if not weapons['baseline_ready']:
        raise ValueError('기준 무기 미확인')
    compatibility = bundled_compatibility()
    rows = bundle.rows
    parts = rows['attachments.csv']
    if len({r['uid'] for r in parts}) != len(parts):
        raise ValueError('중복 부착물 인스턴스')
    weapon_by_uid = {uid:choice for choice,uid in private.items()}
    affixes = defaultdict(list)
    for row in rows.get('attachment_affixes.csv', []):
        affixes[row['uid']].append(row)
    allowed_types = {compatibility['dolls'][str(d)] for d in doll_ids}
    slots = {d:sorted({v[1] for v in compatibility['types'].values() if v[0]==compatibility['dolls'][str(d)]}) for d in doll_ids}
    if any(len(v)!=4 for v in slots.values()):
        raise ValueError('부착물 호환 슬롯 참조 오류')
    choices, part_private, excluded = [], {}, defaultdict(int)
    for p in sorted(parts,key=lambda r:int(r['uid'])):
        ref = compatibility['parts'].get(str(p['part_id']))
        kind = compatibility['types'].get(str(ref[0])) if ref else None
        if not kind or kind[0] not in allowed_types:
            continue
        owner = p.get('weapon_uid')
        if owner not in weapon_by_uid and owner!='0':
            excluded['outside_or_unobserved_owner'] += 1
            continue
        options = affixes[p['uid']]
        vector = None if any(str(a.get('stat_code')) not in {str(c) for c in AFFIX_MAP} for a in options) else part_vector(dict(p,normalized_affixes=options))
        choice = len(choices)+1
        part_private[choice] = p
        choices.append(dict(choice_id=choice,part_model_id=int(p['part_id']),weapon_type=kind[0],slot_type=kind[1],
                            current_weapon_choice_id=weapon_by_uid.get(owner),panel_vector=None if vector is None else list(map(str,vector))))
    baseline = []
    for d in doll_ids:
        w = weapons['baseline'][d]
        occupied = {p['slot_type']:p['choice_id'] for p in choices if p['current_weapon_choice_id']==w}
        baseline.append(dict(doll_id=d,weapon_choice_id=w,parts=[dict(slot_type=s,choice_id=occupied.get(s,0)) for s in slots[d]]))
    public = dict(pool_token=sha256(('parts-v1:'+weapons['pool_token']).encode()).hexdigest(),doll_ids=list(doll_ids),
                  weapon_choices=weapons['choices'],part_choices=choices,baseline=baseline,excluded_counts=dict(excluded),
                  scope='Snapshot-local whole weapon and independent physical attachment choices. Explicit zero is empty; unobserved ownership excluded. No instance IDs. Lock state not interpreted.')
    return public, part_private, compatibility


def account_part_pool(bundle, *, revision, doll_ids):
    return _inventory(bundle,revision,doll_ids)[0]


def _assignment(public, compatibility, records):
    ids = public['doll_ids']
    weapons = {w['choice_id']:w for w in public['weapon_choices']}
    parts = {p['choice_id']:p for p in public['part_choices']}
    if not isinstance(records,list) or len(records)!=len(ids):
        raise ValueError('전체 편성의 무기 및 부착물 배분 필요')
    assigned, used_weapons, used_parts = {}, set(), set()
    for row in records:
        _shape(row,('doll_id','weapon_choice_id','parts'))
        d = _int(row['doll_id'],1,1000000,'인형')
        w = _int(row['weapon_choice_id'],1,len(weapons),'무기 선택')
        if d not in ids or d in assigned or w in used_weapons or d not in weapons[w]['compatible_doll_ids']:
            raise ValueError('인형·무기 중복 또는 호환성 오류')
        used_weapons.add(w)
        expected = {s['slot_type'] for s in next(r for r in public['baseline'] if r['doll_id']==d)['parts']}
        wt = compatibility['dolls'][str(d)]
        chosen = {}
        if not isinstance(row['parts'],list) or len(row['parts'])!=len(expected):
            raise ValueError('모든 물리 부착물 슬롯 명시 필요')
        for p in row['parts']:
            _shape(p,('slot_type','choice_id'))
            s = _int(p['slot_type'],1,100,'슬롯')
            c = _int(p['choice_id'],0,len(parts),'부착물 선택')
            if s not in expected or s in chosen or (c and (c in used_parts or (parts[c]['weapon_type'],parts[c]['slot_type'])!=(wt,s))):
                raise ValueError('부착물 중복 또는 슬롯 호환성 오류')
            chosen[s]=c
            if c:
                used_parts.add(c)
        assigned[d]=(w,tuple(sorted(chosen.items())))
    return assigned


def _project(public, private, compatibility, d, assignment):
    w, slots = assignment
    weapon = next(r for r in public['weapon_choices'] if r['choice_id']==w)
    parts = {r['choice_id']:r for r in public['part_choices']}
    # Private synthetic slot rows only: never mutate or pretend these are observed account rows.
    uid = 'hypothetical'
    projected = {'attachments.csv':[], 'weapon_slot_observations.csv':[]}
    vectors = []
    for i,(_,c) in enumerate(slots,1):
        projected['weapon_slot_observations.csv'].append(dict(weapon_uid=uid,wire_position=str(i),attachment_uid=str(c)))
        if c:
            projected['attachments.csv'].append(dict(private[c],uid=str(c),weapon_uid=uid))
            vectors.append(parts[c]['panel_vector'])
    set_id,status = _set_candidate(projected,uid,compatibility['dolls'][str(d)],compatibility)
    if set_id is None:
        raise ValueError('교체 부착물 세트 미확인: '+status)
    required_effect_state_fields(weapon['weapon_skill_id'],set_id)
    total = None if None in vectors else [str(sum((Decimal(v[i]) for v in vectors),Decimal(0))) for i in range(4)]
    return dict(weapon,set_skill_id=set_id,part_panel_vector=total)


def compare_account_parts(bundle, *, account, pool_token, variants, confirmed_set_candidates, panel_mode, shared_conditions=False):
    """Validate joint assignments, rebuild set and panel, and reuse paired replay."""
    if confirmed_set_candidates is not True or panel_mode not in ('fixed','explicit','calculated'):
        raise ValueError('세트 후보 및 패널 모드 확인 필요')
    if not isinstance(account,dict) or not isinstance(variants,list) or not 1<=len(variants)<=MAX_VARIANTS:
        raise ValueError('장비 비교 후보 1~8개 필요')
    ids = account['doll_ids']
    public,private,compatibility = _inventory(bundle,account['revision'],ids)
    if pool_token!=public['pool_token'] or set(account['confirm_equipment'])!=set(ids):
        raise ValueError('원본 일치 및 전체 기준 장비 확인 필요')
    if panel_mode=='calculated' and set(account.get('account_panel_doll_ids',[]))!=set(ids):
        raise ValueError('계산 모드는 전체 계정 패널 연계 필요')
    prepared = prepare_account_round_input(bundle,**account)
    panel = AccountPanel(account['panel_session']) if panel_mode=='calculated' else None
    base = _assignment(public,compatibility,public['baseline'])
    equipped = {e['unit_id']:e for e in prepared['scenario']['events'] if e['event']=='team_equipment_loadout'}
    snapshot = load_index(Path(__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json')
    comparison, allocations, seen = [], [], {tuple(base[d] for d in ids)}
    with use_snapshot(snapshot):
        old = {d:_project(public,private,compatibility,d,base[d]) for d in ids}
        for u,d in enumerate(ids,1):
            if any(old[d][k]!=equipped[u][k] for k in ('weapon_skill_id','set_skill_id')):
                raise ValueError('기준 세트 불일치')
        for variant in variants:
            _shape(variant,('id','assignments')+(('panels',) if isinstance(variant,dict) and 'panels' in variant else ()))
            assignment = _assignment(public,compatibility,variant['assignments'])
            sig = tuple(assignment[d] for d in ids)
            if sig in seen:
                raise ValueError('동일 실물 장비 배분 중복')
            seen.add(sig)
            changed = {d for d in ids if assignment[d]!=base[d]}
            new = {d:_project(public,private,compatibility,d,assignment[d]) for d in changed}
            panels = variant.get('panels',[])
            if panel_mode=='calculated':
                if 'panels' in variant:
                    raise ValueError('계산 모드 수동 패널 금지')
                panels = []
                for u,d in enumerate(ids,1):
                    if d not in changed:
                        continue
                    before = _rebase_panel(panel,d,old[d],old[d])
                    after = _rebase_panel(panel,d,old[d],new[d])
                    # A physical swap can have an identical modeled panel.
                    # Validate both before deciding not to replace it.
                    if _panel(before)!=_panel(after):
                        panels.append(dict(unit_id=u,panel=after,confirmed_no_overlap=True))
            if not isinstance(panels,list):
                raise ValueError('교체 패널 목록 필요')
            units = set()
            for p in panels:
                _shape(p,('unit_id','panel','confirmed_no_overlap'))
                u = _int(p['unit_id'],1,len(ids),'패널 인형')
                if u in units or ids[u-1] not in changed:
                    raise ValueError('변경 인형의 중복 없는 패널 필요')
                units.add(u)
            if (panel_mode=='fixed' and units) or (panel_mode=='explicit' and units!={ids.index(d)+1 for d in changed}):
                raise ValueError('비교 패널 모드 불일치')
            loadouts = [dict(unit_id=u,weapon_skill_id=new[d]['weapon_skill_id'],set_skill_id=new[d]['set_skill_id'],rolled_option_ids=list(equipped[u]['rolled_option_ids'])) for u,d in enumerate(ids,1) if d in changed and (u in units or any(new[d][k]!=equipped[u][k] for k in ('weapon_skill_id','set_skill_id')))]
            if not loadouts:
                raise ValueError('모델상 구별 불가: 동일 효과 및 패널')
            comparison.append(dict(id=variant['id'],loadouts=loadouts,**({'panels':panels} if panels else {})))
            allocations.append(dict(id=variant['id'],assignments=variant['assignments'],set_candidates={d:new[d]['set_skill_id'] for d in changed}))
    result = compare_team_loadouts(scenario=prepared['scenario'],variants=comparison,shared_conditions=shared_conditions)
    return dict(pool_token=pool_token,panel_mode=panel_mode,baseline=public['baseline'],allocations=allocations,result=result,panel_coverage=prepared['panel_coverage'],scope='Hypothetical joint physical weapon and attachment assignment; direct-hit panel only; set candidates explicitly confirmed; unused donor weapons may lose attachments in the hypothetical plan. No account edits.')


def enumerate_account_part_assignments(bundle, *, revision, doll_ids, pool_token, choices_by_slot, choices_by_doll=None):
    """Bounded exhaustive slot choices, optionally with independent weapon choices."""
    public,_,compatibility = _inventory(bundle,revision,doll_ids)
    if pool_token!=public['pool_token']:
        raise ValueError('부착물 선택 원본 불일치')
    base = _assignment(public,compatibility,public['baseline'])
    parts = {p['choice_id']:p for p in public['part_choices']}
    options = {(d,s):[c] for d in doll_ids for s,c in base[d][1]}
    if not isinstance(choices_by_slot,list) or len(choices_by_slot)>len(options):
        raise ValueError('부착물 슬롯 선택 목록 필요')
    specified = set()
    for row in choices_by_slot:
        _shape(row,('doll_id','slot_type','choice_ids'))
        d = _int(row['doll_id'],1,1000000,'인형')
        s = _int(row['slot_type'],1,100,'슬롯')
        key = (d,s)
        values = row['choice_ids']
        if key not in options or key in specified or not isinstance(values,list) or not 1<=len(values)<=12:
            raise ValueError('슬롯별 1~12개 선택 필요')
        specified.add(key)
        valid = []
        for v in values:
            c = _int(v,0,len(parts),'부착물 선택')
            if c in valid or (c and (parts[c]['weapon_type'],parts[c]['slot_type'])!=(compatibility['dolls'][str(d)],s)):
                raise ValueError('부착물 선택 중복 또는 비호환')
            valid.append(c)
        options[key]=sorted(valid)
    weapon_options = {d:[base[d][0]] for d in doll_ids}
    weapons = {w['choice_id']:w for w in public['weapon_choices']}
    if choices_by_doll is not None:
        if not isinstance(choices_by_doll,list) or len(choices_by_doll)>len(doll_ids):
            raise ValueError('인형별 무기 선택 목록 필요')
        specified_weapons = set()
        for row in choices_by_doll:
            _shape(row,('doll_id','choice_ids'))
            d = _int(row['doll_id'],1,1000000,'인형')
            values = row['choice_ids']
            if d not in weapon_options or d in specified_weapons or not isinstance(values,list) or not 1<=len(values)<=12:
                raise ValueError('인형별 1~12개 무기 선택 필요')
            specified_weapons.add(d)
            valid = []
            for v in values:
                c = _int(v,1,len(weapons),'무기 선택')
                if c in valid or d not in weapons[c]['compatible_doll_ids']:
                    raise ValueError('무기 선택 중복 또는 비호환')
                valid.append(c)
            weapon_options[d]=sorted(valid)
    keys = list(options)
    candidates, visited = [], 0
    def visit():
        nonlocal visited
        visited+=1
        if visited>4000:
            raise ValueError('장비 탐색 최대 4000노드; 범위 축소 필요')
    def walk(index, used, selected, selected_weapons):
        visit()
        if index==len(keys):
            assignments = [dict(doll_id=d,weapon_choice_id=selected_weapons[d],parts=[dict(slot_type=s,choice_id=selected[d,s]) for s,_ in base[d][1]]) for d in doll_ids]
            if assignments!=public['baseline']:
                if len(candidates)>=MAX_VARIANTS:
                    raise ValueError('부착물 후보 최대 8개; 범위 축소 필요')
                candidates.append(dict(id=f'parts_{len(candidates)+1}',assignments=assignments))
            return
        key=keys[index]
        for c in options[key]:
            if not c or c not in used:
                walk(index+1,used|({c} if c else set()),dict(selected)|{key:c},selected_weapons)
    def walk_weapons(index, used, selected):
        visit()
        if index==len(doll_ids):
            walk(0,set(),{},selected)
            return
        d=doll_ids[index]
        for c in weapon_options[d]:
            if c not in used:
                walk_weapons(index+1,used|{c},dict(selected)|{d:c})
    walk_weapons(0,set(),{})
    return dict(pool_token=pool_token,baseline=public['baseline'],variants=candidates,visited_nodes=visited,scope='Complete collision-free joint enumeration within explicit weapon and slot choices; unspecified choices stay on the original doll. Set and panel eligibility checked at comparison, not here.')
