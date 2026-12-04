"""Exact three-member ordinary-key rotation with unchanged recommended parts."""
from copy import deepcopy
from decimal import Decimal as D
from itertools import permutations

import pytest
from gfl2tool.services import integrated_formation as integration
from gfl2tool.services import joint_key_part_refinement as joint
from gfl2tool.services.key_allocation import CRIT_INDEX
from gfl2tool.services.part_allocation import CRIT_EXPECTATION
from test_joint_key_part_refinement import case  # noqa: F401
from test_part_cycles import cycle  # noqa: F401

BASES = [(160,85,185),(90,100,195),(160,35,200)]
KEYS = [(5,20,5),(0,10,20),(10,5,5)]


@pytest.fixture
def key_cycle(cycle):
    p,i,plan,repo,contexts = cycle
    p['common_key_properties'] = []
    i['common_keys_by_uid'] = {}
    for n, (uid, base, key) in enumerate(zip('abc',BASES,KEYS),1):
        p['common_key_properties'].append({'id':n,'property_raw':{code:v*10 for code,v in zip(('29','9','10'),key)}})
        i['common_keys_by_uid'][uid] = dict(key_id=n,key_type='2',evolution_observation_status='field_absent',
            owner_link=dict(reference_status='verified',owner_field_present='1',owner_doll_id=str(n)))
        i['dolls'][str(n)].update(common_key_uids=[uid],common_uids_observed=True)
        i['attachments_by_uid'][uid]['packed_stats'] = 257
        a,c,d = map(D,base)
        ratio,rate,damage = map(D,key)
        contexts[n]['calculated_panel'].update(fixed=a,bonus_percent=ratio,attack=a*(1+ratio/100),crit_rate=c+rate,crit_damage=d+damage)
    return p,i,plan,repo,contexts


def preview(key_cycle, order=(1,2,3)):
    p,i,_,repo,_ = key_cycle
    return integration.preview_formation(repo,p,i,5,priority_keys=[f'char{n}' for n in order],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False)


def oracle(order):
    out=[]
    for (a,c,d), j in zip(BASES,order):
        p,q,s=KEYS[j]
        out.append(D(a)*(1+D(p)/100)*(1+min(D(c+q),D(100))/100*(D(d+s)/100-1)))
    return tuple(out)


def test_key_cycle_exhaustive(key_cycle, monkeypatch):
    original=deepcopy((key_cycle[0],key_cycle[1],key_cycle[4]))
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(joint,'MAX_KEY_CYCLE_TRIALS',0)
        old=preview(key_cycle)
    incumbent=oracle((0,1,2))
    assert tuple(r['after'] for r in old['parts']['rows']) == incumbent
    assert not old['keys'].get('joint_exchange')
    feasible={o:oracle(o) for o in permutations(range(3)) if all(a>=b for a,b in zip(oracle(o),incumbent))}
    assert set(feasible)=={(0,1,2),(1,2,0)}
    r=preview(key_cycle)
    assert tuple(row['after'] for row in r['parts']['rows']) == max(feasible.values()) == (D('319.6'),D('198'),D('265.02'))
    assert [row['new_uids'] for row in r['keys']['rows']]==[['b'],['c'],['a']]
    assert [s['new_uid'] for row in r['parts']['rows'] for s in row['rows']]==['a','b','c']
    assert r['key_cycles']['accepted']==1
    assert r['audit']['ownership_replay']=={'keys_checked':3,'part_slots_checked':3}
    assert (key_cycle[0],key_cycle[1],key_cycle[4])==original


def test_reverse_cycle(key_cycle):
    r=preview(key_cycle,(1,3,2))
    assert [row['new_uids'] for row in r['keys']['rows']]==[['b'],['a'],['c']]
    assert r['key_cycles']['accepted']==1


@pytest.mark.parametrize('flag',['capture_complete_key_owners','capture_complete_part_owners'])
def test_incomplete(key_cycle, flag):
    key_cycle[0][flag]=False
    r=preview(key_cycle)
    assert r['key_cycles']['accepted']==0


@pytest.mark.parametrize('bad',['unscored','unknown','bound','score'])
def test_invalid_candidate(key_cycle,monkeypatch,bad):
    p,i,_,_,ctx=key_cycle
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(joint,'MAX_KEY_CYCLE_TRIALS',0)
        old=preview(key_cycle)
    if bad=='unscored': old['keys']['rows'][2]['calculated_basis']=False
    elif bad=='unknown': i['common_keys_by_uid']['c']['evolution_observation_status']='invalid'
    elif bad=='bound':
        p['common_key_properties'][2]['id']=911003
        i['common_keys_by_uid']['c']['key_id']=911003
    else: old['parts']['rows'][2]['after']+=D(1)
    r=joint.refine_key_cycles(p,p,i,ctx,ctx,old['keys'],old['parts'],lambda *_:pytest.fail('invalid trial'))
    assert r[3]['accepted']==0
    assert r[:3]==(old['keys'],old['parts'],ctx)


def test_budget_cancel(key_cycle, monkeypatch):
    monkeypatch.setattr(joint,'MAX_KEY_CYCLE_TRIALS',1)
    r=preview(key_cycle)
    assert r['key_cycles']['trials']==1 and r['key_cycles']['accepted']==1
    assert r['key_cycles']['budget_exhausted']
    p,i,_,_,ctx=key_cycle
    with pytest.raises(RuntimeError,match='계산 취소'):
        joint.refine_key_cycles(p,p,i,ctx,ctx,r['keys'],r['parts'],lambda *_:None,should_cancel=lambda:True)


def test_original_owner_outside_scope(key_cycle,monkeypatch):
    p,i,_,_,ctx=key_cycle
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(joint,'MAX_KEY_CYCLE_TRIALS',0)
        old=preview(key_cycle)
    i['dolls']['3']['common_key_uids']=[]
    i['dolls']['4']={'common_key_uids':['c']}
    r=joint.refine_key_cycles(p,p,i,ctx,ctx,old['keys'],old['parts'],lambda *_:pytest.fail('outside owner'))
    assert r[3]['accepted']==0


def test_key_cycle_progress(key_cycle):
    p,i,_,repo,_=key_cycle
    events=[]
    r=integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2','char3'],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False,on_progress=events.append)
    assert r['key_cycles']['accepted']==1
    end=[e for e in events if e.get('detail')=='키 순환 교환 완료']
    assert len(end)==1 and end[0]['work_done']==end[0]['work_total']==r['key_cycles']['trials']
