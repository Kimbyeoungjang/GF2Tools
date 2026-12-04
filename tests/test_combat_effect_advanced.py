from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.combat_effect_rules import REVISION, compare_effect_scenarios, required_effect_state_fields
from gfl2tool.services.combat_effect_sequence import compare_effect_sequence
from test_combat_scenarios import group, panel
from test_combat_effect_rules import context, state
from test_combat_effect_extended import resolve, amount


@pytest.mark.parametrize('stage',range(1,7))
def test_distance_and_support(stage):
    for tiles in range(12):
        r=resolve(5100020+stage,moved_tiles=tiles)
        assert amount(r,'defense_ignore')==(4+stage)*min(tiles,5)
        for covered in (True,False):
            r=resolve(5110530+stage,moved_tiles=tiles,target_cover_protected=covered)
            step=(3,3,3,2,2,1)[stage-1]
            assert amount(r)==Decimal((50,75,100,100,100,100)[stage-1])*min(2,tiles//step)/10
            assert amount(r,'crit_mult')==(10,10,10,10,15,20)[stage-1]*(not covered)
    for ready in range(5):
        for support in (True,False):
            r=resolve(5110440+stage,support_ready_stacks=ready,support_attack=support)
            assert amount(r)==(10,10,15,20,20,20)[stage-1]
            assert amount(r,'outround_dam')==(10,15,15,15,20,20)[stage-1]*(support and ready>0)


@pytest.mark.parametrize('stage',range(1,7))
def test_ready_buffs_and_channels(stage):
    n=8+2*stage
    for flag in (True,False):
        r=resolve(5105530+stage,element='water',ultimate_hit=flag,virtue_water_active=flag)
        assert amount(r)==(10+5*stage+10)*flag
        r=resolve(5105130+stage,element='acid',post_normal_acid_active=flag)
        assert amount(r)==10+(11+4*stage)*flag
        r=resolve(5106930+stage,element='fire',fire_special_buff_active=flag,morale_buff_active=flag)
        assert amount(r)==5+(15+5*stage)*flag
        assert amount(r,'attack_buff')==15*flag
        r=resolve(5107430+stage,active_attack=flag,missed_active_attack_buff=flag)
        assert amount(r)==(16+4*stage)*flag and amount(r,'attack_buff')==n*flag
        r=resolve(5105630+stage,element='electric',target_buff_351700=flag,target_stability_broken=flag)
        assert amount(r)==(n+12+3*stage)*flag
        r=resolve(5110310+stage,active_skill=flag,remolding_spotlight_ready=flag)
        assert amount(r)==n*flag
        r=resolve(5103930+stage,element='ice',ultimate_shield_ready=flag)
        assert amount(r)==n and amount(r,'shield_effect_rate')==n*(1+flag)
        r=resolve(5104730+stage,element='water',morale_buff_active=flag)
        assert amount(r)==5 and amount(r,'max_hp_bonus')==10+5*stage and amount(r,'attack_buff')==15*flag
        r=resolve(5110150+stage,active_heal=flag,active_heal_ready=flag)
        assert amount(r)==0 and amount(r,'release_heal')==n*flag
        for stacks in range(12):
            r=resolve(5105430+stage,active_attack=flag,element='physical',ally_buff_grant_stacks=stacks)
            assert amount(r,'defense_ignore')==(10+4*min(stacks,4+stage))*flag
        for stacks in range(4):
            r=resolve(5104030+stage,active_attack=flag,support_crit_stacks=stacks)
            assert amount(r,'crit_rate')==10*stacks*flag
            assert amount(r)==0  # City Guardian's damage is not the Doll's own damage.


def test_attack_and_crit_channels_replay():
    hit=group(target_defense=0,before_context=context(5107431,active_attack=True,missed_active_attack_buff=True),after_context=context(5104031,active_attack=True,support_crit_stacks=3))
    result=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(100,50),after=panel(100,50),hits=[hit])
    assert result['groups'][0]['before']['normal_hit']==132
    assert result['groups'][0]['before']['critical_hit']==198
    assert result['groups'][0]['after']['expected_damage']==140
    assert result['effect_trace'][0]['before']['assumed_attack_buff_percent']==10
    assert result['effect_trace'][0]['after']['assumed_crit_rate_bonus_pp']==30
    assert amount(resolve(s=1006,defensive_support_active=True),'aoe_behit_damage')==-20
    assert amount(resolve(s=1006,defensive_support_active=False),'aoe_behit_damage')==0
    assert 'support_ready_stacks' in required_effect_state_fields(5110441,0)
    with pytest.raises(ValueError):resolve(5110441,support_attack=True)


def replay_data():
    eq={'before':dict(weapon_skill_id=5110441,set_skill_id=1006,initial_counters=dict(support_ready_stacks=0),initial_timers=dict(defensive_support_active=0)),
        'after':dict(weapon_skill_id=5104031,set_skill_id=0,initial_counters=dict(support_crit_stacks=0))}
    hit=group(target_defense=0,before_state=state(support_attack=True),after_state=state(active_attack=True),before_events=[],after_events=[])
    hits=[deepcopy(hit) for _ in range(4)]
    hits[0]['before_events']=['support_ready_stack_gained']*4+['defensive_support_buff_applied']
    hits[1]['before_events']=['support_ready_stack_consumed','defensive_support_buff_tick']
    hits[2]['before_events']=['support_ready_stack_consumed','defensive_support_buff_tick']
    hits[3]['before_events']=['support_ready_stack_gained','support_ready_stack_reset']
    hits[0]['after_events']=['support_crit_stack_gained']*4
    hits[1]['after_events']=['support_crit_stack_reset']
    return dict(revision=REVISION,stacking_model='assume_additive',before=panel(100,0),after=panel(100,0),equipment=eq,hits=hits)


def test_replay_rank_cap_consumption_reset_and_timer():
    data=replay_data();initial=deepcopy(data);r=compare_effect_sequence(**data)
    assert [x['before']['pre_hit']['support_ready_stacks'] for x in r['counter_trace']]==[2,1,0,0]
    assert [x['before']['timer_pre_hit']['defensive_support_active'] for x in r['counter_trace']]==[2,1,0,0]
    assert [x['before']['normal_hit'] for x in r['groups']]==[120,120,110,110]
    assert [x['after']['pre_hit']['support_crit_stacks'] for x in r['counter_trace']]==[3,0,0,0]
    assert data==initial


@pytest.mark.parametrize('bad',('overconsume','rank_cap','timer_dup','timer_range','unknown_timer'))
def test_replay_validation(bad):
    data=replay_data()
    if bad=='overconsume':data['hits'][0]['before_events']=['support_ready_stack_consumed']
    if bad=='rank_cap':data['equipment']['before']['initial_counters']['support_ready_stacks']=3
    if bad=='timer_dup':data['hits'][0]['before_state']['defensive_support_active']=False
    if bad=='timer_range':data['equipment']['before']['initial_timers']['defensive_support_active']=3
    if bad=='unknown_timer':data['equipment']['after']['initial_timers']={'morale_buff_active':1}
    with pytest.raises(ValueError):compare_effect_sequence(**data)


@pytest.mark.parametrize('stage',range(1,7))
def test_remaining_account_families(stage):
    n=8+2*stage
    for active in (True,False):
        r=resolve(5106430+stage,element='water',target_water_debuff=active,water_special_hit=active)
        assert amount(r)==2*n*active and amount(r,'field_summon_damage')==10
        r=resolve(5106130+stage,target_defense_debuff=active,heavy_mesh_active=active)
        assert amount(r)==10*active and amount(r,'own_summon_damage')==12+3*stage and amount(r,'own_summon_heal')==12+3*stage
        r=resolve(5107030+stage,element='physical',lonely_star_damage_active=active,lonely_star_penetration_active=active)
        assert amount(r)==(16+4*stage)*active and amount(r,'defense_ignore')==(6+4*stage)*active
        r=resolve(5107930+stage,element='water',defense_2171011_active=active,defense_2181011_active=False)
        assert amount(r)==15+5*stage and amount(r,'defense_ignore')==20*active
        r=resolve(5103730+stage,hp_permille=1000,target_hp_permille=999,fixed_damage_triggered=active)
        assert amount(r,'crit_mult')==20 and amount(r,'fixed_damage_atk')==n*active
        r=resolve(5110160+stage,target_movement_debuff=active,fixed_damage_triggered=active)
        assert amount(r)==(10,10,15,15,20,20)[stage-1]*active and amount(r,'fixed_damage_atk')==(10,15,15,20,20,20)[stage-1]*active
    r=resolve(5105820+stage)
    assert amount(r)==0 and amount(r,'own_summon_damage')==n


def test_explicit_fixed_proc_rounds_separately_and_not_critical():
    hit=group(target_defense=0,before_context=context(5103731,hp_permille=1000,target_hp_permille=999,fixed_damage_triggered=True),after_context=context(5110161,target_movement_debuff=False,fixed_damage_triggered=False))
    hit['before']['fixed_damage']='0.2'
    hit['before']['attack_buff_percent']=10
    result=compare_effect_scenarios(revision=REVISION,stacking_model='assume_additive',before=panel(101,100),after=panel(101,100),hits=[hit])
    # 111.1 attack -> ceil(11.11)=12; manual fixed 0.2 -> 1 separately.
    assert result['effect_trace'][0]['before']['assumed_fixed_damage']==12
    assert result['groups'][0]['before']['normal_hit']==125
    assert result['groups'][0]['before']['critical_hit']==202
    assert result['groups'][0]['after']['normal_hit']==101
    assert result['groups'][0]['after']['critical_hit']==152
    with pytest.raises(ValueError):
        resolve(5103731,hp_permille=1000,target_hp_permille=999)
