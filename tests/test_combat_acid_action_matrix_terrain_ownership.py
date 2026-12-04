"""Opt-in terrain provenance without damage scoring."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mechty_area import acid_tile_cast, acid_tile_tick
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import dream, multi_turn
from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
from test_combat_acid_action_matrix_mechty_night import prepare, add_klukai_basic
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary


def ownership(t,scope=None):
    t['ownership']=dict(assume_replace_owner_on_refresh=True,generated_target_scope=scope)
    return t['ownership']


@pytest.mark.parametrize('scope',[None,'ally','enemy','all'])
@pytest.mark.parametrize('old',[None,1051,1021])
def test_cast_replace_and_expiry(scope,old):
    initial=(((0,0),(1,old,'all',None)),((4,4),(2,1021,'enemy',None)))
    result,r=acid_tile_cast(initial,(0,0),dict(board_size=(5,5),blocked_tiles={(0,1)}),
        ownership=dict(generated_target_scope=scope),source_skill_id=10510502)
    assert dict(result)=={(0,0):(2,1051,scope,10510502),(1,0):(2,1051,scope,10510502),(4,4):initial[1][1]}
    assert r['owner_replaced_or_resolved']==([[0,0]] if old!=1051 else [])
    assert r['before'][0]['owner_doll_id']==old
    assert all(x['creator_attack'] is None for x in r['after'])
    assert all(v[0]==1 for _,v in acid_tile_tick(result,1))
    assert acid_tile_tick(result,2)==()
    hash(result)


def test_area_contact_and_score_unchanged():
    p,sid,ult,g=setup(); t=enable_tiles(dream(p),[((3,4),1),((0,0),2)]); t['contact_report']=True
    base=execute(p,sid,ult)
    ownership(t,'enemy'); t['initial'][0].update(owner_doll_id=1021,target_scope='all'); t['initial'][1].update(owner_doll_id=None,target_scope=None)
    saved=deepcopy(p); m=execute(p,sid,ult)
    assert m['complete'] and p==saved and m['conditional_expectations']==base['conditional_expectations']
    a=m['paths'][0]['actions'][0]; r=a['mechty_acid_tiles']
    assert r['owner_replaced_or_resolved']==[[3,4]]
    assert r['after'][0]['owner_doll_id'] is None
    contact=a['mechty_acid_contact']['after']['targets'][0]['tiles']
    assert contact[0]['owner_doll_id']==1051 and contact[0]['source_skill_id']==sid
    assert m['paths'][0]['projected_mechty_acid_tiles']==r['after']
    changes=a['mechty_acid_contact']['overlap_changes']['targets'][0]['ownership_or_source_changes']
    assert changes[0]['tile']==[3,4] and changes[0]['before']['owner_doll_id']==1021
    assert changes[0]['after']['owner_doll_id']==1051


@pytest.mark.parametrize('bad',['flag','scope','null','extra','owner_bool','owner_zero','initial_scope','missing'])
def test_validation(bad):
    p,sid,ult,g=setup(); t=enable_tiles(dream(p),[((0,0),1)]); o=ownership(t)
    row=t['initial'][0]; row.update(owner_doll_id=1051,target_scope=None)
    if bad=='flag': o['assume_replace_owner_on_refresh']=False
    if bad=='scope': o['generated_target_scope']='unknown'
    if bad=='null': t['ownership']=None
    if bad=='extra': o['extra']=True
    if bad=='owner_bool': row['owner_doll_id']=True
    if bad=='owner_zero': row['owner_doll_id']=0
    if bad=='initial_scope': row['target_scope']='unknown'
    if bad=='missing': del row['owner_doll_id']
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_night_ownership():
    p,sid,ult,g,n=prepare(key=True); ownership(p['mechty_area']['dream_state']['acid_tiles'])
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert m['complete']; e=m['paths'][0]['actions'][-1]['preceding_mechty_night_cast']
    r=e['acid_tiles']; after={tuple(x['tile']):x for x in r['after']}
    for tile in r['created_or_refreshed']:
        assert after[tuple(tile)]['source_skill_id']==e['skill_id'] and after[tuple(tile)]['owner_doll_id']==1051


@pytest.mark.parametrize('rank',[0,4,6])
def test_grenade_ownership_and_expiry(rank):
    p,sid,ult,g,n=leap_config(rank=rank); t=enable_tiles(p['mechty_area']['dream_state']); ownership(t)
    secondary(enable_grenades(n,rank=rank),None,True); add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10520101,3)])
    assert m['complete']; path=m['paths'][0]
    for e in path['actions'][0]['mechty_grenades']['events']:
        if e['kind']=='area':
            r=e['acid_tiles']; after={tuple(x['tile']):x for x in r['after']}
            for tile in r['created_or_refreshed']:
                assert after[tuple(tile)]['source_skill_id']==e['acid_tile_candidate_skill_id']
    assert all(x['owner_doll_id']==1051 and x['remaining']==1 for x in path['projected_mechty_acid_tiles'])
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10520101,3),(4,10520101,3)])
    assert m['complete'] and not m['paths'][0]['projected_mechty_acid_tiles']


@pytest.mark.parametrize('field,new',[('owner_doll_id',1051),('target_scope','enemy'),('source_skill_id',10510502),('remaining',2)])
def test_contact_refresh_is_not_entry(field,new):
    from gfl2tool.services.doll_combat.mechty_area import acid_tile_contact_change
    row=dict(tile=[1,1],remaining=1,owner_doll_id=1021,target_scope='all',source_skill_id=None)
    before=dict(targets=[dict(target_id=1,tiles=[row])],declared_allies=[])
    after=deepcopy(before); after['targets'][0]['tiles'][0][field]=new
    result=acid_tile_contact_change(before,after)['overlap_changes']['targets']
    if field=='remaining':
        assert result==[]
    else:
        assert result[0]['new_overlap']==result[0]['lost_overlap']==[]
        assert result[0]['ownership_or_source_changes'][0]['after'][field]==new
