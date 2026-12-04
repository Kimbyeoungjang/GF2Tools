"""Enemy context is per hit, never a second application of observed damage."""
from copy import deepcopy

import pytest

from test_combat_klukai_team import scenario, state
from test_combat_klukai_allies import fixture, result
from test_combat_observed_team import report, run


def buff(bid, stacks=1, source=1):
    return dict(buff_id=bid, source_unit_id=source, stacks=stacks)


def snapshot(n, i, target, stacks=0, rank=6, **changes):
    row = dict(occurrence=n, hit_index=i, target_id=target, isolated_observed=True,
               defense='500.125', stability=dict(maximum=10,before=3,after=0),
               cover=dict(applied=True,reduction_permille=600),
               target_buffs=[buff(340601 if rank<2 else 340602,stacks)] if stacks else [],
               cover_ignore_observed=rank>=4 and n==1)
    row.update(changes)
    return row


def setup(rank=6):
    s = scenario(state(rank), rank)
    s['target_context_observations'] = [snapshot(1,i,t,a,rank) for i,t,a in ((1,91,3),(2,91,3),(3,92,2))]
    return s


@pytest.mark.parametrize('rank', range(7))
def test_rank_and_precision(rank):
    s=setup(rank)
    original=deepcopy(s)
    r=result(s)
    assert original==s
    assert not r['support_observations']['target_context']['incomplete']
    for h,a in zip(r['hits'],(3,3,2)):
        ctx=h['acid_target_context']
        assert ctx['exact_observed_defense']=='4001/8'
        assert ctx['stability']['crossed_zero']
        assert ctx['acid_stack_comparison']==dict(ledger=a,observed=a,error=0)
        assert ctx['target_buffs'][0]['raw_scalars']==([] if rank<2 else [dict(name='shield_armor',coefficient=-10,nominal_value=-10*a)])
        assert ctx['cover_ignore']['raw_coefficient']==(150 if rank>=4 else None)
        assert not ctx['damage_application_confirmed']
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='400'


def test_target_variants_and_separate_raw_scalars():
    s=setup()
    s['target_context_observations'][0]['target_buffs']=[buff(340603,3),buff(105207033),buff(10520403)]
    c=result(s)['hits'][0]['acid_target_context']
    assert {b['buff_id']:{x['name']:x['nominal_value'] for x in b['raw_scalars']} for b in c['target_buffs']}=={340603:{'shield_armor':-30},105207033:{'behit_damage':300},10520403:{'pow':-300,'suppress_damage':-4}}


def test_ally_source_and_separate_hits():
    s=fixture()
    s['target_context_observations']=setup()['target_context_observations']+[snapshot(2,1,91,3),snapshot(3,1,92,2),snapshot(4,1,93)]
    s['target_context_observations'][3]['target_buffs'].append(buff(102107112,source=2))
    r=result(s)
    assert not r['support_observations']['target_context']['incomplete']
    assert next(b for b in r['hits'][3]['acid_target_context']['target_buffs'] if b['buff_id']==102107112)['raw_scalars'][0]['nominal_value']==150
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='650'


def test_cohort_and_missing():
    a,b,c,d,e=(setup() for _ in range(5))
    b['target_context_observations'][0]['defense']=501
    c['target_context_observations'][0]['target_buffs'][0]['stacks']=2
    d['target_context_observations'].pop()
    e['target_context_observations'][0]['cover']=None
    out=report(*(run(s,i,mode='klukai') for i,s in enumerate((a,b,c,d,e),1)))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1],[2]]
    assert out['pending_run_ids']==[3,4,5]
    assert out['runs'][2]['hits'][0]['acid_target_context']['acid_stack_comparison']['error']==-1
    assert out['runs'][4]['support_observations']['target_context']['unresolved_hits'][0]['reasons']==['missing_operand']


def test_legacy_and_empty():
    s=scenario(state())
    assert 'target_context' not in result(s)['support_observations']
    s['target_context_observations']=[]
    assert len(result(s)['support_observations']['target_context']['missing_hits'])==3


@pytest.mark.parametrize('field,value', [('defense',-1),('defense',True),('defense','NaN'),('isolated_observed',1),('target_id',93),('hit_index',4),('occurrence',9),('stability',dict(maximum=10,before=11,after=0)),('stability',dict(maximum=10,before=1,after=True)),('cover',dict(applied=False,reduction_permille=10)),('cover',dict(applied=1,reduction_permille=0)),('cover',dict(applied=True,reduction_permille=1001)),('cover_ignore_observed',1),('target_buffs',[buff(340602,16)]),('target_buffs',[buff(340602,0)]),('target_buffs',[buff(340602,3,2)]),('target_buffs',[buff(102107112,source=1)]),('target_buffs',[buff(340602,3),buff(340603,3)]),('target_buffs',[buff(340602,3),buff(340602,3)]),('target_buffs',[buff(42)]),('target_buffs',[buff(340601,3)])])
def test_invalid(field,value):
    s=setup()
    s['target_context_observations'][0][field]=value
    with pytest.raises(ValueError): result(s)


@pytest.mark.parametrize('rank,bid', [(0,340602),(1,340603),(4,105207033),(5,10520403)])
def test_wrong_rank(rank,bid):
    s=setup(rank)
    s['target_context_observations'][0]['target_buffs']=[buff(bid)]
    with pytest.raises(ValueError): result(s)


def test_duplicate_and_cover_scope():
    s=setup()
    s['target_context_observations'].append(deepcopy(s['target_context_observations'][0]))
    with pytest.raises(ValueError): result(s)
    s=setup(3)
    s['target_context_observations'][0]['cover_ignore_observed']=True
    with pytest.raises(ValueError): result(s)


@pytest.mark.parametrize('field', ['defense','stability','cover','cover_ignore_observed'])
def test_unknown_operand(field):
    s=setup()
    s['target_context_observations'][0][field]=None
    assert result(s)['support_observations']['target_context']['incomplete']


def test_mechty_target_modifiers():
    s=fixture()
    s['target_context_observations']=setup()['target_context_observations']+[snapshot(2,1,91,3),snapshot(3,1,92,2),snapshot(4,1,93)]
    s['target_context_observations'][-1]['target_buffs']=[buff(340902,source=3),buff(341101,source=3)]
    c=result(s)['hits'][-1]['acid_target_context']
    assert [b['raw_scalars'][0]['nominal_value'] for b in c['target_buffs']]==[-300,-250]
    s['target_context_observations'][-1]['target_buffs'][0]['source_unit_id']=1
    with pytest.raises(ValueError): result(s)


def test_stability_raw_comparison():
    r=result(setup())
    a,b=[h['acid_target_context']['stability']['comparison'] for h in r['hits'][:2]]
    assert a==dict(raw_source_skill_id=10520502,nominal_argument=3,simple_cap_candidate=3,observed_minus_simple_cap=0,stability_formula_confirmed=False)
    assert b['nominal_argument'] is None
    s=setup()
    s['target_context_observations'][0]['stability']=dict(maximum=10,before=2,after=1)
    a=result(s)['hits'][0]['acid_target_context']['stability']['comparison']
    assert a['simple_cap_candidate']==2 and a['observed_minus_simple_cap']==-1


def test_mechty_stability_and_fixed_exclusion():
    from test_combat_mechty_attacks import fixture as mechty_fixture
    s=mechty_fixture()
    s['target_context_observations']=setup()['target_context_observations']+[snapshot(2,1,91,3),snapshot(3,1,92,2),snapshot(6,1,93)]
    r=result(s)
    assert not r['support_observations']['target_context']['incomplete']
    assert [h['acid_target_context']['stability']['comparison']['nominal_argument'] for h in r['hits'] if h['unit_id']==2]==[5,5,5]
    assert all('acid_target_context' not in t for t in r['non_hit_damage'])
    s['target_context_observations'].append(snapshot(4,1,91,3))
    with pytest.raises(ValueError): result(s)


def test_peritya_stability_comparison():
    from test_combat_acid_attack_buffs import setup as buff_setup
    s=buff_setup()
    s['target_context_observations']=setup()['target_context_observations']+[snapshot(2,1,91,3),snapshot(3,1,92,2),snapshot(4,1,93)]
    r=result(s)
    h=next(h for h in r['hits'] if h['unit_id']==2)
    c=h['acid_target_context']['stability']['comparison']
    assert c['nominal_argument']==1 and c['observed_minus_simple_cap']==2
    assert h['acid_attack_buffs']['comparisons'][0]['nominal_permille']==300
