"""Account editor field activation with bounded rank-six ultimate recast."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import ultimate_recast_template, effect_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from test_combat_acid_dummy_recast import configured
from test_combat_acid_dummy_effects import scenario, model
from test_combat_acid_dummy_lifecycle import OPTS


def field_setup(count=2):
    args = configured(6,count=count)
    _,rows,_,e = args
    for enemy in e['acid']['multi_target']['secondary']:
        enemy['hp'] = 100000
    g = ultimate_recast_template(rows,target_count=count)['global_ultimate']
    g.update(attack=100, **{k:True for k in g if k.startswith('assume_')})
    for area in g['tick_areas']:
        area['tick_damage_factors'][0]['factor_permille']=1000
    for hit in g['forced_damage']:
        hit['damage']=10
    e['extra_actions']['global_ultimate']=g
    return args


def test_field_recast_and_receipts():
    args=field_setup(); before=deepcopy(args)
    m=model(scenario(*args))
    assert m['complete'] and args==before
    assert m['global_ultimate_expectations']==dict(casts='2',ticks='4',nominal_tick_basis='144',forced_bursts='4',forced_burst_damage='80',assumed_damage='144',effective_hp_loss='144',overkill='0')
    assert m['ultimate_area_expectations']['recast_executed']=='1'
    assert sum(Fraction(p['probability']) for p in m['paths'])==1
    for p in m['paths']:
        casts=[a for a in p['actions'] if 'global_ultimate' in a]
        assert len(casts)==2
        for a in casts:
            g=a['global_ultimate']
            assert g['complete'] and not g['enemy_action_end'] and not g['duration_step']
            assert g['acid_origin_ids'] and g['toxic_origin_ids']
        ledger=receipt_ledger(p)
        assert sum(v[0] for k,v in ledger.items() if k[-1]=='global_ultimate_tick')>0
        assert sum(v[0] for k,v in ledger.items() if k[-1]=='toxic_forced_burst')>0


@pytest.mark.parametrize('source',['global_ultimate_tick','toxic_forced_burst'])
def test_scope_and_trace(source):
    args=field_setup()
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':source,'turn':1}))
    assert w.plan['total_requested_runs']==0
    for candidate in w.plan['nominal_effect_previews'][0]['candidates']:
        for state in candidate['states']:
            assert sum('global_ultimate' in a for a in state['extra_action_trace']['actions'])==2
    with pytest.raises(ValueError):
        effect_editor_bytes(*args,**OPTS,damage_filter={'source':source},assume_receipt_counter_matches=True)


@pytest.mark.parametrize('mutation',['missing','rank','attack','flag','origin','factor','pair','self','damage','duplicate'])
def test_invalid_field(mutation):
    args=field_setup(); profile=args[-1]['extra_actions']; g=profile['global_ultimate']
    if mutation=='missing': del profile['global_ultimate']
    elif mutation=='rank':
        args5=configured(5); args5[-1]['extra_actions']['global_ultimate']=g; args=args5
    elif mutation=='attack': g['attack']=None
    elif mutation=='flag': g['assume_snapshot_origins']=False
    elif mutation=='origin': g['tick_areas'][1]['target_id']=1
    elif mutation=='factor': g['tick_areas'][0]['tick_damage_factors'][0]['factor_permille']=10001
    elif mutation=='pair': g['forced_damage'][0]['target_id']=3
    elif mutation=='self': g['forced_damage'].pop(0)
    elif mutation=='damage': g['forced_damage'][0]['damage']=-1
    elif mutation=='duplicate': g['forced_damage'][1]=deepcopy(g['forced_damage'][0])
    with pytest.raises(ValueError): scenario(*args)


def test_field_snapshot_excludes_newly_spread_origins_until_recast():
    m=model(scenario(*field_setup(3)))
    assert m['complete'] and m['global_ultimate_expectations']['forced_burst_damage']=='150'
    for p in m['paths']:
        a,b=[a['global_ultimate'] for a in p['actions'] if 'global_ultimate' in a]
        assert a['toxic_origin_ids']==[1,3] and b['toxic_origin_ids']==[1,2,3]
        assert [x['origin'] for x in a['forced_chain']['bursts']]==[1,3]
        receipt_ledger(p)


def test_no_recast_still_activates_once():
    args=field_setup()
    args[-1]['extra_actions']['ultimate_area']['casts'][0]['secondary_targets']=[]
    m=model(scenario(*args))
    assert m['complete'] and m['global_ultimate_expectations']['casts']=='1'
    assert m['ultimate_area_expectations']['recast_executed']=='0'


@pytest.mark.parametrize('tick_death',[True,False])
def test_field_death_chain_distinct_from_forced(tick_death):
    args=field_setup(3); enemy=args[-1]['acid']['multi_target']['secondary'][0]
    enemy['hp']=10; enemy['lifecycle']['initial_toxic_duration']=2
    if tick_death:
        enemy['initial_stacks']=1; enemy['lifecycle']['initial_acid_duration']=2
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        assert p['projected_targets'][2]['hp']==0
        a,b=[a['global_ultimate'] for a in p['actions'] if 'global_ultimate' in a]
        assert 2 in a['toxic_origin_ids'] and 2 not in b['toxic_origin_ids']
        ledger=receipt_ledger(p)
        assert ledger[1,1052,None,'toxic_death_burst']==[200,200,0]
        assert ledger[1,1052,None,'toxic_forced_burst']==([80,80,0] if tick_death else [90,90,0])
        assert ledger[1,1052,None,'global_ultimate_tick']==([156,154,2] if tick_death else [144,144,0])


def test_field_area_explicit_factors():
    args=field_setup(3)
    g=args[-1]['extra_actions']['global_ultimate']
    g['tick_areas'][0].update(tick_target_ids=[1,2,3],tick_damage_factors=[dict(target_id=i,factor_permille=500) for i in (1,2,3)])
    m=model(scenario(*args))
    assert m['complete'] and m['global_ultimate_expectations']['nominal_tick_basis']=='144'
    assert m['global_ultimate_expectations']['assumed_damage']=='192'
    for p in m['paths']:
        assert receipt_ledger(p)[1,1052,None,'global_ultimate_tick']==[192,192,0]
