from gf2_account_import.attachment_affixes import project_affixes, display_projection
from gf2_account_import.panel_equipment import affix_panel_value, key_stage_scenarios, observed_key_overlay
from gf2_account_import.panel_references import read_static_csv, packed_food_candidate, food_stage_values
from test_screen_evidence import support
from test_support_screen_reference import row


def test_exact_fire_observation(support):
    result = support.special_screen_reference(row(support, 2, 2211503))
    assert result['basis'] == 'screen_observation'
    assert result['lines'][:2] == ['공격·방어·체력 보너스 각각 +2.7%', '전속성 증폭 +160']
    assert '약점 공격 시 주는 피해 +8%.' in result['lines']
    assert '연소, 빙결' in result['lines'][-2]
    for m, level in ((2211403, 2), (2211603, 2), (2211503, 1), (2211503, 3)):
        assert support.special_screen_reference(row(support, level, m)) is None
    assert support.special_screen_reference(dict(row(support, 2, 2211503), amplification_skill_id='999')) is None
    assert support.special_screen_reference(dict(kind='special',model_id=2211503,amplification_reference_status='field_absent')) is None


def test_exact_key_endpoints():
    r = dict(key_id='901044', key_type='2', evolution_observation_status='structure_candidate', evolution_option_count_candidate='3', evolution_stat_code_1='29', evolution_stage_candidate_1='10', evolution_stat_code_2='10', evolution_stage_candidate_2='10', evolution_stat_code_3='9', evolution_stage_candidate_3='10')
    for m in ('901044','901070'):
        r['key_id'] = m
        s = key_stage_scenarios(r, linear=True)
        assert s['max_stage_overlay_candidate'] == {29:50,10:50,9:50}
        assert observed_key_overlay(r,s)
        r['evolution_stage_candidate_3'] = '9'
        assert not observed_key_overlay(r,key_stage_scenarios(r,linear=True))
        r['evolution_stage_candidate_3'] = '10'


def test_controlled_calibration_matches_screen():
    # Model and option values only: no instance/account identifiers.
    options, status = project_affixes(20117453, 0x01171d220a2d092d)
    assert status == 'catalog_consistent'
    values = {}
    for opt, calibration in zip(options,(1100,600,900,1000)):
        unit, _, _, value = display_projection(opt['value_type_code'],opt['roll_units'],calibration)
        values[opt['stat_code']] = str(affix_panel_value(value,unit,round_each=True))
    assert values == {9:'19/2',10:'36/5',29:'13/2',1:'46'}


def test_food_first_stage_matches_screen():
    food = read_static_csv()[1]
    before = packed_food_candidate(food,None)
    after = packed_food_candidate(food,20)
    assert before['status'] == 'field_absent'
    assert after['attack_stage'] == 1 and after['attack_xp'] == 20
    assert food_stage_values(food,(1,0,0)) == (5,0,0)
