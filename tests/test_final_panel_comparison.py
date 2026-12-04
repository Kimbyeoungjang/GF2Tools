from copy import deepcopy
from fractions import Fraction as F
from random import Random

import pytest
from gf2_account_import.account_panel import term
from gfl2tool.services.final_panel_comparison import attach_panel_comparison, format_panel_comparison
from gfl2tool.services.final_panel_keys import FIELDS, optimize_final_panel_keys
from gfl2tool.services.final_panel_parts import optimize_final_panel_parts
from gfl2tool.services.final_panel_weapons import optimize_final_panel_weapons
from gfl2tool.services.final_panel_joint import optimize_final_panel_joint
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_final_panel_joint import setup, objective


@pytest.mark.parametrize('mode',['keys','weapon','parts','joint'])
@pytest.mark.parametrize('goal',['attack','hp','crit_pp','crit_damage_pp','defense'])
def test_all_fields_against_independent_oracle(monkeypatch, mode, goal):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    goals={'1':goal,'2':'hp'}; order=['2','1']
    fn={'keys':optimize_final_panel_keys,'weapon':optimize_final_panel_weapons,
        'parts':optimize_final_panel_parts,'joint':optimize_final_panel_joint}[mode]
    kw={} if mode=='keys' else {'complete_part_owners':True}
    r=fn(e,p,d,goals,order,**kw)
    old, original, model=deepcopy(d),deepcopy(r),deepcopy(p.results)
    enriched=attach_panel_comparison(e,p,d,r)
    assert list(enriched['panel_comparison'])==order
    for field in FIELDS:
        g=dict.fromkeys(d,field)
        a=objective(d,w,parts,keys,g,order)[:-1]
        b=objective(r['loadouts'],w,parts,keys,g,order)[:-1]
        for pos,x,y in zip(order,a,b):
            row=enriched['panel_comparison'][pos][field]
            assert (row['before'],row['after'],row['delta'])==(x,y,y-x)
            assert row['status'] in ('calculated','unchanged')
    assert r==original and d==old and p.results==model and not enriched['confirmed']


def forced(monkeypatch):
    e,d,p,w,parts,keys,rebuild=setup(monkeypatch)
    r=optimize_final_panel_joint(e,p,d,dict.fromkeys(d,'attack'),list(d),complete_part_owners=True,
                                 kinds=('keys',),required_slots={('1','keys',0):'c'})
    assert r['loadouts']['1']['keys'][0]=='c'
    return e,d,p,r,keys


def test_unknown_non_target_is_not_zero(monkeypatch):
    e,d,p,r,k=forced(monkeypatch)
    k['c'][9]=None
    row=attach_panel_comparison(e,p,d,r)['panel_comparison']['1']['crit_pp']
    assert row==dict(before=F(46),after=None,delta=None,status='unknown_equipment')
    assert attach_panel_comparison(e,p,d,r)['panel_comparison']['1']['attack']['after']==r['scores']['1'][1]


def test_incomplete_and_missing_panel(monkeypatch):
    e,d,p,r,_=forced(monkeypatch)
    p.results[1]['metrics']['hp']['unresolved_rules']=['not observed']
    del p.results[1]['metrics']['defense']
    rows=attach_panel_comparison(e,p,d,r)['panel_comparison']['1']
    assert rows['hp']==dict(before=None,after=None,delta=None,status='incomplete')
    assert rows['defense']['status']=='missing_panel'
    assert rows['defense']['delta'] is None


def test_component_mismatch_for_non_target(monkeypatch):
    e,d,p,r,_=forced(monkeypatch)
    p.results[1]['metrics']['crit_pp']['terms']['keys']=term(0,'wrong')
    row=attach_panel_comparison(e,p,d,r)['panel_comparison']['1']['crit_pp']
    assert row['before']==42 and row['after'] is None and row['status']=='component_mismatch'


def test_binding_objective_and_cancel(monkeypatch):
    e,d,p,r,_=forced(monkeypatch)
    with pytest.raises(ValueError,match='원본 불일치'):
        attach_panel_comparison(e,p,d,{**r,'binding':{}})
    broken=deepcopy(r); a,b=broken['scores']['1']; broken['scores']['1']=(a,b+1)
    with pytest.raises(ValueError,match='목표와 전체'):
        attach_panel_comparison(e,p,d,broken)
    with pytest.raises(AssignmentCancelled):
        attach_panel_comparison(e,p,d,r,should_cancel=lambda:True)


def test_locked_and_copy_report(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    r=optimize_final_panel_joint(e,p,d,{'1':'crit_pp','2':'hp'},list(d),complete_part_owners=True,locked_members=('2',))
    out=attach_panel_comparison(e,p,d,r)
    assert all(row['delta']==0 and row['status']=='unchanged' for row in out['panel_comparison']['2'].values())
    report=format_panel_comparison(out,{'1':'인형 A','2':'인형 B'})
    assert '치명타 [목표]' in report and '%p' in report and '인형 B' in report
    assert 'UID' not in report


def test_empty_key_slot_and_bond_remains(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    r=optimize_final_panel_joint(e,p,d,dict.fromkeys(d,'attack'),list(d),complete_part_owners=True,
                                 kinds=('keys',),fill_empty_keys=True,required_slots={('1','keys',1):'c'})
    out=attach_panel_comparison(e,p,d,r)
    ids=[u for u in r['loadouts']['1']['keys'] if u]
    row=out['panel_comparison']['1']['crit_pp']
    expected=30+w[d['1']['weapon']][9]+sum(parts[u][9] for u in d['1']['parts'].values())+3+sum(keys[u][9] for u in ids)
    assert row['after']==expected


def test_random_mixed_and_limited_results(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    rng=Random(559)
    for i in range(12):
        for v in (w['12'],parts['c'],parts['z'],keys['c']):
            for f in v:
                if v is keys['c'] and f in (2,3,5): continue
                v[f]=F(rng.randrange(120),rng.choice((1,2,10)))
        goals={pos:rng.choice(list(FIELDS)) for pos in d}; order=rng.sample(list(d),2)
        r=optimize_final_panel_joint(e,p,d,goals,order,complete_part_owners=True,node_budget=1 if i%2 else 100000)
        out=attach_panel_comparison(e,p,d,r)
        for field in FIELDS:
            expected=objective(r['loadouts'],w,parts,keys,dict.fromkeys(d,field),order)
            assert tuple(out['panel_comparison'][pos][field]['after'] for pos in order)==expected[:-1]
