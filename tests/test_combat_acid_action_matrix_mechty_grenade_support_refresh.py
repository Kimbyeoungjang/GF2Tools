"""Existing support reads branch-local acid counts without a second commit."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_acid_action_matrix_mechty_grenade_direct_acid import configure_prefix
from test_combat_acid_action_matrix_mechty_grenade_intra_acid import opt, support_formula, formula, enable_extra, leap_config, enable, GEO
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades


FLAG = 'assume_recompute_existing_support_after_direct_grants'


def setup(initial=1, mode='per_stack_percent'):
    p,sid,ult,g,n = leap_config()
    raw = configure_prefix(opt(support_formula(formula(enable_extra(n)),acid=True)))
    raw['intra_grenade_acid'][FLAG] = True
    p['klukai_resource']['strong_acid']['initial_stacks'] = [dict(target_id=1,stacks=initial,duration=2)] if initial else []
    enable(p,mode)
    return p,sid,ult,raw


def execute(p,sid,ult, *, hp=10000, critical=False, zero=False, support_critical=False):
    ids = (1,2,210,211,201,202,203)
    rows = [condition(i,attack=100,defense=100,critical=(critical if i==1 else support_critical if i in (201,202,203) else False),
                      rate=50 if ((i==1 and critical is None) or (i in (201,202,203) and support_critical is None)) else 0) for i in ids]
    if zero:
        rows[0]['operands']['cover_reduction_permille'] = 1000
    return model(run(p,{1:state(hp,30),2:state(10000,30),3:state(10000,30)},rows,
                     slots=[(2,sid,1),(2,ult,3)],ch=chain(active=(),damages=())))


@pytest.mark.parametrize('initial',[0,1,8,14,15])
@pytest.mark.parametrize('mode',['per_stack_percent','single_percent'])
def test_refresh_existing_support(initial,mode):
    p,sid,ult,raw=setup(initial,mode); saved=deepcopy(p)
    result=execute(p,sid,ult)
    assert result['complete'] and saved==p
    del raw['intra_grenade_acid'][FLAG]
    baseline=execute(p,sid,ult)
    assert baseline['complete']
    for x,y in zip(result['paths'],baseline['paths']):
        a,b=x['actions'][0],y['actions'][0]
        assert a['hits'][:2]==b['hits'][:2]
        h=a['hits'][-1]; old=b['hits'][-1]
        assert h['hit_source']=='hypothetical_peritya_support'
        n=min(15,initial+2) if initial else 0
        reduction=n if mode=='per_stack_percent' else int(bool(n))
        assert h['target_modifier_hypothesis']['strong_acid_stacks']==n
        assert h['target_modifier_hypothesis']['snapshot']=='before_existing_support_hit'
        assert h['target_modifier_hypothesis']['effective_defense']==str(100-reduction)
        assert h['predicted_damage']==int(Fraction(6500,200-reduction))
        assert h['predicted_damage']>=old['predicted_damage']
        assert a['mechty_grenades']['direct_acid_prefix_research']['existing_support_hits_recomputed']==1
        assert x['projected_strong_acid_stacks']==y['projected_strong_acid_stacks']
        assert x['projected_strong_acid_durations']==y['projected_strong_acid_durations']
        assert x['predicted_damage']==x['effective_hp_loss']+x['overkill']


def test_branch_local_fallback():
    p,sid,ult,raw=setup(8)
    result=execute(p,sid,ult,hp=170,critical=None)
    assert result['complete']
    for path in result['paths']:
        hits=path['actions'][0]['hits']
        support=hits[-1]
        if not hits[0]['assumed_critical']:
            assert support['target_id']==1 and support['target_modifier_hypothesis']['strong_acid_stacks']==10
        else:
            assert support['target_id']==2 and support['target_modifier_hypothesis']['strong_acid_stacks']==0


def test_support_critical_branch():
    p,sid,ult,raw=setup(8)
    result=execute(p,sid,ult,support_critical=None)
    assert result['complete'] and result['total_probability']=='1'
    assert {path['actions'][0]['hits'][-1]['assumed_critical'] for path in result['paths']}=={True,False}
    for path in result['paths']:
        h=path['actions'][0]['hits'][-1]
        assert h['target_modifier_hypothesis']['strong_acid_stacks']==10
        assert h['predicted_damage']==int(Fraction(6500,190)*(Fraction(3,2) if h['assumed_critical'] else 1))


@pytest.mark.parametrize('bad',[False,1,'no_prefix'])
def test_reject_bad_assumptions(bad):
    p,sid,ult,raw=setup()
    if bad=='no_prefix':
        opts=raw['intra_grenade_acid']; del opts['assume_direct_grants_before_grenades_threshold_deferred']
        opts['assume_direct_and_threshold_grants_deferred']=True
    else:
        raw['intra_grenade_acid'][FLAG]=bad
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)


def test_zero_direct_excludes_stack_grant():
    p,sid,ult,raw=setup(8)
    # Both targets carry acid; primary deals zero so fallback target receives its own grant.
    p['klukai_resource']['strong_acid']['initial_stacks'].append(dict(target_id=2,stacks=3,duration=2))
    result=execute(p,sid,ult,zero=True)
    assert result['complete']
    for path in result['paths']:
        a=path['actions'][0]; hits=a['hits']; h=hits[-1]
        assert hits[0]['predicted_damage']==0
        assert h['target_id']==2 and h['target_modifier_hypothesis']['strong_acid_stacks']==5
        assert a['mechty_grenades']['direct_acid_prefix_research']['before_grenades'][1]==8


def test_support_out_of_range_no_recompute():
    p,sid,ult,raw=setup(8)
    p['klukai_resource']['ultimate_area']['geometry']['allies']['support_radius']=1
    result=execute(p,sid,ult)
    assert result['complete']
    for path in result['paths']:
        a=path['actions'][0]
        assert not a['peritya_support']['fired']
        assert a['mechty_grenades']['direct_acid_prefix_research']['existing_support_hits_recomputed']==0
