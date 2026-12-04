"""Compare the same paths, never promote incomplete or missing receipts."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path

import pytest

from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_batch_search import tololo_config
from test_team_survival import ally


def example():
    return json.loads((Path(__file__).resolve().parents[1]/'examples/loadout_compare_SYNTHETIC.json').read_text())


def observations(args):
    for turn in args['scenario']['rounds']:
        for action in turn['actions']:
            for event in action['events']:
                for observation in event.get('hit_observations',[]):
                    if observation['event']=='team_equipment_hit':
                        yield observation


def test_paired_exact_and_replay():
    args=example()
    original=deepcopy(args)
    out=compare_team_loadouts(**args)
    assert args==original
    assert out['status']=='complete' and out['best_variants']==['weapon_rank_3']
    assert out['total_declared_nodes']==8 and out['common_covered_orders']==1
    scores=out['paired_paths'][0]['scores']
    assert [s['expected_damage'] for s in scores]==list(map(Decimal,['3054.8','3108.0','3161.6','2699.6']))
    assert [s['delta_from_baseline'] for s in scores]==list(map(Decimal,['0','53.2','106.8','-355.2']))
    for row,score in zip(out['variants'],scores,strict=True):
        replay=replay_team_sequence(**{k:v for k,v in args['scenario'].items() if k not in ('events','rounds')},events=row['best_replay_events'])
        assert replay['expected_total']['after']==score['expected_damage']
        assert sum(score['unit_delta_from_baseline'].values())==score['delta_from_baseline']


def test_missing_equipment_receipt_no_rank():
    args=example()
    for round_ in args['scenario']['rounds']:
        for action in round_['actions']:
            for event in action['events']:
                if 'hit_observations' in event:
                    event['hit_observations']=[o for o in event['hit_observations'] if o['event']!='team_equipment_hit']
    out=compare_team_loadouts(**args)
    assert out['status']=='incomplete' and out['best_variants']==[]
    assert out['common_covered_orders']==0
    assert all(r['failed_paths'][0]['status']=='invalid_branch' and '효과 확인 필요' in r['failed_paths'][0]['error'] for r in out['variants'])


def test_new_condition_not_guessed():
    args=example()
    args['variants'][0]['loadouts'][0]['weapon_skill_id']=5105931
    out=compare_team_loadouts(**args)
    assert out['status']=='incomplete' and out['best_variants']==[]
    assert out['variants'][0]['status']=='complete'
    assert out['variants'][1]['status']=='incomplete'
    assert out['variants'][1]['failed_paths']


def test_shared_condition_pool_projects_only_supplied_values():
    args=example()
    args['variants'][0]['loadouts'][0]['weapon_skill_id']=5105931
    for obs in observations(args):
        obs['state']['target_debuff_count']=3
    before=deepcopy(args)
    result=compare_team_loadouts(**args,shared_conditions=True)
    assert args==before and result['status']=='complete'
    assert result['paired_paths'][0]['scores'][1]['expected_damage']<result['paired_paths'][0]['scores'][0]['expected_damage']
    assert compare_team_loadouts(**args)['status']=='incomplete'


@pytest.mark.parametrize('field,value',[('unknown_field',0),('target_debuff_count',-1),('target_debuff_count',True)])
def test_invalid_pool_rejected(field,value):
    args=example()
    args['variants'][0]['loadouts'][0]['weapon_skill_id']=5105931
    for obs in observations(args):
        obs['state'][field]=value
    with pytest.raises(ValueError):
        compare_team_loadouts(**args,shared_conditions=True)


@pytest.mark.parametrize('kind',['duplicate_name','duplicate_gear','same_as_base','unknown_unit','invalid_id','extra_field','no_variants','too_many','bad_flag'])
def test_invalid_comparisons(kind):
    args=example()
    if kind=='duplicate_name': args['variants'][1]['id']=args['variants'][0]['id']
    if kind=='duplicate_gear': args['variants'][1]['loadouts']=deepcopy(args['variants'][0]['loadouts'])
    if kind=='same_as_base': args['variants'][0]['loadouts'][0]['weapon_skill_id']=5100011
    if kind=='unknown_unit': args['variants'][0]['loadouts'][0]['unit_id']=2
    if kind=='invalid_id': args['variants'][0]['loadouts'][0]['weapon_skill_id']=123
    if kind=='extra_field': args['variants'][0]['loadouts'][0]['attack']=123
    if kind=='no_variants': args['variants']=[]
    if kind=='too_many': args['variants']*=3
    if kind=='bad_flag': args['shared_conditions']=1
    with pytest.raises(ValueError): compare_team_loadouts(**args)


def test_known_blocked_path_prevents_overclaim():
    args=example()
    args['scenario']['rounds'][1]['actions'][0]['candidate']['spent_points']=6
    out=compare_team_loadouts(**args)
    assert out['status']=='incomplete' and out['best_variants']==[]
    assert all(v['status_counts'].get('blocked')==1 for v in out['variants'])


def test_dead_tololo_candidate_is_blocked_not_invalid():
    args=tololo_config(0,0)
    args['events'].append(ally(2,1,hp=0,shield=0))
    result=search_team_rounds(**args)
    assert result['ranked_orders']==0
    assert result['branches'][0]['status']=='blocked'


def test_known_blocked_alternative_can_be_pruned_for_all():
    args=example()
    actions=args['scenario']['rounds'][1]['actions']
    blocked=deepcopy(actions[0])
    blocked['id']='not_enough_points'
    blocked['candidate']['spent_points']=6
    actions.append(blocked)
    out=compare_team_loadouts(**args)
    assert out['status']=='complete' and out['declared_orders']==2
    assert out['common_covered_orders']==1 and out['best_variants']==['weapon_rank_3']


def test_unknown_alternative_prevents_ranking_even_with_valid_path():
    args=example()
    actions=args['scenario']['rounds'][1]['actions']
    unknown=deepcopy(actions[0])
    unknown['id']='unknown_condition'
    unknown['candidate']['other_requirements_confirmed']=None
    actions.append(unknown)
    out=compare_team_loadouts(**args)
    assert out['status']=='incomplete' and out['common_covered_orders']==1
    assert out['best_variants']==[] and out['paired_paths']


def test_equal_damage_distinct_equipment_preserves_ties():
    args=example()
    # An ice-only set gives no bonus on this physical attack, as does no set.
    args['variants']=[args['variants'][-1],dict(id='ice_set',loadouts=[dict(args['variants'][-1]['loadouts'][0],set_skill_id=1012)])]
    next(e for e in args['scenario']['events'] if e['event']=='team_equipment_loadout')['set_skill_id']=1011
    out=compare_team_loadouts(**args)
    assert out['status']=='complete'
    assert out['best_variants']==['baseline','no_set','ice_set']


def test_shared_pool_missing_required_value_is_not_inferred():
    args=example()
    args['variants'][0]['loadouts'][0]['weapon_skill_id']=5105931
    out=compare_team_loadouts(**args,shared_conditions=True)
    assert out['status']=='incomplete' and not out['best_variants']


def test_pool_does_not_mutate_unrelated_observations():
    args=example()
    args['variants'][0]['loadouts'][0]['weapon_skill_id']=5105931
    for obs in observations(args): obs['state']['target_debuff_count']=3
    result=compare_team_loadouts(**args,shared_conditions=True)
    for v in result['variants']:
        rows=[e for e in v['best_replay_events'] if e['event']=='team_equipment_hit']
        assert all(('target_debuff_count' in e['state'])==(v['id']=='weapon_rank_2') for e in rows)
        assert all(e['derive_observed'] is True for e in rows)


def test_multiple_actor_orders_and_per_actor_delta():
    scenario=json.loads((Path(__file__).resolve().parents[1]/'examples/team_search_SYNTHETIC.json').read_text())
    actions=scenario.pop('actions')
    count=scenario.pop('action_count')
    scenario['rounds']=[dict(actions=actions,action_count=count,before=[])]
    gear=dict(unit_id=2,weapon_skill_id=5100011,set_skill_id=0,rolled_option_ids=[])
    scenario['events'].insert(0,dict(gear,event='team_equipment_loadout',occurrence=1))
    for i,e in enumerate(scenario['events'],1): e['occurrence']=i
    actions[1]['events'][0]['hit_observations']=[dict(event='team_equipment_hit',confirmed_no_overlap=True,
        state=dict(hp_permille=1000,out_of_turn=False,shielded=False,melee=False))]
    out=compare_team_loadouts(scenario=scenario,variants=[dict(id='upgrade',loadouts=[dict(gear,weapon_skill_id=5100012)])])
    assert out['status']=='complete' and out['common_covered_orders']==2
    assert out['best_variants']==['upgrade']
    for pair in out['paired_paths']:
        a,b=pair['scores']
        assert b['unit_delta_from_baseline'][1]==0
        assert b['unit_delta_from_baseline'][2]==b['delta_from_baseline']>0
        assert a['unit_delta_from_baseline']=={1:0,2:0}
    assert out['variants'][1]['best_paths'][0][0]['action_id']=='buff'


def test_cli_round_trip(capsys):
    from gfl2tool.cli import main
    main(['combat-team-loadout-compare',str(Path(__file__).resolve().parents[1]/'examples/loadout_compare_SYNTHETIC.json')])
    out=json.loads(capsys.readouterr().out)
    assert out['best_variants']==['weapon_rank_3']
    assert out['variants'][2]['best_expected_damage']=='3161.6'
