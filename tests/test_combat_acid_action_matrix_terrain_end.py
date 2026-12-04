"""Explicit terminal terrain damage probe; no scored state mutation."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_terrain import action_end_probe, configure_action_end_probe
from gfl2tool.services.doll_combat.mechty_area import acid_tile_cast, acid_tile_tick, acid_tile_receipt
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import dream
from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
from test_combat_acid_action_matrix_terrain_ownership import ownership


def tile(attack=103,owner=1051,scope='enemy'):
    return dict(creator_attack=attack,owner_doll_id=owner,target_scope=scope)


@pytest.mark.parametrize('rounding,damage',[('floor',51),('ceil',52)])
@pytest.mark.parametrize('hp',[0,40,100])
@pytest.mark.parametrize('cells',[1,3])
def test_damage(rounding,damage,hp,cells):
    states={1:dict(hp=hp,stability=5,broken=False)}
    contacts=dict(targets=[dict(target_id=1,tiles=[tile()]*cells)] if hp else [])
    saved=deepcopy((states,contacts))
    r=action_end_probe(dict(target_ids=(1,),rounding=rounding),contacts,states)
    a=r['targets'][0]; expected=damage if hp else 0
    assert r['complete'] and a['assumed_damage']==expected and a['hp_after']==max(0,hp-expected)
    assert a['effective_hp_loss']==min(hp,expected) and a['overkill']==max(0,expected-hp)
    assert bool(a['instability_grant'])==(hp>expected) and (states,contacts)==saved


@pytest.mark.parametrize('tiles,status',[
    ([], 'no_eligible_contact'),([tile(scope='ally')],'no_eligible_contact'),
    ([tile(None)],'unresolved_owner_scope_or_attack'),([tile(owner=None)],'unresolved_owner_scope_or_attack'),
    ([tile(owner=1021)],'unresolved_owner_scope_or_attack'),([tile(scope=None)],'unresolved_owner_scope_or_attack'),
    ([tile(),tile(104)],'unresolved_owner_scope_or_attack'),([tile(),tile(scope=None)],'unresolved_owner_scope_or_attack'),
    ([tile(0,scope='all')],'resolved_under_assumptions')])
def test_ambiguity(tiles,status):
    r=action_end_probe(dict(target_ids=(1,),rounding='floor'),dict(targets=[dict(target_id=1,tiles=tiles)]),{1:dict(hp=100)})
    assert r['targets'][0]['status']==status
    assert r['complete']==(not status.startswith('unresolved'))
    if not r['complete']:
        assert r['total_effective_hp_loss'] is None and r['targets'][0]['hp_after'] is None


def test_snapshot_lifecycle():
    original=(((0,0),(1,1051,'enemy',None,90)),((4,4),(2,1051,'enemy',None,200)))
    cfg=dict(generated_target_scope='enemy',attack_snapshot=dict(generated_creator_attack=103))
    new,r=acid_tile_cast(original,(0,0),dict(board_size=(5,5),blocked_tiles=set()),ownership=cfg,source_skill_id=10510502)
    assert r['before'][0]['creator_attack']==90 and r['after'][0]['creator_attack']==103
    assert dict(new)[(4,4)][4]==200 and hash(new)
    assert {x['creator_attack'] for x in acid_tile_receipt(acid_tile_tick(new,1))}=={103,200}
    assert acid_tile_tick(new,2)==()


def config(p):
    t=enable_tiles(dream(p),[((3,4),1)])
    t['contact_report']=True
    o=ownership(t,'enemy'); o['attack_snapshot']=dict(assume_generation_snapshot=True,generated_creator_attack=103)
    t['initial'][0].update(owner_doll_id=1051,target_scope='enemy',creator_attack=90)
    t['action_end_probe']=dict(target_ids=[1,2,3],rounding='floor',assume_one_trigger_per_target=True,assume_no_followup=True)
    return t


def test_integrated_probe():
    p,sid,ult,g=setup(); t=config(p)
    probe=t.pop('action_end_probe'); base=execute(p,sid,ult); t['action_end_probe']=probe
    saved=deepcopy(p); m=execute(p,sid,ult)
    assert m['complete'] and p==saved and m['conditional_expectations']==base['conditional_expectations']
    for path,old in zip(m['paths'],base['paths']):
        assert path['projected_targets']==old['projected_targets']
        report=path['acid_tile_action_end_probe']; assert report['complete'] and not report['damage_scoring']
        assert any(a['assumed_damage']==51 for a in report['targets'])
        assert any(x['creator_attack']==103 for x in path['projected_mechty_acid_tiles'])


@pytest.mark.parametrize('field,value',[('rounding','nearest'),('assume_one_trigger_per_target',False),('assume_no_followup',1),('target_ids',[]),('target_ids',[1,1]),('target_ids',[True]),('target_ids',[99])])
def test_invalid_probe(field,value):
    raw=dict(target_ids=[1],rounding='ceil',assume_one_trigger_per_target=True,assume_no_followup=True)
    raw[field]=value
    with pytest.raises(ValueError): configure_action_end_probe(raw,{1:{}})


@pytest.mark.parametrize('bad',['no_contact','no_snapshot','bad_attack','bad_flag','unknown_owner','missing_attack'])
def test_invalid_snapshot(bad):
    p,sid,ult,g=setup(); t=config(p); o=t['ownership']; r=t['initial'][0]
    if bad=='no_contact': del t['contact_report']
    if bad=='no_snapshot': del o['attack_snapshot']; del r['creator_attack']
    if bad=='bad_attack': o['attack_snapshot']['generated_creator_attack']=True
    if bad=='bad_flag': o['attack_snapshot']['assume_generation_snapshot']=False
    if bad=='unknown_owner': r['owner_doll_id']=None
    if bad=='missing_attack': del r['creator_attack']
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_night_snapshot():
    from test_combat_acid_action_matrix_mechty_night import prepare
    from test_combat_acid_action_matrix_mechty_dream import multi_turn
    p,sid,ult,g,n=prepare(key=True)
    t=p['mechty_area']['dream_state']['acid_tiles']; o=ownership(t,'enemy')
    o['attack_snapshot']=dict(assume_generation_snapshot=True,generated_creator_attack=103)
    for row in t['initial']:
        row.update(owner_doll_id=1051,target_scope='enemy',creator_attack=None)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,10510102,3)])
    assert m['complete']
    r=m['paths'][0]['actions'][-1]['preceding_mechty_night_cast']['acid_tiles']
    assert r['created_or_refreshed'] and all(x['creator_attack']==103 for x in r['after'] if x['tile'] in r['created_or_refreshed'])


def test_grenade_provisional_snapshot():
    from test_combat_acid_action_matrix_terrain_grenade import configured
    from test_combat_acid_action_matrix_terrain_intra import run
    p,sid,ult,w=configured(initial=False)
    t=p['mechty_area']['dream_state']['acid_tiles']
    t['ownership']['attack_snapshot']=dict(assume_generation_snapshot=True,generated_creator_attack=103)
    w['assume_intra_grenade_creation']=True
    a=run(p,sid,ult)
    events=[e for e in a['mechty_grenades']['events'] if 'acid_tiles' in e]
    assert events and all(e['provisional_acid_tiles']==e['acid_tiles'] for e in events)
    assert all(x['creator_attack']==103 for e in events for x in e['acid_tiles']['after'])


def test_partial_probe_no_fake_total():
    cfg=dict(target_ids=(1,2),rounding='floor')
    contacts=dict(targets=[dict(target_id=1,tiles=[tile()]),dict(target_id=2,tiles=[tile(None)])])
    r=action_end_probe(cfg,contacts,{1:dict(hp=100),2:dict(hp=100)})
    assert not r['complete'] and r['total_effective_hp_loss'] is None
    assert r['targets'][0]['hp_after']==49 and r['targets'][1]['hp_after'] is None
