"""Boundary-local death formula modifiers, exact arithmetic and legacy isolation."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.acid_matrix_death_chain import _chain, death_chain_snapshot
from test_combat_acid_action_matrix_death_formula import formula, operands
from test_combat_acid_action_matrix_followup import _cfg, _obs
from test_combat_acid_vitals import state


def dynamic(**opts):
    f=formula()
    for r in f['rows']:
        r.update(unbroken=operands(attack=101,defense=100),broken=operands(attack=101,defense=100))
    f['dynamic_target']=dict(defense_mode='per_stack_percent',assume_base_defense_excludes_strong_acid=True,
        assume_boundary_snapshot=True,**opts)
    return f


@pytest.mark.parametrize('rank,stacks,mode',[(0,10,'per_stack_percent'),(1,10,'single_percent'),(2,0,'per_stack_percent'),(2,1,'per_stack_percent'),(2,15,'per_stack_percent'),(5,15,'per_stack_percent'),(6,15,'single_percent')])
def test_exact_defense(rank,stacks,mode):
    f=dynamic(); f['dynamic_target']['defense_mode']=mode
    cfg=dict(_cfg(damages=()),formula=f); obs=_obs(); original=deepcopy((cfg,obs))
    local=death_chain_snapshot(cfg,{2:(stacks,2)} if stacks else {},'allied_action_start')
    r=_chain(local,obs,(1,1),rank); h=r['bursts'][0]['hits'][0]['formula_receipt']
    reduction=(stacks if mode=='per_stack_percent' else int(bool(stacks))) if rank>=2 else 0
    exact=Fraction(101*(800 if rank>=5 else 600),1000)*101/(201-reduction)
    assert Fraction(h['exact_damage_before_critical_and_rounding'])==exact
    assert h['damage']==ceil(exact) and r['complete'] and (cfg,obs)==original
    assert h['strong_acid_defense']['reduction_permille']==10*reduction
    assert h['death_formula_snapshot']=='allied_action_start'


@pytest.mark.parametrize('flat,active',[(0,False),(50,False),(0,True),(50,True)])
def test_combined_buffs(flat,active):
    cfg=dict(_cfg(damages=()),formula=dynamic(assume_base_defense_excludes_enemy_buffs=True,assume_base_excludes_341101_separate_factor=True))
    obs=_obs(); obs['final_targets'][2].update(enemy_buffs=((11,True,flat),),mechty_key_debuffs=((341101,1),) if active else ())
    cfg=death_chain_snapshot(cfg,{2:(15,2)},'scheduled_enemy_action_end')
    r=_chain(cfg,obs,(1,1),2); h=r['bursts'][0]['hits'][0]['formula_receipt']
    defense=Fraction(100+flat)*Fraction(85,100)
    exact=Fraction(101*600,1000)*101/(101+defense)*(Fraction(5,4) if active else 1)
    assert Fraction(h['exact_damage_before_critical_and_rounding'])==exact
    assert h['damage']==ceil(exact) and ('acid_vulnerability' in h)==active
    assert Fraction(h['strong_acid_defense']['effective_defense'])==defense


@pytest.mark.parametrize('bad',['flag','mode','extra','null','snapshot','buff_ledger','vulnerability_ledger'])
def test_reject_missing_context(bad):
    f=dynamic(); cfg=dict(_cfg(damages=()),formula=f)
    if bad=='flag': f['dynamic_target']['assume_boundary_snapshot']=False
    elif bad=='mode': f['dynamic_target']['defense_mode']='invalid'
    elif bad=='extra': f['dynamic_target']['unknown']=True
    elif bad=='null': f['dynamic_target']=None
    elif bad=='buff_ledger': f['dynamic_target']['assume_base_defense_excludes_enemy_buffs']=True
    elif bad=='vulnerability_ledger': f['dynamic_target']['assume_base_excludes_341101_separate_factor']=True
    if bad!='snapshot': cfg=death_chain_snapshot(cfg,{},'allied_action_start')
    with pytest.raises(ValueError): _chain(cfg,_obs(),(1,1),2)


def test_expiry_and_cascade_target_independence():
    cfg=dict(_cfg(damages=()),formula=dynamic()); obs=_obs(); obs['final_targets'][2]=state(20)
    a=_chain(death_chain_snapshot(cfg,{2:(15,1),3:(1,2)},'allied_action_start'),obs,(1,1),2)
    b=_chain(death_chain_snapshot(cfg,{3:(1,1)},'allied_action_start'),obs,(1,1),2)
    assert a['complete'] and b['complete']
    assert a['bursts'][0]['hits'][0]['assumed_damage']>b['bursts'][0]['hits'][0]['assumed_damage']
    assert a['bursts'][1]['hits']==b['bursts'][1]['hits']
    assert a['bursts'][1]['hits'][0]['formula_receipt']['strong_acid_defense']['stacks']==1


def test_forced_remains_explicit():
    cfg=death_chain_snapshot(dict(_cfg(damages=()),formula=dynamic()),{2:(15,2)},'post_action_grants')
    obs=_obs(); obs['observed_deaths']=[]; obs['final_targets'][1]=state(100)
    r=_chain(cfg,obs,(1,1),2,forced_origins=(1,),forced_damage=[dict(origin=1,target_id=i,damage=5) for i in (1,2)])
    assert r['complete'] and r['projected_hp']=={1:95,2:95,3:100}
    assert 'formula_receipt' not in r['bursts'][0]['hits'][0]


def test_tick_boundary_integration():
    from test_combat_acid_action_matrix_tick_damage import enable,boundaries
    from test_combat_acid_action_matrix_toxic import combined,run,tick,chain
    from test_combat_acid_action_matrix_leap_resource import B,ULT
    from test_combat_acid_action_matrix_dynamic import model
    from test_combat_acid_action_matrix_area_acid import states
    p=enable(combined(acid=((1,2,2),(2,15,2)),initial=((1,2),),boundaries=[tick(2,1,1,'tick_first',targets=(1,))]))
    st=states(); st[1]=state(100,1)
    m=model(run(p,st,slots=((1,B,3),(2,ULT,3)),ch=dict(chain(active=(1,),damages=()),formula=dynamic())))
    assert m['complete']
    path=m['paths'][0]; receipt=boundaries(path)[0]['conditional_tick_chain']['bursts'][0]['hits'][0]['formula_receipt']
    assert receipt['death_formula_snapshot']=='enemy_tick_boundary' and receipt['strong_acid_defense']['stacks']==15
    assert path['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in path['projected_targets'].items())


def test_direct_action_snapshot():
    from test_combat_acid_action_matrix_toxic import combined,run,chain
    from test_combat_acid_action_matrix_leap_resource import B
    from test_combat_acid_action_matrix_dynamic import model,condition
    p=combined(acid=((2,15,2),),initial=((1,2),)); st={1:state(10),2:state(1000),3:state(1000)}
    m=model(run(p,st,[condition(1,attack=100)],slots=((1,B,1),),ch=dict(chain(active=(1,),damages=()),formula=dynamic())))
    assert m['complete']
    h=m['paths'][0]['death_chains'][0]['bursts'][0]['hits'][0]['formula_receipt']
    assert h['death_formula_snapshot']=='allied_action_start' and h['strong_acid_defense']['stacks']==15


def test_terrain_integration():
    from test_combat_acid_action_matrix_dynamic import condition,model
    from test_combat_acid_action_matrix_toxic import run,chain
    from test_combat_acid_action_matrix_support import P
    from test_combat_acid_action_matrix_mechty_area import setup
    from test_combat_acid_action_matrix_terrain_end import config
    from test_combat_acid_action_matrix_terrain_interleave import schedule
    p,sid,ult,g=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=dict(schedule((1,3,(1,))),assume_terrain_deaths_before_bursts=True)
    p['klukai_resource']['strong_acid']['initial_stacks']=[dict(target_id=2,stacks=10,duration=2)]
    st={i:state(1000,30) for i in (1,2,3)}
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)]
    m=model(run(p,st,rows,slots=((1,sid,1),(1,ult,3),(1,P,2)),ch=dict(chain(active=(),damages=()),formula=dynamic())))
    assert m['complete']
    for path in m['paths']:
        a=path['actions'][1]; burst=a['scheduled_terrain_action_end']['death_chain']
        h=burst['bursts'][0]['hits'][0]['formula_receipt']
        assert h['death_formula_snapshot']=='scheduled_enemy_action_end'
        assert h['strong_acid_defense']['stacks']==a['strong_acid']['stacks_after'][2]
        assert path['actions'][2]['hits'][0]['before']['hp']==burst['projected_hp'][2]


def test_global_tick_integration():
    from test_combat_acid_action_matrix_global_ultimate import global_setup
    from test_combat_acid_action_matrix_toxic import run,chain
    from test_combat_acid_action_matrix_dynamic import model
    from test_combat_acid_action_matrix_area_acid import states
    p,ult=global_setup(initial=((1,1),),acid=((1,2,1),(2,3,1)))
    st=states(); st[1]=state(100,0)
    m=model(run(p,st,slots=((1,ult,3),),ch=dict(chain(active=(1,),damages=()),formula=dynamic())))
    assert m['complete']
    g=m['paths'][0]['actions'][0]['global_ultimate']; hit=g['ticks'][0]['conditional_tick_chain']['bursts'][0]['hits'][0]
    assert hit['formula_receipt']['death_formula_snapshot']=='global_ultimate_tick'
    assert hit['formula_receipt']['strong_acid_defense']['stacks']==3
    assert all('formula_receipt' not in h for b in g['forced_chain']['bursts'] if b.get('trigger')=='forced' for h in b['hits'])
