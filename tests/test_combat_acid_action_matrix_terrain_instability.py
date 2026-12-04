"""Explicit instability grants and branch-local stability application."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_terrain import configure_instability, instability_targets, instability_stability
from test_combat_acid_action_matrix_terrain_weakness import enable
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
from test_combat_acid_action_matrix_terrain_grenade import configured


def config(grants):
    return dict(grants=[dict(target_id=i,first_active_turn=t) for i,t in grants],
                assume_two_global_rounds=True,assume_positive_stability_only=True,
                assume_base_excludes_instability=True)


@pytest.mark.parametrize('turn,expected',[(1,{1}),(2,{1,2}),(3,{1,2}),(4,set())])
def test_window(turn,expected):
    raw=config([(1,1),(1,2),(2,2)]); saved=deepcopy(raw)
    g=configure_instability(raw,{1:{},2:{}})
    assert instability_targets(g,turn)==expected and raw==saved


@pytest.mark.parametrize('nominal,tid,expected',[(0,1,0),(1,1,2),(5,1,6),(3,2,3)])
def test_increment(nominal,tid,expected):
    assert instability_stability(nominal,tid,{1})==expected


@pytest.mark.parametrize('bad',['flag','duplicate','unknown','boolean','zero','extra'])
def test_validation(bad):
    raw=config([(1,1)])
    if bad=='flag': raw['assume_two_global_rounds']=False
    elif bad=='duplicate': raw['grants']*=2
    elif bad=='unknown': raw['grants'][0]['target_id']=3
    elif bad=='boolean': raw['grants'][0]['first_active_turn']=True
    elif bad=='zero': raw['grants'][0]['first_active_turn']=0
    else: raw['grants'][0]['extra']=1
    with pytest.raises(ValueError): configure_instability(raw,{1:{}})


@pytest.mark.parametrize('leap',[False,True])
def test_direct_support(leap):
    p,sid,ult,g=setup(leap=leap,used=2 if leap else 0)
    t=enable(p); baseline=execute(p,sid,ult)
    t['instability']=config([(1,1),(1,2)])
    saved=deepcopy(p); result=execute(p,sid,ult)
    assert result['complete'] and p==saved
    old=baseline['paths'][0]['actions'][0]['hits']; new=result['paths'][0]['actions'][0]['hits']
    assert len(old)==len(new)
    for a,b in zip(old,new,strict=True):
        bonus=int(b['target_id']==1 and a['nominal_stability_argument']>0)
        assert b['nominal_stability_argument']==a['nominal_stability_argument']+bonus
        assert ('instability_research' in b)==bool(bonus)


def test_expiry():
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3)))
    t=enable(p); add_klukai_basic(p)
    t['instability']=config([(1,1),(3,1)])
    r=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(3,10520101,3)])
    assert r['complete']
    a,b,c=r['paths'][0]['actions']
    assert a['hits'][0]['instability_research']['bonus']==1
    assert b['hits'][0]['instability_research']['bonus']==1
    assert 'instability_research' not in c['hits'][0]


def test_grenade():
    p,sid,ult,w=configured()
    t=p['mechty_area']['dream_state']['acid_tiles']
    t['instability']=config([(1,2)])
    r=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert r['complete']
    events=r['paths'][0]['actions'][0]['mechty_grenades']['events']
    assert any(h['target_id']==1 for e in events for h in e['hits'])
    for e in events:
        for h in e['hits']:
            assert ('instability_research' in h)==(h['target_id']==1)


def test_full_report():
    from test_combat_acid_action_matrix_toxic import run, chain
    from test_combat_acid_action_matrix_dynamic import condition
    from test_combat_acid_vitals import state
    p,sid,ult,g=setup(); t=enable(p)
    t['instability']=config([(1,1)])
    full=run(p,{i:state(1000,20) for i in (1,2,3)},
        [condition(i,attack=100) for i in (1,2,210,211,201,202,203)],
        slots=((1,sid,1),(1,ult,3)),ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0))))
    r=full['skill_policy']['mechty_area']['acid_tile_instability_research']
    assert r['duration_model']=='two_global_rounds' and not r['actual_application_confirmed']


def test_break_boundary():
    from test_combat_acid_vitals import state
    p,sid,ult,g=setup(); t=enable(p)
    st={1:state(1000,6),2:state(1000,20),3:state(1000,20)}
    from test_combat_acid_action_matrix_dynamic import condition
    rows=[condition(i,broken,attack=100) for i in (1,2,210,211,201,202,203) for broken in (False,True)]
    old=execute(p,sid,ult,st=st,rows=rows)['paths'][0]['actions'][0]['hits'][0]
    t['instability']=config([(1,1)])
    new=execute(p,sid,ult,st=st,rows=rows)['paths'][0]['actions'][0]['hits'][0]
    assert old['after']['stability']==1 and not old['after']['broken']
    assert new['after']['stability']==0 and new['after']['broken']


def test_grenade_support():
    from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
    from test_combat_acid_action_matrix_mechty_grenade_support_formula import support_formula
    from test_combat_acid_action_matrix_terrain_grenade import lower_weakness, formula
    p,sid,ult,w=configured()
    t=p['mechty_area']['dream_state']['acid_tiles']; t['instability']=config([(1,2)])
    n=p['mechty_area']['dream_state']['night']
    lower_weakness(formula(support_formula(enable_extra(n))))
    support=p['peritya_support']; support.pop('assume_no_leap'); support['assume_leap_spatial_area']=True
    rule=support['rules'][0]; rule['leap_case_id']=221
    for i,row in enumerate(rule['spatial_hits'],222): row['leap_case_id']=i
    r=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert r['complete']
    hits=[h for e in r['paths'][0]['actions'][0]['mechty_grenades']['events'] for h in e.get('support',{}).get('hits',[])]
    assert any(h['target_id']==1 for h in hits)
    assert all(('instability_research' in h)==(h['target_id']==1) for h in hits)
