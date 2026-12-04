"""Dedicated attack search must preserve actual callback damage observations."""
from copy import deepcopy
import pytest

from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from test_team_sequence import hit, event
from test_team_survival import m, start
from test_batch_search import rounds_config, round_plan, tololo_config
from test_summon_callback_components import observed
from test_status_callbacks import row
from test_combat_enemy_state import start as enemy_start
from test_combat_dispatch_summon_observations import hp
from dolls._status_forecast import forecast
from test_observed_damage_callbacks import CTX


def local(e):
    return {k:v for k,v in e.items() if k not in ('occurrence','trigger_hit')}


def scenario(did,rank,callback_did=1008,callback_rank=0,points=0):
    if did==1025:
        args=tololo_config(rank,points)
        action=args['rounds'][0]['actions'][0]
        entries=action['tololo_attacks']
    else:
        action=dict(id='basic',unit_id=1,dedicated=dict(event='qiongjiu_attack',skill_id=10270101,
                    other_requirements_confirmed=True,hit=hit(1,10270101,rank)))
        args=rounds_config([action],[round_plan([action])]);args.update(members=[m(1,did,rank)],events=[start()])
        entries=[action['dedicated']]
    args['members'].append(m(2,callback_did,callback_rank))
    if callback_did!=1008:
        args['events'].insert(0,event(1,'team_key_loadout',unit_id=2,key_ids=[202202] if callback_did==1022 else []))
    args['events']=[dict(e,occurrence=i) for i,e in enumerate(args['events'],1)]
    args['events'].append(enemy_start(len(args['events'])+1,target=9))
    for entry in entries:
        entry['hit_observations']=[hp(target=9,lost=100,shield=10)]
        cb=observed(unit_id=2,target_id=9,damage_context=CTX) if callback_did==1008 else row(callback_did,callback_rank,unit_id=2,target_id=9)
        entry['followups']=[local(cb)|dict(hit_observations=[hp(target=9,lost=123,shield=20)])]
    return args, entries


def replay(args,out,ledger=False):
    assert out['ranked_orders']
    return (replay_damage_ledger if ledger else replay_team_sequence)(**{k:v for k,v in args.items() if k not in ('events','rounds')},events=out['best_replay_events'])


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('doll_id',[1008,1022,1056])
def test_dedicated_callback_hp(did,rank,doll_id):
    args,entries=scenario(did,rank,doll_id,rank)
    old=deepcopy(args)
    out=search_team_rounds(**args)
    assert args==old
    state=replay(args,out)
    snap=out['branches'][-1]['snapshot']
    assert snap['enemy_survival_states'][9]==dict(hp=777,shield=170,max_hp=1000)
    assert snap['enemy_state_freshness'][9]['fresh'] is True
    assert state['enemy_hit_receipts']==snap['enemy_hit_receipts']
    direct,callback=state['enemy_hit_receipts']
    assert [direct['unit_id'],callback['unit_id']]==[1,2]
    assert callback['trigger_hit']==state['observed_callback_attacks'][0]['occurrence']
    assert direct['trigger_hit']==state['observed_callback_attacks'][0]['trigger_hit']
    assert callback['observed_hp_lost']==123
    ledger=replay(args,out,ledger=True)
    linked=ledger['by_target'][9]['linked_state_observations']
    assert linked['count']==linked['recorded_hit_count']==2
    assert linked['hp_lost']==223 and linked['shield_consumed']==30
    assert ledger['hits'][1]['enemy_hit_observation']==callback
    assert 'enemy_state_observation_not_predicted' in ledger['coverage_flags']
    assert ledger['total']['categories']['engine_hit']['expected_subtotal']==out['branches'][-1]['modeled_delta']['after']
    baseline=deepcopy(args)
    for a in baseline['rounds'][0]['actions']:
        for entry in a.get('tololo_attacks',[a.get('dedicated')]):
            entry.pop('hit_observations');entry['followups'][0].pop('hit_observations')
    assert search_team_rounds(**baseline)['branches'][-1]['modeled_delta']==out['branches'][-1]['modeled_delta']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,6])
def test_extra_action_callback_freshness(rank,points):
    args,_=scenario(1025,rank,points=points)
    out=search_team_rounds(**args)
    state=replay(args,out)
    count=1 if points==0 else 2
    assert len(state['enemy_hit_receipts'])==2*count
    assert state['enemy_survival_states'][9]['hp']==1000-223*count
    assert state['enemy_survival_states'][9]['shield']==200-30*count
    assert [r['unit_id'] for r in state['enemy_hit_receipts']]==[1,2]*count
    assert len(state['observed_callback_attacks'])==count


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('bad',['target','duplicate','negative','unsupported','forecast','missing_direct','excess','after_kill'])
def test_bad_observation(did,bad):
    args,entries=scenario(did,2)
    entry=entries[0];cb=entry['followups'][0];obs=cb['hit_observations'][0]
    if bad=='target': obs['target_id']=8
    elif bad=='duplicate': cb['hit_observations'].append(dict(obs))
    elif bad=='negative': obs['hp_lost']=-1
    elif bad=='unsupported':cb['hit_observations']=[dict(event='stability_hit',command_index=0,current_after=0,broken_after=True)]
    elif bad=='forecast':entry['followups']=[local(forecast(1056,unit_id=2,target_id=9))|dict(hit_observations=[obs])]
    elif bad=='missing_direct':entry['hit_observations']=[]
    elif bad=='excess':obs['hp_lost']=901
    else:
        entry['hit_observations'][0]['hp_lost']=1000
        if did==1025:entry['target_killed']=True
    if bad in ('target','duplicate','negative','unsupported','forecast'):
        with pytest.raises(ValueError):search_team_rounds(**args)
    else:
        out=search_team_rounds(**args)
        assert out['ranked_orders']==0
        assert out['branches'][-1]['status']=='invalid_branch'


@pytest.mark.parametrize('did',[1025,1027])
def test_two_rounds_and_branch_isolation(did):
    args,entries=scenario(did,2)
    action=args['rounds'][0]['actions'][0]
    other=deepcopy(action);other['id']='alternate'
    for entry in other.get('tololo_attacks',[other.get('dedicated')]):
        entry['followups'][0]['hit_observations'][0]['hp_lost']=10
    args['rounds']=[round_plan([action,other]),round_plan([action])]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==2
    leaves=[r for r in out['branches'] if len(r['path'])==2]
    # Tololo reaches the extra-action threshold in the second round.
    extra = 223 if did==1025 else 0
    assert {r['path'][0]['action_id']:r['snapshot']['enemy_survival_states'][9]['hp'] for r in leaves}=={'alternate':667-extra,action['id']:554-extra}
    assert all(r['snapshot']['enemy_state_freshness'][9]['fresh'] for r in leaves)
    assert all(len(r['snapshot']['enemy_hit_receipts'])==(6 if did==1025 else 4) for r in leaves)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('dead',[False,True])
def test_optional_support_observation_skips_with_killed_origin(rank,dead):
    args,entries=scenario(1025,rank)
    args['members'][1]=m(2,1027,rank)
    for entry in entries:
        entry['followups']=[dict(event='qiongjiu_support_if_available',unit_id=2,in_range=True,
            hit=hit(2,102701011,rank),hit_observations=[hp(target=9,lost=50,shield=5)])]
    if dead:
        entries[0]['target_killed']=True
        entries[0]['hit_observations'][0]['hp_lost']=1000
        # Do not supply a second same-target attack if the passive enables one.
        entries[1]['hit']['target_id']=10
        entries[1]['followups']=[]
        entries[1]['hit_observations']=[hp(target=10,lost=100,shield=10)]
        args['events'].append(enemy_start(len(args['events'])+1,target=10))
    out=search_team_rounds(**args)
    state=replay(args,out)
    if dead:
        assert state['enemy_survival_states'][9]['hp']==0
        assert len([r for r in state['enemy_hit_receipts'] if r['target_id']==9])==1
        assert state['qiongjiu_states'][2]['used']==0
    else:
        assert state['enemy_survival_states'][9]['hp']==850
        assert state['qiongjiu_states'][2]['used']==1
        assert len(state['enemy_hit_receipts'])==2


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('kill',[False,True])
def test_multiple_callbacks_bind_independent_observations(did,kill):
    args,entries=scenario(did,0)
    args['members'].append(m(3,1028,0))
    extra=local(observed(unit_id=3,target_id=9,buff_id=102808011,skill_id=102808011,damage_context=CTX))
    entries[0]['followups'].append(extra|dict(hit_observations=[hp(target=9,lost=33,shield=3)]))
    if kill:
        entries[0]['followups'][0]['hit_observations'][0]['hp_lost']=900
        out=search_team_rounds(**args)
        assert out['ranked_orders']==0 and out['branches'][-1]['status']=='invalid_branch'
    else:
        out=search_team_rounds(**args)
        state=replay(args,out)
        assert state['enemy_survival_states'][9]['hp']==744
        assert state['enemy_survival_states'][9]['shield']==167
        assert [r['unit_id'] for r in state['enemy_hit_receipts']]==[1,2,3]
        assert [r['trigger_hit'] for r in state['enemy_hit_receipts'][1:]]==[r['occurrence'] for r in state['observed_callback_attacks']]


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('doll_id',[1022,1056])
@pytest.mark.parametrize('rank',range(7))
def test_linked_stability_and_hp_same_callback(did,doll_id,rank):
    from dolls._followup_state import gauge, stability
    args,entries=scenario(did,rank,doll_id,rank)
    args['events'].append(gauge(len(args['events'])+1))
    entries[0]['followups'][0]['observed_state_after']=dict(stability=stability(index=1))
    out=search_team_rounds(**args)
    state=replay(args,out)
    assert state['stability_states'][9]['broken']
    assert state['enemy_survival_states'][9]['hp']==777
    assert state['observed_callback_attacks'][0]['followup_state_receipt']['stability']
    assert out['branches'][-1]['snapshot']['enemy_state_freshness'][9]['fresh']


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('rank',range(7))
def test_independent_typed_followup(did,rank):
    from test_combat_typed_callback_sequence import observed as typed
    from gfl2tool.services.doll_combat.typed_callbacks import typed_callback_reference
    args,entries=scenario(did,rank)
    args['members'][1]=m(2,1026,rank)
    ref=typed_callback_reference(revision=args['revision'],doll_id=1026,rank=rank)
    t=local(typed(unit_id=2,target_id=9,buff_id=ref['buff_id'],skill_id=ref['skill_id']))
    entries[0]['followups']=[t|dict(hit_observations=[hp(target=9,lost=123,shield=20)])]
    out=search_team_rounds(**args,collect_callback_objective=True)
    state=replay(args,out)
    cb=state['observed_callback_attacks'][0]
    assert cb['trigger_hit'] is None and cb['typed_callback']
    assert state['enemy_hit_receipts'][1]['trigger_hit']==cb['occurrence']
    assert state['enemy_survival_states'][9]['hp']==777
    assert out['callback_objective']['status']=='incomplete'
    assert 'trigger_hit' not in next(e for e in out['best_replay_events'] if e['event']=='typed_callback_observed')


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('doll_id,rank',[(d,r) for d in (1047,1061,1064) for r in range(7)])
def test_independent_basis_summon(did,doll_id,rank):
    from test_combat_summon_basis import events
    args,entries=scenario(did,2)
    args['members'][1]=m(2,doll_id,rank)
    _,spawn,attack=events(doll_id,rank)
    args['events'].append(dict(spawn,unit_id=2,occurrence=len(args['events'])+1))
    entries[0]['followups']=[local(dict(attack,unit_id=2,target_id=9))|dict(hit_observations=[hp(target=9,lost=123,shield=20)])]
    out=search_team_rounds(**args,collect_callback_objective=True)
    state=replay(args,out)
    assert state['enemy_survival_states'][9]['hp']==777
    receipt=state['summon_basis_component_receipts'][0]
    assert receipt['summon_instance_id']==10
    assert state['enemy_hit_receipts'][1]['trigger_hit']==receipt['occurrence']
    assert state['enemy_hit_receipts'][1]['summon_instance_id']==10
    assert 'trigger_hit' not in next(e for e in out['best_replay_events'] if e['event']=='summon_attack_observed')
    assert out['callback_objective']['status']=='incomplete'
    ledger=replay(args,out,ledger=True)
    assert ledger['total']['all_recorded_expected'] is None
    assert ledger['hits'][1]['nominal_basis_component']==receipt['nominal_basis_component']


@pytest.mark.parametrize('did',[1025,1027])
@pytest.mark.parametrize('bad',['missing','removed','wrong_owner','fake_trigger','wrong_target','no_basis'])
def test_independent_summon_errors(did,bad):
    from test_combat_summon_basis import events
    args,entries=scenario(did,0)
    args['members'][1]=m(2,1047,0)
    _,spawn,attack=events(1047,0)
    if bad!='missing':
        args['events'].append(dict(spawn,unit_id=2,occurrence=len(args['events'])+1))
    if bad=='removed':
        args['events'].append(event(len(args['events'])+1,'summon_remove_observed',unit_id=2,summon_instance_id=10))
    s=local(dict(attack,unit_id=2,target_id=9))|dict(hit_observations=[hp(target=9,lost=123,shield=20)])
    entries[0]['followups']=[s]
    if bad=='wrong_owner':s['unit_id']=1
    elif bad=='fake_trigger':s['trigger_hit']=1
    elif bad=='wrong_target':s['hit_observations'][0]['target_id']=8
    elif bad=='no_basis':s['basis_observation']['confirmed']=False
    if bad in ('fake_trigger','wrong_target','no_basis'):
        with pytest.raises(ValueError):search_team_rounds(**args)
    else:
        out=search_team_rounds(**args)
        assert out['ranked_orders']==0 and out['branches'][-1]['status']=='invalid_branch'


@pytest.mark.parametrize('did',[1025,1027])
def test_two_independent_summon_instances(did):
    from test_observed_summon_callbacks import spawn, attack
    args,entries=scenario(did,0)
    args['members'][1]=m(2,1040,0)
    for instance in (10,11):
        args['events'].append(spawn(len(args['events'])+1,unit_id=2,summon_instance_id=instance))
    entries[0]['followups']=[local(attack(unit_id=2,target_id=9,summon_instance_id=i))|dict(hit_observations=[hp(target=9,lost=50,shield=10)]) for i in (10,11)]
    out=search_team_rounds(**args)
    state=replay(args,out)
    assert state['enemy_survival_states'][9]['hp']==800
    assert [r['summon_instance_id'] for r in state['enemy_hit_receipts'][1:]]==[10,11]
    assert all(state['observed_summon_states'][i]['attack_count']==1 for i in (10,11))
