"""Peritya support snapshots and leap source links in a shared acid battle."""
from copy import deepcopy

import pytest

from test_combat_klukai_allies import fixture, result
from test_combat_klukai_acid import event
from test_combat_klukai_chain import loss
from test_combat_observed_team import report, run


def snap(n, targets, primary=None, movement=3, moved=False, points=None):
    primary = targets[0] if primary is None else primary
    return dict(anchor_occurrence=n,primary_target_id=primary,remaining_movement=movement,moved_before=moved,
                targets=[dict(target_id=t,debuff_count=3,displacement_immune=False,distance_to_primary=int(t!=primary)) for t in targets],support_points=points)


def config(attacks, keys=None, leap=False, imprint=False):
    return dict(unit_id=2,keys=keys or [],leap=leap,imprint=imprint,point_cap=6,complete_support_history=True,attacks=attacks)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('moved',[False,True])
@pytest.mark.parametrize('movement',[0,2,4])
def test_support_snapshot(rank,moved,movement):
    s=fixture(ally_rank=rank)
    gain=1+2*int(rank>=5 and not moved)
    s['peritya_observations']=[config([snap(2,[91],movement=movement,moved=moved,points=dict(before=4,after=min(6,4+gain)))],keys=[202102,202103])]
    original=deepcopy(s)
    r=result(s)
    c=r['support_observations']['ally_attacks'][0]['peritya_candidate']
    assert s==original and c['nominal_coefficient_permille']==500
    assert c['movement_damage_percent']==min(movement,3)*10
    assert c['support_gain']['nominal_gain']==gain and c['support_gain']['error']==0
    assert c['support_gain']['overflow']==max(0,4+gain-6)
    assert c['cleanse_self_max']==(0 if moved else 2)
    assert c['movement_buff_candidate']==(movement>0)
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='650'


def leap_fixture(rank=6):
    s=fixture(ally_rank=rank)
    es=s['state']['chain']['events']
    es[:]=es[:1]+[event(2,'external_loss',target_id=91,**loss(700,650)),
                  event(3,'external_loss',target_id=92,**loss(900,850)),
                  event(4,'external_loss',target_id=93,**loss(1000,900)),
                  event(5,'external_loss',target_id=93,**loss(900,800)),
                  event(6,'external_loss',target_id=92,**loss(850,800))]
    s['state']['events']=[]
    s['event_turns']=[dict(occurrence=n,turn=1) for n in range(1,7)]
    sid=102108031 if rank==6 else 102108011
    s['ally_attacks']=[dict(unit_id=2,skill_id=sid,loss_occurrences=[2],hit_list_complete=True,trigger_occurrence=1),
                       dict(unit_id=2,skill_id=sid,loss_occurrences=[3],hit_list_complete=True,trigger_occurrence=1),
                       dict(unit_id=3,skill_id=10510501,loss_occurrences=[4],hit_list_complete=True,trigger_occurrence=None),
                       dict(unit_id=2,skill_id=102109081,loss_occurrences=[5,6],hit_list_complete=True,trigger_occurrence=4)]
    points=dict(before=0,after=3 if rank>=5 else 1)
    s['peritya_observations']=[config([snap(2,[91],points=points),snap(3,[92],points=points),snap(6,[93,92],points=points)],leap=True)]
    return s


@pytest.mark.parametrize('rank',range(7))
def test_leap_support(rank):
    s=leap_fixture(rank)
    r=result(s)
    a=r['support_observations']['ally_attacks'][-1]
    assert a['element']=='acid' and a['attack_kind']=='support'
    c=a['peritya_candidate']
    assert c['support_index']==3 and c['target_effects'][0]['nominal_stability']==2
    assert c['target_effects'][1]['acid_debuff_damage_percent']==15
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='750'
    assert r['by_unit'][2]['hits']['applied_damage']['exact_all_recorded']=='250'


@pytest.mark.parametrize('case',['no_leap','history','missing_snapshot','distance','wrong_primary','wrong_order','wrong_rank','key_count','dup_key','nonbool','wrong_target','orphan','range','variant','zero_distance'])
def test_reject_invalid(case):
    s=leap_fixture()
    cfg=s['peritya_observations'][0]
    a=cfg['attacks'][-1]
    if case=='no_leap': cfg['leap']=False
    elif case=='history': cfg['complete_support_history']=False
    elif case=='missing_snapshot': cfg['attacks'].pop()
    elif case=='distance': a['targets'][1]['distance_to_primary']=2
    elif case=='wrong_primary': a['primary_target_id']=91
    elif case=='wrong_order': s['ally_attacks'][0]['skill_id']=102109081
    elif case=='wrong_rank': s['ally_attacks'][0]['skill_id']=102108011
    elif case=='key_count': cfg['keys']=[202101,202102,202103,202104]
    elif case=='dup_key': cfg['keys']=[202101,202101]
    elif case=='nonbool': a['moved_before']=1
    elif case=='wrong_target': a['targets'][1]['target_id']=91
    elif case=='orphan': cfg['attacks'].append(snap(8,[91],points=dict(before=1,after=2)))
    elif case=='range': a['remaining_movement']=-1
    elif case=='variant': s['ally_attacks'][-1]['skill_id']=102108031
    else: a['targets'][1]['distance_to_primary']=0
    with pytest.raises(ValueError): result(s)


@pytest.mark.parametrize('rank',range(7))
def test_active_snapshot(rank):
    s=fixture(ally_rank=rank)
    sid=10210401 if rank<3 else 10210402 if rank==3 else 10210403
    s['ally_attacks'][1].update(unit_id=2,skill_id=sid)
    s['peritya_observations']=[config([snap(2,[91],points=dict(before=0,after=3 if rank>=5 else 1)),snap(4,[92,93])],leap=True,imprint=True)]
    c=result(s)['support_observations']['ally_attacks'][-1]['peritya_candidate']
    assert c['ultimate_target_damage_percent']==10 and c['imprint_damage_percent']==7 and c['ultimate_pull_candidate']
    assert c['target_effects'][0]['acid_debuff_damage_percent']==15


def test_variants_and_grouping():
    s=fixture()
    s['ally_attacks'][1].update(unit_id=2,skill_id=10210511)
    s['peritya_observations']=[config([snap(2,[91],points=dict(before=0,after=1)),snap(4,[92,93])],keys=[202106])]
    c=result(s)['support_observations']['ally_attacks'][-1]['peritya_candidate']
    assert [t['nominal_stability'] for t in c['target_effects']]==[5,1]
    b=deepcopy(s)
    b['peritya_observations'][0]['attacks'][0]['remaining_movement']=0
    out=report(run(s,mode='klukai'),run(b,2,mode='klukai'))
    assert len(out['path_cohorts'])==2
    s['peritya_observations'][0]['keys']=[]
    with pytest.raises(ValueError): result(s)


def test_enhanced_support_dual_source():
    from test_combat_klukai_key_cycle import obs
    s=leap_fixture()
    s['state']['chain']['events'].append(event(7,'ally_zeal_gain',source_occurrence=6,zeal_after=4))
    s['state']['events']=[obs(8,'resource',trigger='ally_support_attack',source_id=6,observed_gain=1,counter_after=2,cooldown_after=3,enemy_count=None),
                         obs(9,'resource',trigger='ally_acid_damage',source_id=6,observed_gain=1,counter_after=0,cooldown_after=1,enemy_count=None)]
    s['event_turns'] += [dict(occurrence=n,turn=1) for n in (7,8,9)]
    r=result(s)
    assert [e['trigger'] for e in r['support_observations']['ally_effect_links']]==['ally_zeal_gain','ally_support_attack','ally_acid_damage']
    assert r['resource_by_unit'][1]['dedicated']['cooldown']==1
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='750'


def test_physical_variant():
    s=fixture()
    s['state']['chain']['events'].pop()
    s['state']['events'].pop()
    s['event_turns']=[dict(occurrence=n,turn=1) for n in (1,2,3,4,6)]
    s['ally_attacks'][1].update(unit_id=2,skill_id=10210711)
    a=snap(4,[92,93])
    a['targets'][1]['displacement_immune']=True
    s['peritya_observations']=[config([snap(2,[91],points=dict(before=0,after=1)),a],keys=[202104],leap=True)]
    c=result(s)['support_observations']['ally_attacks'][-1]
    assert c['element']=='physical'
    assert [t['displacement_damage_percent'] for t in c['peritya_candidate']['target_effects']]==[0,15]
    assert [t['acid_debuff_damage_percent'] for t in c['peritya_candidate']['target_effects']]==[0,0]


def test_incomplete_support_history():
    s=fixture()
    c=config([snap(2,[91],points=dict(before=0,after=1))],leap=True)
    c['complete_support_history']=False
    s['peritya_observations']=[c]
    assert 'peritya_support_history_incomplete' in result(s)['coverage_flags']
