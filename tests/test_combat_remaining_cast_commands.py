"""Rank-bound explicit attack components, healing and multiple dispatches."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.observed_followups import COMMAND_ATTACK_EVENT
from gfl2tool.services.doll_combat.team_resources import DISPATCH_EVENT
from gfl2tool.services.doll_combat.team_search import search_team_orders, _compile_tail
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from test_team_readiness import reviewed_cases
from test_team_survival import m, start, run, ally, REV, SEQUENCE_MODEL
from test_team_resources import init, cast
from test_batch_search import single, round_plan
from test_combat_enemy_state import start as enemy_start
from test_combat_dispatch_summon_observations import hp
from test_observed_damage_callbacks import CTX, independent

ATTACKS=[(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d],'CAST_ATTACK_COMPONENTS',{})]
CALLS=[(d,r,s) for d,r,s in reviewed_cases() if s in getattr(BY_DOLL[d],'MULTI_DISPATCH_CASTS',{})]
HEALS=[(d,r,s) for d,r,s in reviewed_cases() if s in (10280701,10280702)]


def command_event(rule,n=2):
    edge,source,j,raw,_,stab=rule
    row=dict(event=COMMAND_ATTACK_EVENT,edge_index=edge,skill_id=source,attack_command_index=j,target_id=99,
             effective_attack='1000',activation_observed=True)
    if source!=102907012:
        row['damage_context']=deepcopy(CTX)
    if isinstance(raw,tuple):
        row['formula_observation']=dict(inputs={str(fid):{ref:n for ref,_ in terms} for fid,_,terms in (raw,stab)},confirmed_inputs=True)
    return row


def dispatch_events(sid):
    return [dict(event=DISPATCH_EVENT,source_skill_id=source,edge_index=edge,command_index=j,raw_actor_operand=operand,activation_observed=True)
            for edge,source,j,operand in BY_DOLL[1079].MULTI_DISPATCH_CASTS[sid]]


def execute(did,rank,sid,tail,multi,extra=()):
    args=single(did,rank,sid,tail,extra=extra)
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
    before=deepcopy(args)
    result=(search_team_rounds if multi else search_team_orders)(**args)
    assert args==before and result['ranked_orders']==1,result.get('branches')
    n=args['events'][-1]['occurrence']+1
    es=result['best_replay_events'] if multi else args['events']+[cast(n,1,sid,spent=1,cooldown=1)]+_compile_tail(args['actions'][0],n)
    return es,run(es,[m(1,did,rank)])


@pytest.mark.parametrize('did,rank,sid',ATTACKS)
@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('n',[0,2])
def test_command_attack(did,rank,sid,multi,n):
    rules=BY_DOLL[did].CAST_ATTACK_COMPONENTS[sid]
    tail=[command_event(rule,n)|dict(hit_observations=[hp(lost=100,shield=0)]) for rule in rules]
    es,out=execute(did,rank,sid,tail,multi,[enemy_start(3,target=99)])
    expected={1015:[1000,750],1029:[1000,700 if rank<2 else 800,200],1038:[1000,650],
              1059:[(1000 if rank<5 else 1200)+650*n,(1000 if rank<5 else 1200)+(100 if rank<5 else 200)*n+650*n]}[did]
    rows=out['observed_callback_attacks']
    assert [r['raw_pow'] for r in rows]==expected
    assert [r['nominal_attack_component'] for r in rows]==expected
    assert out['enemy_survival_states'][99]['hp']==1000-100*len(rows)
    assert not out['hits'] and out['expected_total']['after']==0
    ledger=replay_damage_ledger(revision=REV,members=[m(1,did,rank)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    for r,hit,raw in zip(rows,ledger['hits'],expected,strict=True):
        assert r['cast_command_reference']==hit['cast_command_reference']
        if r['skill_id']==102907012:
            assert hit['expected_damage'] is None
        else:
            assert tuple(Fraction(hit[k]) for k in ('normal_hit','critical_hit','expected_damage'))==independent('1000',raw,CTX)
        if did==1059:
            assert r['stability_arguments']==[dict(command_index=1,raw_value=(2 if rank<5 else 3)+2*n)]
            assert not r['formula_observation']['input_semantics_confirmed']
    profile=next(r for r in doll_combat_profile(revision=REV,doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert len(profile['cast_attack_component_references'])==len(rules)


@pytest.mark.parametrize('did,rank,sid',CALLS)
@pytest.mark.parametrize('multi',[False,True])
def test_multi_dispatch(did,rank,sid,multi):
    es,out=execute(did,rank,sid,dispatch_events(sid),multi)
    refs=list(out['team_resource_dispatch_links'].values())
    assert [(r['edge_index'],r['source_skill_id'],r['command_index'],r['raw_actor_operand']) for r in refs]==list(BY_DOLL[did].MULTI_DISPATCH_CASTS[sid])
    assert len({r['cast_occurrence'] for r in refs})==1
    assert not out['observed_summon_states'] and not out['hits']
    assert all(not r['summon_creation_confirmed'] and not r['damage_confirmed'] for r in refs)
    p=next(r for r in doll_combat_profile(revision=REV,doll_id=did,rank=rank)['skills'] if r['skill_id']==sid)
    assert len(p['multi_dispatch_cast_references'])==3


@pytest.mark.parametrize('did,rank,sid',HEALS)
@pytest.mark.parametrize('multi',[False,True])
def test_heal_cast(did,rank,sid,multi):
    row=dict(event='team_heal',command_index=0,basis_value=1000,recipients=[dict(target_id=1,hp_recovered=777)])
    _,out=execute(did,rank,sid,[row],multi,[ally(3,1,hp=1000)])
    assert out['ally_survival_states'][1]['hp']==1777
    receipt=out['team_heal_receipts'][0]['nominal_receipt']['components'][0]
    assert receipt['targets'][0]['nominal_value']==1500
    assert not out['observed_callback_attacks']


@pytest.mark.parametrize('did,rank,sid',[(1015,0,10150501),(1059,6,10590702),(1029,0,10290701)])
@pytest.mark.parametrize('bad',['duplicate','source','edge','command','unconfirmed','old_turn','wrong_cast','ally_target','wrong_unit'])
def test_invalid_command(did,rank,sid,bad):
    row=command_event(BY_DOLL[did].CAST_ATTACK_COMPONENTS[sid][0])|dict(occurrence=4,unit_id=1,cast_occurrence=3)
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),row]
    if bad=='duplicate':es.append(dict(row,occurrence=5))
    elif bad=='source':row['skill_id']+=1
    elif bad=='edge':row['edge_index']=0
    elif bad=='command':row['attack_command_index']=1
    elif bad=='unconfirmed':row['activation_observed']=False
    elif bad=='old_turn':es.insert(-1,start(4,2));row['occurrence']=5
    elif bad=='wrong_cast':row['cast_occurrence']=2
    elif bad=='ally_target':row['target_id']=1
    elif bad=='wrong_unit':row['unit_id']=2
    with pytest.raises(ValueError):run(es,[m(1,did,rank)])


@pytest.mark.parametrize('did,rank,sid',[(1059,0,10590701),(1059,6,10590702)])
@pytest.mark.parametrize('bad',['missing','unconfirmed','missing_formula','extra_formula','missing_input','bool','negative','fraction','overflow'])
def test_invalid_lind_inputs(did,rank,sid,bad):
    row=command_event(BY_DOLL[did].CAST_ATTACK_COMPONENTS[sid][1])|dict(occurrence=4,unit_id=1,cast_occurrence=3)
    obs=row['formula_observation'];fid=next(iter(obs['inputs']));ref=next(iter(obs['inputs'][fid]))
    if bad=='missing':row.pop('formula_observation')
    elif bad=='unconfirmed':obs['confirmed_inputs']=False
    elif bad=='missing_formula':obs['inputs'].pop(fid)
    elif bad=='extra_formula':obs['inputs']['0']={}
    elif bad=='missing_input':obs['inputs'][fid].pop(ref)
    else:obs['inputs'][fid][ref]={'bool':True,'negative':-1,'fraction':1.5,'overflow':1000001}[bad]
    with pytest.raises(ValueError):run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid),row],[m(1,did,rank)])


@pytest.mark.parametrize('did,rank,sid',[(1079,0,10790701),(1079,6,10790702)])
@pytest.mark.parametrize('bad',['duplicate','source','edge','operand','command','unconfirmed','old_turn','no_source'])
def test_invalid_multi_dispatch(did,rank,sid,bad):
    row=dispatch_events(sid)[2]|dict(occurrence=4,unit_id=1,cast_occurrence=3)
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid),row]
    if bad=='duplicate':es.append(dict(row,occurrence=5))
    elif bad=='source':row['source_skill_id']=sid
    elif bad=='edge':row['edge_index']=None
    elif bad=='operand':row['raw_actor_operand']+=1
    elif bad=='command':row['command_index']=1
    elif bad=='unconfirmed':row['activation_observed']=False
    elif bad=='old_turn':es.insert(-1,start(4,2));row['occurrence']=5
    elif bad=='no_source':row.pop('source_skill_id')
    with pytest.raises(ValueError):run(es,[m(1,did,rank)])


@pytest.mark.parametrize('did,rank,sid',ATTACKS+CALLS+HEALS)
def test_no_automatic_execution(did,rank,sid):
    out=run([init(1,1,[(sid,0)]),start(2),cast(3,1,sid)],[m(1,did,rank)])
    assert not out['observed_callback_attacks'] and not out['team_resource_dispatch_links'] and not out['team_heal_receipts']


@pytest.mark.parametrize('did,rank,sid',ATTACKS)
def test_legacy_direct_damage_path_not_promoted(did,rank,sid):
    from gfl2tool.services.doll_combat.damage import _selection
    from gfl2tool.services.doll_combat.buff_damage import _select_component
    with pytest.raises(ValueError):
        _selection(REV,did,dict(rank=rank,skill_id=sid))
    if did==1059:
        with pytest.raises(ValueError):
            _select_component(REV,m(1,did,rank),dict(rank=rank,skill_id=sid,source_buff_counts={'10590908':2}))
