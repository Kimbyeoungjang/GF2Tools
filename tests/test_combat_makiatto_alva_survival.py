"""Allied HP/shield/stability receipt continuity, including frost depletion."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_makiatto_alva_multi_stability import multi_case
from test_combat_makiatto_alva_stability import stability_case
from test_combat_makiatto_sequence import run, ev
from test_combat_makiatto_trials import trial, run as repeated
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics


def snapshot(hp, shield):
    return dict(hp=hp, max_hp=2000, shield=shield)


def survival_case(rank=6, counts=(2,2), active=True):
    es, _ = multi_case(rank,*counts,active)
    states = {1:snapshot(2000,1850), 2:snapshot(2000,1100)}
    frost = {1:1750,2:1000}
    for e in es:
        if e['event']=='ally_stability_state':
            e['survival']=dict(before=None,after=states[e['recipient_id']],isolated_observed=True)
        elif e['event']=='ally_stability_damage':
            r=e['recipient_id']; old=states[r]
            lost=min(frost[r],600); frost[r]-=lost
            hp_lost=50
            after=snapshot(old['hp']-hp_lost,old['shield']-lost)
            e['survival']=dict(before=old,after=after,isolated_observed=True,hp_lost=hp_lost,shield_lost=lost,frost_after=frost[r])
            if e['hit_index']>1 and old['shield']==100:
                e.update(active_observed=False,command_buff_id=None,shield_instance_id=None,after=max(0,e['before']-4))
            states[r]=after
    # Adjust stability continuity after a shield has been depleted.
    stab={1:12,2:10}
    for e in es:
        if e['event']=='ally_stability_damage':
            r=e['recipient_id']; e['before']=stab[r]; stab[r]=max(0,stab[r]-(3 if e['active_observed'] else 4)); e['after']=stab[r]
    return es,states,frost


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('counts',[(1,1),(2,2),(3,4)])
@pytest.mark.parametrize('active',[False,True])
def test_survival_multi(rank,counts,active):
    es,states,frost=survival_case(rank,counts,active); original=deepcopy(es)
    out=run(es,0)
    assert out['ally_survival_ledger']['recipients']==states
    assert out['ally_survival_ledger']['hit_count']==sum(counts)
    assert Fraction(out['alva_bridge']['recipient_shield']['amount'])==frost[2]
    assert Fraction(out['alva_bridge']['provider_shield']['amount'])==frost[1]
    assert es==original
    for row in out['observations']:
        if row['event']=='ally_stability_damage':
            hit=row['ally_survival']
            assert hit['applied_damage']==hit['hp_lost']+hit['shield_lost']
            assert hit['stability_after']==row['ally_stability']['after']


@pytest.mark.parametrize('bad',['missing','no_initial','wrong_before','hp_cap','hp_gain','negative_loss','shield_loss','frost_missing','frost_gain','frost_overloss','unisolated','dead','stale_shield','extra_field','bool_hp'])
def test_survival_reject(bad):
    es,_,_=survival_case(); initial=es[5]; hit=es[8]; raw=hit['survival']
    if bad=='missing': del hit['survival']
    elif bad=='no_initial': del initial['survival']
    elif bad=='wrong_before': raw['before']=dict(raw['before'],hp=1999)
    elif bad=='hp_cap': raw['after']=dict(raw['after'],max_hp=2001)
    elif bad=='hp_gain': raw['after']=dict(raw['after'],hp=2001)
    elif bad=='negative_loss': raw['hp_lost']=-1
    elif bad=='shield_loss': raw['shield_lost']=599
    elif bad=='frost_missing': raw['frost_after']=None
    elif bad=='frost_gain': raw['frost_after']=1001
    elif bad=='frost_overloss': raw['frost_after']=0
    elif bad=='unisolated': raw['isolated_observed']=False
    elif bad=='dead': initial['survival']['after']['hp']=0
    elif bad=='stale_shield': es[10]['shield_instance_id']=21
    elif bad=='extra_field': raw['unknown']=0
    elif bad=='bool_hp': raw['after']=dict(raw['after'],hp=True)
    with pytest.raises(ValueError): run(es,0)


def test_survival_trials():
    es,_,_=survival_case(); out=repeated([trial(1,es),trial(2,stability_case())])
    assert len(out['ally_survival_samples'])==4
    assert out['runs'][0]['ally_survival_count']==4
    assert 'ally_survival_count' not in out['runs'][1]
    assert 'ally_survival_ledger' not in run(stability_case(),0)


@pytest.mark.parametrize('confirmed',[False,True])
def test_vitals_link(confirmed):
    es=stability_case(); old=snapshot(2000,1100); after=snapshot(1900,500)
    es[5]['survival']=dict(before=None,after=old,isolated_observed=True,vitals_total_confirmed=confirmed)
    es[7]['survival']=dict(before=old,after=after,isolated_observed=True,hp_lost=100,shield_lost=600,frost_after=400,
                           vitals_total_confirmed=confirmed,vitals_effect_after=False)
    state=dict(owner_id=2,key_ids=[921034,92103401],events=es,vitals=dict(point_cap=6,initial_points=0,initial_shield=1100,shield_effect_observed=True))
    def replay():
        return resolve_doll_mechanics(revision='1216453',doll_id=1034,rank=0,mechanic='makiatto_sequence_observations',state=state)['result']
    if not confirmed:
        with pytest.raises(ValueError): replay()
    else:
        out=replay()
        assert out['ally_survival_ledger']['recipients'][2]==after
        assert Fraction(out['alva_bridge']['recipient_shield']['amount'])==400
        assert not out['vitals']['shield_effect_observed']


@pytest.mark.parametrize('mode',['sync','missing','hp_changed','wrong_recipient','stale_total'])
def test_external_frost_sync(mode):
    es,_,_=survival_case(counts=(1,1))
    from test_combat_makiatto_alva_counter import shield_state
    e=shield_state(8,6,before=1000,after=1200)
    raw=dict(before=snapshot(2000,1100),after=snapshot(2000,1300),isolated_observed=True)
    sync=ev(9,'ally_survival_sync',recipient_id=2,survival=raw)
    if mode=='hp_changed': raw['after']['hp']=1999
    if mode=='wrong_recipient': sync['recipient_id']=99
    if mode=='stale_total': raw['after']['shield']=1000
    tail=es[7:]
    for event in tail: event['occurrence']+=2
    first=tail[1]['survival']
    first.update(before=snapshot(2000,1300),after=snapshot(1950,700),frost_after=600)
    es=es[:7]+[e]+([] if mode=='missing' else [sync])+tail
    if mode=='sync':
        out=run(es,0)
        assert out['ally_survival_ledger']['recipients'][2]['shield']==700
    else:
        with pytest.raises(ValueError): run(es,0)


def test_death_and_revival():
    es=stability_case(); old=snapshot(100,1100); after=snapshot(0,1100)
    es[5]['survival']=dict(before=None,after=old,isolated_observed=True)
    es[7]['survival']=dict(before=old,after=after,isolated_observed=True,hp_lost=100,shield_lost=0,frost_after=1000)
    assert run(es,0)['ally_survival_ledger']['recipients'][2]['hp']==0
    revived=ev(10,'ally_stability_state',recipient_id=2,before=7,after=7,cap=20,
               survival=dict(before=after,after=old,isolated_observed=True))
    with pytest.raises(ValueError): run(es+[revived],0)


def test_decimal_and_totals():
    es=stability_case(); old=snapshot('100.25','1100.5'); after=snapshot('99.5','1099.75')
    es[5]['survival']=dict(before=None,after=old,isolated_observed=True)
    es[7]['survival']=dict(before=old,after=after,isolated_observed=True,hp_lost='0.75',shield_lost='0.75',frost_after='999.5')
    out=repeated([trial(1,es)])
    assert out['ally_survival_totals']==[dict(run_id=1,recipient_id=2,hit_count=1,exact_hp_lost='3/4',
        exact_shield_lost='3/4',exact_applied_damage='3/2',observed_stability_decrease=3)]
    seq=run(es,0)
    assert seq['ally_survival_ledger']['stability_by_recipient'][2]['current']==7


def test_untracked_frost():
    es=stability_case(active=False); del es[4]
    old=snapshot(2000,100); after=snapshot(1950,0)
    es[4]['survival']=dict(before=None,after=old,isolated_observed=True)
    es[6]['survival']=dict(before=old,after=after,isolated_observed=True,hp_lost=50,shield_lost=100,frost_after=None)
    out=run(es,0)
    assert out['ally_survival_ledger']['recipients'][2]==after
    assert out['observations'][-2]['ally_survival']['frost_after'] is None
    es[6]['survival']['frost_after']=0
    with pytest.raises(ValueError): run(es,0)
