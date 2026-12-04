"""Bounded, offline comparison of all four independently allocated item classes.

Only the already reviewed same-model key and unchanged-factor direct trait
rules are allowed. Recompute the panel once from independent component deltas,
not by adding two separately rounded attack totals. Observed callbacks, heals
and summons remain outside the ranked direct-hit objective.
"""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from gf2_account_import.reference_data import load_index, use_snapshot

from ..combat_scenarios import _panel
from ..panel_calculation import AccountPanel
from .receipts import _shape
from .team_account import prepare_account_round_input
from .team_account_parts import _inventory, _assignment, _project as project_parts, enumerate_account_part_assignments
from .team_account_traits import account_trait_pool, _project as project_traits, _key_panel_delta, enumerate_account_trait_assignments
from .team_account_weapons import _equipment_panel_delta, _panel_from_delta
from .team_loadout_compare import MAX_VARIANTS, compare_team_loadouts
from .callback_panels import CALLBACK_MODE


def _token(parts, traits):
    return sha256(('joint-v1:'+parts['pool_token']+':'+traits['pool_token']).encode()).hexdigest()


def account_joint_pool(bundle, *, revision, doll_ids):
    parts, _, _ = _inventory(bundle, revision, doll_ids)
    traits = account_trait_pool(bundle, revision=revision, doll_ids=doll_ids)
    return dict(pool_token=_token(parts,traits), parts=parts, traits=traits,
                scope='Snapshot-local choices; reviewed direct-only comparison, no account writes.')


def _trait_assignments(pool):
    return [{k:deepcopy(r[k]) for k in ('doll_id','keys','remoldings')} for r in pool['baseline']]


def enumerate_account_joint_assignments(bundle, *, revision, doll_ids, pool_token,
                                        choices_by_part_slot, choices_by_trait_slot, choices_by_doll=None):
    """Cross product of independent physical allocations; no partial ranking.

    A baseline suballocation participates only when it satisfies every explicit
    choice constraint. The global baseline is always the comparison reference,
    never a generated candidate. Empty independent spaces stay empty.
    """
    pool=account_joint_pool(bundle,revision=revision,doll_ids=doll_ids)
    if pool_token!=pool['pool_token']:
        raise ValueError('원본 통합 선택 토큰 불일치')
    p,t=pool['parts'],pool['traits']
    gear=enumerate_account_part_assignments(bundle,revision=revision,doll_ids=doll_ids,pool_token=p['pool_token'],choices_by_slot=choices_by_part_slot,choices_by_doll=choices_by_doll)
    if not isinstance(choices_by_trait_slot,list):
        raise ValueError('특성 슬롯 후보 목록 필요')
    trait=enumerate_account_trait_assignments(bundle,revision=revision,doll_ids=doll_ids,pool_token=t['pool_token'],choices_by_slot=choices_by_trait_slot) if choices_by_trait_slot else dict(variants=[],visited_nodes=0,invalid_assignments=0)
    pb=p['baseline']
    tb=_trait_assignments(t)
    bgear={r['doll_id']:r for r in pb}
    btrait={r['doll_id']:r for r in tb}
    gear_candidates=[v['assignments'] for v in gear['variants']]
    trait_candidates=[v['assignments'] for v in trait['variants']]
    base_gear_ok=(all(bgear[r['doll_id']]['weapon_choice_id'] in r['choice_ids'] for r in (choices_by_doll or []))
                  and all(next(x['choice_id'] for x in bgear[r['doll_id']]['parts'] if x['slot_type']==r['slot_type']) in r['choice_ids'] for r in choices_by_part_slot))
    base_trait_ok=all(btrait[r['doll_id']][r['kind']][r['slot']-1] in r['choice_ids'] for r in choices_by_trait_slot)
    if base_gear_ok:
        gear_candidates.insert(0,pb)
    if base_trait_ok:
        trait_candidates.insert(0,tb)
    pairs=len(gear_candidates)*len(trait_candidates)
    nodes=gear['visited_nodes']+trait['visited_nodes']+pairs
    if nodes>4000:
        raise ValueError('통합 배분 탐색 최대 4000노드')
    count=pairs-int(base_gear_ok and base_trait_ok)
    if count>MAX_VARIANTS:
        raise ValueError('통합 배분 후보 최대 8개; 범위 축소 필요')
    variants=[]
    for g in gear_candidates:
        for r in trait_candidates:
            if g==pb and r==tb:
                continue
            variants.append(dict(id=f'joint-{len(variants)+1}',part_assignments=deepcopy(g),trait_assignments=deepcopy(r)))
    return dict(pool_token=pool_token,variants=variants,visited_nodes=nodes,
                independent_gear_count=len(gear_candidates),independent_trait_count=len(trait_candidates),
                invalid_trait_assignments=trait['invalid_assignments'],
                scope='Complete bounded physical Cartesian enumeration within explicit choices; runtime and panel eligibility checked separately.')


def compare_account_joint(bundle, *, account, pool_token, variants,
                          confirmed_set_candidates, shared_conditions=False, callback_objective=None):
    """Compare full assignments against one account panel, without double counting."""
    if callback_objective not in (None, CALLBACK_MODE):
        raise ValueError('확인된 정적 후속 공격 비교 모드 필요')
    if confirmed_set_candidates is not True:
        raise ValueError('세트 후보 확인 필요')
    if not isinstance(variants,list) or not 1<=len(variants)<=MAX_VARIANTS:
        raise ValueError('비교 후보 1~8개 필요')
    ids = account['doll_ids']
    parts, private, compatibility = _inventory(bundle,account['revision'],ids)
    traits = account_trait_pool(bundle,revision=account['revision'],doll_ids=ids)
    if pool_token != _token(parts,traits):
        raise ValueError('원본 통합 선택 토큰 불일치')
    if set(account.get('account_panel_doll_ids',[]))!=set(ids) or set(account['confirm_equipment'])!=set(ids):
        raise ValueError('전체 편성 계정 패널 및 기준 장비 확인 필요')
    prepared=prepare_account_round_input(bundle,**account, confirmed_static_callback_panels=callback_objective==CALLBACK_MODE)
    panel=AccountPanel(account['panel_session'])
    equipped={r['unit_id']:r for r in prepared['scenario']['events'] if r['event']=='team_equipment_loadout'}
    current={r['doll_id']:r['panel'] for r in prepared['panel_coverage']}
    base=_assignment(parts,compatibility,parts['baseline'])
    base_traits=_trait_assignments(traits)
    old_traits={r['doll_id']:r for r in base_traits}
    baseline_traits=project_traits(traits,base_traits)
    snapshot=load_index(Path(__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json')
    converted, allocations = [], []
    with use_snapshot(snapshot):
        old={d:project_parts(parts,private,compatibility,d,base[d]) for d in ids}
        for u,d in enumerate(ids,1):
            if any(old[d][k]!=equipped[u][k] for k in ('weapon_skill_id','set_skill_id')):
                raise ValueError('기준 세트 불일치')
            if Counter(baseline_traits[u-1]['rolled_option_ids'])!=Counter(equipped[u]['rolled_option_ids']):
                raise ValueError('기준 리몰딩 불일치')
        for v in variants:
            _shape(v,('id','part_assignments','trait_assignments'))
            assignment=_assignment(parts,compatibility,v['part_assignments'])
            projected=project_traits(traits,v['trait_assignments'])
            new_traits={r['doll_id']:r for r in v['trait_assignments']}
            loadouts, panels, contributions = [], [], []
            for u,d in enumerate(ids,1):
                r=projected[u-1]
                blockers=set(r['blocking_reasons'])-{'physical_keys_changed_requires_panel_and_trigger_validation'}
                if blockers:
                    raise ValueError('현상 인자·비직접 특성 변경은 통합 피해 비교 불가')
                gear_changed=assignment[d]!=base[d]
                keys_changed=Counter(old_traits[d]['keys'])!=Counter(new_traits[d]['keys'])
                gear=project_parts(parts,private,compatibility,d,assignment[d]) if gear_changed else old[d]
                gear_delta=_equipment_panel_delta(panel,d,old[d],gear) if gear_changed else [Fraction(0)]*4
                key_delta=_key_panel_delta(traits,panel,d,traits['baseline'][u-1],new_traits[d]) if keys_changed else [Fraction(0)]*4
                total=[x+y for x,y in zip(gear_delta,key_delta,strict=True)]
                if gear_changed or keys_changed:
                    new_panel=_panel_from_delta(panel,d,total)
                    if _panel(new_panel)!=_panel(current[d]):
                        panels.append(dict(unit_id=u,panel=new_panel,confirmed_no_overlap=True))
                if (any(p['unit_id']==u for p in panels)
                        or any(gear[k]!=equipped[u][k] for k in ('weapon_skill_id','set_skill_id'))
                        or Counter(r['rolled_option_ids'])!=Counter(equipped[u]['rolled_option_ids'])):
                    loadouts.append(dict(unit_id=u,weapon_skill_id=gear['weapon_skill_id'],set_skill_id=gear['set_skill_id'],rolled_option_ids=r['rolled_option_ids']))
                contributions.append(dict(doll_id=d,weapon_part_delta=list(map(str,gear_delta)),key_delta=list(map(str,key_delta)),combined_delta=list(map(str,total))))
            if not loadouts:
                raise ValueError('모델상 구별 불가: 동일 효과 및 패널')
            candidate=dict(id=v['id'],loadouts=loadouts)
            if panels:
                candidate['panels']=panels
            converted.append(candidate)
            allocations.append(dict(id=v['id'],part_assignments=deepcopy(v['part_assignments']),trait_assignments=deepcopy(v['trait_assignments']),panel_component_deltas=contributions))
    result=compare_team_loadouts(scenario=prepared['scenario'],variants=converted,shared_conditions=shared_conditions, callback_objective=callback_objective)
    return dict(pool_token=pool_token,allocations=allocations,panel_coverage=prepared['panel_coverage'],result=result,
                scope='Joint physical weapons, attachments, same-model common keys and unchanged-factor direct remolding traits. One exact panel projection; No change in runtime triggers, other traits or summons. Default direct-only objective; optional explicitly invariant static callback comparison is separate. Only supplied bounded candidates are compared.')
