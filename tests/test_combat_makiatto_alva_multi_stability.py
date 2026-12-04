"""Observed multi-hit stability and external attack-key state continuity."""
from copy import deepcopy
import pytest
from test_combat_makiatto_alva_stability import stability_case, counter_case
from test_combat_makiatto_sequence import ev, run
from test_combat_makiatto_trials import trial, run as repeated
from test_combat_makiatto_alva_keys import direct_case, KEY, proof
from test_combat_makiatto_alva_cycle import initial, cast


def multi_case(rank=6, count=2, other_count=2, active=True):
    es=stability_case(rank,active=active)
    es.insert(6,ev(7,'ally_stability_state',recipient_id=1,before=None,after=12,cap=20))
    action=es[7]
    action.update(occurrence=8,ally_hit_plan=[dict(recipient_id=2,hit_count=count),dict(recipient_id=1,hit_count=other_count)])
    template=es[8]
    es=es[:8]
    values={2:10,1:12}
    for i in range(max(count,other_count)):
        for r,n in ((2,count),(1,other_count)):
            if i>=n: continue
            before=values[r]
            after=max(0,before-(3 if active else 4))
            es.append(dict(template,occurrence=len(es)+1,recipient_id=r,hit_index=i+1,before=before,after=after,
                           shield_instance_id=(1 if r==2 else 21) if active else None))
            values[r]=after
    es.append(ev(len(es)+1,'enemy_action_end',action_id=1,outcome='executed'))
    return es,values


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('counts',[(1,1),(2,1),(1,3),(4,5)])
@pytest.mark.parametrize('active',[False,True])
def test_multi_hit(rank,counts,active):
    es,values=multi_case(rank,*counts,active); saved=deepcopy(es)
    out=run(es,0); ledger=out['ally_stability_ledger']
    assert {r:s['current'] for r,s in ledger['recipients'].items()}==values
    assert {r['recipient_id']:r['count'] for r in ledger['multi_hit_counts']}=={2:counts[0],1:counts[1]}
    assert ledger['damage_action_ids']==[1] and es==saved
    samples=[r['ally_stability'] for r in out['observations'] if r['event']=='ally_stability_damage']
    assert len(samples)==sum(counts)
    assert all(s['key_signed_error']==0 and s['observed_multi_hit'] for s in samples)


@pytest.mark.parametrize('bad',['duplicate_recipient','no_primary','untracked','empty','count_zero','count_bool','count_limit','extra_fields','missing_index','duplicate_index','skip_index','wrong_recipient','wrong_before','missing_hit','cancelled','legacy_index','no_plan','extra_hit','shield_wrong'])
def test_multi_reject(bad):
    es,_=multi_case(); action=es[7]; first=es[8]; plan=action['ally_hit_plan']
    if bad=='duplicate_recipient': plan[1]['recipient_id']=2
    elif bad=='no_primary': plan.pop(0)
    elif bad=='untracked': plan[1]['recipient_id']=123
    elif bad=='empty': plan.clear()
    elif bad=='count_zero': plan[0]['hit_count']=0
    elif bad=='count_bool': plan[0]['hit_count']=True
    elif bad=='count_limit': plan[0]['hit_count']=64
    elif bad=='extra_fields': plan[0]['unknown']=1
    elif bad=='missing_index': del first['hit_index']
    elif bad=='duplicate_index': es[10]['hit_index']=1
    elif bad=='skip_index': first['hit_index']=2
    elif bad=='wrong_recipient': first['recipient_id']=99
    elif bad=='wrong_before': first['before']=9
    elif bad=='missing_hit': del es[-2]
    elif bad=='cancelled': es[-1]['outcome']='cancelled'
    elif bad=='legacy_index': es=stability_case(); es[-2]['hit_index']=1
    elif bad=='no_plan': del action['ally_hit_plan']
    elif bad=='extra_hit': es.insert(-1,dict(es[-2],occurrence=es[-1]['occurrence'],hit_index=3,before=6,after=3)); es[-1]['occurrence']+=1
    elif bad=='shield_wrong': first['shield_instance_id']=21
    with pytest.raises(ValueError): run(es,0)


def test_multi_cancel_and_trials():
    es,_=multi_case(); cancelled=deepcopy(es[:8])+[ev(9,'enemy_action_end',action_id=1,outcome='cancelled')]
    assert run(cancelled,0)['ally_stability_ledger']['damage_action_ids']==[]
    out=repeated([trial(1,es),trial(2,stability_case())])
    assert len(out['ally_stability_samples'])==5
    assert len(out['ally_stability_cohorts'])==3
    assert sum(g['sample_count'] for g in out['ally_stability_cohorts'] if g.get('observed_multi_hit'))==4
    assert out['runs'][0]['ally_stability_count']==4


def stack_state(n,rank,before,after):
    return ev(n,'alva_attack_key_state',provider_id=1,provider_rank=rank,buff_id=106509041,
              before=before,after=after,isolated_observed=True)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('remaining',[0,1,2,3])
def test_external_stack(rank,remaining):
    es=direct_case(rank); es.insert(5,stack_state(6,rank,3,remaining))
    for e in es[6:]: e['occurrence']+=1
    es[-1][KEY]=proof(remaining)
    out=run(es,0)
    assert out['alva_bridge']['cycle']['attack_stacks']==remaining
    assert out['observations'][-1]['attack'][KEY]['stacks']==remaining


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('stacks',range(7))
def test_initial_stack(rank,stacks):
    es=initial(rank,4,3,keys=(206504,))+[stack_state(4,rank,None,stacks)]
    assert run(es,0)['alva_bridge']['cycle']['attack_stacks']==stacks


@pytest.mark.parametrize('bad',['no_key','wrong_buff','unisolated','overcap','stale','increase','repeat_init','after_attack','inside_action','stale_projection'])
def test_stack_reject(bad):
    es=direct_case(6); e=stack_state(6,6,3,1)
    es.insert(5,e)
    for row in es[6:]: row['occurrence']+=1
    es[-1][KEY]=proof(1)
    if bad=='no_key': es[2]['key_ids']=[]
    elif bad=='wrong_buff': e['buff_id']=106509031
    elif bad=='unisolated': e['isolated_observed']=False
    elif bad=='overcap': e['after']=7
    elif bad=='stale': e['before']=2
    elif bad=='increase': e['after']=4
    elif bad=='repeat_init': e['before']=None
    elif bad=='after_attack': es=direct_case(6)+[stack_state(8,6,None,2)]
    elif bad=='inside_action': es=counter_case(6); es.insert(-2,stack_state(9,6,3,1)); es[-2]['occurrence']=10; es[-1]['occurrence']=11
    elif bad=='stale_projection': es[-1][KEY]=proof(3)
    with pytest.raises(ValueError): run(es,0)


def test_initial_then_grant():
    from test_combat_makiatto_alva_keys import grant
    es=initial(6,4,3,keys=(206504,))+[stack_state(4,6,None,5),cast(5,6,4,3,0),grant(6,6,ref=5,before=5,after=6)]
    assert run(es,0)['alva_bridge']['cycle']['attack_stacks']==6


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('recipient',[1,2])
@pytest.mark.parametrize('stale',[False,True])
def test_shield_depleted_between_hits(rank,recipient,stale):
    from test_combat_makiatto_alva_counter import shield_state
    from test_combat_makiatto_alva_targets import own_state
    es=stability_case(rank,recipient=recipient)
    es[-3]['ally_hit_plan']=[dict(recipient_id=recipient,hit_count=2)]
    first=es[-2]
    first['hit_index']=1
    shield=(own_state if recipient==1 else shield_state)(9,rank,before=1750 if recipient==1 else 1000,after=0,iid=None)
    second=dict(first,occurrence=10,hit_index=2,before=7,after=3,active_observed=stale,
                command_buff_id=106509031 if stale else None,shield_instance_id=first['shield_instance_id'] if stale else None)
    es[-1:]=[shield,second,dict(es[-1],occurrence=11)]
    if stale:
        with pytest.raises(ValueError): run(es,0)
    else:
        out=run(es,0)
        samples=[r['ally_stability'] for r in out['observations'] if r['event']=='ally_stability_damage']
        assert [s['key_clamped'] for s in samples]==[3,4]
        assert out['ally_stability_ledger']['recipients'][recipient]['current']==3
