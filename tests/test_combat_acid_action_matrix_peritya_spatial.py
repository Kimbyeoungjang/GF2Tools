"""Branch-local ultimate support selection and leap square, research only."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_peritya_movement import setup
from test_combat_acid_action_matrix_support import P
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_action_matrix_dynamic import model, condition
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state
from test_combat_acid_action_matrix_footprints import multi


def configure(*, leap=False, used=0, rank=5, radius=3):
    p,sid,g=setup(budget=3,rank=rank,support=radius)
    for row,t in zip(g['target_tiles'],((3,4),(4,6),(5,7))):
        row['tile']=list(t)
    a=p['klukai_resource']['ultimate_area']
    a.pop('assume_primary_only_support')
    a['assume_spatial_support']=True
    g['allies'].pop('assume_support_primary_target_only')
    g['allies']['assume_spatial_support']=True
    c=p['peritya_support']
    c.update(initial_used=used,assume_spatial_target_selection=True)
    r=c['rules'][0]
    r['spatial_hits']=[dict(target_id=2,case_id=202),dict(target_id=3,case_id=203)]
    if leap:
        c.pop('assume_no_leap')
        c['assume_leap_spatial_area']=True
        r['leap_case_id']=221
        for i,row in enumerate(r['spatial_hits'],222):
            row['leap_case_id']=i
    return p,sid,g


def execute(p,sid,*, st=None, ids=(201,202,203,221,222,223), primary=None):
    r=p['peritya_support']['rules'][0]
    valid={r['case_id'],r.get('leap_case_id')}|{v for h in r['spatial_hits'] for k,v in h.items() if k!='target_id'}
    rr=[primary or condition(1,attack=100),condition(2,attack=100)]+[condition(i,attack=100) for i in ids if i in valid]
    return model(run(p,st,rr,slots=((1,sid,1),(1,P,3)),ch=chain(active=(),damages=((1,2,0),(1,3,0)))))


def receipt(m):
    return m['paths'][0]['actions'][0]['peritya_support']


@pytest.mark.parametrize('radius,expected',[(1,None),(3,202),(8,201)])
def test_range_and_selection(radius,expected):
    p,sid,g=configure(radius=radius)
    before=deepcopy(p)
    m=execute(p,sid,ids=() if expected is None else (expected,))
    assert m['complete'] and p==before
    r=receipt(m)
    assert r['fired']==(expected is not None) and r['case_id']==expected
    assert r['used_after']==int(expected is not None)
    if expected:
        assert r['nominal_gain']==3 and m['paths'][0]['actions'][0]['hits'][1]['predicted_damage']==65
    else:
        assert r['reason']=='no_eligible_surviving_positive_hit'


def test_zero_secondary_damage_no_trigger():
    p,sid,g=configure()
    p['klukai_resource']['ultimate_area']['casts'][0]['secondary_targets'][0]['base_damage']=0
    m=execute(p,sid,ids=())
    assert m['complete'] and not receipt(m)['fired']


def test_dead_primary_falls_back_to_secondary():
    p,sid,g=configure(radius=8)
    st=states(); st[1]=state(100,0)
    m=execute(p,sid,st=st)
    assert m['complete'] and receipt(m)['case_id']==202


def test_critical_branches_select_different_support():
    p,sid,g=configure(radius=8)
    st=states(); st[1]=state(150,0)
    m=execute(p,sid,st=st,primary=condition(1,attack=100,critical=None,rate=50))
    assert m['complete'] and len(m['paths'])==2
    assert {a['actions'][0]['peritya_support']['case_id'] for a in m['paths']}=={201,202}


def test_leap_square_diagonal_and_once_gain():
    p,sid,g=configure(leap=True,used=2)
    m=execute(p,sid,ids=(222,223))
    assert m['complete']
    r=receipt(m)
    assert r['selection']['area_target_ids']==[2,3] and r['hit_case_ids']==[222,223]
    assert r['used_after']==3 and r['nominal_gain']==3
    assert [h['predicted_damage'] for h in m['paths'][0]['actions'][0]['hits'][1:]]==[65,65]


@pytest.mark.parametrize('used,expected',[(1,[202]),(2,[222,223]),(6,[])])
def test_leap_period_and_cap(used,expected):
    p,sid,g=configure(leap=True,used=used)
    m=execute(p,sid,ids=expected)
    assert m['complete'] and receipt(m)['hit_case_ids']==expected


def test_leap_missing_selected_input_incomplete():
    p,sid,g=configure(leap=True,used=2)
    assert not execute(p,sid,ids=(222,))['complete']


def test_multitile_target_once():
    p,sid,g=configure(leap=True,used=2)
    multi(g,3,((0,0),(0,-1)))
    m=execute(p,sid)
    assert m['complete'] and receipt(m)['hit_case_ids']==[222,223]


@pytest.mark.parametrize('bad',['duplicate','missing','flag','mixed','case','geometry'])
def test_invalid_configuration(bad):
    p,sid,g=configure(leap=True)
    c=p['peritya_support']; r=c['rules'][0]
    if bad=='duplicate': r['spatial_hits'][1]['target_id']=2
    if bad=='missing': r['spatial_hits'].pop()
    if bad=='flag': c['assume_spatial_target_selection']=False
    if bad=='mixed': c['assume_leap_declared_area']=True
    if bad=='case': r['spatial_hits'][1]['case_id']=201
    if bad=='geometry':
        g['allies'].pop('assume_spatial_support'); g['allies']['assume_support_primary_target_only']=True
    with pytest.raises(ValueError): execute(p,sid)
