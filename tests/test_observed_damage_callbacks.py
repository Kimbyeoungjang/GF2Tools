from copy import deepcopy
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_observed_summon_callbacks import PAPA, LOTTA, replay, spawn, attack, area, callback, turn
from test_team_search import action, config, hit
from test_batch_search import round_plan

CTX = dict(target_defense=500, weakness_count=1, cover_multiplier='0.7',
           crit_rate_percent=25, crit_damage_percent=160, damage_bonus_percent=20)
PERITYA = dict(unit_id=3, doll_id=1021, rank=0)


def independent(attack_value, pow_value, context):
    a = Fraction(attack_value)
    f = a * Fraction(pow_value,1000) * a / (a+Fraction(context['target_defense']))
    f *= (1+Fraction(context['weakness_count'],10))*Fraction(context['cover_multiplier'])*(1+Fraction(context['damage_bonus_percent'])/100)
    normal = ceil(f)
    crit = ceil(f*Fraction(context['crit_damage_percent'])/100)
    p = min(1,Fraction(context['crit_rate_percent'])/100)
    return normal,crit,normal*(1-p)+crit*p


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('defense',[0,500,3000])
@pytest.mark.parametrize('crit',[0,25,100,125])
def test_callback_expected_model(rank,defense,crit):
    ctx = CTX | dict(target_defense=defense,crit_rate_percent=crit)
    member = dict(unit_id=1,doll_id=1021,rank=rank)
    refs = dict(buff_id=102108036,skill_id=102108031) if rank==6 else {}
    es = [turn(),area(),callback(damage_context=ctx,**refs)]
    out = replay(es,[member,LOTTA])
    row = out['observed_callback_attacks'][0]['modeled_damage']
    assert tuple(Fraction(row[k]) for k in ('normal_hit','critical_hit','expected_damage')) == independent('1000.125',500,ctx)
    assert out['expected_total']==replay(es[:2],[member,LOTTA])['expected_total']
    summary=out['observed_attack_damage_summary']
    assert summary['direct_after_plus_all_observed_modeled']==out['expected_total']['after']+row['expected_damage']
    assert not summary['ranking_included']


@pytest.mark.parametrize('value',['0.00001','1000.125','10000'])
@pytest.mark.parametrize('cover',['0','0.3','1'])
def test_summon_expected(value,cover):
    ctx=CTX|dict(cover_multiplier=cover)
    out=replay([turn(),spawn(),attack(summon_attack=value,damage_context=ctx)])
    row=out['observed_summon_attacks'][0]['modeled_damage']
    assert tuple(Fraction(row[k]) for k in ('normal_hit','critical_hit','expected_damage'))==independent(value,800,ctx)
    assert out['expected_total']==dict(before=0,after=0)


@pytest.mark.parametrize('context',[None,{},CTX|dict(skill_multiplier=99),CTX|dict(fixed_damage=5),CTX|dict(target_defense=-1),CTX|dict(cover_multiplier=2),CTX|dict(weakness_count=True),CTX|dict(crit_rate_percent='NaN')])
def test_invalid_context(context):
    with pytest.raises(ValueError):
        replay([turn(),spawn(),attack(damage_context=context)])
    with pytest.raises(ValueError):
        replay([turn(),area(),callback(damage_context=context)], [dict(unit_id=1,doll_id=1021,rank=0),LOTTA])


def test_partial_summary_and_owner_totals():
    es=[turn(),spawn(),attack(damage_context=CTX),area(4),callback(5,unit_id=3,trigger_hit=4)]
    original=deepcopy(es)
    out=replay(es,[PAPA,LOTTA,PERITYA]); s=out['observed_attack_damage_summary']
    assert (s['observed_count'],s['modeled_count'])==(2,1)
    assert s['missing_damage_context_occurrences']==[5]
    assert s['direct_after_plus_all_observed_modeled'] is None
    assert s['modeled_expected_by_owner']=={1:out['observed_summon_attacks'][0]['modeled_damage']['expected_damage']}
    assert es==original
    es[-1]['damage_context']=CTX
    s=replay(es,[PAPA,LOTTA,PERITYA])['observed_attack_damage_summary']
    assert set(s['modeled_expected_by_owner'])=={1,3}
    assert s['modeled_expected_subtotal']==sum(s['modeled_expected_by_owner'].values())


def test_no_context_does_not_impute_zero():
    assert replay([turn(),spawn(),attack()])['observed_attack_damage_summary']['modeled_expected_subtotal'] is None


def search_args(with_callback):
    a=action('area',unit=1,cost=0,cooldown=0,events=[hit(1,target=99)])
    b=action('other',unit=2,cost=0,cooldown=0,events=[hit(2,target=99)])
    if with_callback:
        a['events'].append(dict(event='peritya_callback_observed',unit_id=2,trigger_hit_index=0,target_id=99,
                                buff_id=102108014,skill_id=102108011,effective_attack=1000,damage_context=CTX))
    return config([a,b])


@pytest.mark.parametrize('multi',[False,True])
def test_search_callback_binding_and_ranking_isolation(multi):
    def run(with_callback):
        args=search_args(with_callback)
        if multi:
            actions=args.pop('actions'); args.pop('action_count')
            args['rounds']=[round_plan(actions,2)]
            return search_team_rounds(**args)
        return search_team_orders(**args)
    out=run(True); old=run(False)
    assert out['ranked_orders']==old['ranked_orders']==2
    leaves=[r for r in out['branches'] if (len(r['path'])==2)]
    assert len(leaves)==2
    for row in leaves:
        s=row['snapshot']['observed_attack_damage_summary']
        assert s['observed_count']==s['modeled_count']==1
        assert s['modeled_expected_subtotal']==independent(1000,500,CTX)[2]
    assert [r['modeled_delta'] for r in out['branches']]==[r['modeled_delta'] for r in old['branches']]


from gfl2tool.services.doll_combat.summon_source_catalog import SUMMON_PROPERTY_OPERANDS, SUMMON_LINKS, SUMMON_RECORDS
from gfl2tool.services.doll_combat.summon_sources import node_summon_references


@pytest.mark.parametrize('key',sorted(SUMMON_LINKS))
def test_property_operands_are_reference_only(key):
    kind,sid,j=key
    model=SUMMON_LINKS[key]
    base,pairs=SUMMON_PROPERTY_OPERANDS[model]
    row=next(r for r in node_summon_references(kind,sid) if r['command_index']==j)
    assert row['field5_raw_reference']==base
    assert row['field19_20_property_operands']==(None if pairs is None else [dict(property=k,raw_value=v) for k,v in pairs])
    assert not row['inheritance_rule_confirmed']
    assert model in SUMMON_RECORDS


def test_papasha_has_no_explicit_pow_property_operand():
    for model in range(10401,10407):
        base,pairs=SUMMON_PROPERTY_OPERANDS[model]
        assert base==10401
        assert dict(pairs)==dict(max_hp=800,start_potential=0,max_potential=0,weight=0)
    assert dict(SUMMON_PROPERTY_OPERANDS[10601][1])['pow']==500
    assert SUMMON_PROPERTY_OPERANDS[10691][1] is None
