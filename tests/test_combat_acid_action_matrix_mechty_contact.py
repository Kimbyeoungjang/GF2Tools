"""Terrain geometry and independent fixed-key observations."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import dream, basic, multi_turn
from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
from test_combat_acid_action_matrix_mechty_keys import keys
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_area import acid_tile_contact, acid_tile_contact_change
from gfl2tool.services.doll_combat.mechty_key_observations import compile_key_observations


def test_contact_geometry():
    pos=((0,0),((1,(2,2)),(2,(3,3)),(3,(2,1))),((1,((0,0),(0,1))),),((1051,(1,1)),),0,None,(2,0),(((0,0),1),((2,2),2),((2,3),1),((2,1),2)))
    states={1:dict(hp=100),2:dict(hp=50),3:dict(hp=0)}
    saved=deepcopy((pos,states)); r=acid_tile_contact(pos,states)
    assert [(a['target_id'],len(a['tiles'])) for a in r['targets']]==[(1,2),(2,0)]
    assert r['declared_allies'][1]['tiles'][0]['remaining']==1
    after=acid_tile_contact(pos,states|{1:dict(hp=0)})
    delta=acid_tile_contact_change(r,after)['overlap_changes']['targets'][0]
    assert delta['lost_overlap']==[[2,2],[2,3]] and not delta['present_after']
    assert (pos,states)==saved and r['damage_mode']=='not_modeled'


def test_contact_integrated_no_score_change():
    p,sid,ult,g=setup(); t=enable_tiles(dream(p),[((0,0),1)])
    baseline=execute(p,sid,ult); t['contact_report']=True; saved=deepcopy(p)
    m=execute(p,sid,ult); assert m['complete'] and p==saved
    assert m['conditional_expectations']==baseline['conditional_expectations']
    path=m['paths'][0]; c=path['actions'][0]['mechty_acid_contact']
    assert [r['target_id'] for r in c['after']['targets'] if r['tiles']]==[1,2]
    assert not c['actual_entry_exit_events_confirmed']
    assert path['projected_mechty_acid_contact']==path['actions'][-1]['mechty_acid_contact']['after']
    assert 'projected_mechty_acid_contact' not in baseline['paths'][0]


@pytest.mark.parametrize('turn,count',[(2,2),(3,0),(5,0)])
def test_contact_expiry(turn,count):
    p,sid,ult,g=setup(); enable_tiles(dream(p))['contact_report']=True
    b=10510102 if turn<4 else 10510101; basic(p,g,b)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(turn,b,3)])
    assert m['complete']
    for path in m['paths']:
        r=path['actions'][-1]['mechty_acid_contact']['before']
        assert sum(bool(x['tiles']) for x in r['targets'])==count


def test_contact_incomplete_is_null():
    p,sid,ult,g=setup(); enable_tiles(dream(p))['contact_report']=True
    m=execute(p,sid,ult,rows=[condition(i,attack=100) for i in (1,2,201)])
    assert not m['complete']
    assert all(path['projected_mechty_acid_contact'] is None for path in m['paths'] if not path['complete'])


@pytest.mark.parametrize('bad',[False,1,None])
def test_contact_flag_strict(bad):
    p,sid,ult,g=setup(); enable_tiles(dream(p))['contact_report']=bad
    with pytest.raises(ValueError): execute(p,sid,ult)


@pytest.mark.parametrize('kind,ids,expected',[('single',[],0),('single',[10],0),('single',[10,20],-200),('single',[10,20,30],-200),('area',[10,20],0),('other',[10,20],0),('unknown',[10,20],None),('unknown',[],0)])
def test_incoming_key_threshold(kind,ids,expected):
    raw=dict(incoming_hits=[dict(observation_id=1,positive_buff_ids=ids,hit_kind=kind)])
    r=compile_key_observations([205106],raw)
    assert r['incoming_hits'][0]['nominal_received_damage_modifier_permille']==expected
    assert not r['damage_scoring'] and not r['incoming_hits'][0]['actual_final_damage_confirmed']


@pytest.mark.parametrize('before,after,grant,new,removed,existing',[([], [12],12,[12],[],False),([12],[12],12,[],[],True),([12],[13],13,[13],[12],False),([12],[13],None,[13],[12],False)])
def test_random_observation(before,after,grant,new,removed,existing):
    raw=dict(random_buffs=[dict(observation_id=1,before_buff_ids=before,after_buff_ids=after,observed_granted_buff_id=grant)])
    r=compile_key_observations([205101],raw)['random_buffs'][0]
    assert (r['new_buff_ids'],r['removed_buff_ids'],r['grant_already_present_before'])==(new,removed,existing)
    assert not r['probability_confirmed'] and not r['grant_attribution_confirmed']


@pytest.mark.parametrize('bad',['no_key','duplicate_id','duplicate_buff','bool_id','kind','empty','extra','null','grant_absent'])
def test_bad_observations(bad):
    ids=[205106]; row=dict(observation_id=1,positive_buff_ids=[10,20],hit_kind='single'); raw=dict(incoming_hits=[row])
    if bad=='no_key': ids=[]
    elif bad=='duplicate_id': raw['incoming_hits'].append(row)
    elif bad=='duplicate_buff': row['positive_buff_ids']=[10,10]
    elif bad=='bool_id': row['observation_id']=True
    elif bad=='kind': row['hit_kind']='random'
    elif bad=='empty': raw={}
    elif bad=='extra': row['effect']=20
    elif bad=='null': raw=None
    elif bad=='grant_absent': ids=[205101]; raw=dict(random_buffs=[dict(observation_id=1,before_buff_ids=[],after_buff_ids=[],observed_granted_buff_id=12)])
    with pytest.raises(ValueError): compile_key_observations(ids,raw)


def test_observations_integrated_only_metadata():
    p,sid,ult,g=setup(); c=keys(p,[205106,205101]); baseline=execute(p,sid,ult)
    c['observations']=dict(incoming_hits=[dict(observation_id=1,positive_buff_ids=[10,20],hit_kind='single')])
    ids=[1,2,210,211,201,202,203]
    r=run(p,{i:state(1000,20) for i in (1,2,3)},[condition(i,attack=100) for i in ids],slots=((1,sid,1),(1,ult,3)),ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0))))
    assert model(r)['conditional_expectations']==baseline['conditional_expectations']
    area=r['skill_policy']['mechty_area']; assert area['fixed_key_observations']['incoming_hits'][0]['nominal_received_damage_modifier_permille']==-200
    assert set(area['unmodeled_key_effect_ids'])=={205101,205106}
