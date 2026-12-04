"""Explicit partial incoming action, without inferring automatic interruptions."""
from copy import deepcopy
import pytest
from test_combat_makiatto_alva_survival import survival_case
from test_combat_makiatto_alva_stability import stability_case
from test_combat_makiatto_sequence import run, ev, ambush
from test_combat_makiatto_alva_counter import counter, damage
from test_combat_makiatto_trials import trial, run as repeated


def close_case(rank=6, counts=(2,2), observed=1):
    es, _, _ = survival_case(rank, counts)
    end = es[8+observed-1]['occurrence']+1 if observed else es[7]['occurrence']+1
    outcome = 'cancelled' if observed == 0 else 'executed' if observed == sum(counts) else 'interrupted'
    return es[:8+observed]+[ev(end, 'enemy_action_end', action_id=1, outcome=outcome,
                             **({'interruption_observed': True} if outcome == 'interrupted' else {}))]


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('counts,observed', [((2,2),0),((2,2),1),((2,2),2),((2,2),3),((2,2),4),((1,3),2),((3,1),3)])
def test_resolution(rank, counts, observed):
    es = close_case(rank, counts, observed)
    original = deepcopy(es)
    out = run(es, 0)
    r = out['actions'][1]['ally_hit_resolution']
    assert r['planned'] == sum(counts)
    assert r['observed'] == observed and r['unexecuted'] == sum(counts)-observed
    assert r['interruption_observed'] == (0 < observed < sum(counts))
    assert sum(v['observed'] for v in r['recipients']) == observed
    assert out['ally_survival_ledger']['hit_count'] == observed
    assert out['open_action_ids'] == [] and es == original
    assert not r['automatic_rule_confirmed']
    assert out['observations'][-1]['ally_hit_resolution'] == r


@pytest.mark.parametrize('bad', ['missing_proof','false_proof','int_proof','zero_hits','all_hits','cancel_after_hit','execute_partial','proof_on_cancel','legacy','wrong_action','after_end','ice_end'])
def test_invalid_resolution(bad):
    es = close_case(observed=1)
    if bad == 'missing_proof': del es[-1]['interruption_observed']
    elif bad == 'false_proof': es[-1]['interruption_observed'] = False
    elif bad == 'int_proof': es[-1]['interruption_observed'] = 1
    elif bad in ('zero_hits','all_hits'):
        es = close_case(observed=0 if bad == 'zero_hits' else 4)
        es[-1].update(outcome='interrupted',interruption_observed=True)
    elif bad in ('cancel_after_hit','execute_partial'):
        es[-1]['outcome'] = 'cancelled' if bad == 'cancel_after_hit' else 'executed'
        del es[-1]['interruption_observed']
    elif bad == 'proof_on_cancel':
        es = close_case(observed=0)
        es[-1]['interruption_observed'] = True
    elif bad == 'legacy':
        es = stability_case()
        es[-1].update(outcome='interrupted',interruption_observed=True)
    elif bad == 'wrong_action': es[-1]['action_id'] = 2
    elif bad == 'after_end': es.append(dict(es[-2],occurrence=es[-1]['occurrence']+1))
    elif bad == 'ice_end':
        es.append(ev(es[-1]['occurrence']+1,'enemy_ice_end',action_id=1,buffs_after=[],isolated_observed=True))
    with pytest.raises(ValueError): run(es, 0)


@pytest.mark.parametrize('kind',['counter','ambush'])
@pytest.mark.parametrize('observed',[1,2,3])
def test_no_attack_before_hit_after_partial(kind, observed):
    es = close_case(observed=observed)
    n = es[-1]['occurrence']
    reaction = counter(n,6) if kind == 'counter' else ambush(n,0,bid=None)
    if kind == 'counter': reaction['provider_hp'] = 2000-50*(observed//2)
    es.insert(-1,reaction)
    es[-1]['occurrence'] += 1
    with pytest.raises(ValueError,match='안정 피해 이후'): run(es,0)


@pytest.mark.parametrize('incoming',[True,False])
def test_counter_kill_before_incoming(incoming):
    es = stability_case()
    es.insert(6,ev(7,'target_state',target_id=91,before=None,after=dict(hp=100,shield=0,stability=10)))
    for e in es[7:]: e['occurrence']+=1
    es[7]['ally_hit_plan']=[dict(recipient_id=2,hit_count=2)]
    c=counter(9,6)
    hit=ev(10,'alva_counter_damage',counter_occurrence=9,target_id=91,damage=damage(500,100,0,False),
           target_after=dict(hp=0,shield=0,stability=6))
    es=es[:8]+[c,hit]+([dict(es[-2],occurrence=11,hit_index=1)] if incoming else [])
    es.append(ev(len(es)+1,'enemy_action_end',action_id=1,outcome='interrupted' if incoming else 'cancelled',
                 **({'interruption_observed':True} if incoming else {})))
    if incoming:
        with pytest.raises(ValueError,match='체력 0'): run(es,0)
    else:
        out=run(es,0)
        assert out['actions'][1]['ally_hit_resolution']['unexecuted']==2
        assert out['target_ledger']['targets'][91]['hp']==0


def test_repeated_resolutions():
    out=repeated([trial(i+1,close_case(observed=n)) for i,n in enumerate((0,1,4))])
    assert [r['outcome'] for r in out['ally_hit_resolutions']]==['cancelled','interrupted','executed']
    assert [r['unexecuted'] for r in out['ally_hit_resolutions']]==[4,3,0]
    assert len(out['ally_survival_samples'])==5
    assert len(out['ally_stability_samples'])==5
    assert all(r['ally_hit_resolution_count']==1 for r in out['runs'])


@pytest.mark.parametrize('hp,reported,allowed', [(1000,1000,True),(999,1000,False),(0,1000,False)])
@pytest.mark.parametrize('kind',['direct','echo'])
def test_active_provider_survival(hp, reported, allowed, kind):
    from test_combat_makiatto_alva_echo import events, direct
    from test_combat_makiatto_targets import state, values
    from test_combat_makiatto_alva_survival import snapshot
    if kind == 'echo':
        es=events(6,count=1)
    else:
        es=events(6,count=0)[:2]+[state(3,91,values(700,100,10)),
            ev(4,'alva_direct_attack',provider_rank=6,provider_hp=reported,receipt=direct(6),target_after=values(200,0,8))]
    es[-1]['provider_hp']=reported
    es.insert(2,ev(3,'ally_stability_state',recipient_id=1,before=None,after=12,cap=20,
                   survival=dict(before=None,after=snapshot(hp,0),isolated_observed=True)))
    for e in es[3:]: e['occurrence']+=1
    if allowed:
        assert run(es,0)['ally_survival_ledger']['recipients'][1]['hp']==hp
    else:
        with pytest.raises(ValueError,match='앨바 공격 체력'): run(es,0)


@pytest.mark.parametrize('kind',['makiatto_ambush_observed','chain_first_hit','chain_second_hit','chain_cast','shield_cast','imprint','ice'])
def test_defeated_makiatto_cannot_act(kind):
    es=stability_case()
    es=es[:6]
    es[-1]['survival']=dict(before=None,after=dict(hp=0,max_hp=2000,shield=1000),isolated_observed=True)
    # Reject on actor continuity before attempting to resolve any skill payload.
    event=ev(7,kind)
    if kind in ('imprint','ice'):
        event['receipt']=dict(event='attack' if kind=='imprint' else 'pro_hit')
    with pytest.raises(ValueError,match='처치된 마키아토'): run(es+[event],0)
