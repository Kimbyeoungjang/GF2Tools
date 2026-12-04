"""Opt-in dream basic enhancement: exact input rows, ordered branch-local consumption."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_grenade_state import carry, resource
from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_vitals import state
from test_combat_acid_action_matrix_toxic import chain
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def bonus(raw):
    raw['basic_bonus'] = dict(enhanced_damage_by_target=[dict(target_id=i,basic_unbroken=170+i,basic_broken=270+i) for i in (1,2,3)],
        assume_area_grants_while_dream_active=True,assume_basic_consumes_on_cast=True,
        assume_refresh_through_next_turn=True,assume_separate_explicit_final_damage=True)
    return raw['basic_bonus']


def replay(first='area',dream=(3,0),count=3,hp=(1000,1000,1000),stability=20,rank=4,ch=None):
    _,_,_,_,n=leap_config(rank=rank)
    raw=enable_grenades(n,rank,first); bonus(raw)
    cfg=configure_grenades(raw,dict(target_tiles={1:(3,2),2:(4,2),3:(8,2)}),rank)
    pos=((0,0),((1,(3,2)),(2,(4,2)),(3,(8,2))),(),((1051,(2,2)),))
    st={i:state(h,stability) for i,h in enumerate(hp,1)}
    result=grenade_sequence(cfg,count,pos,st,'immediate_zero',ch,{1} if ch else set(),(2,1),4,dream_state=dream)
    return result,st


@pytest.mark.parametrize('first,dream,expected,after',[
    ('area',(3,0),['base','enhanced','base'],2),
    ('basic',(3,0),['base','base','enhanced'],0),
    ('basic',(3,1),['enhanced','base','enhanced'],0),
    ('area',(0,0),['base','base','base'],0),
    ('basic',(0,1),['enhanced','base','base'],0),
])
def test_order(first,dream,expected,after):
    (r,_,_,_,total,loss,excess,blocker),_=replay(first,dream)
    assert blocker is None and total==loss+excess
    assert [e['basic_bonus']['damage_row'] for e in r['events']]==expected
    assert r['basic_bonus']['after_remaining']==after
    for e in r['events']:
        if e['basic_bonus']['consumed']:
            assert e['kind']=='basic' and e['hits'][0]['assumed_damage']==171


def test_break_selects_enhanced_broken_row():
    (r,*_),_=replay(stability=5,count=2)
    assert r['events'][1]['hits'][0]['assumed_damage']==271
    assert r['events'][1]['basic_bonus']['consumed']


def test_retarget_and_no_target():
    (r,*_),_=replay(hp=(50,1000,1000),count=2)
    assert r['events'][1]['center_target_id']==2
    assert r['events'][1]['hits'][0]['assumed_damage']==172
    (r,*_),_=replay(hp=(0,0,0),dream=(3,1))
    assert r['executed_count']==0 and r['basic_bonus']['after_remaining']==1


def test_unfinished_sequence_no_committed_bonus():
    ch=chain(active=(1,),damages=())
    for row in ch['distances']:
        row['distance']=1 if {row['a'],row['b']}=={1,2} else 9
    ch={k:v for k,v in ch.items() if not k.startswith('assume_')}
    (r,*_),_=replay(hp=(90,150,500),ch=ch)
    assert not r['complete'] and r['basic_bonus']['after_remaining'] is None


@pytest.mark.parametrize('rank',[4,6])
@pytest.mark.parametrize('first,final',[('area',2),('basic',0)])
def test_integrated_direct_grant_and_next_turn(rank,first,final):
    p,sid,ult,g,n=leap_config(rank=rank)
    raw=enable_grenades(n,rank,first); bonus(raw)
    saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete'] and p==saved
    for path in m['paths']:
        a,_,c=path['actions']
        assert a['mechty_dream']['after']['basic_bonus_remaining']==2
        assert a['mechty_grenades']['basic_bonus']['before_remaining']==2
        assert a['mechty_dream']['after_grenades']['basic_bonus_remaining']==final
        assert c['mechty_dream']['basic_bonus_consumed']==bool(final)
        assert c['mechty_grenades']['basic_bonus']['before_remaining']==0
        assert path['projected_mechty_dream']==c['mechty_dream']['after_grenades']


def test_other_options_coexist():
    p,sid,ult,g,n=leap_config()
    raw=enable_extra(n); carry(raw); resource(raw); secondary(raw); bonus(raw)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']
    for path in m['paths']:
        a,_,c=path['actions']
        assert a['mechty_grenades']['basic_bonus']['after_remaining']==2
        assert c['mechty_grenades']['first_kind']=='basic'
        assert c['peritya_support']['grenade_support_count']==1
        assert c['mechty_grenades']['basic_resource']['applied_gain']>0
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']


@pytest.mark.parametrize('bad',['rank','missing','duplicate','negative','bool','unknown','assumption','null'])
def test_invalid(bad):
    rank=3 if bad=='rank' else 4
    p,sid,ult,g,n=leap_config(rank=rank)
    raw=enable_grenades(n,rank); b=bonus(raw); rows=b['enhanced_damage_by_target']
    if bad=='missing': rows.pop()
    if bad=='duplicate': rows[1]['target_id']=1
    if bad=='negative': rows[0]['basic_unbroken']=-1
    if bad=='bool': rows[0]['basic_broken']=True
    if bad=='unknown': b['other']=True
    if bad=='assumption': b['assume_basic_consumes_on_cast']=False
    if bad=='null': raw['basic_bonus']=None
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_independent_critical_branch_bonus():
    from test_combat_acid_action_matrix_dynamic import condition, model
    from test_combat_acid_action_matrix_toxic import run
    p,sid,ult,g,n=leap_config(); raw=enable_grenades(n); bonus(raw); carry(raw)
    rows=[condition(1,attack=100,critical=None,rate=50)]+[condition(i,attack=100) for i in (2,210,211,201,202,203)]
    ch=chain(active=(),damages=tuple((i,j,0) for i in (1,2,3) for j in (1,2,3) if i!=j))
    st={i:state(h,30) for i,h in enumerate((250,350,150),1)}
    m=model(run(p,st,rows,slots=((2,sid,1),(2,ult,3)),ch=ch))
    assert m['complete'] and len(m['paths'])==2
    observed=set()
    for path in m['paths']:
        r=path['actions'][0]['mechty_grenades']
        observed.add((r['executed_count'],r['basic_bonus']['after_remaining']))
        assert path['projected_mechty_dream']['basic_bonus_remaining']==r['basic_bonus']['after_remaining']
    assert observed=={(2,0),(3,2)}


def test_zero_damage_consumes_on_cast():
    _,_,_,_,n=leap_config(); raw=enable_grenades(n,first='basic'); b=bonus(raw)
    for row in b['enhanced_damage_by_target']:
        row.update(basic_unbroken=0,basic_broken=0)
    cfg=configure_grenades(raw,dict(target_tiles={1:(3,2),2:(4,2),3:(8,2)}),4)
    pos=((0,0),((1,(3,2)),(2,(4,2)),(3,(8,2))),(),((1051,(2,2)),))
    st={i:state(1000,20) for i in (1,2,3)}
    r,_,_,_,total,loss,excess,blocker=grenade_sequence(cfg,1,pos,st,'immediate_zero',None,set(),(2,1),4,dream_state=(3,1))
    assert blocker is None and total==loss==excess==0
    assert r['events'][0]['basic_bonus']['consumed'] and r['basic_bonus']['after_remaining']==0
    assert st[1]['hp']==1000 and st[1]['stability']==15


def test_awakening_retains_direct_bonus_without_grenade():
    from test_combat_acid_action_matrix_mechty_awakening import awaken
    p,sid,ult,g,n=leap_config(); raw=enable_grenades(n); bonus(raw); awaken(n)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']
    for path in m['paths']:
        a,_,c=path['actions']
        assert a['mechty_dream']['after_grenades']['basic_bonus_remaining']==2
        assert 'mechty_grenades' not in c and c['mechty_dream']['basic_bonus_consumed']
        assert path['projected_mechty_dream']['basic_bonus_remaining']==0
