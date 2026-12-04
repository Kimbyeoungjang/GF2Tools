from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_loadout_research import resolve_acid_loadout_terms
from test_combat_acid_stacking_research import setup
from test_combat_klukai_allies import result
from test_combat_observed_team import report, run


def context(**kw):
    return dict(dict(confirmed_no_overlap=True, weapon_skill_id=5104921, set_skill_id=1013,
                     state=dict(hp_permille=1000, out_of_turn=True, shielded=False, melee=False, damage_kind='area'),
                     common_key_ids=[901027], key_confirmations={'901027:10270907':True},
                     effective_remolding_ids=[2400301]), **kw)


def with_loadout(**kw):
    s=setup()
    for r in s['stacking_research_observations']:
        r.update(base_scope='excludes_reviewed_terms_equipment_and_resistance', loadout_context=context(**kw))
    return s


def test_combined_exact():
    s=with_loadout()
    saved=deepcopy(s)
    r=result(s)
    assert saved==s
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='400'
    h=r['hits'][0]['acid_stacking_research']
    assert h['status']=='stacking_hypotheses_only'
    assert [(t['origin'],t['scalar'],t['raw_permille']) for t in h['loadout']['terms']]==[
        ('weapon','element_add_poison',100),('set','hit_damage',200),('common_key','outround_dam',70),('remolding','element_add_poison',2)]
    assert Fraction(h['models']['additive_ceil']['exact_damage_factor'])==Fraction(861,500)
    assert Fraction(h['models']['scalar_grouped_ceil']['exact_damage_factor'])==Fraction(7,5)*Fraction(313,250)*Fraction(107,100)
    assert Fraction(h['models']['independent_records_ceil']['exact_damage_factor'])==Fraction(6,5)*Fraction(23,20)*Fraction(11,10)*Fraction(6,5)*Fraction(107,100)*Fraction(501,500)
    assert not r['support_observations']['stacking_research']['incomplete']
    assert all(h['exact_expected_damage'] is None for h in r['hits'])


def test_physical_filter_and_resistance_key():
    hit=result(setup())['hits'][0]
    hit['acid_element_context']['observed_element_id']=0
    c=context(common_key_ids=[901066],key_confirmations={'901066:10660907':True})
    r=resolve_acid_loadout_terms(c,hit,[])
    assert [(t['scalar'],t['raw_permille']) for t in r['terms']]==[('element_add_physics',100)]
    assert sum(x['reason']=='inactive_observed_condition' for x in r['excluded'])==3
    hit['acid_element_context']['observed_element_id']=4
    c=context(common_key_ids=[901023],key_confirmations={'901023:102309071':True})
    r=resolve_acid_loadout_terms(c,hit,[])
    assert all(t['origin']!='common_key' for t in r['terms'])
    assert any(x.get('scalar')=='element_against_ice' and x['reason']=='not_reviewed_damage_scalar' for x in r['excluded'])


def test_effective_operands_not_applied_twice():
    hit=result(setup())['hits'][0]
    r=resolve_acid_loadout_terms(context(weapon_skill_id=5110101,set_skill_id=1018,
        common_key_ids=[901044,901050,91001],key_confirmations={'901044:104409071':True,'901050:105009072':True},
        state=dict(context()['state'],shielded=True),effective_remolding_ids=[2200301]),hit,[])
    assert not r['terms']
    assert not r['unresolved']
    assert {x['reason'] for x in r['excluded']}=={'own_received_damage_not_target','not_reviewed_damage_scalar','panel_only_key'}


@pytest.mark.parametrize('case',['scope','overlap','element','weakness','break','key_owner','key_overlap','key_break','weapon_unknown','missing_state','remolding_duplicate'])
def test_invalid(case):
    s=with_loadout()
    row=s['stacking_research_observations'][0]
    c=row['loadout_context']
    if case=='scope': row['base_scope']='excludes_reviewed_terms_and_resistance'
    elif case=='overlap': c['confirmed_no_overlap']=False
    elif case=='element': c['state']['element']='physical'
    elif case=='weakness': c['state']['hit_weakness_count']=0
    elif case=='break': c['state']['target_stability_broken']=True
    elif case=='key_owner': c['common_key_ids']=[205202]
    elif case=='key_overlap':
        c.update(common_key_ids=[901052],key_confirmations={'901052:105209072':True})
        h=result(setup())['hits'][0]
        with pytest.raises(ValueError,match='중복'):
            resolve_acid_loadout_terms(c,h,[105209072])
        return
    elif case=='key_break': c.update(common_key_ids=[901035],key_confirmations={'901035:100509071':True})
    elif case=='weapon_unknown': c['weapon_skill_id']=999
    elif case=='missing_state': del c['state']['hp_permille']
    elif case=='remolding_duplicate': c['effective_remolding_ids']=[2400301,2400302]
    with pytest.raises(ValueError): result(s)


def test_partial_key_blocks():
    s=with_loadout(common_key_ids=[901001],key_confirmations={'901001:100109071':True})
    r=result(s)
    h=r['hits'][0]['acid_stacking_research']
    assert h['status']=='context_incomplete'
    assert h['loadout']['unresolved'][0]['id']==901001
    assert 'models' not in h
    assert r['support_observations']['stacking_research']['calculated_count']==0
    assert 'pending_followup' in r['coverage_flags']


def test_cohort_loadout():
    a,b,c=(with_loadout() for _ in range(3))
    b['formula_comparison_observations'][0]['observed_critical']=True
    c['stacking_research_observations'][0]['loadout_context']['set_skill_id']=0
    out=report(*(run(s,i,mode='klukai') for i,s in enumerate((a,b,c),1)))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2],[3]]


def test_empty_equipment_matches_legacy():
    a=result(setup())
    b=result(with_loadout(weapon_skill_id=0,set_skill_id=0,common_key_ids=[],key_confirmations={},effective_remolding_ids=[]))
    assert [h['acid_stacking_research']['models'] for h in a['hits']]==[h['acid_stacking_research']['models'] for h in b['hits']]


def test_distinction_uses_only_known_critical_hits():
    s=with_loadout()
    s['formula_comparison_observations'][1]['observed_critical']=None
    r=result(s)
    d=r['support_observations']['stacking_research']['model_distinction']
    assert d['known_critical_hit_count']==2 and d['unknown_critical_hit_count']==1
    assert len(d['pairs'])==36
    assert d['no_exact_match_hit_count']==2
    assert d['exact_match_on_all_conditional_hits']==[]
    assert all(p['distinguishable_count']+p['indistinguishable_count']==2 for p in d['pairs'])
    assert any(p['distinguishable_count']==2 for p in d['pairs'])
    assert not d['formula_selection_confirmed']
    cohort=report(run(s,1,mode='klukai'))['path_cohorts'][0]
    assert cohort['acid_stacking_model_distinction']==d


def test_distinction_exact_ties_and_no_evidence():
    from gfl2tool.services.doll_combat.acid_stacking_research import summarize_model_distinction
    def model(value, error):
        return dict(exact_conditional_prediction=value,exact_signed_error=error)
    rows=[dict(models=dict(a=model('100','0'),b=model('100','0'),c=model('101','-1')))]
    r=summarize_model_distinction(rows)
    assert r['exact_match_on_all_conditional_hits']==['a','b']
    assert r['pairs'][0]==dict(left='a',right='b',indistinguishable_count=1,distinguishable_count=0)
    assert summarize_model_distinction([dict(models=dict(a=model(None,None),b=model(None,None)))])['exact_match_on_all_conditional_hits'] is None
