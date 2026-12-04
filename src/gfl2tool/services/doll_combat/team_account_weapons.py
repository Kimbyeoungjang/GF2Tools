"""Offline owned-weapon assignment and paired battle comparisons.

An inventory choice represents one physical weapon with its current attachments.
No account rows are edited, no real instance identifiers are returned, and a
hypothetical panel must never be substituted for an observed current panel.
"""
from hashlib import sha256
from decimal import Decimal, localcontext
from fractions import Fraction
from collections import defaultdict
from pathlib import Path

from gf2_account_import.equipment_graph_audit import audit_equipment_graph
from gf2_account_import.panel_state_evidence import weapon_slot_evidence
from gf2_account_import.reference_data import load_index, use_snapshot
from gf2_account_import.weapon_property_catalog import break_reference
from gf2_account_import.panel_equipment import AFFIX_MAP

from ..combat_effect_rules import required_effect_state_fields
from ..loadout_reference import bundled_compatibility
from ..panel_calculation import AccountPanel, VALIDATED_PANEL_REFERENCE
from ..panel_expansion import weapon_vector
from ..part_exchange import part_vector
from ..combat_scenarios import _panel
from .receipts import _int, _shape
from .team_account import _graph_ready, _set_candidate, prepare_account_team, prepare_account_round_input
from .team_loadout_compare import compare_team_loadouts, MAX_VARIANTS


def account_weapon_pool(bundle, *, revision, doll_ids):
    """Return snapshot-bound local choices, never weapon or attachment UIDs."""
    return _account_weapon_pool(bundle,revision=revision,doll_ids=doll_ids)[0]


def _account_weapon_pool(bundle, *, revision, doll_ids):
    """Keep instance links internal for the joint allocation validator."""
    prepared = prepare_account_team(bundle, revision=revision, doll_ids=doll_ids)
    if not prepared['all_key_loadouts_ready']:
        raise ValueError('편성의 확인된 인형·돌파·키 필요')
    digest = getattr(bundle,'archive_sha256',None)
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('검증된 CSV 원본 해시 필요')
    graph = audit_equipment_graph(bundle)
    if not all(_graph_ready(graph,k) for k in ('current_doll_weapons','current_weapon_parts')):
        raise ValueError('무기·부착물 소유 관계 미확인')
    compatibility = bundled_compatibility()
    snapshot = load_index(Path(__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json')
    if snapshot.sha256 != VALIDATED_PANEL_REFERENCE or compatibility['reference_sha256'] != snapshot.sha256:
        raise ValueError('전투 장비 참조 팩 불일치')
    rows = bundle.rows
    verified_empty_weapons = {str(uid) for uid, evidence in weapon_slot_evidence(bundle, graph).items()
                              if evidence['no_rows_v36_inventory_empty']}
    # A separate form can share a model or an instance; do not lend it out.
    separate = {str(r.get('weapon_uid')) for r in rows.get('additional_doll_observations.csv',[])}
    weapons = rows['weapons.csv']
    if len({r['uid'] for r in weapons}) != len(weapons):
        raise ValueError('중복 무기 인스턴스')
    pool, excluded, private = [], {}, {}
    affixes = defaultdict(list)
    for row in rows.get('attachment_affixes.csv',[]):
        affixes[row['uid']].append(row)
    attached = defaultdict(list)
    for row in rows['attachments.csv']:
        attached[row.get('weapon_uid')].append(row)
    with use_snapshot(snapshot):
        for w in sorted(weapons,key=lambda r:int(r['uid'])):
            owner = w.get('equipped_doll_id')
            model = w['item_id']
            ref = compatibility['weapons'].get(model)
            compatible = [d for d in doll_ids if ref and compatibility['dolls'].get(str(d))==ref[0]]
            if not compatible:
                continue
            reason = None
            owner_id = int(owner) if owner not in ('',None,'0') else None
            if w['uid'] in separate:
                reason = 'additional_form_claim'
            elif owner_id is not None and (owner_id not in doll_ids or w.get('owner_reference_status')!='verified'):
                reason = 'outside_selection_or_unverified_owner'
            elif owner_id is None and (owner!='0' or w.get('owner_reference_status')!='no_link_observed'):
                reason = 'unassigned_state_unobserved'
            elif w.get('rank_reference_status')!='within_observed_positive_range' or not w.get('rank'):
                reason = 'weapon_rank_unresolved'
            else:
                skill = break_reference(int(model),int(w['rank']))
                set_id, status = _set_candidate(rows,w['uid'],ref[0],compatibility,verified_no_parts=w['uid'] in verified_empty_weapons)
                if skill is None:
                    reason = 'weapon_rank_unresolved'
                elif set_id is None:
                    reason = status
                else:
                    try:
                        required_effect_state_fields(skill.skill_id,set_id)
                    except ValueError:
                        reason = 'weapon_or_set_effect_unreviewed'
            if reason:
                excluded[reason] = excluded.get(reason,0)+1
                continue
            wv = weapon_vector(w)
            pv = []
            for part in attached[w['uid']]:
                # Normalized affix evidence only, never legacy packed values.
                options = affixes[part['uid']]
                pv.append(None if any(str(a.get('stat_code')) not in {str(c) for c in AFFIX_MAP} for a in options)
                          else part_vector(dict(part,normalized_affixes=options)))
            part_total = None if None in pv else [str(sum((v[i] for v in pv),Decimal(0))) for i in range(4)]
            private[len(pool)+1] = w['uid']
            pool.append(dict(weapon_panel_vector=None if wv is None else list(map(str,wv)),part_panel_vector=part_total,choice_id=len(pool)+1,weapon_model_id=int(model),rank=int(w['rank']),
                level=int(w['level']) if w.get('level_reference_status')=='within_observed_positive_range' and w.get('level') else None,
                current_doll_id=owner_id,compatible_doll_ids=compatible,weapon_skill_id=skill.skill_id,set_skill_id=set_id))
    baseline = {r['current_doll_id']:r['choice_id'] for r in pool if r['current_doll_id'] is not None}
    token = sha256((digest+':'+revision+':'+','.join(map(str,doll_ids))).encode()).hexdigest()
    return dict(pool_token=token,doll_ids=list(doll_ids),choices=pool,baseline=baseline,
                baseline_ready=set(baseline)==set(doll_ids),excluded_counts=excluded,
                scope='Snapshot-local choices; whole weapons with observed current attachments; only selected owners or explicitly unassigned inventory. Static set candidates require confirmation. No instance IDs.'), private


def _equipment_panel_delta(panel, did, old, new):
    """Replace only the independently matched weapon and attachment subtotals."""
    keys = ('weapon_panel_vector','part_panel_vector')
    if any(row[k] is None for row in (old,new) for k in keys):
        raise ValueError('무기 성장 또는 부착물 옵션 능력치 미확인')
    old_vectors = [list(map(Fraction,old[k])) for k in keys]
    new_vectors = [list(map(Fraction,new[k])) for k in keys]
    metrics = ('attack','attack','crit_pp','crit_damage_pp')
    sections = ('base','bonus_pp','direct','direct')
    for metric in set(metrics):
        if panel.calculated_combat_metric(did,metric)['status']!='calculated':
            raise ValueError('기존 계정 패널 미확정')
    for j,(metric,section) in enumerate(zip(metrics,sections,strict=True)):
        details = panel.metric(did,metric)
        for i,source in enumerate(('weapon','parts')):
            value = next((r['value'] for r in details['rows'] if r['key']==(section,source)),None)
            if value is None or value!=old_vectors[i][j]:
                raise ValueError('기존 계정 패널과 장비 구성 요소 불일치')
    return [sum((new_vectors[i][j]-old_vectors[i][j] for i in range(2)),Fraction(0)) for j in range(4)]


def _panel_from_delta(panel, did, delta):
    """Apply all independently validated component deltas before multiplication."""
    if any(panel.calculated_combat_metric(did,m)['status']!='calculated' for m in ('attack','crit_pp','crit_damage_pp')):
        raise ValueError('기존 계정 패널 미확정')
    attack = panel.metric(did,'attack')['groups']
    fixed = attack['base']['subtotal']+delta[0]
    bonus = attack['bonus_pp']['subtotal']+delta[1]
    values = dict(attack=fixed*(1+bonus/100)+attack['emblem']['subtotal'],
                  crit_rate=panel.calculated_combat_metric(did,'crit_pp')['exact']+delta[2],
                  crit_damage=panel.calculated_combat_metric(did,'crit_damage_pp')['exact']+delta[3])
    if fixed<0 or bonus<0:
        raise ValueError('교체 패널 구성 요소 범위 오류')
    result = {}
    for k,v in values.items():
        with localcontext() as ctx:
            ctx.prec=256
            decimal = Decimal(v.numerator)/Decimal(v.denominator)
        if Fraction(decimal)!=v:
            raise ValueError('교체 패널 유한 소수 변환 불가')
        result[k]=str(decimal)
    _panel(result)
    return result


def _rebase_panel(panel, did, old, new):
    return _panel_from_delta(panel, did, _equipment_panel_delta(panel, did, old, new))


def compare_account_weapons(bundle, *, account, pool_token, variants, confirmed_set_candidates, panel_mode, shared_conditions=False):
    """Compare complete, collision-free weapon assignments on the same battle paths."""
    if panel_mode not in ('fixed','explicit','calculated'):
        raise ValueError('고정·명시·계정 계산 패널 모드 필요')
    if confirmed_set_candidates is not True:
        raise ValueError('무기별 부착물 세트 후보 확인 필요')
    if not isinstance(account,dict) or not isinstance(variants,list) or not 1<=len(variants)<=MAX_VARIANTS:
        raise ValueError('계정 장비 비교 후보 1~8개 필요')
    pool = account_weapon_pool(bundle,revision=account['revision'],doll_ids=account['doll_ids'])
    if not pool['baseline_ready'] or pool_token!=pool['pool_token']:
        raise ValueError('기준 무기 미확인 또는 무기 선택 원본 불일치')
    ids = pool['doll_ids']
    if set(account['confirm_equipment'])!=set(ids):
        raise ValueError('모든 비교 인형의 기준 장비 확인 필요')
    if panel_mode=='calculated' and set(account.get('account_panel_doll_ids',[]))!=set(ids):
        raise ValueError('계산 모드는 모든 편성의 계정 패널 연계 필요')
    prepared = prepare_account_round_input(bundle,**account)
    panel = AccountPanel(account['panel_session']) if panel_mode=='calculated' else None
    scenario = prepared['scenario']
    choices = {r['choice_id']:r for r in pool['choices']}
    base = pool['baseline']
    equipped = {e['unit_id']:e for e in scenario['events'] if e['event']=='team_equipment_loadout'}
    for u,d in enumerate(ids,1):
        w=choices[base[d]]
        if any(equipped[u][k]!=w[k] for k in ('weapon_skill_id','set_skill_id')):
            raise ValueError('기준 무기와 계정 장비 불일치')
    allocations, comparison = [], []
    seen = {tuple(base[d] for d in ids)}
    for variant in variants:
        if not isinstance(variant,dict):
            raise ValueError('무기 배분 후보 형식 오류')
        _shape(variant,('id','assignments')+(('panels',) if 'panels' in variant else ()))
        records = variant['assignments']
        if not isinstance(records,list) or len(records)!=len(ids):
            raise ValueError('전체 편성의 무기 배분 필요')
        assignment = {}
        for record in records:
            _shape(record,('doll_id','choice_id'))
            d = _int(record['doll_id'],1,1000000,'배분 인형')
            choice = _int(record['choice_id'],1,len(choices),'무기 선택')
            if d not in ids or d in assignment or choice in assignment.values():
                raise ValueError('인형·실제 무기 중복 배분 금지')
            if d not in choices[choice]['compatible_doll_ids']:
                raise ValueError('인형과 무기 종류 불일치')
            assignment[d] = choice
        sig = tuple(assignment[d] for d in ids)
        if sig in seen:
            raise ValueError('동일 무기 배분 중복 금지')
        seen.add(sig)
        changed = {d for d in ids if assignment[d]!=base[d]}
        loadouts = []
        panels = variant.get('panels',[])
        if panel_mode=='calculated':
            if 'panels' in variant:
                raise ValueError('계정 계산 모드는 수동 교체 패널 금지')
            panels = [dict(unit_id=u,panel=_rebase_panel(panel,d,choices[base[d]],choices[assignment[d]]),confirmed_no_overlap=True)
                      for u,d in enumerate(ids,1) if d in changed]
        if not isinstance(panels,list):
            raise ValueError('교체 패널 목록 필요')
        panel_units = set()
        for row in panels:
            _shape(row,('unit_id','panel','confirmed_no_overlap'))
            u = _int(row['unit_id'],1,len(ids),'교체 패널 인형')
            if ids[u-1] not in changed or u in panel_units:
                raise ValueError('변경 무기 인형의 중복 없는 패널 필요')
            panel_units.add(u)
        if (panel_mode=='fixed' and panel_units) or (panel_mode in ('explicit','calculated') and panel_units!={ids.index(d)+1 for d in changed}):
            raise ValueError('비교 전체에 동일 패널 모드 적용 필요')
        for u,d in enumerate(ids,1):
            if d not in changed:
                continue
            w = choices[assignment[d]]
            # Remolding follows the doll, not the weapon.
            loadout = dict(unit_id=u,weapon_skill_id=w['weapon_skill_id'],set_skill_id=w['set_skill_id'],
                           rolled_option_ids=list(equipped[u]['rolled_option_ids']))
            if u in panel_units or any(loadout[k]!=equipped[u][k] for k in ('weapon_skill_id','set_skill_id')):
                loadouts.append(loadout)
        if not loadouts:
            raise ValueError('모델상 구별 불가: 장비 효과 또는 명시 변경 패널 필요')
        comparison.append(dict(id=variant['id'],loadouts=loadouts,**({'panels':panels} if panels else {})))
        allocations.append(dict(id=variant['id'],assignments=assignment,
            unchanged_panel_dolls=[d for d in ids if d in changed and ids.index(d)+1 not in panel_units]))
    result = compare_team_loadouts(scenario=scenario,variants=comparison,shared_conditions=shared_conditions)
    return dict(pool_token=pool_token,panel_mode=panel_mode,baseline=base,allocations=allocations,result=result,
                loadout_coverage=prepared['loadout_coverage'],panel_coverage=prepared['panel_coverage'],
                scope='Inventory-validated hypothetical whole-weapon assignments, never applied to the account. Current panel is held fixed or replaced by explicit/strict account-rebased direct-hit panels; not full equipment value. Unchanged-panel changed dolls listed per variant. Keys and remolding stay on their original dolls.')


def enumerate_account_weapon_assignments(bundle, *, revision, doll_ids, pool_token, choices_by_doll):
    """Enumerate bounded injective assignments; never silently truncate."""
    pool = account_weapon_pool(bundle,revision=revision,doll_ids=doll_ids)
    if not pool['baseline_ready'] or pool_token!=pool['pool_token']:
        raise ValueError('기준 무기 미확인 또는 무기 선택 원본 불일치')
    if not isinstance(choices_by_doll,list) or len(choices_by_doll)!=len(doll_ids):
        raise ValueError('모든 편성 인형의 무기 선택 목록 필요')
    choices = {r['choice_id']:r for r in pool['choices']}
    options = {}
    for record in choices_by_doll:
        _shape(record,('doll_id','choice_ids'))
        d = _int(record['doll_id'],1,1000000,'배분 인형')
        values = record['choice_ids']
        if d not in doll_ids or d in options or not isinstance(values,list) or not 1<=len(values)<=12:
            raise ValueError('인형별 1~12개 무기 선택 필요')
        valid = []
        for value in values:
            choice = _int(value,1,len(choices),'무기 선택')
            if choice in valid or d not in choices[choice]['compatible_doll_ids']:
                raise ValueError('중복 또는 호환되지 않는 무기 선택')
            valid.append(choice)
        options[d] = sorted(valid)
    candidates = []
    visited = 0
    def walk(index, used, prefix):
        nonlocal visited
        visited += 1
        if visited>4000:
            raise ValueError('배분 탐색 최대 4000노드; 선택 범위 축소 필요')
        if index==len(doll_ids):
            if prefix != [pool['baseline'][d] for d in doll_ids]:
                if len(candidates)>=MAX_VARIANTS:
                    raise ValueError('배분 후보 최대 8개; 선택 범위 축소 필요')
                candidates.append(dict(id=f'assignment_{len(candidates)+1}',assignments=[dict(doll_id=d,choice_id=c) for d,c in zip(doll_ids,prefix,strict=True)]))
            return
        for choice in options[doll_ids[index]]:
            if choice not in used:
                walk(index+1,used|{choice},prefix+[choice])
    walk(0,set(),[])
    return dict(pool_token=pool_token,variants=candidates,visited_nodes=visited,
                baseline=pool['baseline'],scope='Complete injective enumeration within the supplied choices, excluding current baseline; not a damage ranking. No panel or runtime effects inferred.')
