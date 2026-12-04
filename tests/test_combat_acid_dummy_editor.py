"""Account draft editor input validation and existing engine parity."""
from copy import deepcopy
import json
import pytest
from gfl2tool.services.doll_combat.acid_dummy_editor import (CONFIRMATIONS, choices, new_condition,
    build_condition, build_editor_input, editor_bytes, parse_terms)
from gfl2tool.services.doll_combat.acid_dummy_workbench import StatisticalWorkbench, parse_statistical_input
from gfl2tool.services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan
from gfl2tool.services.doll_combat.acid_dummy_account import export_draft_input
from test_combat_acid_dummy_account import report, complete_draft


def filled(r, sid=10510101):
    row = new_condition(r, 1051, sid)
    row.update(stage='dummy', game_build='synthetic', broken=False, hp='10000', stability='10',
               final_attack='1000', target_defense='100', base_bonus_percent='0', crit_rate_percent='25',
               crit_damage_percent='150', weakness_count='0', cover_reduction_permille='0', no_resistance=True,
               **dict.fromkeys(CONFIRMATIONS, True))
    return row


def test_choices_and_blank():
    r = report()
    assert [(c['doll_id'],c['skill_id']) for c in choices(r)] == [(1051,10510101),(1051,10510501)]
    row = new_condition(r,1051,10510501)
    assert not any(row[k] for k in CONFIRMATIONS) and row['broken'] is None
    with pytest.raises(ValueError):
        build_condition(r,row,1)


@pytest.mark.parametrize('did,sid',[(1051,10510511),(1052,10520101),(1021,10210401),(True,10510101)])
def test_unavailable(did,sid):
    with pytest.raises(ValueError):
        new_condition(report(),did,sid)


def test_panel_opt_in():
    r = report()
    m = next(m for m in r['members'] if m['doll_id']==1051)
    m['panel_candidates']['final_attack'] = dict(status='calculated_not_game_verified',candidate='228.766')
    m['panel_candidates']['crit_rate_percent'] = dict(status='unknown',candidate='50')
    assert new_condition(r,1051,10510101)['final_attack']==''
    row = new_condition(r,1051,10510101,use_panel_candidates=True)
    assert row['final_attack']=='228.766' and row['crit_rate_percent']=='' and not row['operands_confirmed']


@pytest.mark.parametrize('flag',CONFIRMATIONS)
def test_confirmations(flag):
    r=report()
    row=filled(r)
    row[flag]=False
    with pytest.raises(ValueError,match=flag):
        build_condition(r,row,1)


@pytest.mark.parametrize('field,value',[('final_attack','0'),('target_defense','-1'),('base_bonus_percent','-101'),
    ('crit_rate_percent','101'),('crit_damage_percent','99'),('weakness_count','3'),('cover_reduction_permille','1.5'),
    ('hp','0'),('stability','-1'),('broken',None),('stage',''),('game_build','a\n'),('effective_resistance_raw','0'),
    ('terms','unknown:10'),('final_attack','NaN'),('damage_scope','all')])
def test_invalid(field,value):
    r=report()
    row=filled(r)
    row[field]=value
    with pytest.raises(ValueError):
        build_condition(r,row,1)


def test_terms_and_resistance():
    r=report()
    row=filled(r,10510501)
    row.update(no_resistance=False,effective_resistance_raw='-250',final_attack='1000.125',
               terms='hit_damage:100\nelement_add_poison:-50',damage_scope='effective_hp_loss')
    e=build_condition(r,row,2)
    op=e['scenario']['config']['conditions'][0]['operands']
    assert op['final_attack']=='1000.125' and op['effective_resistance_raw']==-250
    assert op['terms']==[dict(scalar='hit_damage',raw_permille=100),dict(scalar='element_add_poison',raw_permille=-50)]
    assert e['scenario']['timelines']['1'][0]['skill_id']==e['scenario']['future_actions']['1'][0]['skill_id']==10510501
    assert parse_terms(' \n')==[]
    with pytest.raises(ValueError):
        parse_terms('hit_damage:1\n'*65)


def test_no_resistance_explicit():
    r=report()
    row=filled(r)
    row['no_resistance']=False
    with pytest.raises(ValueError):
        build_condition(r,row,1)
    row['effective_resistance_raw']='0'
    assert build_condition(r,row,1)['scenario']['config']['conditions'][0]['operands']['effective_resistance_raw']==0


def test_distribution_parity():
    r=report()
    old=parse_statistical_input(json.dumps(complete_draft(export_draft_input(r))).encode())
    new=parse_statistical_input(editor_bytes(r,[filled(r)],assume_independent_runs=True))
    a,b=[prepare_acid_dummy_plan(protocol=d['experiments'][0]['protocol'],scenario=d['experiments'][0]['scenario']) for d in (old,new)]
    assert a['pairs']==b['pairs']
    assert b['pairs'][0]['models'][0]['outcomes']==[dict(damage=728,probability='3/4'),dict(damage=1091,probability='1/4')]


def test_multiple_and_round_trip():
    r=report()
    rows=[filled(r),filled(r,10510501),dict(filled(r),final_attack='1500')]
    before=deepcopy((r,rows))
    raw=editor_bytes(r,rows,assume_independent_runs=True)
    data=json.loads(raw)
    assert len({e['label'] for e in data['experiments']})==3
    assert len({e['protocol']['setup_label'] for e in data['experiments']})==3
    w=StatisticalWorkbench(raw)
    assert w.plan['total_requested_runs']>0
    w.verify_record(json.dumps(w.plan).encode())
    assert w.recorded and (r,rows)==before and '987654321' not in raw.decode()


@pytest.mark.parametrize('count,independent,limit',[(0,True,200),(7,True,200),(1,False,200),(1,True,201),(1,1,200)])
def test_limits(count,independent,limit):
    r=report()
    with pytest.raises(ValueError):
        build_editor_input(r,[filled(r)]*count,assume_independent_runs=independent,max_runs=limit)
