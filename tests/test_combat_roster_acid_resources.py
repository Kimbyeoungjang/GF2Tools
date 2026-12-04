"""Raw-field research profile and fixed account attack provenance."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.roster_acid_templates import compile_acid_templates
from gfl2tool.services.doll_combat.roster_templates import inspect_account_roster_templates, search_reviewed_account_roster
from test_combat_roster_acid_auto import setup


def configured(rank=6, leap=True):
    b, s, d = setup(rank, leap)
    d['acid_auto'].update(resource_profiles=[], klukai_tick_attack=None,
                        assume_base_resource_fields=True, assume_panel_attack_floor=True)
    d.update(team_size=2, path_budget=12)
    return b, s, d


def compile_bank(b, s, d, existing=None):
    records = {r['doll_id']:r for r in inspect_account_roster_templates(b,revision=d['revision'],pool=d.get('pool'))['dolls']}
    return compile_acid_templates(records,d['acid_auto'],d['target'],existing or {},bundle=b,panel_session=s,
                                  confirmed_account_panel_no_overlap=True)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('leap',[False,True])
def test_all_rank_raw_profiles(rank,leap):
    b,s,d=configured(rank,leap)
    before=deepcopy(d)
    bank, report=compile_bank(b,s,d)
    assert set(bank)=={1021,1051,1052}
    assert d==before
    expected={1021:{1:(0,0),2:(0,2),4:(6,0)},1051:{1:(0,0),3:(0,2),4:(3,0)},1052:{1:(0,0),2:(0,6)}}
    if not leap:
        expected[1051][2]=(0,4)
    if rank>=3:
        expected[1052][4]=(3,0)
    for entry in report:
        did=entry['doll_id']
        profile=entry['resource_profile']
        assert (profile['initial_points'],profile['point_cap'])==(3,6)
        assert {t['position']:(t['spent_points'],t['cooldown_on_use']) for t in profile['slots']}==expected[did]
        assert all(t['initial_cooldown']==0 for t in profile['slots'])
        assert entry['resource_terms_source'].startswith('raw_field')
        assert all(not x['fields']['cost_confirmed'] and not x['fields']['cooldown_confirmed'] for x in entry['raw_resource_evidence']['skills'])
    if rank>=2:
        ref=report[-1]['reference_attack']
        assert Fraction(ref['exact'])==Fraction(114383,500)
        assert ref['value']==228
        assert bank[1052]['klukai_counter']['strong_acid']['lifecycle']['attack_basis']==228
    if rank>=4 and not leap:
        assert bank[1051]['mechty_dream']['fixed_reference_attack']==228


@pytest.mark.parametrize('rank,leap',[(0,False),(3,True),(6,False),(6,True)])
def test_account_search_without_slot_inputs(rank,leap):
    b,s,d=configured(rank,leap)
    r=search_reviewed_account_roster(b,**d,panel_session=s)
    assert r['ranked_teams']==3 and len(r['ranking'])==3
    assert not r['full_combat_coverage']
    assert all(x['status']=='generated_research_template' for x in r['acid_auto_coverage'])
    d['required']=[1051]
    locked=search_reviewed_account_roster(b,**d,panel_session=s)
    assert locked['ranking']==[t for t in r['ranking'] if 1051 in t]


def test_manual_override_and_pool():
    b,s,d=configured()
    _,_,old=setup()
    d['acid_auto']['resource_profiles']=[old['acid_auto']['resource_profiles'][0]]
    d['acid_auto']['klukai_tick_attack']=999
    d['pool']=[1021,1052]
    bank,report=compile_bank(b,s,d)
    assert set(bank)=={1021,1052}
    assert report[0]['resource_terms_source']=='caller_declared_slot_terms_not_game_verified'
    assert len(bank[1021]['actions'])==1
    assert report[1]['reference_attack']==dict(source='caller_declared_fixed_attack',value=999)
    manual=bank[1021]
    d['acid_auto']['resource_profiles']=[]
    remaining,_=compile_bank(b,s,d,{1021:manual})
    assert set(remaining)=={1052}


@pytest.mark.parametrize('flag',['assume_base_resource_fields','assume_panel_attack_floor'])
def test_explicit_boolean_only(flag):
    b,s,d=configured()
    d['acid_auto'][flag]=1
    with pytest.raises(ValueError):
        compile_bank(b,s,d)


def test_stale_panel_rejected():
    b,s,d=configured()
    s['bundle_sha256']='different'
    with pytest.raises(ValueError,match='동일 계정'):
        compile_bank(b,s,d)


def test_missing_reference_is_not_guessed():
    b,s,d=configured()
    del s['panel']['private_results'][1052]
    bank,report=compile_bank(b,s,d)
    assert 1052 not in bank
    assert report[-1]['status']=='missing_klukai_tick_attack'
    assert 'reference_attack' not in report[-1]


def test_opt_in_required():
    b,s,d=configured()
    d['acid_auto']['assume_base_resource_fields']=False
    bank,report=compile_bank(b,s,d)
    assert bank=={} and report==[]
    d['acid_auto'].update(assume_base_resource_fields=True,assume_panel_attack_floor=False)
    bank,report=compile_bank(b,s,d)
    assert 1052 not in bank and report[-1]['status']=='missing_klukai_tick_attack'


def test_unsupported_variant_and_missing_source():
    b,s,d=configured()
    records={r['doll_id']:r for r in inspect_account_roster_templates(b,revision=d['revision'])['dolls']}
    records[1052]['key_ids'].append(205205)
    records[1051]['skills'][0]['raw_resource_fields']=None
    bank,report=compile_acid_templates(records,d['acid_auto'],d['target'],{})
    assert set(bank)=={1021}
    assert report[1]['status']=='missing_base_resource_profile'
    assert report[2]['status']=='unsupported_key_variant'
