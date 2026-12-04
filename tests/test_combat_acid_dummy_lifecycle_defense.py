"""Isolated defense hypotheses with fixed lifecycle and death chains."""
from copy import deepcopy
from fractions import Fraction as F
import pytest
from gfl2tool.services.doll_combat.acid_account_experiments import _skills
from gfl2tool.services.doll_combat.acid_dummy_effect_editor import effect_template, effect_editor_bytes
from gfl2tool.services.doll_combat.acid_dummy_attribution import receipt_ledger
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench
from test_combat_acid_dummy_multi import multi
from test_combat_acid_dummy_lifecycle import configured, OPTS
from test_combat_acid_dummy_effects import scenario, model
from test_combat_acid_dummy_defense import ASSUMPTIONS, MODES


def setup_rank(args, rank=2):
    r, rows, turns, e = args
    member = next(m for m in r['members'] if m['doll_id']==1052)
    member.update(rank=rank, skills=_skills(1052, rank))
    if rank>=3:
        rows[1]['skill_id']=10520403 if rank==6 else 10520402
    t = effect_template(r,rows,turns,support=e['support'] is not None,acid=True,lifecycle=True,
                        target_count=1+len(e['acid'].get('multi_target',{}).get('secondary',[])))
    for unit, old in zip(t['units'],e['units']):
        unit.update({k:v for k,v in old.items() if k!='skills'})
        for sk in unit['skills']:
            sk.update(initial_cooldown=0,cost=0,gain=0,cooldown=0)
    e.update(sequence_token=t['sequence_token'],units=t['units'])
    e['acid'].update(rank=rank,defense_research=dict(ASSUMPTIONS))
    return args


def run(args, mode):
    s=scenario(*args)
    if mode is not None:
        s['config']['research_modes']=dict(nominal_defense=mode)
    return model(s)


@pytest.mark.parametrize('support',[False,True])
@pytest.mark.parametrize('count',[1,2])
def test_lifecycle_parity_and_snapshots(count,support):
    args=setup_rank(configured(support=support,hp=100000) if count==1 else multi(support=support,hp=100000))
    saved=deepcopy(args)
    legacy=deepcopy(args)
    legacy[-1]['acid'].pop('defense_research')
    old=run(legacy,None)
    for mode in MODES:
        m=run(args,mode)
        assert m['complete'] and sum(F(p['probability']) for p in m['paths'])==1
        if mode=='none':
            assert m['conditional_expectations']==old['conditional_expectations']
        if support:
            expected = ['10173/2','10179/2','20405/4'] if count==1 else ['10173/2','5089','5092']
            assert m['conditional_expectations']['predicted_damage']==expected[MODES.index(mode)]
        for p in m['paths']:
            receipt_ledger(p)
            for a in p['actions']:
                for h in a['hits']:
                    mod=h['target_modifier_hypothesis']; stacks=mod['strong_acid_stacks']
                    reduction=0 if mode=='none' else 10*bool(stacks) if mode=='single_percent' else 10*stacks
                    assert F(mod['effective_defense'])==F(mod['base_defense'])*(1-F(reduction,1000))
                    assert mod['toxic_active_attack_bonus_permille']==0
            if count==2:
                assert all(h['target_modifier_hypothesis']['strong_acid_stacks']==0 for h in p['actions'][1]['hits'])
    assert args==saved


def test_rank5_excludes_toxic_bonus():
    args=setup_rank(configured(hp=100000),5)
    for p in run(args,'per_stack_percent')['paths']:
        hits=[h for a in p['actions'] for h in a['hits']]
        assert any(h['target_modifier_hypothesis']['toxic_active'] for h in hits)
        assert all(h['target_modifier_hypothesis']['toxic_active_attack_bonus_permille']==0 for h in hits)


def test_fixed_burst_and_probability_records():
    args=setup_rank(multi(count=3))
    for mode in MODES:
        m=run(args,mode)
        assert m['complete']
        for p in m['paths']:
            assert receipt_ledger(p)[1,1052,None,'toxic_death_burst']==[300,201,99]
    w=StatisticalWorkbench(effect_editor_bytes(*args,**OPTS,damage_filter={'source':'toxic_death_burst'}))
    assert len(w.plan['candidates'])==54 and not w.plan['total_requested_runs']
    assert w.plan['nominal_effect_previews']
    for c in w.plan['nominal_defense_previews'][0]['candidates']:
        assert c['assumptions']['lifecycle_included'] and not c['assumptions']['special_damage_recomputed']
        for h in c['receipts']:
            assert h['target_id'] in (1,3)
            assert F(h['absent_probability'])+sum(F(s['probability']) for s in h['states'])==1


@pytest.mark.parametrize('mutation',['rank','confirm','duplicate'])
def test_invalid(mutation):
    args=setup_rank(configured())
    if mutation=='rank':
        args[-1]['acid']['rank']=1
    elif mutation=='confirm':
        args[-1]['acid']['defense_research']['assume_action_start_snapshot']=False
    else:
        s=scenario(*args)
        cfg=s['config']['skill_policy']['klukai_resource']['strong_acid']
        cfg['target_modifiers']=dict(defense_mode='per_stack_percent',assume_base_defense_excludes_strong_acid=True,assume_base_and_terms_exclude_toxic_bonus=True,assume_action_start_snapshot=True)
        s['config']['research_modes']=dict(nominal_defense='none')
        with pytest.raises(ValueError):model(s)
        return
    with pytest.raises(ValueError):scenario(*args)
