"""Positive evidence from reviewed buffs, not a complete enemy status census."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.buff_active_data import DEFENSE_DEBUFF_IDS, defense_debuff_ids
from test_combat_key_predicates import predicate_receipt
from test_team_survival import e, m, start, run
from test_team_resources import h, init
from test_team_keys import load
from test_buff_damage import event
from test_batch_search import single, no_numbers
from test_combat_buff_search import run as search

KEYS = [(202605,1026,102609041,{'crit_rate_bonus_pp':10,'crit_damage_bonus_pp':10}),
        (203804,1038,103809041,{'crit_rate_bonus_pp':15}),
        (921038,1038,103809082,{'damage_bonus_percent':10})]
BUFFS = [(1038,0,10380701,103807011,2,252202),
         (1080,0,10800401,10800401,2,252203),
         (1080,6,10800403,10800403,3,252303),
         (1026,0,10260701,102607011,2,340901)]


def grant(buff,n=3,target=99):
    _,_,sid,source,j,bid = buff
    return event(n,2,sid,j,bid,target,source_skill_id=source)


def setup(kid,did,bid,rank,buff):
    members = [m(1,did,rank),m(2,buff[0],buff[1])]
    events = [load(1,1,kid),start(2),grant(buff),h(4,1,did*10000+101,rank),predicate_receipt(5,kid,bid,4)]
    return events,members


@pytest.mark.parametrize('kid,did,bid,effects',KEYS)
@pytest.mark.parametrize('buff',BUFFS)
@pytest.mark.parametrize('rank',range(7))
def test_reviewed_defense_buff_key(kid,did,bid,effects,buff,rank):
    es,ms=setup(kid,did,bid,rank,buff); original=deepcopy(es)
    out=run(es,ms); rec=out['hits'][0]['key_receipt']
    assert rec['applied_effects']==effects
    proof=rec['derived_confirmations'][0]
    assert proof['observed_inputs']==dict(target_defense_debuff=True,buff_ids=[buff[-1]],after_occurrence=3)
    assert proof['active'] is True and proof['runtime_activation_confirmed'] is False
    manual=deepcopy(es); manual[-1]['confirmations'][f'{kid}:{bid}']=True
    manual[-1]['guard_state']['target_defense_debuff']=True; manual[-1].pop('derive_observed')
    assert run(manual,ms)['expected_total']==out['expected_total'] and es==original


@pytest.mark.parametrize('kid,did,bid,effects',KEYS)
@pytest.mark.parametrize('transition',['observe_remove','confirmed_duration_batch','observe_stack_delta'])
def test_delayed_receipt_and_expiry(kid,did,bid,effects,transition):
    es,ms=setup(kid,did,bid,0,BUFFS[0]); b=BUFFS[0][-1]
    remove=e(5,transition,recipient_id=99,buff_id=b)
    if transition=='confirmed_duration_batch':remove=e(5,transition,buffs=[dict(recipient_id=99,buff_id=b,remaining_before=2,elapsed=2)])
    if transition=='observe_stack_delta':remove.update(stacks_before=1,delta=-1)
    late=dict(es[-1],occurrence=6)
    second=h(7,1,did*10000+101)
    missing=predicate_receipt(8,kid,bid,7)
    with pytest.raises(ValueError,match='타격 직전 관측 없음'):
        run(es[:-1]+[remove,late,second,missing],ms)
    missing['guard_state']['target_defense_debuff']=False
    out=run(es[:-1]+[remove,late,second,missing],ms)
    assert [r['key_receipt']['applied_effects'] for r in out['hits']]==[effects,{}]
    assert out['hits'][0]['key_receipt']['derived_confirmations'][0]['observed_inputs']['after_occurrence']==3


@pytest.mark.parametrize('kid,did,bid,effects',KEYS)
def test_conflict_and_other_target(kid,did,bid,effects):
    es,ms=setup(kid,did,bid,0,BUFFS[0]); es[-1]['guard_state']['target_defense_debuff']=False
    with pytest.raises(ValueError,match='버프 관측과 키 입력 불일치'):run(es,ms)
    es[2]['recipient_id']=98
    assert run(es,ms)['hits'][0]['key_receipt']['applied_effects']=={}
    es[-1]['guard_state']={}
    with pytest.raises(ValueError,match='타격 직전 관측 없음'):run(es,ms)


@pytest.mark.parametrize('kid,did,bid,effects',KEYS)
@pytest.mark.parametrize('multi',[False,True])
def test_search_uses_reviewed_buff_state(kid,did,bid,effects,multi):
    es,ms=setup(kid,did,bid,0,BUFFS[0]); sid=did*10000+101
    hit=no_numbers(es[-2]);hit['hit_observations']=[no_numbers(es[-1],'unit_id','hit_occurrence')]
    args=single(did,0,sid,[hit]); args.update(members=ms,events=[init(1,1,[(sid,0)],keys=[kid]),load(2,1,kid),start(3),grant(BUFFS[0],4)])
    original=deepcopy(args); out=search(args,multi)
    assert out['ranked_orders']==1 and args==original
    proof=out['branches'][0]['snapshot']['key_predicate_receipts'][0]['derived_confirmations'][0]
    assert proof['observed_inputs']==dict(target_defense_debuff=True,buff_ids=[252202],after_occurrence=4)


def test_classification_is_not_generic_debuff_or_defense_buff():
    assert defense_debuff_ids([dict(buff_id=x) for x in (202202,261102,252202,340901,253202,10430501)])==[252202,340901]
    assert DEFENSE_DEBUFF_IDS=={252201,252202,252203,252303,340901}


@pytest.mark.parametrize('kid,did,bid,effects',KEYS)
@pytest.mark.parametrize('multi',[False,True])
def test_order_does_not_reuse_removed_debuff(kid,did,bid,effects,multi):
    from test_team_search import action,config
    from test_combat_buff_search import leaves
    sid=did*10000+101; provider=BUFFS[1]; psid=provider[2]
    hit=no_numbers(h(1,1,sid)); hit['hit_observations']=[no_numbers(predicate_receipt(2,kid,bid,1),'unit_id','hit_occurrence')]
    attack=action('attack',1,0,0,[hit]);attack['candidate']['skill_id']=sid
    expire=action('expire',2,0,0,[dict(event='observe_remove',recipient_id=99,buff_id=provider[-1])]);expire['candidate']['skill_id']=psid
    args=config([attack,expire],2,2);args.update(members=[m(1,did),m(2,provider[0])],events=[init(1,1,[(sid,0)],keys=[kid]),init(2,2,[(psid,0)]),load(3,1,kid),start(4),grant(provider,5)])
    original=deepcopy(args);out=search(args,multi)
    assert args==original and out['ranked_orders']==1
    branch=leaves(out,multi)['attack','expire']
    assert branch['snapshot']['key_predicate_receipts'][0]['derived_confirmations'][0]['active'] is True


def test_callback_uses_its_own_buff_snapshot():
    from test_combat_typed_callback_sequence import observed, NAGANT
    from test_combat_callback_equipment import PROJECTION
    from test_observed_summon_callbacks import LOTTA
    ctx=dict(confirmed_no_overlap=True, keys=dict(confirmations={'202605:102609041':None},guard_state={},derive_observed=True))
    cb=observed(4,active_buff_context=PROJECTION.copy(),callback_effect_context=ctx)
    ms=[NAGANT,LOTTA,m(3,1038)]
    es=[load(1,1,202605),start(2),dict(grant(BUFFS[0]),source_unit_id=3),cb]
    out=run(es,ms)
    receipt=out['observed_callback_attacks'][0]['callback_effect_receipt']['key_receipt']
    assert receipt['applied_effects']==KEYS[0][-1]
    assert receipt['derived_confirmations'][0]['observed_inputs']['buff_ids']==[252202]
    removed=e(4,'observe_remove',recipient_id=99,buff_id=252202)
    with pytest.raises(ValueError,match='타격 직전 관측 없음'):run(es[:-1]+[removed,dict(cb,occurrence=5)],ms)

# RC203: the same target-local evidence must reach weapon and core-phenomenon
# receipts. No assumptions about a complete status census or automatic grants.
MOVEMENT = [(1017,0,10170401,10170401,2,253201),
            (1029,0,10290501,10290501,2,253202),
            (1074,0,10740401,107404011,0,253302)]


@pytest.mark.parametrize('buff',BUFFS+MOVEMENT)
@pytest.mark.parametrize('stage',range(1,7))
def test_equipment_reviewed_debuff_condition(buff,stage):
    from test_team_equipment import gear, receipt as gear_receipt
    field = 'target_defense_debuff' if buff in BUFFS else 'target_movement_debuff'
    weapon = (5104320 if buff in BUFFS else 5110160)+stage
    es=[gear(w=weapon),start(2),grant(buff),h(4,1,10380101),gear_receipt(5,h=4,**({} if buff in BUFFS else {'fixed_damage_triggered':False}))]
    es[-1]['derive_observed']=True
    ms=[m(1,1038),m(2,buff[0],buff[1])]
    original=deepcopy(es)
    rec=run(es,ms)['hits'][0]['equipment_receipt']
    assert rec['state'][field] is True
    assert rec['reviewed_debuff_evidence'][field]==dict(buff_ids=[buff[-1]],after_occurrence=3)
    assert rec['applied_effects']['damage_bonus_percent']>0
    manual=deepcopy(es);manual[-1].pop('derive_observed');manual[-1]['state'][field]=True
    assert run(manual,ms)['expected_total']==run(es,ms)['expected_total'] and es==original
    es[-1]['state'][field]=False
    with pytest.raises(ValueError,match='디버프 관측과 입력 불일치'):run(es,ms)


@pytest.mark.parametrize('buff',BUFFS+MOVEMENT)
@pytest.mark.parametrize('rank',range(7))
def test_core_reviewed_debuff_condition(buff,rank):
    from test_team_phenomena import load as core_load, receipt as core_receipt
    defense=buff in BUFFS; did=1038 if defense else 1015
    field='target_defense_debuff' if defense else 'target_movement_debuff'
    es=[core_load(1,1,[40010030 if defense else 40010130]),start(2),grant(buff),h(4,1,did*10000+101,rank),core_receipt(5,4,own={'1':{},'2':{}})]
    es[-1]['derive_observed']=True
    ms=[m(1,did,rank),m(2,buff[0],buff[1])]
    rec=run(es,ms)['hits'][0]['phenomenon_receipt']
    assert rec['state'][field] is True
    assert rec['reviewed_debuff_evidence'][field]==dict(buff_ids=[buff[-1]],after_occurrence=3)
    assert rec['applied_effects']['damage_bonus_percent']==5
    es[-1]['state'][field]=False
    with pytest.raises(ValueError,match='디버프 관측과 입력 불일치'):run(es,ms)


@pytest.mark.parametrize('buff',BUFFS+MOVEMENT)
def test_equipment_debuff_count_is_not_inferred(buff):
    from test_team_equipment import gear, receipt as gear_receipt
    es=[gear(w=5105931),start(2),grant(buff),h(4,1,10380101),gear_receipt(5,h=4)]
    es[-1]['derive_observed']=True
    ms=[m(1,1038),m(2,buff[0],buff[1])]
    with pytest.raises(ValueError,match='장비 타격 상태 필드 불일치'):run(es,ms)
    es[-1]['state']['target_debuff_count']=0
    with pytest.raises(ValueError,match='개수 0 불일치'):run(es,ms)
    es[-1]['state']['target_debuff_count']=3
    rec=run(es,ms)['hits'][0]['equipment_receipt']
    assert rec['state']['target_debuff_count']==3
    assert rec['reviewed_debuff_evidence']['target_debuff_count_lower_bound']==dict(minimum=1,buff_ids=[buff[-1]],after_occurrence=3)
    assert rec['applied_effects']['damage_bonus_percent']==9


@pytest.mark.parametrize('kind',['gear','core'])
@pytest.mark.parametrize('transition',['remove','other_target','expire'])
def test_reviewed_debuff_snapshot_is_local(kind,transition):
    from test_team_equipment import gear, receipt as gear_receipt
    from test_team_phenomena import load as core_load, receipt as core_receipt
    if kind=='gear':
        first=gear(w=5110161);rec=gear_receipt(6,h=4,fixed_damage_triggered=False);channel='equipment_receipt'
    else:
        first=core_load(1,1,[40010130]);rec=core_receipt(6,4,own={'1':{},'2':{}});channel='phenomenon_receipt'
    rec['derive_observed']=True
    es=[first,start(2),grant(MOVEMENT[0]),h(4,1,10150101)]
    if transition=='other_target':
        es[2]['recipient_id']=98
        es.append(rec|{'occurrence':5})
        with pytest.raises(ValueError):run(es,[m(1,1015),m(2,1017)])
        return
    if transition=='remove':es.append(e(5,'observe_remove',recipient_id=99,buff_id=253201))
    else:es.append(e(5,'confirmed_duration_batch',buffs=[dict(recipient_id=99,buff_id=253201,remaining_before=2,elapsed=2)]))
    es.append(rec)
    es.append(h(7,1,10150101))
    second=deepcopy(rec);second.update(occurrence=8,hit_occurrence=7)
    es.append(second)
    ms=[m(1,1015),m(2,1017)]
    with pytest.raises(ValueError):run(es,ms)
    second['state']['target_movement_debuff']=False
    rows=run(es,ms)['hits']
    assert rows[0][channel]['state']['target_movement_debuff'] is True
    assert rows[0][channel]['reviewed_debuff_evidence']['target_movement_debuff']['after_occurrence']==3
    assert rows[1][channel]['state']['target_movement_debuff'] is False
    assert 'reviewed_debuff_evidence' not in rows[1][channel]


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('buff',[BUFFS[0],MOVEMENT[1]])
def test_equipment_and_core_search_shared_evidence(multi,buff):
    from test_team_equipment import gear, receipt as gear_receipt
    from test_team_phenomena import load as core_load, receipt as core_receipt
    defense=buff in BUFFS;did=1038 if defense else 1015;sid=did*10000+101
    field='target_defense_debuff' if defense else 'target_movement_debuff'
    hit=no_numbers(h(1,1,sid))
    eq=gear_receipt(2,h=1,**({} if defense else {'fixed_damage_triggered':False}))|dict(derive_observed=True)
    core=core_receipt(3,1,own={'1':{},'2':{}})|dict(derive_observed=True)
    hit['hit_observations']=[no_numbers(x,'unit_id','hit_occurrence') for x in (eq,core)]
    args=single(did,0,sid,[hit]);args.update(members=[m(1,did),m(2,buff[0],buff[1])],events=[
        gear(w=5104321 if defense else 5110161),core_load(2,1,[40010030 if defense else 40010130]),init(3,1,[(sid,0)]),start(4),grant(buff,5)])
    original=deepcopy(args);out=search(args,multi)
    assert args==original and out['ranked_orders']==1
    manual=deepcopy(args)
    for obs in manual['actions'][0]['events'][0]['hit_observations']:
        obs.pop('derive_observed');obs['state'][field]=True
    assert search(manual,multi)['branches'][0]['modeled_delta']==out['branches'][0]['modeled_delta']
    if multi:
        replay=run(out['best_replay_events'],args['members'])['hits'][0]
        assert replay['equipment_receipt']['reviewed_debuff_evidence'][field]==replay['phenomenon_receipt']['reviewed_debuff_evidence'][field]
        assert replay['equipment_receipt']['applied_effects']['damage_bonus_percent']==10
        assert replay['phenomenon_receipt']['applied_effects']['damage_bonus_percent']==5


@pytest.mark.parametrize('buff',[BUFFS[0],MOVEMENT[0]])
def test_callback_equipment_uses_own_debuff_snapshot(buff):
    from test_combat_typed_callback_sequence import observed, NAGANT
    from test_combat_callback_equipment import PROJECTION, gear_context, GEAR_STATE
    from test_observed_summon_callbacks import LOTTA
    from test_team_equipment import gear
    defense=buff in BUFFS
    field='target_defense_debuff' if defense else 'target_movement_debuff'
    ctx=gear_context(state=GEAR_STATE|({} if defense else {'fixed_damage_triggered':False}))
    ctx['equipment']['derive_observed']=True
    cb=observed(4,active_buff_context=PROJECTION.copy(),callback_effect_context=ctx)
    ms=[NAGANT,LOTTA,m(3,buff[0],buff[1])]
    es=[gear(w=5104321 if defense else 5110161),start(2),dict(grant(buff),source_unit_id=3),cb]
    rec=run(es,ms)['observed_callback_attacks'][0]['callback_effect_receipt']['equipment_receipt']
    assert rec['reviewed_debuff_evidence'][field]==dict(buff_ids=[buff[-1]],after_occurrence=3)
    assert rec['applied_effects']['damage_bonus_percent']==10
    with pytest.raises(ValueError,match='장비 타격 상태 필드 불일치'):
        run(es[:-1]+[e(4,'observe_remove',recipient_id=99,buff_id=buff[-1]),dict(cb,occurrence=5)],ms)
