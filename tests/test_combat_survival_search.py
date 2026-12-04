"""Explicit shield/overflow observations in search; no game activation inference."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_team_search import action, config
from test_batch_search import round_plan, rounds_config
from test_team_survival import ally, e
from test_combat_observed_lifecycle import instance, change


def grant(target=2, source=1, iid=11, amount=1200, before=0):
    return dict(event='ally_shield_instance_grant', unit_id=target,
                instance=instance(iid, amount, source=source), amount_before=before,
                nominal_operands={'amount_basis':1000})


def damage(target=2, iid=11, before=1200, after=900, hp=50):
    return dict(event='ally_shield_instances_damage', unit_id=target,
                changes=[change(iid, before, after)], hp_lost=hp)


def remove(target=2, iid=11, before=900, after=0):
    return dict(event='ally_shield_instances_remove', unit_id=target,
                changes=[change(iid, before, after)])


def heal(target=2, source=1, offered=1500, recovered=1200):
    return dict(event='ally_heal_overflow_observed', unit_id=source, target_id=target,
                hp_offered=offered, hp_recovered=recovered, confirmed_no_overlap=True)


def prefix(args, target=2, shield=0, instances=None):
    n = args['events'][-1]['occurrence']
    args['events'] += [ally(n+1,target,shield=shield),
                       e(n+2,'ally_shield_instances_start',unit_id=target,instances=instances or [])]
    return args


def single_config(actions, count=2):
    return prefix(config(actions,count,2))


def round_config(actions, plans):
    return prefix(rounds_config(actions,plans,2))


@pytest.mark.parametrize('mode',['single','round'])
def test_order_requires_prior_grant(mode):
    a = action('grant',1,cost=0,cooldown=0,events=[grant()])
    b = action('damage',2,cost=0,cooldown=0,events=[damage()])
    if mode == 'single':
        args = single_config([a,b])
        old = deepcopy(args)
        result = search_team_orders(**args)
        leaf = next(r for r in result['branches'] if r.get('action_ids')==['grant','damage'])
        rejected = next(r for r in result['branches'] if r.get('action_ids')==['damage'])
        survival = leaf['snapshot']['survival_states']
    else:
        args = round_config([a,b],[round_plan([a,b],2)])
        old = deepcopy(args)
        result = search_team_rounds(**args)
        leaf = next(r for r in result['branches'] if [p['action_id'] for p in r['path']]==['grant','damage'])
        rejected = next(r for r in result['branches'] if [p['action_id'] for p in r['path']]==['damage'])
        survival = leaf['snapshot']['survival']
    assert args == old and result['declared_orders']==2 and result['ranked_orders']==1
    assert rejected['status']=='invalid_branch' and leaf['status']=='replayed'
    ledger = leaf['snapshot']['shield_instance_ledger']
    assert ledger['active_by_unit'][2][0]['amount']==900
    assert ledger['active_by_unit'][2][0]['source_id']==1
    assert [r['event'] for r in ledger['transitions']]==['ally_shield_instances_start','ally_shield_instance_grant','ally_shield_instances_damage']
    assert survival[2]['hp']==1750 and survival[2]['shield']==900
    assert leaf['modeled_delta']['after']==0


def test_round_boundary_removal_and_overflow_witness():
    a = action('grant',1,cost=0,cooldown=0,events=[grant(),heal()])
    b = action('wait',2,cost=0,cooldown=0)
    boundary = [damage(hp=0),remove()]
    args = round_config([a,b],[round_plan([a]),round_plan([b],before=boundary)])
    old = deepcopy(args)
    result = search_team_rounds(**args)
    assert result['ranked_orders']==1 and args==old
    snapshot = result['branches'][-1]['snapshot']
    direct = replay_team_sequence(**{k:v for k,v in args.items() if k not in ('events','rounds')},events=result['best_replay_events'])
    assert snapshot['shield_instance_ledger']==direct['shield_instance_ledger']
    assert snapshot['survival']==direct['ally_survival_states']
    assert snapshot['survival'][2]['hp']==3000 and snapshot['survival'][2]['shield']==0
    assert snapshot['shield_instance_ledger']['active_by_unit'][2]==[]
    assert snapshot['heal_overflow_observations'][0]['observed_changes'][0]['derived_hp_overflow']==300
    assert [r['event'] for r in snapshot['shield_instance_ledger']['transitions']][-2:]==['ally_shield_instances_damage','ally_shield_instances_remove']
    events=result['best_replay_events']
    assert [r['occurrence'] for r in events]==list(range(1,len(events)+1))


@pytest.mark.parametrize('mode',['single','round'])
def test_same_total_different_identity(mode):
    a=action('a',1,cost=0,cooldown=0,events=[grant(iid=11)])
    b=action('b',1,cost=0,cooldown=0,events=[grant(iid=12)])
    args=single_config([a,b],1) if mode=='single' else round_config([a,b],[round_plan([a,b])])
    result=(search_team_orders if mode=='single' else search_team_rounds)(**args)
    assert result['ranked_orders']==2
    ids={r['snapshot']['shield_instance_ledger']['active_by_unit'][2][0]['instance_id'] for r in result['branches']}
    assert ids=={11,12}


@pytest.mark.parametrize('mode',['single','round'])
@pytest.mark.parametrize('case',['wrong_provider','bad_before','duplicate_change','negative','bad_recovery','wrong_healer','unconfirmed','absolute_occurrence','initial_event'])
def test_reject_bad_template(mode,case):
    events=[grant(),damage(),heal()]
    if case=='wrong_provider': events[0]['instance']['source_id']=2
    elif case=='bad_before': events[0]['amount_before']=10
    elif case=='duplicate_change': events[1]['changes'].append(dict(events[1]['changes'][0]))
    elif case=='negative': events[1]['hp_lost']=-1
    elif case=='bad_recovery': events[2]['hp_recovered']=1600
    elif case=='wrong_healer': events[2]['unit_id']=2
    elif case=='unconfirmed': events[2]['confirmed_no_overlap']=False
    elif case=='absolute_occurrence': events[0]['occurrence']=9
    elif case=='initial_event': events[0]=dict(event='ally_shield_instances_start',unit_id=2,instances=[])
    a=action('bad',1,cost=0,cooldown=0,events=events)
    args=single_config([a],1) if mode=='single' else round_config([a],[round_plan([a])])
    old=deepcopy(args)
    call=search_team_orders if mode=='single' else search_team_rounds
    if case=='bad_before':
        result=call(**args)
        assert result['ranked_orders']==0 and result['branches'][0]['status']=='invalid_branch'
    else:
        with pytest.raises(ValueError):
            call(**args)
    assert args==old


def test_boundary_rejects_stale_without_affecting_other_path():
    a=action('a',1,cost=0,cooldown=0,events=[grant(iid=11)])
    b=action('b',1,cost=0,cooldown=0,events=[grant(iid=12)])
    c=action('wait',2,cost=0,cooldown=0)
    args=round_config([a,b,c],[round_plan([a,b]),round_plan([c],before=[damage()])])
    result=search_team_rounds(**args)
    assert result['ranked_orders']==1 and result['declared_orders']==2
    failed=next(r for r in result['branches'] if r['path'][0]['action_id']=='b')
    assert 'boundary_error' in failed
    assert result['best_orders'][0][0]['action_id']=='a'


@pytest.mark.parametrize('mode',['single','round'])
def test_fatal_observed_damage_blocks_next_cast(mode):
    a=action('damage',1,cost=0,cooldown=0,events=[grant(),damage(hp=1800)])
    b=action('wait',2,cost=0,cooldown=0)
    args=single_config([a,b]) if mode=='single' else round_config([a,b],[round_plan([a,b],2)])
    result=(search_team_orders if mode=='single' else search_team_rounds)(**args)
    assert result['ranked_orders']==1
    if mode=='single':
        assert result['comparison_groups'][0]['best_orders']==[['wait','damage']]
    else:
        assert [p['action_id'] for p in result['best_orders'][0]]==['wait','damage']


def test_round_refresh_and_expiry_not_automatic():
    a=action('a',1,cost=0,cooldown=0,events=[grant()])
    b=action('b',1,cost=0,cooldown=0,events=[grant(amount=1300,before=1200)])
    args=round_config([a,b],[round_plan([a]),round_plan([b])])
    result=search_team_rounds(**args)
    assert result['ranked_orders']==1
    assert result['branches'][-1]['snapshot']['shield_instance_ledger']['active_by_unit'][2][0]['amount']==1300


def test_legacy_snapshot_keys_unchanged():
    a=action('a',1,cost=0,cooldown=0)
    result=search_team_rounds(**rounds_config([a],[round_plan([a])]))
    assert 'shield_instance_ledger' not in result['branches'][0]['snapshot']
    assert 'heal_overflow_observations' not in result['branches'][0]['snapshot']


def linked_grant(basis='applied', amount=550, **kwargs):
    row=grant(amount=amount,**kwargs)
    del row['nominal_operands']
    row['instance']['buff_id']=6000221
    row['nominal_from_previous_hit']=dict(basis=basis,confirmed_mapping=True)
    return row


def hit_link_action(basis, amount):
    from test_integrated_search import lotta_action
    a=lotta_action(observations=[dict(event='enemy_hit_observed',target_id=99,hp_lost=1000,shield_consumed=100,damage_offered=1200)])
    a['events'].append(linked_grant(basis,amount))
    return a


def hit_link_args(basis='applied',amount=550, mode='round'):
    from test_team_survival import m, start
    from test_team_resources import init
    from test_combat_enemy_state import start as enemy_start
    a=hit_link_action(basis,amount)
    args=config([a],1,2) if mode=='single' else rounds_config([a],[round_plan([a])],2)
    args.update(members=[m(1,1022),m(2,1022)],events=[init(1,1,[(10220101,0)]),start(2),enemy_start(3,target=99)])
    return prefix(args)


@pytest.mark.parametrize('mode',['single','round'])
@pytest.mark.parametrize('basis,amount,expected,delta',[('applied',550,550,0),('offered',600,600,0),('applied',600,550,50),('offered',550,600,-50)])
def test_shield_link_from_hit(mode,basis,amount,expected,delta):
    args=hit_link_args(basis,amount,mode)
    old=deepcopy(args)
    result=(search_team_orders if mode=='single' else search_team_rounds)(**args)
    assert result['ranked_orders']==1 and args==old
    snapshot=result['branches'][-1]['snapshot']
    ledger=snapshot['shield_instance_ledger']
    comp=ledger['transitions'][-1]['nominal_comparison']
    assert comp['nominal']['exact_nominal_amount']==str(expected)
    assert comp['observed_minus_nominal_fraction']==str(delta)
    assert comp['hit_record_link']['basis']==basis
    assert comp['hit_record_link']['source_id']==1 and comp['hit_record_link']['target_id']==99
    assert not comp['hit_record_link']['runtime_binding_confirmed']
    assert ledger['active_by_unit'][2][0]['amount']==amount
    # Observation is diagnostic, not a predicted damage or actual shield correction.
    baseline=deepcopy(args)
    tail=baseline['actions'] if mode=='single' else baseline['rounds'][0]['actions']
    tail[0]['events'].pop()
    base=(search_team_orders if mode=='single' else search_team_rounds)(**baseline)
    assert result['branches'][-1]['modeled_delta']==base['branches'][-1]['modeled_delta']
    if mode=='round':
        direct=replay_team_sequence(**{k:v for k,v in args.items() if k not in ('events','rounds')},events=result['best_replay_events'])
        assert direct['shield_instance_ledger']==ledger


@pytest.mark.parametrize('case',['no_hit','no_offered','wrong_source','wrong_buff','mixed','wrong_basis','unconfirmed','intervening','reuse'])
def test_invalid_hit_link(case):
    args=hit_link_args()
    events=args['rounds'][0]['actions'][0]['events']
    if case=='no_hit': events.pop(0)
    elif case=='no_offered': del events[0]['hit_observations'][0]['damage_offered']
    elif case=='wrong_source': events[-1]['instance']['source_id']=2
    elif case=='wrong_buff': events[-1]['instance']['buff_id']=67132011
    elif case=='mixed': events[-1]['nominal_operands']={'amount_basis':1100}
    elif case=='wrong_basis': events[-1]['nominal_from_previous_hit']['basis']='overflow'
    elif case=='unconfirmed': events[-1]['nominal_from_previous_hit']['confirmed_mapping']=False
    elif case=='intervening': events.insert(1,heal())
    elif case=='reuse': events.append(linked_grant(iid=12))
    before=deepcopy(args)
    if case in ('wrong_source','wrong_buff','mixed','wrong_basis','unconfirmed'):
        with pytest.raises(ValueError):
            search_team_rounds(**args)
    else:
        out=search_team_rounds(**args)
        assert out['ranked_orders']==0 and out['branches'][0]['status']=='invalid_branch'
    assert args==before


def test_hit_link_cannot_cross_round_boundary():
    args=hit_link_args()
    first=args['rounds'][0]['actions'][0]
    grant_event=first['events'].pop()
    args['rounds'].append(round_plan([action('wait',2,cost=0,cooldown=0)],before=[grant_event]))
    with pytest.raises(ValueError,match='턴 경계'):
        search_team_rounds(**args)


def test_link_diagnostic_failure_is_atomic():
    from gfl2tool.services.doll_combat.team_survival import TeamSurvival
    from test_team_survival import REV, m
    state=TeamSurvival(REV,{1:m(1,1022),2:m(2,1022)})
    state.apply(ally(1,2),1)
    state.apply(e(2,'ally_shield_instances_start',unit_id=2,instances=[]),1)
    row=dict(linked_grant(),occurrence=4)
    before=deepcopy(state.result())
    with pytest.raises(ValueError):
        state.apply(row,1)
    assert state.result()==before
    state.apply(dict(grant(amount=550),occurrence=4),1)
    assert state.allies[2]['shield']==550


def welrod_delta_args(count, amount, operation='consume', rank=0):
    from test_combat_hit_records import welrod_case
    args, rec, gain = welrod_case(True,'hp_and_shield')
    args['members'][0]['rank']=rank
    n=args['events'][-1]['occurrence']+1
    from test_team_survival import start
    args['events'].append(start(n,2))
    row=dict(rec['transitions'][-1],after_occurrence=n,operation=operation,before=330,amount=amount,after=330-amount)
    del row['hurt_source']
    row['formula_comparison']=dict(formula_id=106307121 if operation=='consume' else 10630905,
                                   other_operands={'2:1:10630702':count} if operation=='consume' else {},confirmed_mapping=True)
    rec['transitions'].append(row)
    rec['queries']=[]
    return args, rec


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('count,amount,calc,diff',[(1,33,-33,0),(3,99,-99,0),(4,132,-132,0),(5,165,-165,0),(10,165,-165,0),(3,100,-99,-1)])
def test_welrod_record_delta_formula(rank,count,amount,calc,diff):
    args,rec=welrod_delta_args(count,amount,rank=rank)
    original=deepcopy(rec)
    out=replay_team_sequence(**args,record_observations=rec)
    row=out.pop('record_formula_ledger')['transitions'][-1]
    comp=row['formula_comparison']
    assert comp['exact_calculated_delta']==str(calc)
    assert comp['exact_observed_delta']==str(-amount)
    assert comp['observed_minus_calculated']==str(diff)
    assert comp['exact_match']==(diff==0)
    assert row['after']==330-amount
    assert not comp['activation_confirmed'] and rec==original
    assert out==replay_team_sequence(**args)


def test_welrod_reset_formula():
    args,rec=welrod_delta_args(0,330,'reset')
    out=replay_team_sequence(**args,record_observations=rec)['record_formula_ledger']['transitions'][-1]
    assert out['after']==0 and out['formula_comparison']['exact_match']
    assert out['formula_comparison']['exact_calculated_delta']=='-330'


@pytest.mark.parametrize('case',['wrong_formula','wrong_operation','unconfirmed','missing_count','negative_count','wrong_token','start_checkpoint','bad_amount','wrong_owner'])
def test_invalid_record_delta_comparison(case):
    args,rec=welrod_delta_args(3,99)
    row=rec['transitions'][-1]
    spec=row['formula_comparison']
    if case=='wrong_formula': spec['formula_id']=106308014
    elif case=='wrong_operation': spec.update(formula_id=10630905,other_operands={})
    elif case=='unconfirmed': spec['confirmed_mapping']=False
    elif case=='missing_count': spec['other_operands']={}
    elif case=='negative_count': spec['other_operands']['2:1:10630702']=-1
    elif case=='wrong_token': row['token']='1:Maxhurtrecord'
    elif case=='start_checkpoint': row['after_occurrence']=0
    elif case=='bad_amount': row['after']=0
    elif case=='wrong_owner': args['members'][0]['doll_id']=1022
    with pytest.raises(ValueError):
        replay_team_sequence(**args,record_observations=rec)
