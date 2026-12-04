from copy import deepcopy
from fractions import Fraction
from itertools import permutations
from pathlib import Path
from random import Random
from types import SimpleNamespace
import os

import pytest

from gfl2tool.services.formation_key_optimizer import optimize_keys
from gfl2tool.services.formation_loadouts import FIELDS, FormationLoadouts


def synthetic(monkeypatch):
    catalog = {'schema':1,'reference_sha256':'test','dolls':{'1':1,'2':1},
               'weapons':{},'parts':{},'types':{},'key_names':{}}
    def key(uid, model, status='field_absent', **extra):
        return {'uid':uid,'key_id':str(model),'key_type':'2','evolution_observation_status':status, **extra}
    keys = [key('a',1),key('b',2),key('c',2),key('d',3,'structure_candidate',
              evolution_option_count_candidate='1',evolution_stat_code_1='29',evolution_stage_candidate_1='10'),
            key('e',4,'withheld_unrecognized'),key('f',5)]
    keys.append({**key('bond',2),'key_type':'4'})
    values = {1:10,2:20,3:20,4:100,5:30}
    monkeypatch.setattr('gf2_account_import.common_key_enhancement_catalog.base_properties',
                        lambda k: [SimpleNamespace(field_code=29,value_units=values[k])])
    session = {'bundle_sha256':'archive','reference_data':{'sha256':'test'},'rows':{'common_keys.csv':keys}}
    plan = {'id':1,'created_at':'test','members':[{'position':i,'doll_id':i} for i in (1,2)]}
    engine = FormationLoadouts(session,SimpleNamespace(sha256='test'),plan,catalog=catalog)
    draft = {'1':{'weapon':None,'parts':{},'keys':['a','',None]},
             '2':{'weapon':None,'parts':{},'keys':['b','d','']}}
    return engine, draft


def test_key_values_and_overlay(monkeypatch):
    e,_ = synthetic(monkeypatch)
    assert e.key_contributions('a')[29] == 1
    assert e.key_contributions('d')[29] is None
    assert e.key_contributions('d',hypotheses=True)[29] == 5  # overlay, not 2+5
    assert all(v is None for v in e.key_contributions('e',hypotheses=True).values())
    assert all(v is None for v in e.key_contributions(None).values())
    assert all(v == 0 for v in e.key_contributions('').values())
    assert all(v is None for v in e.key_contributions('bond').values())


def test_assignment_and_protection(monkeypatch):
    e,draft = synthetic(monkeypatch)
    original = deepcopy(draft)
    r = optimize_keys(e,draft,29)
    assert (r.before,r.after,r.optimized_slots,r.protected_slots,r.excluded_candidates) == (3,8,4,2,1)
    assert r.loadouts['1']['keys'][2] is None
    assert r.loadouts['2']['keys'][1] == 'd'
    assert draft == original
    assert optimize_keys(e,r.loadouts,29).changed_slots == 0
    assert all(r.loadouts[p]['weapon']==draft[p]['weapon'] and r.loadouts[p]['parts']==draft[p]['parts'] for p in draft)
    r = optimize_keys(e,draft,29,hypotheses=True,priorities={'1':2})
    assert set(r.loadouts['1']['keys'][:2]) == {'d','f'}
    assert r.after == 21
    assert e.validate(r.loadouts) == r.loadouts
    # Both distinct UIDs of the same model may be used.
    assert {'b','c'} <= set(r.loadouts['2']['keys'])
    assert e.contributions(r.loadouts['2'],hypotheses=True)['keys'][29] == 5


def test_invalid_and_empty(monkeypatch):
    e,draft = synthetic(monkeypatch)
    with pytest.raises(ValueError,match='우선순위'):
        optimize_keys(e,draft,29,priorities={'1':True})
    with pytest.raises(ValueError,match='능력치'):
        optimize_keys(e,draft,999)
    draft['1']['keys'][0] = 'b'
    with pytest.raises(ValueError,match='중복'):
        optimize_keys(e,draft,29)
    for row in draft.values():
        row['keys'] = [None]*3
    r = optimize_keys(e,draft,29)
    assert r.optimized_slots == 0 and r.protected_slots == 6 and r.loadouts == draft


def test_solver_against_exhaustive(monkeypatch):
    e,draft = synthetic(monkeypatch)
    rng = Random(9)
    draft['1']['keys'] = ['a','',None]
    draft['2']['keys'] = ['b','',None]
    ids = ['a','b','c','d','e','f']
    slots = [('1',0),('1',1),('2',0),('2',1)]
    for _ in range(40):
        values = {u:Fraction(rng.randrange(-2,8),rng.choice((1,2,3,10))) for u in ids}
        values[''] = Fraction(0)
        monkeypatch.setattr(e,'key_contributions',lambda uid, **kw: {29:values[uid]})
        weights = {'1':rng.randint(1,3),'2':rng.randint(1,3)}
        def score(seq):
            return (sum(values[u]*weights[p] for (p,i),u in zip(slots,seq)),
                    sum(u==draft[p]['keys'][i] for (p,i),u in zip(slots,seq)))
        expected = max(score(seq) for seq in permutations(ids+['']*4,4))
        r = optimize_keys(e,draft,29,priorities=weights)
        actual = [r.loadouts[p]['keys'][i] for p,i in slots]
        assert score(actual) == expected


def test_real_account_keys(tmp_path):
    raw = os.environ.get('GF2_V35_TEST_ZIP')
    if not raw:
        pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.formations import FormationService
    with Repository(tmp_path/'db') as repo:
        import_user_csv_bundle(repo,Path(raw))
        svc = FormationService(repo)
        for g in svc.list_game_formations():
            pid = svc.import_game_formation(g['id'])
            e = FormationLoadouts.from_repo(repo,pid)
            original = e.captured()
            for f in (9,10,29):
                for mode in (False,True):
                    result = optimize_keys(e,original,f,hypotheses=mode)
                    assert result.after >= result.before
                    assert e.validate(result.loadouts) == result.loadouts
                    assert e.captured() == original
                    assert all(result.loadouts[p]['weapon']==original[p]['weapon'] and result.loadouts[p]['parts']==original[p]['parts'] for p in original)
                    assert optimize_keys(e,result.loadouts,f,hypotheses=mode).changed_slots == 0


def test_distinct_member_objectives_exhaustive(monkeypatch):
    e, draft = synthetic(monkeypatch)
    draft['1']['keys'] = ['a', '', None]
    draft['2']['keys'] = ['b', '', None]
    slots = [('1',0),('1',1),('2',0),('2',1)]
    ids = ['a','b','c','d','e','f']
    rng = Random(547)
    for _ in range(16):
        values = {u: {2: Fraction(rng.randrange(-2, 12), 2), 3: Fraction(rng.randrange(0, 30), 3)} for u in ids}
        values[''] = {2:0,3:0}
        monkeypatch.setattr(e, 'key_contributions', lambda uid, **kw: values[uid])
        weights = {'1':2,'2':1}
        fields = {'1':2,'2':3}
        def score(seq):
            return (sum(values[u][fields[p]]*weights[p] for (p,i),u in zip(slots,seq)),
                    sum(u==draft[p]['keys'][i] for (p,i),u in zip(slots,seq)))
        result = optimize_keys(e,draft,2,member_coefficients={'2':{3:1}},priorities=weights)
        actual = [result.loadouts[p]['keys'][i] for p,i in slots]
        assert score(actual) == max(score(seq) for seq in permutations(ids+['']*4,4))
        assert result.after == score(actual)[0]


def test_unknown_other_objective_protects_incumbent(monkeypatch):
    e, draft = synthetic(monkeypatch)
    draft['1']['keys'] = ['a','',None]
    draft['2']['keys'] = ['b','',None]
    values = {u:{2:10,3:20} for u in 'abcdef'}
    values['a'][3] = None
    monkeypatch.setattr(e,'key_contributions',lambda uid, **kw:values[uid])
    result = optimize_keys(e,draft,2,member_coefficients={'2':{3:1}})
    assert result.loadouts['1']['keys'][0] == 'a'
    assert result.protected_slots == 3
    for invalid in ({'99':{3:1}},{'2':{}},{'2':{3:0}},{'2':{999:1}}):
        with pytest.raises(ValueError):
            optimize_keys(e,draft,2,member_coefficients=invalid)
