from copy import deepcopy
from fractions import Fraction
import pytest

from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_profile
from gfl2tool.services.doll_combat.skill_graph import grade_upgrade_references, inspect_doll_skill_graph
from gfl2tool.services.doll_combat.skill_graph_catalog import GRADE_UPGRADE_IDS, GRAPH_NODES, SKILL_OPCODE2_OPERANDS
from gfl2tool.services.doll_combat.observed_followups import peritya_callback_component
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_team_sequence import event, turn, regular

REV = '1216453'
PAPA = dict(unit_id=1, doll_id=1040, rank=0)
LOTTA = dict(unit_id=2, doll_id=1041, rank=0)
SOURCE = dict(root_type='rank_auxiliary', root_id=10400831, source_type='skill', source_id=10400831,
              summon_command_index=0, summon_model_id=10401)


def replay(es, members=None):
    return replay_team_sequence(revision=REV, members=members or [PAPA, LOTTA],
                                model=SEQUENCE_MODEL, tololo_initial=[], events=es)


def spawn(n=2, **kw):
    return event(n, 'summon_spawn_observed', unit_id=1, summon_instance_id=10, **SOURCE) | kw


def attack(n=3, **kw):
    return event(n, 'summon_attack_observed', unit_id=1, summon_instance_id=10,
                 target_id=99, skill_id=10401101, attack_command_index=0, summon_attack='1000.125') | kw


def remove(n=4, **kw):
    return event(n, 'summon_remove_observed', unit_id=1, summon_instance_id=10) | kw


@pytest.mark.parametrize('did,rank', sorted(_rank_catalog()[0]))
def test_grade_upgrade_history(did, rank):
    refs = grade_upgrade_references(did, rank)
    assert [(x['introduced_rank'],x['reference_id']) for x in refs] == [(r,i) for r in range(rank+1) for i in GRADE_UPGRADE_IDS[did,r]]
    p = doll_combat_profile(revision=REV, doll_id=did, rank=rank)
    assert p['grade_upgrade_references'] == refs
    for ref in refs:
        assert not ref['runtime_activation_confirmed']
        assert ref['current_grade_row'] == (ref['introduced_rank']==rank)
        assert ('skill',ref['reference_id']) in GRAPH_NODES
    for i in GRADE_UPGRADE_IDS[did,rank]:
        graph = inspect_doll_skill_graph(revision=REV,doll_id=did,rank=rank,root_type='rank_upgrade',root_id=i,max_depth=0)
        assert {x['record_type'] for x in graph['nodes']} == set(next(x['record_types'] for x in refs if x['reference_id']==i))
        assert not graph['runtime_activation_confirmed']


def test_future_and_other_grade_reference_rejected():
    for d,r,typ,i in [(1021,0,'rank_upgrade',10210802),(1021,0,'rank_upgrade_history',10210801),(1022,6,'rank_upgrade_history',10210801),(1021,6,'rank_upgrade',10210801)]:
        with pytest.raises(ValueError):
            inspect_doll_skill_graph(revision=REV,doll_id=d,rank=r,root_type=typ,root_id=i)


def test_summon_lifecycle_and_historical_damage_isolation():
    es = [turn(), spawn(), attack(), spawn(4,summon_instance_id=11), attack(5,summon_instance_id=11,summon_attack='2000'),
          remove(6), turn(7,2), attack(8,summon_instance_id=11,summon_attack='500'), regular(9,u=2)]
    original = deepcopy(es)
    out = replay(es)
    assert out['observed_summon_states'][10]['active'] is False
    assert out['observed_summon_states'][10]['attack_count'] == 1
    assert out['observed_summon_states'][11]['active'] is True
    assert out['observed_summon_states'][11]['attack_count'] == 2
    assert [Fraction(r['nominal_attack_component']) for r in out['observed_summon_attacks']] == [Fraction('800.1'),1600,400]
    assert Fraction(out['summon_nominal_attack_total']) == Fraction('2800.1')
    assert out['expected_total'] == replay([turn(),turn(7,2),regular(9,u=2)])['expected_total']
    assert es == original
    assert replay([turn(),spawn(),attack()])['observed_summon_states'][10]['active']


@pytest.mark.parametrize('es', [
    [spawn(1)], [turn(),attack(2)], [turn(),spawn(),spawn(3)], [turn(),spawn(summon_instance_id=2)],
    [turn(),spawn(summon_model_id=10402)], [turn(),spawn(unit_id=2)], [turn(),spawn(),attack(unit_id=2)],
    [turn(),spawn(),attack(skill_id=10401102)], [turn(),spawn(),attack(attack_command_index=1)],
    [turn(),spawn(),attack(summon_attack='NaN')], [turn(),spawn(),attack(summon_attack=-1)],
    [turn(),spawn(),attack(target_id=10)], [turn(),spawn(),attack(target_id=2)],
    [turn(),spawn(),remove(3),attack(4)], [turn(),spawn(),remove(3),remove(4)],
    [turn(),spawn(),remove(3),spawn(4)], [turn(),spawn(),attack(),spawn(4,summon_instance_id=99)],
    [turn(),regular(2,u=2),spawn(3,summon_instance_id=9)],
    [turn(),spawn(),regular(3,u=2,target_id=10)],
])
def test_invalid_summon_observations(es):
    with pytest.raises(ValueError):
        replay(es)


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('attack_value',['0','1000.125','1234.56789'])
def test_peritya_callback_component_and_rank(rank,attack_value):
    buff, skill = (102108036,102108031) if rank==6 else (102108014,102108011)
    result = peritya_callback_component(revision=REV,rank=rank,buff_id=buff,skill_id=skill,effective_attack=attack_value)
    assert Fraction(result['nominal_attack_component'])==Fraction(attack_value)/2
    assert not result['runtime_activation_confirmed']
    assert result['stability_arguments']==[dict(command_index=3,raw_value=1)]
    assert result['opcode7_operands']==[dict(command_index=1,raw_value=1)]


def callback(n=3,**kw):
    return event(n,'peritya_callback_observed',unit_id=1,trigger_hit=2,target_id=9,buff_id=102108014,
                 skill_id=102108011,effective_attack='1000.125') | kw


def area(n=2, **kw):
    return regular(n,u=2,sid=10410501,element='ice',attack_type='area',**kw)


@pytest.mark.parametrize('rank',range(7))
def test_peritya_callback_timeline(rank):
    ms = [dict(unit_id=1,doll_id=1021,rank=rank),LOTTA]
    change = dict(buff_id=102108036,skill_id=102108031) if rank==6 else {}
    out = replay([turn(),area(),callback(**change)],ms)
    assert Fraction(out['callback_nominal_attack_total']) == Fraction('500.0625')
    assert out['expected_total'] == replay([turn(),area()],ms)['expected_total']
    assert len(out['hits'])==1


@pytest.mark.parametrize('es',[
    [turn(),callback(2,trigger_hit=1)], [turn(),regular(2,u=2),callback()],
    [turn(),area(),callback(target_id=8)], [turn(),area(),callback(skill_id=102108031)],
    [turn(),area(),callback(),callback(4)], [turn(),area(),turn(3,2),callback(4)],
    [turn(),area(),callback(effective_attack='inf')], [turn(),area(),callback(unit_id=2)],
])
def test_invalid_callbacks(es):
    with pytest.raises(ValueError):
        replay(es,[dict(unit_id=1,doll_id=1021,rank=0),LOTTA])


def test_papasha_and_peritya_combined_nominal_totals():
    ms = [PAPA,LOTTA,dict(unit_id=3,doll_id=1021,rank=0)]
    es = [turn(),spawn(),attack(),area(4),callback(5,unit_id=3,trigger_hit=4)]
    out = replay(es,ms)
    assert Fraction(out['summon_nominal_attack_total'])==Fraction('800.1')
    assert Fraction(out['callback_nominal_attack_total'])==Fraction('500.0625')
    assert out['expected_total']==replay([turn(),area(4)],ms)['expected_total']


@pytest.mark.parametrize('skill,operands', sorted(SKILL_OPCODE2_OPERANDS.items()))
def test_original_opcode2_operand_positions(skill,operands):
    assert all(GRAPH_NODES['skill',skill][2][j]==2 and type(v) is int and v>=0 for j,v in operands)


def test_observed_owner_death_does_not_infer_existing_summon_removal():
    initial=event(2,'ally_state_start',unit_id=1,max_hp=100,hp=100,shield=0)
    dead=event(4,'ally_damage_observed',unit_id=1,hp_lost=100,shield_consumed=0)
    es=[turn(),initial,spawn(3),dead,attack(5)]
    out=replay(es)
    assert out['observed_summon_states'][10]['active']
    with pytest.raises(ValueError):
        replay(es+[spawn(6,summon_instance_id=11)])
