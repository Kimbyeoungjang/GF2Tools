from fractions import Fraction as F
from copy import deepcopy
import pytest

from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_profile
from gfl2tool.services.doll_combat.skill_sources import (raw_skill_source, replacement_references,
    rank_tactic_evidence, special_key_stage_reference)
from gfl2tool.services.doll_combat.skill_source_catalog import (RAW_SKILL_FIELDS,
    REPLACEMENT_FIELD_PAIRS, EXCLUDED_CROSS_SCOPE_PAIRS, SPECIAL_KEY_STAGE_LINKS)
from gfl2tool.services.combat_key_catalog import KEY_CATALOG
from gfl2tool.services.panel_calculation import AccountPanel
from test_calculated_panel import complete
from test_team_account import synthetic, prepare

REV = '1216453'

@pytest.mark.parametrize('did,rank',sorted(_rank_catalog()[0]))
def test_all_rank_source_references(did,rank):
    profile = doll_combat_profile(revision=REV,doll_id=did,rank=rank)
    allowed = {row['skill_id'] for row in profile['skills']}
    for row in profile['skills']:
        assert row['source_fields'] == raw_skill_source(row['skill_id'])
        assert not row['source_fields']['cost_confirmed']
        assert not row['source_fields']['cooldown_confirmed']
    for ref in profile['skill_replacement_references']:
        assert set(ref['current_rank_source_ids']) == allowed.intersection(ref['source_skill_ids'])
        assert all(sid in RAW_SKILL_FIELDS for sid in ref['variant_skill_ids'])
        assert not ref['activation_confirmed']
        for link in ref['field10_links']:
            assert RAW_SKILL_FIELDS[link['variant_skill_id']][2] == link['source_skill_id']


def test_cross_scope_reference_not_promoted():
    assert EXCLUDED_CROSS_SCOPE_PAIRS == ((5,2,(10170501,),(10080501,)),)
    assert all(r[1]!=5 for r in REPLACEMENT_FIELD_PAIRS)
    assert all(ref['record_id']!=5 for rank in range(7) for ref in replacement_references(1017,rank))


def test_makiatto_rank_specific_nonpositional_references():
    for rank,source,target in [(0,10340501,10340511),(1,10340502,10340512),(6,10340502,10340512)]:
        ref=next(r for r in replacement_references(1034,rank) if r['record_id']==103405)
        assert ref['current_rank_source_ids']==[source]
        assert ref['field10_links']==[dict(source_skill_id=source,variant_skill_id=target)]
    assert raw_skill_source(10340101)['field31'] is None
    assert raw_skill_source(10340501)['field34']==2


@pytest.mark.parametrize('kid,parent,stage,sid',SPECIAL_KEY_STAGE_LINKS)
def test_special_stage_links(kid,parent,stage,sid):
    assert KEY_CATALOG[kid][1]==sid and KEY_CATALOG[kid][4]==parent
    assert special_key_stage_reference(kid)==dict(parent_key_id=parent,stage_field=stage,skill_id=sid,runtime_activation_confirmed=False)


@pytest.mark.parametrize('ids,expected,status',[
    ([10340511],[0],'unique_candidate'),([10340512],list(range(1,7)),'multiple_candidates'),
    ([10340511,10340512],[],'conflicting_references'),([10340511,999999999],[0],'partial_evidence'),
    ([999999999],list(range(7)),'no_mapped_evidence'),([],list(range(7)),'no_mapped_evidence')])
def test_rank_candidates_never_promote(ids,expected,status):
    r=rank_tactic_evidence(1034,[dict(skill_id=sid) for sid in ids])
    assert r['rank_candidates']==expected and r['status']==status
    assert not r['rank_confirmed_from_tactics']


def test_account_missing_rank_remains_missing_even_with_unique_tactic_candidate():
    b=synthetic(1034,0,None)
    b.rows['dolls.csv'][0].update(rank='',rank_reference_status='field_absent')
    b.rows['doll_skills.csv']=[dict(doll_id='1034',position='1',skill_id='10340511')]
    original=deepcopy(b.rows)
    r=prepare(b,[1034]); row=r['dolls'][0]
    assert r['members'] is None and row['rank'] is None
    assert row['rank_tactic_evidence']['rank_candidates']==[0]
    assert b.rows==original


def test_display_tie_and_exact_research_input_are_independent():
    p=AccountPanel(complete(base=1,rate='0.5'))
    assert p.calculated_metric(1,'attack')['status']=='display_tie_unverified'
    exact=p.calculated_combat_metric(1,'attack')
    assert exact['value'] is None and exact['exact']==F('2.005')
    assert exact['display_status']=='display_tie_unverified' and not exact['confirmed']


def test_fractional_core_remains_blocked():
    p=AccountPanel(complete(core=F(1,2)))
    assert p.calculated_combat_metric(1,'attack')['status']=='core_rounding_unverified'
    assert p.calculated_combat_metric(1,'attack')['exact'] is None


def _variant_pairs():
    from gfl2tool.services.combat_skill_coefficients import coefficient_reference
    result=[]
    for did,rank in sorted(_rank_catalog()[0]):
        p=doll_combat_profile(revision=REV,doll_id=did,rank=rank)
        current={s['skill_id']:s for s in p['skills']}
        for ref in p['skill_replacement_references']:
            for link in ref['field10_links']:
                a=current[link['source_skill_id']]; b=coefficient_reference(link['variant_skill_id'])
                if any(a[k] for k in ('requires_special_mechanic','skill_components','skill_damage_term','skill_recast_rule')):
                    continue
                if any(row.get('multiplier') is None or not row.get('source_command_summary') or
                       row['source_command_summary']['opcode1_count']!=1 or
                       row['source_command_summary']['literal_attack_arguments']!=[row['raw_coefficient']] for row in (a,b)):
                    continue
                result.append((did,rank,ref['record_id'],a['skill_id'],b['skill_id'],a['raw_coefficient'],b['raw_coefficient']))
    return result


@pytest.mark.parametrize('did,rank,record,source,variant,before_coeff,after_coeff',_variant_pairs())
def test_explicit_variant_direct_component(did,rank,record,source,variant,before_coeff,after_coeff):
    from math import ceil
    from test_doll_damage import case,hit
    from gfl2tool.services.doll_combat.damage import compare_doll_skill_damage
    a=case(did,dict(rank=rank,skill_id=source),dict(rank=rank,skill_id=variant,source_skill_id=source,
        replacement_record_id=record,replacement_confirmed=True),[hit(500)])
    before=deepcopy(a)
    r=compare_doll_skill_damage(**a)
    assert r['expected_total']=={side:ceil(3000*F(coef,1000)*F(3000,3500)*F(3,2))
                                 for side,coef in [('before',before_coeff),('after',after_coeff)]}
    assert r['skill_selections']['after']['source']['replacement_runtime_rule_confirmed'] is False
    assert a==before


@pytest.mark.parametrize('patch',[dict(replacement_confirmed=False),dict(replacement_confirmed=1),
    dict(rank=1),dict(replacement_record_id=5),dict(source_skill_id=10010701),dict(skill_id=10340511),
    dict(skill_id=True),dict(skill_id=10010501)])
def test_explicit_variant_rejects_unreviewed_inputs(patch):
    from test_doll_damage import case,hit
    from gfl2tool.services.doll_combat.damage import compare_doll_skill_damage
    a=case(1001,dict(rank=0,skill_id=10010501),dict(rank=0,skill_id=10010511,source_skill_id=10010501,
        replacement_record_id=100105,replacement_confirmed=True)|patch,[hit()])
    with pytest.raises(ValueError):compare_doll_skill_damage(**a)


def test_special_mechanic_variant_does_not_bypass_chain_guard():
    from gfl2tool.services.doll_combat.damage import _selection
    with pytest.raises(ValueError,match='고유 스킬'):
        _selection(REV,1034,dict(rank=1,skill_id=10340512,source_skill_id=10340502,
            replacement_record_id=103405,replacement_confirmed=True))


def test_exact_tie_account_weapon_rebase_and_replay():
    from gf2_account_import.account_panel import term
    from test_owned_weapons import calculated_fixture,variant
    from gfl2tool.services.doll_combat.team_account_weapons import compare_account_weapons
    b,ids,a,p=calculated_fixture()
    old=p['choices'][0]['weapon_panel_vector']; new=p['choices'][1]['weapon_panel_vector']
    # Force an exact half-hundredth without changing the independently
    # matched weapon or parts components.
    m=a['panel_session']['panel']['private_results'][1051]['metrics']['attack']
    m['base']['terms']['doll']=term(F(1001)-F(old[0]),'growth')
    m['bonus_pp']['terms']['doll']=term(F(1,2)-F(old[1]),'rate')
    panel=AccountPanel(a['panel_session'])
    assert panel.calculated_metric(1051,'attack')['status']=='display_tie_unverified'
    original=deepcopy(a)
    r=compare_account_weapons(b,account=a,pool_token=p['pool_token'],variants=[variant((1051,2))],confirmed_set_candidates=True,panel_mode='calculated')
    assert r['result']['status']=='complete' and a==original
    for i,vector in enumerate((old,new)):
        event=next(e['hit'] for e in r['result']['variants'][i]['best_replay_events'] if e['event']=='confirmed_hit')
        expected=(1001-F(old[0])+F(vector[0]))*(1+(F(1,2)-F(old[1])+F(vector[1]))/100)+3
        assert F(event['panel']['attack'])==expected
