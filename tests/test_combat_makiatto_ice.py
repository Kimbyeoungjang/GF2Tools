"""Target-local ice state, source-bound transitions and passive ordering."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_makiatto_pro import attack, callback, slow


def ev(n, kind, **kw):
    return dict(occurrence=n,event=kind,**kw)


def buff(bid=330101,stacks=1,turns=1):
    return dict(buff_id=bid,stacks=stacks,remaining_turns=turns)


def initial(n=1,target=91,buffs=None):
    return ev(n,'state_observed',target_id=target,buffs=buffs or [])


def end(n,target,buffs,isolated=True):
    return ev(n,'target_action_end',target_id=target,buffs_after=buffs,isolated_observed=isolated)


def probe(n,target,element,bid):
    return ev(n,'passive_probe',target_id=target,element=element,selected_buff_id=bid)


def run(es,rank=0,keys=None,did=1034):
    return resolve_doll_mechanics(revision='1216453',doll_id=did,rank=rank,mechanic='makiatto_ice_observations',state=dict(key_ids=[] if keys is None else keys,events=es))['result']


def chain(rank,child=103407112,prior=None):
    a=attack(rank); a['occurrence']=3
    wrapper=10340712 if child==103407121 else 10340711
    c=callback(wrapper,child); c.update(occurrence=4,cast_occurrence=3)
    s=slow(child,rank); s.update(occurrence=5,cast_occurrence=3,grant_occurrence=4)
    bid=s['buff_id']; amount=s['stacks_granted']; turns=s['duration_turns']
    before=prior or []
    count=min(2,amount+sum(b['stacks'] for b in before if b['buff_id']==bid))
    return [initial(),initial(2,92,before),a,c,s,ev(6,'pro_slow_transition',target_id=92,grant_occurrence=5,buffs_after=[buff(bid,count,turns)],isolated_observed=True)]


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('element',['ice','physical'])
@pytest.mark.parametrize('bid',[330101,330102])
@pytest.mark.parametrize('stacks',[1,2])
def test_action_end(rank,element,bid,stacks,did=1034):
    before=[buff(bid,stacks,2 if bid==330102 else 1)]
    after=[buff(330201)] if stacks==2 else before
    es=[initial(buffs=before),probe(2,91,element,bid),end(3,91,after),probe(4,91,element,after[0]['buff_id'])]
    original=deepcopy(es); out=run(es,rank); rows=out['observations']
    assert rows[2]['displayed_conversion_eligible']==(stacks==2)
    assert rows[2]['conversion_matches']==(True if stacks==2 else None)
    pre,post=[rows[i]['nominal_effect'] for i in (1,3)]
    ice=element=='ice' and rank>=3; upgraded=element=='ice' and rank>=5
    assert pre['damage_bonus_permille']==(300 if upgraded else 200)
    assert pre['displayed_stability_ignore']==(10 if upgraded else 6 if ice else 4)
    assert post['damage_bonus_permille']==(300 if stacks==2 or upgraded else 200)
    assert post['displayed_stability_ignore']==(10 if upgraded or (ice and stacks==2) else 6 if ice or stacks==2 else 4)
    assert es==original and not out['automatic_activation'] and not out['damage_scoring']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('child',[103407111,103407112,103407121])
@pytest.mark.parametrize('previous',[False,True])
def test_pro_chain(rank,child,previous,did=1034):
    bid=330102 if child==103407121 else 330101
    es=chain(rank,child,[buff(bid,1,2 if bid==330102 else 1)] if previous else None)
    after=es[-1]['buffs_after']; count=after[0]['stacks']
    es += [probe(7,92,'ice',bid),end(8,92,[buff(330201)] if count==2 else after)]
    out=run(es,rank,[203403]); rows=out['observations']
    assert rows[5]['nominal_stacks_after']==count and rows[5]['stack_matches']
    assert not rows[5]['automatic_freeze'] and rows[6]['selected_condition_id']==bid
    assert rows[7]['conversion_matches']==(True if count==2 else None)
    assert out['targets'][0]==dict(target_id=91,buffs=[])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('bid',[330101,330102,330201,330202])
def test_pro_hit_binding(rank,bid,did=1034):
    a=attack(rank); a['occurrence']=2; a['direct_effects']['passive_target_buff_id']=bid
    out=run([initial(buffs=[buff(bid)]),a],rank,[203403])['observations'][-1]
    assert out['proof']['passive_target_effect']==out['ice_condition']['nominal_effect']
    assert out['after']['normal_hit']==(845 if bid in (330201,330202) else 780)


@pytest.mark.parametrize('bid',[330101,330102,330201,330202,330301])
def test_clear_and_expiry(bid,did=1034):
    b=buff(bid,1,None if bid==330301 else 2)
    es=[initial(buffs=[b])]
    if bid!=330301:
        es.append(ev(2,'duration_observed',target_id=91,buffs_after=[buff(bid)]))
    es.append(ev(len(es)+1,'external_change_observed',target_id=91,buffs_after=[],reason='cleanse'))
    es.append(probe(len(es)+1,91,'ice',None))
    out=run(es)
    assert out['targets'][0]['buffs']==[] and out['observations'][-1]['nominal_effect'] is None


@pytest.mark.parametrize('rank',range(7))
def test_stiff(rank,did=1034):
    rows=run([initial(buffs=[buff(330301,1,None)]),probe(2,91,'ice',None),end(3,91,[buff(330201)])],rank)['observations']
    assert not rows[1]['active_condition_ids'] and rows[2]['conversion_matches']


@pytest.mark.parametrize('kind',['existing_frozen','multiple_sources','not_isolated','mismatch','unrelated_target'])
def test_conversion_diagnostics(kind,did=1034):
    before=[buff(330101,2)]; after=[buff(330201)]; target=91; isolated=True
    if kind=='existing_frozen': before.append(buff(330202)); after=before
    elif kind=='multiple_sources': before.append(buff(330301,1,None))
    elif kind=='not_isolated': isolated=False
    elif kind=='mismatch': after=before
    else: target=92
    es=[initial(buffs=before),initial(2,92),end(3,target,after,isolated)]
    r=run(es)['observations'][-1]
    assert r['conversion_matches']==(False if kind=='mismatch' else None)
    if kind=='unrelated_target': assert not r['displayed_conversion_eligible']


@pytest.mark.parametrize('kind',['missing','ambiguous','chosen_ambiguous'])
def test_passive_uncertainty(kind,did=1034):
    before=[buff(330101)]; selected=None
    if kind!='missing': before.append(buff(330201))
    if kind=='chosen_ambiguous': selected=330101
    r=run([initial(buffs=before),probe(2,91,'physical',selected)])['observations'][-1]
    assert r['condition_missing']==(selected is None)
    assert r['ambiguous_priority']==(kind!='missing') and r['nominal_effect'] is None


@pytest.mark.parametrize('bad',['duplicate','same_group','stack','time','stiff_time','bool','unknown','missing_initial','reinit','invalid_probe','wrong_target','wrong_ref','no_follow','interrupt','replay','expiry_new','expiry_increase','expiry_stiff','cleanse_new','pro_no_key','pro_no_target','pro_stale','pro_ambiguous','keys','foreign_doll'])
def test_reject(bad,did=1034):
    es=chain(1); keys=[203403]
    if bad=='duplicate': es[0]['buffs']=[buff(),buff()]
    elif bad=='same_group': es[0]['buffs']=[buff(),buff(330102)]
    elif bad=='stack': es[0]['buffs']=[buff(stacks=3)]
    elif bad=='time': es[0]['buffs']=[buff(turns=0)]
    elif bad=='stiff_time': es[0]['buffs']=[buff(330301)]
    elif bad=='bool': es[0]['target_id']=True
    elif bad=='unknown': es[0]['buffs']=[buff(999)]
    elif bad=='missing_initial': es=[probe(1,91,'ice',None)]
    elif bad=='reinit': es.append(initial(7))
    elif bad=='invalid_probe': es.append(probe(7,91,'ice',330101))
    elif bad=='wrong_target': es[-1]['target_id']=91
    elif bad=='wrong_ref': es[-1]['grant_occurrence']=4
    elif bad=='no_follow': es.pop()
    elif bad=='interrupt': es.insert(-1,probe(6,91,'ice',None)); es[-1]['occurrence']=7
    elif bad=='replay': es.append(dict(es[-1],occurrence=7))
    elif bad=='expiry_new': es.append(ev(7,'duration_observed',target_id=91,buffs_after=[buff()]))
    elif bad=='expiry_increase': es.append(ev(7,'duration_observed',target_id=92,buffs_after=[buff(stacks=2,turns=3)]))
    elif bad=='expiry_stiff': es=[initial(buffs=[buff(330301,1,None)]),ev(2,'duration_observed',target_id=91,buffs_after=[])]
    elif bad=='cleanse_new': es.append(ev(7,'external_change_observed',target_id=91,buffs_after=[buff()],reason='cleanse'))
    elif bad=='pro_no_key': keys=[]
    elif bad=='pro_no_target': es.pop(0)
    elif bad=='pro_stale': es[2]['direct_effects']['passive_target_buff_id']=330101
    elif bad=='pro_ambiguous': es[0]['buffs']=[buff(),buff(330201)]; es[2]['direct_effects']['passive_target_buff_id']=330101
    elif bad=='keys': keys=[True]
    else: did=1033
    with pytest.raises(ValueError): run(es,1,keys,did)


@pytest.mark.parametrize('prior',[330101,330102])
@pytest.mark.parametrize('isolated',[True,False])
def test_grant_uncertain(prior,isolated,did=1034):
    es=chain(4,103407121,[buff(prior)])
    es[-1]['isolated_observed']=isolated
    r=run(es,4,[203403])['observations'][-1]
    assert r['nominal_stacks_after']==(2 if prior==330102 and isolated else None)
