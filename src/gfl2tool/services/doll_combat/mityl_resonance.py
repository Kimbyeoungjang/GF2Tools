"""Explicit fitting-resonance cast observations and isolated damage comparison."""
from decimal import Decimal, localcontext

from .receipts import _int, _shape
from .mirage_effects import mityl_title_components
from ..combat_formula_research import _number, research_damage_scenario

FITTING_BUFF = 107708331
FITTING_COMMAND = 10770823


class ResonanceObservations:
    def __init__(self, rank):
        self.rank = rank
        self.casts = {}
        self.stacks = {}
        self.latest_cast = {}

    def hit(self, event, turn):
        if 'cast_id' not in event:
            return
        cast = _int(event['cast_id'], 1, 1000000, '공명 시전 ID')
        uid = event['instance_id']
        identity = (uid, turn, event['trigger'])
        if cast in self.casts and self.latest_cast.get(uid) != cast:
            raise ValueError('이전 공명 시전의 추가 타격 관측 불가')
        row = self.casts.setdefault(cast, dict(identity=identity, hits=[], targets=set(), closed=False))
        if row['identity'] != identity or row['closed'] or event['target_id'] in row['targets']:
            raise ValueError('공명 시전의 소유자·턴·대상 중복 또는 종료 불일치')
        self.latest_cast[uid] = cast
        row['targets'].add(event['target_id'])
        row['hits'].append(event['occurrence'])

    def amplify(self, event, turn):
        _shape(event, ('event', 'occurrence', 'instance_id', 'cast_id', 'buff_id', 'command_buff_id',
                       'previous_stacks', 'observed_stacks', 'cast_complete_observed'))
        cast = _int(event['cast_id'], 1, 1000000, '공명 시전 ID')
        uid = _int(event['instance_id'], 1, 1000000, '호영 ID')
        row = self.casts.get(cast)
        if (self.rank != 6 or event['cast_complete_observed'] is not True or
                type(event['buff_id']) is not int or event['buff_id'] != FITTING_BUFF or
                type(event['command_buff_id']) is not int or event['command_buff_id'] != FITTING_COMMAND or
                not row or row['identity'][:2] != (uid, turn) or row['closed'] or self.latest_cast.get(uid) != cast):
            raise ValueError('6돌 동일 턴 호영의 완료된 공명 시전 관측 필요')
        before = _int(event['previous_stacks'], 0, 6, '부여 전 증폭')
        after = _int(event['observed_stacks'], 0, 6, '부여 후 증폭')
        if self.stacks.get(uid, before) != before or after != min(6, before+1):
            raise ValueError('피팅 증폭 관측 스택 불일치')
        row['closed'] = True
        self.stacks[uid] = after
        return dict(instance_id=uid, cast_id=cast, cause_hit_occurrences=list(row['hits']),
                    previous_stacks=before, observed_stacks=after, raw_damage_bonus_permille=150*after,
                    inheritance_confirmed=False)

    def compare(self, event, tier, coefficient):
        ctx = event['damage_context']
        _shape(ctx, ('title_tier', 'other_ally_count', 'amplification_stacks', 'crit_rate', 'crit_damage',
                     'other_damage_bonus_percent', 'target_defense', 'weakness_count', 'cover_multiplier',
                     'confirmed_exclusive_inputs'))
        if ctx['confirmed_exclusive_inputs'] is not True or _int(ctx['title_tier'], 1, 3, '관측 타이틀') != tier:
            raise ValueError('타이틀 관측 및 중복 없는 능력치 입력 필요')
        stacks = _int(ctx['amplification_stacks'], 0, 6 if self.rank == 6 else 0, '관측 증폭')
        uid = event['instance_id']
        if self.stacks.get(uid, stacks) != stacks:
            raise ValueError('피팅 증폭의 직전 관측 불일치')
        allies = _int(ctx['other_ally_count'], 0, 1000, '관측 다른 아군 수')
        title = mityl_title_components(tier)
        if type(event['reference_count']) is not int or event['reference_count'] != int(self.rank >= 1):
            raise ValueError('돌파별 공명 계수와 관측 참조값 불일치')
        water = min(title['water_damage_cap_permille'], allies*title['water_damage_per_other_ally_permille'])
        with localcontext() as decimal_context:
            decimal_context.prec = 256
            base_crit = _number(ctx['crit_rate'], '타이틀 제외 치명률')
            base_crit_damage = _number(ctx['crit_damage'], '타이틀 제외 치명피해')
            other = _number(ctx['other_damage_bonus_percent'], '타이틀 및 증폭 제외 피해 증가')
            common = dict(final_attack=event['attack'], target_defense=ctx['target_defense'],
                          skill_multiplier=Decimal(coefficient.numerator)/Decimal(coefficient.denominator)/1000,
                          weakness_count=ctx['weakness_count'], cover_multiplier=ctx['cover_multiplier'])
            base = research_damage_scenario(**common, crit_rate_percent=base_crit,
                                            crit_damage_percent=base_crit_damage, damage_bonus_percent=other)
            modified = research_damage_scenario(**common, crit_rate_percent=base_crit+Decimal(title['crit_permille'])/10,
                crit_damage_percent=base_crit_damage+Decimal(title['crit_mult_permille'])/10,
                damage_bonus_percent=other+Decimal(water+stacks*150)/10)
        self.stacks[uid] = stacks
        keys = ('normal_hit', 'critical_hit', 'expected_damage')
        return dict(model_status='community_research_only', damage_scoring=False, title_tier=tier,
                    observed_amplification_stacks=stacks, title_water_bonus_permille=water,
                    amplification_bonus_permille=150*stacks,
                    without_title_and_amplification={k:base[k] for k in keys},
                    with_title_and_amplification={k:modified[k] for k in keys})
