"""Disjoint scored receipts, not inferred in-game damage-counter ownership."""
from collections import defaultdict
from fractions import Fraction

from .acid_matrix_tick_damage import path_tick_boundaries
from .dummy_validation import _damage
from .receipts import _int

AXES = ('turn', 'doll_id', 'skill_id', 'source')
METRICS = ('predicted_damage', 'effective_hp_loss', 'overkill')


def validate_filter(raw, end_turn):
    if not isinstance(raw, dict) or set(raw)-set(AXES):
        raise ValueError('실측 피해 분류 필터 오류')
    for k,v in raw.items():
        if k=='turn':
            _int(v,1,end_turn,'피해 기록 경계 턴')
        elif k=='doll_id':
            _int(v,1,1000000,'피해 인형 ID')
        elif k=='skill_id':
            _int(v,1,10**12,'피해 스킬 기록 ID')
        elif type(v) is not str or not v or len(v)>80 or not v.isascii() or not all(c.isalnum() or c=='_' for c in v):
            raise ValueError('피해 출처 이름 오류')


def receipt_ledger(path):
    """Traverse canonical hit locations only. Death chains have one canonical list.

    Skill IDs are receipt IDs (including child/candidate IDs), not UI counters.
    Tick turns refer to before_turn, rather than an inferred enemy turn number.
    """
    if not path['complete']:
        raise ValueError('미완료 경로 피해 분류 불가')
    ledger = defaultdict(lambda: [0,0,0])

    def add(hits, turn, doll, skill, source):
        for hit in hits:
            damage = _damage(hit['predicted_damage'] if 'predicted_damage' in hit else hit['assumed_damage'])
            loss, extra = (_damage(hit[k]) for k in METRICS[1:])
            if damage != loss+extra:
                raise ValueError('개별 피해 기록 합계 불일치')
            row = ledger[turn,doll,skill,source]
            for i,n in enumerate((damage,loss,extra)):
                row[i] += n

    for a in path['actions']:
        turn,doll,skill = (a[k] for k in ('turn','doll_id','skill_id'))
        for h in a['hits']:
            source,sid = h['hit_source'],h['skill_id']
            # Support/area refs carry their own skill, not the initiating actor.
            owner = doll if sid==skill else next((i for i in (1021,1051,1052) if str(sid).startswith(str(i))),None)
            add([h],turn,owner,sid,source)
        add(a.get('ultimate_area',{}).get('secondary_hits',()),turn,doll,skill,'ultimate_secondary')
        for key in ('precision','tusk'):
            r=a.get(key,{})
            if key=='tusk' and r.get('mode')!='conditional_hp':
                continue
            add(r.get('hits',()),turn,doll,r.get('child_skill_id'),key)
        for h in a.get('mechty_area',{}).get('fixed_hits',()):
            add([h],turn,1051,h['skill_id'],'dream_fixed')
        for e in a.get('mechty_grenades',{}).get('events',()):
            add(e['hits'],turn,1051,e['candidate_skill_id'],'grenade')
            for h in e.get('fixed_hits',()):
                add([h],turn,1051,h['candidate_skill_id'],'grenade_fixed')
            support=e.get('support',{})
            if support.get('fired'):
                add(support['hits'],turn,1021,support['skill_id'],'grenade_support')
        for e in a.get('global_ultimate',{}).get('ticks',()):
            add(e.get('conditional_tick_hits',()),turn,1052,None,'global_ultimate_tick')
        terrain=a.get('scheduled_terrain_action_end',{})
        add(terrain.get('targets',()),turn,1051,None,'terrain_action_end')
    for e in path_tick_boundaries(path):
        add(e.get('conditional_tick_hits',()),e['before_turn'],1052,None,'strong_acid_tick')
    # Copies of these reports appear inside grenade/tick/terrain receipts: do not traverse them twice.
    for report in path.get('death_chains',()):
        for b in report['bursts']:
            source='toxic_forced_burst' if b.get('trigger')=='forced' else 'toxic_death_burst'
            add(b['hits'],report['turn'],1052,None,source)
    if any(sum(row[i] for row in ledger.values())!=_damage(path[k]) for i,k in enumerate(METRICS)):
        raise ValueError('피해 분류 합계 불일치: 미분류 또는 중복 기록 존재')
    return ledger


def summarize(masses):
    mean=sum((x*w for x,w in masses.items()),Fraction(0))
    variance=sum(((x-mean)**2*w for x,w in masses.items()),Fraction(0))
    return dict(expected=str(mean),variance=str(variance),minimum=min(masses),maximum=max(masses),
                outcomes=[dict(damage=x,probability=str(w)) for x,w in sorted(masses.items())])


def attribution_distribution(model, metric, selector):
    """Exact marginal distributions, including zero in paths missing a group."""
    index=METRICS.index(metric)
    paths=[]
    axes={k:set() for k in AXES}
    selected=defaultdict(Fraction)
    present=False
    for p in model['paths']:
        w=Fraction(p['probability'])
        ledger=receipt_ledger(p)
        marginals={k:defaultdict(int) for k in AXES}
        subtotal=0
        for key,values in ledger.items():
            x=values[index]
            for axis,value in zip(AXES,key):
                axes[axis].add(value)
                marginals[axis][value]+=x
            if all(key[AXES.index(axis)]==value for axis,value in selector.items()):
                subtotal+=x
                present=True
        selected[subtotal]+=w
        paths.append((w,marginals))
    breakdown={}
    for axis,values in axes.items():
        rows=[]
        for value in sorted(values,key=lambda v:(v is None,v)):
            masses=defaultdict(Fraction)
            for weight,groups in paths:
                masses[groups[axis].get(value,0)]+=weight
            rows.append(dict(value=value,**summarize(masses)))
        breakdown[axis]=rows
    return summarize(selected),breakdown,present or not selector
