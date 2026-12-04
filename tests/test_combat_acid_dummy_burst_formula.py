"""Editor integration for conditional death-burst formula, not game observations."""
from copy import deepcopy
from fractions import Fraction as F
import pytest
from gfl2tool.services.doll_combat.acid_dummy_multi_editor import burst_formula_template
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from test_combat_acid_dummy_multi import multi
from test_combat_acid_dummy_effects import scenario, model
from test_combat_acid_dummy_lifecycle import OPTS
from test_combat_acid_dummy_lifecycle_defense import setup_rank, run


def configured(dynamic=False, rate=25, rank=2, nominal=False):
    args = setup_rank(multi(),rank)
    acid = args[-1]['acid']
    if not nominal:
        acid.pop('defense_research')
    p = acid['multi_target']
    p['damage'] = []
    f = burst_formula_template(2,dynamic=dynamic)
    for k in f:
        if k.startswith('assume_'):
            f[k] = True
    for r in f['rows']:
        for field in ('unbroken','broken'):
            r[field].update(final_attack=100,target_defense=100,damage_bonus_percent=0,
                            weakness_count=0,cover_multiplier=1,crit_damage_percent=150,crit_rate_percent=rate)
    if dynamic:
        f['dynamic_target'].update(defense_mode='per_stack_percent',assume_base_defense_excludes_strong_acid=True,assume_boundary_snapshot=True)
        p['secondary'][0]['initial_stacks']=10
        p['secondary'][0]['lifecycle']['initial_acid_duration']=2
    p['formula'] = f
    return args


def burst_masses(m, turn=1):
    masses = {}
    for path in m['paths']:
        d=receipt_ledger(path).get((turn,1052,None,'toxic_death_burst'),[0])[0]
        masses[d]=masses.get(d,F(0))+F(path['probability'])
    return masses


@pytest.mark.parametrize('rate,expected',[(0,{30:F(1)}),(25,{30:F(3,4),45:F(1,4)}),(100,{45:F(1)})])
def test_static_critical_distribution(rate,expected):
    args=configured(rate=rate)
    before=deepcopy(args)
    m=model(scenario(*args))
    assert m['complete'] and burst_masses(m)==expected
    assert args==before


def test_dynamic_snapshot_and_independent_nominal_modes():
    args=configured(dynamic=True,nominal=True)
    for mode in ('none','single_percent','per_stack_percent'):
        m=run(args,mode)
        assert m['complete'] and burst_masses(m)=={32:F(3,4),48:F(1,4)}
        for path in m['paths']:
            h=path['death_chains'][0]['bursts'][0]['hits'][0]['formula_receipt']
            assert h['strong_acid_defense']['stacks']==10
            assert h['strong_acid_defense']['effective_defense']=='90'
            assert h['death_formula_snapshot']=='allied_action_start'
            assert h['critical_probability']=='1/4'


def test_plan_records_formula_receipts():
    args=configured(dynamic=True)
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'toxic_death_burst'}))
    assert len(w.plan['candidates'])==18 and not w.plan['total_requested_runs']
    for c in w.plan['nominal_effect_previews'][0]['candidates']:
        assert sum(F(s['probability']) for s in c['states'])==1
        for s in c['states']:
            h=s['conditional_death_formula_hits'][0]
            assert h['origin']==1 and h['target_id']==2 and h['damage'] in (32,48)
            assert h['formula']['actual_formula_confirmed'] is False


def test_fixed_critical_and_rank5_coefficient():
    args=configured(rank=5)
    f=args[-1]['acid']['multi_target']['formula']
    f.pop('assume_independent_death_hits')
    for r in f['rows']:
        for k in ('unbroken','broken'):
            r[k].pop('crit_rate_percent')
            r[k]['critical']=True
    m=model(scenario(*args))
    assert m['complete'] and burst_masses(m)=={60:F(1)}


@pytest.mark.parametrize('mutation',['mixed','unconfirmed','bad_rate','bad_snapshot','missing_target','rank','false_independence'])
def test_invalid_formula(mutation):
    args=configured(dynamic=True)
    p=args[-1]['acid']['multi_target']; f=p['formula']
    if mutation=='mixed': p['damage']=[dict(origin=1,target_id=2,damage=1)]
    elif mutation=='unconfirmed': f['assume_community_formula']=False
    elif mutation=='bad_rate': f['rows'][0]['broken']['crit_rate_percent']=101
    elif mutation=='bad_snapshot': f['dynamic_target']['assume_direct_occurrence_snapshot']=True
    elif mutation=='missing_target': f['rows'].pop()
    elif mutation=='rank': args=configured(dynamic=True,rank=1)
    else: f['assume_independent_death_hits']=False
    with pytest.raises(ValueError):scenario(*args)


def test_legacy_shape_without_formula():
    args=multi()
    args[-1]['acid']['multi_target'].pop('formula')
    assert burst_masses(model(scenario(*args)))=={100:F(1)}


def test_tick_death_probability_and_snapshot():
    args=configured(dynamic=True)
    for row in args[1]:
        row['hp']='2500'
    args[-1]['acid']['multi_target']['action_target_ids']=[1,1,2]
    # New initial state requires a new sequence token, as in the real editor.
    from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_template
    args[-1]['sequence_token']=effect_template(args[0],args[1],args[2],support=False,acid=True,lifecycle=True,target_count=2)['sequence_token']
    m=model(scenario(*args))
    assert m['complete']
    masses=burst_masses(m,2)
    assert masses[0]==F(7,16)
    assert sum(w for d,w in masses.items() if d>0)==F(9,16)
    assert sum(masses.values())==1
    for p in m['paths']:
        for report in p['death_chains']:
            for b in report['bursts']:
                for hit in b['hits']:
                    r=hit['formula_receipt']
                    if report['turn']==2:
                        assert r['death_formula_snapshot']=='enemy_tick_boundary'


def test_three_target_chain_probabilities():
    args=multi(count=3)
    p=args[-1]['acid']['multi_target']
    p['secondary'][0]['hp']=40
    f=deepcopy(configured()[-1]['acid']['multi_target']['formula'])
    f['rows'].append(dict(deepcopy(f['rows'][-1]),target_id=3))
    # Rank of legacy multi fixture is read from the source, with the same 600‰ burst.
    p.update(damage=[],formula=f)
    m=model(scenario(*args))
    assert m['complete']
    # The first burst hits both remaining targets. A crit on target 2 kills it,
    # producing an additional independent hit on target 3.
    chain_mass=F(0)
    for path in m['paths']:
        receipt_ledger(path)
        if len(path['death_chains'][0]['bursts'])==2:
            chain_mass+=F(path['probability'])
            assert path['projected_targets'][2]['hp']==0
    assert chain_mass==F(1,4)
    assert sum(burst_masses(m).values())==1


def test_no_burst_keeps_zero_probability_mass():
    args=configured(dynamic=True)
    args[-1]['acid']['multi_target']['distances'][0]['distance']=9
    m=model(scenario(*args))
    assert m['complete'] and burst_masses(m)=={0:F(1)}


def test_single_percent_mode():
    args=configured(dynamic=True)
    args[-1]['acid']['multi_target']['formula']['dynamic_target']['defense_mode']='single_percent'
    m=model(scenario(*args))
    assert m['complete'] and burst_masses(m)=={31:F(3,4),46:F(1,4)}
