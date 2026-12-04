"""Ranked roster routes include reviewed dedicated hits and support gates."""
from copy import deepcopy
from decimal import Decimal
import json

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_search import data
from test_team_sequence import hit


def local_hit(sid, rank=0, element='physical'):
    h = hit(sid=sid, rank=rank, element=element)
    return {k:v for k,v in h.items() if k not in ('attacker_id','target_id','target_base_defense','cover_multiplier')}


def action(sid, events, name='basic'):
    return dict(id=name, candidate=dict(skill_id=sid, spent_points=0, cooldown_on_use=0,
                other_requirements_confirmed=True), events=events)


def qiongjiu(ids):
    return dict(doll_id=1027, rank=0, resource=None, actions=[action(10270101,[dict(event='confirmed_hit',hit=local_hit(10270101))])],
        qiongjiu_support=dict(eligible_source_skill_ids=ids,confirmed_in_range=True,hit=local_hit(102701011)))


def makiatto(rank):
    sid=10340501 if rank==0 else 10340502
    events=[dict(event='makiatto_first_hit',hit=local_hit(sid,rank,'ice'))]
    if rank:
        events.append(dict(event='makiatto_second_hit',hit=local_hit(sid,rank,'ice')))
    return dict(doll_id=1034,rank=rank,resource=dict(initial_points=1,point_cap=6,initial_cooldowns=[dict(skill_id=sid,remaining=0)],key_ids=[]),actions=[action(sid,events)])


def scenario(rank=1):
    d=data()
    d.update(pool=[1027,1034], required=[], templates=[qiongjiu([10340501,10340502]),makiatto(rank)], target=dict(target_id=99,target_base_defense=0,cover_multiplier=1))
    return d


@pytest.mark.parametrize('rank',[0,1,6])
def test_ranked_chain_support(rank):
    d=scenario(rank)
    original=deepcopy(d)
    r=search_roster(**d)
    assert d==original and r['ranking']==[[1027,1034]]
    row=r['results'][0]
    count=1 if rank==0 else 2
    assert row['unit_damage'][1]['hits']==1+count
    assert row['best_turns'][0]['qiongjiu'][1]['used']==count
    replay=replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=[],events=row['best_replay_events'])
    assert replay['expected_total']['after']==row['expected_damage']
    assert sum(e['event']=='qiongjiu_support_if_available' for e in row['best_replay_events'])==count
    d['templates'][0].pop('qiongjiu_support')
    without=search_roster(**d)['results'][0]
    assert row['expected_damage']-without['expected_damage']==Decimal(990)*count


def test_support_resets_and_selected_cycle_matches():
    d=scenario()
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    a=search_roster(**d)['results'][0]
    b=search_roster(**d,path_budget=4,path_strategy='adaptive')['results'][0]
    assert a['status']==b['status']=='ranked'
    assert a['expected_damage']==b['expected_damage']
    assert [t['qiongjiu'][1]['used'] for t in a['best_turns']]==[2,2]


def test_support_only_when_provider_present_and_source_listed():
    d=scenario()
    d.update(team_size=1)
    r=search_roster(**d)
    assert r['ranked_teams']==2
    assert all(not any(e['event']=='qiongjiu_support_if_available' for e in row['best_replay_events']) for row in r['results'])
    d['team_size']=2
    d['templates'][0]['qiongjiu_support']['eligible_source_skill_ids']=[10410101]
    assert search_roster(**d)['results'][0]['best_turns'][0]['qiongjiu'][1]['used']==0


@pytest.mark.parametrize('fault',['range','duplicate','rank','missing_chain','wrong_chain','cost','resource','ultimate'])
def test_invalid_mechanic_inputs(fault):
    d=scenario()
    q,m=d['templates']
    if fault=='range':q['qiongjiu_support']['confirmed_in_range']=False
    elif fault=='duplicate':q['qiongjiu_support']['eligible_source_skill_ids']*=2
    elif fault=='rank':q['qiongjiu_support']['hit']['selection']['rank']=1
    elif fault=='missing_chain':m['actions'][0]['events'].pop()
    elif fault=='wrong_chain':m['actions'][0]['events'][0]['event']='confirmed_hit'
    elif fault=='cost':q['actions'][0]['candidate']['spent_points']=1
    elif fault=='resource':q['resource']={}
    else:
        q['actions'][0]['candidate']['skill_id']=10270401
        q['actions'][0]['events'][0]['hit']['selection']['skill_id']=10270401
    with pytest.raises(ValueError): search_roster(**d)


def test_multiturn_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    d=scenario()
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]),path_budget=4)
    p=tmp_path/'scenario.json'
    p.write_text(json.dumps(d),encoding='utf-8')
    main(['combat-roster-search',str(p)])
    result=json.loads(capsys.readouterr().out)
    assert result['turns']==2 and result['ranking']==[[1027,1034]]


def test_support_changes_team_ranking():
    d=scenario()
    lotta=deepcopy(next(t for t in data()['templates'] if t['doll_id']==1041))
    lotta['actions'][0]['events'][0]['hit']['panel']['attack']=1500
    d['pool'].append(1041)
    d['templates'].append(lotta)
    d['required']=[1034]
    result=search_roster(**d)
    assert result['ranking'][0]==[1027,1034]
    d['templates'][0].pop('qiongjiu_support')
    assert search_roster(**d)['ranking'][0]==[1034,1041]


def test_support_cap_across_multiple_hits():
    d=scenario()
    lotta=deepcopy(next(t for t in data()['templates'] if t['doll_id']==1041))
    d['pool'].append(1041)
    d['templates'].append(lotta)
    d['team_size']=3
    a=lotta['actions'][0]
    a['events'][0]['hit']['attack_type']='single'
    a['events'].insert(1,deepcopy(a['events'][0]))
    d['templates'][0]['qiongjiu_support']['eligible_source_skill_ids'].append(a['candidate']['skill_id'])
    row=search_roster(**d,path_budget=6)['results'][0]
    assert row['status']=='ranked'
    assert row['best_turns'][0]['qiongjiu'][1]=={'used':3,'limit':3}
    assert row['unit_damage'][1]['hits']==4


def test_account_panels_for_both_actors():
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    from test_combat_roster_search import account_data
    _,session,_=account_data()
    q=synthetic(1027,0,None)
    m=synthetic(1034,1,None)
    for name, rows in m.rows.items():
        q.rows[name].extend(rows)
    q.archive_sha256=session['bundle_sha256']
    metrics=session['panel']['private_results'][1051]
    session['panel']['private_results']={1027:deepcopy(metrics),1034:deepcopy(metrics)}
    d=scenario()
    d.pop('pool')
    for t in d['templates']:
        if t['resource'] is not None:
            t['resource'].pop('key_ids')
        for a in t['actions']:
            for e in a['events']:
                e['hit']['panel']=None
                e['hit_observations']=[key_obs()]
        if 'qiongjiu_support' in t:
            t['qiongjiu_support']['hit']['panel']=None
            t['qiongjiu_support']['hit_observations']=[key_obs()]
    row=search_roster(**d,bundle=q,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    assert {p['doll_id']:p['hit_templates'] for p in row['panel_coverage']}=={1027:3,1034:2}
    assert row['unit_damage'][1]['hits']==3


def test_reviewed_cli_multiturn(tmp_path,capsys,monkeypatch):
    from gfl2tool.cli import main
    from gfl2tool.services import account_reference_bridge
    from test_combat_roster_templates import inputs
    b,s,d,review=inputs()
    d.pop('templates')
    d.update(reviews=[review],turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    p=tmp_path/'review.json'
    p.write_text(json.dumps(d),encoding='utf-8')
    monkeypatch.setattr(account_reference_bridge,'read_application_session',lambda *a,**kw:(s,b))
    main(['combat-roster-reviewed-search',str(p),'--bundle','synthetic.zip'])
    result=json.loads(capsys.readouterr().out)
    assert result['turns']==2 and result['ranking']==[[1051]]
