"""Mechty fixed-key source validation and conditional state transitions."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import basic
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_area import mechty_key_tick, mechty_key_pre


def keys(p, ids, large=()):
    cfg=dict(keys=list(ids),large_target_ids=list(large),assume_initial_no_key_debuffs=True,
             assume_round_tick_refresh=True,assume_list_order=True,assume_basic_dispel_before_damage=True)
    p['mechty_area']['fixed_keys']=cfg
    return cfg


def buffs(cfg):
    cfg['enemy_buff_state']=dict(targets=[dict(target_id=i,buffs=[dict(buff_id=11,flat_defense=20,dispellable=False),dict(buff_id=12,flat_defense=40,dispellable=True),dict(buff_id=13,flat_defense=40,dispellable=True),dict(buff_id=14,flat_defense=40,dispellable=True)] if i==3 else []) for i in (1,2,3)],assume_base_defense_excludes_buffs=True,assume_no_other_buff_changes=True)


def fight(p,sid,ult,turn=2,weak=False):
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)]
    if weak:
        rows[0]['operands']['weakness_count']=1
        rows[2]['operands']['weakness_count']=1
    return model(run(p,{i:state(10000,40) for i in (1,2,3)},rows,slots=[(1,sid,1),(1,ult,3),(turn,10510101,3)],ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0),(3,1,0),(3,2,0)))))


def test_pre_dispel_changes_damage_and_persists():
    p,sid,ult,g=setup(); cfg=keys(p,[205105]); buffs(cfg); basic(p,g,10510101); saved=deepcopy(p)
    m=fight(p,sid,ult); assert m['complete'] and p==saved
    a=m['paths'][0]['actions'][-1]; e=a['mechty_fixed_keys']['pre_dispel']['buff_dispel_events'][0]
    assert e['removed_ids']==[12,13] and e['immune_ids']==[11] and e['after_ids']==[11,14]
    assert a['hits'][0]['target_modifier_hypothesis']['enemy_buff_flat_defense']==60
    assert a['hits'][0]['predicted_damage']==50
    assert m['paths'][0]['projected_targets'][3]['enemy_buffs']==((11,False,20),(14,True,40))


@pytest.mark.parametrize('turn,remaining',[(2,1),(3,0),(5,0)])
def test_large_key_duration(turn,remaining):
    p,sid,ult,g=setup(key=True); keys(p,[205103],[1,3]); basic(p,g,10510101)
    m=fight(p,sid,ult,turn); assert m['complete']
    path=m['paths'][0]; a=path['actions'][0]; e=a['mechty_fixed_keys']['pre_grants']
    assert e==[dict(target_id=1,buff_id=340902,remaining_before=0,remaining_after=2)]
    assert a['hits'][0]['before']['mechty_key_debuffs']==((340902,2),)
    assert path['projected_targets'][1]['mechty_key_debuffs']==(((340902,remaining),) if remaining else ())
    assert path['projected_targets'][2]['mechty_key_debuffs']==()
    assert path['projected_targets'][3]['mechty_key_debuffs']==()


def test_weakness_after_attack_and_random_candidate():
    p,sid,ult,g=setup(); keys(p,[205101,205102]); basic(p,g,10510101)
    m=fight(p,sid,ult,weak=True); assert m['complete']
    path=m['paths'][0]; a=path['actions'][0]; b=path['actions'][-1]
    assert a['mechty_fixed_keys']['post_grants']==[dict(target_id=1,buff_id=341101,remaining_before=0,remaining_after=1)]
    assert a['hits'][0]['before']['mechty_key_debuffs']==()
    assert not a['mechty_fixed_keys']['random_buff_candidate']
    assert b['mechty_fixed_keys']['random_buff_candidate']
    assert path['projected_targets'][1]['mechty_key_debuffs']==()
    assert path['projected_targets'][3]['mechty_key_debuffs']==((341101,1),)


def test_no_weakness_no_grant():
    p,sid,ult,g=setup(); keys(p,[205102]); m=execute(p,sid,ult)
    assert m['complete'] and m['paths'][0]['actions'][0]['mechty_fixed_keys']['post_grants']==[]


def test_dead_target_no_post_grant():
    p,sid,ult,g=setup(); keys(p,[205102]); rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)]
    rows[0]['operands']['weakness_count']=1
    m=execute(p,sid,ult,rows=rows,st={1:state(100,40),2:state(1000,40),3:state(1000,40)})
    assert m['complete'] and not m['paths'][0]['actions'][0]['mechty_fixed_keys']['post_grants']


def test_refresh_and_branch_copy():
    cfg=dict(keys=(205103,),large=frozenset([1])); s={1:dict(hp=100,mechty_key_debuffs=((340902,1),))}
    updated,receipt=mechty_key_pre(cfg,s,[dict(skill_id=10510512,target_id=1)])
    assert s[1]['mechty_key_debuffs']==((340902,1),)
    assert updated[1]['mechty_key_debuffs']==((340902,2),)
    assert receipt['pre_grants'][0]['remaining_before']==1
    assert mechty_key_tick(updated,2)[1]['mechty_key_debuffs']==()


@pytest.mark.parametrize('bad',['duplicate','max','unknown','area_mismatch','large_missing','large_duplicate','large_unkeyed','flag','missing_buffs','unkeyed_buffs'])
def test_invalid(bad):
    p,sid,ult,g=setup(); cfg=keys(p,[])
    if bad=='duplicate': cfg['keys']=[205101,205101]
    elif bad=='max': cfg['keys']=[205101,205102,205104,205106]
    elif bad=='unknown': cfg['keys']=[202101]
    elif bad=='area_mismatch': cfg['keys']=[205103]
    elif bad=='large_missing': cfg['large_target_ids']=[99]
    elif bad=='large_duplicate': cfg['large_target_ids']=[1,1]
    elif bad=='large_unkeyed': cfg['large_target_ids']=[1]
    elif bad=='flag': cfg['assume_round_tick_refresh']=False
    elif bad=='missing_buffs': cfg['keys']=[205105]
    else: buffs(cfg)
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_partial_keys_report_not_automatic():
    p,sid,ult,g=setup(); keys(p,[205101,205104,205106]); basic(p,g,10510101)
    m=fight(p,sid,ult); assert m['complete']
    r=m['paths'][0]['actions'][-1]['mechty_fixed_keys']
    assert r['nominal_random_buff_turns']==1 and r['random_buff_outcome_mode']=='not_modeled'
    assert not r['pre_grants'] and not r['post_grants']


def test_key_state_with_dream_and_tiles():
    from test_combat_acid_action_matrix_mechty_dream import dream
    from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
    p,sid,ult,g=setup(key=True); keys(p,[205103],[1,2]); enable_tiles(dream(p))
    m=execute(p,sid,ult); assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert len(a['mechty_fixed_keys']['pre_grants'])==2
    assert len(a['mechty_area']['fixed_hits'])==2
    assert len(a['mechty_acid_tiles']['after'])==5
    assert m['paths'][0]['projected_targets'][2]['mechty_key_debuffs']==((340902,2),)
