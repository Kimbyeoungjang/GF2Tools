from copy import deepcopy
from decimal import Decimal
import pytest

from gf2_account_import.doll_growth_catalog import core_models
from gfl2tool.services.combat_phenomenon_capture import project_phenomenon_stages
from gfl2tool.services.phenomenon_reference import FACTORS
from gfl2tool.services.doll_combat.team_phenomena import TeamPhenomena
from test_team_survival import e, m, start, run, hit, ally, REV


def load(n,u,ids):
    return e(n,'team_phenomenon_loadout',unit_id=u,active_skill_ids=ids)


def receipt(n,h,u=1,state=None,own=None,receipts=None):
    return e(n,'team_phenomenon_hit',unit_id=u,hit_occurrence=h,state=state or {},
             own_states=own or {'1':{}},receipts=receipts or [],confirmed_no_overlap=True)


def aura(sid,providers,stacks=1,**state):
    return dict(recipient='1',skill_id=sid,providers=providers,stacks=stacks,state=state)


def stage_ids(core):
    return project_phenomenon_stages(revision=REV,core_model_id=core,core_level=60,
                                     factor_levels=dict.fromkeys(FACTORS,999))['projected_active_skill_ids']


@pytest.mark.parametrize('d,core',list(core_models().items()))
def test_all_core_owner_stages(d,core):
    ledger=TeamPhenomena(REV,{1:m(1,d)})
    ids=stage_ids(core)
    assert len(ids)==6
    assert ledger.apply(load(1,1,ids),0,{},None)['active_skill_ids']==ids
    for sid in set(stage_ids(29)+stage_ids(5))-set(ids):
        with pytest.raises(ValueError):
            TeamPhenomena(REV,{1:m(1,d)}).apply(load(1,1,[sid]),0,{},None)


@pytest.mark.parametrize('providers,stacks,bonus', [(['2'],1,4),(['2','3'],2,7),(['2','3','4'],3,9)])
def test_damage_and_diminishing_aura(providers,stacks,bonus):
    es=[load(1,1,[40000010,40000020,40020010]),load(2,2,[40000080]),load(3,3,[40000080]),load(4,4,[40000080]),start(5),
        e(6,'stability_start',target_id=99,maximum=10,current=0,broken=True),hit(7,1),
        receipt(8,7,state={'hit_target_count':1},own={str(i):{} for i in range(1,5)},receipts=[aura(40000080,providers,stacks)])]
    original=deepcopy(es)
    out=run(es,[m(1,1022),m(2,1023),m(3,1024),m(4,1026)])
    row=out['hits'][0]
    assert row['phenomenon_receipt']['applied_effects']['damage_bonus_percent']==22+bonus
    assert row['before']['expected_damage']==Decimal(880)*(100+22+bonus)/100
    assert row['before']==row['after'] and es==original
    assert row['phenomenon_receipt']['support']['members']['1']['own'][0]['percent']==8


def test_observation_snapshot_not_later_state():
    es=[load(1,1,[40000010]),start(2),e(3,'stability_start',target_id=99,maximum=10,current=0,broken=True),hit(4,1),
        e(5,'stability_observed',target_id=99,current_after=3,broken_after=False),receipt(6,4),hit(7,1),receipt(8,7)]
    out=run(es,[m(1,1022)])
    assert [r['phenomenon_receipt']['state']['target_stability_broken'] for r in out['hits']]==[True,False]
    assert [r['before']['expected_damage'] for r in out['hits']]==[968,880]


def test_defense_ignore_and_off_element():
    h=hit(5,1); h['hit']['target_base_defense']=500
    es=[load(1,1,[]),load(2,2,[40010220]),load(3,3,[40010170]),start(4),h,
        receipt(6,5,own={'1':{},'2':{},'3':{}},receipts=[aura(40010220,['2'],physical_unit=True),aura(40010170,['3'],3)])]
    row=run(es,[m(1,1022),m(2,1054),m(3,1023)])['hits'][0]
    assert row['combined_adjusted_base_defense']==475
    assert row['phenomenon_receipt']['applied_effects']['damage_bonus_percent']==0
    assert row['phenomenon_receipt']['unapplied_receipts'][0]['percent']==3


@pytest.mark.parametrize('change',['wrong_owner','duplicate','missing','late','overlap','extra_state','dead_provider','wrong_target','wrong_provider','bad_stacks'])
def test_invalid_receipts(change):
    es=[load(1,1,[40000020]),load(2,2,[40000080]),start(3),hit(4,1),receipt(5,4,state={'hit_target_count':1},own={'1':{},'2':{}},receipts=[aura(40000080,['2'])])]
    if change=='wrong_owner': es[0]['active_skill_ids']=[40000080]
    elif change=='duplicate': es.append(deepcopy(es[-1]))
    elif change=='missing': es.pop()
    elif change=='late': es.insert(4,es.pop(1))
    elif change=='overlap': es[-1]['confirmed_no_overlap']=False
    elif change=='extra_state': es[-1]['state']['element']='physical'
    elif change=='dead_provider': es.insert(3,ally(4,2,hp=0)); es[-1]['own_states']={'1':{}}; es[-1]['hit_occurrence']=5
    elif change=='wrong_target': es[-1]['unit_id']=2
    elif change=='wrong_provider': es[-1]['receipts'][0]['providers']=['1']
    elif change=='bad_stacks': es[-1]['receipts'][0]['stacks']=2
    for n,row in enumerate(es,1): row['occurrence']=n
    with pytest.raises(ValueError): run(es,[m(1,1022),m(2,1023)])


def test_critical_event_limits_and_duplicate():
    # Test the event ledger independently of unrelated doll skill selection.
    ledger=TeamPhenomena(REV,{1:m(1,1032)})
    from gfl2tool.services.doll_combat.team_survival import TeamSurvival
    survival=TeamSurvival(REV,ledger.roster)
    ledger.apply(load(1,1,[40000070]),0,{},survival)
    origins={n:dict(turn=1 if n<4 else 2,hit={'attacker_id':1,'target_id':99}) for n in range(2,5)}
    def trigger(n,h,t):
        return ledger.apply(e(n,'team_phenomenon_event',unit_id=1,skill_id=40000070,target_id=99,hit_occurrence=h,critical_confirmed=True),t,origins,survival)
    assert trigger(5,2,1)['nominal_amount']==3
    assert trigger(6,3,1)['nominal_amount']==3
    with pytest.raises(ValueError): trigger(7,3,1)
    assert trigger(8,4,2)['nominal_amount']==3


def test_lethal_heal_nominal_only():
    es=[load(1,1,[40010150]),start(2),ally(3,2,hp=10),e(4,'team_phenomenon_event',unit_id=1,skill_id=40010150,target_id=2,lethal_prevention_confirmed=True),e(5,'team_phenomenon_event',unit_id=1,skill_id=40010150,target_id=2,lethal_prevention_confirmed=True)]
    out=run(es,[m(1,1028),m(2,1022)])
    assert [r['nominal_amount'] for r in out['team_phenomenon_event_receipts']]==[240,0]
    assert out['ally_survival_states'][2]['hp']==10
    assert out['expected_total']==dict(before=0,after=0)


@pytest.mark.parametrize('kid,doll,element,state,damage,ignore',[
    (901040,1022,'physical',{'support_attack':True},10,0),
    (206903,1069,'fire',{},7,0),
    (207102,1071,'acid',{},7,0),
    (208001,1080,'physical',{'out_of_turn':True},10,0),
    (921065,1065,'ice',{},0,15)])
def test_every_ally_key(kid,doll,element,state,damage,ignore):
    from gfl2tool.services.doll_combat.team_keys import TeamKeys
    from gfl2tool.services.doll_combat.team_resources import TeamResources
    from test_team_keys import load as key_load
    roster={1:m(1,1022),2:m(2,doll)}
    keys=TeamKeys(REV,roster)
    resources=TeamResources(REV,roster)
    keys.apply(key_load(1,2,kid),0,{},resources)
    h=hit(2,1)['hit']|dict(element=element)
    origin={2:dict(hit=h,turn=1,index=0,ally_key_candidates=keys.ally_candidates(1,{}))}
    event=e(3,'team_ally_key_hit',unit_id=1,hit_occurrence=2,confirmed_no_overlap=True,
            receipts=[dict(provider_id=2,key_id=kid,condition_confirmed=True,state=state)])
    row=keys.apply(event,1,origin,resources)
    assert row['applied_effects']['damage_bonus_percent']==damage
    assert row['defense_ignore_percent']==ignore
    with pytest.raises(ValueError): keys.apply(event,1,origin,resources)


def test_combined_phenomena_and_ally_key():
    from test_team_keys import load as key_load
    es=[load(1,1,[40000020]),key_load(2,2,208001),start(3),hit(4,1),receipt(5,4,state={'hit_target_count':1},own={'1':{},'2':{}}),
        e(6,'team_ally_key_hit',unit_id=1,hit_occurrence=4,confirmed_no_overlap=True,
          receipts=[dict(provider_id=2,key_id=208001,condition_confirmed=True,state={'out_of_turn':True})])]
    out=run(es,[m(1,1022),m(2,1080)])
    assert out['expected_total']==dict(before=Decimal('1073.6'),after=Decimal('1073.6'))


@pytest.mark.parametrize('change',['self','dead','late','wrong_element','false_condition','false_guard','duplicate_provider','overlap'])
def test_ally_key_invalid(change):
    from test_team_keys import load as key_load
    es=[key_load(1,2,208001),start(2),hit(3,1),e(4,'team_ally_key_hit',unit_id=1,hit_occurrence=3,confirmed_no_overlap=True,
          receipts=[dict(provider_id=2,key_id=208001,condition_confirmed=True,state={'out_of_turn':True})])]
    if change=='self': es[-1]['receipts'][0]['provider_id']=1
    elif change=='dead': es.insert(2,ally(3,2,hp=0)); es[-1]['hit_occurrence']=4
    elif change=='late': es.insert(2,es.pop(0)); es[-1]['hit_occurrence']=2
    elif change=='wrong_element': es[0]['key_ids']=[206903]; es[-1]['receipts'][0].update(key_id=206903,state={})
    elif change=='false_condition': es[-1]['receipts'][0]['condition_confirmed']=False
    elif change=='false_guard': es[-1]['receipts'][0]['state']['out_of_turn']=False
    elif change=='duplicate_provider': es[-1]['receipts']*=2
    elif change=='overlap': es[-1]['confirmed_no_overlap']=False
    for n,row in enumerate(es,1): row['occurrence']=n
    with pytest.raises(ValueError): run(es,[m(1,1022),m(2,1069 if change=='wrong_element' else 1080)])


from gfl2tool.services.combat_phenomenon_effects import supported_phenomenon_hit_rules


@pytest.mark.parametrize('sid,rule',list(supported_phenomenon_hit_rules().items()))
@pytest.mark.parametrize('active',[True,False])
def test_all_own_hit_rules(sid,rule,active):
    did=next(d for d,c in core_models().items() if sid in stage_ids(c))
    ledger=TeamPhenomena(REV,{1:m(1,did)})
    ledger.apply(load(1,1,[sid]),0,{},None)
    f,op,v=rule['field'],rule['operator'],rule['expected']
    if f=='element':
        value=(v if op=='eq' else v[0]) if active else next(el for el in ('physical','fire','ice','acid','water','electric') if el not in (v if op=='in' else (v,)))
    elif type(v) is bool: value=v if active else not v
    elif op=='eq': value=v if active else v+1
    elif op=='gt': value=v+1 if active else v
    elif op=='ge': value=v if active else v-1
    else: value=v if active else v+1
    h=hit(2,1)['hit']
    if f=='element': h['element']=value
    origins={2:dict(hit=h,turn=1,index=0,phenomenon_snapshot=ledger.snapshot(1,99,{},{}))}
    row=ledger.apply(receipt(3,2,state={} if f=='element' else {f:value}),1,origins,None)
    assert row['applied_effects'][rule['channel']]==(Decimal(rule['units_tenth_percent'])/10 if active else 0)


def test_receipt_hp_snapshot():
    es=[load(1,1,[]),load(2,2,[40010140]),start(3),ally(4,1,hp=1000),hit(5,1),receipt(6,5,own={'1':{},'2':{}},receipts=[aura(40010140,['2'],hp_at_most_half=False)])]
    with pytest.raises(ValueError,match='체력 관측'): run(es,[m(1,1022),m(2,1024)])
