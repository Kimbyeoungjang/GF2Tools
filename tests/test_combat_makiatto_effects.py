"""Observed Makiatto pre-hit effects, stack transitions and alternate command."""
from copy import deepcopy
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.sentinel_makiatto import AMBUSH_EFFECT_FIELD, AMBUSH_REPLACEMENT_FIELD, ambush_effects
from gfl2tool.services.doll_combat.support_alva import ALLY_ICE_FIELD
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_combat_alva_makiatto import ambush_case
from test_combat_enemy_state import loss
from test_team_survival import e


def effects(stacks=0, critical=None, after=None, previous=None, key=False, boss=False):
    return dict(confirmed_pre_effect_inputs=True, damage_stacks=stacks, critical_observed=critical,
                stacks_after=after, previous_stack_hit=previous, key_crit_buff_id=103409086 if key else None,
                boss_mark_buff_id=103409084 if boss else None)


def setup(rank=6, provider=6, ally=True, key=False):
    args = ambush_case(provider, rank, ally)
    if key:
        for event in args['events']:
            event['occurrence'] += 1
        args['events'][-1]['trigger_hit'] += 1
        args['events'].insert(0,e(1,'team_key_loadout',unit_id=2,key_ids=[921034]))
    return args


@pytest.mark.parametrize('stacks',range(5))
@pytest.mark.parametrize('provider',[0,3,6])
@pytest.mark.parametrize('critical',[False,True])
@pytest.mark.parametrize('key,boss',[(False,False),(True,False),(False,True),(True,True)])
def test_effect_arithmetic(stacks,provider,critical,key,boss,did=1034):
    args = setup(provider=provider,key=key or boss)
    h = args['events'][-2]
    h[AMBUSH_EFFECT_FIELD] = effects(stacks,critical,min(4,stacks+int(critical)),key=key,boss=boss)
    saved = deepcopy(args)
    row, = replay_damage_ledger(**args)['hits']
    atk = Fraction('1000.125')
    base = atk*Fraction(9,10)*atk/(atk+1000)
    added = Fraction(stacks*75+(150 if boss else 0),1000)
    alva = Fraction(20+(6 if provider==6 else 3),100)
    crit = Fraction(150+(30 if key else 0)+(6 if provider>=3 else 0),100)
    # Provider 3: 3 stacks at +1%p; provider 6: 3 at +2%p.
    if provider==3:
        crit -= Fraction(3,100)
    normal = ceil(base*(1+added+alva))
    critical_damage = ceil(base*(1+added+alva)*crit)
    compare = row['research_comparison']
    assert compare['model']['normal_hit']==normal
    assert compare['model']['critical_hit']==critical_damage
    assert compare['exact_observed_minus_confirmed_hit']==str(100-(critical_damage if critical else normal))
    assert row['makiatto_effect_proof']['observed_minus_nominal']==0
    assert row['expected_damage'] is None
    assert args==saved


@pytest.mark.parametrize('rank',range(7))
def test_key_only(rank,did=1034):
    args=setup(rank=rank,ally=False,key=True)
    args['events'][-2][AMBUSH_EFFECT_FIELD]=effects(key=True)
    row,=replay_team_sequence(**args)['observed_callback_attacks']
    assert row['makiatto_effect_proof']['crit_damage_bonus_permille']==300
    assert row['makiatto_effect_projection']['projected_context']['crit_damage_percent']==180
    assert row['research_comparison']['exact_observed_minus_confirmed_hit'] is None


def test_link_and_mismatch(did=1034):
    args=setup(ally=False)
    es=args['events']
    es[-2][AMBUSH_EFFECT_FIELD]=effects(0,True,2)
    hit=deepcopy(es[-2])
    hit.update(occurrence=8,enemy_action_id=2)
    hit[AMBUSH_EFFECT_FIELD]=effects(2,False,2,6)
    es.extend([hit,dict(loss(9,8,hp=100,shield=0),damage_offered=100)])
    rows=replay_team_sequence(**args)['observed_callback_attacks']
    assert rows[0]['makiatto_effect_proof']['observed_minus_nominal']==1
    assert rows[1]['makiatto_effect_proof']['observed_minus_nominal']==0
    hit[AMBUSH_EFFECT_FIELD]['damage_stacks']=1
    with pytest.raises(ValueError,match='직전'):
        replay_team_sequence(**args)


@pytest.mark.parametrize('bad',['rank','count','bool','after','no_key','wrong_key_buff','wrong_boss_buff','previous','confirm','no_context','overlap'])
def test_effect_rejection(bad,did=1034):
    args=setup(rank=5 if bad=='rank' else 6,ally=False,key=bad in ('wrong_key_buff','wrong_boss_buff'))
    h=args['events'][-2]
    spec=effects(1,True,2)
    h[AMBUSH_EFFECT_FIELD]=spec
    if bad=='count': spec['damage_stacks']=5
    elif bad=='bool': spec['critical_observed']=1
    elif bad=='after': spec['critical_observed']=None
    elif bad=='no_key': spec['key_crit_buff_id']=103409086
    elif bad=='wrong_key_buff': spec['key_crit_buff_id']=103409084
    elif bad=='wrong_boss_buff': spec['boss_mark_buff_id']=103409086
    elif bad=='previous': spec['previous_stack_hit']=1
    elif bad=='confirm': spec['confirmed_pre_effect_inputs']=False
    elif bad=='no_context': del h['damage_context']
    if bad=='overlap':
        with pytest.raises(ValueError,match='중복'):
            ambush_effects(spec,6,[],h,1,[],{103404033})
    else:
        with pytest.raises(ValueError):
            replay_team_sequence(**args)


def replacement_case(rank):
    args=setup(rank=rank,ally=False)
    hit=args['events'][-2]
    hit['skill_id']=103404014
    hit[AMBUSH_REPLACEMENT_FIELD]=dict(source_skill_id=103404013,callback_buff_id=103404015,observed=True)
    del hit['damage_context']
    return args


@pytest.mark.parametrize('rank',range(7))
def test_replacement_nominal_and_shared_count(rank,did=1034):
    args=replacement_case(rank)
    es=args['events']
    normal=deepcopy(ambush_case(6,rank,False)['events'][-2])
    normal.update(occurrence=8,enemy_action_id=2)
    es.extend([normal,dict(loss(9,8,hp=100,shield=0),damage_offered=100)])
    rows=replay_team_sequence(**args)['observed_callback_attacks']
    assert Fraction(rows[0]['nominal_attack_component'])==Fraction('1000.125')*Fraction(12,5)
    assert rows[0]['nominal_stability_damage']==4
    assert rows[0]['makiatto_replacement_reference']['shared_counter_buff_id']==103404011
    assert rows[0]['element'] is None and 'research_damage' not in rows[0]
    assert rows[1]['used_this_turn']==2
    ledger=replay_damage_ledger(**args)
    assert ledger['total']['all_recorded_expected'] is None
    assert ledger['hits'][0]['makiatto_replacement_reference']==rows[0]['makiatto_replacement_reference']
    normal['enemy_action_id']=1
    with pytest.raises(ValueError,match='중복'):
        replay_team_sequence(**args)


@pytest.mark.parametrize('bad',['source','callback','observed','context','effect','missing','ally'])
def test_replacement_reject(bad,did=1034):
    args=replacement_case(6)
    hit=args['events'][-2]
    spec=hit[AMBUSH_REPLACEMENT_FIELD]
    if bad=='source': spec['source_skill_id']=103404012
    elif bad=='callback': spec['callback_buff_id']=103404012
    elif bad=='observed': spec['observed']=1
    elif bad=='context': hit['damage_context']=ambush_case(6,6,False)['events'][-2]['damage_context']
    elif bad=='effect': hit[AMBUSH_EFFECT_FIELD]=effects()
    elif bad=='ally': hit[ALLY_ICE_FIELD]=ambush_case(6,6)['events'][-2][ALLY_ICE_FIELD]
    else: del hit[AMBUSH_REPLACEMENT_FIELD]
    with pytest.raises(ValueError):
        replay_team_sequence(**args)
