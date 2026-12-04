from copy import deepcopy
from decimal import Decimal
import pytest

from gfl2tool.services.combat_phenomenon_support import phenomenon_support_rules, resolve_phenomenon_support, replay_phenomenon_events
from gfl2tool.services.combat_phenomenon_effects import known_phenomenon_skills, supported_phenomenon_hit_rules, resolve_phenomenon_hit
from gfl2tool.services.combat_phenomenon_capture import project_phenomenon_stages
from gfl2tool.services.combat_plan_review import compare_plan_review, scenario_template
from gfl2tool.services.combat_plan_candidates import compare_plan_candidates, SCHEMA
from test_combat_plan_review import make_review

REV='1216453'


def receipt(sid, providers, stacks=1, target='D', **state):
    return dict(recipient=target,skill_id=sid,providers=providers,stacks=stacks,state=state)


def support(members, receipts=(), states=None):
    return resolve_phenomenon_support(revision=REV,members=members,own_states=states or {k:{} for k in members},receipts=list(receipts))


def event(sid,turn=1,actor='A',target='enemy',**extra):
    return dict(event='lethal_heal' if sid==40010150 else 'critical_stability',turn=turn,actor=actor,skill_id=sid,target=target,**extra)


def replay(members,events):
    return replay_phenomenon_events(revision=REV,members=members,events=events)['events']


def test_all_phenomena_partition():
    a,b=set(supported_phenomenon_hit_rules()),set(phenomenon_support_rules())
    assert len(a)==31 and len(b)==31 and not a&b and a|b==known_phenomenon_skills()


@pytest.mark.parametrize('n,amount',[(1,4),(2,7),(3,9)])
def test_diminishing_aura(n,amount):
    members={k:[40000080] for k in 'ABC'} | {'D':[]}
    result=support(members,[receipt(40000080,list('ABC'[:n]),n)])
    assert result['members']['D']['received'][0]['percent']==amount
    assert result['potential_providers'][40000080]==list('ABC')


def test_missing_receipt_explicitly_not_inferred():
    out=support({'A':[40000080],'D':[]})
    assert out['members']['D']['received']==[] and out['potential_providers']=={40000080:['A']}


@pytest.mark.parametrize('bad',[receipt(40000080,['A','A'],2),receipt(40000080,['A'],2),receipt(40000080,['X']),receipt(40000080,['A'],True),receipt(40000080,['A'],4),receipt(40000080,['A'],1,unknown=True)])
def test_bad_receipts_rejected(bad):
    with pytest.raises(ValueError):support({'A':[40000080],'D':[]},[bad])


def test_nonstacking_source_selection_and_element_stacks():
    members={'A':[40010170],'B':[40010170],'D':[]}
    assert support(members,[receipt(40010170,['B'],3)])['members']['D']['received'][0]['percent']==3
    with pytest.raises(ValueError):support(members,[receipt(40010170,['A','B'],2)])


def test_other_ally_stability_aura_needs_explicit_provider_condition():
    members={'A':[40000140],'B':[40000140],'D':[]}
    row=support(members,[receipt(40000140,['A','B'],2,provider_condition_confirmed=True)])['members']['D']['received'][0]
    assert row['percent']==-4
    for bad in (receipt(40000140,['A'],target='A',provider_condition_confirmed=True),receipt(40000140,['A'],provider_condition_confirmed=False)):
        with pytest.raises(ValueError):support(members,[bad])


def test_top_two_selection_limit():
    members={'A':[40000110],'B':[],'C':[],'D':[]}
    rs=[receipt(40000110,['A'],target=k) for k in 'BCD']
    assert len(support(members,rs[:2])['members']['C']['received'])==1
    with pytest.raises(ValueError):support(members,rs)


def test_own_channels_not_automatically_combined():
    members={'A':[40000090,40010010,40000120,40020010]}
    out=support(members,states={'A':{'cover_protected':True}})['members']['A']['own']
    assert [(r['channel'],r['percent'],r['active']) for r in out]==[('heal_bonus_percent',12,True),('own_summon_damage_bonus_percent',8,True),('received_damage_bonus_percent',-5,False),('attack_bonus_percent',8,True)]


@pytest.mark.parametrize('sid,amount,limit',[(40000070,3,2),(40000160,6,1)])
def test_critical_stability_limit(sid,amount,limit):
    events=[event(sid) for _ in range(3)]+[event(sid,2)]
    assert [r['nominal_amount'] for r in replay({'A':[sid]},events)]==[amount]*limit+[0]*(3-limit)+[amount]


def test_shared_critical_variant_conflict():
    with pytest.raises(ValueError,match='공유 버프'):replay({'A':[40000070,40000160]},[event(40000070)])


def test_lethal_heal_shared_target_and_provider_limits():
    members={'A':[40010150],'B':[40010150],'C':[],'D':[]}
    events=[event(40010150,target='C',target_max_hp=1234),event(40010150,target='C',actor='B',target_max_hp=1234),event(40010150,target='D',target_max_hp=1234),event(40010150,target='C',turn=2,target_max_hp=1234)]
    snapshot=deepcopy(events)
    assert [r['nominal_amount'] for r in replay(members,events)]==[Decimal('98.72'),0,0,Decimal('98.72')]
    assert events==snapshot


def test_critical_channel_separate():
    out=resolve_phenomenon_hit(revision=REV,stacking_model='assume_additive',active_skill_ids=[40010110,40010120,40010350],state={'consecutive_same_target':True,'not_moved_this_turn':True})
    assert out['damage_bonus_percent']==10 and out['crit_damage_bonus_pp']==5


def with_phen():
    data=make_review()
    for p,member in data['members'].items():
        member['phenomenon_ids']={'before':[],'after':[40010350] if p=='1' else []}
    for scenario in data['scenarios']:
        for p,hits in scenario['members'].items():
            for hit in hits:
                hit.update(before_phenomenon_state={},after_phenomenon_state={'not_moved_this_turn':True} if p=='1' else {})
    return data


def test_review_and_candidate_phenomenon_integration():
    data=with_phen()
    assert scenario_template(data['members'])['scenarios'][0]['members']['1'][0]['after_phenomenon_state']=={'not_moved_this_turn':None}
    before=deepcopy(data)
    result=compare_plan_review(**data)
    assert result['phenomenon_comparison_included'] and result['regression_count']==0
    assert data==before
    alternative=deepcopy(data)
    for scenario in alternative['scenarios']:
        scenario['members']['1'][0]['after_phenomenon_state']['not_moved_this_turn']=False
    out=compare_plan_candidates(schema=SCHEMA,candidates=[dict(name='A',review=data),dict(name='B',review=alternative)])
    assert out['unique_research_choice']=='A'


def test_review_rejects_changed_auxiliary_or_conflicting_state():
    data=with_phen();data['members']['1']['phenomenon_ids']['after']=[40020010]
    with pytest.raises(ValueError):compare_plan_review(**data)
    data=with_phen();data['members']['1']['phenomenon_ids']['after']=[40010300]
    for scenario in data['scenarios']:
        scenario['members']['1'][0]['after_phenomenon_state']={'hp_permille':250}
    with pytest.raises(ValueError,match='상태 불일치'):compare_plan_review(**data)


def test_stage_projection_explicit_gate_and_factor():
    zeros=dict.fromkeys(('bulwark','vanguard','support','sentinel'),0)
    full=dict.fromkeys(zeros,99)
    assert project_phenomenon_stages(revision=REV,core_model_id=1,core_level=60,factor_levels=zeros)['projected_active_skill_ids']==[]
    assert len(project_phenomenon_stages(revision=REV,core_model_id=1,core_level=10,factor_levels=full)['projected_active_skill_ids'])==2
    assert len(project_phenomenon_stages(revision=REV,core_model_id=1,core_level=60,factor_levels=full)['projected_active_skill_ids'])==6


def test_cli_support_and_events(tmp_path,capsys):
    import json
    from gfl2tool.cli import main
    p=tmp_path/'input.json'
    p.write_text(json.dumps(dict(revision=REV,members={'A':[40000080],'D':[]},own_states={'A':{},'D':{}},receipts=[receipt(40000080,['A'])])))
    main(['combat-phenomenon-support',str(p)])
    assert json.loads(capsys.readouterr().out)['members']['D']['received'][0]['percent']=='4'
    p.write_text(json.dumps(dict(revision=REV,members={'A':[40000070]},events=[event(40000070)])))
    main(['combat-phenomenon-events',str(p)])
    assert json.loads(capsys.readouterr().out)['events'][0]['nominal_amount']=='3'
