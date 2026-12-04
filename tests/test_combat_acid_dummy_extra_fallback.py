"""First-living target policy for explicitly granted normal-cost slots."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_editor_bytes, effect_template
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from test_combat_acid_dummy_extra import with_grant
from test_combat_acid_dummy_multi import multi
from test_combat_acid_dummy_fallback import configured
from test_combat_acid_dummy_fallback_support import setup as supported
from test_combat_acid_dummy_effects import scenario, model
from test_combat_acid_dummy_lifecycle import OPTS


def setup(*, hp=1, count=2, primary=False, leap=False, support=False):
    base = supported(hp=hp,leap=leap) if support else (configured(hp=hp,count=count) if primary else multi(hp=hp,count=count))
    args = with_grant(base,target=1)
    profile=args[-1]['extra_actions']
    profile['assume_first_alive_fallback']=True
    g=profile['grants'][0]
    g['fallback']=[dict(target_id=count,operands=deepcopy(g['operands']),support=deepcopy(g['support']))]
    return args


def extra(path):
    return next(a for a in path['actions'] if a['action_kind']=='extra')


@pytest.mark.parametrize('primary',[False,True])
@pytest.mark.parametrize('hp',[1,100000])
def test_original_or_first_alive(primary,hp):
    args=setup(primary=primary,hp=hp)
    before=deepcopy(args)
    m=model(scenario(*args))
    assert m['complete']
    assert sum(Fraction(p['probability']) for p in m['paths'])==1
    for p in m['paths']:
        a=extra(p)
        assert a['hits'][0]['target_id']==(2 if hp==1 else 1)
        assert a['hits'][0]['case_id']==(91 if hp==1 else 21)
        assert a['hits'][0]['hit_source']=='hypothetical_extra_action'
        assert a['consumed_extra_slot_case_id']==21
        assert a['skill_selection']['declared_target_ids']==[1,2]
        receipt_ledger(p)
    assert args==before


def test_skip_dead_candidate():
    args=setup(count=3)
    g=args[-1]['extra_actions']['grants'][0]
    g['fallback'].insert(0,dict(deepcopy(g['fallback'][0]),target_id=2))
    m=model(scenario(*args))
    assert m['complete']
    assert all(extra(p)['hits'][0]['target_id']==3 for p in m['paths'])


def test_live_priority_not_damage():
    args=setup(count=3)
    args[-1]['acid']['multi_target']['secondary'][0]['hp']=100000
    g=args[-1]['extra_actions']['grants'][0]
    g['fallback'].insert(0,dict(deepcopy(g['fallback'][0]),target_id=2))
    for op in g['fallback'][0]['operands']:
        op['final_attack']='1'
    m=model(scenario(*args))
    assert m['complete'] and all(extra(p)['hits'][0]['target_id']==2 for p in m['paths'])


def test_leap_and_support_receipt():
    args=setup(support=True,leap=True)
    e=args[-1]
    for rule in e['support']['rules']:
        rule['enabled']=False
    p=e['acid']['multi_target']['fallback']['choices'][0]
    normal=deepcopy(p['support']['normal'])
    p['support']=dict(enabled=False)
    g=e['extra_actions']['grants'][0]
    g['fallback'][0]['support']=dict(enabled=True,moved_before=True,normal=normal,leap=deepcopy(normal))
    m=model(scenario(*args))
    assert m['complete']
    for path in m['paths']:
        a=extra(path)
        assert [(h['case_id'],h['target_id']) for h in a['hits']]==[(91,2),(241,2)]
        assert a['peritya_support']['used_after']==3
        receipt_ledger(path)


def test_preview_preserves_selected_extra_slot():
    args=setup(primary=True)
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'hypothetical_extra_action'}))
    assert w.plan['total_requested_runs']==0
    for c in w.plan['nominal_effect_previews'][0]['candidates']:
        assert sum(Fraction(s['probability']) for s in c['states'])==1
        for s in c['states']:
            a=next(a for a in s['extra_action_trace']['actions'] if a['kind']=='extra')
            assert (a['consumed'],a['direct_case_id'],a['fallback_used'],a['declared_target_ids'])==(21,91,True,[1,2])
    with pytest.raises(ValueError):
        effect_editor_bytes(*args,**OPTS,damage_filter={'source':'hypothetical_extra_action'},assume_receipt_counter_matches=True)


@pytest.mark.parametrize('mutation',['unconfirmed','original','duplicate','invalid_target','bad_operands','missing_support','empty','unaffordable'])
def test_invalid(mutation):
    args=setup()
    profile=args[-1]['extra_actions']; g=profile['grants'][0]; alt=g['fallback'][0]
    if mutation=='unconfirmed': profile['assume_first_alive_fallback']=False
    elif mutation=='original': alt['target_id']=1
    elif mutation=='duplicate': g['fallback'].append(deepcopy(alt))
    elif mutation=='invalid_target': alt['target_id']=3
    elif mutation=='bad_operands': alt['operands'].pop()
    elif mutation=='missing_support': del alt['support']
    elif mutation=='empty': g['fallback']=[]
    elif mutation=='unaffordable':
        skill=next(s for u in args[-1]['units'] if u['doll_id']==1052 for s in u['skills'] if s['skill_id']==10520401)
        skill['cost']=4
        assert not model(scenario(*args))['complete']
        return
    with pytest.raises(ValueError): scenario(*args)


def test_critical_source_death_changes_extra_target_probability():
    args=setup(hp=100000)
    r,rows,turns,e=args
    rows[0]['crit_rate_percent']='25'
    e['sequence_token']=effect_template(r,rows,turns,support=False,acid=True,lifecycle=True,target_count=2)['sequence_token']
    baseline=model(scenario(*args))
    damages=sorted({h['predicted_damage'] for p in baseline['paths'] for a in p['actions'] for h in a['hits'] if h['case_id']==1})
    assert len(damages)==2
    for row in rows:
        row['hp']=str(damages[-1])
    e['sequence_token']=effect_template(r,rows,turns,support=False,acid=True,lifecycle=True,target_count=2)['sequence_token']
    m=model(scenario(*args))
    assert m['complete']
    masses={}
    for p in m['paths']:
        tid=extra(p)['hits'][0]['target_id']
        masses[tid]=masses.get(tid,Fraction(0))+Fraction(p['probability'])
        receipt_ledger(p)
    assert masses=={1:Fraction(3,4),2:Fraction(1,4)}


def test_normal_support_uses_alternative_case():
    args=setup(support=True)
    e=args[-1]
    for rule in e['support']['rules']:
        rule['enabled']=False
    p=e['acid']['multi_target']['fallback']['choices'][0]
    normal=deepcopy(p['support']['normal'])
    p['support']=dict(enabled=False)
    e['extra_actions']['grants'][0]['fallback'][0]['support']=dict(enabled=True,moved_before=True,normal=normal)
    m=model(scenario(*args))
    assert m['complete']
    for path in m['paths']:
        assert [(h['case_id'],h['target_id']) for h in extra(path)['hits']]==[(91,2),(141,2)]
        receipt_ledger(path)


def test_dead_declared_targets_block_when_other_enemy_lives():
    args=setup(count=3)
    args[-1]['extra_actions']['grants'][0]['fallback'][0]['target_id']=2
    m=model(scenario(*args))
    assert not m['complete']
    assert Fraction(m['blocked_probability'])==1
