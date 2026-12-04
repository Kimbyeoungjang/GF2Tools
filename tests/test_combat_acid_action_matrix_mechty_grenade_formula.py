"""Conditional grenade formula replay; synthetic operands, no live-game confirmation."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary
from test_combat_acid_action_matrix_mechty_grenade_state import carry, resource
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence
from gfl2tool.services.doll_combat.mechty_grenade_formula import FORMULA_MODE, FIELDS

GEO = dict(target_tiles={1:(3,2),2:(4,2),3:(8,2)})
POS = ((0,0),tuple(GEO['target_tiles'].items()),(),((1051,(2,2)),))


def formula(raw, *, bonus=False):
    raw.pop('damage_by_target')
    raw['assume_explicit_final_damage'] = False
    raw['formula_by_target'] = dict(rows=[dict(target_id=i, **{k:dict(final_attack=100,
        target_defense=100,damage_bonus_percent=50,weakness_count=2,
        cover_multiplier='0.5' if k.endswith('_unbroken') else '1',
        critical=k.startswith('basic'),crit_damage_percent=150) for k in FIELDS}) for i in GEO['target_tiles']],
        assume_community_formula=True,assume_effective_operands_static_by_kind_and_break=True,
        assume_base_bonus_excludes_optional_grenade_enhancement=True,assume_per_hit_ceiling=True)
    if bonus:
        raw['basic_bonus'] = dict(assume_area_grants_while_dream_active=True,
            assume_basic_consumes_on_cast=True,assume_refresh_through_next_turn=True,
            assume_additive_100_percent=True)
    return raw


def raw_config(rank=4, bonus=False):
    *_,n=leap_config(rank=rank)
    return formula(enable_grenades(n,rank),bonus=bonus)


@pytest.mark.parametrize('rank',[0,3,4,6])
def test_candidate_formula_and_rounding(rank):
    raw=raw_config(rank); before=deepcopy(raw)
    cfg=configure_grenades(raw,GEO,rank)
    assert raw==before and cfg['damage_mode']==FORMULA_MODE
    assert cfg['damage'][1]==dict(area_unbroken=59,area_broken=117,basic_unbroken=88,basic_broken=176)
    assert cfg['formula_receipts'][1]['area_unbroken']['exact_damage_before_critical_and_rounding']=='117/2'
    assert cfg['formula_receipts'][1]['basic_broken']['coefficient_permille']==1300


@pytest.mark.parametrize('timing',['immediate_zero','action_end'])
def test_enhanced_break_replay(timing):
    cfg=configure_grenades(raw_config(bonus=True),GEO,4)
    st={i:state(1000,5) for i in GEO['target_tiles']}
    r,_,_,_,total,loss,excess,blocker=grenade_sequence(cfg,3,POS,st,timing,None,set(),(2,1),4,dream_state=(3,0))
    assert blocker is None and r['damage_mode']==FORMULA_MODE
    assert r['basic_bonus']['damage_mode']=='additive_formula_research'
    h=r['events'][1]['hits'][0]
    assert h['before']['broken'] and h['assumed_damage']==293
    assert h['formula_research']['effective_damage_bonus_percent']=='150'
    assert h['formula_research']['enhancement_bonus_percent']==100
    assert r['events'][2]['hits'][0]['formula_research']['enhancement_bonus_percent']==0
    assert total==loss+excess and loss==3000-sum(v['hp'] for v in st.values())


def test_exact_fraction_and_no_double_round():
    raw=raw_config(); op=raw['formula_by_target']['rows'][0]['basic_unbroken']
    op.update(final_attack=7,target_defense=6,damage_bonus_percent='12.5',weakness_count=1,cover_multiplier='0.7',crit_damage_percent=175)
    cfg=configure_grenades(raw,GEO,4)
    exact=7*Fraction(13,10)*Fraction(7,13)*Fraction(9,8)*Fraction(11,10)*Fraction(7,10)
    row=cfg['formula_receipts'][1]['basic_unbroken']
    assert Fraction(row['exact_damage_before_critical_and_rounding'])==exact
    assert row['damage']==ceil(exact*Fraction(7,4))


@pytest.mark.parametrize('bad',['duplicate','missing','flag','both','old_bonus','rank','negative_attack','negative_defense','bad_weakness','bad_cover','bad_crit','bad_crit_damage','bad_bonus','overflow','extra_coef','nan','bool_number'])
def test_validation(bad):
    raw=raw_config(bonus=True); spec=raw['formula_by_target']; op=spec['rows'][0]['area_unbroken']; rank=4
    if bad=='duplicate': spec['rows'][1]['target_id']=1
    if bad=='missing': spec['rows'].pop()
    if bad=='flag': raw['assume_explicit_final_damage']=True
    if bad=='both': raw['damage_by_target']=[]
    if bad=='old_bonus': raw['basic_bonus']['enhanced_damage_by_target']=[]
    if bad=='rank': raw=raw_config(rank=3,bonus=True); rank=3
    if bad=='negative_attack': op['final_attack']=0
    if bad=='negative_defense': op['target_defense']=-1
    if bad=='bad_weakness': op['weakness_count']=3
    if bad=='bad_cover': op['cover_multiplier']=2
    if bad=='bad_crit': op['critical']=None
    if bad=='bad_crit_damage': op['crit_damage_percent']=99
    if bad=='bad_bonus': op['damage_bonus_percent']=-101
    if bad=='overflow': op.update(final_attack=10**12,target_defense=0,damage_bonus_percent=100,cover_multiplier=1)
    if bad=='extra_coef': op['skill_multiplier']=2
    if bad=='nan': op['final_attack']='NaN'
    if bad=='bool_number': op['final_attack']=True
    with pytest.raises(ValueError): configure_grenades(raw,GEO,rank)


def test_integrated_and_explicit_damage_equivalence():
    p,sid,ult,g,n=leap_config(); raw=formula(enable_extra(n),bonus=True); carry(raw); resource(raw); secondary(raw)
    saved=deepcopy(p); slots=[(2,sid,1),(2,ult,3),(3,10510102,3)]
    result=multi_turn(p,sid,ult,slots)
    assert p==saved and result['complete']
    assert result['paths'][0]['actions'][0]['mechty_grenades']['damage_mode']==FORMULA_MODE
    from test_combat_acid_action_matrix_dynamic import condition
    from test_combat_acid_action_matrix_toxic import run, chain
    report=run(p,{i:state(10000,30) for i in (1,2,3)},[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)],slots=slots,ch=chain(active=(),damages=tuple((i,j,0) for i in (1,2,3) for j in (1,2,3) if i!=j)))
    assert report['skill_policy']['mechty_area']['grenade_damage_mode']==FORMULA_MODE
    cfg=configure_grenades(raw,GEO,4)
    raw.pop('formula_by_target'); raw['assume_explicit_final_damage']=True
    raw['damage_by_target']=[dict(target_id=i,**v) for i,v in cfg['damage'].items()]
    b=raw['basic_bonus']; b.pop('assume_additive_100_percent'); b['assume_separate_explicit_final_damage']=True
    b['enhanced_damage_by_target']=[dict(target_id=i,**v) for i,v in cfg['basic_bonus'].items()]
    explicit=multi_turn(p,sid,ult,slots)
    assert explicit['complete'] and len(result['paths'])==len(explicit['paths'])
    for a,b in zip(result['paths'],explicit['paths']):
        for field in ('predicted_damage','effective_hp_loss','overkill','projected_targets','projected_mechty_dream'):
            assert a[field]==b[field]
        for action in a['actions']:
            for event in action.get('mechty_grenades',{}).get('events',[]):
                assert all(h['formula_research']['damage']==h['assumed_damage'] for h in event['hits'])
                assert all('formula_research' not in h for h in event.get('support',{}).get('hits',[]))
