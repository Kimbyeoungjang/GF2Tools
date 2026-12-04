"""Mechty leap: independent state, source receipts, and repeated-run exclusion."""
from copy import deepcopy
import pytest
from test_combat_klukai_acid import event
from test_combat_klukai_chain import loss
from test_combat_klukai_team import scenario, state
from test_combat_klukai_allies import result
from test_combat_mechty_attacks import snapshot
from test_combat_mechty_cycle import heal
from test_combat_observed_team import report, run


def fixture(rank=6, points=6, delta=0):
    cap=2 if rank<3 else 3
    s=state()
    s['chain']['events'].append(event(3,'external_loss',target_id=93,**loss(1000,900)))
    for i in range(cap):
        s['chain']['events'].append(event(4+i,'external_loss',target_id=93,**loss(900-i*100,800-i*100-(delta if i==cap-1 else 0))))
    out=scenario(s);out['members'][1]=dict(unit_id=2,doll_id=1051,rank=rank)
    out['ally_attacks']=[dict(unit_id=2,skill_id=10510101,loss_occurrences=[3],hit_list_complete=True,trigger_occurrence=None)]
    out['mechty_observations']=[dict(unit_id=2,keys=[],imprint=False,point_cap=6,attacks=[snapshot(3,[93],False,points=dict(before=0,after=0))])]
    es=[event(2,'leap_turn_start',points_before=points,points_after=0,debuffs_before=4,debuffs_after=max(0,4-points),recipients=[1,2]),
        event(7,'leap_action_end',action_occurrence=3,observed_sweet_sleep_stacks=cap,loss_occurrences=list(range(4,4+cap)),effective_attack=1001,
              heals=[heal(1,500,600,sb=1,sa=2),heal(2,950,1000,sb=10,sa=10)]),
        event(8,'leap_awaken',skill_id=105109089)]
    out['mechty_cycle_observations']=[dict(unit_id=2,initial_points=points,initial_dreaming=False,leap=True,events=es)]
    out['event_turns']=[dict(occurrence=n,turn=1) for n in sorted([1,3,*range(4,4+cap),2,7,8])]
    return out


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,1,6])
def test_leap(rank,points):
    s=fixture(rank,points);old=deepcopy(s);r=result(s);c=r['support_observations']['mechty_cycle'];start,attack,end,awake=c['events'];cap=2 if rank<3 else 3
    assert s==old and c['initial'][2]['leap']['sleepwalking'] and not c['initial'][2]['dreaming']
    assert start['after']['points']==0 and start['detail']['points_consumed']==points and start['detail']['dispel_error']==0
    assert start['detail']['nominal_acid_bonus_percent']==points*5
    assert end['detail']['nominal_attack_count']==cap and not c['leap_incomplete']
    assert len(r['non_hit_damage'])==cap and all(t['kind']=='mechty_leap_observed_damage' and not t['direct_hit_confirmed'] for t in r['non_hit_damage'])
    assert r['by_unit'][2]['hits']['applied_damage']['exact_all_recorded']=='100'
    assert r['by_unit'][2]['applied_damage_including_transitions']['exact_all_recorded']==str(100+cap*100)
    assert c['heals'][0]['exact_nominal_hp']=='1001/10' and c['heals'][0]['exact_hp_error']=='-1/10'
    assert c['heals'][1]['exact_capped_hp']=='50' and c['heals'][1]['stability_error']==0
    assert awake['detail']['nominal_extra_movement']==5 and not awake['after']['leap']['sleepwalking']
    assert start['after']['leap']['sleepwalking'] and c['initial'][2]['leap']['last_granted_sweet_sleep_stacks']==0
    assert not r['full_squad_damage_confirmed']


@pytest.mark.parametrize('case',['no_key','bool','points','not_all','dup_recipient','source','overlap','dup_loss','future','nonloss','too_many','heal_dup','bad_skill','turn','no_start','second_end'])
def test_invalid(case):
    s=fixture();c=s['mechty_cycle_observations'][0];start,end,awake=c['events']
    if case=='no_key': c['leap']=False
    elif case=='bool': c['leap']=1
    elif case=='points': start['points_after']=1
    elif case=='not_all': start['recipients']=[1]
    elif case=='dup_recipient': start['recipients']=[1,1]
    elif case=='source': end['action_occurrence']=1
    elif case=='overlap': end['loss_occurrences']=[3,4,5]
    elif case=='dup_loss': end['loss_occurrences']=[4,4,5]
    elif case=='future': end['loss_occurrences']=[4,5,8]
    elif case=='nonloss': end['loss_occurrences']=[4,5,7]
    elif case=='too_many': end['loss_occurrences']=[3,4,5,6]
    elif case=='heal_dup': end['heals'][1]=deepcopy(end['heals'][0])
    elif case=='bad_skill': awake['skill_id']=10510908
    elif case=='turn': s['event_turns'][-2]['turn']=2;s['event_turns'][-1]['turn']=2
    elif case=='no_start': c['events'].pop(0);s['event_turns'].pop(1)
    else: c['events'][-1]=dict(end,occurrence=8)
    with pytest.raises(ValueError): result(s)


def test_repeat_and_pending():
    a=fixture();b=fixture(delta=9);c=fixture(points=1)
    r=report(run(a,mode='klukai'),run(b,2,mode='klukai'),run(c,3,mode='klukai'))
    assert [g['run_ids'] for g in r['path_cohorts']]==[[1,2],[3]]
    assert r['path_cohorts'][0]['applied_damage']['exact_mean']=='1609/2' # 400 Klukai + 400 Mechty
    a['mechty_cycle_observations'][0]['events'][1]['loss_occurrences'].pop()
    r=report(run(a,mode='klukai'));assert r['pending_run_ids']==[1] and not r['path_cohorts']


def test_missing_heal_and_missing_end():
    s=fixture();s['mechty_cycle_observations'][0]['events'][1]['heals'].pop()
    assert 'mechty_leap_observation_incomplete' in result(s)['coverage_flags']
    s=fixture();s['mechty_cycle_observations'][0]['events']=s['mechty_cycle_observations'][0]['events'][:1];s['event_turns']=s['event_turns'][:-2]
    assert 'pending_followup' in result(s)['coverage_flags']


def test_leap_damage_not_acid_trigger():
    from test_combat_klukai_key_cycle import obs
    s=fixture();s['state']['events']=[obs(9,'resource',trigger='ally_acid_damage',source_id=6,observed_gain=1,counter_after=1,cooldown_after=3,enemy_count=None)]
    s['event_turns'].append(dict(occurrence=9,turn=1))
    with pytest.raises(ValueError): result(s)


def test_observed_stack_discrepancy_is_not_overwritten():
    s=fixture();end=s['mechty_cycle_observations'][0]['events'][1]
    end['observed_sweet_sleep_stacks']=2;end['loss_occurrences'].pop()
    s['state']['chain']['events'].pop();s['event_turns']=[v for v in s['event_turns'] if v['occurrence']!=6]
    r=result(s);d=r['support_observations']['mechty_cycle']['events'][2]['detail']
    assert d['nominal_attack_count']==2 and d['stack_difference_from_last_grant']==-1 and not d['incomplete']
    end['observed_sweet_sleep_stacks']=4
    with pytest.raises(ValueError): result(s)


def test_second_turn_and_heal_continuity():
    s=fixture(0,1);c=s['mechty_cycle_observations'][0];c['events'].pop()
    s['event_turns'].pop()
    c['events'] += [event(8,'points_observed',before=0,after=2),
        event(9,'leap_turn_start',points_before=2,points_after=0,debuffs_before=3,debuffs_after=1,recipients=[1,2]),
        event(13,'leap_action_end',action_occurrence=10,observed_sweet_sleep_stacks=2,loss_occurrences=[11,12],effective_attack=1000,
              heals=[heal(1,600,700,sb=2,sa=3),heal(2,1000,1000,sb=10,sa=10)])]
    s['state']['chain']['events'] += [event(i,'external_loss',target_id=93,**loss(700-(i-10)*100,600-(i-10)*100)) for i in (10,11,12)]
    s['ally_attacks'].append(dict(unit_id=2,skill_id=10510101,loss_occurrences=[10],hit_list_complete=True,trigger_occurrence=None))
    s['mechty_observations'][0]['attacks'].append(snapshot(10,[93],False,points=dict(before=0,after=0)))
    s['event_turns'] += [dict(occurrence=n,turn=1 if n==8 else 2) for n in range(8,14)]
    r=result(s);c=r['support_observations']['mechty_cycle']
    assert c['final'][2]['leap']['last_granted_excitement_stacks']==2 and not c['leap_incomplete']
    assert c['heal_totals_by_recipient'][1]['exact_observed_hp']=='200' and len(r['non_hit_damage'])==4
    s['mechty_cycle_observations'][0]['events'][-1]['heals'][0]['hp_before']=599
    with pytest.raises(ValueError): result(s)
