"""Conditional toxic death-burst formula and legacy replay parity."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.acid_matrix_death_chain import _chain
from test_combat_acid_action_matrix_followup import _cfg, _obs
from test_combat_acid_vitals import state


def operands(attack=100, defense=0, cover=1, critical=False):
    return dict(final_attack=attack,target_defense=defense,damage_bonus_percent=0,
                weakness_count=0,cover_multiplier=cover,critical=critical,crit_damage_percent=150)


def formula():
    return dict(rows=[dict(target_id=i,unbroken=operands(cover='0.5'),broken=operands()) for i in (1,2,3)],
                assume_community_formula=True,assume_static_effective_operands=True,assume_per_hit_ceiling=True)


@pytest.mark.parametrize('rank,broken,expected',[(0,False,30),(4,True,60),(5,False,40),(6,True,80)])
def test_rank_and_break(rank,broken,expected):
    obs=_obs(); obs['final_targets'][2]=state(100,0 if broken else 5,broken)
    cfg=dict(_cfg(damages=()),formula=formula()); old=deepcopy((cfg,obs))
    r=_chain(cfg,obs,(1,1),rank)
    assert r['complete'] and (cfg,obs)==old
    h=r['bursts'][0]['hits'][0]
    assert h['assumed_damage']==expected and h['formula_receipt']['damage']==expected
    assert r['projected_hp'][2]==100-expected and r['projected_hp'][3]==100
    assert not r['actual_damage_predicted'] and not r['actual_formula_confirmed']


@pytest.mark.parametrize('rank',range(7))
def test_cascade_parity(rank):
    obs=_obs(); obs['final_targets'][2]=state(30); obs['final_targets'][3]=state(20)
    cfg=dict(_cfg(damages=()),formula=formula())
    r=_chain(cfg,obs,(1,1),rank)
    d=40 if rank>=5 else 30
    explicit=_chain(_cfg(damages=((1,2,d),(2,3,d))),obs,(1,1),rank)
    assert r['complete'] and explicit['complete']
    assert r['projected_hp']==explicit['projected_hp']=={1:0,2:0,3:0}
    assert [b['origin'] for b in r['bursts']]==[1,2,3]


@pytest.mark.parametrize('bad',['duplicate','missing','unknown','flag','mixed','probability','negative','bool'])
def test_reject_invalid(bad):
    cfg=dict(_cfg(damages=()),formula=formula()); f=cfg['formula']
    if bad=='duplicate': f['rows'][1]['target_id']=1
    elif bad=='missing': f['rows'].pop()
    elif bad=='unknown': f['rows'][1]['target_id']=99
    elif bad=='flag': f['assume_per_hit_ceiling']=False
    elif bad=='mixed': cfg['damage']=[dict(origin=1,target_id=2,damage=10)]
    elif bad=='probability': f['rows'][0]['broken'].update(critical=None,crit_rate_percent=30)
    elif bad=='negative': f['rows'][0]['broken']['target_defense']=-1
    else: f['rows'][0]['target_id']=True
    with pytest.raises(ValueError): _chain(cfg,_obs(),(1,1),2)


def test_exact_rounding_critical():
    cfg=dict(_cfg(damages=()),formula=formula())
    cfg['formula']['rows'][1]['unbroken']=operands(attack=101,defense=101,critical=True)
    r=_chain(cfg,_obs(),(1,1),2)
    h=r['bursts'][0]['hits'][0]
    assert h['assumed_damage']==46
    assert h['formula_receipt']['exact_damage_before_critical_and_rounding']=='303/10'


def test_interleaved_integration():
    from test_combat_acid_action_matrix_dynamic import condition, model
    from test_combat_acid_action_matrix_toxic import run, chain
    from test_combat_acid_action_matrix_support import P
    from test_combat_acid_action_matrix_mechty_area import setup
    from test_combat_acid_action_matrix_terrain_end import config
    from test_combat_acid_action_matrix_terrain_interleave import schedule
    p,sid,ult,g=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=dict(schedule((1,3,(1,))),assume_terrain_deaths_before_bursts=True)
    st={i:state(1000,30) for i in (1,2,3)}
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)]
    ch=dict(chain(active=(),damages=()),formula=formula())
    m=model(run(p,st,rows,slots=((1,sid,1),(1,ult,3),(1,P,2)),ch=ch))
    assert m['complete']
    for path in m['paths']:
        r=path['actions'][1]['scheduled_terrain_action_end']; burst=r['death_chain']
        assert burst['bursts'][0]['hits'][0]['formula_receipt']['coefficient_permille']==600
        assert path['actions'][2]['hits'][0]['before']['hp']==burst['projected_hp'][2]
        assert path['effective_hp_loss']==sum(1000-v['hp'] for v in path['projected_targets'].values())


def test_forced_damage_remains_explicit():
    obs=_obs(); obs['observed_deaths']=[]; obs['final_targets'][1]=state(100)
    cfg=dict(_cfg(damages=()),formula=formula())
    r=_chain(cfg,obs,(1,1),2,forced_origins=(1,))
    assert not r['complete'] and r['pending_origins']==[1]
    assert all(x['trigger']=='forced' for x in r['missing_damage'])
    r=_chain(cfg,obs,(1,1),2,forced_origins=(1,),forced_damage=[dict(origin=1,target_id=i,damage=5) for i in (1,2)])
    assert r['complete'] and r['projected_hp']=={1:95,2:95,3:100}
    assert 'formula_receipt' not in r['bursts'][0]['hits'][0]
