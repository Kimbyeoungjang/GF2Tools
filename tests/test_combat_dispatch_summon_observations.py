"""Exact dispatch receipt and local followup HP observations; no game inference."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.team_resources import DISPATCH_EVENT
from gfl2tool.services.doll_combat.team_search import search_team_orders, _prepare_templates
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_survival import e, m, run, start
from test_team_resources import init, cast
from test_batch_search import single, round_plan, tick
from test_combat_resource_variant_outcome import SPRING, variant_stream
from test_summon_resource_callbacks import arguments, local
from test_observed_summon_callbacks import spawn, attack, remove
from test_combat_enemy_state import start as enemy_start
from test_observed_damage_callbacks import CTX


def dispatch(**kw):
    return dict(event=DISPATCH_EVENT, command_index=0, raw_actor_operand=104700, activation_observed=True) | kw


@pytest.mark.parametrize('did,rank,sid,amount',SPRING)
@pytest.mark.parametrize('variant',[False,True])
@pytest.mark.parametrize('before_gain',[False,True])
def test_dispatch_replay(did,rank,sid,amount,variant,before_gain):
    es=variant_stream(rank,sid)
    if not variant:
        es[2]['receipt'].pop('replacement')
    row=dispatch(unit_id=1,cast_occurrence=3,occurrence=4 if before_gain else 5)
    if before_gain:
        es[-1]['occurrence']=5
        es.insert(-1,row)
    else:
        es.append(row)
    saved=deepcopy(es)
    out=run(es,[m(1,did,rank)])
    assert out['team_resource_states'][1]['remaining_points']==2+amount
    link=out['team_resource_dispatch_links'][3]
    assert link['actual_skill_id']==sid+10*variant
    assert not link['summon_creation_confirmed'] and not link['damage_confirmed']
    assert out['observed_summon_states']=={} and out['expected_total']['after']==0
    assert es==saved


@pytest.mark.parametrize('did,rank,sid,amount',SPRING)
@pytest.mark.parametrize('variant',[False,True])
@pytest.mark.parametrize('multi',[False,True])
def test_dispatch_search(did,rank,sid,amount,variant,multi):
    es=variant_stream(rank,sid)
    args=single(did,rank,sid,[dispatch(),dict(event='team_resource_command_gain',command_index=1,activation_observed=True)])
    args['events'][0]=es[0]
    if variant:
        args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    if multi:
        actions=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(actions),round_plan(actions,before=[tick(sid=sid)])]
        out=search_team_rounds(**args)
        assert out['ranked_orders']==1
        links=out['branches'][-1]['snapshot']['dispatch_links']
        assert len(links)==2
    else:
        out=search_team_orders(**args)
        assert out['ranked_orders']==1
        links=out['branches'][-1]['snapshot']['dispatch_links']
        assert len(links)==1
    assert all(x['actual_skill_id']==sid+10*variant for x in links.values())
    assert out['branches'][-1]['snapshot']['observed_summon_states']=={}


@pytest.mark.parametrize('bad',['operand','index','false','duplicate','stale','wrong_cast','boolean','other_skill','extra_model'])
def test_dispatch_invalid(bad):
    es=variant_stream(0,10470401)
    row=dispatch(unit_id=1,cast_occurrence=3,occurrence=5)
    es.append(row)
    if bad=='operand':row['raw_actor_operand']=10470908
    elif bad=='index':row['command_index']=1
    elif bad=='false':row['activation_observed']=False
    elif bad=='duplicate':es.append(dict(row,occurrence=6))
    elif bad=='stale':es.insert(-1,start(5,2));row['occurrence']=6
    elif bad=='wrong_cast':row['cast_occurrence']=2
    elif bad=='boolean':row['command_index']=False
    elif bad=='extra_model':row['summon_model_id']=104700
    else:
        es=[init(1,1,[(10470101,0)]),start(2),cast(3,1,10470101),dict(row,occurrence=4)]
    with pytest.raises(ValueError):run(es,[m(1,1047)])


def hp(target=99,lost=100,shield=50):
    return dict(event='enemy_hit_observed',target_id=target,hp_lost=lost,shield_consumed=shield)


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('modeled',[False,True])
def test_summon_damage_search(multi,modeled):
    a=attack(**({'damage_context':CTX} if modeled else {}))
    args=arguments([local(spawn()),local(a)|dict(hit_observations=[hp()]),local(remove())])
    args['events'].append(enemy_start(3,target=99))
    saved=deepcopy(args)
    if multi:
        actions=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(actions)]
        out=search_team_rounds(**args)
    else:
        out=search_team_orders(**args)
        assert args==saved
    assert out['ranked_orders']==1
    s=out['branches'][-1]['snapshot']
    assert s['enemy_survival_states'][99]['hp']==900
    assert s['enemy_survival_states'][99]['shield']==150
    assert s['enemy_hit_receipts'][0]['summon_instance_id']==10
    assert s['observed_summon_states'][10]['active'] is False
    assert out['branches'][-1]['modeled_delta']['after']==0


@pytest.mark.parametrize('bad',[hp(target=98),dict(event='stability_hit',command_index=0,current_after=0,broken_after=True),hp(lost=-1)])
def test_summon_wrong_observation_template(bad):
    args=arguments([local(spawn()),local(attack())|dict(hit_observations=[bad])])
    with pytest.raises(ValueError):_prepare_templates(args['actions'])


@pytest.mark.parametrize('multi',[False,True])
def test_summon_kill_blocks_later_attack(multi):
    args=arguments([local(spawn()),local(attack())|dict(hit_observations=[hp(lost=1000)]),local(attack())])
    args['events'].append(enemy_start(3,target=99))
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
        out=search_team_rounds(**args)
    else:
        out=search_team_orders(**args)
    assert out['ranked_orders']==0


@pytest.mark.parametrize('did,rank,sid,amount',SPRING)
def test_springfield_dispatch_profile_and_real_summon(did,rank,sid,amount):
    from gfl2tool.services.doll_combat.profile import doll_combat_profile
    p=doll_combat_profile(revision='1216453',doll_id=did,rank=rank)
    skill=next(r for r in p['skills'] if r['skill_id']==sid)
    assert skill['dispatch_command_reference']==dict(field=17,command_index=0,raw_actor_operand=104700,summon_creation_confirmed=False)
    refs=[x for r in p['skill_replacement_references'] for x in r['dispatch_command_references']]
    assert refs==[dict(source_skill_id=sid,actual_skill_id=sid+10,field=17,command_index=0,raw_actor_operand=104700,summon_creation_confirmed=False)]
    es=variant_stream(rank,sid)
    es.append(dispatch(unit_id=1,cast_occurrence=3,occurrence=5))
    # A distinct key-root creation record, not the actor operand. The source
    # only establishes reachability, not key equip/activation or cast causality.
    es.append(e(6,'summon_spawn_observed',unit_id=1,summon_instance_id=10,
                root_type='key',root_id=921047,source_type='skill',source_id=104709082,
                summon_command_index=0,summon_model_id=10470908))
    out=run(es,[m(1,did,rank)])
    assert out['observed_summon_states'][10]['source']['summon_model_id']==10470908
    assert not out['team_resource_dispatch_links'][3]['summon_creation_confirmed']
    es[-1]['summon_model_id']=104700
    with pytest.raises(ValueError):run(es,[m(1,did,rank)])


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('typed',[False,True])
def test_callback_damage_search(multi,typed):
    from test_summon_callback_components import search_config
    from test_combat_typed_callback_sequence import with_typed
    args=search_config(not typed)
    if typed:
        row=with_typed(args)
        args['actions'][0]['events'].append(row)
    row=args['actions'][0]['events'][-1]
    row['hit_observations']=[hp(lost=111,shield=20)]
    args['events'].append(enemy_start(4,target=99))
    # The preceding direct hit must also have a fresh state observation;
    # all hits on the same target in both orders are explicitly recorded.
    for a in args['actions']:
        a['events'][0]['hit_observations']=[hp(lost=100,shield=0)]
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions,2)]
        out=search_team_rounds(**args)
    else:
        out=search_team_orders(**args)
    assert out['ranked_orders']==2
    leaves=[r for r in out['branches'] if len(r['path'])==2]
    for leaf in leaves:
        snap=leaf['snapshot']
        assert snap['enemy_survival_states'][99]['hp']==689
        assert snap['enemy_survival_states'][99]['shield']==180
        cb=[x for x in snap['enemy_hit_receipts'] if x['hit_kind'] in ('doll_callback_observed','typed_callback_observed')]
        assert len(cb)==1 and cb[0]['unit_id']==(3 if typed else 2)
        assert 'summon_instance_id' not in cb[0]


@pytest.mark.parametrize('multi',[False,True])
def test_independent_summon_instances(multi):
    args=arguments([local(spawn()),local(spawn(summon_instance_id=11)),local(attack())|dict(hit_observations=[hp()]),
                    local(attack(summon_instance_id=11))|dict(hit_observations=[hp(lost=200,shield=0)]),local(remove())])
    args['events'].append(enemy_start(3,target=99))
    if multi:
        actions=args.pop('actions');args.pop('action_count');args['rounds']=[round_plan(actions)]
        out=search_team_rounds(**args)
    else:
        out=search_team_orders(**args)
    assert out['ranked_orders']==1
    s=out['branches'][-1]['snapshot']
    assert [r['summon_instance_id'] for r in s['enemy_hit_receipts']]==[10,11]
    assert s['enemy_survival_states'][99]['hp']==700
    assert s['observed_summon_states'][10]['active'] is False
    assert s['observed_summon_states'][11]['active'] is True
