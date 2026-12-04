"""Conditional intra-grenade grants; the action-end ledger remains authoritative."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_acid_action_matrix_mechty_grenade_formula import GEO, formula, raw_config
from test_combat_acid_action_matrix_mechty_grenade_defense import opt
from test_combat_acid_action_matrix_mechty_grenade_support_formula import POS, support_formula
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_modifiers import enable
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def intra(raw):
    raw['intra_grenade_acid'] = dict(assume_positive_existing_stack_hits_before_next_occurrence=True,
        assume_direct_and_threshold_grants_deferred=True,assume_action_end_commit_once=True)
    return raw


def setup(**kw):
    *_,n=leap_config()
    return intra(opt(support_formula(formula(enable_extra(n)),acid=True,**kw)))


def replay(raw, *, stacks=None, rank=2, used=2, hp=(1000,1000,1000), count=3, mode='per_stack_percent', **kw):
    cfg=configure_grenades(raw,GEO,4)
    snapshot=dict(counts={1:1} if stacks is None else stacks,rank=rank,mode=mode)
    saved=deepcopy((cfg,snapshot))
    sp=dict(used=used,cap=6,rank=5,leap=True,radius=8,gain=3)
    r=grenade_sequence(cfg,count,POS,{i:state(h,30) for i,h in enumerate(hp,1)},'immediate_zero',None,set(),(2,1),4,sp,acid_snapshot=snapshot,**kw)
    assert (cfg,snapshot)==saved
    return r


@pytest.mark.parametrize('rank,cap,gain',[(0,10,1),(1,10,1),(2,15,2),(6,15,2)])
@pytest.mark.parametrize('initial',[1,9,10])
def test_intra_occurrence_counts(rank,cap,gain,initial):
    r=replay(setup(),stacks={1:initial},rank=rank)
    assert r[-1] is None
    ev=r[0]['events']; first=ev[0]['hits'][0]['formula_research']; support=ev[0]['support']['hits'][0]['formula_research']; basic=ev[1]['hits'][0]['formula_research']
    assert first['strong_acid_defense']['stacks']==initial
    assert support['strong_acid_defense']['stacks']==min(cap,initial+gain)
    assert basic['strong_acid_defense']['stacks']==min(cap,initial+2*gain)
    assert first['strong_acid_defense']['snapshot']=='before_grenade_occurrence'
    assert support['strong_acid_defense']['snapshot']=='before_grenade_support_occurrence'
    assert support['damage']==ceil(Fraction(75,2)*Fraction(100,200-(min(cap,initial+gain) if rank>=2 else 0)))
    assert r[0]['intra_grenade_acid_research']['provisional_stacks_after']=={1:min(cap,initial+4*gain)}
    assert all(g['target_id']==1 for e in ev for g in e['intra_grenade_acid_grants'])
    assert r[4]==r[5]+r[6]


@pytest.mark.parametrize('mode',['per_stack_percent','single_percent'])
def test_normal_support_no_acid_grant(mode):
    r=replay(setup(),used=0,mode=mode)
    ev=r[0]['events']; assert ev[0]['support']['skill_id']==102108011
    assert ev[1]['hits'][0]['formula_research']['strong_acid_defense']['stacks']==3
    assert [g['source'] for g in ev[0]['intra_grenade_acid_grants']]==['mechty_grenade_acid_damage']
    assert r[0]['intra_grenade_acid_research']['provisional_stacks_after']=={1:7}


def test_dead_target_and_zero_stack_excluded():
    r=replay(setup(),stacks={1:1,2:0},hp=(1,1000,1000))
    assert r[-1] is None
    assert not r[0]['intra_grenade_acid_research']['provisional_stacks_after']
    assert all(not e['intra_grenade_acid_grants'] for e in r[0]['events'])
    assert r[0]['events'][1]['center_target_id']==2


def test_zero_damage_no_grant():
    raw=setup()
    for row in raw['formula_by_target']['rows']:
        for k,v in row.items():
            if k!='target_id': v['damage_bonus_percent']=-100
    r=replay(raw)
    assert not any(e['intra_grenade_acid_grants'] for e in r[0]['events'])
    assert r[0]['intra_grenade_acid_research']['provisional_stacks_after']=={1:1}


def test_blocked_branch_replays_without_mutating_snapshot():
    raw=setup(rate=25)
    r=replay(raw,count=1)
    assert r[-1]['reason']=='critical_branch_required' and not r[0]['intra_grenade_acid_research']['complete']
    decisions={('mechty_grenade_support',2,1,1,1,'leap',False):True,('mechty_grenade_support',2,1,1,2,'leap',False):False}
    done=replay(raw,count=1,decisions=decisions)
    assert done[-1] is None and done[0]['intra_grenade_acid_research']['provisional_stacks_after']=={1:5}


@pytest.mark.parametrize('invalid',['flag','missing_extra','missing_defense','cap'])
def test_guardrails(invalid):
    raw=setup()
    if invalid=='flag': raw['intra_grenade_acid']['assume_action_end_commit_once']=False
    if invalid=='missing_extra':
        raw.pop('extra_effects'); raw['assume_omit_extra_support_and_resource_effects']=True
    if invalid=='missing_defense':
        raw['formula_by_target'].pop('strong_acid_defense'); raw['extra_effects']['support_formula_by_target'].pop('strong_acid_defense')
    with pytest.raises(ValueError): replay(raw,rank=1,stacks={1:11} if invalid=='cap' else {1:1})


def test_integrated_once_commit_and_next_action():
    p,sid,ult,g,n=leap_config(); raw=intra(opt(support_formula(formula(enable_extra(n)),acid=True)))
    p['klukai_resource']['strong_acid']['initial_stacks']=[dict(target_id=1,stacks=1,duration=2)]
    enable(p); saved=deepcopy(p); slots=[(2,sid,1),(2,ult,3),(3,10510102,3)]
    m=multi_turn(p,sid,ult,slots)
    assert m['complete'] and p==saved
    for path in m['paths']:
        a,mid,b=path['actions']; gr=a['mechty_grenades']; receipt=a['strong_acid']
        grants=[x for e in gr['events'] for x in e['intra_grenade_acid_grants']]
        committed=[x for x in receipt['events'] if x['cause'].startswith('mechty_grenade')]
        assert [(x['target_id'],x['nominal_gain']) for x in grants]==[(x['target_id'],x['nominal_gain']) for x in committed]
        assert b['mechty_grenades']['intra_grenade_acid_research']['stacks_before']==mid['strong_acid']['stacks_after']
    raw.pop('intra_grenade_acid'); baseline=multi_turn(p,sid,ult,slots)
    assert baseline['complete']
    for x,y in zip(m['paths'],baseline['paths']):
        assert x['projected_strong_acid_stacks']==y['projected_strong_acid_stacks']
        assert x['projected_strong_acid_durations']==y['projected_strong_acid_durations']
