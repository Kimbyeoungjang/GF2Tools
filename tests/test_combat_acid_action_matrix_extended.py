"""Extended candidate replays and isolated special-damage ledgers."""
from copy import deepcopy
from itertools import permutations

import pytest

from gfl2tool.services.doll_combat.acid_action_search import _orders
from test_combat_acid_action_matrix import plan, prepared
from test_combat_acid_action_matrix_buffs import matrix, kplan
from test_combat_acid_sleepwalking import walking_plan
from test_combat_acid_resolved_schedule import klukai_inventory, klukai_schedule, expanded_fact, fill
from test_combat_acid_joint_schedule import action
from test_combat_acid_schedule_nominal import unit


def walking_matrix():
    b,s=walking_plan()
    mechty=s.pop('mechty_buff_plan')['variants']
    special=s.pop('special_plan')['variants']
    r=matrix(s)
    r['extended_state']=True
    p=plan(b,r)['action_matrix']
    assert p['evaluation']['status']=='blocked_missing_extended_plans'
    r['mechty_buff_plan']=dict(pairs=[dict({k:v for k,v in c.items() if k!='variant_id'},pair_id=i) for i,c in enumerate(mechty,1)])
    r['special_plan']=dict(declared_complete=True,pairs=[dict(pair_id=i,events=c['events']) for i,c in enumerate(special,1)])
    return b,r


def test_walking_full_matrix_and_token():
    b,r=walking_matrix(); original=deepcopy(r)
    p=plan(b,r)['action_matrix']
    assert r==original
    assert p['legal_pair_count']==2 and p['extended_state']['walking_pair_ids']==[1,2]
    assert p['special_damage']['all_bases_available']
    assert len(p['mechty_buffs']['pairs'][0]['heals'])==4
    assert [x['raw_permille'] for x in p['attack_buffs']['cases'][0]['terms']]==[300,200,200]
    cases=prepared(b,r)
    out=plan(b,r,cases)
    assert out['planned_count']==4
    e=out['action_matrix']['evaluation']
    assert e['status']=='blocked_extended_damage_formula' and not e['models'] and not e['pairs']
    r['special_plan']['pairs'][0]['events'].clear()
    with pytest.raises(ValueError,match='토큰'): plan(b,r,cases)


def test_walking_missing_all_grenades():
    b,r=walking_matrix(); r['special_plan']['pairs'][0]['events'].clear()
    p=plan(b,r)['action_matrix']
    assert not p['special_damage']['all_bases_available']
    assert len(p['special_damage']['pairs'][0]['variants'][0]['missing_sleepwalking_grenades'])==3
    assert p['special_damage']['pairs'][1]['all_bases_available']
    assert p['evaluation']['status']=='blocked_extended_damage_formula'


@pytest.mark.parametrize('change',[lambda p:p.pop(),lambda p:p[1].update(pair_id=1),lambda p:p[0].update(pair_id=True)])
def test_special_plan_coverage(change):
    b,r=walking_matrix(); change(r['special_plan']['pairs'])
    with pytest.raises(ValueError): plan(b,r)


@pytest.mark.parametrize('field',['mechty_buff_plan','special_plan'])
def test_missing_plans_no_ranking(field):
    b,r=walking_matrix(); del r[field]
    p=plan(b,r)['action_matrix']
    assert p['evaluation']['status']=='blocked_missing_extended_plans'


def test_awaken_and_dispel_pair_local():
    b,r=walking_matrix()
    for m,c,s in zip(r['state_models'],r['mechty_buff_plan']['pairs'],r['special_plan']['pairs'],strict=True):
        m['mechty_awaken']=dict(turn=1,after_action=1,skill_id=105109089)
        c['leap_actions']=[a for a in c['leap_actions'] if (a['turn'],a['action_index'])==(1,1)]
        c['dispel_observations']=[dict(turn=1,debuffs_before=5,debuffs_after=1)]
        s['events']=[a for a in s['events'] if (a['turn'],a['after_action'])==(1,1)]
    p=plan(b,r)['action_matrix']
    assert p['special_damage']['all_bases_available']
    assert all(not a['final_sleepwalking'] for a in p['mechty_buffs']['pairs'])
    assert all(a['dispel_observations'][0]['dispel_error']==0 for a in p['mechty_buffs']['pairs'])


def recast_matrix():
    b=klukai_inventory(); r=matrix(klukai_schedule(),permute=[1]); r['extended_state']=True
    r['rounds'][0].append(action([4],doll_id=1051,skill_position=3))
    for m in r['state_models']:
        m['units'][0]=unit(1051,[10510501])
        m['nominal']['facts'].append(expanded_fact(3,(4,)))
    return b,r


def test_recast_atomic_order_and_facts():
    b,r=recast_matrix(); original=deepcopy(r)
    p=kplan(b,r)['action_matrix']
    assert r==original and p['pair_count']==p['legal_pair_count']==4
    assert [[a['original_index'] for a in x['action_origins']] for x in p['pairs']]==[[1,2,3],[3,1,2]]*2
    assert [next(a['action_index'] for a in x['state_replay']['actions'] if a['kind']=='recast') for x in p['pairs']]==[2,3]*2
    assert all(next(a['nominal_recast']['killed_targets'] for a in x['state_replay']['actions'] if a['kind']=='recast')==[1,2] for x in p['pairs'])
    r['input_matrix_token']=p['matrix_token']
    out=kplan(b,r,fill({},dict(p,schedule_token=p['matrix_token'])))
    assert out['planned_count']==16
    assert out['action_matrix']['evaluation']['status']=='blocked_extended_damage_formula'


def test_recast_insufficient_cost_excludes_pairs():
    b,r=recast_matrix(); r['state_models'][0]['nominal']['klukai_recasts'][0]['cost']=2
    p=kplan(b,r)['action_matrix']
    assert p['legal_pair_count']==2
    assert all(not a['case_ids'] for a in p['pairs'][:2])


@pytest.mark.parametrize('index',[1,2])
def test_recast_domains_locked(index):
    b,r=recast_matrix(); r['search']['domains']=[dict(turn=1,action_index=index,alternatives=[dict(skill_position=2,target_ids=[5],fact={})])]
    with pytest.raises(ValueError,match='묶음'): kplan(b,r)


def test_atomic_interleaving_matches_brute_force():
    actions=[dict(doll_id=d,kind=k) for d,k in [(1,'primary'),(1,'recast'),(2,'primary'),(1,'extra'),(3,'primary')]]
    expected=[p for p in permutations(range(5)) if p.index(1)==p.index(0)+1 and p.index(1)<p.index(3)]
    assert _orders(actions,True)==expected and len(expected)==12
    with pytest.raises(ValueError,match='256'): _orders(actions,True,11)


def test_legacy_recast_requires_opt_in():
    b,r=recast_matrix(); del r['extended_state']
    with pytest.raises(ValueError,match='재시전'): kplan(b,r)


def test_no_mechty_plan_cannot_claim_special_coverage():
    b,r=walking_matrix(); del r['mechty_buff_plan']
    p=plan(b,r)['action_matrix']
    assert not p['special_damage']['all_bases_available']
    assert all(x['missing_mechty_plan'] for x in p['special_damage']['pairs'])


def test_awakening_follows_action_origin():
    from test_combat_acid_action_matrix_buffs import klukai_fixture
    b,r=klukai_fixture(); r['extended_state']=True
    for row in b.rows['doll_key_values.csv']:
        if row['doll_id']=='1051' and row['kind']=='expansion_keys': row['value']='921051'
    for m in r['state_models']:
        m['mechty_sleepwalking']=True
        m['mechty_awaken']=dict(turn=1,after_action=1,skill_id=105109089)
    p=kplan(b,r)['action_matrix']
    assert p['legal_pair_count']==4
    assert [a['state_replay']['mechty_awaken']['after_action'] for a in p['pairs']]==[1,2,1,2]
    assert all(not x['state_replay']['mechty_sleepwalking_final'] for x in p['pairs'])
    assert p['evaluation']['status']=='blocked_missing_extended_plans'


def test_extended_state_requires_nominal_resolution():
    from test_combat_acid_action_matrix import request
    b,r=request(); r['extended_state']=True
    with pytest.raises(ValueError,match='명목 타격'): plan(b,r)
