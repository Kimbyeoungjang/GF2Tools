"""Independent arithmetic and chronological replay for opt-in callback buffs."""
from copy import deepcopy
from fractions import Fraction as F

import pytest

from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from test_team_sequence import regular, event
from test_buff_damage import event as buff
from test_observed_summon_callbacks import replay, turn, LOTTA, area, callback, REV
from test_observed_damage_callbacks import CTX, independent
from test_summon_callback_components import CASES, observed, search_config
from test_callback_objective import scenario
from test_batch_search import round_plan
from test_combat_typed_callback_sequence import observed as typed, NAGANT

PROJECTION = dict(element='physical', attack_type='single', confirmed_no_overlap=True)


@pytest.mark.parametrize('did,rank,buff_id,skill,raw', CASES)
def test_all_reviewed_single_callbacks_with_attack_buff(did, rank, buff_id, skill, raw):
    ms = [dict(unit_id=1,doll_id=did,rank=rank), LOTTA]
    e = observed(4,trigger_hit=2,buff_id=buff_id,skill_id=skill,
                 damage_context=CTX,active_buff_context=PROJECTION)
    stream = [turn(),regular(2,u=2),buff(3,2,10410701,1,201103,1),e]
    original = deepcopy(stream)
    out = replay(stream, ms)
    receipt = out['observed_callback_attacks'][0]
    assert F(receipt['buff_projection']['effective_attack']) == F('1100.1375')
    assert F(receipt['modeled_damage']['expected_damage']) == independent('1100.1375',raw,CTX)[2]
    assert F(receipt['buff_projection']['pre_buff_damage']['expected_damage']) == independent('1000.125',raw,CTX)[2]
    assert receipt['buff_projection']['active_buff_ids_by_role'] == {'attacker':[201103],'target':[]}
    assert stream == original


@pytest.mark.parametrize('rank',range(7))
def test_peritya_buff_applies_at_callback_not_trigger(rank):
    ms=[dict(unit_id=1,doll_id=1021,rank=rank),LOTTA]
    ids=dict(buff_id=102108036,skill_id=102108031) if rank==6 else {}
    es=[turn(),area(2),buff(3,2,10410701,1,201103,1,remaining_confirmed_ticks=1),
        callback(4,trigger_hit=2,damage_context=CTX,active_buff_context=PROJECTION,**ids),
        event(5,'confirmed_duration_tick',recipient_id=1,buff_id=201103),area(6),
        callback(7,trigger_hit=6,damage_context=CTX,active_buff_context=PROJECTION,**ids)]
    out=replay(es,ms)
    assert [F(r['modeled_damage']['expected_damage']) for r in out['observed_callback_attacks']]==[
        independent('1100.1375',500,CTX)[2],independent('1000.125',500,CTX)[2]]
    assert not out['observed_callback_attacks'][1]['buff_projection']['applied_scalars']


def test_typed_callback_target_defense_and_element_projection():
    ms=[NAGANT,LOTTA,dict(unit_id=3,doll_id=1017,rank=0),dict(unit_id=4,doll_id=1043,rank=0)]
    es=[turn(),buff(2,2,10410701,1,201103,1),buff(3,3,10170701,1,202202,99),
        buff(4,4,10430501,0,10430501,99,observed_stacks=8),
        typed(5,active_buff_context=PROJECTION),typed(6,active_buff_context=PROJECTION|dict(element='fire'))]
    out=replay(es,ms)
    a,b=out['observed_callback_attacks']
    assert F(a['modeled_damage']['expected_damage'])==independent('1100.1375',800,CTX|dict(target_defense=650,damage_bonus_percent=50))[2]
    assert F(b['modeled_damage']['expected_damage'])==independent('1100.1375',800,CTX|dict(target_defense=650))[2]
    assert b['buff_projection']['excluded_scalars'][-1]['buff_id']==10430501
    assert a['ranking_included'] is False
    ledger=replay_damage_ledger(revision=REV,members=ms,model='assume_additive_confirmed_sequence',tololo_initial=[],events=es)
    assert ledger['total']['all_recorded_expected']==a['modeled_damage']['expected_damage']+b['modeled_damage']['expected_damage']


@pytest.mark.parametrize('change',[dict(confirmed_no_overlap=False),dict(confirmed_no_overlap=1),dict(element='unknown'),dict(attack_type='support'),dict(extra=0)])
def test_projection_input_guards(change):
    with pytest.raises(ValueError):
        replay([turn(),typed(active_buff_context=PROJECTION|change)],[NAGANT,LOTTA])


def test_unresolved_and_conflicting_active_buffs_rejected_only_for_relevant_unit():
    for recipient in (1,99):
        es=[turn(),buff(2,2,10410701,1,201103,recipient,observed_stacks=2),typed(3,active_buff_context=PROJECTION)]
        with pytest.raises(ValueError,match='미해석'):
            replay(es,[NAGANT,LOTTA])
    es=[turn(),buff(2,2,10410701,1,201103,8,observed_stacks=2),typed(3,active_buff_context=PROJECTION)]
    assert not replay(es,[NAGANT,LOTTA])['observed_callback_attacks'][0]['buff_projection']['applied_scalars']
    ms=[NAGANT,LOTTA,dict(unit_id=3,doll_id=1054,rank=1)]
    with pytest.raises(ValueError,match='충돌'):
        replay([turn(),buff(2,2,10410701,1,201103,1),buff(3,3,10540402,1,201202,1),typed(4,active_buff_context=PROJECTION)],ms)


def test_context_required_and_legacy_unaffected():
    row=typed(active_buff_context=PROJECTION)
    del row['damage_context']
    with pytest.raises(ValueError): replay([turn(),row],[NAGANT,LOTTA])
    es=[turn(),buff(2,2,10410701,1,201103,1),typed(3)]
    r=replay(es,[NAGANT,LOTTA])['observed_callback_attacks'][0]
    assert 'buff_projection' not in r and F(r['modeled_damage']['expected_damage'])==independent('1000.125',800,CTX)[2]


@pytest.mark.parametrize('multi',[False,True])
def test_search_uses_active_buff_in_both_paths(multi):
    args=search_config(True)
    args['events'].append(buff(4,1,10410701,1,201103,2))
    args['actions'][0]['events'][-1]['active_buff_context']=PROJECTION
    if multi:
        actions=args.pop('actions'); args.pop('action_count')
        args['rounds']=[round_plan(actions,2)]
        out=search_team_rounds(**args)
    else:
        out=search_team_orders(**args)
    assert out['ranked_orders']==2
    for row in out['branches']:
        if len(row['path'])==2:
            assert F(row['snapshot']['observed_attack_damage_summary']['modeled_expected_subtotal'])==independent('1100.1375',800,CTX)[2]


def test_static_panel_rebase_and_active_buff_do_not_double_count():
    args=scenario(direct_owner=False)
    s=args['scenario']
    s['events'].append(buff(s['events'][-1]['occurrence']+1,1,10410701,1,201103,2))
    s['rounds'][0]['actions'][0]['events'][-1]['active_buff_context']=PROJECTION
    out=compare_team_loadouts(**args)
    assert out['callback_comparison']['status']=='complete'
    row=out['paired_paths'][0]['scores'][1]
    assert F(row['confirmed_callback_expected_damage'])==independent('1650.1375',800,CTX|dict(crit_rate_percent=33,crit_damage_percent=175))[2]


# The typed callback coefficients are independently checked in each doll test;
# here exercise the shared projection path for every reviewed rank profile.
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.typed_callbacks import typed_callback_reference


@pytest.mark.parametrize('did,rank',[(d,r) for d,module in sorted(BY_DOLL.items())
    if getattr(module,'OBSERVED_TYPED_CALLBACKS',()) for r in range(7)])
def test_typed_callback_projection_all_ranks(did,rank):
    ref=typed_callback_reference(revision=REV,doll_id=did,rank=rank)
    ms=[dict(unit_id=1,doll_id=did,rank=rank),LOTTA]
    es=[turn(),buff(2,2,10410701,1,201103,1),typed(3,buff_id=ref['buff_id'],skill_id=ref['skill_id'],active_buff_context=PROJECTION)]
    r=replay(es,ms)['observed_callback_attacks'][0]
    assert F(r['modeled_damage']['expected_damage'])==independent('1100.1375',ref['raw_pow'],CTX)[2]
    assert r['ranking_included'] is False


def test_order_changes_callback_even_with_identical_direct_damage():
    from test_team_search import action, config, hit
    from test_team_resources import init
    from test_team_survival import m, start
    buff_action=action('buff',1,0,0,[{k:v for k,v in buff(1,1,10240401,0,310203,3).items() if k!='occurrence'}])
    buff_action['candidate']['skill_id']=10240401
    attack_action=action('attack',2,0,0,[hit(2,10220101,target=99),
        {k:v for k,v in observed(unit_id=3,target_id=99,damage_context=CTX,active_buff_context=PROJECTION).items()
        if k not in ('occurrence','trigger_hit')}|dict(trigger_hit_index=0)])
    attack_action['candidate']['skill_id']=10220101
    args=config([buff_action,attack_action]);args.update(members=[m(1,1024),m(2,1022),m(3,1008)],
        events=[init(1,1,[(10240401,0)]),init(2,2,[(10220101,0)]),start(3)])
    actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions,2)]
    out=search_team_rounds(**args,collect_callback_objective=True)
    assert out['ranked_orders']==2
    leaves=[r for r in out['branches'] if len(r['path'])==2]
    assert len({r['modeled_delta']['after'] for r in leaves})==1
    assert sorted(F(r['callback_objective']['callback_expected']) for r in leaves)==[
        independent('1000.125',800,CTX)[2],independent('1150.14375',800,CTX)[2]]
    assert out['callback_objective']['best_paths'][0][0]['action_id']=='buff'
