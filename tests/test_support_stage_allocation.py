"""Support threshold optimization against synthetic oracle and private opt-in fixture."""
from copy import deepcopy
from itertools import combinations
import os
from pathlib import Path
import random

import pytest

from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.services.support_observations import SupportObservations
from gfl2tool.services.support_stage_allocation import suggest_support_stage_layout
from test_support_allocation import fixture


def test_joint_threshold_matches_independent_exhaustive_oracle():
    rng = random.Random(42)
    for _ in range(48):
        doc,ref = fixture()
        owned=doc['sections']['support_chips']['normal']
        for uid in ('100','101','103','105'):
            owned[uid]['attributes']=[rng.randrange(30),rng.randrange(30),0,0,0,0]
        base=[5,8,0,0,0,0]
        target=[rng.randrange(90),rng.randrange(90),0,0,0,0]
        limit=rng.choice([12,18,24,30])
        before=deepcopy(doc)
        result=suggest_support_stage_layout(doc,ref,1,limit,base=base,required=target,use_solver=False)
        assert result['status']=='ok' and result['optimal']
        old={'100','101'}
        def score(picked):
            totals=[sum(owned[u]['attributes'][i] for u in picked) for i in range(6)]
            return (-sum(max(0,t-b-v) for t,b,v in zip(target,base,totals)),sum(totals),
                    -(max(len(picked-{'105'}),2)-len(picked&old)+int('105' in picked)))
        pool=['100','101','103','105']
        expected=max(score(set(s)) for k in range(5) for s in combinations(pool,k)
                     if sum(12 if u=='105' else 6 for u in s)<=limit)
        actual=(-sum(result['shortfalls']),result['suggested_total'],-len(result['changes']))
        assert actual==expected
        assert result['targets_met']==(expected[0]==0)
        assert doc==before
        assert all(r['new_uid'] not in ('102','104') for r in result['changes'])


def test_large_pool_fallback_and_cancellation():
    doc,ref=fixture()
    for i in range(30):
        doc['sections']['support_chips']['normal'][f'x{i}']={'model_id':1,'attributes':[i,30-i,0,0,0,0]}
    result=suggest_support_stage_layout(doc,ref,1,18,base=[0]*6,required=[50,50,0,0,0,0],use_solver=False)
    assert result['status']=='ok' and not result['optimal']
    assert result['method']=='weighted_search'
    assert result['suggested_capacity']<=18
    assert sum(result['shortfalls'])<=70
    with pytest.raises(InterruptedError):
        suggest_support_stage_layout(doc,ref,1,18,base=[0]*6,required=[1]*6,should_cancel=lambda:True)


def test_missing_invalid_and_capacity_fail_closed():
    doc,ref=fixture()
    assert suggest_support_stage_layout(doc,ref,1,None,base=[0]*6,required=[0]*6)['status']=='missing_capacity'
    assert suggest_support_stage_layout(doc,ref,1,18,base=[None]*6,required=[0]*6)['status']=='invalid_thresholds'
    assert suggest_support_stage_layout(doc,ref,1,18,base=[0]*6,required=[-1]*6)['status']=='invalid_thresholds'
    doc['sections']['support_formations']['formations'][0]['used_capacity']=11
    assert suggest_support_stage_layout(doc,ref,1,18,base=[0]*6,required=[0]*6)['status']=='capacity_mismatch'


def test_actual_joint_stage_planning(tmp_path):
    path=os.environ.get('GF2_V35_TEST_ZIP')
    if not path:
        pytest.skip('external private fixture not supplied')
    with Repository(tmp_path/'test.db') as repo:
        import_user_csv_bundle(repo,Path(path))
        view=SupportObservations.from_repo(repo)
        before=deepcopy(view.rows)
        eligible=[p for p in view.forms if view.stage_options(p) and view.capacity_limit(p) is not None]
        assert eligible
        for p in eligible:
            options=view.stage_options(p)
            current={slot:r['observed_stage'] for slot,r in options.items()}
            maximum={slot:max(s['stage'] for s in r['thresholds']['stages']) for slot,r in options.items()}
            next_stage={slot:min(current[slot]+1,maximum[slot]) for slot in options}
            for targets in (current,next_stage,maximum):
                result=view.suggest_stages(p,targets,use_solver=False)
                assert result['status']=='ok'
                assert result['suggested_capacity']<=result['capacity_limit']
                expected=[0]*6
                for slot,level in targets.items():
                    stage=next(s for s in options[slot]['thresholds']['stages'] if s['stage']==level)
                    for req in stage['requirements']:
                        i=req['attribute_id']-1
                        expected[i]=max(expected[i],req['required'])
                assert result['required']==expected
                assert sum(result['shortfalls'])<=sum(max(0,r-a) for r,a in zip(result['required'],result['current_panel']))
                assert result['targets_met']==all(r['target_met'] for r in result['unit_stages'] if r['target_stage'] is not None)
                if targets==current:
                    assert result['targets_met']
            assert view.suggest_stages(p,{999:1})['status']=='invalid_targets'
            row=view.attributes[p][0]
            previous=row['value']
            row['value']=str(int(previous)+1)
            try:
                assert view.suggest_stages(p,current)['status']=='missing_attributes'
            finally:
                row['value']=previous
        assert view.rows==before


def test_optional_integer_solver_against_oracle():
    pytest.importorskip('ortools.sat.python.cp_model')
    doc,ref=fixture()
    owned=doc['sections']['support_chips']['normal']
    for i in range(22):
        owned[f'x{i}']={'model_id':1,'attributes':[i,22-i,0,0,0,0]}
    old={'100','101'}
    eligible=[uid for uid,row in owned.items() if row['model_id']==1 and uid!='102']+['105']
    target=[42,30,0,0,0,0]
    def metric(picked):
        totals=[sum(owned[uid]['attributes'][i] for uid in picked) for i in range(6)]
        return (-sum(max(0,r-v) for r,v in zip(target,totals)),sum(totals),
                -(max(2,len(picked-{'105'}))-len(picked&old)+int('105' in picked)))
    oracle=max(metric(set(s)) for k in range(4) for s in combinations(eligible,k)
               if sum(12 if uid=='105' else 6 for uid in s)<=18)
    result=suggest_support_stage_layout(doc,ref,1,18,base=[0]*6,required=target)
    assert result['method']=='integer_solver' and result['optimal']
    assert (-sum(result['shortfalls']),result['suggested_total'],-len(result['changes']))==oracle


def test_weighted_search_reuses_validation_and_preserves_result(monkeypatch):
    from gfl2tool.services import support_stage_allocation as stage
    from gfl2tool.services.support_allocation import suggest_support_layout
    doc, ref = fixture()
    for i in range(40):
        doc['sections']['support_chips']['normal'][f'x{i:02}'] = {
            'model_id': 1, 'attributes': [i, 40-i, 0, 0, 0, 0]}
    calls = []
    real = stage.suggest_support_layout
    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)
    monkeypatch.setattr(stage, 'suggest_support_layout', counted)
    args = dict(base=[0]*6, required=[70,70,0,0,0,0], use_solver=False)
    actual = stage.suggest_support_stage_layout(doc, ref, 1, 24, **args)
    assert len(calls) == 1
    # Compare every weighted solve with the standalone validated API.
    def standalone(groups, owned, position, limit, cost, protected, weights):
        return suggest_support_layout(doc, ref, position, limit, weights=weights)
    monkeypatch.setattr(stage, '_solve_weighted_layout', standalone)
    assert stage.suggest_support_stage_layout(doc, ref, 1, 24, **args) == actual


def test_equivalent_chip_reduction_preserves_slots_and_certifies_large_duplicate_pool():
    doc,ref=fixture()
    owned=doc['sections']['support_chips']['normal']
    owned['101']['attributes'] = owned['100']['attributes'][:]
    for i in range(120):
        owned[f'a{i:03}']={'model_id':1,'attributes':[10,0,0,0,0,0]}
    snapshot=deepcopy(doc)
    result=suggest_support_stage_layout(doc,ref,1,30,base=[0]*6,required=[40,0,0,0,0,0],use_solver=False)
    assert result['status']=='ok' and result['optimal'] and result['method']=='exhaustive'
    assert result['equivalent_candidates_removed']==118
    assert result['targets_met']
    assert all(c['old_uid'] not in ('100','101','102') for c in result['changes'])
    assert all(c['new_uid']!='102' for c in result['changes'])
    assert doc==snapshot
    for uid in list(owned):
        if uid.startswith('a') and uid not in ('a000','a001','a002','a003'):
            del owned[uid]
    pool=[uid for uid in owned if uid not in ('102','104')]
    old={'100','101'}
    def metric(picked):
        totals=[sum(owned[uid]['attributes'][i] for uid in picked) for i in range(6)]
        edits=max(2,len(picked-{'105'}))-len(old & picked)+int('105' in picked)
        return (-max(0,40-totals[0]),sum(totals),-edits)
    expected=max(metric(set(picked)) for count in range(6) for picked in combinations(pool,count)
                 if sum(12 if uid=='105' else 6 for uid in picked)<=30
                 and len(set(picked)-{'105'})<=4)
    assert (-sum(result['shortfalls']),result['suggested_total'],-len(result['changes']))==expected
