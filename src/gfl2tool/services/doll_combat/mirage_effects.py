"""Reviewed Colphne spawn-effect observations and Mityl nominal title scalars.

Tracks one provider only. No damage multiplication, spatial inference, or automatic consumption.
"""
from .receipts import _int, _shape


SPAWN_EFFECTS = {1084084111: (2, 108408411, 'behit_damage'),
                 1084084131: (5, 108408413, 'hit_damage')}


def mityl_title_components(tier):
    _int(tier, 1, 3, '타이틀 단계')
    return dict(crit_permille=200, crit_mult_permille=200 if tier >= 2 else 0,
                water_damage_per_other_ally_permille=50 if tier == 3 else 0,
                water_damage_cap_permille=400 if tier == 3 else 0,
                water_tile_nominal_turns=2 if tier >= 2 else None,
                automatic_activation_confirmed=False)


class MirageEffects:
    def __init__(self, doll_id, rank):
        self.doll_id = doll_id
        self.rank = rank
        self.stacks = {}
        self.grants = set()

    def apply(self, event, instances, turn):
        kind = event['event']
        common = ('event', 'occurrence', 'buff_id', 'recipient_id', 'observed_stacks', 'activation_observed')
        _shape(event, common + (('instance_id', 'skill_id', 'distance') if kind == 'spawn_effect' else ()))
        bid = _int(event['buff_id'], 1, 10**12, '버프 ID')
        recipient = _int(event['recipient_id'], 1, 1000000, '버프 대상')
        if self.doll_id != 1084 or bid not in SPAWN_EFFECTS or event['activation_observed'] is not True:
            raise ValueError('검토된 분신 효과 관측 필요')
        rank, skill, prop = SPAWN_EFFECTS[bid]
        if self.rank < rank:
            raise ValueError('분신 효과 돌파 불일치')
        key = (bid, recipient)
        before = self.stacks.get(key, 0)
        observed = _int(event['observed_stacks'], 0, 3, '관측 스택')
        if kind == 'spawn_effect':
            uid = _int(event['instance_id'], 1, 1000000, '분신 ID')
            row = instances.get(uid)
            distance = _int(event['distance'], 0, 6, '관측 거리')
            grant = (uid, bid, recipient)
            if (not row or not row['active'] or row['spawn_turn'] != turn or grant in self.grants
                    or type(event['skill_id']) is not int or event['skill_id'] != skill):
                raise ValueError('동일 턴의 활성 분신 생성 효과 관측 필요')
            if observed != min(3, before+1):
                raise ValueError('분신 효과 부여 스택 불일치')
            self.grants.add(grant)
            detail = dict(instance_id=uid, distance=distance, source_skill_id=skill)
        else:
            if before == 0 or observed != before-1:
                raise ValueError('분신 효과 소비 스택 불일치')
            detail = {}
        self.stacks[key] = observed
        return dict(buff_id=bid, recipient_id=recipient, previous_stacks=before, observed_stacks=observed,
                    property=prop, raw_scalar_per_stack_permille=-150,
                    automatic_activation_confirmed=False, **detail)

    def snapshot(self):
        return [dict(buff_id=bid, recipient_id=recipient, observed_stacks=stacks,
                     property=SPAWN_EFFECTS[bid][2], raw_scalar_per_stack_permille=-150)
                for (bid, recipient), stacks in sorted(self.stacks.items())]
