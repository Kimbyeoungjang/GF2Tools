"""Observed pair checkpoints; no inferred durations or cross-engine clock."""
from copy import deepcopy
from fractions import Fraction


def _shield(state):
    if state is None:
        return None
    return dict(buff_id=state['buff_id'], amount=str(Fraction(state['amount'])))


class PairClock:
    def __init__(self, owner, keys, vitals, bridge, ultimate, cycle, thorn):
        self.owner, self.keys = owner, sorted(keys)
        self.vitals, self.bridge, self.ultimate, self.cycle, self.thorn = vitals, bridge, ultimate, cycle, thorn
        self.initial = self.snapshot(0)
        self.current = self.initial
        self.changes = {}

    def snapshot(self, turn):
        v, b, u, c, t = self.vitals, self.bridge, self.ultimate, self.cycle, self.thorn
        summon = t.summons.get(t.active)
        resources = dict(makiatto=dict(unit_id=self.owner, key_ids=self.keys,
            points=v.points if v else None, point_cap=v.cap if v else None),
            alva=dict(unit_id=b.identity[0] if b.identity else None,
                rank=b.identity[1] if b.identity else None, points=u.points, point_cap=u.cap,
                stacks=c.stacks, stack_cap=c.cap, key_ids=sorted(c.keys) if c.stacks is not None else None,
                attack_stacks=c.attack_stacks, counters_this_turn=sum(r['turn']==turn for r in b.counters) if b.identity else None))
        effects = dict(makiatto_own_shield=None if v is None else dict(amount=str(Fraction(v.shield)), effect_observed=v.effect),
                       recipient_frost=_shield(b.shield), provider_frost=_shield(b.own_shield),
                       active_thorn=None if summon is None else {k:summon[k] for k in ('summon_id','tile_id','spawn_turn','nominal_duration')},
                       thorn_lifecycle_observed=bool(t.summons),
                       thorn_shields=sorted(({k:s[k] for k in ('target_id','remaining','absorbed','broken','followup_used')}
                           for s in t.shields.values()), key=lambda s:tuple(s.values())))
        return dict(resources=resources, effects=effects)

    def observe(self, occurrence, turn):
        after = self.snapshot(turn)
        if after != self.current:
            self.changes[occurrence] = after
            self.current = after

    def result(self, rows):
        # Ice observations were validated by the complete independent ice replay.
        # Empty observed target state is distinct from an unobserved target.
        states = {}
        current = self.initial
        checkpoints = [dict(occurrence=0, turn=0, event='initial', resources=current['resources'],
                            active_buffs=[], pair_effects=current['effects'])]
        for row in rows:
            n = row['occurrence']
            ice = row.get('ice_receipt', {})
            ice_changed = 'after' in ice and states.get(ice['target_id']) != ice['after']
            if ice_changed:
                states[ice['target_id']] = deepcopy(ice['after'])
            if n in self.changes:
                current = self.changes[n]
            if n in self.changes or ice_changed or row['event']=='turn_start':
                checkpoints.append(dict(occurrence=n, turn=row['turn'], event=row['event'], resources=current['resources'],
                    active_buffs=[dict(target_id=k, buffs=states[k]) for k in sorted(states)], pair_effects=current['effects']))
        return dict(available=True, checkpoints=checkpoints, final_context_occurrence=checkpoints[-1]['occurrence'],
                    full_state_confirmed=False, automatic_tick=False,
                    scope='Observed pair state before source event; delayed damage receipts refer to activation. Same-event changes, unobserved buffs, cooldowns, actual equipment and automatic expiry are not inferred.')


def bind_pair_context(context, hits):
    # The source event is activation, not the later damage confirmation.
    checkpoints = context['checkpoints']
    for hit in hits:
        hit['pre_event_context_occurrence'] = max(c['occurrence'] for c in checkpoints if c['occurrence'] < hit['source_occurrence'])
    return context
