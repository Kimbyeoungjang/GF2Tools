from copy import deepcopy
from fractions import Fraction as F
import json

import pytest

from gf2_account_import.account_panel import term
from gfl2tool.services.panel_calculation import AccountPanel
from gfl2tool.services.panel_release_audit import audit_panel, template_rows
from test_calculated_panel import complete


def panel(**kwargs):
    s = complete(**kwargs)
    s['panel']['private_results'][1]['metrics']['crit_pp']['terms']['keys'] = term('4.5','known')
    return AccountPanel(s)


def obs(p, metric, screen, value):
    return {**next(r for r in template_rows(p) if r['metric']==metric and r['screen']==screen), 'observed':value}


def test_exact_coverage_and_observation_modes():
    p=panel(base=203,rate='12.2',emblem=1)
    before=deepcopy(p.results)
    summary, private=audit_panel(p,[obs(p,'attack','detail','228.77'),obs(p,'attack','overview','229'),obs(p,'crit_pp','detail','34.5')])
    assert summary['coverage']=={'calculated':2,'missing_panel':3}
    assert summary['observations']=={'match':3,'not_observed':5}
    assert summary['confirmed_final_values']==0
    assert private[0]['exact']==F('228.766')
    assert private[0]['candidates']==[F('228.77')]
    assert p.results==before
    text=json.dumps(summary)
    for x in ('228.77','228.766','34.5','doll_id','bundle_sha256','reference_sha256',p.bundle_sha256):
        assert x not in text
    assert all(r['observed']=='' for r in template_rows(p))


@pytest.mark.parametrize('value,outcome',[('1.00','tie_candidate_match'),('1.01','tie_candidate_match'),('1.02','mismatch')])
def test_tie_not_certified(value,outcome):
    p=panel(base=1,rate='0.5',emblem=0)
    summary, private=audit_panel(p,[obs(p,'attack','detail',value)])
    assert summary['observations'][outcome]==1
    assert private[0]['candidates']==[F('1'),F('1.01')]
    assert p.calculated_metric(1,'attack')['status']=='display_tie_unverified'


@pytest.mark.parametrize('change,status',[('core','core_rounding_unverified'),('rule','incomplete'),('missing','incomplete'),('sidecar','reference_or_state_unverified')])
def test_blocked_observations(change,status):
    p=panel(core=F(1,2) if change=='core' else 0)
    m=p.results[1]['metrics']['attack']
    if change=='rule':m['unresolved_rules']=['rank_panel_effect_unverified']
    if change=='missing':m['base']['terms']['doll']=term(basis='missing')
    if change=='sidecar':p.sidecar_status['equipment_state']='invalid'
    summary, private=audit_panel(p,[obs(p,'attack','detail','100')])
    assert summary['observations']['blocked']==1
    assert private[0]['calculation']==status and private[0]['candidates']==[]
    if change=='missing':assert summary['missing_terms_and_rules']=={'base:doll':1}
    if change=='rule':assert summary['missing_terms_and_rules']=={'rule:rank_panel_effect_unverified':1}


@pytest.mark.parametrize('field,value',[('bundle_sha256','x'),('reference_sha256','x'),('doll_id','999'),('metric','invalid'),('screen','battle'),('observed','nan'),('observed','-1'),('observed','1.001'),('observed',None)])
def test_bad_rows(field,value):
    p=panel()
    with pytest.raises(ValueError):audit_panel(p,[{**obs(p,'attack','detail','200'),field:value}])


def test_duplicate_even_blank_and_overview_precision():
    p=panel()
    row=obs(p,'attack','detail','')
    with pytest.raises(ValueError):audit_panel(p,[row,row])
    with pytest.raises(ValueError):audit_panel(p,[obs(p,'attack','overview','1.2')])
    with pytest.raises(ValueError):audit_panel(p,[{**obs(p,'crit_pp','detail','30'),'screen':'overview'}])


def test_missing_measurements_not_success():
    p=panel()
    summary,_=audit_panel(p,template_rows(p))
    assert summary['observations']=={'not_observed':8}


def test_cli_integrated_import_and_stale_binding(tmp_path):
    import csv
    import os
    from pathlib import Path
    import subprocess
    import sys
    from test_v35_synthetic_integration import synthetic_bundle, _with_embedded_state

    root=Path(__file__).resolve().parents[1]
    base=synthetic_bundle(tmp_path/'fixture',panel_ready=True)
    integrated=_with_embedded_state(base,tmp_path/'integrated.zip')
    template=tmp_path/'observations.csv'
    details=tmp_path/'private.json'
    original=integrated.read_bytes()
    def run(path,*args):
        return subprocess.run([sys.executable,str(root/'tools/audit_release_panel.py'),str(path),*map(str,args)],
                              capture_output=True,text=True,env={**os.environ,'PYTHONPATH':str(root/'src')},timeout=30)
    r=run(integrated,'--template',template,'--private-detail',details)
    assert r.returncode==0, r.stdout+r.stderr
    assert json.loads(r.stdout)['observations']=={'not_observed':8}
    assert len(json.loads(details.read_text()))==8
    with template.open(encoding='utf-8-sig',newline='') as stream:
        rows=list(csv.DictReader(stream))
    assert len(rows)==8 and all(not row['observed'] for row in rows)
    assert run(base,'--template',tmp_path/'rejected.csv').returncode==3
    assert run(integrated,'--template',template).returncode==3
    assert run(integrated,'--observations',template).returncode==2
    rows[0]['observed']='100'
    with template.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0]); writer.writeheader(); writer.writerows(rows)
    result=run(integrated,'--observations',template)
    assert result.returncode==2 and json.loads(result.stdout)['observations']['blocked']==1
    changed=_with_embedded_state(base,tmp_path/'changed.zip',panel_values=(1,'both_absent','observed',20,0,0,0,0))
    assert run(changed,'--observations',template).returncode==3
    assert integrated.read_bytes()==original


def test_full_five_metrics_against_independent_loadout_oracle(monkeypatch):
    from test_final_panel_joint import setup, objective
    from gfl2tool.services.panel_calculation import METRICS
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    rows=[]
    for metric in METRICS:
        values=objective(d,w,parts,keys,dict.fromkeys(d,metric),list(d))[:-1]
        for pos,exact in zip(d,values):
            did=str(e.members[pos])
            for row in template_rows(p):
                if row['doll_id']!=did or row['metric']!=metric:continue
                from math import ceil, floor
                if row['screen']=='overview':v=ceil(exact)
                elif metric in ('attack','defense','hp'):v=F(floor(exact*100+F(1,2)),100)
                else:v=exact
                # Synthetic fixture uses terminating decimals only.
                rows.append({**row,'observed':format(float(v),'.6f')})
    report,_=audit_panel(p,rows)
    assert report['coverage']=={'calculated':10}
    assert sum(report['observations'].values())==16
    assert set(report['observations']) <= {'match','tie_candidate_match'}
