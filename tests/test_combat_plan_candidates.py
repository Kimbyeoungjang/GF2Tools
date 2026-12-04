from copy import deepcopy
import json
import pytest
from gfl2tool.services.combat_plan_candidates import SCHEMA, compare_plan_candidates
from test_combat_plan_review import make_review


def candidate(name,a,b):
    review=make_review()
    review['members']['1']['after']['attack']=a
    review['members']['2']['after']['attack']=b
    return {'name':name,'review':review}


def test_candidate_dominance_and_no_member_mixing():
    data={'schema':SCHEMA,'candidates':[candidate('unsafe',110,300),candidate('safe',120,120),candidate('dominated',115,115),candidate('tradeoff',130,105)]}
    original=deepcopy(data)
    r=compare_plan_candidates(**data)
    assert r['eligible_improving_candidates']==['safe','dominated','tradeoff']
    assert r['dominated_by']=={'dominated':['safe']}
    assert r['pareto_front']==['safe','tradeoff'] and r['unique_research_choice'] is None
    assert not r['retain_current_if_no_improvement'] and data==original
    data['candidates'].append(candidate('better',140,140))
    r=compare_plan_candidates(**data)
    assert r['pareto_front']==['better'] and r['unique_research_choice']=='better'


def test_unsafe_candidates_retain_baseline():
    r=compare_plan_candidates(schema=SCHEMA,candidates=[candidate('a',110,300),candidate('b',114,400)])
    assert r['pareto_front']==[] and r['retain_current_if_no_improvement']


def test_equal_candidates_remain_tied():
    r=compare_plan_candidates(schema=SCHEMA,candidates=[candidate('a',120,130),candidate('b',120,130)])
    assert r['pareto_front']==['a','b'] and r['unique_research_choice'] is None


@pytest.mark.parametrize('change',['baseline_attack','baseline_gear','baseline_state','baseline_bonus','defense','count','condition_name','duplicate_name','missing_member','invalid_state'])
def test_incomparable_candidates_are_rejected(change):
    a,b=candidate('a',120,130),candidate('b',130,120)
    review=b['review']
    hit=review['scenarios'][0]['members']['1'][0]
    if change=='baseline_attack':review['members']['1']['before']['attack']=101
    if change=='baseline_gear':review['members']['1']['equipment']['before']['weapon_skill_id']=0
    if change=='baseline_state':hit['before_state']['hp_permille']=500
    if change=='baseline_bonus':hit['before']['damage_bonus_percent']=1
    if change=='defense':hit['target_defense']=500
    if change=='count':hit['count']=2
    if change=='condition_name':review['scenarios'][0]['name']='other'
    if change=='duplicate_name':b['name']='a'
    if change=='missing_member':review['scenarios'][0]['members'].pop('2')
    if change=='invalid_state':hit['after_state'].pop('hp_permille')
    with pytest.raises(ValueError):
        compare_plan_candidates(schema=SCHEMA,candidates=[a,b])


def test_order_of_conditions_and_members_does_not_change_alignment():
    a,b=candidate('a',120,120),candidate('b',130,130)
    b['review']['scenarios'].reverse()
    b['review']['members']=dict(reversed(list(b['review']['members'].items())))
    r=compare_plan_candidates(schema=SCHEMA,candidates=[a,b])
    assert r['pareto_front']==['b']


def test_cli_candidates(tmp_path,capsys):
    from gfl2tool.cli import main
    path=tmp_path/'candidates.json'
    path.write_text(json.dumps({'schema':SCHEMA,'candidates':[candidate('a',120,120),candidate('b',130,130)]}),encoding='utf-8')
    main(['combat-plan-candidates',str(path)])
    r=json.loads(capsys.readouterr().out)
    assert r['unique_research_choice']=='b'
