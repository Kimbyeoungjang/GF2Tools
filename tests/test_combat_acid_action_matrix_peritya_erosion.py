"""RC402: Erosion area, source-owner imprint, and leap ring pull."""
import pytest
from test_combat_acid_action_matrix_peritya_area import setup, go
from test_combat_acid_action_matrix_peritya_key_state import keys
from test_combat_acid_vitals import state


@pytest.mark.parametrize('rank,skill,dispel,key',[(0,10210501,1,False),(1,10210502,3,False),(6,10210502,3,False),(0,10210511,1,True),(6,10210512,3,True)])
def test_erosion(rank,skill,dispel,key):
    p,sid=setup(skill,rank,((3,4),(4,5),(3,6)))
    p['peritya_area']['erosion']=True
    if key:
        keys(p,[202106])
        p["peritya_keys"].pop("state")
    m=go(p,sid,skill)
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['peritya_area']['hit_target_ids']==[1,2]
    assert a['peritya_area']['nominal_buff_dispel_count']==dispel
    assert not a['peritya_area']['buff_dispel_automatically_applied']
    assert [h['predicted_damage'] for h in a['hits']]==[85,85]
    assert [h['nominal_stability_argument'] for h in a['hits']]==[5 if key else 1,1]


@pytest.mark.parametrize('skill,rank,targets,expected',[(10210502,1,((3,4),(4,5),(3,6)),[90,90]),(10210502,1,((3,4),(5,6),(3,6)),[85]),(10210403,6,((3,4),(4,6),(10,10)),[117,117]),(10210702,2,((3,4),(4,4),(3,6)),[96,96,96])])
def test_imprint(skill,rank,targets,expected):
    p,sid=setup(skill,rank,targets)
    p['peritya_area'].update(erosion=True,imprint=True)
    m=go(p,sid,skill)
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert [h['predicted_damage'] for h in a['hits']]==expected
    assert a['peritya_area']['imprint_bonus_permille']==(70 if len(expected)>1 else 0)


@pytest.mark.parametrize('enabled,immune,expected',[(False,(),[5,4]),(True,(),[3,4]),(True,(1,),[5,4])])
def test_leap_ring_pull(enabled,immune,expected):
    p,sid=setup(10210403,6,((5,4),(4,6),(10,10)),immune=immune)
    p['peritya_area']['leap_ring_pull']=enabled
    m=go(p,sid,10210403)
    assert m['complete']
    r=m['paths'][0]['actions'][0]['peritya_area']
    if enabled:
        assert r['pull']['target_tiles_after'][1]==expected
    else:
        assert 'pull' not in r


def test_leap_ring_dead_excluded():
    p,sid=setup(10210403,6,((5,4),(4,6),(10,10)))
    p['peritya_area']['leap_ring_pull']=True
    m=go(p,sid,10210403,st={1:state(1000,10),2:state(1,10),3:state(1000,10)})
    assert m['complete']
    r=m['paths'][0]['actions'][0]['peritya_area']
    assert next(e for e in r['pull']['events'] if e['target_id']==2)['reason']=='dead'


@pytest.mark.parametrize('key',['imprint','leap_ring_pull','erosion'])
def test_invalid_flag(key):
    p,sid=setup(10210403,6,((3,4),(4,6),(10,10)))
    p['peritya_area'][key]=1
    with pytest.raises(ValueError):
        go(p,sid,10210403)
