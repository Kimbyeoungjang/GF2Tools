"""RC293: Echo and direct attacks with explicit target/resource observations."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_pro_alva_ultimate import ultimate
from test_combat_makiatto_variant import run
from test_combat_makiatto_targets import state, values
from test_combat_makiatto_trials import trial, run as repeated


def direct(rank, normal=False, critical=False):
    source=ultimate(rank,critical=critical)
    return dict(skill_id=10650101 if normal else 10650501+(rank>=4),provider_id=1,
                **{k:source[k] for k in ('target_id','distance','panel','target_defense','weakness_count','cover_multiplier','effects','damage')})


def echo(rank, points=4, stacks=3, count=2, raw=3, critical=False, cap=12):
    source=direct(rank,critical=critical)
    hit={k:source[k] for k in ('target_id','distance','target_defense','weakness_count','cover_multiplier','effects','damage')}
    hit['distance']=4
    return dict(skill_id=10650701 if rank==0 else 10650702 if rank<5 else 10650703,provider_id=1,
        points_before=points,spent_points=points,points_after_spend=0,point_cap=cap,isolated_spend_observed=True,
        raw_potential_operand=raw,panel=source['panel'],tile=dict(tile_id=1,distance=8,empty_observed=True),
        summon=dict(instance_id=101,summon_id=10650701 if rank<5 else 10650703,tile_id=1,nominal_duration=3),
        stack_transition=dict(before=stacks,after=0 if stacks==3 else stacks,points_after=min(cap,6) if rank and stacks==3 else 0,isolated_observed=True),
        hits=[dict(deepcopy(hit),target_id=91+i) for i in range(count)])


def independent(rank,receipt,kind='echo'):
    return resolve_doll_mechanics(revision='1216453',doll_id=1065,rank=rank,mechanic='alva_'+kind+'_observations',state=receipt)['result']


def events(rank,points=4,stacks=3,count=2):
    p=echo(rank,points,stacks,count,raw=points-1)
    es=[dict(event='turn_start',occurrence=1,turn=1),dict(event='alva_resource_state',occurrence=2,provider_id=1,provider_rank=rank,point_cap=12,before=None,after=points)]
    for i in range(count): es.append(state(len(es)+1,91+i,values(700,100,10)))
    es.append(dict(event='alva_echo',occurrence=len(es)+1,provider_rank=rank,provider_hp=1000,receipt=p,
                   target_afters=[dict(target_id=91+i,after=values(200,0,max(0,10-points))) for i in range(count)]))
    return es


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[1,4,12])
@pytest.mark.parametrize('stacks',[0,2,3])
@pytest.mark.parametrize('count',[0,1,3])
def test_echo_cast(rank,points,stacks,count):
    p=echo(rank,points,stacks,count,raw=points-1); original=deepcopy(p)
    out=independent(rank,p)
    assert out['hit_count']==count and out['points_after']==(6 if rank and stacks==3 else 0)
    assert out['summon_id']==(10650701 if rank<5 else 10650703)
    assert out['stack_transition']['after']==(0 if stacks==3 else stacks)
    assert out['stack_transition']['observed_minus_nominal']==0 and p==original
    for h in out['hits']:
        for m in h['attack']['models'].values():
            assert m['coefficient_permille']==points*(150 if rank==0 else 200)
            assert m['damage']['normal_hit']==ceil(Fraction(points*(150 if rank==0 else 200),2))
            assert m['nominal_stability_damage']==points


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('normal',[False,True])
@pytest.mark.parametrize('critical',[False,True,None])
def test_direct(rank,normal,critical):
    out=independent(rank,direct(rank,normal,critical),'direct_attack')
    m=out['models']['displayed_spend']
    assert m['damage']['normal_hit']==(400 if normal else 500)
    assert m['damage']['critical_hit']==(600 if normal else 750)
    assert out['element']==('physical' if normal else 'ice')
    assert out['nominal_self_buff_duration']==(None if normal else 3)
    assert m['nominal_stability_damage']==2


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('stacks',[0,3])
def test_integrated_echo(rank,stacks):
    es=events(rank,stacks=stacks); saved=deepcopy(es)
    out=run(es,6,points=3)
    assert out['alva_bridge']['resource']['current_points']==(6 if rank and stacks==3 else 0)
    assert out['target_ledger']['targets'][91]==out['target_ledger']['targets'][92]==values(200,0,6)
    assert es==saved and not out['damage_scoring']
    r=trial(1,es)
    result=repeated([r]); assert result['runs'][0]['damage_count']==2
    assert result['runs'][0]['stability_count']==2
    assert [s['hit_index'] for s in result['damage_samples']]==[1,2]
    assert result['damage_cohorts'][0]['spent_points']==4


@pytest.mark.parametrize('rank',range(7))
def test_integrated_direct(rank):
    es=[dict(event='turn_start',occurrence=1,turn=1),state(2,91,values(700,100,10)),
        dict(event='alva_direct_attack',occurrence=3,provider_rank=rank,provider_hp=1000,receipt=direct(rank),target_after=values(200,0,8))]
    result=run(es,6,points=3)
    assert result['target_ledger']['targets'][91]==values(200,0,8)
    assert result['alva_bridge']['provider_rank']==rank
    r=trial(1,es); out=repeated([r]); assert out['damage_samples'][0]['skill_id']==10650501+(rank>=4)


@pytest.mark.parametrize('bad',['skill','spend','bool','tile','occupied','distance','summon','summon_tile','duration','stacks','consumption','gain','duplicate','ally','raw','loss','critical','cap'])
def test_echo_invalid(bad):
    p=echo(6)
    if bad=='skill': p['skill_id']=10650702
    elif bad=='spend': p['spent_points']=3
    elif bad=='bool': p['isolated_spend_observed']=1
    elif bad=='tile': p['tile']['distance']=9
    elif bad=='occupied': p['tile']['empty_observed']=False
    elif bad=='distance': p['hits'][0]['distance']=5
    elif bad=='summon': p['summon']['summon_id']=10650701
    elif bad=='summon_tile': p['summon']['tile_id']=2
    elif bad=='duration': p['summon']['nominal_duration']=2
    elif bad=='stacks': p['stack_transition']['before']=4
    elif bad=='consumption': p['stack_transition']['after']=1
    elif bad=='gain': p['stack_transition'].update(before=2,after=2)
    elif bad=='duplicate': p['hits'][1]['target_id']=91
    elif bad=='ally': p['hits'][1]['target_id']=1
    elif bad=='raw': p['raw_potential_operand']=True
    elif bad=='loss': p['hits'][0]['damage']['hp_lost']=1001
    elif bad=='critical': p['hits'][0]['damage']['critical_observed']=1
    elif bad=='cap': p['point_cap']=3
    with pytest.raises(ValueError): independent(6,p)


@pytest.mark.parametrize('bad',['state','loss','ally','stale','cap','order','missing','dead','duplicate_summon'])
def test_bridge_invalid(bad):
    es=events(6)
    p=es[-1]['receipt']
    if bad=='state': es.pop(-2)
    elif bad=='loss': es[-1]['target_afters'][0]['after']['hp']=201
    elif bad=='ally': p['hits'][0]['target_id']=2
    elif bad=='stale': es[1]['after']=5
    elif bad=='cap': p['point_cap']=10
    elif bad=='order': es[-1]['target_afters'].reverse()
    elif bad=='missing': es[-1]['target_afters'].pop()
    elif bad=='dead': es[2]['after']['hp']=0
    elif bad=='duplicate_summon':
        e=deepcopy(es[-1]); e['occurrence']+=1; e['receipt'].update(points_before=6,spent_points=6); es.append(e)
    with pytest.raises(ValueError): run(es,6,points=3)


def test_raw_operand_separate_and_capped_gain():
    p=echo(1,points=4,raw=4,cap=4)
    out=independent(1,p)
    models=out['hits'][0]['attack']['models']
    assert models['displayed_spend']['coefficient_permille']==800
    assert models['raw_operand']['coefficient_permille']==1000
    assert out['points_after']==4


def test_echo_followed_by_ultimate():
    es=events(6)
    es.append(state(len(es)+1,93,values(700,100,10)))
    p=ultimate(6,points=6,raw=5); p['target_id']=93
    es.append(dict(event='alva_ultimate',occurrence=len(es)+1,provider_rank=6,provider_hp=1000,
                   receipt=p,single_target_observed=True,shield_instances_after=[],ally_gain=None,target_after=values(200,0,4)))
    out=run(es,6,points=3)
    assert out['alva_bridge']['resource']['current_points']==0
    assert out['observations'][-1]['ultimate']['spent_points']==6
    assert out['target_ledger']['targets'][93]==values(200,0,4)


def test_echo_no_hit_still_spends_and_summons():
    out=run(events(5,count=0),6,points=3)
    assert out['alva_bridge']['resource']['current_points']==6
    assert out['observations'][-1]['echo']['summon_id']==10650703
    assert 'target_ledger' not in out


def test_observed_gain_mismatch_preserved():
    p=echo(6); p['stack_transition']['points_after']=5
    out=independent(6,p)
    assert out['points_after']==5 and out['stack_transition']['observed_minus_nominal']==-1
