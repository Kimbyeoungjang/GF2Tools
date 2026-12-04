"""Explicit key-variant damage and follow-up command comparisons for Makiatto."""
from decimal import Decimal, localcontext
from .receipts import _shape, _int, _bool, _events
from ..combat_scenarios import _panel, _hit, _EFFECTS
from ..combat_formula_research import _number
from .sentinel_makiatto import direct_effects

# Literal wrapper-to-child links, not a choice of runtime path.
PRO_CALLBACKS = {10340711: (103407111, 103407112), 10340712: (103407121,)}
PRO_GRANTS = {103407111: (330101, 1, 1), 103407112: (330101, 2, 1), 103407121: (330102, 2, 2)}


def pro_observations(module, allowed, state, rank):
    _shape(state, ('key_ids', 'events'))
    keys = state['key_ids']
    if (not isinstance(keys, list) or any(type(k) is not int for k in keys)
            or len(keys) != len(set(keys)) or not set(keys) <= {203401,203403,921034,92103401}):
        raise ValueError('검토된 프로의 수단 키 목록 필요')
    base = 10340701 if rank < 4 else 10340702
    key_variant = 203403 in keys
    variant = base+10 if key_variant else base
    casts, grants, rows, seen = {}, {}, [], set()
    for e in _events(state['events']):
        n, kind = e['occurrence'], e.get('event')
        common = ('event','occurrence')
        row = dict(event=kind, occurrence=n)
        if kind == 'pro_hit':
            _shape(e, common+('skill_id','target_id','panel','target_defense','weakness_count','cover_multiplier','effects','direct_effects','observed_critical','damage_offered'))
            if _int(e['skill_id'],1,10**10,'치환 스킬') != variant or base not in allowed:
                raise ValueError('현재 돌파 및 고유키에 맞는 프로의 수단 필요')
            target = _int(e['target_id'],1,1000000,'관측 대상')
            panel = _panel(e['panel'])
            _shape(e['effects'], _EFFECTS)
            if _number(e['effects']['fixed_damage'],'고정 피해') != 0:
                raise ValueError('별도 고정 피해 제외 필요')
            observed = _int(e['damage_offered'],0,10**12,'관측 피해')
            critical = _bool(e['observed_critical'])
            spec = e['direct_effects']
            # Same literal attack coefficient as the ordinary Pro; never substitute a cast.
            if not isinstance(spec, dict) or spec.get('previous_stack_hit') is not None:
                raise ValueError('독립 공격의 사전 스택 관측 필요')
            proof = direct_effects(spec,rank,dict(selection=dict(rank=rank,skill_id=base),element='physical',attack_type='single',weakness_count=e['weakness_count']),keys,[],n,1)
            with localcontext() as ctx:
                ctx.prec = 256
                original = dict(target_defense=e['target_defense'],weakness_count=e['weakness_count'],cover_multiplier=e['cover_multiplier'],skill_multiplier=Decimal('1.3'))
                effects = {k:_number(v,k) for k,v in e['effects'].items()}
                before = _hit(panel,original,effects)
                projected = dict(effects)
                for field, source in [('attack_buff_percent','attack_bonus_permille'),('crit_rate_bonus_pp','crit_rate_bonus_permille'),('crit_damage_bonus_pp','crit_damage_bonus_permille'),('damage_bonus_percent','damage_bonus_permille')]:
                    projected[field] += Decimal(proof[source])/10
                revised = dict(original,target_defense=_number(e['target_defense'],'대상 방어력')*(1000-proof['defense_ignore_permille'])/1000)
                after = _hit(panel,revised,projected)
            branch = 'critical_hit' if critical else 'normal_hit'
            casts[n] = target
            row.update(skill_id=variant, key_variant=key_variant, base_coefficient_reference=base, coefficient_permille=1300,target_id=target,
                       nominal_stability_damage=2,proof=proof,before=before,after=after,damage_offered=observed,
                       observed_minus_nominal=observed-after[branch],observed_critical=critical)
        elif kind == 'callback_observed':
            if not key_variant:
                raise ValueError('고유키 후속 효과에는 203403 장착 필요')
            _shape(e,common+('cast_occurrence','wrapper_buff_id','child_buff_id','isolation_observed'))
            ref = _int(e['cast_occurrence'],1,n-1,'이전 치환 공격')
            wrapper = _int(e['wrapper_buff_id'],1,10**10,'원시 래퍼')
            child = _int(e['child_buff_id'],1,10**10,'후속 버프')
            isolated = _bool(e['isolation_observed'])
            if ref not in casts or child not in PRO_CALLBACKS.get(wrapper,()) or (ref,child) in seen:
                raise ValueError('중복되지 않은 원시 후속 명령 관측 필요')
            grants[ref,child] = n
            seen.add((ref,child))
            row.update(cast_occurrence=ref,wrapper_buff_id=wrapper,child_buff_id=child,isolation_observed=isolated,
                       raw_cast_wrapper_matches=wrapper==10340711,display_rank_child_matches=child==(103407111 if rank<4 else 103407121),
                       grant_occurrence=n)
        elif kind == 'slow_grant_observed':
            if not key_variant:
                raise ValueError('고유키 후속 효과에는 203403 장착 필요')
            _shape(e,common+('cast_occurrence','child_buff_id','grant_occurrence','target_id','attack_kind','attack_skill_id','attack_count','buff_id','stacks_granted','duration_turns','active_before_observed'))
            ref = _int(e['cast_occurrence'],1,n-1,'이전 치환 공격')
            child = _int(e['child_buff_id'],1,10**10,'후속 버프')
            g = _int(e['grant_occurrence'],1,n-1,'후속 부여 관측')
            if grants.get((ref,child)) != g or not _bool(e['active_before_observed']):
                raise ValueError('활성 미사용 후속 버프 필요')
            kind_attack = e['attack_kind']
            sid = _int(e['attack_skill_id'],1,10**10,'후속 공격')
            chain = 10340501 if rank==0 else 10340502
            if 203401 in keys:
                chain += 10
            if kind_attack != 'active' or sid not in (10340101,variant,chain):
                raise ValueError('검토된 액티브 공격 관측 필요')
            target = _int(e['target_id'],1,1000000,'후속 공격 대상')
            count = _int(e['attack_count'],1,2,'공격 횟수')
            if count==2 and (rank==0 or sid!=chain):
                raise ValueError('검토된 연속 공격 필요')
            buff, stacks, duration = PRO_GRANTS[child]
            observed_buff = _int(e['buff_id'],1,10**10,'관측 응고 ID')
            observed_stacks = _int(e['stacks_granted'],0,2,'관측 부여량')
            observed_duration = _int(e['duration_turns'],0,10,'관측 지속')
            del grants[ref,child]
            row.update(cast_occurrence=ref,grant_occurrence=g,child_buff_id=child,target_id=target,
                       attack_skill_id=sid,raw_buff_id=buff,raw_grant_stacks=stacks,raw_buff_duration=duration,
                       raw_matches=(observed_buff,observed_stacks,observed_duration)==(buff,stacks,duration),
                       displayed_grant_stacks=count,displayed_duration_turns=1,
                       display_matches=observed_buff in (330101,330102) and observed_stacks==count and observed_duration==1,
                       trigger_predicate_confirmed=False)
        else:
            raise ValueError('검토되지 않은 후속 관측 이벤트')
        rows.append(row)
    return dict(observations=rows,automatic_activation=False,damage_scoring=False,inheritance_confirmed=False)
