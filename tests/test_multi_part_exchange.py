"""Independent exhaustive two-slot exchange oracle and atomic ownership checks."""
from copy import deepcopy
from decimal import Decimal as D
from itertools import product
from types import SimpleNamespace

import pytest
from gfl2tool.services import integrated_formation as integration, panel_part_baseline as baseline
from gfl2tool.services import part_exchange as exchange
from gfl2tool.services.key_allocation import ATTACK_RATIO
from gfl2tool.services.part_allocation import CRIT_EXPECTATION
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from test_joint_key_part_refinement import case  # noqa: F401

BASES = [(150,50,165),(180,20,190)]
PARTS = [(0,15,0),(10,15,0),(20,20,0),(20,10,0)]


@pytest.fixture
def multi(case, monkeypatch):
    p,i,plan,repo,_ = case
    p['capture_complete_part_owners'] = True
    p['part_models'].append({'id':12,'part_type_id':2})
    p['part_types'].append({'id':2,'slot_type_raw':2,'weapon_type_id':4})
    i['attachments_by_uid'].pop('c')
    for uid, owner, model, vector in zip('abcd',(81,82,81,82),(11,11,12,12),PARTS):
        packed = 0
        for code,value in zip((1,9,10),(vector[0],vector[1]*10,vector[2]*10)):
            if value:
                packed = (packed << 16) | (code*256+value)
        i['attachments_by_uid'][uid] = dict(part_id=model, weapon_uid=owner, state_raw=0, effect_id=0,
                                               packed_stats=packed, packed_calibration=0)
    contexts = {}
    for n, (base,x,y) in enumerate(zip(BASES,PARTS[:2],PARTS[2:]),1):
        a,c,d = (D(sum(v)) for v in zip(base,x,y))
        contexts[n] = {'calculated_panel':dict(fixed=a,bonus_percent=D(0),emblem=D(0),attack=a,crit_rate=c,crit_damage=d)}
    monkeypatch.setattr(baseline,'_prepare_panel_inputs',lambda *a:(p,contexts,SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE)))
    return p,i,plan,repo,contexts


def preview(multi, **kwargs):
    p,i,_,repo,_ = multi
    return integration.preview_formation(repo,p,i,5,priority_keys=['char1','char2'],key_objective=ATTACK_RATIO,
        part_objective=CRIT_EXPECTATION,include_remoldings=False,**kwargs)


def oracle(x,y):
    scores=[]
    for base, a, b in zip(BASES,(PARTS[x],PARTS[1-x]),(PARTS[2+y],PARTS[3-y])):
        f,c,d = (D(sum(v)) for v in zip(base,a,b))
        scores.append(f*(1+min(c,D(100))/100*(d/100-1)))
    return tuple(scores)


def test_multi_oracle(multi,monkeypatch):
    p,i,_,_,ctx=multi
    original=deepcopy((p,i,ctx))
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(exchange,'MAX_MULTI_TRIALS',0)
        old=preview(multi)
    current=oracle(0,0)
    assert tuple(row['after'] for row in old['parts']['rows'])==current
    assert old['part_exchange']['accepted']==0
    feasible={v:oracle(*v) for v in product(range(2),repeat=2) if all(a>=b for a,b in zip(oracle(*v),current))}
    assert set(feasible)=={(0,0),(1,1)}
    events=[]
    r=preview(multi,on_progress=events.append)
    assert tuple(row['after'] for row in r['parts']['rows'])==max(feasible.values())==(D('267.75'),D('299'))
    assert r['multi_part_exchange']['accepted']==1
    assert r['parts']['changed']==4
    assert r['audit']['ownership_replay']['part_slots_checked']==4
    assert [set(s['new_uid'] for s in row['rows']) for row in r['parts']['rows']]==[{'b','d'},{'a','c'}]
    assert (p,i,ctx)==original
    assert any(e.get('detail')=='파츠 복수 슬롯 교환 완료' for e in events)


@pytest.mark.parametrize('gate',['incomplete','different_set','unknown','state','score'])
def test_multi_gate(multi,monkeypatch,gate):
    p,i,_,_,ctx=multi
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(exchange,'MAX_MULTI_TRIALS',0)
        old=preview(multi)['parts']
    if gate=='incomplete': p['capture_complete_part_owners']=False
    elif gate=='different_set': i['attachments_by_uid']['d']['effect_id']=1
    elif gate=='unknown': i['attachments_by_uid']['d']['normalized_affixes']=None
    elif gate=='state': i['attachments_by_uid']['d']['state_raw']=3
    else: old['rows'][0]['after']+=D(1)
    r,info=exchange.refine_multi_part_exchanges(p,i,ctx,old,lambda _:pytest.fail('invalid candidate'))
    assert r is old and info['accepted']==0


def test_budget_cancel(multi,monkeypatch):
    p,i,_,_,ctx=multi
    monkeypatch.setattr(exchange,'MAX_MULTI_TRIALS',1)
    r=preview(multi)
    assert r['multi_part_exchange']['trials']==1
    assert r['multi_part_exchange']['accepted']==1
    assert r['multi_part_exchange']['budget_exhausted']
    with pytest.raises(RuntimeError,match='계산 취소'):
        exchange.refine_multi_part_exchanges(p,i,ctx,r['parts'],lambda _:None,should_cancel=lambda:True)


@pytest.mark.parametrize('bad',['duplicate','outside','set'])
def test_multi_ownership(multi,bad):
    p,i,plan,_,_=multi
    r=preview(multi)
    if bad=='duplicate': r['parts']['rows'][1]['rows'][0]['new_uid']=r['parts']['rows'][0]['rows'][0]['new_uid']
    elif bad=='outside': plan['members'].pop()
    else: i['attachments_by_uid']['d']['effect_id']=1
    with pytest.raises(ValueError):
        integration._audit_final_ownership(i,r['keys'],r['parts'],plan,payload=p)


@pytest.mark.parametrize('bases,pairs,expected',[
    ([(70,15,130),(170,45,185)], [[(10,5,20),(30,15,0)],[(10,10,20),(20,20,15)],[(30,20,0),(10,5,0)]],
     (D('162.175'),D('440'))),
    ([(160,85,185),(130,60,155)], [[(0,20,20),(0,10,15)],[(0,20,0),(0,10,20)],[(20,5,15),(10,5,5)],[(20,0,5),(30,5,5)]],
     (D('460'),D('331.5'))),
])
def test_larger_bundles(multi,monkeypatch,bases,pairs,expected):
    p,i,_,_,contexts=multi
    size=len(pairs)
    i['attachments_by_uid'].clear()
    p['part_models']=[{'id':11+j,'part_type_id':1+j} for j in range(size)]
    p['part_types']=[{'id':1+j,'slot_type_raw':1+j,'weapon_type_id':4} for j in range(size)]
    for j,pair in enumerate(pairs):
        for n,vector in enumerate(pair):
            packed=0
            for code,value in zip((1,9,10),(vector[0],vector[1]*10,vector[2]*10)):
                if value:
                    packed=(packed<<16)|(code*256+value)
            i['attachments_by_uid'][f'{j}-{n}']=dict(part_id=11+j,weapon_uid=81+n,state_raw=0,effect_id=0,
                                                        packed_stats=packed,packed_calibration=0)
    for n,base in enumerate(bases):
        a,c,d=(D(sum(v)) for v in zip(base,*(pair[n] for pair in pairs)))
        contexts[n+1]['calculated_panel'].update(fixed=a,attack=a,crit_rate=c,crit_damage=d)
    def score(bits):
        values=[]
        for n,base in enumerate(bases):
            a,c,d=(D(sum(v)) for v in zip(base,*(pair[b if n==0 else 1-b] for pair,b in zip(pairs,bits))))
            values.append(a*(1+min(c,D(100))/100*(d/100-1)))
        return tuple(values)
    before=score((0,)*size)
    feasible={bits:score(bits) for bits in product(range(2),repeat=size) if all(a>=b for a,b in zip(score(bits),before))}
    assert set(feasible)=={(0,)*size,(1,)*size}
    with monkeypatch.context() as m:
        from gfl2tool.services import general_loadout_search
        m.setattr(general_loadout_search, 'MAX_LOCAL_TRIALS', 0)
        m.setattr(exchange,'MAX_MULTI_TRIALS',0)
        old=preview(multi)
    assert tuple(r['after'] for r in old['parts']['rows'])==before
    result=preview(multi)
    assert tuple(r['after'] for r in result['parts']['rows'])==max(feasible.values())==expected
    assert result['multi_part_exchange']['accepted']==1
    assert result['parts']['changed']==size*2
    assert result['audit']['ownership_replay']['part_slots_checked']==size*2
