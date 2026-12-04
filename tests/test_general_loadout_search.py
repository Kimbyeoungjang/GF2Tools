"""General joint assignment: exact small oracles and bounded-search safety."""
from copy import deepcopy
from decimal import Decimal as D
from itertools import combinations, permutations, product
from random import Random
from types import SimpleNamespace

import pytest
from gfl2tool.services import general_loadout_search as search
from gfl2tool.services import integrated_formation as integration
from gfl2tool.services import panel_part_baseline as baseline
from gfl2tool.services.key_allocation import ATTACK_RATIO, CRIT_INDEX
from gfl2tool.services.part_allocation import CRIT_EXPECTATION
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from test_joint_exchange import exchange  # noqa: F401
from test_joint_key_part_refinement import case  # noqa: F401


def oracle_score(base, keys=(), parts=()):
    a,c,d = map(D,base)
    p,q,s = (sum(v) for v in zip(*keys)) if keys else (0,0,0)
    f,r,t = (sum(v) for v in zip(*parts)) if parts else (0,0,0)
    return (a+f)*(1+D(p)/100)*(1+min(c+q+r,D(100))/100*((d+s+t)/100-1))


def configure_part(item, vector, model, owner):
    packed = 0
    for code,value in zip((1,9,10),(vector[0],vector[1]*10,vector[2]*10)):
        assert 0 <= value <= 255
        if value:
            packed = (packed << 16) | (code*256+value)
    item.update(part_id=model, weapon_uid=owner, state_raw=0, effect_id=0,
                packed_stats=packed, packed_calibration=0)


def configure_context(base, keys=(), parts=()):
    a,c,d = map(D,base)
    p,q,s = (sum(v) for v in zip(*keys)) if keys else (0,0,0)
    f,r,t = (sum(v) for v in zip(*parts)) if parts else (0,0,0)
    return {'calculated_panel': dict(fixed=a+f, bonus_percent=D(p), emblem=D(0),
        attack=(a+f)*(1+D(p)/100), crit_rate=c+q+r, crit_damage=d+s+t)}


@pytest.fixture
def multi_mixed(exchange, monkeypatch):
    p,i,plan,repo,ctx = exchange
    bases = [(144,52,201),(98,64,163)]
    keys = [(7,28,22),(4,8,21),(10,25,13),(7,6,14)]
    parts = [(30,24,17),(24,17,7),(34,7,3),(34,13,25)]
    p['capture_complete_part_owners'] = True
    p['common_key_properties'] = []
    i['common_keys_by_uid'] = {}
    p['part_models'].append({'id':12,'part_type_id':2})
    p['part_types'].append({'id':2,'slot_type_raw':2,'weapon_type_id':4})
    i['attachments_by_uid'] = {}
    for j, vector in enumerate(keys):
        did = 1+j//2
        p['common_key_properties'].append({'id':j+1,'property_raw':{k:v*10 for k,v in zip(('29','9','10'),vector)}})
        i['common_keys_by_uid'][f'k{j}'] = dict(key_id=j+1,key_type='2',evolution_observation_status='field_absent',
            owner_link=dict(reference_status='verified',owner_field_present='1',owner_doll_id=str(did)))
    for j,vector in enumerate(parts):
        i['attachments_by_uid'][f'p{j}'] = {}
        configure_part(i['attachments_by_uid'][f'p{j}'],vector,11+j//2,81+j%2)
    for j in range(2):
        i['dolls'][str(j+1)]['common_key_uids'] = [f'k{2*j}',f'k{2*j+1}']
        ctx[j+1] = configure_context(bases[j],keys[2*j:2*j+2],(parts[j],parts[2+j]))
    monkeypatch.setattr(baseline,'_prepare_panel_inputs',lambda *a:(p,ctx,SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE)))
    return p,i,plan,repo,ctx,bases,keys,parts


def preview(fixture, **kwargs):
    p,i,plan,repo,_ = fixture[:5]
    return integration.preview_formation(repo,p,i,5,priority_keys=[f'char{m["doll_id"]}' for m in plan['members']],
        key_objective=CRIT_INDEX,part_objective=CRIT_EXPECTATION,include_remoldings=False,**kwargs)


def test_mixed_multi_joint_exact(multi_mixed):
    p,i,plan,repo,ctx,bases,keys,parts = multi_mixed
    orig = deepcopy((p,i,ctx))
    scores = {}
    for k in combinations(range(4),2):
        other = tuple(sorted(set(range(4))-set(k)))
        for x,y in product(range(2),repeat=2):
            scores[k,x,y] = tuple(oracle_score(bases[n], [keys[j] for j in ids],
                [parts[j] for j in pair]) for n,(ids,pair) in enumerate(((k,(x,2+y)),(other,(1-x,3-y)))))
    old = preview(multi_mixed,general_search=False)
    incumbent = scores[(0,1),0,0]
    assert tuple(r['after'] for r in old['parts']['rows']) == incumbent == (D('609.5232'),D('405.1944'))
    feasible = {k:v for k,v in scores.items() if all(a>=b for a,b in zip(v,incumbent))}
    assert set(feasible) == {((0,1),0,0),((2,3),1,1)}
    events = []
    result = preview(multi_mixed,on_progress=events.append)
    assert tuple(r['after'] for r in result['parts']['rows']) == max(feasible.values()) == (D('614.484'),D('406.3932'))
    assert result['keys']['changed'] == result['parts']['changed'] == 4
    assert result['general_refinement']['complete'] and result['general_refinement']['accepted'] == 1
    assert result['general_refinement']['local_trials'] == 48
    assert result['audit']['ownership_replay'] == {'keys_checked':2,'part_slots_checked':4}
    assert (p,i,ctx) == orig
    assert any(e.get('detail')=='공동 장비 탐색 완료' for e in events)


@pytest.mark.parametrize('n',[4,5,6,10])
def test_arbitrary_length_cycle(n):
    incumbent = [(D(100),(f'k{i}',),(f'p{i}',)) for i in range(n)]
    choices = [[(D(101),(f'k{(i+1)%n}',),(f'p{(i-1)%n}',)), incumbent[i]] for i in range(n)]
    result, visited, complete = search._assign(choices,incumbent,100000,None,None)
    assert complete and tuple(c[0] for c in result) == (D(101),)*n
    assert len({c[1][0] for c in result}) == n and len({c[2][0] for c in result}) == n
    # Every nontrivial proper subset of the cycle duplicates a UID.
    for size in range(1,n):
        for selected in combinations(range(n),size):
            assert len({choices[i][0 if i in selected else 1][1][0] for i in range(n)}) < n


def test_random_assignment_against_brute_force():
    rng = Random(133)
    for _ in range(100):
        n = rng.randint(2,4)
        incumbent = [(D(100),(f'k{i}',),(f'p{i}',)) for i in range(n)]
        choices = []
        for i,base in enumerate(incumbent):
            local = [base] + [(D(rng.randrange(100,120)),(f'k{rng.randrange(n+1)}',),(f'p{rng.randrange(n+1)}',))
                              for _ in range(4)]
            choices.append(sorted(local,key=lambda c:-c[0]))
        expected = max(tuple(c[0] for c in cs) for cs in product(*choices)
            if len({c[1][0] for c in cs})==n and len({c[2][0] for c in cs})==n)
        best, _, complete = search._assign(choices,incumbent,100000,None,None)
        assert complete and tuple(c[0] for c in best)==expected


@pytest.mark.parametrize('n',[4,5])
def test_real_part_allocator_large_formation(case,monkeypatch,n):
    p,i,plan,repo,_ = case
    p['capture_complete_part_owners'] = True
    p['capture_complete_key_owners'] = False
    i['common_keys_by_uid'] = {}
    i['dolls'] = {}
    i['weapons_by_uid'] = {}
    i['attachments_by_uid'] = {}
    plan['members'] = []
    bases = [(80,60,170),(130,90,130),(150,60,200),(100,70,180),(200,20,145)][:n]
    vectors = [(10,10,5),(20,0,0),(0,10,20),(8,5,10),(3,20,5)][:n]
    contexts = {}
    for j,(b,v) in enumerate(zip(bases,vectors),1):
        weapon=80+j
        i['dolls'][str(j)] = dict(weapon_uid=weapon,common_key_uids=[],common_uids_observed=True)
        i['weapons_by_uid'][str(weapon)] = dict(item_id=123,level=60,equipped_doll_id=j)
        i['attachments_by_uid'][str(j)] = {}
        configure_part(i['attachments_by_uid'][str(j)],v,11,weapon)
        contexts[j] = configure_context(b,parts=(v,))
        plan['members'].append(dict(position=j,doll_id=j,doll_name=f'인형{j}',remolding_uids=[]))
    repo.rows = lambda table:[{'doll_id':j,'level':60} for j in range(1,n+1)] if table=='dolls' else []
    monkeypatch.setattr(baseline,'_prepare_panel_inputs',lambda *a:(p,contexts,SimpleNamespace(sha256=VALIDATED_PANEL_REFERENCE)))
    kwargs=dict(priority_keys=[f'char{j}' for j in range(1,n+1)],key_objective=ATTACK_RATIO,
        part_objective=CRIT_EXPECTATION,include_remoldings=False)
    old=integration.preview_formation(repo,p,i,5,general_search=False,**kwargs)
    floors=tuple(r['after'] for r in old['parts']['rows'])
    vals=[tuple(oracle_score(b,parts=(vectors[k],)) for b,k in zip(bases,order)) for order in permutations(range(n))]
    expected=max(v for v in vals if all(a>=b for a,b in zip(v,floors)))
    r=integration.preview_formation(repo,p,i,5,**kwargs)
    assert tuple(row['after'] for row in r['parts']['rows']) == expected
    assert r['general_refinement']['complete']
    assert r['general_refinement']['part_members']==n


def test_budget_cancel_and_missing_graph(multi_mixed,monkeypatch):
    p,i,plan,repo,ctx,*_=multi_mixed
    monkeypatch.setattr(search,'MAX_TOTAL_LOCAL_TRIALS',2)
    result=preview(multi_mixed)
    assert result['general_refinement']['local_trials']==2
    assert not result['general_refinement']['complete']
    assert result['general_refinement']['accepted']==0
    with pytest.raises(RuntimeError,match='계산 취소'):
        search.refine_general_loadouts(p,p,i,ctx,ctx,result['keys'],result['parts'],lambda *_:None,should_cancel=lambda:True)
    p['capture_complete_part_owners']=False
    result=preview(multi_mixed)
    assert not result['general_refinement']['complete'] and result['general_refinement']['local_trials']==0


def test_assignment_cutoff_preserves_incumbent():
    incumbent=[(D(100),('a',),('a',)),(D(100),('b',),('b',))]
    choices=[[(D(105),('b',),('b',)),incumbent[0]],[(D(105),('a',),('a',)),incumbent[1]]]
    actual,n,complete=search._assign(choices,incumbent,1,None,None)
    assert actual==tuple(incumbent) and n==1 and not complete


def test_different_namespaces_not_confused():
    incumbent=[(D(100),('a',),('b',)),(D(100),('b',),('a',))]
    choices=[[(D(101),('a',),('b',)),incumbent[0]],[(D(101),('b',),('a',)),incumbent[1]]]
    actual,_,complete=search._assign(choices,incumbent,100,None,None)
    assert complete and tuple(c[0] for c in actual)==(D(101),D(101))


def test_single_scored_member_spare_joint(case, monkeypatch):
    from gfl2tool.services import joint_key_part_refinement as joint
    p,i,plan,repo,ctx = case
    p['capture_complete_part_owners'] = True
    monkeypatch.setattr(joint, 'MAX_TRIALS', 0)
    old = preview(case, general_search=False)
    assert old['parts']['rows'][0]['after'] == D(150)
    result = preview(case)
    assert result['parts']['rows'][0]['after'] == D(155)
    assert result['keys']['rows'][0]['new_uids'] == ['b']
    assert result['general_refinement']['complete']
    assert result['general_refinement']['key_members'] == 1
    assert not result['keys'].get('joint_exchange') and not result['parts'].get('joint_exchange')


def test_mixed_result_maps_to_real_local_slots(multi_mixed, monkeypatch):
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    from gfl2tool.services.integrated_loadouts import _panel_plan_from_preview
    p,i,plan,repo,ctx,*_ = multi_mixed
    ref=VALIDATED_PANEL_REFERENCE
    catalog={'schema':1,'reference_sha256':ref,'dolls':{'1':4,'2':4},'weapons':{'123':[4,'W']},
             'parts':{'11':[1,'P1'],'12':[2,'P2']}, 'types':{'1':[4,1,'S1'],'2':[4,2,'S2']}, 'key_names':{}}
    rows={'weapons.csv':[dict(r,uid=u) for u,r in i['weapons_by_uid'].items()],
          'attachments.csv':[dict(r,uid=u) for u,r in i['attachments_by_uid'].items()]}
    engine=FormationLoadouts({'bundle_sha256':'synthetic','reference_data':{'sha256':ref},'rows':rows},
                             SimpleNamespace(sha256=ref),plan,catalog=catalog)
    engine.keys.update(i['common_keys_by_uid'])
    original={str(j+1):{'weapon':str(81+j),'parts':{'1':f'p{j}','2':f'p{2+j}'},
                        'keys':[f'k{2*j}',f'k{2*j+1}',None]} for j in range(2)}
    result=preview(multi_mixed)
    final,scores=_panel_plan_from_preview(engine,original,result)
    assert final['1']['keys']==['k2','k3',None] and final['2']['keys']==['k0','k1',None]
    assert final['1']['parts']=={'1':'p1','2':'p3'} and final['2']['parts']=={'1':'p0','2':'p2'}
    assert scores=={'1':(D('609.5232'),D('614.484')),'2':(D('405.1944'),D('406.3932'))}
