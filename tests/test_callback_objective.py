"""The secondary objective is opt-in, rank/target bound, and independently exact."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.callback_panels import CALLBACK_MODE, callback_records
from gfl2tool.services.doll_combat.team_account import _bind_account_panels
from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_summon_callback_components import search_config
from test_observed_damage_callbacks import CTX, independent
from test_batch_search import round_plan
from test_summon_joint_equipment import fixture


def scenario(*, turns=1, direct_owner=True, mode=CALLBACK_MODE):
    args = search_config(True)
    actions = args.pop('actions')
    args.pop('action_count')
    owner_panel = actions[1]['events'][0]['hit']['panel']
    obs = actions[0]['events'][-1]
    obs['effective_attack'] = owner_panel['attack']
    obs['damage_context'] = CTX | dict(crit_rate_percent=owner_panel['crit_rate'], crit_damage_percent=owner_panel['crit_damage'])
    # Register only the callback owner; no conditional equipment effects here.
    args['events'] = [dict(e,occurrence=e['occurrence']+1) for e in args['events']]
    gear = dict(unit_id=2,weapon_skill_id=0,set_skill_id=0,rolled_option_ids=[])
    args['events'].insert(0,dict(gear,event='team_equipment_loadout',occurrence=1))
    if direct_owner:
        actions[1]['events'][0]['hit_observations'] = [dict(event='team_equipment_hit',state=dict(hp_permille=1000,out_of_turn=False,shielded=False,melee=False),derive_observed=True,confirmed_no_overlap=True)]
    else:
        actions = actions[:1]
    args['rounds'] = [round_plan(deepcopy(actions),len(actions)) for _ in range(turns)]
    variants = [dict(id='panel',loadouts=[gear],panels=[dict(unit_id=2,panel=dict(attack='1500.125',crit_rate=33,crit_damage=175),confirmed_no_overlap=True)])]
    return dict(scenario=args,variants=variants,callback_objective=mode)


@pytest.mark.parametrize('turns',[1,2])
@pytest.mark.parametrize('direct_owner',[True,False])
def test_secondary_rebases_exact_and_replays(turns,direct_owner):
    args = scenario(turns=turns,direct_owner=direct_owner)
    original = deepcopy(args)
    result = compare_team_loadouts(**args)
    assert args==original
    assert result['status']=='complete'
    secondary = result['callback_comparison']
    assert secondary['status']=='complete' and secondary['best_variants']==['panel']
    assert secondary['recomputed_callback_units']=={'panel':[2]}
    if not direct_owner:
        assert set(result['best_variants'])=={'baseline','panel'}
    for pair in result['paired_paths']:
        baseline,changed = pair['scores']
        assert changed['confirmed_callback_expected_damage']==independent('1500.125',800,CTX|dict(crit_rate_percent=33,crit_damage_percent=175))[2]*turns
        assert sum(changed['direct_plus_callback_unit_delta'].values())==changed['direct_plus_callback_delta_from_baseline']
        assert changed['expected_damage']+changed['confirmed_callback_expected_damage']==changed['direct_plus_callback_expected_damage']
        assert not baseline['observed_attack_snapshot']['context_recomputed']
        assert changed['observed_attack_snapshot']['context_recomputed']
    for row in secondary['variants']:
        out = replay_team_sequence(**{k:v for k,v in args['scenario'].items() if k not in ('events','rounds')},events=row['best_replay_events'])
        assert out['observed_attack_damage_summary']['direct_after_plus_all_observed_modeled']==row['best_expected_damage']


def test_legacy_fixed_observation_unchanged():
    args = scenario(mode=None)
    result = compare_team_loadouts(**args)
    assert 'callback_comparison' not in result
    for pair in result['paired_paths']:
        before,after = pair['scores']
        assert before['observed_attack_snapshot']['modeled_expected_subtotal']==after['observed_attack_snapshot']['modeled_expected_subtotal']
        assert not after['observed_attack_snapshot']['context_recomputed']


@pytest.mark.parametrize('bad',['mismatch_attack','mismatch_crit','missing_context','no_callbacks','mode','unknown_branch','zero_attack'])
def test_callback_guard(bad):
    args = scenario()
    obs = next(callback_records(args['scenario']))
    if bad=='mismatch_attack': obs['effective_attack']=111
    elif bad=='mismatch_crit': obs['damage_context']['crit_rate_percent']=1
    elif bad=='missing_context': obs.pop('damage_context')
    elif bad=='no_callbacks': args['scenario']['rounds'][0]['actions'][0]['events'].pop()
    elif bad=='mode': args['callback_objective']=True
    elif bad=='zero_attack': obs['effective_attack']=0
    else:
        args['scenario']['rounds'][0]['actions'][0]['candidate']['other_requirements_confirmed']=None
        out=compare_team_loadouts(**args)
        assert out['callback_comparison']['status']=='incomplete' and not out['callback_comparison']['best_variants']
        return
    with pytest.raises(ValueError): compare_team_loadouts(**args)


def test_account_callback_null_binding_and_conflicts():
    b,ids,account,_,_=fixture()
    row = dict(event='doll_callback_observed',unit_id=1,effective_attack=None,damage_context=CTX|dict(crit_rate_percent=None,crit_damage_percent=None))
    cov = _bind_account_panels(b,account['panel_session'],ids,ids,[],[row],confirmed_static_callback_panels=True)
    assert cov[0]['hit_templates']==0 and cov[0]['callback_templates']==1
    assert Decimal(row['effective_attack'])==Decimal(cov[0]['panel']['attack'])
    assert Decimal(row['damage_context']['crit_rate_percent'])==Decimal(cov[0]['panel']['crit_rate'])
    assert Decimal(row['damage_context']['crit_damage_percent'])==Decimal(cov[0]['panel']['crit_damage'])
    row['effective_attack']='1'
    with pytest.raises(ValueError,match='불일치'):
        _bind_account_panels(b,account['panel_session'],ids,ids,[],[row],confirmed_static_callback_panels=True)


def test_cli_callback_mode(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    args=scenario(direct_owner=False)
    path=tmp_path/'scenario.json'
    path.write_text(json.dumps(args))
    main(['combat-team-loadout-compare',str(path)])
    assert json.loads(capsys.readouterr().out)['callback_comparison']['best_variants']==['panel']
