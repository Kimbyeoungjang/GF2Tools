"""Observed target continuity across independent loadout/action candidates."""
from copy import deepcopy

import pytest

from test_combat_acid_action_matrix import plan, prepared, request
from test_combat_acid_action_matrix_buffs import matrix, kplan, klukai_fixture, support_fixture
from test_combat_acid_special_schedule_validation import setup
from test_combat_acid_vitals import target, state, hit


def attach(r, p, extra=()):
    targets = sorted({h['target_id'] for h in p['mapping']} | set(extra))
    r['target_vitals'] = dict(targets=[target(t,100) for t in targets], pairs=[
        dict(pair_id=a['pair_id'],receipts=[]) for a in p['pairs'] if a['status']=='legal_under_supplied_rules'])


def observe(r, p, damage=10, break_first=False):
    for raw, row in zip(r['target_vitals']['pairs'],p['target_vitals']['pairs'],strict=True):
        states = {t['target_id']:t['initial'] for t in r['target_vitals']['targets']}
        for i, ref in enumerate(row['timeline']):
            assert ref['kind']=='direct'
            old = states[ref['target_id']]
            new = dict(old,hp=max(0,old['hp']-damage))
            if break_first and i==0:
                new.update(stability=0,broken=True)
            raw['receipts'].append(hit(ref,old,new,damage))
            states[ref['target_id']] = new


def fixture():
    b,r = support_fixture()
    attach(r,plan(b,r,support=True)['action_matrix'])
    return b,r


def test_direct_support_and_dynamic_stability():
    b,r=fixture()
    p=plan(b,r,support=True)['action_matrix']
    assert not p['target_vitals']['all_timelines_observed']
    observe(r,p,break_first=True)
    original=deepcopy(r)
    p=plan(b,r,support=True)['action_matrix']
    assert r==original
    assert p['target_vitals']['all_timelines_observed']
    assert not p['target_vitals']['all_battle_damage_observed']
    for row in p['target_vitals']['pairs']:
        assert row['observed_hit_totals']['direct']['observed_damage']==30
        assert row['observed_hit_totals']['support']['observed_damage']==30
        assert row['observed_combined_hit_totals']==dict(hit_count=6,observed_damage=60,effective_hp_loss=60,overkill=0)
        assert row['final_targets'][1]==state(80,0,True)
    cases=prepared(b,r,support=True)
    for v in p['target_vitals']['pairs']:
        for receipt in v['receipts']:
            cases[receipt['case_id']-1]['state']['target_stability_broken']=receipt['before']['broken']
    out=plan(b,r,cases,support=True)
    assert out['planned_count']==12, out['blocked']
    e=out['action_matrix']['evaluation']
    assert e['status']=='blocked_target_vitals_research' and not e['models'] and not e['pairs']
    case=next(c for c in cases if c['state']['target_stability_broken'])
    case['state']['target_stability_broken']=False
    with pytest.raises(ValueError,match='붕괴'):
        plan(b,r,cases,support=True)


def test_candidate_observation_isolation_and_partial_prefix():
    b,r=fixture(); p=plan(b,r,support=True)['action_matrix']
    observe(r,p)
    r['target_vitals']['pairs'][1]['receipts'].clear()
    p=plan(b,r,support=True)['action_matrix']['target_vitals']
    assert not p['all_timelines_observed']
    assert p['pairs'][0]['complete'] and not p['pairs'][1]['complete']
    assert p['pairs'][0]['final_targets'][1]['hp']==80
    assert p['pairs'][1]['final_targets'][1]['hp']==100
    assert p['pairs'][1]['observed_combined_hit_totals']['hit_count']==0


@pytest.mark.parametrize('change',[lambda p:p.pop(),lambda p:p[1].update(pair_id=1),lambda p:p[0].update(pair_id=True),lambda p:p[0].update(pair_id=99)])
def test_pair_coverage(change):
    b,r=fixture(); change(r['target_vitals']['pairs'])
    with pytest.raises(ValueError): plan(b,r,support=True)


@pytest.mark.parametrize('change',[lambda t:t.pop(),lambda t:t.append(deepcopy(t[0])),lambda t:t[0].update(max_hp=99),lambda t:t[0]['initial'].update(broken=1)])
def test_common_initial_scenario_validation(change):
    b,r=fixture(); change(r['target_vitals']['targets'])
    with pytest.raises(ValueError): plan(b,r,support=True)


def test_nominal_opt_in_required():
    b,r=request(); r['target_vitals']=dict(targets=[],pairs=[])
    with pytest.raises(ValueError,match='명목 타격'): plan(b,r)


def test_receipt_token_and_cross_pair_case_id():
    b,r=fixture(); p=plan(b,r,support=True)['action_matrix']; observe(r,p)
    cases=prepared(b,r,support=True)
    r['target_vitals']['pairs'][0]['receipts'].pop()
    with pytest.raises(ValueError,match='토큰'): plan(b,r,cases,support=True)
    r.pop('input_matrix_token')
    r['target_vitals']['pairs'][1]['receipts'][0]['case_id']=1
    with pytest.raises(ValueError,match='순서'): plan(b,r,support=True)


def test_external_recovery_separated_from_hit_totals():
    b,r=fixture(); p=plan(b,r,support=True)['action_matrix']
    observe(r,p)
    receipts=r['target_vitals']['pairs'][0]['receipts']
    # First direct hit on target 1 leaves 90 HP; recovery before its support hit.
    idx=next(i for i,h in enumerate(receipts[1:],1) if h['target_id']==1)
    receipts[idx]['before']=state(95)
    receipts[idx]['after']=state(85)
    receipts.insert(idx,dict(kind='external',before_index=idx+1,target_id=1,reason='recovery',before=state(90),after=state(95)))
    row=plan(b,r,support=True)['action_matrix']['target_vitals']['pairs'][0]
    assert row['external_hp_changes']==dict(hp_loss=0,hp_recovery=5)
    assert row['observed_combined_hit_totals']['effective_hp_loss']==60
    assert row['final_targets'][1]['hp']==85


def special_fixture():
    b,s=setup(); events=s.pop('special_plan')['variants']; r=matrix(s); r['extended_state']=True
    p=kplan(b,r)['action_matrix']
    r['special_plan']=dict(declared_complete=True,pairs=[dict(pair_id=i,events=c['events']) for i,c in enumerate(events,1)])
    attach(r,p)
    return b,r


def observe_special(r,p):
    for raw,row in zip(r['target_vitals']['pairs'],p['target_vitals']['pairs'],strict=True):
        states={t['target_id']:t['initial'] for t in r['target_vitals']['targets']}
        for ref in row['timeline']:
            kind=ref['kind']
            if kind=='death':
                raw['receipts'].append(dict(kind=kind,occurrence=ref['occurrence'],target_id=ref['target_id']))
            elif kind=='recast_check':
                raw['receipts'].append(dict(kind=kind,turn=ref['turn'],action_index=ref['action_index']))
            else:
                tid=ref['target_id']; old=states[tid]
                damage=120 if kind=='special' and ref['special_kind']=='acid_tick' else 120 if kind=='direct' and tid==2 and ref['action_index']==1 else 10
                new=dict(old,hp=max(0,old['hp']-damage))
                raw['receipts'].append(hit(ref,old,new,damage)); states[tid]=new


def test_special_and_recast_observed_death_consistency():
    b,r=special_fixture(); p=kplan(b,r)['action_matrix']
    assert [h['kind'] for h in p['target_vitals']['pairs'][0]['timeline']]==['direct','direct','special','death','special','recast_check','direct']
    # The existing example kills target 2 directly but also hits it with the
    # later explosion. This must be rejected instead of accepting a dead hit.
    observe_special(r,p)
    with pytest.raises(ValueError,match='사망 대상'): kplan(b,r)


def test_recast_observations_no_inferred_kills():
    from test_combat_acid_action_matrix_extended import recast_matrix
    b,r=recast_matrix(); p=kplan(b,r)['action_matrix']; attach(r,p)
    p=kplan(b,r)['action_matrix']
    for cfg,row in zip(r['target_vitals']['pairs'],p['target_vitals']['pairs'],strict=True):
        states={t['target_id']:t['initial'] for t in r['target_vitals']['targets']}
        for ref in row['timeline']:
            if ref['kind']=='recast_check':
                cfg['receipts'].append(dict(kind='recast_check',turn=ref['turn'],action_index=ref['action_index']))
            else:
                tid=ref['target_id']; old=states[tid]; damage=120 if tid in (1,2) else 10
                new=dict(old,hp=max(0,old['hp']-damage)); cfg['receipts'].append(hit(ref,old,new,damage)); states[tid]=new
    v=kplan(b,r)['action_matrix']['target_vitals']
    assert v['all_timelines_observed']
    assert all(len(x['observed_deaths'])==2 for x in v['pairs'])
    assert all(x['observed_hit_totals']['direct']['overkill']==40 for x in v['pairs'])
    first=r['target_vitals']['pairs'][0]['receipts'][0]
    first.update(damage=99,after=state(1))
    with pytest.raises(ValueError,match='처치'): kplan(b,r)


def test_special_death_chain_and_overkill_summary():
    b,s=setup(); events=s.pop('special_plan')['variants']
    s['rounds'][0].pop()
    for model in s['state_models']:
        model['nominal']['facts'].pop()
        model['nominal']['klukai_recasts'].clear()
    r=matrix(s); r['extended_state']=True
    p=kplan(b,r)['action_matrix']
    r['special_plan']=dict(declared_complete=True,pairs=[dict(pair_id=i,events=c['events']) for i,c in enumerate(events,1)])
    attach(r,p)
    p=kplan(b,r)['action_matrix']
    for cfg,row in zip(r['target_vitals']['pairs'],p['target_vitals']['pairs'],strict=True):
        states={t['target_id']:t['initial'] for t in r['target_vitals']['targets']}
        for ref in row['timeline']:
            if ref['kind']=='death':
                cfg['receipts'].append(dict(kind='death',occurrence=ref['occurrence'],target_id=ref['target_id']))
                continue
            tid=ref['target_id']; old=states[tid]
            damage=120 if ref['kind']=='special' else 10
            new=dict(old,hp=max(0,old['hp']-damage)); cfg['receipts'].append(hit(ref,old,new,damage)); states[tid]=new
    v=kplan(b,r)['action_matrix']['target_vitals']
    assert v['all_timelines_observed'] and not v['all_battle_damage_observed']
    for row in v['pairs']:
        assert row['special_bases_available']
        assert row['observed_hit_totals']['special']==dict(hit_count=2,observed_damage=240,effective_hp_loss=180,overkill=60)
        assert row['observed_deaths'][0]['linked_death_burst_occurrence']==4
        assert row['observed_deaths'][1]['parent_death_id']==1
        assert row['unlinked_death_ids']==[2]


def test_reordered_candidates_use_shared_initial_targets():
    b,r=klukai_fixture(); p=kplan(b,r)['action_matrix']; attach(r,p)
    p=kplan(b,r)['action_matrix']; observe(r,p)
    v=kplan(b,r)['action_matrix']['target_vitals']
    assert v['all_timelines_observed']
    assert [[h['target_id'] for h in a['timeline']] for a in v['pairs']]==[[1,2],[2,1]]*2
    assert all(x['final_targets']=={1:state(90),2:state(90)} for x in v['pairs'])
