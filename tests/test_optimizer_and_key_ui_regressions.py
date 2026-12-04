"""Regression coverage for remolding modes, historical results and special key goals."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import json
import pytest

from gfl2tool.repository import Repository
from gfl2tool.services.optimizer import EquipmentOptimizer, _RemoldingAllocationPlanner
from gfl2tool.qtui.jobs.remolding_optimizer import read_allocation_archive, write_allocation_archive
from gfl2tool.services.formation_key_optimizer import effect_key_requirements, effect_key_model_token, optimize_keys
from gfl2tool.services.final_panel_presets import FinalPanelPresetStore
from test_job_lifecycle import methods
from test_v109_exact_optimizer import _seeded_inventory
from test_final_panel_joint import setup, solve, objective
from test_formation_key_optimizer_v2 import synthetic


def test_fast_mode_never_uses_exact_or_global_swap(tmp_path, monkeypatch):
    with Repository(tmp_path/'mode.db') as repo:
        repo.replace_remoldings(_seeded_inventory(9))
        forbidden = Mock(side_effect=AssertionError('not heuristic-only'))
        monkeypatch.setattr(_RemoldingAllocationPlanner, '_exact_small_improvement', forbidden)
        monkeypatch.setattr(_RemoldingAllocationPlanner, '_global_swap_rebalance', forbidden)
        monkeypatch.setattr(_RemoldingAllocationPlanner, '_paired_phenomenon_rebalance', forbidden)
        monkeypatch.setattr('gfl2tool.services.remolding_cpsat.solve', forbidden)
        result = EquipmentOptimizer(repo).allocate_remoldings(['nemesis','daiyan'],search_mode='fast')
        assert result['solver']['status']=='heuristic_only'
        assert result['solver']['search_mode']=='fast' and not result['solver']['optimal']
        assert len({p['uid'] for row in result['rows'] for p in row['pieces']}) == 12
        forbidden.assert_not_called()
        with pytest.raises(ValueError, match='계산 방식'):
            EquipmentOptimizer(repo).allocate_remoldings(['nemesis'],search_mode='fast',exhaustive_limit=10)


def test_exact_mode_small_proof_and_archive_roundtrip(tmp_path):
    with Repository(tmp_path/'mode.db') as repo:
        repo.replace_remoldings(_seeded_inventory(9))
        result = EquipmentOptimizer(repo).allocate_remoldings(['nemesis','daiyan'],search_mode='exact')
        assert result['solver']['backend']=='exhaustive'
        assert result['solver']['optimal'] and result['solver']['search_mode']=='exact'
        archive=tmp_path/'result.json'
        write_allocation_archive(archive,result)
        assert read_allocation_archive(archive)==json.loads(json.dumps(result))
        from gfl2tool._version import __version__
        assert json.loads(archive.read_text())['program_version']==__version__
        archive.write_text(json.dumps(result))
        assert read_allocation_archive(archive)==json.loads(json.dumps(result))
        archive.write_text(json.dumps({'schema':'gf2-remolding-result-1','result':{'rows':[{'pieces':42}]}}))
        with pytest.raises(ValueError):read_allocation_archive(archive)


def test_exact_mode_does_not_publish_unproved_candidate(tmp_path, monkeypatch):
    from gfl2tool.services.remolding_cpsat import SolverResult
    with Repository(tmp_path/'mode.db') as repo:
        repo.replace_remoldings(_seeded_inventory(9))
        monkeypatch.setattr(_RemoldingAllocationPlanner,'allocation_count',lambda self,cap: cap+1)
        monkeypatch.setattr(_RemoldingAllocationPlanner,'_exact_small_improvement',lambda self,a:a)
        solver=Mock(return_value=SolverResult(None,'model_too_large',False,0.0))
        monkeypatch.setattr('gfl2tool.services.remolding_cpsat.solve',solver)
        with pytest.raises(ValueError,match='최적성 증명 실패'):
            EquipmentOptimizer(repo).allocate_remoldings(['nemesis','daiyan'],search_mode='exact')
        assert solver.call_args.kwargs['time_limit'] is None
        assert solver.call_args.kwargs['max_binary_variables']==100_000


@pytest.mark.parametrize('identity,kind',[(('normal','119'),'special'),(('special','119'),'special'),('119','special'),(None,'normal')])
def test_support_detail_stale_or_missing_identity_safe(identity,kind):
    qt=SimpleNamespace(ItemDataRole=SimpleNamespace(UserRole=1))
    fn=methods('dialogs/support_observation.py','SupportObservationDialog','refresh_chip_detail',Qt=qt).refresh_chip_detail
    page=SimpleNamespace(o=SimpleNamespace(chips={}),kind=SimpleNamespace(currentData=lambda:kind),chip_detail=Mock())
    fn(page,SimpleNamespace(data=lambda *_:identity))
    page.chip_detail.clear.assert_called_once()


def test_model_requirements_choose_best_copy_with_shared_inventory(monkeypatch,tmp_path):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    old=deepcopy(d)
    # The fixture's key stat contributions are indexed by UID, not the model label.
    for u in ('a','c'):
        e.keys[u]['key_id']='901001'
    token=effect_key_model_token(e.keys['a'])
    assert token=='effect-model:901001'
    goals={'1':'attack','2':'attack'}; order=['1','2']
    requirement={('1','keys',0):token,('2','keys',0):token}
    for minima in ({},{'1':[('crit_pp',1,True)]}):
        r=solve(e,d,p,goals,order,kinds=('keys',),required_slots=requirement,minimum_goals=minima)
        assert r['optimal'] and r['required_effect_models']==requirement
        assert {row['keys'][0] for row in r['loadouts'].values()}=={'a','c'}
        # For the same effect model, the higher-priority doll receives the best known attack contribution.
        assert keys[r['loadouts']['1']['keys'][0]][29]>=keys[r['loadouts']['2']['keys'][0]][29]
        assert r['required_slots'][('1','keys',0)]==r['loadouts']['1']['keys'][0]
        assert d==old
    options=dict(kinds=('keys',),locked_members=(),required_slots=requirement,fill_empty_keys=False,allow_set_changes=False,preserve_effect_keys=False)
    store=FinalPanelPresetStore(tmp_path)
    store.save(e,'효과 우선',goals,order,options)
    assert store.load(e,'효과 우선')[2]==options
    e.keys['c']['key_id']='901008'
    with pytest.raises(ValueError,match='배정 없음'):
        solve(e,d,p,goals,order,kinds=('keys',),required_slots=requirement)


def test_default_effect_model_protection_and_explicit_override(monkeypatch):
    e,d,p,*_=setup(monkeypatch)
    e.keys['a']['key_id']='901001'
    e.keys['c']['key_id']='901001'
    token=effect_key_model_token(e.keys['a'])
    assert effect_key_requirements(e,d,{})=={('1','keys',0):token}
    assert not effect_key_requirements(e,d,{},locked=('1',))
    assert effect_key_requirements(e,d,{('2','keys',0):'a'})=={('2','keys',0):'a'}
    r=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'],kinds=('keys',),preserve_effect_keys=True)
    assert r['loadouts']['1']['keys'][0] in ('a','c')
    assert r['required_effect_models']=={('1','keys',0):token}
    assert not effect_key_model_token({'key_type':'4','key_id':'901001'})


def test_legacy_key_optimizer_keeps_actual_effect_uid(monkeypatch):
    e,d=synthetic(monkeypatch)
    e.keys['a']['key_id']='901001'
    values={'a':1,'b':2,'c':3,'d':4,'e':5,'f':6,'':0}
    monkeypatch.setattr(e,'key_contributions',lambda uid,**kw:{29:values.get(uid)})
    r=optimize_keys(e,d,29,preserve_effect_keys=True)
    assert r.loadouts['1']['keys'][0]=='a'
    assert r.after>=r.before


def test_secondary_thumbnail_path_no_startup_priority_requirement():
    fn=methods('images.py','PortraitLoader','_thumbnail_path',Path=Path,hashlib=__import__('hashlib'))._thumbnail_path
    loader=SimpleNamespace(_thumbnail_dir=Path('cache'),_edge_for=lambda _:192)
    assert fn(loader,'data/remote-api-cache/site/assets/icons/item.webp',(1,2)).suffix=='.png'
    assert fn(loader,'data/remote-api-cache/site/assets/icons/item.webp',(0,0)) is None
    assert fn(loader,'data/local/item.webp',(1,2)) is None


def test_dish_paint_uses_separate_text_rectangles():
    import ast
    src=Path(__file__).resolve().parents[1]/'src/gfl2tool/qtui/pages/cooking.py'
    tree=ast.parse(src.read_text())
    delegate=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='DishRows')
    paint=next(n for n in delegate.body if isinstance(n,ast.FunctionDef) and n.name=='paint')
    assert len([n for n in ast.walk(paint) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='drawText'])==2


def test_reviewed_scenario_model_coefficients():
    from gfl2tool.services.formation_key_optimizer import reviewed_scenario_key_models
    from gfl2tool.services.combat_key_effects import resolve_key_effects, REVISION
    models = reviewed_scenario_key_models()
    assert len(models) == 10
    assert models['901051'][:2] == ('basic_attack', 200)
    assert models['901062'][:2] == ('ultimate_attack', 100)
    assert models['901027'][:2] == ('out_of_turn', 70)
    assert models['901065'][:2] == ('target_shield_elemental', 100)
    assert models['901082'][:2] == ('self_shield_fire', 100)
    assert '901001' not in models and '901074' not in models
    for model, (predicate, units, buff, _) in models.items():
        state = {'out_of_turn': {'out_of_turn': True}, 'melee': {'melee': True},
                 'target_shield_elemental': {'element': 'ice'},
                 'self_shield_fire': {'element': 'fire'}}.get(predicate, {})
        result = resolve_key_effects(revision=REVISION, key_ids=[int(model)],
                    confirmations={f'{model}:{buff}': True}, hit_state=state)
        assert result['effects'][0]['percent'] * 10 == units
        assert result['effects'][0]['included_in_hit']


def test_scenario_key_priority_and_static_goal_integration(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_scenario_effect_keys
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    e.keys['a']['key_id']='91001'
    e.keys['b']['key_id']='91002'
    e.keys['c']['key_id']='901051'
    old=deepcopy(d)
    goals=dict.fromkeys(d,'attack')
    scenarios=dict.fromkeys(d, ['basic_attack', 'target_broken'])
    for order in (['1','2'],['2','1']):
        r=recommend_scenario_effect_keys(e,d,scenarios,order,{},goals=goals)
        assert len(r['proposals'])==1 and r['proposals'][0]['position']==order[0]
        req={(x['position'],'keys',x['slot']):x['requirement'] for x in r['proposals']}
        actual=solve(e,d,p,goals,order,kinds=('keys',),required_slots=req,preserve_effect_keys=True)
        assert actual['loadouts'][order[0]]['keys'][0]=='c'
        assert d==old
    assert not recommend_scenario_effect_keys(e,d,scenarios,['1','2'],{},locked=('1','2'))['proposals']
    with pytest.raises(ValueError,match='일반 공격과 결전기'):
        recommend_scenario_effect_keys(e,d,{'1':['basic_attack','ultimate_attack']},['1','2'],{})


def test_scenario_keys_ownership_and_known_stats(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_scenario_effect_keys
    from test_final_panel_keys import scenario
    e,d,p,values=scenario(monkeypatch)
    for uid,model in [('a','91001'),('b','91002'),('c','901051'),('d','901035'),('e','901001'),('f','901062')]:
        e.keys[uid]['key_id']=model
    sc={'1':['basic_attack','target_broken'], '2':['basic_attack']}
    r=recommend_scenario_effect_keys(e,d,sc,['1','2'],{})
    assert [(x['position'],x['model']) for x in r['proposals']]==[('1','901051')]
    r=recommend_scenario_effect_keys(e,d,sc,['2','1'],{})
    assert [(x['position'],x['model']) for x in r['proposals']]==[('2','901051'),('1','901035')]
    assert not recommend_scenario_effect_keys(e,d,{'1':['ultimate_attack']},['1','2'],{})['proposals']
    values['c'][9]=None
    r=recommend_scenario_effect_keys(e,d,sc,['1','2'],{},minimum_goals={'1':[('crit_pp',90,False)]})
    assert [(x['position'],x['model']) for x in r['proposals']]==[('1','901035'),('2','901051')]
    r=recommend_scenario_effect_keys(e,d,sc,['1','2'],{('2','keys',0):'effect-model:901051'})
    assert [(x['position'],x['model']) for x in r['proposals']]==[('1','901035')]
    e.keys['a']['key_id']='901001'
    r=recommend_scenario_effect_keys(e,d,sc,['1','2'],{})
    assert all(x['position']!='1' for x in r['proposals'])


def test_skill_guided_reference_all_rank_profiles():
    from gfl2tool.services.formation_key_optimizer import reviewed_direct_hit_choices
    from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
    from gfl2tool.services.doll_combat.registry import BY_DOLL
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    from gfl2tool.services.doll_combat.skill_sources import direct_skill_category
    from gfl2tool.services.combat_skill_coefficient_catalog import SKILL_COEFFICIENTS
    grades, _ = _rank_catalog()
    covered = set()
    count = 0
    for (did, rank), source in grades.items():
        e = SimpleNamespace(identity=VALIDATED_PANEL_REFERENCE, members={'1': str(did)},
                            dolls={str(did): {'rank': str(rank)}})
        rows = reviewed_direct_hit_choices(e, '1')
        if rows:
            covered.add(did)
        for row in rows:
            sid = row['skill_id']
            count += 1
            assert row['rank'] == rank and 1 <= row['slot'] <= 4
            assert any((r['doll_id'], r['rank'], r['skill_id'], r['position']) == (did, rank, sid, row['slot']) for r in source)
            assert row['category'] == direct_skill_category(did, rank, {'rank': rank, 'skill_id': sid})
            assert row['predicate'] == {3:'basic_attack',5:'ultimate_attack'}.get(row['category'])
            assert (sid in SKILL_COEFFICIENTS or any(r[0] == 'attack_coefficient' and r[1]=='effective_attack' and r[2]>0
                    for r in getattr(BY_DOLL[did], 'DIRECT_RECEIPTS', {}).get(sid, ())))
    assert len(grades) == 469 and len(covered) == 61 and count == 1041


def test_skill_guided_choices_fail_closed():
    from gfl2tool.services.formation_key_optimizer import reviewed_direct_hit_choices, _skill_guided_scenarios
    from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
    e = SimpleNamespace(identity=VALIDATED_PANEL_REFERENCE, members={'1':'1001','2':'1034'},
                        dolls={'1001':{'rank':'0'}, '1034':{'rank':'0'}})
    choices = reviewed_direct_hit_choices(e,'1')
    assert {r['skill_id'] for r in choices} == {10010101,10010501,10010701}
    flags, evidence = _skill_guided_scenarios(e, {'1':['target_broken']}, {'1':10010101,'2':10340701})
    assert flags == {'1':{'target_broken','basic_attack'},'2':{'ultimate_attack'}}
    assert evidence['2']['rank']==0
    for bad in (10340101, 10010702, 10010401, True, '10010101'):
        with pytest.raises(ValueError):
            _skill_guided_scenarios(e, {}, {'1':bad})
    with pytest.raises(ValueError,match='일치'):
        _skill_guided_scenarios(e, {'1':['ultimate_attack']}, {'1':10010101})
    flags, _ = _skill_guided_scenarios(e, {}, {'1':10010501})
    assert flags == {'1':set()}
    for rank in ('',None,'7',True,'0.0'):
        e.dolls['1001']['rank']=rank
        assert reviewed_direct_hit_choices(e,'1')==[]
    e.identity='other'
    assert not reviewed_direct_hit_choices(e,'2')


def test_skill_guided_recommendation_and_unknown_incumbent(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_scenario_effect_keys
    from test_final_panel_keys import scenario
    e,d,p,values=scenario(monkeypatch)
    e.members={'1':'1001','2':'1034'}
    e.catalog['dolls']={'1001':1,'1034':1}
    e.dolls={'1001':{'rank':'0'},'1034':{'rank':'0'}}
    e.key_slots={e.members.get(did,did):rows for did,rows in e.key_slots.items()}
    for uid, model in [('a','91001'),('b','91002'),('c','901051'),('d','901062')]:
        e.keys[uid]['key_id']=model
    for u,did in [('a','1001'),('b','1034')]:
        e.key_owners[u]['owner_doll_id']=did
    selected={'1':10010101,'2':10340701}
    old=deepcopy(d)
    r=recommend_scenario_effect_keys(e,d,{},['1','2'],{},skill_selections=selected)
    assert [(x['position'],x['model']) for x in r['proposals']]==[('1','901051'),('2','901062')]
    assert d==old
    assert r['skill_evidence']['1']['predicate']=='basic_attack'
    values['a'][29]=None
    r=recommend_scenario_effect_keys(e,d,{},['1','2'],{},skill_selections=selected)
    assert [x['position'] for x in r['proposals']]==['2']
    assert '1' in r['skipped']
    r=recommend_scenario_effect_keys(e,d,{},['1','2'],{},skill_selections={'1':10010501})
    assert not r['proposals'] and '1' in r['skipped']


def test_scenario_effect_prefers_confirmed_empty_slots(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_scenario_effect_keys
    from test_final_panel_keys import scenario
    e,d,p,values=scenario(monkeypatch)
    e.keys['a']['key_id']='91001'
    e.keys['b']['key_id']='91002'
    e.keys['c']['key_id']='901051'
    options=({'1':['basic_attack']}, ['1','2'], {})
    ordinary=recommend_scenario_effect_keys(e,d,*options)
    assert ordinary['proposals'][0]['slot']==0
    empty=recommend_scenario_effect_keys(e,d,*options,fill_empty_keys=True)
    assert empty['proposals'][0]['slot']==1
    req={(x['position'],'keys',x['slot']):x['requirement'] for x in empty['proposals']}
    actual=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'],kinds=('keys',),required_slots=req,fill_empty_keys=True,preserve_effect_keys=True)
    assert actual['loadouts']['1']['keys'][1]=='c'
    # Unknown slots cannot be treated as confirmed empties, or even force
    # another change in a member whose static panel cannot be recalculated.
    monkeypatch.setattr(e,'observed_empty_key_slots',lambda did: {1} if did=='1' else {1,2})
    missing=recommend_scenario_effect_keys(e,d,*options,fill_empty_keys=True)
    assert not missing['proposals'] and '1' in missing['skipped']
    with pytest.raises(ValueError):
        recommend_scenario_effect_keys(e,d,*options,fill_empty_keys=1)


def test_weighted_effect_flow_matches_independent_exhaustive():
    from fractions import Fraction
    from itertools import product
    from random import Random
    from gfl2tool.services.formation_key_optimizer import _effect_slot_assignment
    rng = Random(596)
    for _ in range(120):
        rows = {p: list(range(rng.randrange(1,4))) for p in ('2','1','3')}
        candidates = {u: str(rng.randrange(3)) for u in 'abcde'}
        scores = {(p,u): Fraction(rng.randrange(1,21),rng.randrange(1,8))
                  for p in rows for u in candidates if rng.randrange(4)}
        def rank(assign):
            return tuple(sum((scores[p,u] for u,q in assign if p == q), Fraction()) for p in rows)
        best = tuple(Fraction() for p in rows)
        for owners in product((None,*rows), repeat=len(candidates)):
            assign = [(u,p) for u,p in zip(candidates,owners) if p is not None]
            if any((p,u) not in scores for u,p in assign):
                continue
            if any(sum(q==p for u,q in assign)>len(rows[p]) for p in rows):
                continue
            if len({(p,candidates[u]) for u,p in assign}) != len(assign):
                continue
            best = max(best, rank(assign))
        actual = _effect_slot_assignment(rows,candidates,scores)
        assert rank([(u,p) for p,s,u in actual]) == best
        assert len({u for p,s,u in actual}) == len(actual)
        assert len({(p,candidates[u]) for p,s,u in actual}) == len(actual)
        assert len({(p,s) for p,s,u in actual}) == len(actual)


def test_weighted_three_effect_models_and_panel_integration(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_scenario_effect_keys
    from test_final_panel_keys import scenario
    e,d,p,values=scenario(monkeypatch)
    for u,m in zip('abcde',('91001','91002','901051','901062','901035')):
        e.keys[u]['key_id']=m
    profiles={'1':[dict(skill_id=None,conditions=['basic_attack','target_broken'],weight=1),
                   dict(skill_id=None,conditions=['ultimate_attack','target_broken'],weight=3)],
              '2':[dict(skill_id=None,conditions=['basic_attack'],weight=1)]}
    old=deepcopy(d)
    def run(**kwargs):
        return recommend_scenario_effect_keys(e,d,{},['1','2'],{},hit_profiles=profiles,**kwargs)
    result=run(fill_empty_keys=True,max_effect_slots=3)
    assert [(r['position'],r['slot'],r['model'],r['weighted_units']) for r in result['proposals']]==[
        ('1',1,'901035',[100,1]),('1',2,'901062',[75,1]),('1',0,'901051',[50,1])]
    req={(r['position'],'keys',r['slot']):r['requirement'] for r in result['proposals']}
    actual=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'],kinds=('keys',),required_slots=req,fill_empty_keys=True,preserve_effect_keys=True)
    assert actual['loadouts']['1']['keys']==['c','e','d']
    assert d==old
    single=run(fill_empty_keys=True,max_effect_slots=1)
    assert [(r['position'],r['model']) for r in single['proposals']]==[('1','901035'),('2','901051')]
    profiles['1'].append(dict(skill_id=None,conditions=[],weight=4))
    result=run(fill_empty_keys=True,max_effect_slots=3)
    assert [r['weighted_units'] for r in result['proposals']]==[[50,1],[75,2],[25,1]]
    for bad in (0,-1,True,1001,1.5):
        profiles['1'][0]['weight']=bad
        with pytest.raises(ValueError):
            run()


def test_weighted_skill_profiles_validate_rank_and_preserve_unconditional_mass():
    from fractions import Fraction
    from gfl2tool.services.formation_key_optimizer import _weighted_effect_profiles
    from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
    engine=SimpleNamespace(identity=VALIDATED_PANEL_REFERENCE,members={'1':'1001'},dolls={'1001':{'rank':'0'}})
    profiles={'1':[dict(skill_id=10010101,conditions=['target_broken'],weight=2),
                   dict(skill_id=10010701,conditions=[],weight=3),
                   dict(skill_id=None,conditions=[],weight=5)]}
    weights,evidence=_weighted_effect_profiles(engine,profiles)
    assert weights['1']=={'basic_attack':Fraction(1,5),'ultimate_attack':Fraction(3,10),'target_broken':Fraction(1,5)}
    assert evidence['1'][1]['skill']['rank']==0
    profiles['1'][0]['conditions']=['ultimate_attack']
    with pytest.raises(ValueError,match='일치'):
        _weighted_effect_profiles(engine,profiles)
    profiles['1'][0]['conditions']=[]
    profiles['1'][0]['skill_id']=10010702
    with pytest.raises(ValueError):
        _weighted_effect_profiles(engine,profiles)


def test_explicit_effect_catalog_matches_reviewed_numeric_receipts():
    from gfl2tool.services.formation_key_optimizer import (confirmed_scenario_key_models,
        confirmed_scenario_labels, reviewed_scenario_key_models)
    from gfl2tool.services.combat_key_effects import resolve_key_effects, REVISION
    from gfl2tool.services.doll_combat.registry import HIT_GUARDS
    models = confirmed_scenario_key_models()
    assert len(models) == 32 and not set(models) & set(reviewed_scenario_key_models())
    labels = confirmed_scenario_labels()
    assert set(labels) == {r[0] for r in models.values()} | {'confirmed:901042:2','confirmed:901083:2'}
    assert not {'901001','901050','901055','901074'} & set(models)
    for model, (flag, units, buff, _) in models.items():
        state = {}
        for field, op, value, _ in HIT_GUARDS.get(int(model), ()):
            state[field] = 'ice' if op == 'eq' else next(v for v in value if v is not None)
        result = resolve_key_effects(revision=REVISION, key_ids=[int(model)],
            confirmations={f'{model}:{buff}': 1 if model == '901042' else True,
                           **({'901083:10830907': False} if model == '901083' else {})}, hit_state=state)
        assert flag == f'confirmed:{model}'
        assert result['effects'][0]['percent'] * 10 == units
        assert result['effects'][0]['included_in_hit']
        assert labels[flag].startswith(result['effects'][0]['condition'])


def test_confirmed_effects_only_score_explicit_weight_and_integrate(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_scenario_effect_keys
    from test_final_panel_keys import scenario
    e,d,p,values=scenario(monkeypatch)
    for u,m in zip('abcde',('91001','91002','901038','901068','901051')):
        e.keys[u]['key_id']=m
    profiles={'1':[dict(skill_id=None,conditions=['basic_attack','confirmed:901038'],weight=1),
                   dict(skill_id=None,conditions=['confirmed:901068'],weight=3)],
              '2':[dict(skill_id=None,conditions=['target_broken'],weight=1)]}
    result=recommend_scenario_effect_keys(e,d,{},['1','2'],{},hit_profiles=profiles,
                                          fill_empty_keys=True,max_effect_slots=3)
    assert (result['automatic_models'],result['confirmed_models'],result['reviewed_models'])==(10,32,42)
    assert [(r['model'],r['weighted_units'],r['activation_source']) for r in result['proposals']]==[
        ('901068',[75,1],'explicit_confirmation'),('901051',[50,1],'scenario_predicate'),
        ('901038',[35,2],'explicit_confirmation')]
    req={(r['position'],'keys',r['slot']):r['requirement'] for r in result['proposals']}
    actual=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'],kinds=('keys',),required_slots=req,fill_empty_keys=True,preserve_effect_keys=True)
    assert set(actual['loadouts']['1']['keys'])=={'c','d','e'}
    assert not recommend_scenario_effect_keys(e,d,{'1':['target_broken']},['1','2'],{})['proposals']


@pytest.mark.parametrize('flags',[
    ['confirmed:901066','confirmed:901048'],
    ['confirmed:901066','target_shield_elemental'],
    ['confirmed:901066','self_shield_fire'],
    ['confirmed:901066','confirmed:901059'],
    ['confirmed:901001'], ['confirmed:901083:3'], ['basic_attack','ultimate_attack'],
    [None], [[]],
])
def test_confirmed_effect_invalid_hit_conditions(flags):
    from gfl2tool.services.formation_key_optimizer import _weighted_effect_profiles
    engine=SimpleNamespace(members={'1':'1001'})
    with pytest.raises(ValueError):
        _weighted_effect_profiles(engine, {'1':[dict(skill_id=None,conditions=flags,weight=1)]})


def test_confirmed_effect_distinct_hits_can_have_distinct_elements():
    from fractions import Fraction
    from gfl2tool.services.formation_key_optimizer import _weighted_effect_profiles
    engine=SimpleNamespace(members={'1':'1001'})
    weights,_=_weighted_effect_profiles(engine, {'1':[
        dict(skill_id=None,conditions=['confirmed:901066'],weight=1),
        dict(skill_id=None,conditions=['confirmed:901048','self_shield_fire'],weight=2)]})
    assert weights['1']=={'confirmed:901066':Fraction(1,3),'confirmed:901048':Fraction(2,3),'self_shield_fire':Fraction(2,3)}


def test_damage_context_stat_effect_catalog_and_exact_ratio():
    from fractions import Fraction as F
    from gfl2tool.services.formation_key_optimizer import (confirmed_scenario_key_models,
        validate_scenario_damage_context, _scenario_damage_index)
    from gfl2tool.services.combat_key_effects import REVISION, resolve_key_effects
    from gfl2tool.services.combat_formula_research import research_damage_scenario
    base = dict(attack=1000, attack_buff=20, target_defense=600, crit_rate=95,
                crit_damage=150, damage_bonus=50)
    values = validate_scenario_damage_context(base)
    models = confirmed_scenario_key_models(include_stat_effects=True)
    ordinary = confirmed_scenario_key_models()
    assert set(models) - set(ordinary) == {'901044','901050','901055','901069'}
    assert len(models) == 36
    for model in set(models)-set(ordinary):
        _, units, buff, _ = models[model]
        effect = resolve_key_effects(revision=REVISION,key_ids=[int(model)],
            confirmations={f'{model}:{buff}':True})['effects'][0]
        assert effect['percent'] * 10 == units
        channel=effect['channel']
        effective_attack=F(base['attack'])*(1+F(base['attack_buff']+(F(units,10) if channel=='attack_buff' else 0),100))
        rate=min(100,F(base['crit_rate'])+(F(units,10) if channel=='crit_rate' else 0))/100
        critical=F(base['crit_damage']+(F(units,10) if channel=='crit_mult' else 0),100)
        # Independent existing hit formula, before its integer rounding.
        ref=research_damage_scenario(final_attack=str(float(effective_attack)),target_defense=600,
            skill_multiplier=1,damage_bonus_percent=50)
        assert _scenario_damage_index(values,channel,units)==ref['damage_before_rounding_exact']*(1+rate*(critical-1))
    assert _scenario_damage_index(values,'crit_rate',100)/_scenario_damage_index(values)==F(60,59)
    values['crit_rate']=F(110)
    assert _scenario_damage_index(values,'crit_rate',100)==_scenario_damage_index(values)


def test_damage_context_recommendation_preserves_ordinary_mode_and_uses_per_hit_weights(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_scenario_effect_keys
    from test_final_panel_keys import scenario
    e,d,p,values=scenario(monkeypatch)
    for u,m in zip('abcde',('91001','91002','901044','901055','901050')):
        e.keys[u]['key_id']=m
    profiles={'1':[dict(skill_id=None,conditions=['confirmed:901044','confirmed:901055'],weight=1),
                   dict(skill_id=None,conditions=['confirmed:901050'],weight=3)],
              '2':[dict(skill_id=None,conditions=['confirmed:901055'],weight=1)]}
    base=dict(attack=1000,attack_buff=0,target_defense=0,crit_rate=100,crit_damage=150,damage_bonus=0)
    contexts={'1':[dict(base),dict(base)],'2':[dict(base,crit_rate=50)]}
    old=deepcopy(d)
    def run(**kwargs):
        return recommend_scenario_effect_keys(e,d,{},['1','2'],{},hit_profiles=profiles,**kwargs)
    result=run(damage_contexts=contexts,fill_empty_keys=True)
    assert result['score_kind']=='unrounded_attack_scaled_research_gain'
    assert result['reviewed_models']==46
    assert [(r['position'],r['model'],r['weighted_units']) for r in result['proposals']]==[
        ('1','901050',[50,1]),('2','901055',[40,1])]
    req={(r['position'],'keys',r['slot']):r['requirement'] for r in result['proposals']}
    actual=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'],kinds=('keys',),required_slots=req,fill_empty_keys=True,preserve_effect_keys=True)
    assert 'e' in actual['loadouts']['1']['keys'] and 'd' in actual['loadouts']['2']['keys']
    assert d==old
    with pytest.raises(ValueError):
        run()
    combo=run(damage_contexts=contexts,max_effect_slots=2,fill_empty_keys=True)
    assert combo['joint_damage_units']['1']==[70,1]
    assert {r['model'] for r in combo['proposals'] if r['position']=='1'}=={'901044','901050'}
    with pytest.raises(ValueError):
        run(damage_contexts={'1':[base]})
    contexts['1'][0]['attack']=0
    with pytest.raises(ValueError):
        run(damage_contexts=contexts)


@pytest.mark.parametrize('field,value', [('attack',True),('attack','NaN'),('attack_buff',-100),
    ('target_defense',-1),('crit_rate',-1),('crit_damage',99),('damage_bonus',-100)])
def test_damage_context_rejects_invalid_baseline(field,value):
    from gfl2tool.services.formation_key_optimizer import validate_scenario_damage_context
    base=dict(attack=1000,attack_buff=0,target_defense=0,crit_rate=100,crit_damage=150,damage_bonus=0)
    base[field]=value
    with pytest.raises(ValueError):
        validate_scenario_damage_context(base)


def test_account_damage_fields_complete_and_bound(monkeypatch):
    from fractions import Fraction as F
    from gfl2tool.services.formation_key_optimizer import account_damage_context_fields
    from test_final_panel_keys import scenario
    e, _, panel, _ = scenario(monkeypatch)
    exact = {'attack': F(123456,100), 'crit_pp': F(75), 'crit_damage_pp': F(175)}
    monkeypatch.setattr(panel,'calculated_combat_metric',lambda did,m: dict(status='calculated',exact=exact[m]))
    assert account_damage_context_fields(e,panel,'1')=={'attack':'1234.56','crit_rate':'75','crit_damage':'175'}
    panel.bundle_sha256='stale'
    with pytest.raises(ValueError, match='원본'):
        account_damage_context_fields(e,panel,'1')
    panel.bundle_sha256=e.digest
    exact['crit_pp']=F(1,3)
    with pytest.raises(ValueError, match='유한 소수'):
        account_damage_context_fields(e,panel,'1')
    monkeypatch.setattr(panel,'calculated_combat_metric',lambda did,m: dict(status='incomplete',exact=None))
    with pytest.raises(ValueError, match='미완료'):
        account_damage_context_fields(e,panel,'1')


def test_combination_synergy_zero_singleton_and_shared_uid():
    from fractions import Fraction as F
    from gfl2tool.services.formation_key_optimizer import (_combination_damage_assignment,
        confirmed_scenario_key_models, _scenario_damage_scores)
    catalog=confirmed_scenario_key_models(include_stat_effects=True)
    candidates={'r':'901055','c':'901050'}
    entries=[dict(weight=1,conditions=['confirmed:901055','confirmed:901050'])]
    profiles={'1':entries,'2':entries}
    base=dict(attack=1000,attack_buff=0,target_defense=0,crit_rate=0,crit_damage=150,damage_bonus=0)
    contexts={p:[base] for p in profiles}
    single=_scenario_damage_scores(profiles,contexts,catalog)
    scores={(p,u):single.get((p,m),F(0)) for p in profiles for u,m in candidates.items()}
    assert scores['1','c']==0
    chosen, totals=_combination_damage_assignment({'1':[0,1],'2':[0,1]},candidates,scores,profiles,contexts,catalog)
    assert {u for p,_,u in chosen if p=='1'}=={'r','c'}
    assert totals=={'1':F(60),'2':F(0)}
    with pytest.raises(ValueError,match='한도'):
        _combination_damage_assignment({'1':[0,1],'2':[0,1]},candidates,scores,profiles,contexts,catalog,budget=1)
    from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
    with pytest.raises(AssignmentCancelled):
        _combination_damage_assignment({'1':[0,1],'2':[0,1]},candidates,scores,profiles,contexts,catalog,should_cancel=lambda:True)


def test_combination_search_matches_independent_exhaustive():
    from fractions import Fraction as F
    from itertools import combinations, product
    from random import Random
    from gfl2tool.services.formation_key_optimizer import (_combination_damage_assignment,
        confirmed_scenario_key_models, _scenario_damage_scores)
    catalog=confirmed_scenario_key_models(include_stat_effects=True)
    candidates={'a':'901044','b':'901050','c':'901055','d':'901069','e':'901055'}
    profiles={p:[dict(weight=1,conditions=['confirmed:'+m for m in set(candidates.values())])] for p in ('1','2')}
    rng=Random(599)
    for _ in range(40):
        contexts={p:[dict(attack=1000,attack_buff=20,target_defense=rng.choice((0,500,1000)),crit_rate=rng.choice((0,50,95,100)),crit_damage=150,damage_bonus=30)] for p in profiles}
        single=_scenario_damage_scores(profiles,contexts,catalog)
        scores={(p,u):single.get((p,m),F(0)) for p in profiles for u,m in candidates.items() if rng.randrange(4)}
        def objective(p, uids):
            models={candidates[u] for u in uids}
            c=contexts[p][0]
            a=F(1000)*(F(120+(8 if '901044' in models else 0),100))
            d=F(c['target_defense'])
            rate=F(min(100,c['crit_rate']+10*sum(m in models for m in ('901055','901069'))),100)
            cd=F(150+(10 if '901050' in models else 0),100)
            base=F(1200)**2/(1200+d)*(1+F(c['crit_rate'],100)*F(1,2))
            return (a*a/(a+d)*(1+rate*(cd-1))/base-1)*1000
        options={p:[g for k in range(3) for g in combinations(candidates,k) if len({candidates[u] for u in g})==len(g) and all((p,u) in scores for u in g)] for p in profiles}
        expected=max((objective('1',a),objective('2',b)) for a,b in product(options['1'],options['2']) if not set(a)&set(b))
        selected, totals=_combination_damage_assignment({'1':[0,1],'2':[0,1]},candidates,scores,profiles,contexts,catalog)
        assert tuple(totals.values())==expected
        assert len({u for _,_,u in selected})==len(selected)


def _rc600_replacement_fixture(monkeypatch):
    from gf2_account_import.account_panel import combine, term
    from gfl2tool.services.formation_key_optimizer import account_damage_context_fields
    from test_final_panel_keys import scenario
    e,d,p,values=scenario(monkeypatch)
    for u,m in zip('abcde',('901051','91002','901062','91001','901051')):
        e.keys[u]['key_id']=m
    for did,u in [(1,'a'),(2,'b')]:
        p.results[did]['metrics']['crit_damage_pp']=combine({'doll':term(150,'base'),'keys':term(values[u][10]+3,'keys')})
        p.results[did]['metrics']['crit_damage_pp']['unresolved_rules']=[]
    profiles={pos:[dict(skill_id=None,conditions=['ultimate_attack'],weight=1)] for pos in d}
    contexts={pos:[dict(account_damage_context_fields(e,p,pos),attack_buff=0,target_defense=300,damage_bonus=0)] for pos in d}
    return e,d,p,values,profiles,contexts


def test_key_replacement_exact_attack_loss_and_active_effect(monkeypatch):
    from fractions import Fraction as F
    from gfl2tool.services.formation_key_optimizer import recommend_key_replacements, _scenario_damage_index, validate_scenario_damage_context
    e,d,p,values,profiles,contexts=_rc600_replacement_fixture(monkeypatch)
    old=deepcopy(d)
    values['c'][29]=0
    values['d'][29]=-100
    values['e'][29]=-100
    r=recommend_key_replacements(e,p,d,['1','2'],{},hit_profiles=profiles,damage_contexts=contexts,locked=('2',))
    assert len(r['proposals'])==1
    row=r['proposals'][0]
    assert row['requirement']=='c' and row['old_uid']=='a'
    b=validate_scenario_damage_context(contexts['1'][0])
    after=dict(b,attack=b['attack']-10,crit_rate=b['crit_rate']+2,crit_damage=b['crit_damage']+2)
    assert F(*row['final_metrics']['attack'])==after['attack']
    assert F(*row['weighted_units'])==1000*(_scenario_damage_index(after,'hit_damage',100)/_scenario_damage_index(b)-1)
    assert d==old
    profiles['1'][0]['conditions']=['basic_attack']
    r=recommend_key_replacements(e,p,d,['1','2'],{},hit_profiles=profiles,damage_contexts=contexts,locked=('2',))
    assert not r['proposals']


def test_key_replacement_shared_uid_minimum_and_stale_context(monkeypatch):
    from fractions import Fraction as F
    from gfl2tool.services.formation_key_optimizer import recommend_key_replacements
    e,d,p,values,profiles,contexts=_rc600_replacement_fixture(monkeypatch)
    for u in ('d','e'):
        values[u][29]=-100
    def run(**kw):
        return recommend_key_replacements(e,p,d,['1','2'],{},hit_profiles=profiles,damage_contexts=contexts,**kw)
    r=run()
    assert [(x['position'],x['requirement']) for x in r['proposals']]==[('1','c')]
    values['c'][29]=0
    attack=F(contexts['1'][0]['attack'])
    r=run(minimum_goals={'1':[('attack',attack,False)]})
    assert [(x['position'],x['requirement']) for x in r['proposals']]==[('2','c')]
    contexts['1'][0]['attack']='999'
    with pytest.raises(ValueError, match='일치'):
        run()


def test_key_replacement_preserves_unsupported_effect_and_cancellation(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_key_replacements, confirmed_scenario_key_models, reviewed_scenario_key_models
    from gfl2tool.services.combat_key_catalog import KEY_CATALOG
    from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
    e,d,p,values,profiles,contexts=_rc600_replacement_fixture(monkeypatch)
    reviewed=set(confirmed_scenario_key_models(include_stat_effects=True))|set(reviewed_scenario_key_models())
    unknown=next(str(k) for k,v in KEY_CATALOG.items() if v[0]==2 and v[1] and v[3] and str(k) not in reviewed)
    e.keys['a']['key_id']=unknown
    def run(**kw):
        return recommend_key_replacements(e,p,d,['1','2'],{},hit_profiles=profiles,damage_contexts=contexts,locked=('2',),**kw)
    assert not run()['proposals']
    with pytest.raises(AssignmentCancelled):
        run(should_cancel=lambda:True)
    p.bundle_sha256='stale'
    with pytest.raises(ValueError,match='원본'):
        run()


def test_replacement_group_matches_independent_exhaustive():
    from fractions import Fraction as F
    from itertools import combinations, product
    from random import Random
    from gfl2tool.services.formation_key_optimizer import _replacement_group_assignment
    rng = Random(601)
    pool = list('abcde')
    for _ in range(100):
        choices = {p: {g: (F(rng.randrange(1, 6), rng.choice((1,2,3))),)
                       for n in (1,2,3) for g in combinations(pool,n) if rng.randrange(3)}
                   for p in ('1','2','3')}
        options = [list(v) + [()] for v in choices.values()]
        def objective(groups):
            return tuple(choices[p].get(g,(F(0),))[0] for p,g in zip(choices,groups))
        expected = max(objective(gs) for gs in product(*options)
                       if len(set().union(*map(set,gs))) == sum(map(len,gs)))
        actual = _replacement_group_assignment(choices, lambda:None)
        assert objective(actual.values()) == expected
        assert len(set().union(*map(set,actual.values()))) == sum(map(len,actual.values()))


def test_multi_slot_replacement_exact_with_minima_and_research_gain(monkeypatch):
    from fractions import Fraction as F
    from itertools import combinations, product
    from gfl2tool.services.formation_key_optimizer import recommend_key_replacements
    from random import Random
    e,d,p,values,profiles,contexts = _rc600_replacement_fixture(monkeypatch)
    rng=Random(601)
    for i in range(24):
        for uid in 'cde':
            for field in (29,9,10):
                values[uid][field] = rng.randrange(0,8)
        order = ['1','2'] if i%2 else ['2','1']
        original = deepcopy(d)
        cap = i%3+1
        minima = {pos:[('attack', F(contexts[pos][0]['attack']), False)] for pos in d}
        r = recommend_key_replacements(e,p,d,order,{},hit_profiles=profiles,damage_contexts=contexts,
                                       fill_empty_keys=True,max_effect_slots=cap,minimum_goals=minima)
        def score(pos, ids):
            c=contexts[pos][0]
            old=d[pos]['keys'][0]
            def index(attack,rate,crit,bonus):
                return attack**2/(attack+300)*(1+F(min(100,rate),100)*(F(crit,100)-1))*(1+F(bonus,100))
            attack,rate,crit=map(lambda k:F(c[k]),('attack','crit_rate','crit_damage'))
            f=10 if pos=='1' else 25
            current=[u for u in ids if u]
            if not current:
                return None
            aa=attack+f*(sum(values[u][29] for u in current)-values[old][29])
            if aa<attack:
                return None
            rr=rate+sum(values[u][9] for u in current)-values[old][9]
            cc=crit+sum(values[u][10] for u in current)-values[old][10]
            if aa<=0 or rr<0 or cc<100:
                return None
            models=[e.keys[u]['key_id'] for u in current if e.keys[u]['key_id'] in ('901051','901062')]
            if len(set(models))!=len(models):
                return None
            return 1000*(index(aa,rr,cc,10*models.count('901062'))/index(attack,rate,crit,0)-1)
        opts={}
        for pos in order:
            opts[pos]=[(F(0),())]
            for n in range(1,cap+1):
                for slots in combinations(range(3),n):
                    for incoming in combinations('cde',n):
                        ids=list(d[pos]['keys'])
                        for slot,u in zip(slots,incoming):ids[slot]=u
                        gain=score(pos,ids)
                        if gain is not None and gain>0: opts[pos].append((gain,incoming))
        expected=max(tuple(x[0] for x in pair) for pair in product(*(opts[pos] for pos in order))
                     if not set(pair[0][1])&set(pair[1][1]))
        assert tuple(F(*r['joint_damage_units'].get(pos,[0,1])) for pos in order)==expected
        assert d==original
        final=deepcopy(d)
        for row in r['proposals']:
            final[row['position']]['keys'][row['slot']]=row['requirement']
        assert e.validate(final)==final
        assert all(sum(row['position']==pos for row in r['proposals'])<=cap for pos in order)
        assert all(score(pos,final[pos]['keys'])==expected[j] for j,pos in enumerate(order))


def test_three_slots_and_budget(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_key_replacements
    from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
    e,d,p,values,profiles,contexts = _rc600_replacement_fixture(monkeypatch)
    for u in 'cde': values[u][29]=30
    opts=dict(hit_profiles=profiles, damage_contexts=contexts, locked=('2',),fill_empty_keys=True,max_effect_slots=3)
    r=recommend_key_replacements(e,p,d,['1','2'],{},**opts)
    assert len(r['proposals'])==3
    assert {row['requirement'] for row in r['proposals']}==set('cde')
    assert len({tuple(row['weighted_units']) for row in r['proposals']})==1
    with pytest.raises(ValueError,match='한도 초과'):
        recommend_key_replacements(e,p,d,['1','2'],{},budget=1,**opts)
    calls=[]
    def cancel():
        calls.append(1)
        return len(calls)>10
    with pytest.raises(AssignmentCancelled):
        recommend_key_replacements(e,p,d,['1','2'],{},should_cancel=cancel,**opts)


def test_replace_two_existing_keys_and_keep_unsupported(monkeypatch):
    from fractions import Fraction as F
    from gf2_account_import.account_panel import combine, term, primary_projection
    from gfl2tool.services.final_panel_keys import FIELDS
    from gfl2tool.services.combat_key_catalog import KEY_CATALOG
    from gfl2tool.services.formation_key_optimizer import (recommend_key_replacements,
        account_damage_context_fields, confirmed_scenario_key_models, reviewed_scenario_key_models)
    e,d,p,values,profiles,contexts = _rc600_replacement_fixture(monkeypatch)
    reviewed=set(confirmed_scenario_key_models(include_stat_effects=True))|set(reviewed_scenario_key_models())
    unsupported=next(str(k) for k,v in KEY_CATALOG.items() if v[0]==2 and v[1] and v[3] and str(k) not in reviewed)
    for u,m in [('g','91002'),('h',unsupported)]:
        e.keys[u]={'key_id':m,'key_type':'2'}
        e.key_owners[u]={'reference_status':'verified','owner_field_present':'1','owner_doll_id':'1'}
        e.key_slots['1'].append({'kind':'common_uids','value':u})
        values[u]=dict.fromkeys(values['a'],0)
    d['1']['keys']=['a','g','h']
    monkeypatch.setattr(e,'observed_empty_key_slots',lambda did: set() if did=='1' else {1,2})
    for metric,field in FIELDS.items():
        key=term(sum(values[u][field] for u in ('a','g','h'))+3,'keys')
        if metric in ('attack','hp','defense'):
            base=2000 if metric=='hp' else 1000
            row=primary_projection({'doll':term(base,'growth'),'remolding':term(0,'growth'),'keys':term(0,'keys')},
                {'doll':term(10,'rate'),'keys':key,'remolding':term(0,'rate')},term(7,'emblem'))
        else:
            row=combine({'doll':term(150 if metric=='crit_damage_pp' else 30,'base'),'keys':key})
            row['unresolved_rules']=[]
        p.results[1]['metrics'][metric]=row
    contexts['1']=[dict(account_damage_context_fields(e,p,'1'),attack_buff=0,target_defense=300,damage_bonus=0)]
    values['c'][29]=values['d'][29]=30
    values['e'][29]=0
    r=recommend_key_replacements(e,p,d,['1','2'],{},hit_profiles=profiles,damage_contexts=contexts,
                                 locked=('2',),max_effect_slots=3)
    assert {row['old_uid'] for row in r['proposals']}=={'a','g'}
    assert {row['requirement'] for row in r['proposals']}=={'c','d'}
    assert r['retained_requirements']=={('1','keys',2):'h'}
    assert F(*r['joint_damage_units']['1'])>0


def test_transfer_search_against_exhaustive():
    from fractions import Fraction as F
    from itertools import combinations, product
    from random import Random
    from gfl2tool.services.formation_key_optimizer import _transfer_group_assignment
    rng = Random(602)
    for _ in range(100):
        choices = {}
        for p, old in zip('123', 'abc'):
            options = {g:(F(rng.randrange(6),rng.choice((1,2,3))), (0,))
                       for n in (1,2) for g in combinations('abcde', n) if rng.randrange(3)}
            options[(old,)] = (F(0), ())
            choices[p] = options
        expected = max(tuple(choices[p][g][0] for p,g in zip(choices,groups))
                       for groups in product(*(list(opts) for opts in choices.values()))
                       if len(set().union(*map(set,groups))) == sum(map(len,groups)))
        actual = _transfer_group_assignment(choices, lambda:None)
        assert tuple(choices[p][g][0] for p,g in actual.items()) == expected
        assert len(set().union(*map(set,actual.values()))) == sum(map(len,actual.values()))


def test_transfer_swap_and_protected_donor(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_key_replacements
    e,d,p,values,profiles,contexts = _rc600_replacement_fixture(monkeypatch)
    # a's basic attack bonus benefits member 2; b's ordinary stats benefit 1.
    profiles['2'][0]['conditions']=['basic_attack']
    for u in 'cde': values[u][29]=-100
    def run(**kw):
        return recommend_key_replacements(e,p,d,['1','2'],{},hit_profiles=profiles,
                                          damage_contexts=contexts,**kw)
    assert not run()['proposals']
    r=run(allow_member_transfers=True)
    assert {(x['position'],x['requirement'],x['source_position']) for x in r['proposals']} == {('1','b','2'),('2','a','1')}
    assert all(x['weighted_units'][0]>0 for x in r['proposals'])
    assert not r['retained_requirements']
    assert not run(allow_member_transfers=True,locked=('2',))['proposals']
    # No donor gain under the same ultimate condition; cannot steal its key.
    profiles['2'][0]['conditions']=['ultimate_attack']
    assert not run(allow_member_transfers=True)['proposals']
    profiles['2'][0]['conditions']=['basic_attack']
    e.key_owners['b']['owner_doll_id']='99'
    assert not run(allow_member_transfers=True)['proposals']


def test_transfer_reserves_unchanged_keys_and_exact_zero_donor():
    from fractions import Fraction as F
    from gfl2tool.services.formation_key_optimizer import _transfer_group_assignment
    # The first member prefers b, but the second must retain b unless it can
    # move to c; a private free keep would incorrectly duplicate b.
    choices={'1':{('a',):(F(0),()),('b',):(F(10),(0,))},
             '2':{('b',):(F(0),())}}
    assert _transfer_group_assignment(choices,lambda:None)=={'1':('a',),'2':('b',)}
    choices['2'][('c',)]=(F(0),(0,))
    assert _transfer_group_assignment(choices,lambda:None)=={'1':('b',),'2':('c',)}


def test_swap_integrated_requirements_and_transfer_guide(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_key_replacements
    from gfl2tool.services.final_panel_joint import optimize_final_panel_joint
    from gfl2tool.services.final_panel_transfer import build_transfer_guide
    e,d,p,values,profiles,contexts = _rc600_replacement_fixture(monkeypatch)
    profiles['2'][0]['conditions']=['basic_attack']
    for u in 'cde': values[u][29]=0
    # Lower-scoring spares remain valid for the exact panel optimizer.
    e.keys["c"]["key_id"]="91001"
    for u in 'cde': values[u][9]=values[u][10]=0
    r=recommend_key_replacements(e,p,d,['1','2'],{},hit_profiles=profiles,
        damage_contexts=contexts,allow_member_transfers=True)
    required=dict(r['retained_requirements'])
    required.update({(row['position'],'keys',row['slot']):row['requirement'] for row in r['proposals']})
    assert required=={('1','keys',0):'b',('2','keys',0):'a'}
    result=optimize_final_panel_joint(e,p,d,{'1':'attack','2':'attack'},['1','2'],
        kinds=('keys',),required_slots=required,preserve_effect_keys=True)
    assert result['loadouts']['1']['keys'][0]=='b'
    assert result['loadouts']['2']['keys'][0]=='a'
    guide=build_transfer_guide(e,d,result)
    ledger={(pos,i):u for pos,row in d.items() for i,u in enumerate(row['keys']) if u}
    for step in guide['steps']:
        assert step['kind']=='keys'
        address=(step['position'],step['slot'])
        if step['action']=='remove':
            assert ledger.pop(address)==step['uid']
        else:
            assert address not in ledger and step['uid'] not in ledger.values()
            ledger[address]=step['uid']
    assert ledger=={(pos,i):u for pos,row in result['loadouts'].items() for i,u in enumerate(row['keys']) if u}


def test_transfer_excludes_donor_without_context_or_required_minimum(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import recommend_key_replacements
    from fractions import Fraction as F
    e,d,p,values,profiles,contexts = _rc600_replacement_fixture(monkeypatch)
    profiles['2'][0]['conditions']=['basic_attack']
    for u in 'cde': values[u][29]=-100
    opts=dict(allow_member_transfers=True,hit_profiles=profiles,damage_contexts=contexts)
    def run(explicit=None, **kw):
        return recommend_key_replacements(e,p,d,['1','2'],explicit or {},**(opts|kw))
    assert len(run()['proposals'])==2
    assert not run({('2','keys',0):'b'})['proposals']
    assert not run(minimum_goals={'2':[('attack',F(contexts['2'][0]['attack']),False)]})['proposals']
    assert not run(hit_profiles={'1':profiles['1']},damage_contexts={'1':contexts['1']})['proposals']
    e.key_slots['99'].append({'kind':'bond_uids','value':'b'})
    assert not run()['proposals']

@pytest.mark.parametrize('model,flag,confirmations,hit_state,units', [
    *[(m, f'confirmed:{m}', {f'{m}:{b}':True}, {'element':e}, 100)
      for m,b in [(901023,102309071),(901053,105309074),(901063,106309071),(901071,107109071)]
      for e in ('fire','electric','ice','acid','water')],
    (901042,'confirmed:901042',{'901042:10420919':1},{},50),
    (901042,'confirmed:901042:2',{'901042:10420919':2},{},100),
    (901083,'confirmed:901083',{'901083:108309071':True,'901083:10830907':False},{'damage_kind':'area'},50),
    (901083,'confirmed:901083:2',{'901083:108309071':True,'901083:10830907':True},{'damage_kind':'area'},100),
])
def test_variable_and_phase_effects_match_reviewed_resolver(model,flag,confirmations,hit_state,units):
    from gfl2tool.services.formation_key_optimizer import (confirmed_scenario_key_models,
        _scenario_hit_effects, _weighted_effect_profiles, _weighted_model_units)
    from gfl2tool.services.combat_key_effects import resolve_key_effects, REVISION
    from fractions import Fraction as F
    catalog = confirmed_scenario_key_models()
    reference = resolve_key_effects(revision=REVISION, key_ids=[model], confirmations=confirmations, hit_state=hit_state)
    ref = sum(r['percent']*10 for r in reference['effects'] if r['included_in_hit'])
    assert ref == units
    assert sum(v for _,v in _scenario_hit_effects([str(model)],catalog,{'conditions':[flag]})) == ref
    engine = SimpleNamespace(members={'1':'1001'})
    profiles = {'1':[dict(skill_id=None,conditions=[flag],weight=1),dict(skill_id=None,conditions=[],weight=3)]}
    weights,_ = _weighted_effect_profiles(engine, profiles)
    assert _weighted_model_units(str(model), catalog[str(model)], weights['1']) == F(units,4)


@pytest.mark.parametrize('flags',[
    ['confirmed:901042','confirmed:901042:2'],
    ['confirmed:901083','confirmed:901083:2'],
    ['confirmed:901023','confirmed:901066'],
    ['confirmed:901053','confirmed:901066'],
    ['confirmed:901063','confirmed:901066'],
    ['confirmed:901071','confirmed:901066'],
    ['confirmed:901042:3'],
])
def test_incompatible_hit_state_rejected(flags):
    from gfl2tool.services.formation_key_optimizer import _weighted_effect_profiles
    with pytest.raises(ValueError):
        _weighted_effect_profiles(SimpleNamespace(members={'1':'1001'}),
            {'1':[dict(skill_id=None,conditions=flags,weight=1)]})


def test_weighted_stages_and_phase_joint_recommendation(monkeypatch):
    from fractions import Fraction as F
    from gfl2tool.services.formation_key_optimizer import recommend_scenario_effect_keys
    from test_final_panel_keys import scenario
    e,d,p,values=scenario(monkeypatch)
    for u,m in zip('abcde',('91001','91002','901042','901083','901023')):
        e.keys[u]['key_id']=m
    profiles={'1':[dict(skill_id=None,conditions=['confirmed:901042','confirmed:901083:2','confirmed:901023'],weight=1),
                   dict(skill_id=None,conditions=['confirmed:901042:2','confirmed:901083'],weight=3)],
              '2':[dict(skill_id=None,conditions=[],weight=1)]}
    def run(**kwargs):
        return recommend_scenario_effect_keys(e,d,{},['1','2'],{},hit_profiles=profiles,
                fill_empty_keys=True,max_effect_slots=3,**kwargs)
    result=run()
    assert {r['model']:F(*r['weighted_units']) for r in result['proposals']}=={
        '901042':F(175,2),'901083':F(125,2),'901023':F(25)}
    assert {r['model']:set(r['active_flags']) for r in result['proposals']}['901042']=={'confirmed:901042','confirmed:901042:2'}
    base=dict(attack=1000,attack_buff=0,target_defense=300,crit_rate=50,crit_damage=150,damage_bonus=25)
    result=run(damage_contexts={'1':[base,base],'2':[base]})
    assert F(*result['joint_damage_units']['1'])==140
    assert {r['model'] for r in result['proposals']}=={'901042','901083','901023'}


def test_replacement_removes_existing_two_stack_effect(monkeypatch):
    from gfl2tool.services.formation_key_optimizer import (recommend_key_replacements,
        _scenario_damage_index, validate_scenario_damage_context)
    from fractions import Fraction as F
    e,d,p,values,profiles,contexts=_rc600_replacement_fixture(monkeypatch)
    e.keys['a']['key_id']='901042'
    e.keys['c']['key_id']='901083'
    values['c'][29]=20
    values['d'][29]=values['e'][29]=-100
    profiles['1'][0]['conditions']=['confirmed:901042:2','confirmed:901083:2']
    result=recommend_key_replacements(e,p,d,['1','2'],{},hit_profiles=profiles,damage_contexts=contexts,locked=('2',))
    assert len(result['proposals'])==1
    row=result['proposals'][0]
    assert row['requirement']=='c' and row['old_uid']=='a'
    base=validate_scenario_damage_context(contexts['1'][0])
    final={**base,**{f:F(*row['final_metrics'][m]) for f,m in [('attack','attack'),('crit_rate','crit_pp'),('crit_damage','crit_damage_pp')]}}
    assert F(*row['weighted_units'])==1000*(_scenario_damage_index(final,'aoe_dam',100)/_scenario_damage_index(base,'hit_damage',100)-1)


def test_hit_preflight_preserves_explicit_stage_and_requires_context():
    from gfl2tool.services.formation_key_optimizer import validate_scenario_hit_inputs
    engine = SimpleNamespace(members={'1':'1001'})
    profiles = {'1':[dict(skill_id=None, conditions=['confirmed:901042:2'], weight=100)]}
    original = deepcopy(profiles)
    base = dict(attack=1000, attack_buff=0, target_defense=300,
                crit_rate=50, crit_damage=150, damage_bonus=25)
    assert validate_scenario_hit_inputs(engine, profiles)['1'][0]['conditions'] == ['confirmed:901042:2']
    assert validate_scenario_hit_inputs(engine, profiles, damage_contexts={'1':[base]}) == validate_scenario_hit_inputs(engine, profiles)
    assert profiles == original
    for invalid in ({}, {'1':[]}, {'1':[None]}, {'1':[dict(base, attack=0)]}):
        with pytest.raises(ValueError):
            validate_scenario_hit_inputs(engine, profiles, damage_contexts=invalid)
    with pytest.raises(ValueError, match='비중'):
        validate_scenario_hit_inputs(engine, {})
    profiles['1'][0]['conditions'].append('confirmed:901042')
    with pytest.raises(ValueError, match='단계'):
        validate_scenario_hit_inputs(engine, profiles)


def test_local_image_cache_miss_decodes_synchronously_without_network():
    from collections import OrderedDict
    from unittest.mock import Mock
    from types import SimpleNamespace
    fn = methods('images.py', 'PortraitLoader', 'get', Path=Path, QImage=object).get
    image = Mock(); image.isNull.return_value = False
    loader = SimpleNamespace(_cache=OrderedDict(), _requests_suspended=False,
                             _failed={}, _file_revision=lambda _: (1, 2),
                             _decode=Mock(return_value=('local', (1, 2), image)),
                             _store_image=Mock(), _remember_failure=Mock())
    assert fn(loader, 'local') is image
    loader._decode.assert_called_once_with('local', (1, 2), allow_download=False)
    loader._store_image.assert_called_once_with('local', (1, 2), image)
    loader._file_revision = lambda _: (0, 0)
    assert fn(loader, 'remote') is None
    assert loader._decode.call_count == 1


def test_startup_decodes_nonpriority_ui_images(tmp_path, monkeypatch):
    import os
    import pytest
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtGui import QImage, QColor
    from PySide6.QtWidgets import QApplication
    from gfl2tool.qtui import images
    app = QApplication.instance() or QApplication([])
    paths = [tmp_path / 'remote-api-cache/site/assets/icons' / f'{i}.png' for i in range(3)]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        image = QImage(40, 40, QImage.Format.Format_RGB32); image.fill(QColor('red'))
        assert image.save(str(path))
    monkeypatch.setattr(images, 'ui_asset_warmup_plan', lambda *a, **kw: [(str(p), i==2) for i,p in enumerate(paths)])
    loader = images.PortraitLoader()
    assert loader.warm_local_assets(tmp_path) == 3
    assert set(loader._cache) == set(map(str, paths))
    loader.invalidate(paths[0])
    assert loader.get(paths[0]) is not None
    assert not loader._pending
