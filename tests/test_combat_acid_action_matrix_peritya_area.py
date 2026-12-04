"""Peritya ring and suppression: geometry, independent hit operands and state continuation."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_allies import configure
from test_combat_acid_action_matrix_skill_policy import rule
from test_combat_acid_action_matrix_toxic import run
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_peritya_key_state import keys
from test_combat_acid_vitals import state


def setup(skill,rank,targets,*,immune=(),budget=0):
    p,sid,g=configure(ally=(2,7),radius=8,budget=budget,targets=targets)
    g.pop('assume_static_single_tile_targets')
    g['assume_branch_local_single_tile_targets']=True
    p['units'][1]['skills']=[dict(rule(skill,0),cooldown=4)]
    g['allies']['units'][0]['skill_ranges']=[dict(skill_id=skill,radius=8)]
    p['klukai_resource']['ultimate_area']['casts'][0]['case_id']=2
    p['peritya_area']=dict(rank=rank,casts=[dict(case_id=1,secondary_hits=[dict(case_id=210,target_id=2),dict(case_id=211,target_id=3)])],immune_target_ids=list(immune),assume_square_ring=True,assume_manhattan_pull_radius=True,assume_damage_then_pull=True,assume_nearest_first_x_then_y=True,assume_hit_count_cooldown=True,assume_base_excludes_ring_bonus=True)
    return p,sid


def go(p,sid,skill,*,rows=None,st=None):
    return model(run(p,st=st or {i:state(1000,10) for i in (1,2,3)},rr=rows if rows is not None else [condition(i,attack=100) for i in (1,2,210,211)],slots=((1,skill,1),(1,sid,1))))


@pytest.mark.parametrize('rank,skill,ids,bonus',[(0,10210401,[1],50),(2,10210401,[1],50),(3,10210402,[1],50),(4,10210403,[1,2],100),(6,10210403,[1,2],100)])
def test_ring(rank,skill,ids,bonus):
    p,sid=setup(skill,rank,((3,4),(4,6),(10,10)))
    old=deepcopy(p)
    m=go(p,sid,skill)
    assert m['complete'] and p==old
    a=m['paths'][0]['actions'][0]
    assert a['peritya_area']['hit_target_ids']==ids
    assert a['peritya_area']['ring_bonus_permille']==bonus
    assert [h['predicted_damage'] for h in a['hits']]==[100+bonus//10]*len(ids)
    assert all(h['nominal_stability_argument']==2 for h in a['hits'])


@pytest.mark.parametrize('rank,skill,ids,end',[(0,10210701,[1,2],[4,4]),(1,10210701,[1,2],[4,4]),(2,10210702,[1,2,3],[4,4]),(6,10210702,[1,2,3],[4,4])])
def test_pull(rank,skill,ids,end):
    p,sid=setup(skill,rank,((3,4),(4,4),(3,6)))
    m=go(p,sid,skill)
    assert m['complete']
    a=m['paths'][0]['actions'][0]; r=a['peritya_area']
    assert r['hit_target_ids']==ids and r['applied_cooldown_reduction']==len(ids)
    assert r['pull']['target_tiles_after'][2]==end
    assert all(h['nominal_stability_argument']==3 for h in a['hits'])
    if rank>=2: assert r['pull']['target_tiles_after'][3]==[3,5]


def test_key_immunity_and_credit():
    skill=10210712
    p,sid=setup(skill,6,((3,4),(4,4),(3,6)),immune=(2,))
    keys(p,[202101,202104],remainder=9)
    p['peritya_keys']['immune_target_ids']=[2]
    m=go(p,sid,skill)
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert [h['predicted_damage'] for h in a['hits']]==[90,103,90]
    assert a['peritya_key_state']['capped_stability_loss']==9
    assert a['peritya_key_state']['applied_point_gain']==1
    assert a['peritya_area']['pull']['events'][1]['reason']=='immune'


def test_missing_secondary_blocks():
    skill=10210702
    p,sid=setup(skill,2,((3,4),(4,4),(3,6)))
    m=go(p,sid,skill,rows=[condition(i,attack=100) for i in (1,2)])
    assert not m['complete']


@pytest.mark.parametrize('bad',['rank','duplicate','missing','assumption','imm_mismatch'])
def test_validation(bad):
    skill=10210702
    p,sid=setup(skill,2,((3,4),(4,4),(3,6)))
    c=p['peritya_area']
    if bad=='rank': c['rank']=0
    if bad=='duplicate': c['casts'][0]['secondary_hits'][1]['case_id']=210
    if bad=='missing': c['casts'][0]['secondary_hits'].pop()
    if bad=='assumption': c['assume_damage_then_pull']=False
    if bad=='imm_mismatch': c['immune_target_ids']=[999]
    with pytest.raises(ValueError): go(p,sid,skill)


def test_secondary_critical_branch_and_occupancy():
    skill=10210702
    p,sid=setup(skill,2,((3,4),(4,4),(3,6)))
    st={1:state(1000,10),2:state(110,10),3:state(1000,10)}
    p["klukai_resource"]["ultimate_area"]["casts"][0]["secondary_targets"][0]["base_damage"]=0
    rows=[condition(i,attack=100) for i in (1,2,211)]+[condition(210,attack=100,critical=None,rate=25)]
    m=go(p,sid,skill,rows=rows,st=st)
    assert m['complete']
    paths={v['probability']:v for v in m['paths']}
    for prob,reason in [('1/4','dead'),('3/4','blocked')]:
        a=paths[prob]['actions'][0]
        assert a['peritya_area']['pull']['events'][1]['reason']==reason
        assert a['peritya_area']['applied_cooldown_reduction']==3


def test_ring_does_not_count_as_support():
    from test_combat_acid_action_matrix_support import support_rule
    skill=10210403
    p,sid=setup(skill,6,((3,4),(4,6),(10,10)))
    g=p['klukai_resource']['ultimate_area']['geometry']
    g['allies']['support_radius']=8
    p['peritya_support']=dict(rank=6,initial_used=0,assume_no_leap=True,assume_fixed_eligibility_and_movement=True,
        assume_support_before_death_chain=True,rules=[dict(support_rule(),source_case_id=2)])
    m=go(p,sid,skill,rows=[condition(i,attack=100) for i in (1,2,210,211,201)])
    assert m['complete']
    a,b=m['paths'][0]['actions']
    assert len(a['hits'])==2 and not a['peritya_support']['fired']
    assert a['peritya_support']['used_after']==0
    assert [e['cause'] for e in a['klukai_resource']['events']]==['ally_acid_damage']
    assert b['peritya_support']['fired'] and b['peritya_support']['used_after']==1


@pytest.mark.parametrize('sid,expected',[(10210401,150),(10210402,250),(10210403,250)])
def test_ring_cap_and_entity_not_tile_count(sid,expected):
    from gfl2tool.services.doll_combat.peritya_area import area_candidate
    points=((0,0),(0,1),(0,2),(0,3),(0,4),(1,0),(2,0))
    pos=((9,9),tuple(enumerate(points,1)),((1,((0,0),(1,0))),),((1021,(4,4)),))
    states={i:state(1000,10) for i in range(1,8)}
    refs={i:dict(case_id=i,target_id=i) for i in states}
    receipt,reasons,secondary=area_candidate(dict(casts={1:refs}),dict(skill_id=sid),refs[1],states,pos)
    assert not reasons and receipt['ring_bonus_permille']==expected
    assert len(receipt['hit_target_ids'])==7 and len(secondary)==6


def test_secondary_position_affects_next_cast():
    skill=10210702
    p,sid=setup(skill,2,((3,4),(4,7),(3,6)))
    # Third target is pulled into the dash rectangle (y=5), target 2 remains outside.
    m=go(p,sid,skill)
    assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['peritya_area']['pull']['target_tiles_after'][3]==[3,5]
    assert b['ultimate_area']['hit_target_ids']==[1,3]
