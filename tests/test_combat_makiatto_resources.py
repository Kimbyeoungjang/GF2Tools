"""Rank-bound shield, isolated gauge observations and ice-mark research."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import json
import pytest

from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from gfl2tool.services.doll_combat.sentinel_makiatto import DIRECT_EFFECT_FIELD, direct_effects, ice_mark_effect
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_team_survival import REV, e, m, start, ally, run
from test_team_followup_mechanics import hit
from test_combat_makiatto_direct import proof
from test_combat_alva_makiatto import chain


def shield_sid(rank):
    return 10340401 if rank < 2 else 10340402 if rank < 6 else 10340403


def mechanic(rank, kind, state, did=1034):
    return resolve_doll_mechanics(revision=REV, doll_id=did, rank=rank, mechanic=kind, state=state)['result']


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('attack,hp',[(0,1000),('1000.125','1000.25'),(1000,5000),(6000,1000),(1200,1300)])
def test_shield_rank(rank,attack,hp,did=1034):
    sid = shield_sid(rank)
    a,c = (Fraction(65,100),Fraction(60,100)) if rank<2 else (Fraction(80,100),Fraction(80,100))
    state = dict(skill_id=sid,source_id=1,source_basis_value=attack,recipients=[dict(target_id=1,target_max_hp=hp)],confirmed_other_allies=0)
    result = mechanic(rank,'shield_receipts',state)
    target = result['targets'][0]
    assert result['buff_id']==(330712 if rank<2 else 330812)
    assert result['basis']=='initial_attack'
    assert Fraction(target['nominal_base'])==Fraction(attack)*a
    assert Fraction(target['raw_cap'])==Fraction(hp)*c
    assert Fraction(target['base_capped_without_other_modifiers'])==min(Fraction(attack)*a,Fraction(hp)*c)


@pytest.mark.parametrize('rank',range(7))
def test_shield_team(rank,did=1034):
    es=[start(),ally(2,1,hp=2000,shield=50),e(3,'team_shield_grant',unit_id=1,skill_id=shield_sid(rank),
        source_basis_value=1500,confirmed_other_allies=0,recipients=[dict(target_id=1,shield_after=777)])]
    saved=deepcopy(es)
    out=run(es,[m(1,1034,rank)])
    assert out['ally_survival_states'][1]['shield']==777
    assert out['team_shield_receipts'][0]['nominal_receipt']['targets'][0]['nominal_base']==(975 if rank<2 else 1200)
    assert out['expected_total']==dict(before=0,after=0) and es==saved


@pytest.mark.parametrize('update',[{'skill_id':10340403},{'source_basis_value':True},{'confirmed_other_allies':1},
    {'recipients':[dict(target_id=2,target_max_hp=1000)]},{'recipients':[]}])
def test_shield_invalid(update,did=1034):
    state=dict(skill_id=10340401,source_id=1,source_basis_value=1000,recipients=[dict(target_id=1,target_max_hp=1000)],confirmed_other_allies=0)
    with pytest.raises(ValueError): mechanic(0,'shield_receipts',state|update)


def resource(rank,events,keys=(),cap=6):
    return mechanic(rank,'makiatto_resource_observations',dict(key_ids=list(keys),point_cap=cap,events=events))


def cast(n,sid,spent=0): return e(n,'cast',skill_id=sid,spent_points=spent)
def turn(n,t=1): return e(n,'turn_start',turn=t)
def gain(n,kind,ref,before,after,**extra):
    return e(n,kind,cast_occurrence=ref,points_before=before,points_after=after,isolated_gain_observed=True,**extra)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('spent',[0,1,2,3,6])
@pytest.mark.parametrize('before',[0,4,6])
def test_refund_hypotheses(rank,spent,before,did=1034):
    events=[turn(1),cast(2,10340501 if rank==0 else 10340502,spent),cast(3,shield_sid(rank)),
            gain(4,'leap_refund',3,before,min(6,before+spent))]
    saved=deepcopy(events)
    out=resource(rank,events,[921034])
    row=out['observations'][0]
    assert row['display_nominal_gain']==spent and row['observed_minus_display']==0
    assert row['raw_command_gain']==2 and row['raw_command_capped_after']==min(6,before+2)
    assert row['hypotheses_distinguishable']==(min(6,before+2)!=min(6,before+spent))
    assert row['refund_cast_occurrences']==[2] and events==saved
    assert out['automatic_resource_mutation'] is False and out['damage_scoring'] is False


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('before',[0,5,6])
def test_kill_and_refund(rank,before,did=1034):
    sid=10340511 if rank==0 else 10340512
    es=[turn(1),cast(2,sid,2),gain(3,'kill_gain',2,before,min(6,before+1),kill_observed=True),
        cast(4,sid,3),cast(5,shield_sid(rank)),gain(6,'leap_refund',5,0,5)]
    rows=resource(rank,es,[203401,921034])['observations']
    assert rows[0]['source_buff_id']==103405111 and rows[0]['display_nominal_gain']==1
    assert rows[1]['refund_cast_occurrences']==[2,4] and rows[1]['display_nominal_gain']==5


@pytest.mark.parametrize('before',[0,1,5,6])
def test_rank6_two_action_ends(before,did=1034):
    es=[turn(1),cast(2,10340403),gain(3,'action_end_gain',2,before,min(6,before+2),action_id=100),turn(4,2),
        gain(5,'action_end_gain',2,before,before,action_id=101)]
    rows=resource(6,es)['observations']
    assert rows[0]['observed_minus_display']==0
    assert rows[1]['observed_minus_display']==before-min(6,before+2)
    with pytest.raises(ValueError): resource(6,es+[gain(6,'action_end_gain',2,0,2,action_id=102)])
    with pytest.raises(ValueError): resource(6,es[:-1]+[es[-1]|{'action_id':100}])


@pytest.mark.parametrize('bad',['no_key','wrong_variant','wrong_rank','no_kill','duplicate','other_turn','stale','nonisolated','bool','above_cap'])
def test_resource_reject(bad,did=1034):
    es=[turn(1),cast(2,10340512,2),gain(3,'kill_gain',2,1,2,kill_observed=True)]
    keys=[203401]; rank=6
    if bad=='no_key': keys=[]
    if bad=='wrong_variant': es[1]['skill_id']=10340502
    if bad=='wrong_rank': rank=0
    if bad=='no_kill': es[2]['kill_observed']=False
    if bad=='duplicate': es.append(es[-1]|{'occurrence':4})
    if bad=='other_turn': es.insert(2,turn(3,2)); es[-1]['occurrence']=4
    if bad=='stale': es.insert(2,cast(3,10340403)); es[-1]['occurrence']=4
    if bad=='nonisolated': es[2]['isolated_gain_observed']=False
    if bad=='bool': es[2]['points_before']=True
    if bad=='above_cap': es[2]['points_after']=7
    with pytest.raises(ValueError): resource(rank,es,keys)


def test_refund_turn_reset_and_duplicate(did=1034):
    es=[turn(1),cast(2,10340502,3),cast(3,10340403),gain(4,'leap_refund',3,0,2),turn(5,2),cast(6,10340403),gain(7,'leap_refund',6,0,0)]
    rows=resource(6,es,[921034])['observations']
    assert rows[0]['observed_minus_display']==-1 and rows[0]['observed_minus_raw']==0
    assert rows[1]['display_nominal_gain']==0 and rows[1]['refund_cast_occurrences']==[]
    with pytest.raises(ValueError): resource(6,es+[cast(8,10340403),gain(9,'leap_refund',8,0,2)],[921034])


@pytest.mark.parametrize('rank',range(7))
def test_mark_projection(rank,did=1034):
    args=chain(6,rank,placement='none')
    for ev in args['events']:
        ev['occurrence']+=1
        for key in ('trigger_hit','first_hit'):
            if key in ev: ev[key]+=1
    args['events'].insert(0,e(1,'team_key_loadout',unit_id=2,key_ids=[203405]))
    for ev in args['events']:
        if ev['event'] in ('makiatto_first_hit','makiatto_second_hit'):
            ev[DIRECT_EFFECT_FIELD]=dict(proof(),ice_mark_buff_id=103409051)
    for n in [ev['occurrence'] for ev in args['events'] if ev['event'] in ('makiatto_first_hit','makiatto_second_hit')]:
        args['events'].append(e(args['events'][-1]['occurrence']+1,'team_key_hit',unit_id=2,hit_occurrence=n,confirmations={},guard_state={}))
    saved=deepcopy(args)
    result=replay_team_sequence(**args)
    row=result['hits'][0]['makiatto_direct_projection']
    atk=Fraction('1000.125')
    assert row['after']['normal_hit']==ceil(atk*atk/(atk+1000)*Fraction(6,5)*(Fraction(8,5) if rank==0 else 1))
    assert row['ice_mark_effect']['displayed_weakness_increase_permille']==300
    assert row['ice_mark_effect']['weakness_formula_confirmed'] is False
    for ev in saved['events']: ev.pop(DIRECT_EFFECT_FIELD,None)
    assert result['expected_total']==replay_team_sequence(**saved)['expected_total']


@pytest.mark.parametrize('bad',['key','physical','wrong_id','bool','weakness','movement'])
def test_mark_reject(bad,did=1034):
    h=hit(2,10340502,6,'ice'); p=dict(proof(),ice_mark_buff_id=103409051); keys=[203405]
    if bad=='key': keys=[]
    if bad=='physical': h.update(element='physical',selection=dict(rank=6,skill_id=10340101))
    if bad=='wrong_id': p['ice_mark_buff_id']=103409053
    if bad=='bool': p['ice_mark_buff_id']=True
    if bad=='weakness': h['weakness_count']=1
    if bad=='movement': p['passive_target_buff_id']=330101
    with pytest.raises(ValueError): direct_effects(p,6,h,keys,[],2,1)


def test_resource_cli(tmp_path,capsys,did=1034):
    from gfl2tool.cli import main
    path=tmp_path/'resource.json'
    path.write_text(json.dumps(dict(revision=REV,doll_id=1034,rank=6,mechanic='makiatto_resource_observations',
        state=dict(key_ids=[],point_cap=6,events=[turn(1),cast(2,10340403),gain(3,'action_end_gain',2,0,2,action_id=1)]))))
    main(['combat-doll-mechanics',str(path)])
    assert json.loads(capsys.readouterr().out)['result']['observations'][0]['observed_gain']==2
