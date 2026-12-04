"""Key variant chain and resource gains, including cross-ledger continuity."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_makiatto_sequence import ev, receipt
from test_combat_makiatto_chain import occupancy, hit, case
from test_combat_makiatto_vitals import chain_cast, shield_cast, gain
from test_combat_makiatto_pro import attack
from test_combat_makiatto_ice import buff


def run(es, rank, *, variant=True, pro=False, vitals=True, points=6):
    keys=[921034,92103401]+([203401] if variant else [])+([203403] if pro else [])
    state=dict(owner_id=2,key_ids=keys,events=es)
    if vitals:
        state['vitals']=dict(point_cap=6,initial_points=points,initial_shield=0,shield_effect_observed=False)
    return resolve_doll_mechanics(revision='1216453',doll_id=1034,rank=rank,mechanic='makiatto_sequence_observations',state=state)['result']


def variant_events(es):
    es=deepcopy(es)
    for e in es:
        if e['event'] in ('chain_cast','chain_first_hit','chain_second_hit'):
            e['skill_id']+=10
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('critical',[False,True,None])
@pytest.mark.parametrize('high',[False,True])
@pytest.mark.parametrize('stacks',[0,3])
def test_variant_matches_base(rank,critical,high,stacks,did=1034):
    es=case(rank,critical,high,stacks)
    base=run(es,rank,variant=False,vitals=False)
    changed=variant_events(es); saved=deepcopy(changed)
    other=run(changed,rank,vitals=False)
    b=[r['chain_hit'] for r in base['observations'] if 'chain_hit' in r]
    v=[r['chain_hit'] for r in other['observations'] if 'chain_hit' in r]
    assert len(b)==len(v)==(1 if rank==0 else 2)
    for index,(x,y) in enumerate(zip(b,v)):
        assert x['damage']==y['damage'] and x['conditional_branches']==y['conditional_branches']
        assert x['proof']==y['proof'] and y['key_variant'] and not x['key_variant']
        assert y['base_skill_id']==x['skill_id'] and y['skill_id']==x['skill_id']+10
        assert y['raw_skill_id']==(103405121 if index else y['skill_id'])
    assert changed==saved and not other['damage_scoring']


def kill(n,ref,hit_ref,before,after):
    return ev(n,'kill_gain',unit_id=2,cast_occurrence=ref,hit_occurrence=hit_ref,kill_observed=True,
              points_before=before,points_after=after,isolated_gain_observed=True)


def lethal(rank, first=True, spent=3, *, skip_first=True):
    es=[ev(1,'turn_start',turn=1),receipt(2,'ice','state_observed',target_id=91,buffs=[buff(330101)]),
        chain_cast(3,rank,6,6-spent),occupancy(4),hit(5,rank,crit=True)]
    if rank and not first:
        es.extend([occupancy(6),hit(7,rank,before=1,after=2,crit=True,first=5)])
    es[-1]['target_hp_after']=0
    ref=es[-1]['occurrence']
    if rank and first and skip_first:
        es.append(ev(6,'chain_second_skipped',first_hit=5,target_id=91,skip_observed=True))
    es.append(kill(es[-1]['occurrence']+1,3,ref,6-spent,min(6,7-spent)))
    if rank and first and not skip_first:
        es.append(ev(7,'chain_second_skipped',first_hit=5,target_id=91,skip_observed=True))
    return variant_events(es)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('spent',range(7))
@pytest.mark.parametrize('order',[True,False])
def test_first_kill(rank,spent,order,did=1034):
    es=lethal(rank,spent=spent,skip_first=order); saved=deepcopy(es)
    result=run(es,rank); v=result['vitals']; row=v['resource']['observations'][0]
    assert row['source_buff_id']==103405111 and row['display_nominal_gain']==1
    assert row['observed_minus_display']==0 and v['current_points']==min(6,7-spent)
    assert result['pending_chain_first_hit'] is None and es==saved
    # The leap refund includes the cast's actual spend, not the net spend after kill gain.
    n=es[-1]['occurrence']+1; before=v['current_points']
    es += [shield_cast(n,rank,before,before,new=600 if rank<2 else 800),gain(n+1,n,before,6)]
    row=run(es,rank)['vitals']['resource']['observations'][-1]
    assert row['refund_cast_occurrences']==[3] and row['display_nominal_gain']==spent


@pytest.mark.parametrize('rank',range(1,7))
@pytest.mark.parametrize('spent',[0,1,3,6])
def test_second_kill(rank,spent,did=1034):
    es=lethal(rank,first=False,spent=spent)
    out=run(es,rank)['vitals']
    assert out['observations'][-1]['hit_occurrence']==7 and out['current_points']==min(6,7-spent)


@pytest.mark.parametrize('bad',['no_key','wrong_variant','wrong_rank','no_death','no_hp_loss','miss','wrong_hit','wrong_cast','false_kill','gap','nonisolated','duplicate','stale','other_owner','no_vitals'])
def test_kill_rejected(bad,did=1034):
    es=lethal(4,first=False); rank=4; kwargs={}; last=es[-1]; h=es[-2]
    if bad=='no_key': kwargs['variant']=False
    elif bad=='wrong_variant': es[2]['skill_id']-=10
    elif bad=='wrong_rank': rank=0
    elif bad=='no_death': h['target_hp_after']=1
    elif bad=='no_hp_loss': h['hp_lost']=0
    elif bad=='miss': h.update(hit_observed=False,hp_lost=0,critical_observed=False)
    elif bad=='wrong_hit': last['hit_occurrence']=5
    elif bad=='wrong_cast': last['cast_occurrence']=5
    elif bad=='false_kill': last['kill_observed']=False
    elif bad=='gap': last['points_before']=2
    elif bad=='nonisolated': last['isolated_gain_observed']=False
    elif bad=='duplicate': es.append(dict(last,occurrence=9,points_before=4,points_after=5))
    elif bad=='stale': es.insert(-1,ev(8,'turn_start',turn=2)); last['occurrence']=9
    elif bad=='other_owner': last['unit_id']=3
    elif bad=='no_vitals': kwargs['vitals']=False
    with pytest.raises(ValueError): run(es,rank,**kwargs)


def pro_case(rank,before,after):
    p=attack(rank); del p['occurrence']; del p['event']
    return [ev(1,'turn_start',turn=1),receipt(2,'ice','state_observed',target_id=91,buffs=[]),
            receipt(3,'ice','pro_hit',**p),ev(4,'pro_gain',unit_id=2,cast_occurrence=3,
                points_before=before,points_after=after,isolated_gain_observed=True)]


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('before',range(7))
@pytest.mark.parametrize('variant',[False,True])
def test_pro_gain(rank,before,variant,did=1034):
    es=pro_case(rank,before,min(6,before+4)); saved=deepcopy(es)
    result=run(es,rank,variant=variant,pro=True,points=before)
    v=result['vitals']; row=v['resource']['observations'][0]
    assert row['source_skill_id']==(10340711 if rank<4 else 10340712) and row['source_buff_id'] is None
    assert row['display_nominal_gain']==row['raw_command_gain']==4 and row['observed_minus_raw']==0
    assert v['current_points']==min(6,before+4) and es==saved


@pytest.mark.parametrize('bad',['no_key','wrong_rank','wrong_ref','duplicate','gap','nonisolated','decrease','stale','other_owner','no_vitals','missing_hit'])
def test_pro_reject(bad,did=1034):
    es=pro_case(4,1,5); kwargs=dict(pro=True,points=1); last=es[-1]
    if bad=='no_key': kwargs['pro']=False
    elif bad=='wrong_rank': es[2]['receipt']['skill_id']=10340711
    elif bad=='wrong_ref': last['cast_occurrence']=2
    elif bad=='duplicate': es.append(dict(last,occurrence=5,points_before=5,points_after=6))
    elif bad=='gap': last['points_before']=2
    elif bad=='nonisolated': last['isolated_gain_observed']=False
    elif bad=='decrease': last['points_after']=0
    elif bad=='stale': es.insert(-1,ev(4,'turn_start',turn=2)); last['occurrence']=5
    elif bad=='other_owner': last['unit_id']=3
    elif bad=='no_vitals': kwargs['vitals']=False
    elif bad=='missing_hit': es.pop(2)
    with pytest.raises(ValueError): run(es,4,**kwargs)


def test_mismatch_preserved_and_pro_invalidates_latest_shield(did=1034):
    es=pro_case(4,0,3)
    r=run(es,4,pro=True,points=0)['vitals']['resource']['observations'][0]
    assert r['observed_minus_raw']==-1 and not r['runtime_activation_confirmed']
    es.insert(2,shield_cast(3,4,0,0)); es[3]['occurrence']=4; es[4].update(occurrence=5,cast_occurrence=4)
    with pytest.raises(ValueError): run(es+[gain(6,3,3,3)],4,pro=True,points=0)


@pytest.mark.parametrize('rank',range(7))
def test_combined_pro_chain_shield(rank,did=1034):
    es=pro_case(rank,0,4)
    child=103407111 if rank==0 else 103407112
    es += [receipt(5,'ice','callback_observed',cast_occurrence=3,wrapper_buff_id=10340711,child_buff_id=child,isolation_observed=True),
           receipt(6,'ice','slow_grant_observed',cast_occurrence=3,child_buff_id=child,grant_occurrence=5,target_id=91,
                   attack_kind='active',attack_skill_id=10340511 if not rank else 10340512,attack_count=1 if not rank else 2,
                   buff_id=330101,stacks_granted=1 if not rank else 2,duration_turns=1,active_before_observed=True),
           receipt(7,'ice','pro_slow_transition',target_id=91,grant_occurrence=6,buffs_after=[buff(330101,1 if not rank else 2)],isolated_observed=True),
           chain_cast(8,rank,4,1),occupancy(9),hit(10,rank,crit=True)]
    if rank:
        es += [occupancy(11),hit(12,rank,before=1,after=2,crit=True,first=10)]
    es[-1]['target_hp_after']=0
    ref=es[-1]['occurrence']; n=ref+1
    es += [kill(n,8,ref,1,2),shield_cast(n+1,rank,2,2,new=600 if rank<2 else 800),gain(n+2,n+1,2,5)]
    es=variant_events(es)
    out=run(es,rank,pro=True,points=0)
    r=out['vitals']['resource']['observations']
    assert [x['display_nominal_gain'] for x in r]==[4,1,3]
    assert [x['observed_minus_display'] for x in r]==[0,0,0]
    assert r[-1]['refund_cast_occurrences']==[8]
    assert out['vitals']['current_points']==5
    assert out['observations'][-1]['vitals_receipt']['gain']['observed_minus_raw']==1


def test_pro_breaks_old_terrain_reference(did=1034):
    es=case(0); p=attack(0); del p['occurrence']; del p['event']
    es += [receipt(5,'ice','pro_hit',**p),receipt(6,'imprint','terrain_spawn',attack_occurrence=4,terrain_id=1,tile_id=10,
              candidates=[dict(id=10,distance=1,empty=True)],complete_candidates_observed=True)]
    with pytest.raises(ValueError): run(variant_events(es),0,pro=True,vitals=False)
