from decimal import Decimal
from copy import deepcopy
import pytest
from gfl2tool.services.part_allocation import allocate_parts, ATTACK_ESTIMATE, CRIT_EXPECTATION
from gfl2tool.services.joint_part_audit import compare_joint_parts
from test_part_allocation import fixture
from test_normalized_part_scoring import option, parent


def scenario(code=1):
    p, i, part = fixture()
    for d in p['doll_base_properties']:
        d['property_raw'].update({'9':300,'10':1500})
    i['attachments_by_uid'] = {
        '1': {**part(0,0,81,11), **parent(option(code,50,None), observed=False)},
        '2': part(0,0,81,12),
        '3': part(40,0,model=12),
        '4': part(0,190,model=12),
        '5': part(1,0,82,11),
    }
    return p,i


def test_flat_unknown_reverses_attack_choice():
    p,i=scenario()
    # At zero missing flat, +40 wins over +19%; at +100, +19% wins.
    assert Decimal(240) > Decimal(200)*Decimal('1.19')
    assert Decimal(340) < Decimal(300)*Decimal('1.19')
    before=deepcopy(i)
    out=allocate_parts(p,i,[(1,60),(2,60)])
    assert [r['doll_id'] for r in out['skipped']]==[1]
    assert [r['doll_id'] for r in out['rows']]==[2]
    assert i==before
    # Provide the observed calibration (100%). The known 100 flat now matters.
    i['attachments_by_uid']['1'].update(parent(option(1,50,1000)))
    out=allocate_parts(p,i,[(1,60)])['rows'][0]
    assert out['rows'][1]['new_uid']=='4'
    assert out['before']==300 and out['after']==357


@pytest.mark.parametrize('objective',[ATTACK_ESTIMATE,CRIT_EXPECTATION])
def test_joint_oracle_cannot_certify_unknown_baseline(objective):
    p,i=scenario()
    out=compare_joint_parts(p,i,[(1,60),(2,60)],objective=objective)
    assert out['status']=='skipped'
    assert '미확인' in out['reason']
    out=allocate_parts(p,i,[(1,60)],objective=objective)
    assert not out['rows'] and out['skipped']


def test_unknown_unrelated_crit_does_not_block_attack():
    p,i=scenario(9)
    out=allocate_parts(p,i,[(1,60)],objective=ATTACK_ESTIMATE)
    assert not out['skipped'] and out['rows'][0]['rows'][1]['new_uid']=='3'
    assert allocate_parts(p,i,[(1,60)],objective=CRIT_EXPECTATION)['skipped']


def test_linear_frozen_slot_does_not_prevent_known_gain():
    p,i=scenario()
    out=allocate_parts(p,i,[(1,60)],objective=1)['rows'][0]
    assert out['frozen_slots']==1
    assert out['rows'][0]['new_uid']=='1'
    assert out['rows'][1]['new_uid']=='3' and out['gain']==40
