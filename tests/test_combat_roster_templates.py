"""Compact skill discovery and reviewed account roster integration."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.roster_templates import (
    inspect_account_roster_templates, search_reviewed_account_roster)
from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.cli import build_parser
from test_combat_roster_search import account_data


def inputs():
    bundle, session, request = account_data()
    discovery = inspect_account_roster_templates(bundle, revision=request['revision'])
    review = deepcopy(discovery['dolls'][0]['review_draft'])
    review.update(initial_points=3, point_cap=6, confirmed_opening_state=True)
    review['skills'] = review['skills'][:1]
    review['skills'][0].update(spent_points=0, cooldown_on_use=0, initial_cooldown=0,
        element='physical', attack_type='single', weakness_count=0, confirmed_direct_component_only=True)
    return bundle, session, request, review


def search(bundle, session, request, reviews, **kwargs):
    req = {k:v for k,v in request.items() if k!='templates'}
    return search_reviewed_account_roster(bundle, **req, reviews=reviews, panel_session=session, **kwargs)


def test_current_rank_discovery_and_draft_is_not_confirmed():
    b, _, d = account_data()
    r = inspect_account_roster_templates(b,revision=d['revision'])
    doll = r['dolls'][0]
    assert r['pool']==[1051] and doll['rank']==0 and doll['key_ids']==[]
    assert {x['skill_id'] for x in doll['skills']} == {x['skill_id'] for x in _rank_catalog()[0][1051,0] if 1<=x['position']<=4}
    assert len(doll['review_draft']['skills'])==2
    assert doll['review_draft']['initial_points'] is None
    assert all(s['spent_points'] is None and s['cooldown_on_use'] is None and not s['confirmed_direct_component_only'] for s in doll['review_draft']['skills'])
    assert all(s['raw_resource_fields']['cost_confirmed'] is False for s in doll['skills'])


def test_compact_result_matches_manual_template():
    b,s,d,review=inputs()
    # Match the established RC489 fixture exactly.
    old = search_roster(**d,bundle=b,panel_session=s)
    new = search(b,s,d,[review])
    assert new['ranking']==old['ranking']==[[1051]]
    assert new['results'][0]['expected_damage']==old['results'][0]['expected_damage']
    assert new['results'][0]['panel_coverage']==old['results'][0]['panel_coverage']
    assert not new['full_combat_coverage']
    coverage=new['skill_coverage'][0]
    assert coverage['included_skill_ids']==[10510101]
    assert len(coverage['omitted_skills'])==3


def test_two_confirmed_skills_compete():
    b,s,d,review=inputs()
    second=deepcopy(review['skills'][0])
    second.update(skill_id=10510501, cooldown_on_use=2)
    review['skills'].append(second)
    r=search(b,s,d,[review])
    assert r['results'][0]['status']=='ranked'
    assert r['results'][0]['ranked_orders']==2
    assert r['results'][0]['best_orders'][0][0]['action_id']=='1051:skill-10510501'
    assert len(r['skill_coverage'][0]['omitted_skills'])==2


def test_missing_review_remains_unranked_manual_can_be_reused():
    b,s,d,_=inputs()
    r=search(b,s,d,[])
    assert r['ranking']==[] and r['missing_templates'][0]['doll_id']==1051
    r=search(b,s,d,[],templates=d['templates'])
    assert r['ranking']==[[1051]]


@pytest.mark.parametrize('fault',['stale_rank','stale_keys','missing_opening','unconfirmed','cost','cooldown','element','weakness','wrong_skill','duplicate_skill','guard','key_confirmation','duplicate_doll','duplicate_manual'])
def test_review_rejects_incomplete_or_stale_input(fault):
    b,s,d,review=inputs()
    skill=review['skills'][0]
    kwargs={}
    if fault=='stale_rank':review['rank']=1
    elif fault=='stale_keys':review['expected_key_ids']=[921051]
    elif fault=='missing_opening':review['confirmed_opening_state']=False
    elif fault=='unconfirmed':skill['confirmed_direct_component_only']=False
    elif fault=='cost':skill['spent_points']=None
    elif fault=='cooldown':skill['initial_cooldown']=None
    elif fault=='element':skill['element']='burn'
    elif fault=='weakness':skill['weakness_count']=3
    elif fault=='wrong_skill':skill['skill_id']=10510401
    elif fault=='duplicate_skill':review['skills'].append(deepcopy(skill))
    elif fault=='guard':skill['guard_state']={'hp_permille':1000}
    elif fault=='key_confirmation':skill['key_confirmations']={'1:1':False}
    elif fault=='duplicate_manual':kwargs['templates']=d['templates']
    with pytest.raises(ValueError):search(b,s,d,[review,deepcopy(review)] if fault=='duplicate_doll' else [review],**kwargs)


def test_unknown_rank_and_incomplete_account():
    b,s,d,review=inputs()
    b.rows['dolls.csv'][0]['rank_reference_status']='unknown'
    r=inspect_account_roster_templates(b,revision=d['revision'])
    assert r['dolls'][0]['review_draft'] is None
    with pytest.raises(ValueError):search(b,s,d,[review])
    with pytest.raises(ValueError):inspect_account_roster_templates(b,revision=d['revision'],pool=[1021])


def test_cli_parser():
    for name in ('combat-roster-template-review','combat-roster-reviewed-search'):
        assert build_parser().parse_args([name,'request.json','--bundle','account.zip']).cmd==name


def test_compact_review_path_budget_account_binding():
    b,s,d,review=inputs()
    second=deepcopy(review['skills'][0])
    second.update(skill_id=10510501, cooldown_on_use=2)
    review['skills'].append(second)
    result=search(b,s,d,[review],path_budget=1)
    row=result['results'][0]
    assert result['team_coverage_complete'] and not result['candidate_coverage_complete']
    assert result['ranking_scope']=='partial_path_comparison'
    assert row['declared_orders']==2 and row['evaluated_orders']==1 and row['ranked_orders']==1
    assert row['panel_coverage'][0]['panel']['attack']=='228.766'
