"""Observed leap summon and per-target Wet ledger; no inferred activation."""
from fractions import Fraction

from .receipts import _shape, _int
from .springfield_talis import _id
from .springfield_overflow import _amount


class EagleLedger:
    def __init__(self, keys, allies):
        self.keys = keys
        self.allies = allies
        self.active = None
        self.health = None
        self.seen = set()
        self.wet = {}
        self.triggers = set()
        self.gains = set()
        self.casts = set()
        self.bonus_hits = set()

    def process(self, e, action, direct_skill, ultimate, last_action, rows, talis):
        kind = e['event']
        if 921047 not in self.keys or e.get('isolated_observed') is not True:
            raise ValueError('도약키 장착 및 격리 관측 필요')
        instance = _id(e.get('instance_id'))
        if kind == 'eagle_summon':
            _shape(e, ('event','occurrence','instance_id','action_id','summon_id','isolated_observed'))
            if self.active is not None or instance in self.seen or action is None or _id(e['action_id']) != action or direct_skill != ultimate or action in self.casts or type(e['summon_id']) is not int or e['summon_id'] != 10470908:
                raise ValueError('결전기 이후 추가 소환 관측 필요')
            self.active = instance
            self.health = None
            self.seen.add(instance)
            self.casts.add(action)
            return dict(summon_id=10470908, nominal_summon_damage_bonus_permille=500)
        if self.active != instance:
            raise ValueError('활성 추가 소환물 필요')
        if kind == 'eagle_remove':
            _shape(e, ('event','occurrence','instance_id','isolated_observed'))
            self.active = None
            self.health = None
            # Removal does not prove target marks were removed.
            return dict(wet_removal_inferred=False)
        if kind == 'eagle_hp_state':
            _shape(e, ('event','occurrence','instance_id','hp_before','max_hp_before','hp_after','max_hp_after','isolated_observed'))
            if self.health is None:
                if e['hp_before'] is not None or e['max_hp_before'] is not None:
                    raise ValueError('초기 소환물 체력 관측 필요')
            elif self.health[0] == 0 or self.health != (_amount(e['hp_before'],'소환물 체력 전'), _amount(e['max_hp_before'],'소환물 최대 체력 전',True)):
                raise ValueError('소환물 체력 원장 불연속 또는 사망')
            after = _amount(e['hp_after'],'소환물 체력 후')
            maximum = _amount(e['max_hp_after'],'소환물 최대 체력 후',True)
            if after > maximum:
                raise ValueError('소환물 최대 체력 초과')
            self.health = (after, maximum)
            return dict(hp=str(after), max_hp=str(maximum), alive=after>0)
        if self.health is not None and self.health[0] == 0:
            raise ValueError('사망 소환물 효과 미지원')
        if kind == 'eagle_summon_bonus':
            _shape(e, ('event','occurrence','instance_id','source_instance_id','hit_id','source_kind','base_damage','observed_damage','isolated_observed'))
            source = _id(e['source_instance_id'])
            hit = _id(e['hit_id'])
            mode = e['source_kind']
            if mode not in ('eagle','allied_summon') or (source == instance) != (mode == 'eagle') or (source,hit) in self.bonus_hits:
                raise ValueError('소환물 지원 관측 중복 또는 출처 오류')
            base = _amount(e['base_damage'],'지원 전 피해')
            observed = _amount(e['observed_damage'],'지원 후 피해')
            candidate = base*Fraction(3,2)
            self.bonus_hits.add((source,hit))
            return dict(source_instance_id=source, hit_id=hit, source_kind=mode, exact_base_damage=str(base), exact_isolated_bonus_candidate=str(candidate), exact_candidate_error=str(observed-candidate), nominal_summon_damage_bonus_permille=500, source_identity_verified=mode=='eagle', damage_scoring=False)
        target = _id(e.get('target_id'))
        if target in self.allies:
            raise ValueError('적 대상 필요')
        before = _int(e.get('wet_before'),0,99,'젖음 전')
        after = _int(e.get('wet_after'),0,99,'젖음 후')
        if target in self.wet and self.wet[target] != before:
            raise ValueError('젖음 원장 불연속')
        if kind == 'eagle_wet':
            _shape(e, ('event','occurrence','instance_id','target_id','wet_before','wet_after','source_kind','source_instance_id','hit_id','element','isolated_observed'))
            source = _id(e['source_instance_id'])
            hit = _id(e['hit_id'])
            mode = e['source_kind']
            if source == instance or e['element'] != 'water' or mode not in ('talis','allied_summon') or (mode,source,hit,target) in self.gains or after != min(99,before+1):
                raise ValueError('젖음 획득 조건 불일치')
            if mode == 'talis':
                match = next((r['receipt'] for r in rows if r['event']=='talis' and r['occurrence']==hit),None)
                if match is None or match['event']!='attack' or match['active_instance_id']!=source or match['target_id']!=target:
                    raise ValueError('타리스 공격 참조 불일치')
            elif talis and source == talis['active_instance_id']:
                raise ValueError('타리스 공격은 관측 참조 필요')
            self.gains.add((mode,source,hit,target))
            self.wet[target] = after
            return dict(target_id=target, wet_before=before, wet_after=after, source_kind=mode, external_source_verified=mode=='talis')
        if kind == 'eagle_wet_sync':
            _shape(e, ('event','occurrence','instance_id','target_id','wet_before','wet_after','isolated_observed'))
            if after > before:
                raise ValueError('외부 젖음 증가 미지원')
            self.wet[target] = after
            return dict(target_id=target, wet_before=before, wet_after=after)
        if kind != 'eagle_peck':
            raise ValueError('검토되지 않은 추가 소환 이벤트')
        _shape(e, ('event','occurrence','instance_id','target_id','wet_before','wet_after','trigger','trigger_id','enemy_actor_id','eligible_enemies','complete_candidates_observed','summon_max_hp','damage_basis_observed','stability_before','stability_after','isolated_observed'))
        trigger = e['trigger']
        trigger_id = _id(e['trigger_id'])
        if trigger not in ('provider_end','enemy_end') or (trigger,trigger_id) in self.triggers or after != 0:
            raise ValueError('쪼기 발동 또는 젖음 소비 불일치')
        candidates = e['eligible_enemies']
        if trigger == 'provider_end':
            if e['enemy_actor_id'] is not None or action is not None or trigger_id != last_action or not rows or not any(r['event']=='action_end' and r.get('action_id')==trigger_id for r in rows) or e['complete_candidates_observed'] is not True or not isinstance(candidates,list) or not 1<=len(candidates)<=64:
                raise ValueError('행동 종료 및 최근접 적 후보 필요')
            distances = {}
            for candidate in candidates:
                _shape(candidate, ('target_id','distance'))
                enemy = _id(candidate['target_id'])
                if enemy in self.allies or enemy in distances:
                    raise ValueError('적 후보 중복')
                distances[enemy] = _int(candidate['distance'],0,1000000,'소환물 거리')
            if target not in distances or distances[target]!=min(distances.values()):
                raise ValueError('최근접 대상 불일치')
        elif _id(e['enemy_actor_id']) != target or candidates is not None or e['complete_candidates_observed'] is not False:
            raise ValueError('적 행동 종료는 해당 적 관측만 사용')
        tracked = bool(talis and talis['active_instance_id'] is not None and talis['tracked_target_id']==target)
        rate = (800 if tracked else 500)+50*before
        maximum = _amount(e['summon_max_hp'],'소환물 최대 체력',True)
        if self.health is not None and maximum != self.health[1]:
            raise ValueError('쪼기 소환물 최대 체력 원장 불일치')
        basis = maximum*Fraction(rate,1000)
        observed = None if e['damage_basis_observed'] is None else _amount(e['damage_basis_observed'],'관측 기초값')
        sb = _int(e['stability_before'],0,1000000,'안정 전')
        sa = _int(e['stability_after'],0,sb,'안정 후')
        self.triggers.add((trigger,trigger_id))
        self.wet[target] = after
        return dict(target_id=target, trigger=trigger, trigger_id=trigger_id, tracked=tracked, wet_consumed=before, coefficient_permille=rate, exact_nominal_damage_basis=str(basis), exact_damage_basis_error=None if observed is None else str(observed-basis), nominal_summon_damage_bonus_permille=500, exact_isolated_bonus_candidate=str(basis*Fraction(3,2)), nominal_stability_damage=2, observed_stability_damage=sb-sa, stability_candidate_error=sb-sa-min(sb,2), automatic_activation=False)

    def snapshot(self):
        return dict(active_instance_id=self.active, health=None if self.health is None else dict(hp=str(self.health[0]), max_hp=str(self.health[1])), wet_by_target={str(k):v for k,v in self.wet.items()}, automatic_activation=False, automatic_expiry=False, damage_scoring=False)
