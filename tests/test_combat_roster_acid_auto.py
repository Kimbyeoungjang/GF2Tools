"""Account-derived acid recipes and explicit compact resource profile."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.roster_acid_templates import compile_acid_templates
from gfl2tool.services.doll_combat.roster_templates import inspect_account_roster_templates, search_reviewed_account_roster
from test_combat_roster_search import account_data
from test_team_account import synthetic


def setup(rank=6, leap=True):
    _,session,request=account_data()
    b=synthetic(1051,rank,921051 if leap else None)
    for did,k in ((1021,921021 if leap else None),(1052,None)):
        other=synthetic(did,rank,k)
        for name,rows in other.rows.items(): b.rows[name].extend(rows)
        session['panel']['private_results'][did]=deepcopy(session['panel']['private_results'][1051])
    b.archive_sha256=session['bundle_sha256']
    def profile(did,positions):
        return dict(doll_id=did,initial_points=3,point_cap=6,slots=[dict(position=i,spent_points=0,
            cooldown_on_use=0,initial_cooldown=0) for i in positions])
    cfg=dict(assume_research_profile=True,boss_hit=True,klukai_tick_attack=229,
        peritya_remaining_movement=3,peritya_leap_gain=1,
        resource_profiles=[profile(1021,[1]),profile(1051,[1,3]),profile(1052,[1,2]+([4] if rank>=3 else []))])
    request.pop('templates'); request.update(team_size=3,reviews=[],acid_auto=cfg)
    return b,session,request


def generated(b,d):
    rec={r['doll_id']:r for r in inspect_account_roster_templates(b,revision=d['revision'])['dolls']}
    return compile_acid_templates(rec,d['acid_auto'],d['target'],{})


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('leap',[False,True])
def test_rank_and_key_recipe(rank,leap):
    b,s,d=setup(rank,leap)
    before=deepcopy((b.rows,d))
    bank,report=generated(b,d)
    assert set(bank)=={1021,1051,1052},report
    assert bank[1051]['actions'][1]['candidate']['skill_id']==(10510501 if rank<4 else 10510502)
    assert bank[1052]['actions'][1]['candidate']['skill_id']==(10520401 if rank<3 else 10520402 if rank<6 else 10520403)
    assert ('mechty_sleepwalking' in bank[1051])==leap
    assert ('leap_hit' in bank[1021]['peritya_support'])==leap
    assert ('mechty_rank6_passive' in bank[1051])==(rank==6)
    assert (b.rows,d)==before


@pytest.mark.parametrize('rank,leap',[(0,False),(3,True),(6,True)])
def test_account_search(rank,leap):
    b,s,d=setup(rank,leap)
    r=search_reviewed_account_roster(b,**d,panel_session=s)
    assert r['ranking']==[[1021,1051,1052]],r
    row=r['results'][0]
    assert row['status']=='ranked' and row['expected_damage']>0
    assert row['mechanic_coverage']['peritya_leap_support']==leap
    assert not r['full_combat_coverage']
    assert all(x['status']=='generated_research_template' for x in r['acid_auto_coverage'])
    assert all(x['omitted_skills'] for x in r['skill_coverage'])


def test_unsupported_key_and_unresolved():
    b,s,d=setup()
    for r in b.rows['doll_key_values.csv']:
        if r['doll_id']=='1052' and r['kind']=='fixed_keys' and r['position']=='1':r['value']='205205'
    bank,report=generated(b,d)
    assert 1052 not in bank and report[-1]['status']=='unsupported_key_variant'
    r=search_reviewed_account_roster(b,**d,panel_session=s)
    assert not r['ranking'] and r['missing_templates']==[dict(doll_id=1052,reason='missing_template')]


@pytest.mark.parametrize('fault',['duplicate','wrong_slot','cost','missing_flag','not_owned','missing_tick'])
def test_invalid_or_missing(fault):
    b,s,d=setup();cfg=d['acid_auto'];p=cfg['resource_profiles'][0]
    if fault=='duplicate':cfg['resource_profiles'][1]=deepcopy(p)
    if fault=='wrong_slot':p['slots'][0]['position']=4
    if fault=='cost':p['slots'][0]['spent_points']=None
    if fault=='missing_flag':cfg['assume_research_profile']=False
    if fault=='not_owned':p['doll_id']=1041
    if fault=='missing_tick':
        cfg['klukai_tick_attack']=None
        bank,report=generated(b,d)
        assert 1052 not in bank and report[-1]['status']=='missing_klukai_tick_attack'
        return
    with pytest.raises(ValueError):generated(b,d)


@pytest.mark.parametrize('rank,leap',[(0,False),(6,False),(3,True),(6,True)])
def test_extended_active_slots(rank,leap):
    b,s,d=setup(rank,leap); cfg=d['acid_auto']; cfg['mechty_fixed_attack']=229
    def term(pos):return dict(position=pos,spent_points=0,cooldown_on_use=0,initial_cooldown=0)
    cfg['resource_profiles'][0]['slots'] += [term(2),term(4)]
    cfg['resource_profiles'][1]['slots'] += [term(4)] + ([] if leap else [term(2)])
    bank,report=generated(b,d)
    m=bank[1051]
    assert len(m['actions'])==(3 if leap else 6)
    assert len(bank[1021]['actions'])==3
    assert m['mechty_dream']['initial_remaining']==0
    if not leap: assert any(a['id']=='night-basic' for a in m['actions'])
    d.update(path_budget=24)
    r=search_reviewed_account_roster(b,**d,panel_session=s)
    assert r['ranking']==[[1021,1051,1052]],r
    assert r['acid_auto_coverage'][1]['numeric_key_effects_omitted'] is True


def test_duplicate_manual_conflict():
    b,s,d=setup();bank,_=generated(b,d)
    d['templates']=[bank[1051]]
    with pytest.raises(ValueError):search_reviewed_account_roster(b,**d,panel_session=s)


def test_two_member_automatic_and_required_selection():
    b,s,d=setup(6,True);d['team_size']=2
    r=search_reviewed_account_roster(b,**d,panel_session=s)
    assert r['ranked_teams']==3 and len(r['ranking'])==3,r
    d['required']=[1051]
    locked=search_reviewed_account_roster(b,**d,panel_session=s)
    assert locked['ranked_teams']==2 and all(1051 in t for t in locked['ranking'])
    assert locked['ranking']==[t for t in r['ranking'] if 1051 in t]


def test_auto_awaken_with_generated_leap():
    b,s,d=setup(3,True);d.update(turns=2,path_budget=6,auto_mechty_awaken=True,
        turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    d['team_size']=1;d['required']=[1051]
    r=search_reviewed_account_roster(b,**d,panel_session=s)
    assert r['ranking']==[[1051]],r
    assert r['results'][0]['status']=='ranked'
