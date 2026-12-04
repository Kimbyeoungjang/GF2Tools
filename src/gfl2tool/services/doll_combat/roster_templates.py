"""Account-aware discovery and compact reviewed template construction.

Raw resource fields and coefficients are evidence, not cast legality. Never
fill unknown costs, cooldowns, element, key triggers, or opening gauge.
"""
from copy import deepcopy
from collections import Counter

from .damage import _selection
from .profile import _rank_catalog, reviewed_cast_skills
from .registry import BY_DOLL, HIT_GUARDS
from .resources import base_gauge_reference
from .skill_sources import raw_skill_source
from .skill_graph_catalog import GRAPH_NODES
from .team_account import prepare_account_team
from .team_resources import DEDICATED
from .receipts import _shape, _int
from .roster_search import _ids, _template, search_roster
from ..combat_skill_coefficients import coefficient_reference
from ..combat_effect_rules import ELEMENTS
from ..combat_key_effects import REVISION, unmodeled_key_ids, resolve_key_effects
from ..panel_calculation import VALIDATED_PANEL_REFERENCE


def _inventory(bundle, revision, pool):
    if (revision != REVISION or not bundle.complete_capture or
            bundle.manifest.get('reference_data', {}).get('sha256') != VALIDATED_PANEL_REFERENCE):
        raise ValueError('검증된 전체 계정 CSV 필요')
    rows = bundle.rows['dolls.csv']
    owned = {int(row['doll_id']): row for row in rows}
    if len(owned) != len(rows):
        raise ValueError('계정 인형 중복')
    chosen = set(owned) if pool is None else _ids(pool, '후보 풀')
    if not chosen <= owned.keys() or not 1 <= len(chosen) <= 128:
        raise ValueError('보유 인형 1~128명 필요')
    return sorted(chosen)


def _skill(revision, did, rank, row, key_template, key_ids):
    sid = row['skill_id']
    coefficient = coefficient_reference(sid)
    node = GRAPH_NODES.get(('skill', sid))
    reason = None
    if did in DEDICATED:
        reason = 'dedicated_resource_engine'
    elif sid not in reviewed_cast_skills(BY_DOLL[did]):
        reason = 'cast_not_reviewed'
    elif coefficient['multiplier'] is None or not node or node[2].count(1) != 1:
        reason = 'no_single_literal_damage_reference'
    else:
        try:
            resolved = _selection(revision, did, dict(rank=rank, skill_id=sid))
        except ValueError:
            reason = 'special_selection_required'
        else:
            if resolved['mode'] != 'literal_candidate' or len(resolved['components']) != 1:
                reason = 'special_selection_required'
    if reason is None and key_template is None:
        reason = 'key_loadout_unresolved'
    guard_fields = sorted({field for kid in (key_ids or []) for field, *_ in HIT_GUARDS.get(kid, ())}
                          - {'element', 'damage_kind'})
    draft = None if reason else dict(skill_id=sid, spent_points=None, cooldown_on_use=None,
        initial_cooldown=None, element=None, attack_type=None, weakness_count=None,
        confirmed_direct_component_only=False, key_confirmations=deepcopy(key_template), guard_state=dict.fromkeys(guard_fields))
    return dict(position=row['position'], skill_id=sid, coefficient=coefficient,
        raw_resource_fields=raw_skill_source(sid), source_opcodes=list(node[2]) if node else None,
        source_edges=[list(x) for x in node[0]] if node else None,
        status='needs_review' if reason is None else reason, review_draft=draft,
        key_guard_fields=guard_fields)


def inspect_account_roster_templates(bundle, *, revision, pool=None):
    """List rank-bound active slots, current keys and explicit review drafts."""
    chosen = _inventory(bundle, revision, pool)
    prepared = {}
    supported = [did for did in chosen if did in BY_DOLL and did]
    for i in range(0, len(supported), 12):
        page = prepare_account_team(bundle, revision=revision, doll_ids=supported[i:i+12])
        prepared.update({row['doll_id']: row for row in page['dolls']})
    result = []
    for did in chosen:
        row = prepared.get(did)
        if row is None or row['rank'] is None:
            result.append(dict(doll_id=did, rank=None, status='unsupported_doll' if row is None else row['status'], skills=[], review_draft=None))
            continue
        rank, ids = row['rank'], row['key_ids']
        skills = [_skill(revision, did, rank, s, row['key_confirmation_template'], ids)
                  for s in sorted(_rank_catalog()[0][did,rank], key=lambda x:x['position']) if 1 <= s['position'] <= 4]
        drafts = [deepcopy(s['review_draft']) for s in skills if s['review_draft'] is not None]
        result.append(dict(doll_id=did, name_ko=row['name_ko'], rank=rank, status='needs_review' if drafts else 'no_compact_skill',
            base_gauge=base_gauge_reference(did), key_ids=ids, key_loadout_status=row['key_loadout_status'],
            unmodeled_key_ids=unmodeled_key_ids(ids) if ids is not None else None,
            replacement_references=row['skill_replacement_references'], key_skill_references=row['key_skill_references'],
            skills=skills, review_draft=dict(doll_id=did, rank=rank, expected_key_ids=ids,
                initial_points=None, point_cap=None, confirmed_opening_state=False, skills=drafts) if drafts else None))
    return dict(revision=revision, pool=chosen, dolls=result, scope='Current rank active slots; candidate direct components only. '
                'Drafts are not executable until explicitly reviewed; raw resource fields are not resolved costs. '
                'Missing buffs, passive effects, dedicated mechanics and equipment are not scored as complete combat.')


_PROFILE_FIELDS = ('doll_id','rank','expected_key_ids','initial_points','point_cap','confirmed_opening_state','skills')
_SKILL_FIELDS = ('skill_id','spent_points','cooldown_on_use','initial_cooldown','element','attack_type','weakness_count',
                 'confirmed_direct_component_only','key_confirmations','guard_state')


def _compile_review(revision, record, review):
    _shape(review, _PROFILE_FIELDS)
    if type(review['rank']) is not int or review['rank'] != record['rank'] or record['key_ids'] is None:
        raise ValueError('현재 돌파 및 장착 키 확인 필요')
    if (not isinstance(review['expected_key_ids'], list) or
            any(type(k) is not int for k in review['expected_key_ids']) or
            Counter(review['expected_key_ids']) != Counter(record['key_ids'])):
        raise ValueError('검토 후 장착 키 변경: 재검토 필요')
    if review['confirmed_opening_state'] is not True:
        raise ValueError('전투 시작 지수 및 쿨다운 확인 필요')
    cap = _int(review['point_cap'], 1, 1000, '지수 상한')
    points = _int(review['initial_points'], 0, cap, '초기 지수')
    skills = review['skills']
    if not isinstance(skills, list) or not 1 <= len(skills) <= 4:
        raise ValueError('검토된 스킬 1~4개 필요')
    candidates = {s['skill_id']: s for s in record['skills'] if s['status']=='needs_review'}
    seen, actions, cooldowns = set(), [], []
    for row in skills:
        _shape(row, _SKILL_FIELDS)
        sid = _int(row['skill_id'], 1, 1000000000, '스킬 ID')
        if sid not in candidates or sid in seen or row['confirmed_direct_component_only'] is not True:
            raise ValueError('현재 돌파의 고유 검토 직접 타격 필요')
        seen.add(sid)
        cost = _int(row['spent_points'], 0, cap, '소비 지수')
        cd = _int(row['cooldown_on_use'], 0, 1000, '시전 쿨다운')
        initial_cd = _int(row['initial_cooldown'], 0, 1000, '초기 쿨다운')
        if row['element'] not in ELEMENTS or row['attack_type'] not in ('single','area'):
            raise ValueError('검토된 피해 속성/유형 필요')
        weakness = _int(row['weakness_count'], 0, 2, '약점 수')
        if not isinstance(row['guard_state'], dict) or set(row['guard_state']) != set(candidates[sid]['key_guard_fields']):
            raise ValueError('장착 키 조건을 빠짐없이 명시해야 함')
        for field, value in row['guard_state'].items():
            if field == 'hp_permille':
                _int(value, 0, 1000, '체력 비율')
            elif type(value) is not bool:
                raise ValueError('키 타격 조건의 명시 확인 필요')
        # Check the schema and counts here; runtime context is still checked by TeamKeys.
        resolve_key_effects(revision=revision, key_ids=record['key_ids'], confirmations=row['key_confirmations'],
                            hit_state=dict(row['guard_state'], element=row['element'], damage_kind=row['attack_type']))
        cooldowns.append(dict(skill_id=sid, remaining=initial_cd))
        hit = dict(selection=dict(rank=record['rank'],skill_id=sid), component_index=0, element=row['element'],
            attack_type=row['attack_type'], panel=None, weakness_count=weakness, other_effects=dict(
                attack_buff_percent=0, crit_rate_bonus_pp=0, crit_damage_bonus_pp=0, damage_bonus_percent=0, fixed_damage=0))
        actions.append(dict(id=f'skill-{sid}', candidate=dict(skill_id=sid,spent_points=cost,cooldown_on_use=cd,
            other_requirements_confirmed=True), events=[dict(event='confirmed_hit',hit=hit,hit_observations=[
                dict(event='team_key_hit',confirmations=deepcopy(row['key_confirmations']),guard_state=deepcopy(row['guard_state']))])]))
    template = dict(doll_id=record['doll_id'],rank=record['rank'],resource=dict(initial_points=points,point_cap=cap,
                    initial_cooldowns=cooldowns),actions=actions)
    _template(template, True)
    return template


def search_reviewed_account_roster(bundle, *, revision, team_size, required, excluded, target, reviews,
                                   panel_session, confirmed_account_panel_no_overlap, pool=None,
                                   templates=None, offset=0, max_teams=16, path_budget=None, path_strategy='stratified',
                                   team_budget=None, team_strategy='stratified', refine_top=None, refine_path_budget=None, turns=1, turn_boundary=None, auto_mechty_awaken=False, acid_auto=None, refine_total_budget=None, refine_policy="score"):
    """Compile reviewed compact inputs and combine with existing explicit templates.

    All omitted active skills are visible even when a partial score is possible.
    Invalid or stale review is rejected as a whole, not silently reduced.
    """
    discovery = inspect_account_roster_templates(bundle,revision=revision,pool=pool)
    records = {r['doll_id']:r for r in discovery['dolls']}
    if not isinstance(reviews,list) or len(reviews)>128 or (templates is not None and not isinstance(templates,list)):
        raise ValueError('검토 목록 및 수동 템플릿 목록 필요')
    bank = {}
    for row in templates or []:
        did = _template(row, True)
        if did in bank or did not in records:
            raise ValueError('중복 또는 풀 외 수동 템플릿')
        bank[did] = deepcopy(row)
    for review in reviews:
        _shape(review, _PROFILE_FIELDS)
        did = _int(review['doll_id'],1,1000000,'인형 ID')
        if did in bank or did not in records:
            raise ValueError('중복 또는 풀 외 인형 검토')
        bank[did] = _compile_review(revision, records[did], review)
    automatic = None
    if acid_auto is not None:
        from .roster_acid_templates import compile_acid_templates
        generated, automatic = compile_acid_templates(records, acid_auto, target, bank, bundle=bundle,
            panel_session=panel_session,confirmed_account_panel_no_overlap=confirmed_account_panel_no_overlap)
        bank.update(generated)
    report = []
    for did, rec in records.items():
        included = {a['candidate']['skill_id'] for a in bank[did]['actions']} if did in bank else set()
        report.append(dict(doll_id=did,rank=rec['rank'],included_skill_ids=sorted(included),
            omitted_skills=[dict(skill_id=s['skill_id'],position=s['position'],reason='not_reviewed_or_selected' if s['status']=='needs_review' else s['status'])
                            for s in rec['skills'] if s['skill_id'] not in included],
            status='template_available' if did in bank else rec['status'],
            unmodeled_key_ids=rec.get('unmodeled_key_ids'),
            key_replacement_review_required=bool(rec.get('replacement_references') or rec.get('key_skill_references'))))
    result = search_roster(revision=revision,team_size=team_size,required=required,excluded=excluded,
        templates=list(bank.values()),target=target,pool=discovery['pool'],offset=offset,max_teams=max_teams,path_budget=path_budget,
        path_strategy=path_strategy,team_budget=team_budget,team_strategy=team_strategy,refine_top=refine_top,refine_path_budget=refine_path_budget,
        turns=turns,turn_boundary=turn_boundary,auto_mechty_awaken=auto_mechty_awaken,refine_total_budget=refine_total_budget,refine_policy=refine_policy,
        bundle=bundle,panel_session=panel_session,confirmed_account_panel_no_overlap=confirmed_account_panel_no_overlap)
    return dict(result, skill_coverage=report, full_combat_coverage=False,
                **({"acid_auto_coverage": automatic} if automatic is not None else {}),
                scope=result['scope']+' Compact reviews model only selected direct components; see omitted skills and key effects.')
