"""Snapshot-bound common-key and remolding plans; never write account rows."""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from fractions import Fraction

from gf2_account_import.common_key_enhancement_catalog import base_properties
from gf2_account_import.common_key_copy_links import from_bundle as copy_links_from_bundle
from gf2_account_import.equipment_graph_audit import audit_equipment_graph
from gf2_account_import.remolding_catalog import models, options

from ..account_reference import instance_key_properties
from ..combat_key_catalog import KEY_CATALOG
from ..combat_key_effects import key_confirmation_template, unmodeled_key_ids
from ..combat_phenomenon_capture import project_phenomenon_stages
from ..combat_scenarios import _panel
from ..panel_calculation import AccountPanel
from ..combat_remolding_capture import current_remolding_levels, _factor_totals
from ..combat_remolding_effects import aggregate_remolding_option_ids, plan_remolding_ids
from .receipts import _int, _shape
from .team_account import _graph_ready, prepare_account_team, prepare_account_round_input
from .team_loadout_compare import compare_team_loadouts, MAX_VARIANTS
from .team_account_weapons import _panel_from_delta

MAX_PLAN_NODES = 4000


def _key_vector(row, *, copy_base_corroborated=False):
    ref = base_properties(int(row['key_id']))
    status = row.get('evolution_observation_status')
    if ref is None or (status not in ('explicit_zero','structure_candidate')
                       and not (copy_base_corroborated and status == 'field_absent')):
        return None
    values = instance_key_properties({'property_raw':{str(r.field_code):r.value_units for r in ref}}, row)
    if values is None or any(v is None for v in values.values()):
        return None
    return {k:str(v) for k,v in values.items()}


def _copy_base_corroborated(row, links, inventory):
    # 2026-11-27 paired UI observation: 901070 original 5/5/5 pp,
    # one linked copy with only its innate attack bonus 5 pp. 2026-11-28
    # V36 export confirms exactly this link/field shape. Do not generalize
    # missing enhancement fields to other models or unrelated instances.
    if (row.get('key_id') != '901070' or row.get('key_type') != '2'
            or row.get('evolution_observation_status') != 'field_absent'
            or row.get('evolution_option_count_candidate') not in ('', None, '0')):
        return False
    link = links.get(row['uid'], {})
    if not link.get('linked_as_copy') or link.get('field6_status') != 'field_absent':
        return False
    parent_uid = link.get('original_uid')
    parent = inventory.get(parent_uid, {})
    parent_link = links.get(parent_uid, {})
    if (parent.get('key_id') != '901070' or parent.get('key_type') != '2'
            or parent.get('evolution_observation_status') != 'structure_candidate'
            or parent.get('evolution_option_count_candidate') != '3'
            or parent_link.get('observed_copy_count') != 1
            or parent_link.get('linked_as_copy')):
        return False
    pairs = {(parent.get(f'evolution_stat_code_{i}'),parent.get(f'evolution_stage_candidate_{i}')) for i in range(1,4)}
    refs = base_properties(901070)
    return (pairs == {('29','10'),('9','10'),('10','10')}
            and refs is not None and {(r.field_code,r.value_units) for r in refs} == {(29,50)})


def account_trait_pool(bundle, *, revision, doll_ids):
    """Physical choices for ordinary common keys and known same-model core slots."""
    prepared = prepare_account_team(bundle, revision=revision, doll_ids=doll_ids)
    if not prepared['all_key_loadouts_ready']:
        raise ValueError('편성의 확인된 키 슬롯 및 소유권 필요')
    digest = getattr(bundle,'archive_sha256',None)
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('검증된 CSV 원본 해시 필요')
    rows = bundle.rows
    graph = audit_equipment_graph(bundle)
    if not _graph_ready(graph,'current_doll_remoldings'):
        raise ValueError('리몰딩 소유 관계 미확인')
    remolds = current_remolding_levels(bundle,doll_ids,include_raw=True)
    if set(remolds)!=set(doll_ids):
        raise ValueError('모든 편성의 리몰딩 슬롯 및 특성 확인 필요')
    owner = defaultdict(list)
    for r in rows['equipment_owner_links.csv']:
        owner[(r['kind'],r['uid'])].append(r)
    key_claims = {r['value']:(int(r['doll_id']),int(r['position'])) for r in rows['doll_key_values.csv']
                  if r['kind']=='common_uids' and r['value'] not in ('','0',None)}
    all_key_claims = {r['value'] for r in rows['doll_key_values.csv'] if r['kind'] in ('common_uids','bond_uids') and r['value'] not in ('','0',None)}
    extra_keys = {str(r.get('key_uid')) for r in rows.get('additional_doll_key_slots.csv',[])}
    core_claims = {r['uid']:(int(r['doll_id']),int(r['slot'])) for r in rows['doll_core_slots.csv'] if r['uid'] not in ('','0',None)}
    key_rows = rows['common_keys.csv']
    piece_rows = rows['remolding_details.csv']
    for inv in (key_rows,piece_rows):
        if len({r['uid'] for r in inv})!=len(inv):
            raise ValueError('중복 장비 인스턴스')
    rolls = defaultdict(list)
    for r in rows['remolding_options.csv']:
        rolls[r['uid']].append(r)
    catalog = options()
    excluded = Counter()
    def eligible(kind,uid,claim):
        links = owner[(kind,uid)]
        if len(links)!=1:
            return False
        link = links[0]
        if claim is not None:
            return claim[0] in doll_ids and link.get('owner_doll_id')==str(claim[0]) and link.get('reference_status')=='verified' and link.get('owner_field_present')=='1'
        return (link.get('reference_status')=='detached' and
                (link.get('owner_field_present'),link.get('owner_doll_id')) in (('0',''),('1','0')))
    keys, pieces, key_lookup, piece_lookup = [], [], {}, {}
    links = copy_links_from_bundle(bundle) or {}
    key_inventory = {r['uid']:r for r in key_rows}
    for r in sorted(key_rows,key=lambda r:int(r['uid'])):
        uid,kid = r['uid'],int(r['key_id'])
        if str(r['key_type'])!='2' or KEY_CATALOG.get(kid,(0,))[0]!=2:
            continue
        claim = key_claims.get(uid)
        if uid in extra_keys or (claim is None and uid in all_key_claims) or not eligible('common_key',uid,claim):
            excluded['key_owner_or_separate_form']+=1
            continue
        choice = len(keys)+1
        key_lookup[uid]=choice
        copy_base = _copy_base_corroborated(r, links, key_inventory)
        vector = _key_vector(r, copy_base_corroborated=copy_base)
        keys.append(dict(choice_id=choice,key_id=kid,current_slot=claim,panel_properties=vector,
                         panel_basis=('corroborated_901070_copy_base_only' if copy_base else
                                      'observed_enhancement_projection' if vector is not None else 'unresolved'),
                         linked_as_copy=bool(links.get(uid, {}).get('linked_as_copy')),
                         unmodeled_effect=bool(unmodeled_key_ids([kid]))))
    for r in sorted(piece_rows,key=lambda r:int(r['uid'])):
        uid = r['uid']
        claim = core_claims.get(uid)
        model = int(r.get('model_id') or 0)
        rr = rolls[uid]
        if not eligible('remolding',uid,claim):
            excluded['remolding_owner']+=1
            continue
        if (r.get('model_reference_status')!='catalog_consistent' or model not in models() or not 1<=len(rr)<=3
                or sorted(int(x['position']) for x in rr)!=list(range(1,len(rr)+1))
                or any(x.get('option_reference_status')!='catalog_consistent' or catalog.get(int(x['option_id']))!=(int(x['feature_group_id']),int(x['option_level'])) for x in rr)):
            excluded['remolding_reference']+=1
            continue
        choice = len(pieces)+1
        piece_lookup[uid]=choice
        pieces.append(dict(choice_id=choice,model_id=model,current_slot=claim,rolled_option_ids=[int(x['option_id']) for x in sorted(rr,key=lambda x:int(x['position']))]))
    base = []
    progress={int(r['doll_id']):r for r in rows['doll_progress.csv']}
    for did in doll_ids:
        ks = {int(r['position']):r['value'] for r in rows['doll_key_values.csv'] if int(r['doll_id'])==did and r['kind']=='common_uids'}
        rs = {int(r['slot']):r['uid'] for r in rows['doll_core_slots.csv'] if int(r['doll_id'])==did}
        if set(ks)!=set(range(1,4)) or set(rs)!=set(range(1,7)):
            raise ValueError('실물 키 3슬롯 및 리몰딩 6슬롯 확인 필요')
        def choices(slots,lookup):
            out=[]
            for _,uid in sorted(slots.items()):
                if uid=='0':
                    out.append(0)
                elif uid not in lookup:
                    raise ValueError('기준 장착 실물 소유권 또는 참조 미확인')
                else:
                    out.append(lookup[uid])
            return out
        row = next(x for x in prepared['dolls'] if x['doll_id']==did)
        if row['phenomenon_candidate'] is None:
            raise ValueError('코어 모델 및 레벨 미확인')
        base.append(dict(doll_id=did,keys=choices(ks,key_lookup),remoldings=choices(rs,piece_lookup),
                         fixed_key_ids=[k for k in row['key_ids'] if KEY_CATALOG[k][0]!=2],
                         core_model_id=int(progress[did]['core_model_id']),core_level=int(progress[did]['core_level'])))
    token=sha256(('traits-v1:'+digest+':'+revision+':'+','.join(map(str,doll_ids))).encode()).hexdigest()
    return dict(revision=revision,pool_token=token,doll_ids=list(doll_ids),key_choices=keys,remolding_choices=pieces,baseline=base,
                excluded_counts=dict(excluded),scope='Ordinary physical common keys; same observed remolding model per occupied slot. Empty core slots remain empty. No instance IDs or account writes. Unknown enhancement remains null.')


def _project(pool, assignments):
    if not isinstance(assignments,list) or len(assignments)!=len(pool['doll_ids']):
        raise ValueError('전체 편성 배분 필요')
    keys={r['choice_id']:r for r in pool['key_choices']}
    pieces={r['choice_id']:r for r in pool['remolding_choices']}
    base={r['doll_id']:r for r in pool['baseline']}
    used_keys,used_pieces,seen=set(),set(),set()
    result=[]
    for row in assignments:
        _shape(row,('doll_id','keys','remoldings'))
        d=_int(row['doll_id'],1,1000000,'인형')
        if d not in base or d in seen:
            raise ValueError('편성 인형 중복 또는 미등록')
        seen.add(d)
        old=base[d]
        for kind,lookup,used,size in (('keys',keys,used_keys,3),('remoldings',pieces,used_pieces,6)):
            values=row[kind]
            if not isinstance(values,list) or len(values)!=size:
                raise ValueError('전체 장착 슬롯 필요')
            for i,value in enumerate(values):
                c=_int(value,0,len(lookup),'실물 선택')
                if c and c in used:
                    raise ValueError('실물 장비 중복 배분')
                if kind=='remoldings':
                    original=old[kind][i]
                    if bool(c)!=bool(original) or (c and lookup[c]['model_id']!=lookup[original]['model_id']):
                        raise ValueError('기존 관측 리몰딩 슬롯과 동일 모델 필요')
                if c:
                    used.add(c)
        ids=old['fixed_key_ids']+[keys[c]['key_id'] for c in row['keys'] if c]
        template=key_confirmation_template(ids)
        raw=[oid for c in row['remoldings'] if c for oid in pieces[c]['rolled_option_ids']]
        levels=aggregate_remolding_option_ids(raw)
        before_raw=[oid for c in old['remoldings'] if c for oid in pieces[c]['rolled_option_ids']]
        before=aggregate_remolding_option_ids(before_raw)
        other_before=set(plan_remolding_ids([r['option_id'] for r in before])[1])
        other_after=set(plan_remolding_ids([r['option_id'] for r in levels])[1])
        before_other=[r for r in before if r['option_id'] in other_before]
        after_other=[r for r in levels if r['option_id'] in other_after]
        factors=_factor_totals(levels)
        reasons=[]
        if factors!=_factor_totals(before):
            reasons.append('phenomenon_factors_changed')
        if before_other!=after_other:
            reasons.append('non_direct_traits_changed')
        if sorted(c for c in row['keys'] if c)!=sorted(c for c in old['keys'] if c):
            reasons.append('physical_keys_changed_requires_panel_and_trigger_validation')
        phen=project_phenomenon_stages(revision=pool['revision'],core_model_id=old['core_model_id'],core_level=old['core_level'],factor_levels=factors)
        result.append(dict(doll_id=d,key_ids=ids,key_confirmation_template=template,
                           phenomenon_candidate_ids=phen['projected_active_skill_ids'],runtime_phenomenon_activation_confirmed=False,
                           key_panel_properties=[keys[c]['panel_properties'] for c in row['keys'] if c],
                           rolled_option_ids=raw,levels=levels,factor_levels=factors,blocking_reasons=reasons))
    return sorted(result,key=lambda r:pool['doll_ids'].index(r['doll_id']))


def preview_account_traits(bundle, *, revision, doll_ids, pool_token, assignments):
    pool=account_trait_pool(bundle,revision=revision,doll_ids=doll_ids)
    if pool_token!=pool['pool_token']:
        raise ValueError('원본 CSV 선택 토큰 불일치')
    return dict(projections=_project(pool,assignments),scope='Hypothetical slot projection only; no automatic phenomenon activation or key panel substitution.')


def enumerate_account_trait_assignments(bundle, *, revision, doll_ids, pool_token, choices_by_slot):
    pool=account_trait_pool(bundle,revision=revision,doll_ids=doll_ids)
    if pool_token!=pool['pool_token'] or not isinstance(choices_by_slot,list) or not 1<=len(choices_by_slot)<=108:
        raise ValueError('원본 토큰 및 슬롯 후보 필요')
    base=[{k:deepcopy(r[k]) for k in ('doll_id','keys','remoldings')} for r in pool['baseline']]
    work=deepcopy(base)
    choices=[]
    seen=set()
    for row in choices_by_slot:
        _shape(row,('doll_id','kind','slot','choice_ids'))
        d,kind=row['doll_id'],row['kind']
        if type(d) is not int or d not in doll_ids or kind not in ('keys','remoldings'):
            raise ValueError('편성 슬롯 후보 오류')
        i=doll_ids.index(d)
        j=_int(row['slot'],1,len(work[i][kind]),'슬롯')-1
        vs=row['choice_ids']
        limit=len(pool['key_choices' if kind=='keys' else 'remolding_choices'])
        if (i,kind,j) in seen or not isinstance(vs,list) or not 1<=len(vs)<=12:
            raise ValueError('중복 없는 슬롯 후보 1~12개 필요')
        for v in vs:
            _int(v,0,limit,'실물 선택')
        if len(set(vs))!=len(vs):
            raise ValueError('중복 슬롯 선택')
        seen.add((i,kind,j))
        choices.append((i,kind,j,vs))
    variants=[]
    nodes=0
    invalid=0
    def visit(depth):
        nonlocal nodes,invalid
        nodes+=1
        if nodes>MAX_PLAN_NODES:
            raise ValueError('배분 탐색 최대 4000노드')
        if depth==len(choices):
            if work==base:
                return
            try:
                _project(pool,work)
            except ValueError:
                invalid+=1
                return
            if len(variants)>=MAX_VARIANTS:
                raise ValueError('기준 외 비교 후보 최대 8개')
            variants.append(dict(id=f'plan-{len(variants)+1}',assignments=deepcopy(work)))
            return
        i,kind,j,vs=choices[depth]
        old=work[i][kind][j]
        for v in vs:
            work[i][kind][j]=v
            visit(depth+1)
        work[i][kind][j]=old
    visit(0)
    return dict(variants=variants,visited_nodes=nodes,invalid_assignments=invalid,scope='Exhaustive bounded slot enumeration; invalid physical assignments excluded, no damage ranking.')


def _key_panel_delta(pool, account_panel, did, old, new):
    """Same-model instance swap only; retain the verified loadout trigger map."""
    keys={r['choice_id']:r for r in pool['key_choices']}
    before=[keys[c] for c in old['keys'] if c]
    after=[keys[c] for c in new['keys'] if c]
    if Counter(r['key_id'] for r in before)!=Counter(r['key_id'] for r in after):
        raise ValueError('키 모델 변경은 발동 조건 재검증 필요')
    if any(KEY_CATALOG[k][0]==4 for k in old['fixed_key_ids']):
        raise ValueError('결합키가 있는 인형의 패널 재계산은 미지원')
    def vector(items):
        if any(r['panel_properties'] is None for r in items):
            raise ValueError('키 강화 능력치 미확인')
        return {k:sum((Fraction(r['panel_properties'][k]) for r in items),Fraction(0)) for k in ('2','3','5','9','10','29','30','32')}
    a,b=vector(before),vector(after)
    if any(a[k] or b[k] for k in ('2','3','5')) or any(a[k]!=b[k] for k in ('30','32')):
        raise ValueError('직접 공격 이외 키 패널 변화 미지원')
    metrics=(('attack','bonus_pp','29'),('crit_pp','direct','9'),('crit_damage_pp','direct','10'))
    for metric,section,code in metrics:
        if account_panel.calculated_combat_metric(did,metric)['status']!='calculated':
            raise ValueError('기존 계정 패널 미확정')
        val=next((r['value'] for r in account_panel.metric(did,metric)['rows'] if r['key']==(section,'keys')),None)
        # Existing key_terms adds 1 pp to each modeled field without a bond key.
        if val!=a[code]+1:
            raise ValueError('계정 패널 키 구성 요소 불일치')
    return [Fraction(0),b['29']-a['29'],b['9']-a['9'],b['10']-a['10']]


def _key_panel(pool, account_panel, did, old, new):
    return _panel_from_delta(account_panel, did, _key_panel_delta(pool, account_panel, did, old, new))


def compare_account_remolding_traits(bundle, *, account, pool_token, variants, shared_conditions=False):
    """Rank direct traits and verified same-model physical key panel swaps only."""
    pool=account_trait_pool(bundle,revision=account['revision'],doll_ids=account['doll_ids'])
    if pool_token!=pool['pool_token'] or set(account['confirm_equipment'])!=set(pool['doll_ids']):
        raise ValueError('원본 토큰 및 전체 기준 장비 확인 필요')
    if not isinstance(variants,list) or not 1<=len(variants)<=MAX_VARIANTS:
        raise ValueError('비교 후보 1~8개 필요')
    prepared=prepare_account_round_input(bundle,**account)
    events={r['unit_id']:r for r in prepared['scenario']['events'] if r['event']=='team_equipment_loadout'}
    converted=[]
    for variant in variants:
        _shape(variant,('id','assignments'))
        projected=_project(pool,variant['assignments'])
        assignments={r['doll_id']:r for r in variant['assignments']}
        loadouts,panel_changes=[],[]
        for u,r in enumerate(projected,1):
            did=r['doll_id']
            old=pool['baseline'][u-1]
            new=assignments[did]
            blockers=set(r['blocking_reasons'])-{'physical_keys_changed_requires_panel_and_trigger_validation'}
            if blockers:
                raise ValueError('현상 인자·비직접 특성 변경은 직접 피해 비교 불가')
            before=events[u]
            if Counter(old['keys'])!=Counter(new['keys']):
                if did not in account.get('account_panel_doll_ids',[]):
                    raise ValueError('실물 키 변경은 확인된 계정 계산 패널 필요')
                panel=_key_panel(pool,AccountPanel(account['panel_session']),did,old,new)
                current=next(x['panel'] for x in prepared['panel_coverage'] if x['doll_id']==did)
                if _panel(panel)!=_panel(current):
                    panel_changes.append(dict(unit_id=u,panel=panel,confirmed_no_overlap=True))
            if Counter(r['rolled_option_ids'])!=Counter(before['rolled_option_ids']) or any(x['unit_id']==u for x in panel_changes):
                loadouts.append(dict(unit_id=u,weapon_skill_id=before['weapon_skill_id'],set_skill_id=before['set_skill_id'],rolled_option_ids=r['rolled_option_ids']))
        if not loadouts:
            raise ValueError('직접 특성 또는 패널 변경 없는 비교 후보')
        candidate=dict(id=variant['id'],loadouts=loadouts)
        if panel_changes:
            candidate['panels']=panel_changes
        converted.append(candidate)
    return compare_team_loadouts(scenario=prepared['scenario'],variants=converted,shared_conditions=shared_conditions)
