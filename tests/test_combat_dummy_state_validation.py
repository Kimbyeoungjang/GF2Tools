from copy import deepcopy
import json
import pytest

from gfl2tool.services.doll_combat.dummy_state_validation import compare_dummy_states
from gfl2tool.services.doll_combat.dummy_validation import prepare_dummy_plan,select_dummy_path
from test_combat_dummy_validation import fixture
from test_team_resources import init,cast,h,link,m,start
from test_batch_search import tololo_config


def peritya_fixture():
    sid=10210701
    return fixture([init(1,1,[(sid,0)]),start(2),cast(3,1,sid,spent=1),h(4,1,sid),link(5,1,3,[4],True)],[m(1,1021)])


def obs(occ,metric,value,sid=None,rid=1):
    return dict(run_id=rid,occurrence=occ,metric=metric,skill_id=sid,value=value)


def compare(args,observations):
    return compare_dummy_states(**args,plan_token=prepare_dummy_plan(**args)['plan_token'],observations=observations)


def test_state_sources_and_explicit_differences():
    args=peritya_fixture()
    old=deepcopy(args)
    result=compare(args,[obs(1,'points',3),obs(3,'cooldown',4,10210701),obs(5,'cooldown',2,10210701),obs(5,'points',2)])
    assert result['matched_count']==3 and result['mismatch_count']==1
    assert [r['provenance'] for r in result['results']]==['declared_initial','declared_transition','reviewed_receipt_transition','reviewed_receipt_transition']
    assert result['results'][2]['modeled']==3 and args==old


@pytest.mark.parametrize('bad',[obs(5,'cooldown',2),obs(4,'points',2),obs(3,'points',True),obs(5,'points',2,10210701),obs(5,'cooldown',3,10210702),obs(5,'unreviewed',3)])
def test_bad_state_observation(bad):
    with pytest.raises(ValueError): compare(peritya_fixture(),[bad])


def test_duplicate_and_stale_token():
    args=peritya_fixture();row=obs(3,'points',2)
    with pytest.raises(ValueError): compare(args,[row,row])
    with pytest.raises(ValueError): compare_dummy_states(**args,plan_token='old',observations=[row])


def test_tololo_extra_action_checkpoint():
    scenario=tololo_config(2,6)
    protocol=fixture()['protocol']
    chosen=select_dummy_path(scenario=scenario,path=[dict(turn=1,unit_id=1,action_id='tololo')],protocol=protocol)
    args=dict(protocol=protocol,scenario=chosen['scenario'])
    out=compare(args,[obs(3,'extra_action_granted',True),obs(3,'points',0),obs(5,'points',2),obs(5,'extra_action_granted',False)])
    assert out['matched_count']==4
    with pytest.raises(ValueError): compare(args,[obs(3,'extra_action_granted',1)])


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    args=peritya_fixture()
    path=tmp_path/'synthetic.json'
    path.write_text(json.dumps(args|dict(plan_token=prepare_dummy_plan(**args)['plan_token'],observations=[obs(5,'cooldown',3,10210701)])))
    main(['combat-team-dummy-state-compare',str(path)])
    assert json.loads(capsys.readouterr().out)['matched_count']==1


def test_stability_checkpoint_target_identity_and_provenance():
    from test_team_stability import gauge,hit,loss
    from test_team_sequence import turn,event
    args=fixture([turn(),gauge(),hit(),loss(),event(5,'stability_observed',target_id=99,current_after=0,broken_after=True)], [m(1,1021)])
    out=compare(args,[obs(2,'stability',8),obs(4,'stability',4)|dict(target_id=99),obs(5,'stability_broken',True)])
    assert out['matched_count']==3 and out['declared_or_mixed_count']==3
    assert out['reviewed_transition_match_count']==0
    assert [r['target_id'] for r in out['results']]==[99]*3
    assert out['results'][0]['unit_id'] is None
    for bad in (obs(4,'stability',4)|dict(target_id=98),obs(4,'stability',4)|dict(target_id=True)):
        with pytest.raises(ValueError): compare(args,[bad])
    with pytest.raises(ValueError): compare(args,[obs(4,'stability',4),obs(4,'stability',4)|dict(target_id=99)])


def test_multi_target_recovery_requires_target_id():
    from test_team_stability import gauge
    from test_team_sequence import turn,event,regular
    args=fixture([turn(),gauge(2,1,1),gauge(3,2,2),event(4,'stability_recovery',unit_id=1,skill_id=10390701,command_index=1,recipients=[dict(target_id=1,current_after=3,broken_after=False),dict(target_id=2,current_after=4,broken_after=True)]),regular(5,u=2)], [m(1,1039),m(2,1041)])
    out=compare(args,[obs(4,'stability',3)|dict(target_id=1),obs(4,'stability',4)|dict(target_id=2),obs(4,'stability_broken',True)|dict(target_id=2)])
    assert out['matched_count']==3 and out['declared_or_mixed_count']==3
    with pytest.raises(ValueError,match='target_id'): compare(args,[obs(4,'stability',3)])


def test_standalone_peritya_cooldown_is_declared_not_reviewed():
    from test_team_stability import gauge,hit,loss,cooldown
    from test_team_sequence import turn
    args=fixture([turn(),gauge(),hit(),loss(),cooldown(5,cast_hit_ids=[3],cooldown_before=5,cooldown_after=4)], [m(1,1021)])
    out=compare(args,[obs(5,'cooldown',4,10210701)])
    assert out['matched_count']==1 and out['reviewed_transition_match_count']==0


def test_daiyan_stacks_and_provenance():
    from test_team_followup_mechanics import turn,member,daiyan_start,daiyan_stack,daiyan_attack
    args=fixture([turn(),daiyan_start(2,3,0),daiyan_stack(3,'confirmed_action_start'),daiyan_attack(4,0),
                  daiyan_stack(5,'confirmed_ultimate',skill_id=10320401)], [member(1,1032,0)])
    out=compare(args,[obs(2,'ordinary_stacks',3),obs(3,'ordinary_stacks',4),obs(4,'ordinary_stacks',4),
                      obs(5,'ordinary_stacks',0),obs(5,'permanent_stacks',2)])
    assert out['matched_count']==4 and out['reviewed_transition_match_count']==2
    assert out['reviewed_transition_mismatch_count']==1 and out['declared_or_mixed_count']==2
    assert out['results'][2]['provenance']=='replayed_snapshot'


def test_survival_checkpoints_decimal_and_multi_target():
    from test_team_survival import ally,grant,damage,heal,MS,e
    from test_team_resources import h
    args=fixture([start(),ally(2,2),ally(3,3),grant(4,skill_id=10390401,recipients=[dict(target_id=2,shield_after='2000.5'),dict(target_id=3,shield_after=500)]),
                  damage(5),heal(6),e(7,'ally_shield_observed',unit_id=2,shield_after=0),h(8,2,10220101)],MS)
    out=compare(args,[obs(2,'max_hp',3000),obs(2,'hp',1800),obs(4,'shield','2000.5')|dict(target_id=2),
                      obs(4,'shield',500)|dict(target_id=3),obs(5,'hp',1100),obs(5,'shield','1000.5'),obs(6,'hp',1600),obs(7,'shield',0)])
    assert out['matched_count']==8 and out['declared_or_mixed_count']==8 and out['reviewed_transition_match_count']==0
    assert out['results'][3]['unit_id']==1 and out['results'][3]['target_id']==3
    for bad in (obs(4,'shield',500),obs(4,'shield',500)|dict(target_id=1),obs(5,'hp',True),obs(5,'hp','NaN'),obs(5,'hp',-1)):
        with pytest.raises(ValueError): compare(args,[bad])
    with pytest.raises(ValueError): compare(args,[obs(6,'hp',1600),obs(6,'hp',1600)|dict(target_id=2)])


def test_remolding_heal_checkpoint_not_nominal():
    from test_team_remolding import heal_prefix,heal,hit,m
    args=fixture(heal_prefix()+[heal(),hit(8,2)],[m(1,1022),m(2,1022)])
    out=compare(args,[obs(7,'hp',1875)])
    assert out['matched_count']==1 and out['reviewed_transition_match_count']==0
    assert out['results'][0]['target_id']==1
    with pytest.raises(ValueError): compare(args,[obs(6,'hp',1845)])
