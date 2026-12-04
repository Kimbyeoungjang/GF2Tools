"""Opt-in ordered enemy buff ledger and Erosion post-hit dispel."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_peritya_area import setup, go
from test_combat_acid_action_matrix_dynamic import condition
from test_combat_acid_vitals import state


def buff(bid, defense=0, dispellable=True):
    return dict(buff_id=bid,flat_defense=defense,dispellable=dispellable)


def configured(rank=1):
    skill=10210501 if rank==0 else 10210502
    p,sid=setup(skill,rank,((3,4),(4,5),(3,6)))
    cfg=dict(targets=[dict(target_id=1,buffs=[buff(11,20,False),buff(12,40),buff(13,20),buff(14,10),buff(15,5)]),
                      dict(target_id=2,buffs=[buff(12,40)]),dict(target_id=3,buffs=[buff(16,30)])],
             assume_damage_before_dispel=True,assume_list_order=True,assume_base_defense_excludes_buffs=True,assume_no_other_buff_changes=True)
    p['peritya_area'].update(erosion=True,enemy_buff_state=cfg)
    return p,sid,skill


@pytest.mark.parametrize('rank,removed,remaining,defense',[(0,[12],[11,13,14,15],55),(1,[12,13,14],[11,15],25),(6,[12,13,14],[11,15],25)])
def test_dispel(rank,removed,remaining,defense):
    p,sid,skill=configured(rank)
    original=deepcopy(p)
    m=go(p,sid,skill)
    assert m['complete'] and p==original
    a,b=m['paths'][0]['actions']
    r=a['peritya_area']
    assert r['buff_dispel_automatically_applied'] and not r['actual_dispel_confirmed']
    x,y=r['buff_dispel_events']
    assert x['removed_ids']==removed and x['after_ids']==remaining and x['immune_ids']==[11]
    assert y['removed_ids']==[12] and y['after_ids']==[]
    assert a['hits'][0]['target_modifier_hypothesis']['enemy_buff_flat_defense']==95
    assert b['hits'][0]['target_modifier_hypothesis']['enemy_buff_flat_defense']==defense
    assert b['hits'][0]['target_modifier_hypothesis']['effective_defense']==str(defense)
    assert [h['predicted_damage'] for h in a['hits']]==[43,60]
    assert b['hits'][0]['predicted_damage']==(83 if rank==0 else 104)
    assert [v[0] for v in m['paths'][0]['projected_targets'][3]['enemy_buffs']]==[16]


def test_empty_and_immune():
    p,sid,skill=configured()
    p['peritya_area']['enemy_buff_state']['targets'][0]['buffs']=[buff(11,20,False)]
    p['peritya_area']['enemy_buff_state']['targets'][1]['buffs']=[]
    m=go(p,sid,skill)
    assert m['complete']
    assert all(not r['removed_ids'] for r in m['paths'][0]['actions'][0]['peritya_area']['buff_dispel_events'])


def test_dead_branch():
    p,sid,skill=configured()
    p['klukai_resource']['ultimate_area']['casts'][0]['secondary_targets'][0]['base_damage']=0
    rows=[condition(i,attack=100) for i in (1,2,211)]+[condition(210,attack=100,critical=None,rate=25)]
    m=go(p,sid,skill,rows=rows,st={1:state(1000,10),2:state(70,10),3:state(1000,10)})
    assert m['complete']
    for path in m['paths']:
        e=path['actions'][0]['peritya_area']['buff_dispel_events'][1]
        assert e['alive']==(path['probability']=='3/4')
        assert e['removed_ids']==([12] if e['alive'] else [])


@pytest.mark.parametrize('error',['missing','duplicate_target','duplicate_buff','nonbool','negative','assumption','debuff','no_erosion','unknown_target','too_many'])
def test_invalid(error):
    p,sid,skill=configured()
    cfg=p['peritya_area']['enemy_buff_state']; rows=cfg['targets']; buffs=rows[0]['buffs']
    if error=='missing': rows.pop()
    if error=='duplicate_target': rows[1]['target_id']=1
    if error=='duplicate_buff': buffs.append(buff(11))
    if error=='nonbool': buffs[0]['dispellable']=1
    if error=='negative': buffs[0]['flat_defense']=-1
    if error=='assumption': cfg['assume_list_order']=False
    if error=='debuff': buffs.append(buff(340602))
    if error=='no_erosion': p['peritya_area']['erosion']=False
    if error=='unknown_target': rows[1]['target_id']=99
    if error=='too_many': buffs.extend(buff(i) for i in range(100,170))
    with pytest.raises(ValueError): go(p,sid,skill)
