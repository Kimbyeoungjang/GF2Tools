from copy import deepcopy
from fractions import Fraction
from itertools import product, permutations
from pathlib import Path
from random import Random
from types import SimpleNamespace
import os

import pytest

from gfl2tool.services.formation_attachment_optimizer import optimize_attachments, SetUnavailable
from gfl2tool.services.formation_key_optimizer import optimize_keys
from gfl2tool.services.formation_loadouts import FormationLoadouts


def example(monkeypatch):
    catalog = {'schema':1, 'reference_sha256':'test', 'dolls':{'1':1,'2':1},
               'weapons':{'10':[1,'W']}, 'parts':{}, 'types':{}, 'key_names':{}}
    rows = {'weapons.csv':[{'uid':u,'item_id':'10'} for u in ('w1','w2')], 'attachments.csv':[]}
    rng = Random(10)
    values = {}
    for slot in range(1,5):
        catalog['types'][str(slot)] = [1,slot,'Slot']
        catalog['parts'][str(slot)] = [slot,'P']
        for suffix in ('a','b','c'):
            uid = f'{slot}{suffix}'
            rows['attachments.csv'].append({'uid':uid,'part_id':str(slot)})
            values[uid] = {2:Fraction(rng.randrange(1,20)),9:Fraction(rng.randrange(1,20),3)}
    session = {'bundle_sha256':'archive','reference_data':{'sha256':'test'},'rows':rows}
    plan = {'id':1,'created_at':'test','members':[{'position':i,'doll_id':i} for i in (1,2)]}
    e = FormationLoadouts(session,SimpleNamespace(sha256='test'),plan,catalog=catalog)
    monkeypatch.setattr(e,'part_contributions',lambda uid, **kw: values[uid])
    monkeypatch.setattr(e,'part_set',lambda uid: (1 if uid.endswith('a') else 2,'candidate'))
    monkeypatch.setattr(e,'set_effects',lambda: {1:(3,1001,'Set A'),2:(3,1002,'Set B')})
    draft = {str(i):{'weapon':f'w{i}','parts':{str(s):f'{s}{suffix}' for s in range(1,5)},'keys':[None]*3}
             for i,suffix in ((1,'b'),(2,'a'))}
    return e,draft,values


def test_composite_set_exact_against_exhaustive(monkeypatch):
    e,draft,values = example(monkeypatch)
    orig = deepcopy(draft)
    values[''] = {2:0,9:0}
    coeff = {2:1,9:4}
    weights = {'1':2,'2':1}
    def score(slots):
        return (sum(sum(values[u][f]*w for f,w in coeff.items())*weights[str(i+1)]
                    for pair in slots for i,u in enumerate(pair)),
                sum(u == draft[str(i+1)]['parts'][str(s+1)] for s,pair in enumerate(slots) for i,u in enumerate(pair)))
    pools = [set(permutations([f'{s}a',f'{s}b',f'{s}c','',''],2)) for s in range(1,5)]
    expected = max(score(slots) for slots in product(*pools) if sum(pair[0].endswith('a') for pair in slots)>=3)
    r = optimize_attachments(e,draft,2,coefficients=coeff,priorities=weights,required_set=('1',1))
    actual = [tuple(r.loadouts[str(i)]['parts'][str(s)] for i in (1,2)) for s in range(1,5)]
    assert score(actual) == expected
    assert draft == orig and e.validate(r.loadouts) == r.loadouts
    assert optimize_attachments(e,r.loadouts,2,coefficients=coeff,priorities=weights,required_set=('1',1)).changed_slots == 0


def test_protected_and_impossible(monkeypatch):
    e,draft,values = example(monkeypatch)
    draft['1']['parts']['1']='1a'
    draft['2']['parts']['1']='1b'
    values['1a'][9]=None
    r=optimize_attachments(e,draft,2,coefficients={2:1,9:1},required_set=('1',1))
    assert r.loadouts['1']['parts']['1']=='1a'
    assert r.protected_slots==1
    assert sum(u.endswith('a') for u in r.loadouts['1']['parts'].values())>=3
    draft['1']['parts']['2']=None
    draft['1']['parts']['3']=None
    with pytest.raises(SetUnavailable):
        optimize_attachments(e,draft,2,coefficients={2:1,9:1},required_set=('1',1))
    for invalid in ({}, {2:0}, {99:1}, {2:True}):
        with pytest.raises(ValueError):
            optimize_attachments(e,draft,2,coefficients=invalid)


def test_set_constraint_can_lower_score(monkeypatch):
    e,draft,values=example(monkeypatch)
    for uid in values:
        values[uid][2]=Fraction(1 if uid.endswith('a') else 100)
    for slot in range(1,5):
        draft['2']['parts'][str(slot)]=f'{slot}c'
    r=optimize_attachments(e,draft,2,required_set=('1',1))
    assert r.before==800 and r.after==503
    assert sum(u.endswith('a') for u in r.loadouts['1']['parts'].values())==3


def test_composite_keys(monkeypatch):
    from test_formation_key_optimizer_v2 import synthetic
    e,draft=synthetic(monkeypatch)
    r=optimize_keys(e,draft,29,coefficients={29:3,9:2},hypotheses=True)
    base=optimize_keys(e,draft,29,hypotheses=True)
    assert r.after==base.after*3 and r.loadouts==base.loadouts


def test_actual_set_catalog_and_assignment(tmp_path):
    raw=os.environ.get('GF2_V35_TEST_ZIP')
    if not raw:
        pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.formations import FormationService
    from gf2_account_import.account_import_session import read_account_session
    index = Path(__file__).resolve().parents[1] / "src/gfl2tool/reference_data/approved_reference/reference_data.json"
    session = read_account_session(raw, reference_index=index)
    observations = {str(r["uid"]): r for r in session["semantics"]["attachment_sets"]["parts"]}
    tested=0
    formations=0
    with Repository(tmp_path/'db') as repo:
        import_user_csv_bundle(repo,Path(raw))
        svc=FormationService(repo)
        for g in svc.list_game_formations():
            pid=svc.import_game_formation(g['id'])
            e=FormationLoadouts.from_repo(repo,pid)
            draft=e.captured()
            if formations == 0:
                assert set(e.parts) == set(observations)
                for uid, observation in observations.items():
                    assert e.part_set(uid)[0] == observation['set_effect_id_candidate']
            formations += 1
            assert len(e.set_effects())==16
            assert {v[0] for v in e.set_effects().values()}=={3}
            unconstrained=optimize_attachments(e,draft,2,coefficients={2:1,9:4,29:4},hypotheses=True)
            assert unconstrained.after>=unconstrained.before
            for pos,row in draft.items():
                sets,_=e.set_summary(row)
                met=[eid for eid,count,required,_ in sets if count>=required]
                if not met:
                    continue
                r=optimize_attachments(e,draft,2,coefficients={2:1,9:4,29:4},hypotheses=True,required_set=(pos,met[0]))
                assert any(eid==met[0] and count>=required for eid,count,required,_ in e.set_summary(r.loadouts[pos])[0])
                assert r.before<=r.after<=unconstrained.after
                tested+=1
                break
            assert e.captured()==draft
        assert tested>0
        print(f"formations={formations}, constrained={tested}, part_observations={len(observations)}")


def test_distinct_member_goals_preserve_set_exact(monkeypatch):
    e,draft,values = example(monkeypatch)
    original = deepcopy(draft)
    values[''] = {2:0,9:0}
    fields = {'1':2,'2':9}
    weights = {'1':1,'2':3}
    def score(slots):
        return (sum(values[u][fields[str(i+1)]]*weights[str(i+1)] for pair in slots for i,u in enumerate(pair)),
                sum(u == draft[str(i+1)]['parts'][str(s+1)] for s,pair in enumerate(slots) for i,u in enumerate(pair)))
    pools = [set(permutations([f'{s}a',f'{s}b',f'{s}c','',''],2)) for s in range(1,5)]
    expected = max(score(slots) for slots in product(*pools) if sum(pair[0].endswith('a') for pair in slots)>=3)
    r = optimize_attachments(e,draft,2,member_coefficients={'2':{9:1}},priorities=weights,required_set=('1',1))
    actual = [tuple(r.loadouts[str(i)]['parts'][str(s)] for i in (1,2)) for s in range(1,5)]
    assert score(actual) == expected
    assert r.after == expected[0] and draft == original
