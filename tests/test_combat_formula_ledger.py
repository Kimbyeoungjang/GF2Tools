from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path

import pytest
from gfl2tool.services.doll_combat.formula_ledger import calculate_formula_ledger
from gfl2tool.services.doll_combat.raw_formula_operands import FORMULAS
from test_combat_reference_scalars import path, events, m, REV, basis


def query(fid, n, roles, bindings=None, absent=(), owner=1, current=()):
    return dict(after_occurrence=n,formula_unit_id=owner,formula_id=fid,roles=roles,
                bindings=bindings or {},current_units=list(current),
                observed_absent=[dict(unit_id=u,buff_id=b) for u,b in absent])


def scenario(did=1039,rank=0):
    return dict(revision=REV,members=[m(1,did,rank),m(2,1022)],events=[],confirmed=True,
                initial_units=[dict(unit_id=1,attributes={'base_defense':1500,'initial_attack':2500}),
                               dict(unit_id=2,attributes={'base_defense':800,'initial_attack':2000})],queries=[])


def suomi(rank=0):
    a=scenario(1039,rank); a['events']=events(*path(1039,rank,103907012))[1:]
    a['queries']=[query(103907012,3,{'source':1,'recipient':2})]
    return a


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('stacks',range(1,5))
def test_suomi_rank_stacks(rank,stacks,did=1039):
    a=suomi(rank); a['events'][1]['observed_stacks']=stacks
    before=deepcopy(a); out=calculate_formula_ledger(**a)['queries'][0]
    assert out['raw_result']==450*stacks and a==before
    assert out['operand_provenance']['3:1:103907012']['reference_grant_occurrence']==3
    assert out['binding_trace']['1:shield_armor,0']['unit_id']==1
    assert not out['damage_scoring'] and not out['runtime_binding_confirmed']


def test_lifecycle(did=1039):
    a=suomi(); a['events'] += [dict(event='observe_stack_delta',occurrence=4,recipient_id=2,buff_id=103907012,stacks_before=1,delta=2),
        dict(event='confirmed_duration_tick',occurrence=5,recipient_id=2,buff_id=103907012),
        dict(event='confirmed_duration_tick',occurrence=6,recipient_id=2,buff_id=103907012)]
    roles={'source':1,'recipient':2}; a['queries']=[query(103907012,0,roles,absent=[(2,103907012)])]+[query(103907012,n,roles) for n in (3,4,5,6)]
    rows=calculate_formula_ledger(**a)['queries']
    assert [r['raw_result'] for r in rows]==[0,450,1350,1350,0]
    assert [r['operand_provenance']['3:1:103907012']['kind'] for r in rows]==['explicit_absence','active_ledger','active_ledger','active_ledger','observed_removal']
    assert rows[2]['operand_provenance']['3:1:103907012']['reference_grant_occurrence']==3


@pytest.mark.parametrize('rank',[5,6])
def test_agent(rank,did=1083):
    a=scenario(did,rank); a['events']=events(*path(did,rank,1083080311))[1:]; a['queries']=[query(1083080311,3,{'source':1,'recipient':2})]
    out=calculate_formula_ledger(**a)['queries'][0]
    assert out['raw_result']==60 and out['active_formula_buff']['reference_grant_occurrence']==3
    a['queries'][0]['after_occurrence']=0
    with pytest.raises(ValueError,match='시종 공명'): calculate_formula_ledger(**a)


@pytest.mark.parametrize('fid,expected,roles,bindings,absent,current',[
 (107208011,41,{'actor':1},{},[],[]),
 (10720101,900,{'owner':1},{t:'owner' for t in FORMULAS[10720101][3]},[(1,int(t.rsplit(':',1)[1])) for t in FORMULAS[10720101][3]],[]),
 (10721401,1100,{'owner':1},{t:'owner' for t in FORMULAS[10721401][3]},[(1,int(t.rsplit(':',1)[1])) for t in FORMULAS[10721401][3]],[]),
 (10800811,250,{'source':1,'recipient':2},{'3:1:10800501':'recipient'},[(2,10800501)],[]),
 (108008018,-300,{'source':1},{},[],[dict(unit_id=1,after_occurrence=0,attributes={'current_raw_behit_damage_permille':-800})]),
 (10800511,-300,{'owner':1},{'1:1:10800521':'owner'},[(1,10800521)],[]),
])
def test_other_reviewed_formula(fid,expected,roles,bindings,absent,current):
    a=scenario(FORMULAS[fid][0]); a['queries']=[query(fid,0,roles,bindings,absent,current=current)]
    assert calculate_formula_ledger(**a)['queries'][0]['raw_result']==expected


@pytest.mark.parametrize('case',['unconfirmed','missing_zero','active_zero','extra_zero','duplicate_zero','future','reverse','owner','wrong_source','missing_basis','duplicate_unit','mutable_basis','wrong_frame','negative_basis','unknown_unit','wrong_rank','invalid_role','bad_binding','bool_occurrence'])
def test_reject(case,did=1039):
    a=suomi(); q=a['queries'][0]
    if case=='unconfirmed': a['confirmed']=False
    elif case=='missing_zero': q['after_occurrence']=0
    elif case=='active_zero': q['observed_absent']=[dict(unit_id=2,buff_id=103907012)]
    elif case=='extra_zero': q['observed_absent']=[dict(unit_id=2,buff_id=999)]
    elif case=='duplicate_zero': q['observed_absent']=[dict(unit_id=2,buff_id=999)]*2
    elif case=='future': q['after_occurrence']=4
    elif case=='reverse': a['queries'].append(query(103907012,0,q['roles'],absent=[(2,103907012)]))
    elif case=='owner': q['formula_unit_id']=2
    elif case=='wrong_source': q['roles']['source']=2
    elif case=='missing_basis': del a['initial_units'][0]['attributes']['base_defense']
    elif case=='duplicate_unit': a['initial_units'].append(a['initial_units'][0])
    elif case=='mutable_basis': q['current_units']=[dict(unit_id=1,after_occurrence=3,attributes={'base_defense':2000})]
    elif case=='wrong_frame': q['current_units']=[dict(unit_id=1,after_occurrence=2,attributes={'current_defense':2000})]
    elif case=='negative_basis': a['initial_units'][0]['attributes']['base_defense']=-1
    elif case=='unknown_unit': q['roles']['recipient']=9
    elif case=='wrong_rank': a['members'][0]['rank']=7
    elif case=='invalid_role': q['roles']['nonsense']=1
    elif case=='bad_binding': q['bindings']={'3:1:103907012':'source'}
    elif case=='bool_occurrence': q['after_occurrence']=True
    with pytest.raises(ValueError): calculate_formula_ledger(**a)


def test_mixed_provider_until_removal(did=1039):
    a=suomi(); a['members'].append(m(3,1039)); a['initial_units'].append(dict(unit_id=3,attributes={'base_defense':2000}))
    root, grant=deepcopy(a['events']); root.update(occurrence=4,unit_id=3,recipient_id=3)
    grant.update(occurrence=5,unit_id=3,source_recipient_id=3,observed_stacks=2)
    a['events'] += [root,grant]
    q=query(103907012,5,{'source':3,'recipient':2},owner=3); a['queries']=[q]
    with pytest.raises(ValueError,match='다중 제공자'): calculate_formula_ledger(**a)
    a['events'] += [dict(event='observe_remove',occurrence=6,recipient_id=2,buff_id=103907012)]
    q['after_occurrence']=6
    assert calculate_formula_ledger(**a)['queries'][0]['raw_result']==0


def test_current_not_reused(did=1080):
    a=scenario(did); a['events']=suomi()['events'][:0]
    a['queries']=[query(108008018,0,{'source':1},current=[dict(unit_id=1,after_occurrence=0,attributes={'current_raw_behit_damage_permille':-400})]),query(108008018,0,{'source':1})]
    with pytest.raises(ValueError,match='능력치 관측 누락'): calculate_formula_ledger(**a)


def test_cli(capsys,did=1039):
    from gfl2tool.cli import main
    main(['combat-doll-formula-operands',str(Path(__file__).resolve().parents[1]/'examples/formula_ledger_SYNTHETIC.json')])
    out=json.loads(capsys.readouterr().out)
    assert [Decimal(r['raw_result']) for r in out['queries']]==[0,450,1350,0]


def test_full_sequence_checkpoints(did=1039):
    from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
    from test_team_survival import start, hit
    a=suomi(); h=hit(4); h['hit']['reference_bases']=[basis(103907012,value=1500)]
    es=[start(),*a['events'],h,start(5,2),dict(event='observe_remove',occurrence=6,recipient_id=2,buff_id=103907012)]
    roles={'source':1,'recipient':2}
    a['queries']=[query(103907012,1,roles,absent=[(2,103907012)])]+[query(103907012,n,roles) for n in (3,4,5,6)]
    args=dict(revision=REV,members=a['members'],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    observations={k:a[k] for k in ('initial_units','queries','confirmed')}
    baseline=replay_team_sequence(**args)
    out=replay_team_sequence(**args,formula_observations=observations)
    assert [r['raw_result'] for r in out.pop('formula_ledger')['queries']]==[0,450,450,450,0]
    assert out==baseline
    # An invalid query may never change the successful baseline replay.
    observations['queries'][-1]['after_occurrence']=7
    with pytest.raises(ValueError): replay_team_sequence(**args,formula_observations=observations)
    assert replay_team_sequence(**args)==baseline


def test_full_sequence_cli(capsys,tmp_path,did=1039):
    from gfl2tool.cli import main
    from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL
    from test_team_survival import start
    a=suomi(); args=dict(revision=REV,members=a['members'],model=SEQUENCE_MODEL,tololo_initial=[],events=[start(),*a['events']],formula_observations={k:a[k] for k in ('initial_units','queries','confirmed')})
    p=tmp_path/'sequence.json'; p.write_text(json.dumps(args))
    main(['combat-team-sequence',str(p)])
    out=json.loads(capsys.readouterr().out)
    assert Decimal(out['formula_ledger']['queries'][0]['raw_result'])==450


def test_mixed_provider_regrant_isolated(did=1039):
    a=suomi(); a['members'].append(m(3,1039)); a['initial_units'].append(dict(unit_id=3,attributes={'base_defense':2000}))
    root, grant=deepcopy(a['events']); root.update(occurrence=4,unit_id=3,recipient_id=3)
    grant.update(occurrence=6,unit_id=3,source_recipient_id=3,observed_stacks=2)
    a['events'] += [root,dict(event='observe_remove',occurrence=5,recipient_id=2,buff_id=103907012),grant]
    a['queries']=[query(103907012,6,{'source':3,'recipient':2},owner=3)]
    out=calculate_formula_ledger(**a)['queries'][0]
    assert out['raw_result']==1200
    assert out['operand_provenance']['3:1:103907012']['reference_grant_occurrence']==6


def test_same_frame_current_conflict(did=1080):
    a=scenario(did)
    a['queries']=[query(108008018,0,{'source':1},current=[dict(unit_id=1,after_occurrence=0,attributes={'current_raw_behit_damage_permille':v})]) for v in (-400,-600)]
    with pytest.raises(ValueError,match='동일 시점 현재 능력치'): calculate_formula_ledger(**a)


def test_sequence_reference_basis_conflict(did=1039):
    from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
    from test_team_survival import start, hit
    a=suomi(); h=hit(4); h['hit']['reference_bases']=[basis(103907012,value=1499)]
    args=dict(revision=REV,members=a['members'],model=SEQUENCE_MODEL,tololo_initial=[],events=[start(),*a['events'],h])
    assert replay_team_sequence(**args)['hits']
    with pytest.raises(ValueError,match='타격 기준값 불일치'):
        replay_team_sequence(**args,formula_observations={k:a[k] for k in ('initial_units','queries','confirmed')})
