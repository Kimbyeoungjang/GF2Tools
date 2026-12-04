"""Observed target HP and source-linked kill stack integration, not auto triggers."""
from copy import deepcopy
import pytest
from gfl2tool.services.combat_effect_rules import supported_effect_rules, required_effect_state_fields, resolve_combat_effects
from gfl2tool.services.doll_combat.team_enemy import TeamEnemy
from test_team_survival import e,m,start,run,hit,ally,REV
from test_team_equipment import gear,receipt,BASE
from test_team_equipment_state import initialize,transition
from test_team_phenomena import load as phenomenon_load,receipt as phenomenon_receipt,stage_ids
from gf2_account_import.doll_growth_catalog import core_models
from test_combat_enemy_state import start as enemy_start,loss,update


def enemy(n=2,hp=1000,maximum=1000,target=99):
    return enemy_start(n,target=target,hp=hp,max_hp=maximum,shield=0)


def gear_receipt(n,h,**state):
    r=receipt(n,h=h,**state)
    r['derive_observed']=True
    return r


HP_WEAPONS=[sid for sid,r in supported_effect_rules().items() if r['kind']=='weapon' and 'target_hp_permille' in required_effect_state_fields(sid,0)]


@pytest.mark.parametrize('sid',HP_WEAPONS)
@pytest.mark.parametrize('hp',[1000,901,900,501,500,499,301,300,1])
def test_every_target_hp_weapon_at_exact_boundaries(sid,hp):
    extra={k:False if lo is None else lo for k,(_,lo,hi) in required_effect_state_fields(sid,0).items() if k!='target_hp_permille'}
    es=[gear(w=sid),start(2),enemy(3,hp),hit(4,1),gear_receipt(5,4,**extra)]
    old=deepcopy(es)
    r=run(es,[m(1,1022)])['hits'][0]['equipment_receipt']
    assert r['state']['target_hp_permille']==hp
    expected=resolve_combat_effects(revision=REV,weapon_skill_id=sid,set_skill_id=0,state=BASE|extra|dict(target_hp_permille=hp,element='physical',damage_kind='single'))
    assert r['equipment_effects']==expected and old==es


@pytest.mark.parametrize('derive',[False,True])
def test_reject_contradictory_known_target_hp(derive):
    rec=receipt(5,h=4,target_hp_permille=500)
    if derive: rec['derive_observed']=True
    with pytest.raises(ValueError): run([gear(w=5100051),start(2),enemy(3),hit(4,1),rec],[m(1,1022)])


def test_pre_hit_snapshot_and_freshness():
    es=[gear(w=5103731),start(2),enemy(3),hit(4,1),loss(5,4,99,hp=600,shield=0),
        gear_receipt(6,4,fixed_damage_triggered=False),hit(7,1),gear_receipt(8,7,fixed_damage_triggered=False)]
    out=run(es,[m(1,1022)])
    assert [r['equipment_receipt']['state']['target_hp_permille'] for r in out['hits']]==[1000,400]
    assert [r['equipment_receipt']['applied_effects'].get('crit_damage_bonus_pp',0) for r in out['hits']]==[0,20]
    with pytest.raises(ValueError): run(es+[hit(9,1),gear_receipt(10,9,fixed_damage_triggered=False)],[m(1,1022)])
    # Fresh unchanged explicit observation after an unlinked attack is valid.
    es += [update(9,99,400,0),hit(10,1),gear_receipt(11,10,fixed_damage_triggered=False)]
    assert run(es,[m(1,1022)])['hits'][-1]['equipment_receipt']['state']['target_hp_permille']==400


def test_nonintegral_ratio_and_missing_prior_loss_not_guessed():
    es=[gear(w=5100051),start(2),enemy(3,1,3),hit(4,1)]
    with pytest.raises(ValueError): run(es+[gear_receipt(5,4)],[m(1,1022)])
    assert run(es+[receipt(5,h=4,target_hp_permille=333)],[m(1,1022)])['hits'][0]['equipment_receipt']['state']['target_hp_permille']==333
    with pytest.raises(ValueError): run([start(),enemy(),hit(3,1),hit(4,1),loss(5,4,99,hp=10,shield=0)],[m(1,1022)])


def test_other_target_does_not_invalidate_snapshot():
    ledger=TeamEnemy({})
    ledger.apply(enemy(),1,{})
    ledger.register_hit(3,1,98,1,'confirmed_hit')
    assert ledger.exact_hp_snapshot(99)=={'target_hp_permille':1000}


@pytest.mark.parametrize('hp',[499,500,501])
def test_phenomenon_hp_observation(hp):
    # Select any eligible core owner; use its actual rank-bound skill reference.
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    did=next(d for d,c in core_models().items() if 40000050 in stage_ids(c))
    rows=_rank_catalog()[0][did,0]
    h=hit(4,1)
    # Reuse a reviewed direct single-damage component for the selected owner.
    for row in rows:
        sel=dict(rank=0,skill_id=row['skill_id'])
        try:
            h['hit']['selection']=sel
            result=run([start(),h],[m(1,did)])
            if result['hits']: break
        except ValueError: continue
    else: pytest.fail('eligible core owner has no direct hit')
    rec=phenomenon_receipt(5,4)|dict(derive_observed=True)
    es=[phenomenon_load(1,1,[40000050]),start(2),enemy(3,hp),h,rec]
    r=run(es,[m(1,did)])['hits'][0]['phenomenon_receipt']
    assert r['state']['target_hp_permille']==hp
    assert r['applied_effects']['damage_bonus_percent']==(10 if hp<=500 else 0)
    with pytest.raises(ValueError): run(es[:-1]+[rec|dict(state={'target_hp_permille':1000})],[m(1,did)])


def kill_transition(n=7,k=6,u=1):
    return transition(n,u,'kill_damage_stack_gained')|dict(kill_observation=k)


def kill_stream():
    return [gear(w=5105021),initialize(2,1,{'kill_damage_stacks':0},{}),start(3),enemy(4),hit(5,1),loss(6,5,99,hp=1000,shield=0),kill_transition(),receipt(8,h=5)]


def test_kill_stack_only_after_link_and_cap():
    es=kill_stream()+[enemy(9,target=98),hit(10,1),loss(11,10,98,hp=1000,shield=0),kill_transition(12,11),receipt(13,h=10)]
    es[9]['hit']['target_id']=98
    es += [enemy(14,target=97),hit(15,1),loss(16,15,97,hp=1000,shield=0),kill_transition(17,16),receipt(18,h=15)]
    es[14]['hit']['target_id']=97
    out=run(es,[m(1,1022)])
    assert [r['equipment_receipt']['state']['kill_damage_stacks'] for r in out['hits']]==[0,1,2]
    assert out['team_equipment_states'][1]['counters']['kill_damage_stacks']==2
    assert out['trace'][6]['trigger_hit']==5 and not out['trace'][6]['automatic_rule_confirmed']


@pytest.mark.parametrize('bad',['nonlethal','duplicate','wrong_receipt','wrong_turn','wrong_transition','other_attacker'])
def test_reject_invalid_kill_link(bad):
    es=kill_stream(); members=[m(1,1022),m(2,1022)]
    if bad=='nonlethal':es[5]['hp_lost']=999
    elif bad=='duplicate':es.append(kill_transition(9,6))
    elif bad=='wrong_receipt':es[6]['kill_observation']=5
    elif bad=='wrong_turn':es[6:]=[start(7,2),kill_transition(8,6)]
    elif bad=='wrong_transition':es[6]['transition']='kill_damage_stack_reset'
    elif bad=='other_attacker':es[4]['hit']['attacker_id']=2
    with pytest.raises(ValueError):run(es,members)


def test_dummy_kill_stack_checkpoint_not_independent_trigger_evidence():
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare,obs
    args=fixture(kill_stream(),[m(1,1022)])
    result=compare(args,[obs(2,'kill_damage_stacks',0),obs(7,'kill_damage_stacks',1)])
    assert result['matched_count']==2 and result['reviewed_transition_match_count']==0
    assert result['results'][1]['provenance']=='declared_linked_observation'
