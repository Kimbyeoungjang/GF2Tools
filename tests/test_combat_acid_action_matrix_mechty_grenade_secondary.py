"""Explicit grenade secondary-effect hypotheses, with legacy isolation."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
from test_combat_acid_vitals import state
from test_combat_acid_action_matrix_toxic import chain
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def secondary(raw,attack=101,tiles=False):
    raw['assume_omit_secondary_skill_effects']=False
    s=raw['secondary_effects']={}
    if attack is not None:
        s['fixed_damage']=dict(effective_attack=attack,assume_area_after_direct_before_support=True,
            assume_floor_half_attack_no_extra_triggers=True)
    if tiles:
        s['acid_tiles']=dict(assume_area_center_radius_one=True,assume_refresh_two_rounds_no_damage=True)
    return s


def replay(hp=(125,180,500),attack=101,damage=100,extra=True,count=3,chain_cfg=None):
    p,sid,ult,g,n=leap_config()
    raw=(enable_extra(n,damage=damage) if extra else enable_grenades(n,damage=damage))
    secondary(raw,attack)
    cfg=configure_grenades(raw,dict(target_tiles={1:(3,2),2:(4,2),3:(8,2)}),4)
    pos=((0,0),((1,(3,2)),(2,(4,2)),(3,(8,2))),(),((1021,(3,3)),(1051,(2,2))))
    states={i:state(h,30) for i,h in enumerate(hp,1)}
    support=dict(used=0,cap=6,rank=5,leap=False,radius=8,gain=3) if extra else None
    c={k:v for k,v in chain_cfg.items() if not k.startswith('assume_')} if chain_cfg else None
    return grenade_sequence(cfg,count,pos,states,'immediate_zero',c,set(c['active_toxic_ids']) if c else set(),(2,1),4,support),states


def test_fixed_kill_reselects_support_and_next_grenade():
    (r,deaths,reports,toxic,total,loss,overkill,blocking),st=replay()
    a,b,c=r['events']
    assert a['fixed_hits'][0]['hp_after']==0 and a['fixed_hits'][0]['overkill']==25
    assert a['support']['selected_target_id']==2
    assert b['center_target_id']==2 and c['center_target_id']==3
    assert 'fixed_hits' not in b
    assert deaths[0]['source']=='mechty_grenade_fixed'
    assert total==loss+overkill and loss==805-sum(v['hp'] for v in st.values())


def test_fixed_skips_dead_and_no_extra_stability():
    (r,deaths,*_),st=replay(hp=(90,500,500),extra=False,count=1)
    assert [h['target_id'] for h in r['events'][0]['fixed_hits']]==[2]
    assert st[2]['hp']==350 and st[2]['stability']==25
    assert [d['target_id'] for d in deaths]==[1]


def test_fixed_only_no_support_or_acid_trigger():
    (r,*_),st=replay(damage=0,count=1)
    e=r['events'][0]
    assert not e['acid_occurrence_positive'] and not e['support']['fired']
    assert st[1]['hp']==75


def test_fixed_death_chain():
    c=chain(active=(1,),damages=((1,2,100),))
    for row in c['distances']:
        row['distance']=1 if {row['a'],row['b']}=={1,2} else 9
    (r,deaths,reports,toxic,total,loss,overkill,blocking),st=replay(extra=False,chain_cfg=c,count=2)
    assert blocking is None and reports[0]['grenade_index']==1
    assert r['events'][1]['center_target_id']==3
    assert total==loss+overkill


@pytest.mark.parametrize('rank',[0,3,4,6])
def test_tiles_refresh_and_expire(rank):
    p,sid,ult,g,n=leap_config(rank=rank)
    d=p['mechty_area']['dream_state']; enable_tiles(d)
    raw=enable_grenades(n,rank=rank); secondary(raw,None,True)
    add_klukai_basic(p); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10520101,3)])
    assert m['complete'] and p==saved
    path=m['paths'][0]; events=path['actions'][0]['mechty_grenades']['events']
    assert all(('acid_tiles' in e)==(e['kind']=='area') for e in events)
    assert all(e['acid_tiles']['terrain_id']==51100 for e in events if e['kind']=='area')
    assert len(events[0]['acid_tiles']['created_or_refreshed'])==5
    assert all(t['remaining']==1 for t in path['projected_mechty_acid_tiles'])
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10520101,3),(4,10520101,3)])
    assert m['complete'] and not m['paths'][0]['projected_mechty_acid_tiles']


def test_integrated_fixed_support_and_legacy():
    p,sid,ult,g,n=leap_config(); raw=enable_extra(n)
    baseline=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])['paths'][0]
    secondary(raw)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']; path=m['paths'][0]; a=path['actions'][0]
    fixed=sum(h['assumed_damage'] for e in a['mechty_grenades']['events'] for h in e.get('fixed_hits',[]))
    assert fixed>0 and path['predicted_damage']==baseline['predicted_damage']+fixed
    assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']
    assert a['klukai_resource']==baseline['actions'][0]['klukai_resource']
    assert a['peritya_support']==baseline['actions'][0]['peritya_support']


@pytest.mark.parametrize('bad',['rank','empty','flag','bool','negative','omit','tile_ledger','tile_flag','unknown','null'])
def test_invalid_secondary(bad):
    rank=3 if bad=='rank' else 4
    p,sid,ult,g,n=leap_config(rank=rank); raw=enable_grenades(n,rank=rank)
    spec=secondary(raw)
    if bad=='empty': spec.clear()
    if bad=='flag': spec['fixed_damage']['assume_area_after_direct_before_support']=False
    if bad=='bool': spec['fixed_damage']['effective_attack']=True
    if bad=='negative': spec['fixed_damage']['effective_attack']=-1
    if bad=='omit': raw['assume_omit_secondary_skill_effects']=True
    if bad in ('tile_ledger','tile_flag'):
        spec=secondary(raw,None,True)
        if bad=='tile_flag': spec['acid_tiles']['assume_refresh_two_rounds_no_damage']=False
    if bad=='unknown': spec['unknown']=True
    if bad=='null': raw['secondary_effects']=None
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
