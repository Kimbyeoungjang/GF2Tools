"""Synthetic regressions: food group mapping and exact multi-stat goals."""
from fractions import Fraction as F
from itertools import permutations, product
from copy import deepcopy

import pytest
from gfl2tool.services.calculator_account_state import allowed_food_effects, food_state
from gfl2tool.services.final_panel_joint import normalize_minimum_goals
from gfl2tool.services.final_panel_presets import FinalPanelPresetStore
from gfl2tool.services.final_panel_comparison import attach_panel_comparison
from test_final_panel_joint import setup, solve, objective
from test_api_and_account_read_regressions import _session


@pytest.mark.parametrize('did,element,group', [(1052,'산성 보너스',4),(1034,'빙결 보너스',3),
    (1048,'연소 보너스',1),(1047,'탁류 보너스',5),(1066,'물리 보너스',0),
    (1033,'전도 보너스',2),(1074,'모든 위상 속성 보너스',31)])
def test_food_groups(did,element,group):
    assert allowed_food_effects(did)=={'공격력','방어력','체력',element}
    session=_session()
    row=session['panel']['private_results'].pop(1)
    row['element_food_candidate']['group_candidate']=group
    session['panel']['private_results'][did]=row
    assert food_state(session,did,element)['xp']==5
    for forbidden in ('물리 보너스','빙결 보너스','전도 보너스','산성 보너스','연소 보너스','탁류 보너스','모든 위상 속성 보너스'):
        if forbidden!=element:
            assert food_state(session,did,forbidden) is None


def test_unknown_food_group():
    assert allowed_food_effects(999999)=={'공격력','방어력','체력'}
    assert food_state(None,1052,'산성 보너스') is None


def test_multimetric_exhaustive(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    original=deepcopy(d); goals={'1':'attack','2':'hp'}; order=['1','2']
    mins={'1':[('crit_pp',F(44),False),('crit_damage_pp',F(42),True)],'2':[('crit_pp',F(45),False)]}
    def rank(candidate):
        def value(pos,metric):
            return objective(candidate,w,parts,keys,{**goals,pos:metric},[pos, '2' if pos=='1' else '1'])[0]
        return (min(value('1','crit_pp'),44),min(value('2','crit_pp'),45),int(value('1','crit_damage_pp')>=42),
                *objective(candidate,w,parts,keys,goals,order))
    best=None
    for ws,ks,ps,qs in product(permutations(('10','11','12'),2),permutations('abc',2),permutations('abc',2),permutations('xyz',2)):
        candidate={str(i+1):{'weapon':ws[i],'keys':[ks[i],None,None],'parts':{'1':ps[i],'2':qs[i]}} for i in range(2)}
        v=rank(candidate)
        if best is None or v>best: best=v
    r=solve(e,d,p,goals,order,minimum_goals=mins)
    assert r['optimal'] and rank(r['loadouts'])==best
    assert d==original
    assert r['mandatory_met']==all(t['met'] for rows in r['minimum_goals'].values() for t in rows if not t['ignore'])
    comp=attach_panel_comparison(e,p,d,r)
    for pos,rows in r['minimum_goals'].items():
        for row in rows:
            assert comp['panel_comparison'][pos][row['metric']]['after']==row['actual']


def test_impossible_optional_does_not_reduce_primary(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    goals={'1':'attack','2':'hp'}; order=['1','2']
    orig=solve(e,d,p,goals,order)
    opt=solve(e,d,p,goals,order,minimum_goals={'1':[('crit_pp',100000,True)]})
    assert opt['optimal'] and opt['mandatory_met'] and not opt['minimum_goals']['1'][0]['met']
    assert opt['scores']==orig['scores']
    required=solve(e,d,p,goals,order,minimum_goals={'1':[('crit_pp',100000,False)]})
    assert not required['mandatory_met']
    limited=solve(e,d,p,goals,order,minimum_goals={'1':[('crit_pp',100000,True)]},node_budget=1)
    assert not limited['optimal'] and not limited['minimum_goals']['1'][0]['search_complete']


def test_minimum_presets_roundtrip(tmp_path,monkeypatch):
    e,*_=setup(monkeypatch)
    goals={'1':'attack','2':'hp'}; order=['1','2']
    minima={'1':[('crit_pp','80.25',False),('crit_damage_pp','160',True)]}
    opts=dict(kinds=('keys','parts','weapon'),locked_members=(),required_slots={},fill_empty_keys=False,allow_set_changes=False,minimum_goals=minima)
    store=FinalPanelPresetStore(tmp_path)
    store.save(e,'minimum',goals,order,opts)
    for only in (True,False):
        assert store.load(e,'minimum',goals_only=only)[2]['minimum_goals']==normalize_minimum_goals(minima,e.members)


@pytest.mark.parametrize('rows', [[('crit_pp',0,False)],[('crit_pp','nan',False)],[('crit_pp',10,1)],
    [('crit_pp',10,False),('crit_pp',20,True)],[('attack',-1,False)]])
def test_invalid_minima(rows):
    with pytest.raises(ValueError): normalize_minimum_goals({'1':rows},{'1'})
