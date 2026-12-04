"""Ordinary Pro and independent Alva ultimate observations."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from test_combat_makiatto_alva_targets import pro_events
from test_combat_makiatto_variant import run as run_pro
from test_combat_makiatto_pro import attack, callback, run as independent_pro
from test_combat_makiatto_trials import trial, run as repeated
from gfl2tool.services.doll_combat.support_alva import SHIELD_EFFECT_BY_RANK


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('critical',[False,True])
@pytest.mark.parametrize('points',range(7))
def test_ordinary_pro(rank,critical,points):
    es=pro_events(rank,critical=critical)
    es[3]['receipt']['skill_id']-=10
    es[-1].update(points_before=points,points_after=min(6,points+4))
    saved=deepcopy(es)
    result=run_pro(es,rank,pro=False,points=points)
    row=result['observations'][3]
    assert not row['ice_receipt']['key_variant']
    assert row['ice_receipt']['after']['normal_hit']==650
    assert row['ice_receipt']['after']['critical_hit']==975
    assert row['target_receipt']['after']==dict(hp=200,shield=0,stability=7)
    assert result['vitals']['current_points']==min(6,points+4)
    assert result['vitals']['resource']['observations'][0]['source_skill_id']==10340701+(rank>=4)
    assert es==saved and not result['damage_scoring']


@pytest.mark.parametrize('rank',range(7))
def test_ordinary_pro_key_guard(rank):
    e=attack(rank); e['skill_id']-=10
    assert not independent_pro([e],rank,[])['observations'][0]['key_variant']
    with pytest.raises(ValueError): independent_pro([e],rank,[203403])
    with pytest.raises(ValueError): independent_pro([e,callback(10340711,103407111)],rank,[])
    with pytest.raises(ValueError): independent_pro([attack(rank)],rank,[])


@pytest.mark.parametrize('rank',range(7))
def test_ordinary_pro_trials(rank):
    es=pro_events(rank); es[3]['receipt']['skill_id']-=10
    r=trial(1,es); r['state']['vitals']=dict(point_cap=6,initial_points=0,initial_shield=0,shield_effect_observed=False)
    out=repeated([r],rank)
    sample=out['damage_samples'][0]
    assert sample['skill_id']==10340701+(rank>=4) and sample['predictions']['current']['exact_signed_error']=='0'


def ultimate(rank, points=4, raw=3, critical=False):
    return dict(skill_id=10650401 if rank<2 else 10650402,provider_id=1,target_id=91,distance=8,
        points_before=points,points_after=0,spent_points=points,isolated_spend_observed=True,
        raw_potential_operand=raw,panel=dict(attack=1000,crit_rate=20,crit_damage=150),target_defense=1000,
        weakness_count=0,cover_multiplier=1,effects=dict(attack_buff_percent=0,crit_rate_bonus_pp=0,
        crit_damage_bonus_pp=0,damage_bonus_percent=0,fixed_damage=0),
        damage=dict(damage_offered=1000,hp_lost=500,shield_consumed=100,critical_observed=critical),conversions=[])


def run_alva(rank,state):
    return resolve_doll_mechanics(revision='1216453',doll_id=1065,rank=rank,mechanic='alva_ultimate_observations',state=state)['result']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[1,4,6,12])
@pytest.mark.parametrize('critical',[False,True,None])
@pytest.mark.parametrize('offset',[0,1])
def test_ultimate_damage(rank,points,critical,offset):
    s=ultimate(rank,points,points-offset,critical); saved=deepcopy(s)
    o=run_alva(rank,s); rate=300 if rank<2 else 400
    for name,count in [('displayed_spend',points),('raw_operand',points-offset+1)]:
        m=o['models'][name]; val=Fraction(500*rate*count,1000)
        assert m['coefficient_permille']==rate*count and m['nominal_stability_damage']==count
        assert m['damage']['normal_hit']==ceil(val) and m['damage']['critical_hit']==ceil(val*Fraction(3,2))
        assert m['exact_signed_error']==(None if critical is None else str(1000-ceil(val*(Fraction(3,2) if critical else 1))))
    assert o['nominal_other_ice_ally_gain']==(rank>=2) and s==saved and not o['damage_scoring']


@pytest.mark.parametrize('rank',[4,5,6])
@pytest.mark.parametrize('old',[0,1000,1999,2999])
@pytest.mark.parametrize('recipient',[1,2])
def test_ultimate_conversion(rank,old,recipient):
    s=ultimate(rank,raw=None)
    cap=3000 if rank==6 else 2000; old=min(old,cap)
    s['conversions']=[dict(recipient_id=recipient,shield_buff_id=SHIELD_EFFECT_BY_RANK[rank][0],initial_attack=1000,
         before=old,after=min(cap,old+200),isolated_conversion_observed=True)]
    r=run_alva(rank,s); c=r['conversions'][0]['comparison']
    assert set(r['models'])=={'displayed_spend'} and c['formula_id']==106504122
    assert c['candidates']['offered']['exact_match']
    assert Fraction(c['candidates']['applied']['exact_capped_gain'])==min(cap-old,120)


@pytest.mark.parametrize('bad',['rank','distance','spend','nonisolated','remaining','raw','damage','fixed','low_rank','duplicate','recipient','attack','decrease','buff','conversion_isolation'])
def test_ultimate_invalid(bad):
    rank=6; s=ultimate(rank); c=dict(recipient_id=2,shield_buff_id=SHIELD_EFFECT_BY_RANK[rank][0],initial_attack=1000,before=1000,after=1200,isolated_conversion_observed=True)
    s['conversions']=[c]
    if bad=='rank': s['skill_id']=10650401
    elif bad=='distance': s['distance']=9
    elif bad=='spend': s['spent_points']=3
    elif bad=='nonisolated': s['isolated_spend_observed']=False
    elif bad=='remaining': s['points_after']=1
    elif bad=='raw': s['raw_potential_operand']=True
    elif bad=='damage': s['damage']['damage_offered']=1
    elif bad=='fixed': s['effects']['fixed_damage']=1
    elif bad=='low_rank': rank=3
    elif bad=='duplicate': s['conversions'].append(dict(c))
    elif bad=='recipient': c['recipient_id']=91
    elif bad=='attack': s['conversions'].append(dict(c,recipient_id=1,initial_attack=2000))
    elif bad=='decrease': c['after']=999
    elif bad=='buff': c['shield_buff_id']=10650801
    else: c['isolated_conversion_observed']=False
    with pytest.raises(ValueError): run_alva(rank,s)


def test_ultimate_enhanced_conversion():
    s=ultimate(6); s['conversions']=[dict(recipient_id=2,shield_buff_id=10650803,initial_attack=1000,before=1000,after=1540,
        isolated_conversion_observed=True,enhancement_observation=dict(command_buff_ids=[106508024,106509083],activation_observed=True))]
    c=run_alva(6,s)['conversions'][0]['comparison']['enhancement_comparison']
    assert any(v['exact_match'] for v in c['candidates'].values())
