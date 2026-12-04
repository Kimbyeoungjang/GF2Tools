"""Explicit core phenomenon receipts on the team clock, not activation inference."""
from copy import deepcopy
from decimal import Decimal

from gf2_account_import.doll_growth_catalog import core_models
from ..combat_phenomenon_capture import project_phenomenon_stages
from ..combat_phenomenon_effects import required_phenomenon_fields, resolve_phenomenon_hit
from ..combat_phenomenon_support import phenomenon_support_rules, resolve_phenomenon_support, replay_phenomenon_events
from ..phenomenon_reference import FACTORS
from .receipts import _int, _shape
from .buff_active_data import merge_debuff_observations

PHENOMENON_EVENTS = frozenset(('team_phenomenon_loadout', 'team_phenomenon_hit', 'team_phenomenon_event'))


class TeamPhenomena:
    def __init__(self, revision, roster):
        self.revision = revision
        self.roster = roster
        self.loadouts = {}
        self.hits = {}
        self.events = []
        self.event_results = []
        self.used_hits = set()

    def snapshot(self, u, target, allies, stability, *, exact_hp=None):
        members = {str(uid): list(self.loadouts.get(uid, [])) for uid in self.roster
                   if uid not in allies or allies[uid]['hp'] > 0}
        observed = {}
        if u in allies:
            observed['shielded'] = allies[u]['shield'] > 0
        if u in stability:
            observed['self_stability_positive'] = stability[u]['current'] > 0
        if target in stability:
            observed['target_stability_broken'] = stability[target]['broken']
        return dict(members=members, observed=observed, exact_hp=dict(exact_hp or {}),
                    own_stability={str(uid): row['current'] > 0 for uid,row in stability.items() if uid in self.roster},
                    half_hp={str(uid): row['hp'] * 2 <= row['max_hp'] for uid,row in allies.items()})

    def apply(self, e, turn, hit_ids, survival):
        kind, n = e['event'], e['occurrence']
        u = _int(e.get('unit_id'), 1, 1000000, '현상 인형')
        if u not in self.roster:
            raise ValueError('제대원 현상 필요')
        if kind == 'team_phenomenon_loadout':
            _shape(e, ('event', 'occurrence', 'unit_id', 'active_skill_ids'))
            if u in self.loadouts or hit_ids or self.events:
                raise ValueError('제대 첫 타격 및 현상 이벤트 전 1회 등록 필요')
            core = core_models().get(self.roster[u]['doll_id'])
            stages = project_phenomenon_stages(revision=self.revision, core_model_id=core,
                                               core_level=60, factor_levels=dict.fromkeys(FACTORS,999))
            allowed = set(stages['projected_active_skill_ids'])
            ids = e['active_skill_ids']
            if (not isinstance(ids, list) or len(ids)>6 or any(type(i) is not int or i not in allowed for i in ids)
                    or len(set(ids)) != len(ids)):
                raise ValueError('해당 인형 코어의 확인된 현상 ID만 등록 가능')
            self.loadouts[u] = list(ids)
            return dict(unit_id=u, active_skill_ids=list(ids))
        if not turn or u not in self.loadouts:
            raise ValueError('등록된 현상과 확인된 턴 필요')
        if kind == 'team_phenomenon_event':
            return self._event(e, turn, hit_ids, survival)
        _shape(e, ('event', 'occurrence', 'unit_id', 'hit_occurrence', 'state', 'own_states', 'receipts', 'confirmed_no_overlap') + (('derive_observed',) if 'derive_observed' in e else ()))
        h_id = _int(e['hit_occurrence'], 1, n-1, '현상 적용 타격')
        origin = hit_ids.get(h_id)
        if (origin is None or origin['turn'] != turn or origin['hit']['attacker_id'] != u or h_id in self.hits
                or e['confirmed_no_overlap'] is not True):
            raise ValueError('같은 턴의 미확인 타격 및 효과 중복 없음 확인 필요')
        snap = origin['phenomenon_snapshot']
        h = origin['hit']
        ids = self.loadouts[u]
        fields = required_phenomenon_fields(ids)
        derived = dict(snap['observed'], element=h['element'])
        state = e['state']
        debuff_evidence = {}
        if e.get('derive_observed') is True:
            state, debuff_evidence = merge_debuff_observations(state, fields, origin.get('reviewed_debuff_evidence', {}))
        hp = {k:v for k,v in snap.get('exact_hp', {}).items() if k in fields}
        if isinstance(state, dict):
            for k,v in hp.items():
                if k in state and (type(state[k]) is not int or state[k] != v):
                    raise ValueError('현상 타격 시점 체력 관측 불일치')
            if e.get('derive_observed') is True:
                state = {k:v for k,v in state.items() if k not in hp}
                derived.update(hp)
        if not isinstance(state, dict) or set(state) != fields - derived.keys():
            raise ValueError('현상 타격 조건 입력 불일치')
        context = dict(state, **{k:v for k,v in derived.items() if k in fields})
        own_hit = resolve_phenomenon_hit(revision=self.revision, stacking_model='assume_additive',
                                         active_skill_ids=ids, state=context)
        own_states = deepcopy(e['own_states'])
        receipts = deepcopy(e['receipts'])
        if 'derive_observed' in e:
            if e['derive_observed'] is not True or not isinstance(own_states, dict) or not isinstance(receipts, list):
                raise ValueError('관측 상태 자동 연결 true 필요')
            rules = phenomenon_support_rules()
            for uid, active in snap['members'].items():
                fields = {rules[i]['field'] for i in active if i in rules and rules[i]['scope']=='own' and rules[i]['field'] is not None}
                values = own_states.setdefault(uid, {})
                if not isinstance(values, dict):
                    raise ValueError('현상 제공자 상태 형식 오류')
                if 'self_stability_positive' in fields and uid in snap['own_stability']:
                    v = snap['own_stability'][uid]
                    if 'self_stability_positive' in values and values['self_stability_positive'] is not v:
                        raise ValueError('현상 제공자의 안정 지수 관측 불일치')
                    values['self_stability_positive'] = v
            for rec in receipts:
                if not isinstance(rec,dict) or type(rec.get('skill_id')) is not int or not isinstance(rec.get('recipient'),str) or not isinstance(rec.get('state'),dict):
                    raise ValueError('현상 수신 기록 입력 오류')
                rule = rules.get(rec['skill_id'], {})
                target = rec['recipient']
                if rule.get('field') == 'hp_at_most_half' and target in snap['half_hp']:
                    v = snap['half_hp'][target]
                    if 'hp_at_most_half' in rec['state'] and rec['state']['hp_at_most_half'] is not v:
                        raise ValueError('현상 수신자의 체력 관측 불일치')
                    rec['state']['hp_at_most_half'] = v
        support = resolve_phenomenon_support(revision=self.revision, members=snap['members'],
                                              own_states=own_states, receipts=receipts)
        for uid, values in own_states.items():
            if 'self_stability_positive' in values and uid in snap['own_stability'] and values['self_stability_positive'] is not snap['own_stability'][uid]:
                raise ValueError('현상 제공자의 안정 지수 관측 불일치')
        for rec in receipts:
            target = rec['recipient']
            if 'hp_at_most_half' in rec['state'] and target in snap['half_hp'] and rec['state']['hp_at_most_half'] is not snap['half_hp'][target]:
                raise ValueError('현상 수신자의 체력 관측 불일치')
        # All receivers are resolved together for provider limits. Only the
        # attacker's outgoing effects enter this hit; panel/defensive effects remain nominal.
        for row in support['members'][str(u)]['own']:
            rule = phenomenon_support_rules()[row['skill_id']]
            f = rule.get('field')
            if f in derived and own_states[str(u)][f] is not derived[f]:
                raise ValueError('현상 고유 조건과 타격 시점 관측 불일치')
        effects = {k:own_hit[k] for k in ('damage_bonus_percent','crit_damage_bonus_pp')}
        ignore = Decimal(0)
        applied, nominal = [], []
        for row in support['members'][str(u)]['received']:
            ch = row['channel']
            if row['skill_id'] == 40010380 and row['active'] and h['element'] != 'physical':
                raise ValueError('물리 탄도 현상과 타격 속성 불일치')
            if row['active'] and ch in ('damage_bonus_percent', f"{h['element']}_damage_bonus_percent"):
                effects['damage_bonus_percent'] += row['percent']
                applied.append(row)
            elif row['active'] and ch == 'defense_ignore_percent':
                ignore += row['percent']
                applied.append(row)
            else:
                nominal.append(row)
        record = dict(unit_id=u, hit_occurrence=h_id, state=context, own_hit=own_hit,
                      support=support, applied_receipts=applied, unapplied_receipts=nominal,
                      applied_effects=effects, defense_ignore_percent=ignore, confirmed_no_overlap=True)
        if debuff_evidence:
            record['reviewed_debuff_evidence'] = deepcopy(debuff_evidence)
        self.hits[h_id] = record
        return deepcopy(record)

    def _event(self, e, turn, hit_ids, survival):
        u, sid = e['unit_id'], e.get('skill_id')
        rules = phenomenon_support_rules()
        if type(sid) is not int or sid not in self.loadouts[u] or rules.get(sid,{}).get('scope') != 'event':
            raise ValueError('등록된 이벤트 현상 필요')
        kind = rules[sid]['event']
        common = ('event','occurrence','unit_id','skill_id','target_id')
        target = _int(e.get('target_id'),1,1000000,'현상 대상')
        if u in survival.allies and survival.allies[u]['hp'] == 0:
            raise ValueError('관측된 사망 제공자 현상 미지원')
        row = dict(event=kind, turn=turn, actor=str(u), skill_id=sid, target=str(target))
        h_id = None
        if kind == 'critical_stability':
            _shape(e, common+('hit_occurrence','critical_confirmed'))
            h_id = _int(e['hit_occurrence'],1,e['occurrence']-1,'원인 타격')
            origin = hit_ids.get(h_id)
            if (e['critical_confirmed'] is not True or origin is None or origin['turn'] != turn or h_id in self.used_hits
                    or origin['hit']['attacker_id'] != u or origin['hit']['target_id'] != target):
                raise ValueError('동일 턴의 확인된 치명 원인 타격 필요')
        else:
            _shape(e, common+('lethal_prevention_confirmed',))
            if e['lethal_prevention_confirmed'] is not True or target not in survival.allies:
                raise ValueError('치명상 방지 및 대상 최대 체력 관측 필요')
            row['target_max_hp'] = survival.allies[target]['max_hp']
        members = {str(uid):self.loadouts.get(uid,[]) for uid in self.roster}
        result = replay_phenomenon_events(revision=self.revision,members=members,events=self.events+[row])['events'][-1]
        self.events.append(row)
        if h_id is not None:
            self.used_hits.add(h_id)
        receipt = dict(result, occurrence=e['occurrence'], hit_occurrence=h_id)
        self.event_results.append(receipt)
        return deepcopy(receipt)

    def damage_receipts(self, hit_ids):
        for n, origin in hit_ids.items():
            if origin['hit']['attacker_id'] in self.loadouts and n not in self.hits:
                raise ValueError('등록된 현상 인형의 모든 타격에 확인 필요')
        return {hit_ids[n]['index']: row for n,row in self.hits.items()}

    def result(self):
        return dict(team_phenomenon_loadouts=deepcopy(self.loadouts), team_phenomenon_event_receipts=deepcopy(self.event_results))
