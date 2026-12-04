"""Shared acid ally receipts and positive source gates."""
from copy import deepcopy

import pytest

from test_combat_klukai_acid import event
from test_combat_klukai_chain import loss
from test_combat_klukai_key_cycle import obs
from test_combat_klukai_team import scenario, state
from test_combat_observed_team import report, run


def fixture(rank=6, ally_rank=0, delta=0):
    s = state(rank)
    s['chain']['keys'].append(205204)
    s['chain']['events'] += [event(2,'external_loss',target_id=91,**loss(700,650)),
                            event(3,'external_loss',target_id=92,**loss(900,800)),
                            event(4,'external_loss',target_id=93,**loss(1000,900-delta)),
                            event(5,'ally_zeal_gain',source_occurrence=4,zeal_after=4)]
    s['initial_counter'] = 1
    s['events'] = [obs(6,'resource',trigger='ally_support_attack',source_id=2,observed_gain=1,counter_after=2,cooldown_after=3,enemy_count=None),
                   obs(7,'resource',trigger='ally_acid_damage',source_id=4,observed_gain=1,counter_after=0,cooldown_after=1,enemy_count=None)]
    out = scenario(s,rank)
    out['members'][1] = dict(unit_id=2,doll_id=1021,rank=ally_rank)
    out['members'].append(dict(unit_id=3,doll_id=1051,rank=0))
    out['ally_attacks'] = [dict(unit_id=2,skill_id=102108031 if ally_rank==6 else 102108011,loss_occurrences=[2],hit_list_complete=True,trigger_occurrence=1),
                          dict(unit_id=3,skill_id=10510501,loss_occurrences=[3,4],hit_list_complete=True,trigger_occurrence=None)]
    return out


def result(s):
    return report(run(s,mode='klukai'))['runs'][0]


@pytest.mark.parametrize('rank',range(7))
def test_ally_receipts(rank):
    s = fixture(ally_rank=rank)
    saved = deepcopy(s)
    r = result(s)
    assert s==saved
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='650'
    assert [r['by_unit'][u]['hits']['applied_damage']['exact_all_recorded'] for u in (1,2,3)]==['400','50','200']
    assert not r['full_squad_damage_confirmed']
    assert not r['support_observations']['external_losses']
    assert [a['element'] for a in r['support_observations']['ally_attacks']]==['physical','acid']
    assert [e['trigger'] for e in r['support_observations']['ally_effect_links']]==['ally_zeal_gain','ally_support_attack','ally_acid_damage']
    assert r['resource_by_unit'][1]['dedicated']['cooldown']==1
    assert r['observed_context']['checkpoints'][-1]['klukai_effects']['passive']['zeal']==4


@pytest.mark.parametrize('case',['wrong_unit','wrong_rank','wrong_skill','wrong_element','wrong_trigger','duplicate_loss','target_repeat','future','nonanchor','cross_turn','no_key','no_source','zero_damage','duplicate_gain','rank_zero','missing_source','unreviewed_skill'])
def test_reject_source(case):
    s = fixture()
    a,b = s['ally_attacks']
    es = s['state']['chain']['events']
    rs = s['state']['events']
    if case=='wrong_unit':
        a['unit_id']=1
    elif case=='wrong_rank':
        a['skill_id']=102108031
    elif case=='wrong_skill':
        b['skill_id']=10210501
    elif case=='wrong_element':
        rs[1]['source_id']=2
    elif case=='wrong_trigger':
        a['trigger_occurrence']=2
    elif case=='duplicate_loss':
        b['loss_occurrences']=[2,4]
    elif case=='target_repeat':
        es[3].update(target_id=92,hp_before=800,hp_after=700)
    elif case=='future':
        rs[0]['source_id']=7
    elif case=='nonanchor':
        rs[1]['source_id']=3
    elif case=='cross_turn':
        s['event_turns'][-1]['turn']=2
        rs[-1]['turn']=2
    elif case=='no_key':
        s['state']['chain']['keys'].remove(205204)
    elif case=='no_source':
        s['ally_attacks'].pop()
    elif case=='zero_damage':
        es[3]['hp_after']=1000
    elif case=='duplicate_gain':
        es.append(event(8,'ally_zeal_gain',source_occurrence=4,zeal_after=5))
        s['event_turns'].append(dict(occurrence=8,turn=1))
    elif case=='rank_zero':
        s=fixture(rank=0)
    elif case=='missing_source':
        del s['ally_attacks']
    else:
        b['skill_id']=10510101
    with pytest.raises(ValueError):
        result(s)


def test_group_repeat():
    a,b = fixture(),fixture(delta=10)
    out = report(run(a,mode='klukai'),run(b,2,mode='klukai'))
    assert len(out['path_cohorts'])==1
    assert out['path_cohorts'][0]['applied_damage']['exact_mean']=='655'
    b['ally_attacks'][1]['hit_list_complete']=False
    out = report(run(a,mode='klukai'),run(b,2,mode='klukai'))
    assert out['pending_run_ids']==[2] and out['path_cohorts'][0]['run_ids']==[1]


def test_unknown_loss_stays_uncredited():
    s = fixture()
    s['state']['chain']['events'].append(event(8,'external_loss',target_id=91,**loss(650,600)))
    s['event_turns'].append(dict(occurrence=8,turn=1))
    r = result(s)
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='650'
    assert r['support_observations']['external_losses'][0]['exact_applied_damage']=='50'
    assert 'pending_followup' in r['coverage_flags']


@pytest.mark.parametrize('rank',range(7))
def test_peritya_acid_rank(rank):
    s = fixture(ally_rank=rank)
    s['ally_attacks'][1].update(unit_id=2,skill_id=10210401 if rank<3 else 10210402 if rank==3 else 10210403)
    assert result(s)['by_unit'][2]['hits']['applied_damage']['exact_all_recorded']=='250'
