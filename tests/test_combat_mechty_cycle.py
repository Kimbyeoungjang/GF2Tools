"""Mechty support cycle on the common acid clock."""
from copy import deepcopy
import pytest
from test_combat_klukai_acid import event
from test_combat_klukai_chain import loss
from test_combat_klukai_team import scenario, state
from test_combat_klukai_allies import result
from test_combat_mechty_attacks import snapshot
from test_combat_observed_team import report, run


def heal(u, hp, after, cap=1000, sb=1, sa=7):
    return dict(recipient_id=u,max_hp=cap,hp_before=hp,hp_after=after,stability_cap=10,stability_before=sb,stability_after=sa)


def fixture(rank=6,key=True,delta=0):
    s=state();s['chain']['events'].append(event(4,'external_loss',target_id=93,**loss(1000,900-delta)))
    out=scenario(s);out['members'][1]=dict(unit_id=2,doll_id=1051,rank=rank)
    out['ally_attacks']=[dict(unit_id=2,skill_id=10510102,loss_occurrences=[4],hit_list_complete=True,trigger_occurrence=None)]
    out['mechty_observations']=[dict(unit_id=2,keys=[205104] if key else [],imprint=False,point_cap=6,attacks=[snapshot(4,[93],True,points=dict(before=4,after=4+(2 if rank>=5 else 1)))])]
    es=[event(2,'dream_cast',skill_id=10510401 if rank==0 else 10510402 if rank<5 else 10510403,points_before=6,points_after=4,recipients=[1,2],nearest_target_id=93),
        event(3,'night_cast',skill_id=(10510702 if rank>=3 else 10510701)+10*int(key),self_heal=heal(2,800,1000 if rank>=3 else 800),
              ally_heal=heal(1,400,550,cap=2000,sa=4) if rank>=3 else None,recipients=[1,2],debuffs_before=3,debuffs_after=0,tile_target_id=93 if key else None),
        event(5,'dream_expire')]
    out['mechty_cycle_observations']=[dict(unit_id=2,initial_points=6,initial_dreaming=False,events=es)]
    out['event_turns']=[dict(occurrence=n,turn=3 if n==5 else 1) for n in range(1,6)]
    return out


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('key',[True,False])
def test_cycle(rank,key):
    s=fixture(rank,key); saved=deepcopy(s);r=result(s);c=r['support_observations']['mechty_cycle'];d,h,a,x=c['events']
    assert s==saved and d['after']['dreaming'] and d['after']['patch_mode']==(rank>=1)
    assert d['detail']['movement_bonus']==2*int(rank>=5) and d['detail']['basic_crit_bonus_percent']==30*int(rank>=1)
    assert h['detail']['tile_turns']==2*int(key) and h['detail']['nominal_self_stacks']==(2 if rank>=3 else 1)
    assert h['detail']['conditional_damage_bonus_percent']==30 and not h['detail']['damage_bonus_application_confirmed']
    assert h['after']['extra_action_pending'] and a['detail']['extra_action_consumed'] and a['detail']['points_error']==0
    assert not x['after']['dreaming'] and x['after']['patch_mode'] and not c['incomplete']
    assert c['heals'][0]['exact_overflow_candidate']==('100' if rank>=3 else '0') and c['heals'][0]['stability_error']==0
    assert len(c['heals'])==(2 if rank>=3 else 1)
    if rank>=3: assert c['heals'][1]['exact_nominal_hp']=='150' and c['heals'][1]['exact_hp_error']=='0'
    assert r['by_unit'][2]['hits']['applied_damage']['exact_all_recorded']=='100'
    assert r['resource_by_unit'][2]['dedicated']['points']==(6 if rank>=5 else 5)
    assert r['observed_context']['checkpoints'][3]['mechty_cycle'][2]['extra_action_pending']


@pytest.mark.parametrize('case',['rank','key','target','duplicate','clock','state','points','heal_cap','heal_bool','recipients','early_expire','late_expire','extra_turn','orphan','continuity','shape'])
def test_invalid(case):
    s=fixture(); c=s['mechty_cycle_observations'][0]; d,h,x=c['events']
    if case=='rank': d['skill_id']=10510401
    elif case=='key': h['skill_id']=10510702
    elif case=='target': h['tile_target_id']=123
    elif case=='duplicate': h['occurrence']=2
    elif case=='clock': d['occurrence']=1
    elif case=='state': c['initial_dreaming']=True
    elif case=='points': s['mechty_observations'][0]['attacks'][0]['basic_points']['before']=3
    elif case=='heal_cap': h['self_heal']['hp_after']=1001
    elif case=='heal_bool': h['self_heal']['stability_before']=True
    elif case=='recipients': d['recipients']=[1,1]
    elif case=='early_expire': s['event_turns'][-1]['turn']=1
    elif case=='late_expire': s['event_turns'][-1]['turn']=5
    elif case=='extra_turn': s['event_turns'][3]['turn']=2
    elif case=='orphan': c['unit_id']=1
    elif case=='continuity': h['ally_heal']['recipient_id']=2
    else: h['unknown']=1
    with pytest.raises(ValueError): result(s)


def test_repeat_pending():
    a=fixture(); b=fixture(delta=5); c=fixture(key=False)
    r=report(run(a,mode='klukai'),run(b,2,mode='klukai'),run(c,3,mode='klukai'))
    assert [g['run_ids'] for g in r['path_cohorts']]==[[1,2],[3]]
    a['state']['chain']['events'].pop();a['ally_attacks']=[];a['mechty_observations'][0]['attacks']=[]
    a['mechty_cycle_observations'][0]['events'].pop();a['event_turns']=a['event_turns'][:3]
    r=report(run(a,mode='klukai'));assert r['pending_run_ids']==[1]


def test_fraction_and_discrepancy():
    s=fixture(); h=s['mechty_cycle_observations'][0]['events'][1];h['self_heal']['max_hp']=1001
    r=result(s)['support_observations']['heals']
    assert r[0]['exact_nominal_hp']=='3003/10' and r[0]['exact_overflow_candidate']=='993/10'
    assert r[1]['exact_nominal_hp']=='3003/20' and r[1]['exact_hp_error']=='-3/20'


def test_awake_night_and_resource_observation():
    s=fixture(3); c=s['mechty_cycle_observations'][0]; d,h,x=c['events']
    c['events']=[event(2,'points_observed',before=6,after=4),h]
    s['event_turns'].pop();s['ally_attacks'][0]['skill_id']=10510101
    a=s['mechty_observations'][0]['attacks'][0];a['dreaming']=False;a['basic_points']['after']=4
    r=result(s)['support_observations']['mechty_cycle']
    assert not r['events'][1]['detail']['extra_action_granted'] and r['events'][1]['detail']['nominal_self_stacks']==0
    assert r['final'][2]['points']==4 and r['heal_totals_by_recipient'][2]['exact_observed_hp']=='200'


def test_vitals_continuity_and_explicit_reset():
    s=fixture(); c=s['mechty_cycle_observations'][0]; h=c['events'][1]
    # Observed external damage between two self heals is explicit, not inferred.
    h2=deepcopy(h);h2.update(occurrence=7,self_heal=heal(2,900,1000,sb=6,sa=10),ally_heal=heal(1,550,700,cap=2000,sb=4,sa=7))
    c['events'].append(event(6,'vitals_observed',recipient_id=2,max_hp=1000,hp=900,stability_cap=10,stability=6))
    c['events'].append(h2);s['event_turns'] += [dict(occurrence=n,turn=3) for n in (6,7)]
    r=result(s)['support_observations']['mechty_cycle']
    assert r['heal_totals_by_recipient'][2]['exact_observed_hp']=='300'
    c['events'].pop(-2);s['event_turns'].pop(-2)
    with pytest.raises(ValueError): result(s)
