"""Explicit post-child, post-pull support hypothesis; no support on initial single hit."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_toxic import combined, run, chain
from test_combat_acid_action_matrix_precision import enable
from test_combat_acid_action_matrix_pull import moving
from test_combat_acid_action_matrix_skill_policy import rule
from test_combat_acid_action_matrix_support import P
from test_combat_acid_action_matrix_dynamic import model, condition
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def setup(*, rank=4, leap=False, used=0, radius=2, ally=(7,4), tiles=((4,4),(6,4),(8,5)), factors=(1000,1000,1000)):
    p=combined(rank=rank,initial=()); p['units']=p['units'][:1]
    enable(p,rank,factors=factors); moving(p,tiles)
    c=p['klukai_resource']['precision']; c.pop('assume_no_precision_support'); c['assume_precision_child_support_after_pull']=True
    p['units'].append(dict(doll_id=1021,point_cap=6,initial_points=0,turn_gain=0,turn_cooldown_tick=1,skills=[rule(P,0)]))
    g=c['pull']['geometry']
    g['allies']=dict(units=[dict(doll_id=1021,tile=list(ally),budget=3,skill_ranges=[dict(skill_id=P,radius=12)])],support_radius=radius,
        assume_single_tile_living_allies=True,assume_allies_block_walk_dash_and_pull=True,assume_primary_only_walk=True,
        assume_manhattan_active_and_support_range=True,assume_spatial_support=True)
    r=dict(source_case_id=1,case_id=201,spatial_hits=[dict(target_id=2,case_id=202),dict(target_id=3,case_id=203)])
    sp=dict(rank=5,initial_used=used,assume_spatial_target_selection=True,assume_support_before_death_chain=True,
        movement_state=dict(initial_spent=0,assume_shared_turn_budget=True,assume_reset_each_turn=True,assume_base_and_terms_exclude_movement_bonus=True),rules=[r])
    if leap:
        sp['assume_leap_spatial_area']=True; r['leap_case_id']=221
        for i,h in enumerate(r['spatial_hits'],222): h['leap_case_id']=i
    else: sp['assume_no_leap']=True
    p['peritya_support']=sp
    return p,10520501 if rank<4 else 10520502


def go(p,sid,st=None,ids=(201,202,203,221,222,223),primary=None,support_attack=100):
    r=p['peritya_support']['rules'][0]
    valid={r['case_id'],r.get('leap_case_id')}|{v for h in r['spatial_hits'] for k,v in h.items() if k!='target_id'}
    rr=[primary or condition(1,attack=100),condition(2,attack=100)]+[condition(i,attack=support_attack) for i in ids if i in valid]
    return model(run(p,st,rr,slots=((1,sid,1),(1,P,3)),ch=chain(active=(),damages=())))


def first(m):
    assert m['complete']; return m['paths'][0]['actions'][0]


def test_post_pull_range_and_gain():
    p,sid=setup(radius=2); old=deepcopy(p); a=first(go(p,sid,ids=(202,)))
    assert p==old and a['precision']['pull']['target_tiles_after'][2]==[5,4]
    r=a['peritya_support']; assert r['case_id']==202 and r['nominal_gain']==3 and r['used_after']==1
    assert r['selection']['distances']=={1:3,2:2} and r['selection']['range_snapshot']=='after_pull'
    assert a['hits'][1]['before']['hp']==a['precision']['hits'][1]['hp_after']
    assert a['hits'][1]['predicted_damage']==65


def test_pull_moves_out_of_range():
    p,sid=setup(radius=1); a=first(go(p,sid,ids=()))
    assert not a['peritya_support']['fired'] and a['peritya_support']['selection']['positive_hit_ids']==[1,2]


def test_no_positive_child_no_support_even_positive_primary():
    p,sid=setup(radius=8,factors=(0,0,0)); a=first(go(p,sid,ids=()))
    assert a['hits'][0]['predicted_damage']>0 and not a['peritya_support']['fired']


@pytest.mark.parametrize('rank',range(7))
def test_all_klukai_ranks(rank):
    p,sid=setup(rank=rank,radius=8); a=first(go(p,sid,ids=(201,)))
    assert a['peritya_support']['case_id']==201 and a['peritya_support']['used_after']==1


def test_child_death_fallback():
    p,sid=setup(radius=8); st=states(); st[1]=state(130,0)
    a=first(go(p,sid,st,ids=(202,)))
    assert a['precision']['killed_target_ids']==[1] and a['peritya_support']['case_id']==202
    assert a['precision']['nominal_point_gain']==2


def test_support_kill_not_precision_kill_reward():
    p,sid=setup(radius=2); st=states(); st[2]=state(100,0)
    a=first(go(p,sid,st,ids=(202,),support_attack=1000))
    assert a['hits'][1]['after']['hp']==0 and a['precision']['killed_target_ids']==[]
    assert a['precision']['nominal_point_gain']==0


def test_leap_area_uses_post_pull_and_once_gain():
    p,sid=setup(leap=True,used=2,radius=2); a=first(go(p,sid,ids=(221,222)))
    r=a['peritya_support']; assert r['selection']['area_target_ids']==[2,1]
    assert r['hit_case_ids']==[222,221] and r['used_after']==3 and r['nominal_gain']==3


def test_missing_selected_support_damage_incomplete():
    p,sid=setup(); assert not go(p,sid,ids=())['complete']


def test_cap_skips_support():
    p,sid=setup(used=6); a=first(go(p,sid,ids=()))
    assert a['peritya_support']['reason']=='nominal_turn_cap'


@pytest.mark.parametrize('bad',['legacy','false','no_rule','geometry'])
def test_invalid_config(bad):
    p,sid=setup(); c=p['klukai_resource']['precision']
    if bad=='legacy': c.pop('assume_precision_child_support_after_pull'); c['assume_no_precision_support']=True
    if bad=='false': c['assume_precision_child_support_after_pull']=False
    if bad=='no_rule':
        p.pop('peritya_support');
        with pytest.raises(ValueError): run(p,rr=[condition(1),condition(2)],slots=((1,sid,1),(1,P,3)),ch=chain(active=(),damages=()))
        return
    if bad=='geometry':
        g=c['pull']['geometry']['allies']; g.pop('assume_spatial_support'); g['assume_support_primary_target_only']=True
    with pytest.raises(ValueError): go(p,sid)


def test_critical_branch_changes_child_support_center():
    p,sid=setup(radius=8); st=states(); st[1]=state(190,0)
    m=go(p,sid,st,ids=(201,202),primary=condition(1,attack=100,critical=None,rate=50))
    assert m['complete'] and len(m['paths'])==2
    assert {path['actions'][0]['peritya_support']['case_id'] for path in m['paths']}=={201,202}
    assert {path['actions'][0]['precision']['nominal_point_gain'] for path in m['paths']}=={0,2}


def test_pull_enters_support_range():
    p,sid=setup(radius=1,ally=(5,3)); a=first(go(p,sid,ids=(202,)))
    assert a['peritya_support']['selection']['distances'][2]==1
    assert a['peritya_support']['case_id']==202


def test_multitile_child_once():
    from test_combat_acid_action_matrix_footprints import multi
    p,sid=setup(leap=True,used=2,radius=2,ally=(7,4),tiles=((4,4),(6,4),(8,5)))
    multi(p['klukai_resource']['precision']['pull']['geometry'],2,((0,0),(0,-1)))
    a=first(go(p,sid,ids=(222,)))
    assert a['precision']['pull']['events'][1]['reason']=='immune'
    assert a['peritya_support']['hit_case_ids']==[222] and a['peritya_support']['used_after']==3


def test_precision_and_ultimate_share_support_cap_and_positions():
    from test_combat_acid_action_matrix_peritya_spatial import configure
    p,ult,g=configure(radius=8); enable(p,3); moving(p,shared=True)
    g.pop('assume_static_single_tile_targets'); g['assume_branch_local_single_tile_targets']=True
    c=p['klukai_resource']['precision']; c.pop('assume_no_precision_support'); c['assume_precision_child_support_after_pull']=True
    p['klukai_resource']['ultimate_area']['casts'][0]['case_id']=2
    p['peritya_support']['rules'].append(dict(source_case_id=2,case_id=211,spatial_hits=[dict(target_id=2,case_id=212),dict(target_id=3,case_id=213)]))
    rr=[condition(i,attack=100) for i in (1,2,3,201,202,203,211,212,213)]
    m=model(run(p,rr=rr,slots=((1,10520501,1),(2,ult,1),(2,P,3)),ch=chain(active=(),damages=())))
    assert m['complete']; a,b,_=m['paths'][0]['actions']
    assert a['peritya_support']['fired'] and b['peritya_support']['fired']
    assert a['peritya_support']['used_before']==b['peritya_support']['used_before']==0
    assert a['peritya_support']['selection']['source_phase']=='precision_child'
    assert 'source_phase' not in b['peritya_support']['selection']
