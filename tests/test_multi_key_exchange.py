"""Atomic equal-size ordinary key bundle exchange against exhaustive subset oracle."""
from copy import deepcopy
from decimal import Decimal as D
from itertools import combinations

import pytest
from gfl2tool.services import integrated_formation as integration
from gfl2tool.services import joint_key_part_refinement as joint
from gfl2tool.services.key_allocation import CRIT_INDEX
from gfl2tool.services.part_allocation import CRIT_EXPECTATION
from test_joint_exchange import exchange  # noqa: F401
from test_joint_key_part_refinement import case  # noqa: F401

CASES = [
    ([(130,5,180),(170,85,140)], [(0,10,5),(15,0,25),(10,5,15),(5,10,0)], (D('177.905'),D('325.5075'))),
    ([(140,15,170),(100,10,195)], [(10,25,5),(15,10,5),(5,20,20),(5,10,0),(15,15,20),(15,20,20)], (D('313.74'),D('235.625'))),
]


def setup(exchange, bases, vectors):
    p,i,_,_,ctx=exchange
    p['capture_complete_part_owners']=True
    p['common_key_properties']=[]
    i['common_keys_by_uid']={}
    count=len(vectors)//2
    for n,vector in enumerate(vectors):
        uid=f'k{n}'
        did=1+n//count
        p['common_key_properties'].append({'id':n+1,'property_raw':{code:v*10 for code,v in zip(('29','9','10'),vector)}})
        i['common_keys_by_uid'][uid]=dict(key_id=n+1,key_type='2',evolution_observation_status='field_absent',
            owner_link=dict(reference_status='verified',owner_field_present='1',owner_doll_id=str(did)))
    for n,base in enumerate(bases):
        a,c,d=map(D,base)
        ratio,rate,damage=map(sum,zip(*vectors[n*count:(n+1)*count]))
        i['dolls'][str(n+1)]['common_key_uids']=[f'k{j}' for j in range(n*count,(n+1)*count)]
        i['attachments_by_uid']['ab'[n]]['packed_stats']=257
        ctx[n+1]['calculated_panel'].update(fixed=a,bonus_percent=D(ratio),attack=a*(1+D(ratio)/100),crit_rate=c+rate,crit_damage=d+damage)
    return exchange


def preview(exchange, **kwargs):
    p,i,_,repo,_=exchange
    return integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],key_objective=CRIT_INDEX,
        part_objective=CRIT_EXPECTATION,include_remoldings=False,**kwargs)


def oracle(bases,vectors,ids):
    out=[]
    for base,selected in zip(bases,(ids,sorted(set(range(len(vectors)))-set(ids)))):
        a,c,d=map(D,base)
        p,q,s=map(sum,zip(*(vectors[j] for j in selected)))
        out.append(a*(1+D(p)/100)*(1+min(c+q,D(100))/100*((d+s)/100-1)))
    return tuple(out)


@pytest.mark.parametrize('bases,vectors,expected',CASES)
def test_multi_exact(exchange,monkeypatch,bases,vectors,expected):
    p,i,_,_,ctx=setup(exchange,bases,vectors)
    original=deepcopy((p,i,ctx))
    n=len(vectors)//2
    before=oracle(bases,vectors,tuple(range(n)))
    scores={ids:oracle(bases,vectors,ids) for ids in combinations(range(2*n),n)}
    feasible={ids:v for ids,v in scores.items() if all(a>=b for a,b in zip(v,before))}
    assert set(feasible)=={tuple(range(n)),tuple(range(n,2*n))}
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(joint,'MAX_MULTI_KEY_TRIALS',0)
        old=preview(exchange)
    assert tuple(r['after'] for r in old['parts']['rows'])==before
    events=[]
    r=preview(exchange,on_progress=events.append)
    assert tuple(row['after'] for row in r['parts']['rows'])==max(feasible.values())==expected
    assert [set(row['new_uids']) for row in r['keys']['rows']]==[{f'k{j}' for j in range(n,2*n)},{f'k{j}' for j in range(n)}]
    assert r['keys']['changed']==2*n and r['multi_key_exchange']['accepted']==1
    assert r['audit']['ownership_replay']=={'keys_checked':2,'part_slots_checked':2}
    assert (p,i,ctx)==original
    assert any(e.get('detail')=='키 복수 슬롯 교환 완료' for e in events)


@pytest.mark.parametrize('flag',['capture_complete_key_owners','capture_complete_part_owners'])
def test_incomplete(exchange,flag):
    p,*_=setup(exchange,*CASES[0][:2])
    p[flag]=False
    assert preview(exchange)['multi_key_exchange']['accepted']==0


@pytest.mark.parametrize('bad',['score','bound','unknown','outside','unscored'])
def test_invalid(exchange,monkeypatch,bad):
    p,i,_,_,ctx=setup(exchange,*CASES[0][:2])
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(joint,'MAX_MULTI_KEY_TRIALS',0)
        old=preview(exchange)
    if bad=='score': old['parts']['rows'][0]['after']+=D(1)
    elif bad=='bound':
        p['common_key_properties'][0]['id']=911001
        i['common_keys_by_uid']['k0']['key_id']=911001
    elif bad=='unknown': i['common_keys_by_uid']['k0']['evolution_observation_status']='invalid'
    elif bad=='outside':
        i['dolls']['1']['common_key_uids'].remove('k0')
        i['dolls']['3']={'common_key_uids':['k0']}
    else: old['keys']['rows'][0]['calculated_basis']=False
    k,r,c,info=joint.refine_multi_key_exchanges(p,p,i,ctx,ctx,old['keys'],old['parts'],lambda *_:pytest.fail('invalid audit'))
    assert (k,r,c)==(old['keys'],old['parts'],ctx) and info['accepted']==0


def test_budget_and_cancel(exchange,monkeypatch):
    p,i,_,_,ctx=setup(exchange,*CASES[0][:2])
    monkeypatch.setattr(joint,'MAX_MULTI_KEY_TRIALS',1)
    r=preview(exchange)
    assert r['multi_key_exchange']['trials']==1 and r['multi_key_exchange']['accepted']==1
    assert r['multi_key_exchange']['budget_exhausted']
    with pytest.raises(RuntimeError,match='계산 취소'):
        joint.refine_multi_key_exchanges(p,p,i,ctx,ctx,r['keys'],r['parts'],lambda *_:None,should_cancel=lambda:True)


def test_subset_enumeration_asymmetric():
    rows=[{'new_uids':['a','b','c']},{'new_uids':['d','e']}]
    moves=list(joint._fixed_key_moves(rows,[0,1],True,None))
    assert len(moves)==3
    outcomes=set()
    for move in moves:
        new=[list(r['new_uids']) for r in rows]
        for idx,slots,incoming in move:
            for slot,uid in zip(slots,incoming):
                new[idx][slot]=uid
        outcomes.add(frozenset(new[0]))
        assert len(new[0])==3 and len(new[1])==2
        assert set(new[0]).isdisjoint(new[1])
    assert outcomes=={frozenset([uid,'d','e']) for uid in 'abc'}


@pytest.mark.parametrize('bad',['duplicate','outside','bound'])
def test_ownership_replay(exchange,bad):
    p,i,plan,_,_=setup(exchange,*CASES[0][:2])
    r=preview(exchange)
    if bad=='duplicate': r['keys']['rows'][1]['new_uids'][0]=r['keys']['rows'][0]['new_uids'][0]
    elif bad=='outside': plan['members'].pop()
    else:
        p['common_key_properties'][0]['id']=911001
        i['common_keys_by_uid']['k0']['key_id']=911001
    with pytest.raises(ValueError):
        integration._audit_final_ownership(i,r['keys'],r['parts'],plan,payload=p)
