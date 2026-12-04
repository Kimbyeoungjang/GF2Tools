"""Weapon matching: exact priority optimum with individual score floors."""
from copy import deepcopy
from decimal import Decimal as D
from itertools import permutations
from random import Random

import pytest
from gf2_account_import.reference_data import current
from gfl2tool.services import panel_expansion as e
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_panel_expansion import case, weapon  # noqa: F401


def test_matching_against_exhaustive():
    rng = Random(138)
    for _ in range(200):
        n = rng.randrange(1, 5)
        positions = list(map(str, range(n)))
        uids = list(map(str, range(n+2)))
        incumbent = dict(zip(positions,uids))
        choices = {}
        for p in positions:
            floor = rng.randrange(1,5)
            choices[p] = {u:D(v) for u in uids if (v:=rng.randrange(1,9)) >= floor}
            choices[p][incumbent[p]] = D(floor)
        expected = max(tuple(choices[p][u] for p,u in zip(positions,perm))
                       for perm in permutations(uids,n) if all(u in choices[p] for p,u in zip(positions,perm)))
        result = e._weapon_assignment(choices,incumbent,lambda:None)
        assert len(set(result.values())) == n
        assert tuple(choices[p][result[p]] for p in positions) == expected


def test_equal_score_edges_not_committed_too_early():
    choices = {'1':{'a':D(5),'b':D(5)},'2':{'b':D(1),'a':D(9)}}
    assert e._weapon_assignment(choices,{'1':'a','2':'b'},lambda:None)=={'1':'b','2':'a'}
    assert e._weapon_assignment({'1':{'a':D(5),'b':D(5)},'2':{'a':D(5),'b':D(5)}},
                                {'1':'a','2':'b'},lambda:None)=={'1':'a','2':'b'}


def test_three_member_rotation():
    choices = {'1':{'a':D(1),'b':D(2)},'2':{'b':D(1),'c':D(2)},'3':{'c':D(1),'a':D(2)}}
    assert e._weapon_assignment(choices,dict(zip(choices,'abc')),lambda:None)==dict(zip(choices,'bca'))


def setup_two(case,monkeypatch):
    engine,base,repo,ctx,payload=case
    engine.members['2']='2'
    engine.weapons={'w':weapon(1,'1','verified'), 'w2':weapon(1,'2','verified',model='11044'),
                    'foreign':weapon(60,'9','verified')}
    engine.dolls['2']={'weapon_uid':'w2'}
    base['2']=deepcopy(base['1'])
    base['2']['weapon']='w2'
    # Explicit hypothetical vectors: each doll values a different secondary stat.
    vecs={'11047':(D(40),D(0),D(0),D(30)), '11044':(D(40),D(0),D(30),D(0))}
    monkeypatch.setattr(e,'weapon_vector',lambda row:vecs.get(row.get('item_id')))
    ctx['weapon_vector']=vecs['11047']
    ctx['calculated_panel'].update(fixed=D(100),bonus_percent=D(0),crit_rate=D(10),crit_damage=D(180),attack=D(101))
    ctx2=deepcopy(ctx)
    ctx2['weapon_vector']=vecs['11044']
    ctx2['calculated_panel'].update(crit_rate=D(100),crit_damage=D(150))
    contexts={1:ctx,2:ctx2}
    monkeypatch.setattr(e,'_prepare_panel_inputs',lambda *a,**kw:(payload,contexts,current()))
    repo.rows=lambda _: [{'doll_id':1,'level':60},{'doll_id':2,'level':60}]
    engine.choices=lambda did,kind,slot=None:list(engine.weapons) if kind=='weapon' else []
    return engine,base,repo,contexts


def test_integrated_rotation_and_audit(case,monkeypatch):
    engine,base,repo,contexts=setup_two(case,monkeypatch)
    original=deepcopy(base)
    f,s,info=e.expand_panel_plan(repo,engine,base,base,{},['1','2'],static_only=True)
    assert [f[p]['weapon'] for p in f]==['w2','w']
    assert info['joint_weapon_changes']==2
    assert all(a<b for a,b in s.values())
    assert e.audit_expanded_plan(repo,engine,base,f,s,info)
    assert base==original
    with pytest.raises(ValueError,match='무기 변경'):
        e.audit_expanded_plan(repo,engine,base,f,s,dict(info,static_only=False))
    f['1']['weapon']='foreign'
    with pytest.raises(ValueError,match='무기 변경'):
        e.audit_expanded_plan(repo,engine,base,f,s,info)


@pytest.mark.parametrize('defect',['unknown_slot','foreign_claim','missing_part','wrong_vector'])
def test_protect_incomplete_owner(case,monkeypatch,defect):
    engine,base,repo,contexts=setup_two(case,monkeypatch)
    if defect=='unknown_slot':
        base['2']['parts']['2']=None
    elif defect=='foreign_claim':
        engine.dolls['9']={'weapon_uid':'w2'}
    elif defect=='missing_part':
        engine.parts['x']={'weapon_uid':'w2'}
    else:
        contexts[2]['weapon_vector']=(D(999),)*4
    f,s,info=e.expand_panel_plan(repo,engine,base,base,{},['1','2'],static_only=True)
    assert f==base and info['joint_weapon_changes']==0


def test_matching_cancellation():
    def cancel():
        raise AssignmentCancelled('계산 취소')
    with pytest.raises(AssignmentCancelled):
        e._weapon_assignment({'1':{'a':D(1)}},{'1':'a'},cancel)


def test_combat_effect_warnings(case):
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    engine,base,*_=case
    engine.snapshot=current()
    engine.combat_weapon_skill=lambda uid: FormationLoadouts.combat_weapon_skill(engine,uid)
    old=base['1']
    new=deepcopy(old)
    new['weapon']='other'
    new['parts']['2']='set'
    engine.set_summary=lambda row: ([(2,3,3,'신규 세트')],0) if 'set' in row['parts'].values() else ([(1,3,3,'기존 세트')],0)
    notes=FormationLoadouts.combat_effect_changes(engine,old,new)
    assert notes==['무기 스킬 변경','기존 세트 해제: 기존 세트','신규 세트 충족: 신규 세트']
    engine.weapons['other']['rank_reference_status']='field_absent'
    assert FormationLoadouts.combat_effect_changes(engine,old,new)[0]=='무기 스킬 확인 필요'
    new['weapon']='up'
    assert '무기 스킬 변경' not in FormationLoadouts.combat_effect_changes(engine,old,new)
