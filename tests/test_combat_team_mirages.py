"""Mirage bridge: actual target observations, isolated owners and no scoring."""
from copy import deepcopy
from fractions import Fraction
import json

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_branches import _compare_team_branches
from test_combat_mirage_lifecycle import spawn, resonance, gain, remove
from test_combat_enemy_state import start, loss
from test_team_survival import m, e, REV, start as turn


def wrap(n, obs, owner=1, **kw):
    return e(n, 'mirage_observed', unit_id=owner, observation=obs, **kw)


def args(did, rank, events):
    return dict(revision=REV, model=SEQUENCE_MODEL, members=[m(1,did,rank)], tololo_initial=[], events=events)


def mityl(rank):
    return args(1077,rank,[turn(),start(target=20),wrap(3,spawn(1077,rank)),wrap(4,resonance()),
                dict(loss(5,4,20,hp=100,shield=20),damage_offered=120),wrap(6,gain(4,2,source=10)),turn(7,2),wrap(8,remove())])


def colphne(rank):
    attack=dict(event='collapse',target_id=20,skill_id=10840701 if rank<3 else 10840702,max_hp=1000,hp=300,
                eligible_count=1,marker_a=1,marker_b=0,attack='1000.125',activation_observed=True)
    return args(1084,rank,[turn(),start(target=20,hp=300,shield=0),wrap(3,attack),
                dict(loss(4,3,20,hp=300,shield=0),damage_offered=400),wrap(5,spawn(1084,rank),cause_occurrence=4)])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('did',[1077,1084])
def test_integrated(did,rank):
    a=mityl(rank) if did==1077 else colphne(rank)
    saved=deepcopy(a)
    s=replay_team_sequence(**a)
    state=s['team_mirage_states'][1]
    assert state['instances'][10]['active']==(did==1084)
    assert s['expected_total']['after']==0
    assert s['observed_attack_damage_summary']['direct_after_plus_all_observed_modeled'] is None
    ledger=replay_damage_ledger(**a)
    assert ledger['total']['all_recorded_expected'] is None
    assert 'unmodeled_mirage_damage' in ledger['coverage_flags']
    assert ledger['hits'][0]['enemy_hit_observation']['observed_hp_lost']==(100 if did==1077 else 300)
    if did==1077:
        assert state['cumulative_water_gain']==2 and state['current_turn_water_gain']==0
        assert ledger['hits'][0]['mirage_instance_id']==10
        assert ledger['hits'][0]['enemy_hit_observation']['summon_instance_id']==10
        assert Fraction(ledger['hits'][0]['mirage_detail']['exact_nominal_attack'])==Fraction('1000.125')*Fraction(3,5)
    else:
        assert s['trace'][-1]['cause_receipt_occurrence']==4
        assert Fraction(ledger['hits'][0]['mirage_detail']['exact_coefficient'])==(6000 if rank<3 else 7000)
    assert a==saved


@pytest.mark.parametrize('rank',range(3,7))
def test_collapse_spawn(rank,did=1084):
    a=colphne(rank)
    a['events'][4]['observation']=spawn(1084,rank,trigger='collapse_hit')
    assert replay_team_sequence(**a)['team_mirage_states'][1]['instances'][10]['trigger']=='collapse_hit'


@pytest.mark.parametrize('case',['missing_loss','missing_offered','wrong_source','stale_gain','duplicate_gain','wrong_target','wrong_damage','wrong_rank','owner_collision','future_target_collision','inactive','nested_occurrence','wrong_owner','dead_owner','duplicate_spawn'])
def test_mityl_rejections(case,did=1077):
    a=mityl(0)
    es=a['events']
    if case=='missing_loss': del es[4]
    elif case=='missing_offered': del es[4]['damage_offered']
    elif case=='wrong_source': es[5]['observation']['source_id']=1
    elif case=='stale_gain': es[5],es[6]=dict(es[6],occurrence=6),dict(es[5],occurrence=7)
    elif case=='duplicate_gain': es.insert(6,dict(es[5],occurrence=7)); es[7]['occurrence']=8; es[8]['occurrence']=9
    elif case=='wrong_target': es[5]['observation']['target_id']=21
    elif case=='wrong_damage': es[4]['damage_offered']=119
    elif case=='wrong_rank': es[2]['observation']['model_id']=10770502
    elif case=='owner_collision': a['members'].append(m(10,1039))
    elif case=='future_target_collision': es.append(start(9,target=10))
    elif case=='inactive': es[3]['observation']=remove(); es[4]=wrap(5,resonance())
    elif case=='nested_occurrence': es[2]['observation']['occurrence']=3
    elif case=='wrong_owner': es[2]['unit_id']=2
    elif case=='dead_owner':
        # An explicit zero HP state isn't a legal start; use a genuine damage event.
        from test_team_survival import ally
        es.insert(1,ally(2,1,hp=100))
        es.insert(2,e(3,'ally_damage_observed',unit_id=1,hp_lost=100,shield_consumed=0))
        for n,row in enumerate(es,1): row['occurrence']=n
    elif case=='duplicate_spawn': es.append(wrap(9,spawn(1077,0)))
    saved=deepcopy(a)
    with pytest.raises(ValueError): replay_team_sequence(**a)
    assert a==saved


@pytest.mark.parametrize('case',['wrong_hp','wrong_max','no_kill','wrong_receipt','wrong_target','duplicate_cause','wrong_owner','wrong_model'])
def test_colphne_rejections(case,did=1084):
    a=colphne(3)
    es=a['events']
    if case=='wrong_hp': es[2]['observation']['hp']=299
    elif case=='wrong_max': es[2]['observation']['max_hp']=999
    elif case=='no_kill': es[3].update(hp_lost=100,damage_offered=100)
    elif case=='wrong_receipt': es[4]['cause_occurrence']=3
    elif case=='wrong_target': es[4]['observation']['target_id']=21
    elif case=='duplicate_cause': es.append(wrap(6,spawn(1084,3,uid=11),cause_occurrence=4))
    elif case=='wrong_owner': es[4]['unit_id']=2
    elif case=='wrong_model': es[4]['observation']['model_id']=10840801
    with pytest.raises(ValueError): replay_team_sequence(**a)


@pytest.mark.parametrize('same_id',[False,True])
def test_two_owners(same_id):
    a=mityl(0)
    a['members'].append(m(2,1077,6))
    a['events'].append(wrap(9,spawn(1077,6,uid=10 if same_id else 11),owner=2))
    if same_id:
        with pytest.raises(ValueError): replay_team_sequence(**a)
    else:
        states=replay_team_sequence(**a)['team_mirage_states']
        assert states[1]['cumulative_water_gain']==2 and states[2]['cumulative_water_gain']==0
        assert not states[1]['instances'][10]['active'] and states[2]['instances'][11]['active']


@pytest.mark.parametrize('search,extra',[(search_team_orders,dict(actions=[],action_count=1)),
                                         (search_team_rounds,dict(rounds=[])),
                                         (_compare_team_branches,dict(branches=[],max_nodes=1))])
def test_rank_guard(search,extra):
    with pytest.raises(ValueError,match='순위 탐색 미지원'): search(**mityl(0),**extra)


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    path=tmp_path/'mirage.json'
    path.write_text(json.dumps(mityl(0)),encoding='utf-8')
    main(['combat-team-sequence',str(path)])
    assert json.loads(capsys.readouterr().out)['team_mirage_states']['1']['cumulative_water_gain']==2


@pytest.mark.parametrize('rank',range(3,7))
@pytest.mark.parametrize('alternate',[False,True])
def test_alternate_spawn_attack(rank,alternate,did=1084):
    a=colphne(rank)
    es=a['events']
    obs=spawn(1084,rank,trigger='collapse_hit')
    if alternate:
        obs.update(trigger='collapse_hit_summon',skill_id=108407122 if rank<5 else 108407132)
    es[4]['observation']=obs
    es.extend([start(6,target=21),wrap(7,dict(event='summon_basic',instance_id=10,target_id=21,skill_id=10840121,
                                              attack='1000.125',activation_observed=True)),
               dict(loss(8,7,21,hp=100,shield=20),damage_offered=120)])
    if not alternate:
        with pytest.raises(ValueError,match='일반 소환물'): replay_team_sequence(**a)
    else:
        state=replay_team_sequence(**a)
        row=state['team_mirage_states'][1]['instances'][10]
        assert row['source_opcode']==10 and row['model_table']=='BattleSummonedData'
        ledger=replay_damage_ledger(**a)
        assert ledger['total']['all_recorded_expected'] is None
        assert ledger['total']['categories']['observed_mirage_unmodeled']['count']==2
        assert Fraction(ledger['hits'][1]['mirage_detail']['exact_nominal_attack'])==Fraction('1000.125')*Fraction(4,5)
        assert ledger['hits'][1]['enemy_hit_observation']['summon_instance_id']==10


@pytest.mark.parametrize('rank',range(3))
def test_alternate_rank_gate(rank,did=1084):
    a=colphne(rank)
    a['events'][4]['observation'].update(trigger='collapse_hit_summon',skill_id=108407122)
    with pytest.raises(ValueError): replay_team_sequence(**a)


def test_mirage_kill_not_direct(did=1077):
    from gfl2tool.services.doll_combat.team_enemy import TeamEnemy
    enemy=TeamEnemy({1:m(1,1077)})
    enemy.apply(start(target=20,hp=100,shield=0),1,{})
    enemy.register_hit(3,1,20,1,'mirage_observed',summon_instance_id=10)
    enemy.apply(dict(loss(4,3,20,hp=100,shield=0),damage_offered=100),1,{})
    with pytest.raises(ValueError,match='처치'): enemy.linked_kill(4,1,1)
