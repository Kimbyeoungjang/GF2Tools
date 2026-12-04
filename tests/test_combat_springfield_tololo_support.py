"""Shared water clock, source receipts and isolation."""
from copy import deepcopy

import pytest

from test_combat_springfield_team import receipt
from test_combat_springfield_cycle import scenario as cycle
from test_team_sequence import attack, action, turn
from test_combat_observed_team import report, run


def scenario(rank=6, tololo_rank=6):
    state=cycle(rank)
    state['events']=state['events'][1:7]
    for e,n in zip(state['events'],[2,3,4,5,10,11]):
        e['occurrence']=n
    state['events'][4]['receipt'].update(trigger='support',trigger_id=8,trigger_element='water',active_attack=True)
    a=attack(8,sid=10250501 if tololo_rank<4 else 10250502,rank=tololo_rank,element='water')
    # Actual rank-specific skill is selected from reviewed data.
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    grades,_=_rank_catalog()
    a['hit']['selection']['skill_id']=next(s['skill_id'] for s in grades[1025,tololo_rank] if s['skill_id'] in (10250501,10250502))
    a['unit_id']=2
    a['hit'].update(attacker_id=2,target_id=91)
    start=action(7)
    start['unit_id']=2
    return dict(shared_clock_observed=True,springfield=dict(rank=rank,state=state,members=[dict(unit_id=1,doll_id=1047,rank=rank),dict(unit_id=2,doll_id=1025,rank=tololo_rank)],damage_receipts=[receipt(10,91,300,100,500)]),
                tololo=dict(tololo_initial=[dict(unit_id=2,initial_points=0,initial_stacks=2)],events=[turn(2),start,a],damage_receipts=[receipt(8,91,500,100,700)]))


def replay(s):
    return report(run(s,mode='springfield_tololo'))['runs'][0]


@pytest.mark.parametrize('rank',[3,4,5,6])
@pytest.mark.parametrize('tololo_rank',range(7))
def test_verified_support(rank,tololo_rank):
    s=scenario(rank,tololo_rank)
    saved=deepcopy(s)
    r=replay(s)
    assert s==saved
    assert [h['unit_id'] for h in r['hits']]==[2,1]
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='1000'
    assert r['support_observations']['talis_trigger_links'][0]['trigger_occurrence']==8
    assert r['by_unit'][2]['applied_damage_including_transitions']['exact_all_recorded']=='600'
    assert r['hits'][0]['exact_expected_damage'] is not None
    assert r['hits'][1]['exact_expected_damage'] is None
    assert r['hits'][0]['target_continuity_confirmed'] is False
    assert not r['full_squad_damage_confirmed']
    points={c['occurrence']:c for c in r['observed_context']['checkpoints']}
    assert points[r['hits'][1]['pre_event_context_occurrence']]['resources']['tololo'][2]['stacks']==2


@pytest.mark.parametrize('bad',['clock','turn','collision','wrong_trigger','wrong_target','no_receipt','zero_damage','wrong_skill','wrong_recipient','unmatched_receipt','wrong_roster','dead','overlap'])
def test_reject_conflicts(bad):
    s=scenario()
    sf=s['springfield']['state']
    t=s['tololo']
    if bad=='clock':
        s['shared_clock_observed']=False
    elif bad=='turn':
        t['events'][0]['turn']=2
    elif bad=='collision':
        t['events'][1]['occurrence']=5
    elif bad=='wrong_trigger':
        sf['events'][4]['receipt']['trigger_id']=7
    elif bad=='wrong_target':
        t['events'][2]['hit']['target_id']=92
        t['damage_receipts'][0]['target_id']=92
    elif bad=='no_receipt':
        t['damage_receipts']=[]
    elif bad=='zero_damage':
        t['damage_receipts'][0].update(hp_lost=0,shield_consumed=0)
    elif bad=='wrong_skill':
        t['events'][2]['hit']['element']='physical'
    elif bad=='wrong_recipient':
        sf['events'][4]['receipt']['recipient_id']=1
    elif bad=='unmatched_receipt':
        t['damage_receipts'].append(receipt(7,91))
    elif bad=='wrong_roster':
        s['springfield']['members'][1]['doll_id']=1041
    elif bad=='dead':
        sf['allies'][1]['hp']=0
    elif bad=='overlap':
        sf['events'].insert(4,dict(event='action_start',occurrence=6,action_id=1,extra_action=False))
    with pytest.raises(ValueError):
        replay(s)


def test_missing_talis_damage_not_zero():
    s=scenario()
    s['springfield']['damage_receipts']=[]
    r=replay(s)
    assert r['total']['applied_damage_including_transitions']['exact_known_subtotal']=='600'
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] is None


def overflow_scenario():
    from test_combat_springfield_extensions import damage
    s=scenario()
    es=s['springfield']['state']['events']
    # Preserve real heal order: overflow fills the recipient before the attack.
    row=es.pop()
    row['occurrence']=6
    row['receipt'].update(hp_before=900,hp_after=1000)
    es.insert(4,row)
    es[-1]['receipt'].update(hp_before=1000,hp_after=1000)
    es.insert(5,dict(damage(hit=8),occurrence=9,observed_damage=700,base_damage=700))
    return s


def test_verified_overflow_source():
    s=overflow_scenario()
    r=replay(s)
    candidate=r['hits'][0]['springfield_support_candidate']
    assert candidate['source_identity_verified']
    assert candidate['record_occurrence']==6
    assert candidate['models']['display_whole_steps']['exact_damage_candidate']=='770'
    assert r['hits'][0]['exact_expected_damage']=='1534'
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='1000'


@pytest.mark.parametrize('bad',['source','recipient','target','element','offered','future_record','removed','killed','new_talis'])
def test_verified_link_rejections(bad):
    s=overflow_scenario()
    es=s['springfield']['state']['events']
    comparison=next(e for e in es if e['event']=='overflow_damage')
    if bad=='source':
        comparison['hit_id']=7
    elif bad=='recipient':
        comparison['recipient_id']=1
    elif bad=='target':
        comparison['target_id']=92
    elif bad=='element':
        comparison['element']='physical'
    elif bad=='offered':
        comparison['observed_damage']=701
    elif bad=='future_record':
        row=es.pop(4)
        row['occurrence']=9
        comparison['occurrence']=10
        es[-1]['occurrence']=11
        es.insert(4,row)
        s['springfield']['damage_receipts'][0]['occurrence']=11
    elif bad=='removed':
        es.insert(5,dict(event='overflow_remove',occurrence=9,recipient_id=2,instance_id=9,isolated_observed=True))
        comparison['occurrence']=10
        es[-1]['occurrence']=11
        s['springfield']['damage_receipts'][0]['occurrence']=11
    elif bad=='killed':
        s['tololo']['events'][-1]['target_killed']=True
    elif bad=='new_talis':
        # Delay summoning until after the trigger, before the callback.
        row=es.pop(1)
        row['occurrence']=9
        comparison['occurrence']=10
        es[-1]['occurrence']=11
        es.insert(4,row)
        s['springfield']['damage_receipts'][0]['occurrence']=11
    with pytest.raises(ValueError):
        replay(s)


def test_cohort_source_and_context():
    a=overflow_scenario()
    b=deepcopy(a)
    b['tololo']['damage_receipts'][0]['hp_lost']=510
    c=deepcopy(a)
    c['tololo']['tololo_initial'][0]['initial_stacks']=3
    d=deepcopy(a)
    for stream in (d['springfield']['state']['events'],d['springfield']['damage_receipts'],d['tololo']['events'],d['tololo']['damage_receipts']):
        for e in stream:
            e['occurrence']+=100
    for e in d['springfield']['state']['events']:
        if e['event']=='overflow_damage':
            e['hit_id']+=100
        if e['event']=='talis' and e['receipt']['event']=='attack':
            e['receipt']['trigger_id']+=100
    out=report(*(run(s,rid=i,mode='springfield_tololo') for i,s in enumerate((a,b,c,d),1)))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2,4],[3]]
    assert out['path_cohorts'][0]['applied_damage']['exact_mean']=='3010/3'


def test_clock_preserves_unchanged_resource_attack():
    r=replay(scenario())
    assert r['hits'][1]['pre_event_context_occurrence']==8
    clock={c['occurrence']:c for c in r['observed_context']['checkpoints']}
    assert clock[8]['event']=='tololo_attack'
    assert clock[8]['resources']['tololo'][2]['points']==0


@pytest.mark.parametrize('with_support',[True,False])
def test_physical_path(with_support):
    s=scenario()
    e=s['tololo']['events'][-1]
    e['hit']['selection']['skill_id']=10250702
    e['hit']['element']='physical'
    e['own_buff_count']=2
    if with_support:
        with pytest.raises(ValueError):
            replay(s)
    else:
        s['springfield']['state']['events']=s['springfield']['state']['events'][:4]
        s['springfield']['damage_receipts']=[]
        r=replay(s)
        assert r['resource_by_unit'][2]['tololo']['points']==2
        assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='600'


def test_extra_action_pending_excluded():
    s=scenario()
    s['tololo']['tololo_initial'][0]['initial_points']=4
    e=s['tololo']['events'][-1]
    e['weakness_hit']=True
    e['hit']['weakness_count']=1
    out=report(run(s,mode='springfield_tololo'))
    assert out['pending_run_ids']==[1] and out['path_cohorts']==[]
    assert out['runs'][0]['resource_by_unit'][2]['tololo']['extra_action_pending']
