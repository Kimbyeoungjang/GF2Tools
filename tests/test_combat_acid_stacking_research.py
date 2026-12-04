from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_stacking_research import _terms, _predictions
from test_combat_acid_formula_comparison import scenario, row
from test_combat_acid_attack_buffs import receipt
from test_combat_acid_target_context import buff, snapshot
from test_combat_acid_element_context import element
from test_combat_klukai_allies import result
from test_combat_observed_team import report, run


def stacking(n, i, target, **kw):
    return dict(dict(occurrence=n, hit_index=i, target_id=target, isolated_observed=True,
                     base_scope='excludes_reviewed_terms_and_resistance', base_bonus_percent=20,
                     resistance_model='omit'), **kw)


def setup(rank=6):
    s = scenario(rank)
    bid = 10520801 if rank < 2 else 10520802
    s['attack_buff_observations'] = [receipt(1,i,(bid,3)) for i in (1,2,3)]
    s['stacking_research_observations'] = [stacking(1,i,t) for i,t in ((1,91),(2,91),(3,92))]
    return s


@pytest.mark.parametrize('rank',range(7))
def test_rank_and_exact(rank):
    s = setup(rank)
    saved = deepcopy(s)
    r = result(s)
    assert saved == s
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '400'
    h = r['hits'][0]
    c = h['acid_stacking_research']
    assert c['status'] == 'stacking_hypotheses_only'
    assert len(c['models']) == 9
    assert c['models']['additive_ceil']['exact_damage_factor'] == '27/20'
    assert c['models']['scalar_grouped_ceil']['exact_damage_factor'] == '69/50'
    assert c['models']['independent_records_ceil']['exact_damage_factor'] == '69/50'
    assert h['acid_formula_comparison']['inputs']['damage_bonus_percent'] == '0'
    assert not r['support_observations']['stacking_research']['incomplete']
    assert all(h['exact_expected_damage'] is None for h in r['hits'])


def test_target_and_resistance():
    s = setup()
    s['target_context_observations'][0]['target_buffs'] += [buff(105207033),buff(10520403)]
    s['element_context_observations'][0]['resistance_raw'] = -250
    s['stacking_research_observations'][0]['resistance_model'] = 'assume_effective_permille'
    r = result(s)
    c = r['hits'][0]['acid_stacking_research']
    assert c['exact_resistance_factor'] == '5/4'
    assert {x['scalar'] for x in c['terms']} == {'element_add_poison','behit_damage'}
    assert {x['scalar'] for x in c['excluded']} == {'shield_armor','pow','suppress_damage'}
    assert c['models']['additive_ceil']['exact_damage_factor'] == '33/16'
    assert c['models']['scalar_grouped_ceil']['exact_damage_factor'] == '897/400'
    assert r['hits'][0]['acid_formula_comparison']['exact_normal_hit'] == '294'


def test_physical_and_received_terms():
    h = deepcopy(result(setup())['hits'][0])
    h['acid_element_context']['observed_element_id'] = 0
    h['acid_attack_buffs']['comparisons'].append(dict(buff_id=123,scalar='hit_damage',observed_permille=100))
    active = [dict(recipient_id=1, source_unit_id=2, buff_id=1051072, nominal_scalar='hit_damage', nominal_permille=300),
              dict(recipient_id=1, source_unit_id=2, buff_id=1051091815, nominal_scalar='element_add_poison', nominal_permille=150),
              dict(recipient_id=2, source_unit_id=2, buff_id=1051072, nominal_scalar='hit_damage', nominal_permille=300)]
    terms, excluded = _terms(h,active)
    assert [t['raw_permille'] for t in terms] == [100,300]
    assert sum(t['reason']=='not_acid_hit' for t in excluded) == 2
    models = _predictions(h,Fraction(1,5),terms,Fraction(1))
    assert models['additive_ceil']['exact_damage_factor'] == '8/5'
    assert models['independent_records_ceil']['exact_damage_factor'] == '429/250'


def test_received_integration():
    from test_combat_mechty_buffs import night, buff as mbuff
    from test_combat_klukai_unified import direct
    s=night()
    s['mechty_buff_observations'].append(mbuff(44,'activate',1051072,1,None,dict(stacks=1,remaining_confirmed_ticks=None),parent_buff_id=105107))
    s['state']['chain']['events'].append(direct(45,99,10520703,93,900,800))
    s['mechty_buff_observations'].append(mbuff(46,'consume',1051072,1,dict(stacks=1,remaining_confirmed_ticks=None),None,attack_occurrence=45))
    s['event_turns'] += [dict(occurrence=n,turn=1) for n in (44,45,46)]
    s['event_turns'].sort(key=lambda e:e['occurrence'])
    s['attack_buff_observations']=[receipt(10,i,(10520802,3)) for i in (1,2,3)]+[receipt(45,1,(10520802,3))]
    prior=result(s)
    h=next(h for h in prior['hits'] if h['occurrence']==45)
    point=next(p for p in prior['observed_context']['checkpoints'] if p['occurrence']==h['pre_event_context_occurrence'])
    stacks=point['klukai_effects']['passive']['targets'][93]['acid']
    s['target_context_observations']=[snapshot(45,1,93,stacks,cover_ignore_observed=False)]
    s['element_context_observations']=[element(45,1,93)]
    s['formula_comparison_observations']=[row(45,1,93)]
    s['stacking_research_observations']=[stacking(45,1,93)]
    c=next(h['acid_stacking_research'] for h in result(s)['hits'] if h['occurrence']==45)
    assert c['status']=='stacking_hypotheses_only'
    assert [(t['buff_id'],t['raw_permille']) for t in c['terms'] if t['origin']=='received']==[(1051072,300)]
    assert any(t['buff_id']==105107 for t in c['excluded'])


def test_rounding_and_critical_unknown():
    s=setup()
    s['formula_comparison_observations'][0]['observed_critical']=None
    c=result(s)['hits'][0]['acid_stacking_research']['models']
    for name in ('additive','scalar_grouped','independent_records'):
        a,b,d=(c[name+'_'+mode] for mode in ('ceil','floor','half_up'))
        assert int(a['exact_normal_hit'])-int(b['exact_normal_hit']) in (0,1)
        assert int(b['exact_normal_hit'])<=int(d['exact_normal_hit'])<=int(a['exact_normal_hit'])
        assert a['exact_signed_error'] is None
    s['formula_comparison_observations'][0]['observed_critical']=True
    c=result(s)['hits'][0]['acid_stacking_research']['models']['additive_ceil']
    assert c['exact_conditional_prediction']==c['exact_critical_hit']


@pytest.mark.parametrize('case',['missing_local','missing_formula_context','negative_resistance','missing_row','legacy'])
def test_incomplete(case):
    s=setup()
    if case=='missing_local': s['attack_buff_observations'].pop(0)
    elif case=='missing_formula_context': s['element_context_observations'][0]['element_id']=None
    elif case=='negative_resistance':
        s['element_context_observations'][0]['resistance_raw']=1001
        s['stacking_research_observations'][0]['resistance_model']='assume_effective_permille'
    elif case=='missing_row': s['stacking_research_observations'].pop(0)
    else:
        del s['stacking_research_observations']
        assert 'stacking_research' not in result(s)['support_observations']
        return
    r=result(s)
    assert r['support_observations']['stacking_research']['incomplete']
    assert 'pending_followup' in r['coverage_flags']
    assert r['support_observations']['stacking_research']['calculated_count']==2


@pytest.mark.parametrize('field,value',[('base_scope','final'),('base_bonus_percent',True),('base_bonus_percent',-101),('resistance_model','confirmed'),('target_id',93),('occurrence',99),('isolated_observed',1),('hit_index',4)])
def test_invalid(field,value):
    s=setup()
    s['stacking_research_observations'][0][field]=value
    with pytest.raises(ValueError): result(s)


def test_cohorts_and_duplicates():
    a,b,c,d=(setup() for _ in range(4))
    b['formula_comparison_observations'][0]['observed_critical']=True
    c['stacking_research_observations'][0]['base_bonus_percent']=30
    d['stacking_research_observations'].pop()
    out=report(*(run(s,i,mode='klukai') for i,s in enumerate((a,b,c,d),1)))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2],[3]]
    assert out['pending_run_ids']==[4]
    assert out['path_cohorts'][0]['acid_stacking_research']['additive_ceil']['conditional_compared_count']==6
    a['stacking_research_observations'].append(deepcopy(a['stacking_research_observations'][0]))
    with pytest.raises(ValueError): result(a)


def test_peritya_physical_integration():
    from test_combat_acid_attack_buffs import setup as buff_setup
    s=buff_setup()
    s['members'].pop()
    s['ally_attacks'].pop()
    s['state']['chain']['events'] = [e for e in s['state']['chain']['events'] if e['occurrence']<=2]
    s['state']['events'] = [e for e in s['state']['events'] if e['occurrence']==6]
    s['event_turns'] = [e for e in s['event_turns'] if e['occurrence'] in (1,2,6)]
    base=scenario()
    s['target_context_observations']=base['target_context_observations']+[snapshot(2,1,91,3)]
    s['element_context_observations']=base['element_context_observations']+[element(2,1,91,0)]
    s['formula_comparison_observations']=base['formula_comparison_observations']+[row(2,1,91)]
    s['stacking_research_observations']=setup()['stacking_research_observations']+[stacking(2,1,91)]
    r=result(s)
    h=next(h for h in r['hits'] if h['unit_id']==2)
    c=h['acid_stacking_research']
    assert c['status']=='stacking_hypotheses_only'
    assert c['models']['additive_ceil']['exact_damage_factor']=='3/2'
    assert c['models']['independent_records_ceil']['exact_damage_factor']=='39/25'
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='450'


def test_mechty_missing_ledger_blocks():
    s=setup()
    s['members'].append(dict(unit_id=3,doll_id=1051,rank=0))
    r=result(s)
    assert r['support_observations']['stacking_research']['calculated_count']==0
    assert all('mechty_buff_ledger_missing_or_incomplete' in h['acid_stacking_research']['reasons'] for h in r['hits'])


def test_resistance_bounds_and_zero():
    s=setup()
    s['element_context_observations'][0]['resistance_raw']=1000
    s['stacking_research_observations'][0]['resistance_model']='assume_effective_permille'
    c=result(s)['hits'][0]['acid_stacking_research']
    assert c['exact_resistance_factor']=='0'
    assert all(m['exact_normal_hit']=='0' and m['exact_critical_hit']=='0' for m in c['models'].values())
