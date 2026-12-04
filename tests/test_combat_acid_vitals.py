"""Schedule-bound observed vitals; never infer kills from expected damage."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.acid_schedule_vitals import compile_target_vitals
from test_combat_acid_resolved_schedule import klukai_inventory, klukai_schedule, klukai_plan, fill, support_inventory, support_schedule, support_plan
from test_combat_acid_special_schedule_validation import setup


def state(hp, stability=5, broken=False):
    return dict(hp=hp, stability=stability, broken=broken)


def target(tid, hp=100, stability=5):
    return dict(target_id=tid,max_hp=hp,max_stability=stability,initial=state(hp,stability))


def hit(ref, before, after, damage):
    key = 'case_id' if ref['kind']=='direct' else 'occurrence'
    return dict(kind=ref['kind'], target_id=ref['target_id'], before=before, after=after, damage=damage, **{key:ref[key]})


def report(mapping, targets, receipts, special=None, actions=()):
    config=dict(variants=[dict(variant_id='current', targets=targets, receipts=receipts)])
    return compile_target_vitals(config,dict(current=dict(actions=actions,status='legal_under_supplied_rules')),
                                 mapping,special)['variants'][0]


def direct(cid=1, tid=1, sid=10520401, action=1, source='declared_cast'):
    return dict(variant_id='current',case_id=cid,target_id=tid,skill_id=sid,turn=1,action_index=action,
                hit_source=source,cast_executed_under_rules=True,kind='direct')


@pytest.mark.parametrize('sid,nominal',[(10520401,2),(10510101,3),(10510102,5),(10510502,5),
                                        (102108011,1),(102108031,1),(102109081,2),(105205012,None)])
def test_stability_and_overkill(sid,nominal):
    d=direct(sid=sid)
    r=report([d],[target(1)],[hit(d,state(100),state(0,0,False),120)])
    e=r['receipts'][0]
    assert e['nominal_stability_argument']==nominal
    assert e['overkill']==20 and e['effective_hp_loss']==100 and e['died']
    assert e['crossed_zero_stability'] and not e['entered_break']
    assert r['complete']


@pytest.mark.parametrize('field,value',[('damage',99),('target_id',2),('case_id',2),('before',state(99)),
                                        ('after',state(0,6)),('damage',True)])
def test_bad_hit(field,value):
    d=direct()
    h=hit(d,state(100),state(0),100)
    h[field]=value
    with pytest.raises(ValueError):
        report([d],[target(1)],[h])


def test_continuity_recovery_and_independent_targets():
    a,b,c=direct(),direct(2,2),direct(3,action=2)
    receipts=[hit(a,state(100),state(60,3),40),hit(b,state(100),state(50),50),
              dict(kind='external',before_index=3,target_id=1,reason='recovery',before=state(60,3),after=state(80,5)),
              hit(c,state(80,5),state(70,0,True),10)]
    r=report([a,b,c],[target(1),target(2)],receipts)
    assert r['complete'] and r['final_targets']=={1:state(70,0,True),2:state(50)}
    assert r['receipts'][-1]['entered_break']
    receipts[2]['before_index']=2
    with pytest.raises(ValueError):
        report([a,b,c],[target(1),target(2)],receipts)


def test_dead_target_cannot_take_later_hit_or_revive():
    a,b=direct(),direct(2,action=2)
    first=hit(a,state(100),state(0),100)
    with pytest.raises(ValueError):
        report([a,b],[target(1)],[first,hit(b,state(0),state(0),1)])
    with pytest.raises(ValueError):
        report([a,b],[target(1)],[first,dict(kind='external',before_index=2,target_id=1,reason='recovery',before=state(0),after=state(10))])


def test_missing_prefix_is_not_complete():
    a,b=direct(),direct(2,action=2)
    r=report([a,b],[target(1)],[hit(a,state(100),state(80),20)])
    assert not r['complete'] and r['missing'][0]['case_id']==2
    with pytest.raises(ValueError):
        report([a,b],[target(1)],[hit(b,state(100),state(80),20)])


def test_death_explosion_observed_hp_not_nominal():
    a=direct()
    special=dict(variants=[dict(variant_id='current',rows=[dict(turn=1,after_action=1,occurrence=4,target_id=2,kind='toxic_burst',exact_nominal_basis='600')],
         signature=[dict(turn=1,after_action=1,receipt=dict(event='toxic_burst',trigger='death',occurrence=4,target_id=1))])])
    death=dict(kind='death',occurrence=4,target_id=1)
    b=dict(kind='special',occurrence=4,target_id=2)
    receipts=[hit(a,state(100),state(0),100),death,hit(b,state(100),state(90),10)]
    r=report([a],[target(1),target(2)],receipts,special)
    assert r['complete'] and r['final_targets'][2]['hp']==90
    receipts[0]=hit(a,state(100),state(1),99)
    with pytest.raises(ValueError,match='체력 0'):
        report([a],[target(1),target(2)],receipts,special)


def test_recast_requires_declared_kills_from_parent():
    a,b=direct(),direct(2,tid=2,action=2)
    actions=[dict(turn=1,action_index=2,nominal_recast=dict(killed_targets=[1]))]
    check=dict(kind='recast_check',turn=1,action_index=2)
    receipts=[hit(a,state(100),state(0),100),check,hit(b,state(100),state(90),10)]
    assert report([a,b],[target(1),target(2)],receipts,actions=actions)['complete']
    receipts[0]=hit(a,state(100),state(1),99)
    with pytest.raises(ValueError,match='처치'):
        report([a,b],[target(1),target(2)],receipts,actions=actions)


def attach_empty(s,p):
    s['target_vitals']=dict(variants=[dict(variant_id=v['variant_id'], targets=[target(t) for t in sorted({m['target_id'] for m in p['mapping'] if m['variant_id']==v['variant_id']})], receipts=[])
                                      for v in p['state_replay']['variants']])


def test_integrated_support_timeline_and_token():
    b,s=support_inventory(),support_schedule()
    p=support_plan(b,s)['joint_schedule']
    attach_empty(s,p)
    p=support_plan(b,s)['joint_schedule']
    assert not p['target_vitals']['all_complete']
    for v,raw in zip(p['target_vitals']['variants'],s['target_vitals']['variants'],strict=True):
        assert [x['hit_source'] for x in v['timeline']]==['declared_cast']*3+['nominal_support']*5
        states={t['target_id']:t['initial'] for t in raw['targets']}
        for ref in v['timeline']:
            old=states[ref['target_id']]
            new=dict(old,hp=old['hp']-1)
            raw['receipts'].append(hit(ref,old,new,1))
            states[ref['target_id']]=new
    p=support_plan(b,s)['joint_schedule']
    assert p['target_vitals']['all_complete']
    cases=fill(s,p)
    r=support_plan(b,s,cases)
    assert r['joint_evaluation']['status']=='blocked_target_vitals_research'
    assert r['direct_only_joint_evaluation']['status']=='evaluated_research_models'
    cases[0]['state']['target_stability_broken']=True
    with pytest.raises(ValueError,match='붕괴'):
        support_plan(b,s,cases)
    cases[0]['state']['target_stability_broken']=False
    s['target_vitals']['variants'][0]['receipts'].pop()
    with pytest.raises(ValueError,match='토큰'):
        support_plan(b,s,cases)


def test_integrated_special_and_recast():
    b,s=setup()
    p=klukai_plan(b,s)['joint_schedule']
    attach_empty(s,p)
    p=klukai_plan(b,s)['joint_schedule']
    for v in p['target_vitals']['variants']:
        assert [x['kind'] for x in v['timeline']]==['direct','direct','special','death','special','recast_check','direct']
    assert klukai_plan(b,s)['joint_evaluation']['status']=='blocked_target_vitals_research'


def test_initial_dead_target_is_not_a_new_death():
    initial=target(1)
    initial['initial']=state(0)
    special=dict(variants=[dict(variant_id='current',rows=[],signature=[dict(turn=1,after_action=0,
        receipt=dict(event='toxic_burst',trigger='death',occurrence=1,target_id=1))])])
    with pytest.raises(ValueError,match='체력 0'):
        report([], [initial], [dict(kind='death',occurrence=1,target_id=1)],special)
