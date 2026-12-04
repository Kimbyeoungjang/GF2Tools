from copy import deepcopy
from fractions import Fraction as F
import pytest

from gfl2tool.services.panel_calculation import AccountPanel
from gfl2tool.services.doll_combat.team_search import search_team_orders, _prepare_templates
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_calculated_panel import complete
from test_observed_summon_callbacks import PAPA, LOTTA, spawn, attack, remove
from test_observed_damage_callbacks import CTX, independent
from test_team_search import action, config
from test_team_resources import init
from test_team_survival import start
from test_batch_search import round_plan


@pytest.mark.parametrize('core',[F(1,10), F(1,2), F(1999,1000), F(5)])
@pytest.mark.parametrize('rate',['0','12.2','50'])
@pytest.mark.parametrize('mode',['detail','overview'])
def test_core_candidates(core, rate, mode):
    from math import floor,ceil
    session=complete(base=200,core=core,rate=rate,emblem=3)
    saved=deepcopy(session)
    p=AccountPanel(session)
    result=p.core_rounding_sensitivity(1,'attack',display_mode=mode)
    expected=[(200-core+v)*(1+F(rate)/100)+3 for v in (floor(core),core,ceil(core))]
    assert [r['exact'] for r in result['candidates']]==expected
    assert result['exact_min']==min(expected) and result['exact_max']==max(expected)
    assert not result['confirmed'] and session==saved
    assert p.calculated_metric(1,'attack')['status']=='core_rounding_unverified' if core.denominator!=1 else True
    for c in result['candidates']:
        for display in c['display_candidates']:
            obs=p.core_rounding_sensitivity(1,'attack',display_mode=mode,observed=str(float(display)))
            assert next(r for r in obs['candidates'] if r['rule']==c['rule'])['matches_observed']


def test_core_guard_and_display_tie():
    s=complete(base=1,core=F(1,2),rate='0.5',emblem=1)
    r=AccountPanel(s).core_rounding_sensitivity(1,'attack',observed='2.00')
    assert r['candidates'][1]['display_candidates']==[F(2),F('2.01')]
    s['sidecar_status']['equipment_state']='invalid'
    assert AccountPanel(s).core_rounding_sensitivity(1,'attack')['candidates']==[]


def local(e):
    return {k:v for k,v in e.items() if k not in ('occurrence','unit_id')}


def arguments(events):
    a=action('summon',unit=1,cost=0,cooldown=0,events=events)
    a['candidate']['skill_id']=10400101
    args=config([a],1,1)
    args.update(members=[PAPA],events=[init(1,1,[(10400101,0)],points=3),start(2)])
    return args


@pytest.mark.parametrize('multi',[False,True])
def test_summon_template(multi):
    args=arguments([local(spawn()),local(attack(damage_context=CTX)),local(remove())])
    original=deepcopy(args)
    if multi:
        plan=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(plan,1)]
        out=search_team_rounds(**args)
    else:
        out=search_team_orders(**args)
        assert args==original
    assert out['ranked_orders']==1
    row=out['branches'][-1]
    assert row['snapshot']['observed_attack_damage_summary']['modeled_expected_subtotal']==independent('1000.125',800,CTX)[2]
    assert row['modeled_delta']['after']==0


@pytest.mark.parametrize('events',[[local(spawn()),local(spawn())],[local(spawn()),local(remove()),local(attack())],[local(spawn())|dict(unit_id=2)]])
def test_bad_summon_template(events):
    with pytest.raises(ValueError):
        _prepare_templates(arguments(events)['actions'])


def test_summon_survives_round_boundary():
    args=arguments([local(spawn()),local(attack(damage_context=CTX))])
    a=args.pop('actions')[0]
    args.pop('action_count')
    b=deepcopy(a)
    b['id']='next'
    b['events']=[local(attack(damage_context=CTX)),local(remove())]
    args['rounds']=[round_plan([a]),round_plan([b])]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==1
    s=out['branches'][-1]['snapshot']['observed_attack_damage_summary']
    assert s['observed_count']==2 and s['modeled_expected_subtotal']==2*independent('1000.125',800,CTX)[2]


def test_repeated_spawn_across_rounds_is_not_a_valid_path():
    args=arguments([local(spawn())])
    a=args.pop('actions')[0]
    args.pop('action_count')
    args['rounds']=[round_plan([a]),round_plan([a])]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==0


from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.skill_sources import skill_resource_evidence
from gfl2tool.services.doll_combat.skill_source_catalog import RAW_SKILL_FIELDS


@pytest.mark.parametrize('did,rank',sorted(_rank_catalog()[0]))
def test_resource_fields_stay_rank_bound(did,rank):
    r=skill_resource_evidence('1216453',did,rank)
    assert [s['skill_id'] for s in r['skills']]==[x['skill_id'] for x in _rank_catalog()[0][did,rank]]
    for row in r['skills']:
        assert (row['field31'],row['field34'])==RAW_SKILL_FIELDS[row['skill_id']][3:]
        assert not row['fixed_cost_from_field34_allowed'] and not row['cooldown_from_field31_allowed']
    assert not r['runtime_cost_or_cooldown_confirmed']


def test_spend_all_field34_not_exact_cost():
    r=skill_resource_evidence('1216453',1065,0)
    row=next(x for x in r['skills'] if x['skill_id']==10650401)
    assert row['spend_all_damage_rule'] and row['field34']==1
    assert not row['fixed_cost_from_field34_allowed']
