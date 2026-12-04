"""Mechty state, keys and independent fixed-damage observations."""
from copy import deepcopy

import pytest

from test_combat_klukai_acid import event
from test_combat_klukai_chain import loss
from test_combat_klukai_team import scenario, state
from test_combat_klukai_allies import result
from test_combat_observed_team import report, run


def snapshot(n, targets, dreaming, points=None, bonus=None, fixed=()):
    return dict(anchor_occurrence=n,dreaming=dreaming,effective_attack=1000,
                targets=[dict(target_id=t,large=t==91,weakness=True,buff_count=3) for t in targets],
                basic_points=points,bonus_source=bonus,fixed_losses=list(fixed))


def fixture(rank=6,dreaming=True,key=True,delta=0):
    s=state()
    s['chain']['events'] += [event(2,'external_loss',target_id=91,**loss(700,600)),
                             event(3,'external_loss',target_id=92,**loss(900,800))]
    fixed=[]
    if rank>=4 and dreaming:
        fixed=[4,5]
        s['chain']['events'] += [event(4,'external_loss',target_id=91,**loss(600,100+delta,offered=500)),
                                 event(5,'external_loss',target_id=92,**loss(800,300,offered=500))]
    n=len(s['chain']['events'])+1
    s['chain']['events'].append(event(n,'external_loss',target_id=93,**loss(1000,900)))
    out=scenario(s)
    out['members'][1]=dict(unit_id=2,doll_id=1051,rank=rank)
    out['ally_attacks']=[dict(unit_id=2,skill_id=(10510502 if rank>=4 else 10510501)+10*int(key),loss_occurrences=[2,3],hit_list_complete=True,trigger_occurrence=None),
                         dict(unit_id=2,skill_id=10510102 if dreaming else 10510101,loss_occurrences=[n],hit_list_complete=True,trigger_occurrence=None)]
    out['mechty_observations']=[dict(unit_id=2,keys=[205103,205102,205105] if key else [205101],imprint=True,point_cap=6,
                                     attacks=[snapshot(3,[91,92],dreaming,fixed=fixed),snapshot(n,[93],dreaming,points=dict(before=5,after=5+int(dreaming)),bonus=3 if fixed else None)])]
    return out


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('dreaming',[True,False])
@pytest.mark.parametrize('key',[True,False])
def test_attack_states(rank,dreaming,key):
    s=fixture(rank,dreaming,key); saved=deepcopy(s)
    r=result(s)
    a,b=[x['mechty_candidate'] for x in r['support_observations']['ally_attacks']]
    assert s==saved
    assert a['nominal_stability']==(5 if rank>=4 else 3) and a['exact_nominal_attack_basis']=='1300'
    assert a['target_effects'][0]['large_target_debuff_id']==(340902 if key else None)
    assert a['target_effects'][1]['large_target_debuff_id'] is None
    assert b['nominal_stability']==(5 if dreaming else 3) and b['exact_nominal_attack_basis']=='800'
    assert b['basic_gain']['error']==0 and b['basic_gain']['nominal_gain']==int(dreaming)
    assert b['imprint_basic_damage_percent']==20 and b['next_basic_damage_percent']==100*int(rank>=4 and dreaming)
    assert b['target_effects'][0]['dispel_max']==(2 if key else 0)
    assert b['random_buff_candidate']==(not key)
    assert len(r['non_hit_damage'])==2*int(rank>=4 and dreaming)
    assert r['by_unit'][2]['hits']['applied_damage']['exact_all_recorded']=='300'
    assert r['by_unit'][2]['applied_damage_including_transitions']['exact_all_recorded']==str(300+1000*int(rank>=4 and dreaming))
    assert all(not t['direct_hit_confirmed'] and t['research_comparison']['exact_damage_basis_error']=='0' for t in r['non_hit_damage'])
    assert not r['full_squad_damage_confirmed']


@pytest.mark.parametrize('case',['variant','basic','rank','key','target','duplicate','turn','nonloss','bonus','points','fixed_state','orphan','bool','duplicate_key','overlap'])
def test_invalid(case):
    s=fixture(); cfg=s['mechty_observations'][0]; a,b=cfg['attacks']
    if case=='variant': s['ally_attacks'][0]['skill_id']=10510502
    elif case=='basic': s['ally_attacks'][1]['skill_id']=10510101
    elif case=='rank': s['members'][1]['rank']=3
    elif case=='key': cfg['keys']=[205104]
    elif case=='target': a['targets'][0]['target_id']=93
    elif case=='duplicate': a['fixed_losses']=[4,4]
    elif case=='turn': s['event_turns'][3]['turn']=2; s['event_turns'][4]['turn']=2; s['event_turns'][5]['turn']=2
    elif case=='nonloss': a['fixed_losses']=[4,7]
    elif case=='bonus': b['bonus_source']=2
    elif case=='points': b['basic_points']['after']=7
    elif case=='fixed_state': a['dreaming']=False
    elif case=='orphan': cfg['attacks'].append(snapshot(7,[93],True))
    elif case=='bool': a['dreaming']=1
    elif case=='duplicate_key': cfg['keys']=[205103,205103]
    else: a['fixed_losses']=[4,6]
    with pytest.raises(ValueError): result(s)


def test_repeat_and_missing():
    a=fixture(); b=fixture(delta=5); c=fixture(); c['mechty_observations'][0]['imprint']=False
    out=report(run(a,mode='klukai'),run(b,2,mode='klukai'),run(c,3,mode='klukai'))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2],[3]]
    assert out['path_cohorts'][0]['applied_damage']['exact_mean']=='3395/2'
    a['mechty_observations'][0]['attacks'][0]['fixed_losses'].pop()
    out=report(run(a,mode='klukai'))
    assert out['pending_run_ids']==[1] and not out['path_cohorts']


def test_fixed_not_acid_trigger():
    from test_combat_klukai_key_cycle import obs
    s=fixture(); s['state']['events']=[obs(7,'resource',trigger='ally_acid_damage',source_id=5,observed_gain=1,counter_after=1,cooldown_after=3,enemy_count=None)]
    s['event_turns'].append(dict(occurrence=7,turn=1))
    with pytest.raises(ValueError): result(s)
