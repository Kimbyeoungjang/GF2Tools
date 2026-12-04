"""Branch-local grenade alternation and opt-in dream resource hypotheses."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_awakening import awaken
from test_combat_acid_action_matrix_mechty_dream import multi_turn, basic
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def carry(raw):
    raw['assume_reset_alternation_each_action']=False
    raw['carry_alternation']=dict(assume_continue_across_actions_and_turns=True)


def resource(raw):
    raw['basic_resource']=dict(assume_basic_grenade_cast_while_dream_active=True,assume_gain_after_action=True)


@pytest.mark.parametrize('rank,first,expected',[(0,'area','area'),(3,'area','basic'),(4,'basic','area'),(6,'area','basic')])
def test_cross_turn_alternation(rank,first,expected):
    p,sid,ult,g,n=leap_config(rank=rank)
    raw=enable_grenades(n,rank,first); carry(raw); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete'] and p==saved
    for path in m['paths']:
        a,b,c=path['actions']; r=a['mechty_grenades']; t=c['mechty_grenades']
        assert r['first_kind']==first and r['next_kind']==expected
        assert 'mechty_grenades' not in b
        assert t['first_kind']==expected and t['next_kind']==first
        assert path['projected_mechty_night']['grenade_next_kind']==first


@pytest.mark.parametrize('rank,expected',[(0,1),(4,1),(5,2),(6,2)])
def test_basic_gain_and_next_turn_consumption(rank,expected):
    p,sid,ult,g,n=leap_config(rank=rank,points=0)
    raw=enable_grenades(n,rank); carry(raw); resource(raw)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']
    for path in m['paths']:
        a,b,c=path['actions']; gain=a['mechty_grenades']['basic_resource']
        assert gain['applied_gain']==expected
        assert c['preceding_mechty_sleepwalking']['points_consumed']==expected
        assert c['preceding_mechty_sleepwalking']['after']['excitement_stacks']==expected
        assert path['projected_resources'][1051]['points']==expected*(2 if rank>=3 else 1)


def test_cap_and_dream_expiry():
    p,sid,ult,g,n=leap_config(rank=6,points=0)
    p['units'][-1]['point_cap']=3
    raw=enable_grenades(n,6,'basic'); resource(raw)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']; r=m['paths'][0]['actions'][0]['mechty_grenades']['basic_resource']
    assert [e['applied_gain'] for e in r['events']]==[2,1]
    assert m['paths'][0]['projected_resources'][1051]['points']==3
    p['mechty_area']['dream_state']['initial_remaining']=0
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']; r=m['paths'][0]['actions'][0]['mechty_grenades']['basic_resource']
    assert not r['dream_active'] and r['applied_gain']==0


def test_awakening_disables_carry_and_gain():
    p,sid,ult,g,n=leap_config(); raw=enable_grenades(n); carry(raw); resource(raw); awaken(n)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']; path=m['paths'][0]
    assert 'mechty_grenades' not in path['actions'][-1]
    assert path['projected_mechty_night']['grenade_next_kind'] is None
    assert path['projected_resources'][1051]['points']==1


def test_carry_support_and_fixed_damage():
    p,sid,ult,g,n=leap_config(); raw=enable_extra(n); carry(raw); resource(raw); secondary(raw)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']; path=m['paths'][0]; a,b,c=path['actions']
    assert c['mechty_grenades']['first_kind']=='basic'
    assert len([e for e in c['mechty_grenades']['events'] if 'fixed_hits' in e])==1
    assert c['peritya_support']['grenade_support_count']==1
    assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']


def test_no_target_does_not_advance():
    _,_,_,_,n=leap_config(); raw=enable_grenades(n); carry(raw)
    cfg=configure_grenades(raw,dict(target_tiles={1:(3,2),2:(4,2),3:(8,2)}),4)
    pos=((0,0),((1,(3,2)),(2,(4,2)),(3,(8,2))),(),((1051,(2,2)),))
    st={i:state(0,0) for i in (1,2,3)}
    r,*_=grenade_sequence(cfg,3,pos,st,'immediate_zero',None,set(),(2,1),4,next_kind='basic')
    assert r['executed_count']==0 and r['skipped_no_live_target']==3 and r['next_kind']=='basic'


@pytest.mark.parametrize('bad',['reset','carry_missing','carry_false','carry_null','gain_false','gain_unknown','gain_null'])
def test_invalid_options(bad):
    p,sid,ult,g,n=leap_config(); raw=enable_grenades(n); carry(raw); resource(raw)
    if bad=='reset': raw['assume_reset_alternation_each_action']=True
    if bad=='carry_missing': raw.pop('carry_alternation')
    if bad=='carry_false': raw['carry_alternation']['assume_continue_across_actions_and_turns']=False
    if bad=='carry_null': raw['carry_alternation']=None
    if bad=='gain_false': raw['basic_resource']['assume_gain_after_action']=False
    if bad=='gain_unknown': raw['basic_resource']['other']=True
    if bad=='gain_null': raw['basic_resource']=None
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_critical_branches_keep_independent_phase():
    from test_combat_acid_action_matrix_dynamic import condition, model
    from test_combat_acid_action_matrix_toxic import run, chain
    p,sid,ult,g,n=leap_config(); raw=enable_grenades(n); carry(raw); resource(raw)
    rows=[condition(1,attack=100,critical=None,rate=50)]+[condition(i,attack=100) for i in (2,210,211,201,202,203)]
    ch=chain(active=(),damages=tuple((i,j,0) for i in (1,2,3) for j in (1,2,3) if i!=j))
    st={i:state(h,30) for i,h in enumerate((250,350,150),1)}
    m=model(run(p,st,rows,slots=((2,sid,1),(2,ult,3)),ch=ch))
    assert m['complete'] and len(m['paths'])==2
    observed=set()
    for path in m['paths']:
        r=path['actions'][0]['mechty_grenades']
        observed.add((r['executed_count'],r['next_kind']))
        assert path['projected_mechty_night']['grenade_next_kind']==r['next_kind']
    assert observed=={(2,'area'),(3,'basic')}


def test_incomplete_sequence_has_no_committed_phase():
    from test_combat_acid_action_matrix_toxic import chain
    _,_,_,_,n=leap_config(); raw=enable_grenades(n); carry(raw)
    cfg=configure_grenades(raw,dict(target_tiles={1:(3,2),2:(4,2),3:(8,2)}),4)
    pos=((0,0),((1,(3,2)),(2,(4,2)),(3,(8,2))),(),((1051,(2,2)),))
    st={i:state(h,30) for i,h in enumerate((90,150,500),1)}
    c=chain(active=(1,),damages=())
    for row in c['distances']:
        row['distance']=1 if {row['a'],row['b']}=={1,2} else 9
    c={k:v for k,v in c.items() if not k.startswith('assume_')}
    r,*_=grenade_sequence(cfg,3,pos,st,'immediate_zero',c,{1},(2,1),4,next_kind='area')
    assert not r['complete'] and r['executed_count']==1 and r['next_kind'] is None
