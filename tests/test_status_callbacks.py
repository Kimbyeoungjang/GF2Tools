from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.status_callbacks import status_callback_reference
from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
from test_observed_summon_callbacks import REV, LOTTA, replay, turn
from test_observed_damage_callbacks import CTX, independent
from test_team_sequence import regular, event
from test_callback_objective import scenario


def row(did, rank, n=4, cause=3, **kw):
    shark = did==1022
    return event(n,'status_callback_observed',unit_id=1,trigger_hit=cause,target_id=9,
        buff_id=10220904 if shark else 105608012 if rank==0 else 105608021,
        skill_id=10220904 if shark else 105601011 if rank==0 else 105601012,
        status='overburn' if shark else 'negative_charge',status_applied=True,in_range=True,
        activation_observed=True,confirmed_base_limit=True,effective_attack='1000.125',damage_context=CTX)|kw


def setup(did, rank, keys=None):
    return [dict(unit_id=1,doll_id=did,rank=rank),LOTTA],[event(1,'team_key_loadout',unit_id=1,key_ids=([202202] if did==1022 else []) if keys is None else keys),turn(2)]


@pytest.mark.parametrize('did',[1022,1056])
@pytest.mark.parametrize('rank',range(7))
def test_status_rank_and_cap(did,rank):
    ms,es=setup(did,rank)
    cap=3 if did==1022 or rank else 2
    raw=800 if did==1022 else 600
    ref=status_callback_reference(revision=REV,doll_id=did,rank=rank)
    assert ref['raw_pow']==raw and ref['base_turn_cap']==cap
    for i in range(cap):
        es.extend([regular(3+2*i,u=2),row(did,rank,4+2*i,3+2*i)])
    result=replay(es,ms)
    assert [r['used_this_turn'] for r in result['observed_callback_attacks']]==list(range(1,cap+1))
    assert Fraction(result['callback_nominal_attack_total'])==Fraction('1000.125')*raw*cap/1000
    assert Fraction(result['observed_attack_damage_summary']['modeled_expected_subtotal'])==independent('1000.125',raw,CTX)[2]*cap
    with pytest.raises(ValueError,match='횟수 초과'):
        replay(es+[regular(3+2*cap,u=2),row(did,rank,4+2*cap,3+2*cap)],ms)
    next_turn=replay(es+[turn(3+2*cap,2),regular(4+2*cap,u=2),row(did,rank,5+2*cap,4+2*cap)],ms)
    assert next_turn['observed_callback_attacks'][-1]['used_this_turn']==1


@pytest.mark.parametrize('change',[{'status_applied':False},{'in_range':False},{'activation_observed':False},
    {'confirmed_base_limit':False},{'status':'negative_charge'},{'skill_id':102207012},{'target_id':8}])
def test_sharkry_explicit_guards(change):
    ms,es=setup(1022,0)
    with pytest.raises(ValueError):
        replay(es+[regular(3,u=2),row(1022,0,**change)],ms)


@pytest.mark.parametrize('did,keys',[(1022,[]),(1022,[202202,921022]),(1056,[921056])])
def test_keys_guard(did,keys):
    ms,es=setup(did,0,keys)
    with pytest.raises(ValueError):
        replay(es+[regular(3,u=2),row(did,0)],ms)


def test_status_objective_and_round_search():
    args=scenario(direct_owner=False)
    config=args['scenario']
    config['members'][1]['doll_id']=1056
    config['events']=[e for e in config['events'] if not (e['event']=='team_resource_start' and e.get('unit_id')==2)]
    config['events'].insert(0,event(1,'team_key_loadout',unit_id=2,key_ids=[]))
    for i,e in enumerate(config['events'],1):
        e['occurrence']=i
    old=config['rounds'][0]['actions'][0]['events'][-1]
    new=row(1056,0,unit_id=2,target_id=99,effective_attack=old['effective_attack'],damage_context=old['damage_context'])
    config['rounds'][0]['actions'][0]['events'][-1]={k:v for k,v in new.items() if k not in ('occurrence','trigger_hit')}|dict(trigger_hit_index=0)
    out=compare_team_loadouts(**args)
    assert out['callback_comparison']['status']=='complete'
    assert out['callback_comparison']['best_variants']==['panel']
