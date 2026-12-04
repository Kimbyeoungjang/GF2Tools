"""Compact state checkpoints on the validated sequence clock.

Only explicit replay changes are captured. Absence of an enrolled resource or
active buff observation is not evidence of absence in the game.
"""
from copy import deepcopy


def resource_snapshot(general, tololo, qiongjiu):
    return dict(general={u: dict(points=s['remaining_points'], point_cap=s['point_cap'],
                                 cooldowns=deepcopy(s['cooldowns'])) for u,s in general.items()},
                tololo={u: {k:s[k] for k in ('points','point_cap','stacks','extra_action_pending')}
                        for u,s in tololo.items()},
                qiongjiu={u: dict(limit=s['limit'], used=s['used'], turn=s['turn'],
                                   nominal_point_gain=s['nominal_point_gain']) for u,s in qiongjiu.items()})


class ResourceClock:
    def __init__(self, general, tololo, qiongjiu):
        self.initial = resource_snapshot(general,tololo,qiongjiu)
        self.current = self.initial
        self.changes = []

    def observe(self, occurrence, turn, event, general, tololo, qiongjiu):
        after = resource_snapshot(general,tololo,qiongjiu)
        if after != self.current:
            self.changes.append(dict(occurrence=occurrence,turn=turn,event=event,after=after))
            self.current = after

    def result(self):
        return dict(initial=self.initial,changes=self.changes,final=self.current)


def _buff_state(recipient, buff, state):
    # Retain the source and explicit tick/stack counts; omit occurrence-based
    # lineage from cohort comparison so inserted damage receipts do not split it.
    return dict(recipient_id=recipient,buff_id=buff,**{k:state[k] for k in
        ('source_unit_id','source_doll_id','source_rank','root_skill_id','source_skill_id',
         'command_index','stacks','remaining_confirmed_ticks') if k in state})


def sequence_context(state, hits):
    resource_clock = state['observed_resource_clock']
    changes = {r['occurrence']:r for r in resource_clock['changes']}
    active = {}
    resources = resource_clock['initial']
    checkpoints = [dict(occurrence=0,turn=0,event='initial',resources=resources,active_buffs=[])]
    hit_occurrences = {r['occurrence'] for r in hits}
    before = {}
    turn = 0
    for row in state['trace']:
        n = row['occurrence']
        if n in hit_occurrences:
            before[n] = checkpoints[-1]['occurrence']
        if row['event']=='confirmed_turn_start':
            turn = row['turn']
        buff_changes = row.get('buff_changes',[])
        for change in buff_changes:
            key = change['recipient_id'], change['buff_id']
            if change['after'] is None:
                active.pop(key,None)
            else:
                active[key] = _buff_state(*key,change['after'])
        if n in changes:
            resources = changes[n]['after']
        if buff_changes or n in changes or row['event']=='confirmed_turn_start':
            checkpoints.append(dict(occurrence=n,turn=turn,event=row['event'],resources=resources,
                                    active_buffs=[active[k] for k in sorted(active)],
                                    buff_changes=deepcopy(buff_changes)))
    for hit in hits:
        hit['pre_event_context_occurrence'] = before[hit['occurrence']]
    return dict(available=True,checkpoints=checkpoints,final_context_occurrence=checkpoints[-1]['occurrence'],
                full_state_confirmed=False, automatic_tick=False,
                scope='State immediately before each recorded event; intra-event ordering, unobserved buffs, actual equipment and automatic turns are not inferred.')


def _freeze(value):
    if isinstance(value,dict):
        return tuple((k,_freeze(v)) for k,v in sorted(value.items()))
    if isinstance(value,list):
        return tuple(_freeze(v) for v in value)
    return value


def context_signature(report):
    context = report['observed_context']
    if not context['available']:
        return None
    points = {c['occurrence']:c for c in context['checkpoints']}
    # Compare state, not the raw event number. Earlier loss observations may
    # shift event numbers without changing the pre-event resource/buff state.
    return tuple(_freeze({k:points[h['pre_event_context_occurrence']][k] for k in ('resources','active_buffs','pair_effects','springfield_effects','tololo_starlight','tololo_cooldowns','klukai_effects','mechty_cycle') if k in points[h['pre_event_context_occurrence']]})
                 for h in report['hits'] + report['non_hit_damage'])
