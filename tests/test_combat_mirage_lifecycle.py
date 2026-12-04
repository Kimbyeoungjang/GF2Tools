"""Mirage observation stream: independent lifecycle and exact nominal components."""
import json
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.mirage_lifecycle import replay_mirage_lifecycle
from gfl2tool.services.combat_key_effects import REVISION


def scenario(did, rank, events):
    return dict(revision=REVISION,doll_id=did,rank=rank,owner_id=1,confirmed=True,
                events=[dict(e,occurrence=i+1) for i,e in enumerate(events)])


def turn(n=1):
    return dict(event='turn_start',turn=n)


def spawn(did,rank,uid=10,target=20,trigger=None):
    if did==1077:
        mid,sid = (10770501,107705013) if rank<2 else (10770502,107705023)
        trigger = trigger or 'active_cast'
    else:
        mid,sid = (10840801,108408011) if rank<2 else (10840802,108408021) if rank<5 else (10840803,108408031)
        trigger = trigger or 'marked_death'
        if trigger=='collapse_hit':
            sid = 108407121 if rank<5 else 108407131
    return dict(event='spawn',instance_id=uid,model_id=mid,skill_id=sid,target_id=target,trigger=trigger,activation_observed=True)


def remove(uid=10,reason='destroyed'):
    return dict(event='remove',instance_id=uid,reason=reason,activation_observed=True)


def gain(hit,amount,source=1,a=True,b=False):
    return dict(event='water_gain',source_id=source,target_id=20,hit_id=hit,attacker_water_tile=a,target_water_tile=b,
                observed_gain=amount,activation_observed=True)


def resonance(uid=10,target=20,trigger='turn_end',count=1):
    return dict(event='resonance',instance_id=uid,target_id=target,skill_id=10770800,trigger=trigger,reference_count=count,
                attack='1000.125',activation_observed=True)


@pytest.mark.parametrize('did',[1077,1084])
@pytest.mark.parametrize('rank',range(7))
def test_lifecycle(did,rank):
    a=scenario(did,rank,[turn(),spawn(did,rank),turn(2),remove(),spawn(did,rank,11,21)])
    saved=deepcopy(a)
    r=replay_mirage_lifecycle(**a)
    assert a==saved
    assert not r['instances'][10]['active'] and r['instances'][11]['active']
    assert r['nominal_duration']==(None if did==1077 else 2 if rank<2 else 3)
    assert not r['damage_scoring'] and not r['automatic_activation_confirmed']


@pytest.mark.parametrize('did',[1077,1084])
@pytest.mark.parametrize('rank',range(7))
def test_cap(did,rank):
    cap=2 if did==1077 or rank<2 else 3
    events=[turn()]+[spawn(did,rank,10+i,20+i) for i in range(cap)]
    assert replay_mirage_lifecycle(**scenario(did,rank,events))['nominal_instance_cap']==cap
    with pytest.raises(ValueError,match='상한'):
        replay_mirage_lifecycle(**scenario(did,rank,events+[spawn(did,rank,19,29)]))
    r=replay_mirage_lifecycle(**scenario(did,rank,events+[remove(),spawn(did,rank,19,29)]))
    assert sum(x['active'] for x in r['instances'].values())==cap


@pytest.mark.parametrize('rank',range(7))
def test_mityl_title(rank):
    events=[turn(),spawn(1077,rank),gain(1,2),gain(2,2,10),gain(3,2),gain(4,0),turn(2),gain(5,2,a=True,b=True),gain(6,1,a=False),gain(7,2)]
    r=replay_mirage_lifecycle(**scenario(1077,rank,events))
    assert r['cumulative_water_gain']==11 and r['current_turn_water_gain']==5
    assert r['nominal_title_tier']==(2 if rank==0 else 3)
    assert r['title_threshold']==(6 if rank==0 else 4)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('count',[0,1,2])
def test_resonance(rank,count):
    events=[turn(),spawn(1077,rank),dict(event='transfer',instance_id=10,skill_id=107705012,activation_observed=True),resonance(count=count)]
    r=replay_mirage_lifecycle(**scenario(1077,rank,events))
    assert r['instances'][10]['transfers']==1
    assert Fraction(r['trace'][-1]['exact_nominal_attack'])==Fraction('1000.125')*Fraction(400+200*count,1000)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('hp',['34.999','35','49.999','50'])
def test_collapse(rank,hp):
    e=dict(event='collapse',target_id=20,skill_id=10840701 if rank<3 else 10840702,max_hp=100,hp=hp,eligible_count=1,
           marker_a=1,marker_b=2,attack='1000.125',activation_observed=True)
    r=replay_mirage_lifecycle(**scenario(1084,rank,[turn(),e]))
    coeff=(6000 if Fraction(hp)<35 else 1000) if rank<3 else (7000 if Fraction(hp)<50 else 1600)
    assert Fraction(r['trace'][-1]['exact_coefficient'])==coeff*3


@pytest.mark.parametrize('rank',range(7))
def test_collapse_spawn(rank):
    a=scenario(1084,rank,[turn(),spawn(1084,rank,trigger='collapse_hit')])
    if rank<3:
        with pytest.raises(ValueError):
            replay_mirage_lifecycle(**a)
    else:
        assert replay_mirage_lifecycle(**a)['instances'][10]['trigger']=='collapse_hit'


@pytest.mark.parametrize('hit,already,observed',[(0,0,0),(2,0,2),(4,0,3),(2,2,1),(2,3,0),(3,2,2)])
def test_gain_comparison(hit,already,observed):
    e=dict(event='collapse_gain',hit_count=hit,already_count=already,observed_gain=observed,activation_observed=True)
    r=replay_mirage_lifecycle(**scenario(1084,0,[turn(),e]))['trace'][-1]
    expected=max(0,min(hit,3-already))
    assert Fraction(r['exact_nominal_gain'])==expected
    assert Fraction(r['exact_difference'])==observed-expected


@pytest.mark.parametrize('case',['no_turn','wrong_model','wrong_skill','not_observed','bool_id','duplicate_id','reuse','inactive_attack','target_collision','skip_turn','duplicate_hit','bad_gain','duplicate_end','rank0_title','duplicate_death','transfer_colphne','extra_field','unknown_revision'])
def test_rejected(case):
    did,rank=1077,0
    s=spawn(did,rank)
    events=[turn(),s]
    if case=='no_turn':
        events=[s]
    elif case=='wrong_model':
        s['model_id']=10770502
    elif case=='wrong_skill':
        s['skill_id']=107705023
    elif case=='not_observed':
        s['activation_observed']=False
    elif case=='bool_id':
        s['instance_id']=True
    elif case=='duplicate_id':
        events.append(spawn(did,rank))
    elif case=='reuse':
        events.extend([remove(),spawn(did,rank)])
    elif case=='inactive_attack':
        events.extend([remove(),resonance()])
    elif case=='target_collision':
        events.append(spawn(did,rank,11,10))
    elif case=='skip_turn':
        events.append(turn(3))
    elif case=='duplicate_hit':
        events.extend([gain(1,2),gain(1,2)])
    elif case=='bad_gain':
        events.append(gain(1,3))
    elif case=='duplicate_end':
        events.extend([resonance(),resonance()])
    elif case=='rank0_title':
        events.append(resonance(trigger='title_gain'))
    elif case=='duplicate_death':
        did=1084
        events=[turn(),spawn(did,rank),spawn(did,rank,11,20)]
    elif case=='transfer_colphne':
        did=1084
        events=[turn(),spawn(did,rank),dict(event='transfer',instance_id=10,skill_id=107705012,activation_observed=True)]
    elif case=='extra_field':
        s['extra']=True
    a=scenario(did,rank,events)
    if case=='unknown_revision':
        a['revision']='other'
    with pytest.raises(ValueError):
        replay_mirage_lifecycle(**a)


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    p=tmp_path/'mirage.json'
    p.write_text(json.dumps(scenario(1077,0,[turn(),spawn(1077,0),resonance()])),encoding='utf-8')
    main(['combat-mirage-lifecycle',str(p)])
    assert json.loads(capsys.readouterr().out)['instances']['10']['active']
