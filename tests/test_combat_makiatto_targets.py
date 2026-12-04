"""Target continuity over counter, ambush and chain observations."""
from copy import deepcopy
import pytest
from test_combat_makiatto_sequence import ev, run, start
from test_combat_makiatto_alva_counter import bridge_case
from test_combat_makiatto_chain import case


def values(hp, shield=0, stability=0):
    return dict(hp=hp, shield=shield, stability=stability)


def state(n, target, after, before=None):
    return ev(n, 'target_state', target_id=target, before=before, after=after)


def mixed(rank=6, alva_rank=6, remaining=200, stability=0):
    es=bridge_case(rank,alva_rank)
    for e in es:
        e['occurrence']+=1
        for k in ('counter_occurrence','damage_occurrence','ambush_occurrence'):
            if k in e: e[k]+=1
        if 'alva_support_snapshot' in e:
            e['alva_support_snapshot']['hit_occurrence']+=1
    es.insert(1,state(2,91,values(1300+remaining,200,10)))
    es[0]['occurrence']=1
    by={e['occurrence']:e for e in es}
    by[8]['target_after']=values(800+remaining,100,6)
    by[11]['target_after']=values(remaining,0,stability)
    if not remaining: by[12]['outcome']='cancelled'
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('alva_rank',range(7))
@pytest.mark.parametrize('remaining',[0,200])
@pytest.mark.parametrize('stability',[0,3,12])
def test_mixed_continuity(rank,alva_rank,remaining,stability,did=1034):
    es=mixed(rank,alva_rank,remaining,stability); original=deepcopy(es)
    result=run(es,rank); rows={r['occurrence']:r for r in result['observations']}
    a=rows[8]['target_receipt']; b=rows[11]['target_receipt']
    assert a['after']==b['before']==values(800+remaining,100,6)
    assert a['nominal_stability_damage']==4 and a['observed_stability_delta']==-4
    assert b['after']==values(remaining,0,stability)
    assert b['observed_stability_delta']==stability-6
    assert result['target_ledger']['targets'][91]==b['after']
    assert not result['target_ledger']['stability_formula_confirmed'] and not result['damage_scoring']
    assert es==original


@pytest.mark.parametrize('bad',['missing_counter','missing_ambush','bad_hp','bad_shield','negative_stability','bool_hp','wrong_initial','executed_dead','attack_dead','pending','extra_field','missing_damage','unsupported_attachment','bad_external_before','revive'])
def test_invalid(bad,did=1034):
    es=mixed(remaining=0); by={e['occurrence']:e for e in es}
    if bad=='missing_counter': del by[8]['target_after']
    elif bad=='missing_ambush': del by[11]['target_after']
    elif bad=='bad_hp': by[8]['target_after']['hp']+=1
    elif bad=='bad_shield': by[11]['target_after']['shield']=1
    elif bad=='negative_stability': by[11]['target_after']['stability']=-1
    elif bad=='bool_hp': by[11]['target_after']['hp']=False
    elif bad=='wrong_initial': by[2]['target_id']=92
    elif bad=='executed_dead': by[12]['outcome']='executed'
    elif bad=='attack_dead': es.append(start(13,action=2))
    elif bad=='pending': es=es[:7]
    elif bad=='extra_field': by[8]['target_after']['extra']=0
    elif bad=='missing_damage': del by[11]['damage_observation']
    elif bad=='unsupported_attachment': by[9]['target_after']=values(800)
    elif bad=='bad_external_before': es.append(state(13,91,values(0),values(1)))
    elif bad=='revive': es.append(state(13,91,values(1),values(0)))
    with pytest.raises(ValueError): run(es,6)


@pytest.mark.parametrize('rank',range(7))
def test_chain(rank,did=1034):
    es=case(rank,changed=False)
    es[1]['occurrence']=3; es[2]['occurrence']=4; es[3]['occurrence']=5
    es[3]['occupancy_occurrence']=4
    es.insert(1,state(2,91,values(200,0,10)))
    es[4]['target_after']=values(100,0,5)
    if rank:
        es[-1]['first_hit']=5; es[-1]['target_hp_after']=0; es[-1]['target_after']=values(0,0,2)
    result=run(es,rank)
    assert result['target_ledger']['targets'][91]['hp']==(0 if rank else 100)


def test_external_and_independent_targets(did=1034):
    es=mixed(); es.extend([state(13,92,values(900,200,4)), state(14,91,values(250,50,8),values(200)),state(15,92,values(800,0,3),values(900,200,4))])
    assert run(es,6)['target_ledger']['targets']=={91:values(250,50,8),92:values(800,0,3)}


def test_legacy_unchanged(did=1034):
    assert 'target_ledger' not in run(bridge_case(6,6),6)


@pytest.mark.parametrize('miss',[True,False])
def test_reverse_order(miss,did=1034):
    from test_combat_makiatto_sequence import scenario
    from test_combat_makiatto_alva_counter import counter, damage
    es=scenario(4)[:6]
    # Use an initial target snapshot in a spare slot before the enemy action.
    es[0]['occurrence']=1
    for e in es[1:]:
        e['occurrence']+=1
    es.insert(1,state(2,91,values(1500,200,10)))
    es[-1]['ambush_occurrence']=6
    es[-1]['hit_observed']=not miss
    if not miss: es[-1]['damage_observation']=damage(1500,800,100,True)
    first=values(1500,200,10) if miss else values(700,100,8)
    es[-1]['target_after']=first
    last=values(first['hp']-500,first['shield']-100,4)
    es += [counter(8,6),ev(9,'alva_counter_damage',counter_occurrence=8,target_id=91,damage=damage(),target_after=last),
           ev(10,'enemy_action_end',action_id=1,outcome='executed')]
    assert run(es)['target_ledger']['targets'][91]==last
    if miss:
        es[6]['target_after']=values(1500,200,9)
        with pytest.raises(ValueError): run(es)


@pytest.mark.parametrize('bad',['chain_hp','chain_shield','chain_missing','chain_miss'])
def test_chain_reject(bad,did=1034):
    es=case(0); es[1]['occurrence']=3; es[2]['occurrence']=4; es[3]['occurrence']=5
    es[3]['occupancy_occurrence']=4
    es.insert(1,state(2,91,values(200,0,10)))
    es[-1]['target_after']=values(100,0,5)
    if bad=='chain_hp': es[-1]['target_hp_after']=99
    elif bad=='chain_shield': es[-1]['shield_consumed']=1
    elif bad=='chain_missing': del es[-1]['target_after']
    elif bad=='chain_miss': es[-1].update(hit_observed=False,hp_lost=0,target_hp_after=200,target_after=values(200,0,5))
    with pytest.raises(ValueError): run(es,0)
