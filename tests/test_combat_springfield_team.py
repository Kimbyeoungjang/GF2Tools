"""Springfield common report: isolated damage, support and cohort scope."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from gfl2tool.services.doll_combat.team_observed import replay_observed_team_ledger

ROOT = Path(__file__).resolve().parents[1]


def scenario(name='imprint_eagle'):
    data = json.loads((ROOT / f'examples/springfield_{name}_SYNTHETIC.json').read_text(encoding='utf-8'))
    return dict(rank=data['rank'],state=data['state'],members=[dict(unit_id=1,doll_id=1047,rank=data['rank']),dict(unit_id=2,doll_id=1025,rank=6)],damage_receipts=[])


def receipt(n,target,hp=100,shield=20,offered=150):
    return dict(occurrence=n,target_id=target,hp_lost=hp,shield_consumed=shield,damage_offered=offered,isolated_observed=True)


def run(*scenarios):
    return replay_observed_team_ledger(revision='1216453',observed_team=dict(runs=[dict(run_id=i,cohort_id=1,mode='springfield',scenario=s) for i,s in enumerate(scenarios,1)]))


def test_no_basis_as_damage():
    s=scenario()
    r=run(s)['runs'][0]
    assert [h['research_comparison']['exact_nominal_damage_basis'] for h in r['hits']]==['800','800','1900']
    assert all(h['exact_applied_damage'] is None and h['exact_expected_damage'] is None for h in r['hits'])
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] is None
    assert r['by_unit'][2]['applied_damage_including_transitions']['exact_all_recorded'] is None
    assert r['resource_by_unit'][2]['dedicated'] is None
    assert 'springfield_only_damage_path' in r['coverage_flags']


@pytest.mark.parametrize('missing',[0,1,2,3])
@pytest.mark.parametrize('offered',[None,150])
def test_actual_losses(missing,offered):
    s=scenario()
    s['damage_receipts']=[receipt(n,t,offered=offered) for n,t in [(4,91),(4,92),(14,91)][:3-missing]]
    saved=deepcopy(s)
    r=run(s)['runs'][0]
    assert s==saved
    metric=r['total']['applied_damage_including_transitions']
    assert metric['known_count']==3-missing
    assert metric['exact_known_subtotal']==(str(120*(3-missing)) if missing<3 else None)
    assert metric['exact_all_recorded']==('360' if not missing else None)
    assert all(not h['target_continuity_confirmed'] for h in r['hits'])
    assert not r['total']['expectation_comparison']['formula_accuracy_confirmed']


@pytest.mark.parametrize('bad',[dict(occurrence=3),dict(target_id=93),dict(hp_lost=-1),dict(shield_consumed=-1),dict(damage_offered=119),dict(isolated_observed=False),dict(occurrence=True)])
def test_bad_receipts(bad):
    s=scenario()
    s['damage_receipts']=[dict(receipt(4,91),**bad)]
    with pytest.raises(ValueError):
        run(s)


def test_duplicate_receipt():
    s=scenario()
    s['damage_receipts']=[receipt(4,91),receipt(4,91)]
    with pytest.raises(ValueError):
        run(s)


@pytest.mark.parametrize('bad',['rank','doll','unit','duplicate','missing'])
def test_roster(bad):
    s=scenario()
    if bad=='rank':
        s['members'][0]['rank']=5
    elif bad=='doll':
        s['members'][0]['doll_id']=1025
    elif bad=='unit':
        s['members'][1]['unit_id']=3
    elif bad=='duplicate':
        s['members'][1]['unit_id']=1
    else:
        s['members'].pop()
    with pytest.raises(ValueError):
        run(s)


def test_context_and_support():
    r=run(scenario())['runs'][0]
    c={x['occurrence']:x for x in r['observed_context']['checkpoints']}
    assert [h['pre_event_context_occurrence'] for h in r['hits']]==[3,3,13]
    assert c[3]['resources']['points']==0
    assert c[13]['resources']['points']==3
    assert c[13]['springfield_effects']['eagle']['wet_by_target']=={'91':3}
    assert c[14]['springfield_effects']['eagle']['wet_by_target']=={'91':0}
    assert len(r['support_observations']['heals'])==2


def test_external_overflow_not_attack():
    r=run(scenario('overflow_damage'))['runs'][0]
    support=r['support_observations']['springfield_damage_candidates']
    assert len(support)==1 and support[0]['recipient_doll_id']==1025
    assert support[0]['source_kind']=='external' and not support[0]['source_identity_verified']
    assert all(h['unit_id']==1 for h in r['hits'])
    assert not r['support_observations']['damage_credit_assigned']


def test_repeat_context():
    a=scenario()
    a['damage_receipts']=[receipt(n,t) for n,t in [(4,91),(4,92),(14,91)]]
    b=deepcopy(a)
    b['damage_receipts'][-1]['hp_lost']=110
    c=deepcopy(a)
    next(e for e in c['state']['events'] if e['event']=='eagle_hp_state')['hp_after']=1400
    result=run(a,b,c)
    assert [g['run_ids'] for g in result['path_cohorts']]==[[1,2],[3]]
    assert result['path_cohorts'][0]['applied_damage']['exact_mean']=='365'


def test_pending():
    s=scenario()
    s['state']['events']=s['state']['events'][:4]
    r=run(s)
    assert r['pending_run_ids']==[1] and not r['path_cohorts']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('mode',['counter','support'])
def test_talis_rank(rank,mode):
    from test_combat_springfield_cycle import scenario as cycle
    s=scenario()
    s['rank']=rank
    s['members'][0]['rank']=rank
    s['state']=cycle(rank)
    s['state']['events'][5]['receipt']['trigger']=mode
    s['damage_receipts']=[receipt(6,91,hp=300,shield=100,offered=600)]
    if rank<3 and mode=='support':
        with pytest.raises(ValueError):
            run(s)
        return
    r=run(s)['runs'][0]
    h=r['hits'][0]
    assert h['event']=='talis_'+mode and h['skill_id'] is None
    assert h['research_comparison']['exact_nominal_damage_basis']==('2400' if rank==6 else '1200')
    assert h['exact_applied_damage']=='400' and h['exact_expected_damage'] is None
    c={x['occurrence']:x for x in r['observed_context']['checkpoints']}
    assert c[h['pre_event_context_occurrence']]['springfield_effects']['allies']['1']['max_hp']=='6000'
    assert len(r['support_observations']['heals'])==4


@pytest.mark.parametrize('loss',[None,100,500,501])
@pytest.mark.parametrize('offered',[None,500,501])
def test_fixed_splash(loss,offered):
    from test_combat_springfield_talis import retarget
    s=scenario()
    s['state']['events']=s['state']['events'][:1]+[s['state']['events'][4]]
    d=retarget()
    del d['occurrence']
    s['state']['events'].append(dict(event='talis',occurrence=6,receipt=d))
    if loss is not None:
        s['damage_receipts']=[receipt(6,92,hp=loss,shield=0,offered=offered)]
    if loss is not None and (loss>500 or offered==501):
        with pytest.raises(ValueError):
            run(s)
        return
    r=run(s)['runs'][0]
    assert not r['hits'] and len(r['non_hit_damage'])==1
    assert r['non_hit_damage'][0]['exact_observed_offered']=='500'
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']==(None if loss is None else str(loss))
    assert r['non_hit_damage'][0]['direct_hit_confirmed'] is False


def test_direct_support_candidate_link():
    from test_combat_springfield_direct import scenario as direct
    from test_combat_springfield_cycle import scenario as cycle
    from test_combat_springfield_extensions import damage, renumber
    s=scenario()
    s['state']=direct(6,mode='info')
    c=cycle(6)
    detail=dict(c['events'][6]['receipt'],hp_before=2500,hp_after=2650,max_hp=3000,record_after=150)
    s['state']['events'][:0]=[dict(event='overflow_grant',recipient_id=1,instance_id=9,isolated_observed=True),dict(event='overflow',recipient_id=1,instance_id=9,receipt=detail)]
    s['state']['events'].insert(4,damage(recipient=1,mode='direct',hit=4))
    s['state']=renumber(s['state'])
    r=run(s)['runs'][0]
    h=r['hits'][0]
    assert h['springfield_support_candidate']['source_identity_verified']
    assert h['springfield_support_candidate']['models']['display_whole_steps']['exact_damage_candidate']=='1100'
    assert h['exact_applied_damage'] is None and h['exact_expected_damage'] is None
    assert r['support_observations']['heal_totals_by_recipient'][1]['exact_recorded_hp_recovered']=='150'


def test_heal_totals_and_coverage():
    r=run(scenario())['runs'][0]
    assert not r['full_squad_damage_confirmed']
    assert r['damage_coverage_by_unit']=={1:'springfield_recorded_path_only',2:'not_tracked'}
    assert r['support_observations']['heal_totals_by_recipient']=={
        1:dict(record_count=1,exact_recorded_hp_recovered='500',exact_recorded_overflow='700'),
        2:dict(record_count=1,exact_recorded_hp_recovered='500',exact_recorded_overflow='700')}
