from copy import deepcopy
from fractions import Fraction
from itertools import permutations
from pathlib import Path
from random import Random
from types import SimpleNamespace
import os

import pytest

from gfl2tool.services.formation_attachment_optimizer import _maximum_assignment, optimize_attachments
from gfl2tool.services.formation_loadouts import FormationLoadouts


def test_assignment_matches_exhaustive():
    rng = Random(8)
    for n in range(1, 5):
        for m in range(n, 7):
            for _ in range(12):
                scores = [[rng.randint(-20, 20) for _ in range(m)] for _ in range(n)]
                actual = _maximum_assignment(scores)
                assert len(set(actual)) == n
                assert sum(scores[i][j] for i, j in enumerate(actual)) == max(
                    sum(scores[i][j] for i, j in enumerate(p)) for p in permutations(range(m), n))


def synthetic():
    catalog = {'schema':1,'reference_sha256':'test','dolls':{'1':1,'2':1,'3':1},
               'weapons':{'10':[1,'W']},'parts':{'20':[30,'P'],'21':[31,'Q']},
               'types':{'30':[1,1,'Slot'],'31':[1,2,'Other']},'key_names':{}}
    def part(uid, model):
        return {'uid':uid,'part_id':model,'affix_reference_status':'catalog_consistent',
                'affix_count':'1','calibration_status':'field_absent','calibration_observation_source':'absent'}
    rows = {'weapons.csv':[{'uid':str(i),'item_id':'10'} for i in range(10,13)],
            'attachments.csv':[part(uid, '21' if uid=='other' else '20') for uid in ('a','b','c','d','e','other')],
            'attachment_affixes.csv':[{'uid':uid,'stat_code':'1','stat_unit_candidate':'flat',
                                       'amplified_stat_milli_candidate':v,'base_stat_milli_candidate':base}
                                      for uid,v,base in [('a','10000','10000'),('b','20000','20000'),('c','30000','30000'),('d','','40000'),('e','','50000'),('other','999000','999000')]]}
    session = {'bundle_sha256':'archive','reference_data':{'sha256':'test'},'rows':rows}
    plan = {'id':1,'created_at':'test','members':[{'position':i,'doll_id':i} for i in range(1,4)]}
    engine = FormationLoadouts(session, SimpleNamespace(sha256='test'), plan, catalog=catalog)
    draft = {str(i):{'weapon':str(i+9),'parts':{'1':uid,'2':None},'keys':[None]*3}
             for i,uid in enumerate(('a','b','d'),1)}
    return engine,draft


def test_known_scores_optimal_and_unknown_protected():
    engine, draft = synthetic()
    original = deepcopy(draft)
    r = optimize_attachments(engine,draft,2)
    assert (r.before,r.after,r.optimized_slots,r.protected_slots,r.changed_slots,r.excluded_candidates)==(30,50,2,4,1,1)
    assert r.loadouts['1']['parts']['1']=='c'
    assert r.loadouts['2']['parts']['1']=='b'
    assert r.loadouts['3']['parts']['1']=='d'
    assert draft==original
    assert optimize_attachments(engine,r.loadouts,2).changed_slots==0
    assert all(r.loadouts[p]['weapon']==draft[p]['weapon'] and r.loadouts[p]['keys']==draft[p]['keys'] for p in draft)


def test_hypotheses_and_priority():
    engine,draft=synthetic()
    r=optimize_attachments(engine,draft,2,hypotheses=True,priorities={'1':2})
    assert r.loadouts['1']['parts']['1']=='e'
    assert r.after==170
    assert r.protected_slots==3
    with pytest.raises(ValueError,match='우선순위'):
        optimize_attachments(engine,draft,2,priorities={'1':0})
    with pytest.raises(ValueError,match='우선순위'):
        optimize_attachments(engine,draft,2,priorities={'4':2})


def test_explicit_zero_empty_and_duplicate():
    engine,draft=synthetic()
    draft['1']['parts']['1']=''
    r=optimize_attachments(engine,draft,9)
    assert r.changed_slots==0  # all known target scores are zero, preserve original slots
    draft['1']['parts']['1']='b'
    with pytest.raises(ValueError,match='중복'):
        optimize_attachments(engine,draft,2)
    with pytest.raises(ValueError,match='능력치'):
        optimize_attachments(engine,draft,999)


def test_real_account_optimizer(tmp_path):
    raw=os.environ.get('GF2_V35_TEST_ZIP')
    if not raw:
        pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.formations import FormationService
    with Repository(tmp_path/'db') as repo:
        import_user_csv_bundle(repo,Path(raw))
        svc=FormationService(repo)
        for g in svc.list_game_formations():
            pid=svc.import_game_formation(g['id'])
            engine=FormationLoadouts.from_repo(repo,pid)
            original=engine.captured()
            for field in (2,9,29):
                for mode in (False,True):
                    result=optimize_attachments(engine,original,field,hypotheses=mode)
                    assert result.after>=result.before
                    assert engine.validate(result.loadouts)==result.loadouts
                    assert engine.captured()==original
                    assert all(result.loadouts[p]['weapon']==original[p]['weapon'] and result.loadouts[p]['keys']==original[p]['keys'] for p in original)
                    assert optimize_attachments(engine,result.loadouts,field,hypotheses=mode).changed_slots==0
