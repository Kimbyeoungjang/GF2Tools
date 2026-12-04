"""Explicit leap area operands in the account editor."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_editor_bytes, effect_template
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from test_combat_acid_dummy_effects import scenario, model
from test_combat_acid_dummy_fallback_support import setup as fallback
from test_combat_acid_dummy_lifecycle import OPTS


def configured(used=2):
    args=fallback(hp=100000,leap=True)
    e=args[-1]
    e['support']['initial_used']=used
    del e['acid']['multi_target']['fallback']
    for rule in e['support']['rules']:
        rule['enabled']=rule['source_case_id']==1
    op=deepcopy(e['support']['rules'][0]['leap'])
    for row in args[1]:
        row['crit_rate_percent']='0'
    e['sequence_token']=effect_template(*args[:3],support=True,acid=True,lifecycle=True,target_count=2)['sequence_token']
    for hit in e['support']['rules'][0]['normal']+e['support']['rules'][0]['leap']:
        hit['crit_rate_percent']='0'
    for hit in op:
        hit['crit_rate_percent']='25'
    e['support']['declared_leap_area']=dict(assume_declared_targets=True,rules=[dict(source_case_id=1,targets=[dict(target_id=2,operands=op)])])
    return args


def test_independent_secondary_and_once_count():
    args=configured(); before=deepcopy(args)
    m=model(scenario(*args))
    assert m['complete'] and args==before
    masses={}
    for p in m['paths']:
        a=p['actions'][0]
        assert [h['target_id'] for h in a['hits']]==[1,1,2]
        assert a['peritya_support']['used_after']==3
        assert len(a['peritya_support']['hit_case_ids'])==2
        c=a['hits'][-1]['assumed_critical']
        masses[c]=masses.get(c,Fraction(0))+Fraction(p['probability'])
        receipt_ledger(p)
    assert masses=={False:Fraction(3,4),True:Fraction(1,4)}


@pytest.mark.parametrize('used',[0,1,6])
def test_normal_and_cap_do_not_expand(used):
    m=model(scenario(*configured(used)))
    assert m['complete']
    for p in m['paths']:
        a=p['actions'][0]
        assert len(a['hits'])==(1 if used==6 else 2)
        assert all(h['target_id']==1 for h in a['hits'])


def test_preview_records_hits_without_statistical_confirmation():
    args=configured()
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'hypothetical_peritya_support','skill_id':102109081}))
    assert w.plan['total_requested_runs']==0
    for c in w.plan['nominal_effect_previews'][0]['candidates']:
        assert sum(Fraction(s['probability']) for s in c['states'])==1
        assert all(len(s['leap_area_trace'][0]['hits'])==2 for s in c['states'])
    with pytest.raises(ValueError):
        effect_editor_bytes(*args,**OPTS,damage_filter={'source':'hypothetical_peritya_support'},assume_receipt_counter_matches=True)


@pytest.mark.parametrize('mutation',['unconfirmed','missing','duplicate_rule','center','duplicate_target','unknown_target','missing_operands','empty','disabled_source','false_boolean'])
def test_invalid_area(mutation):
    args=configured(); profile=args[-1]['support']['declared_leap_area']; rule=profile['rules'][0]
    if mutation=='unconfirmed': profile['assume_declared_targets']=False
    elif mutation=='missing': profile['rules']=[]
    elif mutation=='duplicate_rule': profile['rules'].append(deepcopy(rule))
    elif mutation=='center': rule['targets'][0]['target_id']=1
    elif mutation=='duplicate_target': rule['targets'].append(deepcopy(rule['targets'][0]))
    elif mutation=='unknown_target': rule['targets'][0]['target_id']=3
    elif mutation=='missing_operands': rule['targets'][0]['operands']=[]
    elif mutation=='empty': rule['targets']=[]
    elif mutation=='disabled_source': rule['source_case_id']=2
    elif mutation=='false_boolean': profile['assume_declared_targets']=1
    with pytest.raises(ValueError): scenario(*args)


def test_dead_secondary_skipped_on_retarget():
    args=fallback(hp=1,leap=True,original=False)
    e=args[-1]; alt=e['acid']['multi_target']['fallback']['choices'][0]
    e['support']['declared_leap_area']=dict(assume_declared_targets=True,rules=[dict(source_case_id=31,targets=[dict(target_id=1,operands=deepcopy(alt['support']['leap']))])])
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        a=p['actions'][1]
        assert [(h['case_id'],h['target_id']) for h in a['hits']]==[(31,2),(71,2)]
        assert a['peritya_support']['used_after']==3
        receipt_ledger(p)


def test_extra_slot_area_and_joint_trace():
    from test_combat_acid_dummy_extra import with_grant
    args=configured(); e=args[-1]
    args=with_grant(args,target=1,support=True)
    e['support']['rules'][0]['enabled']=False
    g=e['extra_actions']['grants'][0]
    for op in g['support']['normal']+g['support']['leap']:
        op['crit_rate_percent']='0'
    e['support']['declared_leap_area']['rules'][0]['source_case_id']=21
    m=model(scenario(*args))
    assert m['complete']
    for p in m['paths']:
        a=next(a for a in p['actions'] if a['action_kind']=='extra')
        assert [h['target_id'] for h in a['hits']]==[1,1,2]
        assert a['peritya_support']['used_after']==3
        receipt_ledger(p)
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS))
    for c in w.plan['nominal_effect_previews'][0]['candidates']:
        assert all(s['extra_action_trace'] and s['leap_area_trace'] for s in c['states'])
