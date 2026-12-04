from copy import deepcopy
from decimal import Decimal
from fractions import Fraction as F
from pathlib import Path
import os

import pytest
from gf2_account_import.account_panel import term, primary_projection, combine
from gfl2tool.services.panel_calculation import AccountPanel, VALIDATED_PANEL_REFERENCE
from gfl2tool.services.panel_part_baseline import build_context, prepare_panel_part_inputs, exact_decimal
from gfl2tool.services.part_allocation import allocate_parts, CRIT_EXPECTATION
from gfl2tool.services.joint_part_audit import compare_joint_parts
from test_calculated_panel import complete
from test_measured_part_baseline import scenario


def synthetic(*, core=0, ratio='0', base=420):
    p,i = scenario()
    s=complete(base=base, rate=ratio, core=core)
    m=s['panel']['private_results'][1]['metrics']
    m['crit_damage_pp']=combine({'doll':term(120,'model'),'parts':term(0,'observed')})
    m['crit_damage_pp']['unresolved_rules']=[]
    m['attack']=primary_projection({'doll':term(F(base)-20-F(core),'growth'), 'remolding':term(core,'growth'), 'parts':term(20,'observed')},
                                   {'doll':term(ratio,'rate'), 'remolding':term(0,'rate'), 'parts':term(0,'observed')},term(1,'emblem'))
    return p,i,s


def test_full_exact_base_and_no_double_count():
    p,i,s=synthetic()
    ctx=build_context(AccountPanel(s),i,1)
    assert ctx['calculated_panel']['attack']==421
    row=allocate_parts(p,i,[(1,60)],contexts={1:ctx})['rows'][0]
    assert row['calculated_basis'] and not row['measured_basis']
    assert row['before']==421 and row['after']==477
    assert row['rows'][0]['new_uid']=='d'
    for kw in ({'assume_calibration':True},{'include_other_models':True}):
        assert allocate_parts(p,i,[(1,60)],contexts={1:ctx},**kw)['skipped']


def test_exact_tie_not_rounded_but_fractional_core_stays_blocked():
    p,i,s=synthetic(base=421,ratio='0.5')
    panel=AccountPanel(s)
    assert panel.calculated_metric(1,'attack')['status']=='display_tie_unverified'
    ctx=build_context(panel,i,1)
    assert ctx['calculated_panel']['attack']==Decimal('424.105')
    _,_,s=synthetic(core=F(1,2))
    assert build_context(AccountPanel(s),i,1) is None


def test_part_mismatch_and_reference_rejected():
    p,i,s=synthetic()
    i['attachments_by_uid']['a']['packed_stats']+=1
    assert build_context(AccountPanel(s),i,1) is None
    s['reference_data']['sha256']='invalid'
    assert build_context(AccountPanel(s),i,1) is None
    with pytest.raises(ValueError): exact_decimal(F(1,3))


def test_current_archive_exact_scores_and_edit_rejection(tmp_path):
    path=os.environ.get('GF2_V35_TEST_ZIP')
    if not path: pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
    from gfl2tool.services.part_allocation import expected_crit_index
    with Repository(tmp_path/'test.db') as repo:
        import_user_csv_bundle(repo,Path(path))
        i=ImportedEquipmentStore(repo).load()
        order=[(r['doll_id'],r['level']) for r in repo.rows('dolls')]
        p,ctx=prepare_panel_part_inputs(repo,i,order)
        assert p['panel_reference_sha256']==VALIDATED_PANEL_REFERENCE
        assert ctx
        before=deepcopy(i)
        for obj in (0,CRIT_EXPECTATION):
            result=allocate_parts(p,i,order,objective=obj,contexts=ctx)
            assert result['rows']
            for row in result['rows']:
                vals=ctx[row['doll_id']]['calculated_panel']
                expected=vals['attack'] if obj==0 else expected_crit_index(vals['attack'],vals['crit_rate'],vals['crit_damage'])
                assert row['before']==expected and row['gain']>=0 and row['calculated_basis']
        assert i==before
        changed=deepcopy(i)
        next(iter(changed['attachments_by_uid'].values()))['part_id']+=1
        with pytest.raises(ValueError,match='불일치'): prepare_panel_part_inputs(repo,changed,order)
        from gfl2tool.services.equipment_planner import equipped_weapon, weapon_parts
        did,lv=next((did,lv) for did,lv in order if did in ctx and weapon_parts(i,equipped_weapon(i,did)[0]))
        assert not prepare_panel_part_inputs(repo,i,[(did,lv+1)])[1]
        from gfl2tool.services.formations import FormationService
        from gfl2tool.services.integrated_formation import preview_formation
        from gfl2tool.services.account_reference import empty_reference
        plan=FormationService(repo).create_shared('test',[{'position':1,'doll_id':did}])
        preview=preview_formation(repo,empty_reference(),i,plan,include_remoldings=False)
        assert preview['parts']['rows'][0]['calculated_basis']
        assert preview['audit']['ownership_replay']['part_slots_checked']>0
