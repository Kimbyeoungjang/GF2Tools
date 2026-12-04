from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import json
import pytest

from gf2_account_import.reference_data import load_index
from gfl2tool.services.combat_reference_audit import audit_combat_reference
from gfl2tool.services.combat_scenarios import compare_combat_scenarios
from gfl2tool.services.combat_formula_research import research_damage_scenario
from gfl2tool.services.damage_observation_audit import compare_damage_observations
from gfl2tool.services import panel_expansion as e
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_panel_expansion import case  # noqa: F401
from test_damage_observations import hit


def panel(attack=100, rate=50, damage=150):
    return dict(attack=attack, crit_rate=rate, crit_damage=damage)


def effects(**changes):
    return dict(attack_buff_percent=0, crit_rate_bonus_pp=0, crit_damage_bonus_pp=0,
                damage_bonus_percent=0, fixed_damage=0) | changes


def group(**changes):
    return dict(target_defense=100, skill_multiplier=1, weakness_count=0,
                cover_multiplier=1, count=1, before=effects(), after=effects()) | changes


def test_rational_integer_boundary():
    # Decimal(1)/6 * 18 is 3.000...001 at precision 28, not the exact 3.
    result = research_damage_scenario(final_attack=1, target_defense=5, skill_multiplier=18,
                                      crit_damage_percent=200, crit_rate_percent=50)
    assert result['normal_hit'] == 3 and result['critical_hit'] == 6
    assert result['expected_damage'] == D('4.5')
    sample = hit(attack='1', defense='5', skill='18', observed='3')
    out = compare_damage_observations([sample])
    assert all(x['consistent'] for x in out['hypotheses'])


def test_observation_explicit_zero_scaling_not_missing():
    sample = hit(observed=0) | {'scaling_value': 0}
    assert all(x['consistent'] for x in compare_damage_observations([sample])['hypotheses'])
    with pytest.raises(ValueError):
        compare_damage_observations([sample | {'penetration_value':0}])


def test_multiple_hit_groups_exact_totals_no_mutation():
    rows = [group(count=2), group(count=3, target_defense=0, skill_multiplier='0.5',
                                  weakness_count=2, cover_multiplier='0.5')]
    original = deepcopy(rows)
    out = compare_combat_scenarios(panel(), panel(200), rows)
    # First group 50/75 vs ceil(400/3)=134 / 200; second 30/45 vs 60/90.
    assert out['expected_total'] == {'before':D('237.5'), 'after':D('559')}
    assert out['difference'] == D('321.5') and out['hit_count'] == 5
    assert rows == original and out['model_status']=='community_research_only'


def test_higher_panel_can_lose_when_effects_differ():
    out = compare_combat_scenarios(panel(100,100), panel(110,100),
            [group(target_defense=0, before=effects(damage_bonus_percent=30))])
    assert out['expected_total'] == {'before':195, 'after':165}
    assert out['difference'] == -30


def test_hp_scaling_and_resolved_penetration_override():
    out = compare_combat_scenarios(panel(600,0),panel(600,0),
        [group(target_defense=1000, before=effects(scaling_value=4000),
               after=effects(scaling_value=4000, penetration_value=4000))])
    assert out['expected_total'] == {'before':1500,'after':3200}


def test_explicit_resolved_buffs_crit_cap_and_fixed_damage():
    out=compare_combat_scenarios(panel(100,90),panel(100,90),
        [group(target_defense=0, after=effects(attack_buff_percent=20, crit_rate_bonus_pp=30,
                         crit_damage_bonus_pp=10, fixed_damage='0.2'))])
    assert out['groups'][0]['after']=={'normal_hit':121,'critical_hit':193,'expected_damage':193}


@pytest.mark.parametrize('row',[group(count=True),group(count=0),group(count=1001),
                               group(before={}),group(after=effects(foo=1)),group(weakness_count=3),
                               group(before=effects(attack_buff_percent=-100)),group(cover_multiplier='NaN'),
                               group(skill_multiplier='1e-1000000')])
def test_invalid_scenario_rejected(row):
    with pytest.raises(ValueError):
        compare_combat_scenarios(panel(),panel(),[row])


def test_panel_details_audited_and_atomic(case):
    engine,base,repo,*_=case
    final,scores,info=e.expand_panel_plan(repo,engine,base,base,{},['1'])
    details={}
    assert e.audit_expanded_plan(repo,engine,base,final,scores,info,panel_details=details)
    assert details['1']=={'before':panel(D('170.05'),D(30),D(150)),
                          'after':panel(D('405.8'),D(40),D(150))}
    untouched={}
    with pytest.raises(ValueError):
        e.audit_expanded_plan(repo,engine,base,final,{'1':(D(0),D(1))},info,panel_details=untouched)
    assert not untouched
    with pytest.raises(AssignmentCancelled):
        e.audit_expanded_plan(repo,engine,base,final,scores,info,panel_details=untouched,should_cancel=lambda:True)
    assert not untouched


def test_bundled_reference_audit():
    root=Path(__file__).resolve().parents[1]
    ref=load_index(root/'src/gfl2tool/reference_data/approved_reference/reference_data.json')
    out=audit_combat_reference(ref)
    assert out['battle_skill_ids']==12609
    assert out['groups']['weapon']['distinct_skill_ids']==793
    assert out['groups']['weapon']['with_korean_description']==0
    assert out['groups']['attachment_set']['distinct_skill_ids']==16
    assert out['groups']['attachment_set']['with_support_raw_arguments']==0
    assert out['remolding']['options']==288


def test_cli_no_account_db(tmp_path,capsys):
    from gfl2tool.cli import main
    path=tmp_path/'scenario.json'
    path.write_text(json.dumps(dict(before=panel(),after=panel(200),hits=[group()])))
    db=tmp_path/'account.db'
    main(['--db',str(db),'combat-scenario',str(path)])
    assert json.loads(capsys.readouterr().out)['model_status']=='community_research_only'
    assert not db.exists()


def test_exact_comparison_does_not_accept_decimal_approximation():
    sample = hit(attack='1', defense='2', observed='0.3333333333333333333333333333')
    out = compare_damage_observations([sample])
    assert out['status'] == 'no_matching_hypothesis'
    raw = next(x for x in out['hypotheses'] if x['rounding']=='unrounded')
    assert raw['measurements'][0]['predicted_exact']=='1/3'
    assert raw['measurements'][0]['error'] > 0
