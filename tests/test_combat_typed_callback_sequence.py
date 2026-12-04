"""Unresolved trigger types can be replayed but cannot enter the callback objective."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders
from test_observed_summon_callbacks import replay, turn, LOTTA
from test_observed_damage_callbacks import CTX, independent
from test_callback_objective import scenario
from test_summon_callback_components import search_config
from test_team_sequence import event, regular
from test_batch_search import round_plan

NAGANT = dict(unit_id=1, doll_id=1026, rank=5)


def observed(n=2, **kw):
    return event(n, 'typed_callback_observed', unit_id=1, target_id=99,
                 buff_id=102608024, skill_id=102608024, effective_attack='1000.125',
                 activation_observed=True, damage_context=CTX) | kw


def test_replay_without_allied_hit_and_no_rank_credit():
    es = [turn(), observed(), turn(3,2), observed(4)]
    saved = deepcopy(es)
    out = replay(es, [NAGANT, LOTTA])
    assert out['expected_total'] == dict(before=0, after=0)
    assert es == saved
    assert [(r['turn'], r['trigger_hit']) for r in out['observed_callback_attacks']] == [(1,None),(2,None)]
    assert all(r['typed_callback'] and not r['ranking_included'] for r in out['observed_callback_attacks'])
    assert Fraction(out['observed_attack_damage_summary']['modeled_expected_subtotal']) == 2 * independent('1000.125',800,CTX)[2]


@pytest.mark.parametrize('change',[dict(activation_observed=False),dict(activation_observed=1),dict(target_id=1),dict(target_id=2),dict(unit_id=2),dict(buff_id=102608014),dict(skill_id=102608034),dict(trigger_hit=1),dict(damage_context=None),dict(effective_attack='NaN')])
def test_invalid_typed_callback(change):
    with pytest.raises(ValueError):
        replay([turn(), observed(**change)], [NAGANT, LOTTA])


def test_missing_context_is_not_zero_and_dead_owner_rejected():
    row = observed()
    del row['damage_context']
    assert replay([turn(),row], [NAGANT, LOTTA])['observed_attack_damage_summary']['modeled_expected_subtotal'] is None
    es = [turn(),event(2,'ally_state_start',unit_id=1,max_hp=100,hp=100,shield=0),
          event(3,'ally_damage_observed',unit_id=1,hp_lost=100,shield_consumed=0),observed(4)]
    with pytest.raises(ValueError):
        replay(es, [NAGANT, LOTTA])
    with pytest.raises(ValueError):
        replay([observed(1)], [NAGANT, LOTTA])


def with_typed(args):
    # A third doll's observed attack has no inferred cause, not the existing
    # callback owner's support hit. Only observed type/rank/target is checked.
    args['members'].append(dict(NAGANT,unit_id=3))
    row = observed(unit_id=3)
    row.pop('occurrence')
    return row


@pytest.mark.parametrize('multi',[False,True])
def test_general_template_and_direct_rank_preserved(multi):
    def run(add):
        args = search_config(False)
        row = with_typed(args)
        if add:
            args['actions'][0]['events'].append(row)
        if multi:
            actions = args.pop('actions')
            args.pop('action_count')
            args['rounds'] = [round_plan(actions,2)]
            return search_team_rounds(**args,collect_callback_objective=add)
        return search_team_orders(**args)
    old,new=run(False),run(True)
    assert old['ranked_orders']==new['ranked_orders']==2
    assert (old['best_orders']==new['best_orders'] if multi else [g['best_orders'] for g in old['comparison_groups']]==[g['best_orders'] for g in new['comparison_groups']])
    if multi:
        assert new['callback_objective']['status']=='incomplete'
        assert not new['callback_objective']['best_paths']


def test_mixed_callback_comparison_fails_closed():
    args = scenario(direct_owner=False)
    row = with_typed(args['scenario'])
    args['scenario']['rounds'][0]['actions'][0]['events'].append(row)
    out = compare_team_loadouts(**args)
    assert out['status']=='complete'
    assert out['callback_comparison']['status']=='incomplete'
    assert not out['callback_comparison']['best_variants']


def test_cli_typed_callback(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    row = observed()
    args = {k:row[k] for k in ('buff_id','skill_id','effective_attack','activation_observed','damage_context')}
    args.update(revision='1216453',doll_id=1026,rank=5)
    path=tmp_path/'observation.json'
    path.write_text(json.dumps(args))
    main(['combat-doll-typed-callback-component',str(path)])
    result=json.loads(capsys.readouterr().out)
    assert result['raw_pow']==800 and result['ranking_included'] is False


def test_typed_callback_target_cannot_be_a_summon_instance():
    from test_observed_summon_callbacks import PAPA, spawn
    members = [NAGANT, dict(PAPA,unit_id=2)]
    # Both event orders must reject aliasing a summon and an external target.
    for stream in ([turn(),spawn(2,unit_id=2,summon_instance_id=99),observed(3)],
                   [turn(),observed(),spawn(3,unit_id=2,summon_instance_id=99)]):
        with pytest.raises(ValueError,match='충돌'):
            replay(stream,members)
    with pytest.raises(ValueError):
        replay([turn(),observed(target_id=[])],members)


def test_auxiliary_rank_change_rejects_previous_callback_variant():
    from gfl2tool.services.doll_combat.typed_callbacks import observed_typed_callback_component
    args = dict(revision='1216453',doll_id=1069,rank=3,buff_id=106908022,skill_id=106908012,
                effective_attack=1000,activation_observed=True)
    with pytest.raises(ValueError):
        observed_typed_callback_component(**args)
    result = observed_typed_callback_component(**(args | dict(buff_id=106908032,skill_id=106908032)))
    assert result['root_type']=='rank_auxiliary' and result['nominal_attack_component']==800
