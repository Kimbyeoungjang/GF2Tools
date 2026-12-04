"""Opt-in reviewed key predicates on immutable, fresh observation snapshots."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.registry import OBSERVED_KEY_PREDICATES
from gfl2tool.services.combat_key_catalog import KEY_CATALOG
from test_team_survival import e, m, start, run, ally
from test_team_keys import load, confirm
from test_team_resources import h, init
from test_combat_enemy_conditions import enemy
from test_combat_enemy_state import update
from test_team_stability import gauge
from test_batch_search import single, no_numbers
from test_combat_buff_search import run as search

# Independent expected effects, not computed from the new mapping.
CASES=[(901026,1022,102609071,'damage_bonus_percent',7),
       (901035,1022,100509071,'damage_bonus_percent',10),
       (901037,1022,103709072,'damage_bonus_percent',7),
       (200904,1009,100909021,'attack_buff_percent',10),
       (203705,1037,103709031,'damage_bonus_percent',15),
       (921041,1041,104109081,'damage_bonus_percent',10),
       (921050,1050,105009085,'damage_bonus_percent',45),
       (205602,1056,105609022,'damage_bonus_percent',7),
       (901065,1022,106509072,'damage_bonus_percent',10),
       (901070,1022,10700907,'damage_bonus_percent',10),
       (901082,1022,1082090711,'damage_bonus_percent',10),
       (207605,1076,1076090511,'damage_bonus_percent',10)]


def predicate_receipt(n,kid,bid,hit,**kw):
    return confirm(n,1,hit,{f'{kid}:{bid}':None},**kw)|dict(derive_observed=True)


def observations(kid,active):
    # Zero and break deliberately independent, including recovered-but-broken.
    if kid==901026:
        return [gauge(3,1,5),gauge(4,99,4 if active else 5)]
    if kid in (901035,205602,921050):
        return [gauge(3,99,3 if active else 0)|dict(broken=active)]
    if kid==921041:
        return [gauge(3,99,1 if active else 0)|dict(broken=not active)]
    if kid==901037:
        return [enemy(3,999 if active else 1000)]
    if kid==901065:
        return [enemy(3) | dict(shield=1 if active else 0)]
    if kid==901070:
        return [ally(3,1,500,maximum=800),enemy(4,501 if active else 500)]
    if kid in (901082,207605):
        return [ally(3,1,500,shield=1 if active else 0)]
    if kid==200904:
        return [ally(3,1,801 if active else 800,maximum=1000)]
    return [ally(3,1,1000 if active else 999,maximum=1000)]


def stream(kid,did,bid,rank,active):
    hit=h(5,1,did*10000+101,rank)
    if kid==921050:hit['hit']['element']='water'
    if kid in (901065,207605):hit['hit']['element']='ice'
    if kid==901082:hit['hit']['element']='fire'
    return [load(1,1,kid),start(2),*observations(kid,active),hit,predicate_receipt(6,kid,bid,5)]


@pytest.mark.parametrize('kid,did,bid,channel,amount',CASES)
@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('active',[False,True])
def test_rank_predicate_matches_manual(kid,did,bid,channel,amount,rank,active):
    es=stream(kid,did,bid,rank,active); original=deepcopy(es)
    result=run(es,[m(1,did,rank)]);rec=result['hits'][0]['key_receipt']
    assert result['team_key_loadouts'][1]['observed_predicate_effects']=={f'{kid}:{bid}':OBSERVED_KEY_PREDICATES[kid][1]}
    assert rec['applied_effects']==({channel:amount} if active else {})
    proof=rec['derived_confirmations'][0]
    assert proof['active'] is active and not proof['runtime_activation_confirmed']
    manual=deepcopy(es);manual[-1]['confirmations'][f'{kid}:{bid}']=active
    other=run(manual,[m(1,did,rank)])
    assert result['expected_total']==other['expected_total'] and es==original
    assert 'derived_confirmations' not in other['hits'][0]['key_receipt']


@pytest.mark.parametrize('kid,did,bid,channel,amount',CASES)
@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('active',[False,True])
def test_rank_predicate_search(kid,did,bid,channel,amount,multi,active):
    es=stream(kid,did,bid,0,active);sid=es[-2]['hit']['selection']['skill_id']
    hit=no_numbers(es[-2]);hit['hit_observations']=[no_numbers(es[-1],'unit_id','hit_occurrence')]
    args=single(did,0,sid,[hit]);args['events']=[init(1,1,[(sid,0)],keys=[kid]),load(2,1,kid),start(3)]
    args['events'] += [dict(x,occurrence=i) for i,x in enumerate(observations(kid,active),4)]
    original=deepcopy(args);out=search(args,multi)
    assert out['ranked_orders']==1 and args==original
    expect=run(es,[m(1,did)])['expected_total']
    assert out['branches'][0]['modeled_delta']==expect
    assert out['branches'][0]['snapshot']['key_predicate_receipts'][0]['derived_confirmations'][0]['active'] is active


@pytest.mark.parametrize('kid,did,bid,channel,amount',CASES)
def test_unknown_is_not_false(kid,did,bid,channel,amount):
    es=stream(kid,did,bid,0,True)
    with pytest.raises(ValueError,match='타격 직전 관측 없음'):run(es[:2]+es[-2:],[m(1,did)])
    es[-1].pop('derive_observed')
    with pytest.raises(ValueError,match='derive_observed'):run(es,[m(1,did)])


@pytest.mark.parametrize('kid,did,bid,channel,amount',[c for c in CASES if c[0] in (901026,901035,901037,921041,921050,205602)])
def test_old_target_observation_is_not_reused(kid,did,bid,channel,amount):
    es=stream(kid,did,bid,0,True)
    another=deepcopy(es[-2]);another['occurrence']=7
    r=predicate_receipt(8,kid,bid,7)
    with pytest.raises(ValueError,match='타격 직전 관측 없음'):run(es+[another,r],[m(1,did)])
    # Refresh with identical value after an intervening attack. For the
    # relative stability case, both source and target need fresh observations.
    fresh=[]
    for obs in observations(kid,True):
        n=7+len(fresh)
        if obs['event']=='enemy_state_start':fresh.append(update(n,99,obs['hp'],0))
        else:fresh.append(e(n,'stability_observed',target_id=obs['target_id'],current_after=obs['current'],broken_after=obs['broken']))
    another['occurrence']=7+len(fresh);r.update(occurrence=another['occurrence']+1,hit_occurrence=another['occurrence'])
    out=run(es+fresh+[another,r],[m(1,did)])
    assert [x['key_receipt']['applied_effects'] for x in out['hits']]==[{channel:amount}]*2


@pytest.mark.parametrize('kid,did,bid,channel,amount',[c for c in CASES if c[0] in (901035,901037,921041,921050,205602)])
def test_delayed_receipt_uses_pre_hit_snapshot(kid,did,bid,channel,amount):
    es=stream(kid,did,bid,0,True)
    if kid==901037:change=update(6,99,1000,0)
    else:
        obs=observations(kid,False)[0]
        change=e(6,'stability_observed',target_id=99,current_after=obs['current'],broken_after=obs['broken'])
    es[-1]['occurrence']=7
    second=deepcopy(es[-2]);second['occurrence']=8
    out=run(es[:-1]+[change,es[-1],second,predicate_receipt(9,kid,bid,8)],[m(1,did)])
    assert [x['key_receipt']['applied_effects'] for x in out['hits']]==[{channel:amount},{}]


def test_water_only_false_without_gauge():
    es=stream(921050,1050,105009085,0,True);es[-2]['hit']['element']='physical'
    out=run(es[:2]+es[-2:],[m(1,1050)])
    assert out['hits'][0]['key_receipt']['derived_confirmations'][0]['observed_inputs']=={'element':'physical'}
    assert out['hits'][0]['key_receipt']['applied_effects']=={}


def test_exact_ratio_no_rounding_and_target_fullness_does_not_require_permille():
    es=stream(200904,1009,100909021,0,True);es[2].update(hp=5,max_hp=6)
    rec=run(es,[m(1,1009)])['hits'][0]['key_receipt']
    assert rec['applied_effects']=={'attack_buff_percent':10}
    assert 'hp_permille' not in rec['guard_state']
    assert rec['derived_confirmations'][0]['observed_inputs']=={'self_hp':5,'self_max_hp':6}
    es[-1]['guard_state']['hp_permille']=833
    with pytest.raises(ValueError,match='관측과 키 입력 불일치'):run(es,[m(1,1009)])
    es=stream(901037,1022,103709072,0,True);es[2].update(hp=2,max_hp=3)
    assert run(es,[m(1,1022)])['hits'][0]['key_receipt']['applied_effects']=={'damage_bonus_percent':7}


def test_unreviewed_null_and_manual_override_compatibility():
    es=stream(901035,1022,100509071,0,True)
    es[0]['key_ids'].append(901027);es[-1]['confirmations']['901027:10270907']=None
    with pytest.raises(ValueError):run(es,[m(1,1022)])
    es[-1]['confirmations']['901027:10270907']=False
    es[-1]['confirmations']['901035:100509071']=False
    assert run(es,[m(1,1022)])['hits'][0]['key_receipt']['applied_effects']=={}


def test_no_change_stability_refresh_requires_preceding_attack():
    es=[start(),gauge(2),e(3,'stability_observed',target_id=99,current_after=8,broken_after=False)]
    with pytest.raises(ValueError,match='변화 없는'):run(es,[m(1,1022)])


def test_hit_on_other_target_does_not_stale_gauge():
    es=stream(901035,1022,100509071,0,True)
    other=h(4,2,10220101,target=98)
    out=run(es[:3]+[other]+es[3:],[m(1,1022),m(2,1022)])
    assert out['hits'][1]['key_receipt']['applied_effects']=={'damage_bonus_percent':10}


@pytest.mark.parametrize('multi',[False,True])
def test_order_uses_path_local_gauge(multi):
    from test_team_search import action, config
    def build(name,unit,sid,command,key=None):
        hit=no_numbers(h(1,unit,sid))
        hit['hit_observations']=[dict(event='stability_hit',command_index=command,current_after=0,broken_after=True)]
        if key:hit['hit_observations'].append(no_numbers(predicate_receipt(2,*key,1),'unit_id','hit_occurrence'))
        a=action(name,unit,cost=0,cooldown=0,events=[hit]);a['candidate']['skill_id']=sid
        return a
    actions=[build('lotta',1,10410101,1,(921041,104109081)),build('peritya',2,10210701,1)]
    args=config(actions,2,2);args.update(members=[m(1,1041),m(2,1021)],events=[init(1,1,[(10410101,0)],keys=[921041]),init(2,2,[(10210701,0)]),load(3,1,921041),start(4),gauge(5,99,2)])
    original=deepcopy(args);out=search(args,multi)
    from test_combat_buff_search import leaves
    paths=leaves(out,multi)
    assert out['ranked_orders']==2 and args==original
    assert paths['lotta','peritya']['modeled_delta']['after']>paths['peritya','lotta']['modeled_delta']['after']
    assert all(r['snapshot']['stability' if multi else 'stability_states'][99]['current']==0 for r in paths.values())
    for order, expected in [(('lotta','peritya'),True),(('peritya','lotta'),False)]:
        assert paths[order]['snapshot']['key_predicate_receipts'][0]['derived_confirmations'][0]['active'] is expected


def test_observed_callback_uses_own_pre_hit_snapshot_and_freshness():
    from test_combat_callback_equipment import context
    from test_summon_callback_components import CASES, observed
    from test_observed_summon_callbacks import LOTTA, replay, turn
    from test_team_sequence import regular
    did,rank,bid,sid,_=CASES[0]
    ms=[m(1,did,rank),LOTTA]
    ctx=context(callback_effect_context=dict(confirmed_no_overlap=True,keys=dict(confirmations={'901035:100509071':None},guard_state={},derive_observed=True)))
    es=[load(1,1,901035),turn(2),gauge(3,9,2)|dict(broken=False),regular(4,u=2),observed(6,trigger_hit=4,buff_id=bid,skill_id=sid,**ctx)]
    # The trigger hit already happened; its previous gauge is not the
    # callback gauge. Explicitly observe the resulting break first.
    with pytest.raises(ValueError,match='타격 직전 관측 없음'):replay(es,ms)
    es.insert(4,e(5,'stability_observed',target_id=9,current_after=0,broken_after=True))
    out=replay(es,ms);row=out['observed_callback_attacks'][0]['callback_effect_receipt']['key_receipt']
    assert row['applied_effects']=={'damage_bonus_percent':10}
    assert row['derived_confirmations'][0]['observed_inputs']=={'target_broken':True}
    assert out['observed_callback_attacks'][0]['callback_effect_receipt']['ranking_included'] is False


@pytest.mark.parametrize('kid,did,bid,allowed',[
    (901065,1022,106509072,('fire','ice','acid','electric','water')),
    (901082,1022,1082090711,('fire',)),
    (207605,1076,1076090511,('ice','fire')),
])
@pytest.mark.parametrize('element',['physical','fire','ice','acid','electric','water'])
def test_shield_element_gate(kid,did,bid,allowed,element):
    es=stream(kid,did,bid,0,True);es[-2]['hit']['element']=element
    rec=run(es,[m(1,did)])['hits'][0]['key_receipt']
    assert rec['applied_effects']==({'damage_bonus_percent':10} if element in allowed else {})
    if element not in allowed:
        # A known incompatible element is enough to reject the conjunction.
        rec=run(es[:2]+es[-2:],[m(1,did)])['hits'][0]['key_receipt']
        assert rec['derived_confirmations'][0]['observed_inputs']=={'element':element}


@pytest.mark.parametrize('kid,bid',[(901065,106509072),(901070,10700907)])
def test_enemy_hp_shield_freshness_and_delayed_receipt(kid,bid):
    es=stream(kid,1022,bid,0,True)
    another=deepcopy(es[-2]);another['occurrence']=8
    with pytest.raises(ValueError,match='타격 직전 관측 없음'):
        run(es+[another,predicate_receipt(9,kid,bid,8)],[m(1,1022)])
    # Update after the first hit but before its receipt. Old receipt must use
    # its original snapshot, while the next hit uses the updated observation.
    es[-1]['occurrence']=7
    refresh=update(6,99,500,0)
    out=run(es[:-1]+[refresh,es[-1],another,predicate_receipt(9,kid,bid,8)],[m(1,1022)])
    assert [r['key_receipt']['applied_effects'] for r in out['hits']]==[{'damage_bonus_percent':10},{}]


@pytest.mark.parametrize('kid,did,bid',[(901082,1022,1082090711),(207605,1076,1076090511)])
def test_self_shield_consumed_between_hits(kid,did,bid):
    es=stream(kid,did,bid,0,True)
    another=deepcopy(es[-2]);another['occurrence']=8
    es[-1]['occurrence']=7
    out=run(es[:-1]+[e(6,'ally_damage_observed',unit_id=1,hp_lost=0,shield_consumed=1),es[-1],another,predicate_receipt(9,kid,bid,8)],[m(1,did)])
    assert [r['key_receipt']['applied_effects'] for r in out['hits']]==[{'damage_bonus_percent':10},{}]


@pytest.mark.parametrize('own,target,expected',[(500,500,False),(500,499,False),(500,501,True),('500.001','500.002',True)])
def test_absolute_current_hp_not_ratio(own,target,expected):
    es=stream(901070,1022,10700907,0,True)
    es[2].update(hp=own,max_hp=600);es[3].update(hp=target,max_hp=10000)
    rec=run(es,[m(1,1022)])['hits'][0]['key_receipt']
    assert rec['derived_confirmations'][0]['active'] is expected


@pytest.mark.parametrize('kid,did,bid,hp,maximum,active',[
    (200904,1009,100909021,4,5,False),(200904,1009,100909021,4001,5000,True),
    (200904,1009,100909021,3999,5000,False),(203705,1037,103709031,9999,10000,False),
    (203705,1037,103709031,'999.999','999.999',True),
])
def test_exact_self_hp_boundary(kid,did,bid,hp,maximum,active):
    es=stream(kid,did,bid,0,True);es[2].update(hp=hp,max_hp=maximum)
    rec=run(es,[m(1,did)])['hits'][0]['key_receipt']
    assert rec['derived_confirmations'][0]['active'] is active


def test_enemy_shield_condition_never_uses_self_shield():
    es=stream(901065,1022,106509072,0,False)
    es.insert(3,ally(4,1,500,shield=100))
    assert run(es,[m(1,1022)])['hits'][0]['key_receipt']['applied_effects']=={}
    es=stream(901082,1022,1082090711,0,False)
    es.insert(3,enemy(4)|dict(shield=100))
    assert run(es,[m(1,1022)])['hits'][0]['key_receipt']['applied_effects']=={}


@pytest.mark.parametrize('multi',[False,True])
def test_order_uses_path_local_enemy_shield(multi):
    from test_team_search import action,config
    from test_combat_buff_search import leaves
    a=no_numbers(h(1,1,10220101));a['hit']['element']='ice'
    a['hit_observations']=[no_numbers(predicate_receipt(2,901065,106509072,1),'unit_id','hit_occurrence'),
                           dict(event='enemy_hit_observed',target_id=99,hp_lost=0,shield_consumed=0)]
    b=no_numbers(h(1,2,10220101))
    # This synthetic path explicitly observes shield removal by B. A deals
    # no observed state loss, so both orderings remain valid.
    b['hit_observations']=[dict(event='enemy_hit_observed',target_id=99,hp_lost=0,shield_consumed=100)]
    actions=[action('shield_key',1,cost=0,cooldown=0,events=[a]),action('shield_break',2,cost=0,cooldown=0,events=[b])]
    for x in actions:x['candidate']['skill_id']=10220101
    args=config(actions,2,2);args.update(members=[m(1,1022),m(2,1022)],events=[init(1,1,[(10220101,0)],keys=[901065]),init(2,2,[(10220101,0)]),load(3,1,901065),start(4),enemy(5)|dict(shield=100)])
    original=deepcopy(args);out=search(args,multi);paths=leaves(out,multi)
    assert args==original and out['ranked_orders']==2
    for order,active in [(('shield_key','shield_break'),True),(('shield_break','shield_key'),False)]:
        snap=paths[order]['snapshot']
        assert snap['key_predicate_receipts'][0]['derived_confirmations'][0]['active'] is active
        assert snap['enemy_survival_states'][99]['shield']==0
        assert snap['enemy_state_freshness'][99]['fresh'] is True
    assert paths['shield_key','shield_break']['modeled_delta']['after'] > paths['shield_break','shield_key']['modeled_delta']['after']


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('error',['wrong_target','over_consumption','double_observation','negative'])
def test_invalid_search_enemy_observations(multi,error):
    from test_team_search import action,config
    hit=no_numbers(h(1,1,10220101))
    observed=dict(event='enemy_hit_observed',target_id=99,hp_lost=0,shield_consumed=100)
    hit['hit_observations']=[observed]
    if error=='wrong_target': observed['target_id']=98
    elif error=='over_consumption': observed['shield_consumed']=101
    elif error=='negative': observed['hp_lost']=-1
    else: hit['hit_observations'].append(deepcopy(observed))
    a=action('attack',1,cost=0,cooldown=0,events=[hit]);a['candidate']['skill_id']=10220101
    args=config([a],1,1);args.update(members=[m(1,1022)],events=[init(1,1,[(10220101,0)]),start(2),enemy(3)|dict(shield=100),enemy(4,target=98)|dict(shield=100)])
    if error in ('double_observation','negative'):
        with pytest.raises(ValueError):search(args,multi)
    else:
        out=search(args,multi)
        assert out['ranked_orders']==0


def test_enemy_state_freshness_does_not_infer_loss():
    es=[start(),enemy(2)|dict(shield=100),h(3,1,10220101)]
    out=run(es,[m(1,1022)])
    assert out['enemy_survival_states'][99]['shield']==100
    assert out['enemy_state_freshness'][99]==dict(last_observation=2,last_attack=3,fresh=False)
    out=run(es+[e(4,'enemy_hit_observed',target_id=99,trigger_hit=3,hp_lost=0,shield_consumed=100)],[m(1,1022)])
    assert out['enemy_survival_states'][99]['shield']==0
    assert out['enemy_state_freshness'][99]==dict(last_observation=4,last_attack=3,fresh=True)
    assert out['expected_total']==run(es,[m(1,1022)])['expected_total']

# RC201 explicit guard projections. No status/geometry inference is implied.
GUARD_CASES = [
    (901027,1022,10270907,'out_of_turn',True,{'damage_bonus_percent':7}),
    (901073,1022,107309071,'melee',True,{'damage_bonus_percent':10}),
    (202605,1026,102609041,'target_defense_debuff',True,{'crit_rate_bonus_pp':10,'crit_damage_bonus_pp':10}),
    (203804,1038,103809041,'target_defense_debuff',True,{'crit_rate_bonus_pp':15}),
    (921038,1038,103809082,'target_defense_debuff',True,{'damage_bonus_percent':10}),
    (205001,1050,105009011,'target_water_debuff',True,{'damage_bonus_percent':10}),
    (208304,1083,108309041,'target_boss',False,{'damage_bonus_percent':30}),
]

@pytest.mark.parametrize('kid,did,bid,field,trigger,effects',GUARD_CASES)
@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('active',[False,True])
def test_explicit_guard_derivation(kid,did,bid,field,trigger,effects,rank,active):
    observed = trigger if active else not trigger
    es=[load(1,1,kid),start(2),h(3,1,did*10000+101,rank),predicate_receipt(4,kid,bid,3,**{field:observed})]
    result=run(es,[m(1,did,rank)])
    rec=result['hits'][0]['key_receipt']
    assert rec['applied_effects']==(effects if active else {})
    assert rec['derived_confirmations'][0]['observed_inputs']=={field:observed}
    assert rec['derived_confirmations'][0]['active'] is active
    manual=deepcopy(es);manual[-1]['confirmations'][f'{kid}:{bid}']=active
    assert run(manual,[m(1,did,rank)])['expected_total']==result['expected_total']


@pytest.mark.parametrize('kid,did,bid,field,trigger,effects',GUARD_CASES)
@pytest.mark.parametrize('bad',[None,0,1,'true'])
def test_guard_missing_or_not_boolean(kid,did,bid,field,trigger,effects,bad):
    guards={} if bad is None else {field:bad}
    es=[load(1,1,kid),start(2),h(3,1,did*10000+101),predicate_receipt(4,kid,bid,3,**guards)]
    with pytest.raises(ValueError):run(es,[m(1,did)])


@pytest.mark.parametrize('kid,did,bid,field,trigger,effects',GUARD_CASES)
@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('active',[False,True])
def test_guard_search(kid,did,bid,field,trigger,effects,multi,active):
    sid=did*10000+101
    hit=no_numbers(h(1,1,sid))
    hit['hit_observations']=[no_numbers(predicate_receipt(2,kid,bid,1,**{field:trigger if active else not trigger}),'unit_id','hit_occurrence')]
    args=single(did,0,sid,[hit]);args['events']=[init(1,1,[(sid,0)],keys=[kid]),load(2,1,kid),start(3)]
    original=deepcopy(args);out=search(args,multi)
    assert out['ranked_orders']==1 and args==original
    proof=out['branches'][0]['snapshot']['key_predicate_receipts'][0]['derived_confirmations'][0]
    assert proof['active'] is active


@pytest.mark.parametrize('kid,bid,category,amount',[(901051,105109072,3,20),(901062,106209071,5,10)])
@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('sid,actual',[(10220101,3),(10220701,5)])
def test_source_skill_category_predicate(kid,bid,category,amount,rank,sid,actual):
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    from gfl2tool.services.doll_combat.skill_sources import raw_skill_source
    sid=next(r["skill_id"] for r in _rank_catalog()[0][1022,rank] if raw_skill_source(r["skill_id"])["field5"]==actual)
    es=[load(1,1,kid),start(2),h(3,1,sid,rank),predicate_receipt(4,kid,bid,3)]
    out=run(es,[m(1,1022,rank)])
    rec=out['hits'][0]['key_receipt'];active=actual==category
    assert rec['applied_effects']==({'damage_bonus_percent':amount} if active else {})
    assert rec['derived_confirmations'][0]['observed_inputs']=={'skill_id':sid,'source_skill_category':actual}
    manual=deepcopy(es);manual[-1]['confirmations'][f'{kid}:{bid}']=active
    assert run(manual,[m(1,1022,rank)])['expected_total']==out['expected_total']


@pytest.mark.parametrize('kid,bid,category',[(901051,105109072,3),(901062,106209071,5)])
@pytest.mark.parametrize('sid,actual',[(10220101,3),(10220701,5)])
@pytest.mark.parametrize('multi',[False,True])
def test_source_skill_category_search(kid,bid,category,sid,actual,multi):
    hit=no_numbers(h(1,1,sid));hit['hit_observations']=[no_numbers(predicate_receipt(2,kid,bid,1),'unit_id','hit_occurrence')]
    args=single(1022,0,sid,[hit]);args['events']=[init(1,1,[(sid,0)],keys=[kid]),load(2,1,kid),start(3)]
    out=search(args,multi)
    assert out['ranked_orders']==1
    assert out['branches'][0]['snapshot']['key_predicate_receipts'][0]['derived_confirmations'][0]['active'] is (actual==category)


def test_source_skill_category_unknown_is_not_false():
    from gfl2tool.services.doll_combat.team_keys import _observed_predicate
    with pytest.raises(ValueError,match='타격 직전 관측 없음'):
        _observed_predicate('basic_attack',{},dict(element='physical'))


def test_source_skill_categories_cover_rank_catalog():
    from gfl2tool.services.doll_combat.skill_sources import raw_skill_source
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    grades,_=_rank_catalog()
    assert all(type(raw_skill_source(r['skill_id'])['field5']) is int for rows in grades.values() for r in rows)
    assert all(raw_skill_source(r['skill_id'])['field5']==3 for rows in grades.values() for r in rows if r['position']==1)


from test_combat_variant_casts import CASES as CATEGORY_VARIANT_CASES, stream as variant_stream

@pytest.mark.parametrize('did,rank,record,source,variant,raw_before,raw_after',CATEGORY_VARIANT_CASES)
@pytest.mark.parametrize('kid,bid,category',[(901051,105109072,3),(901062,106209071,5)])
def test_variant_skill_category_uses_actual_skill(did,rank,record,source,variant,raw_before,raw_after,kid,bid,category):
    from gfl2tool.services.doll_combat.skill_sources import raw_skill_source
    es=variant_stream(did,rank,record,source,variant)
    es[0]['key_ids']=[kid]
    es.insert(1,load(2,1,kid))
    for n,event in enumerate(es,1):event['occurrence']=n
    es[-1].update(cast_occurrence=4,cast_hit_ids=[5])
    es.append(predicate_receipt(7,kid,bid,5))
    out=run(es,[m(1,did,rank)])
    proof=out['hits'][0]['key_receipt']['derived_confirmations'][0]
    actual=raw_skill_source(variant)['field5']
    assert proof['observed_inputs']=={'skill_id':variant,'source_skill_category':actual}
    assert proof['active'] is (actual==category)
    manual=deepcopy(es);manual[-1]['confirmations'][f'{kid}:{bid}']=actual==category
    assert run(manual,[m(1,did,rank)])['expected_total']==out['expected_total']
