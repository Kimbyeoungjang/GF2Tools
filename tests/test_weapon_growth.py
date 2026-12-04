from fractions import Fraction

import pytest
from gf2_account_import import weapon_property_catalog as wp
from gf2_account_import.panel_references import read_static_csv
from gf2_account_import.weapon_growth_catalog import limits
from gf2_account_import.reference_data import current
from gfl2tool.services.formation_loadouts import FormationLoadouts


@pytest.mark.parametrize('model,level,expected,old', [
    (11047,1,47,47), (11047,46,232,231), (11044,60,369,371),
])
def test_transcribed_weapon_screen(model,level,expected,old):
    # Historical screen transcriptions, not fresh screenshots.
    base=next(p.value_units for p in wp.base_properties(model) if p.field_code==2)
    assert wp.panel_flat_value(base,wp.panel_level_reference(level)[0])==expected
    assert wp.panel_flat_value(base,wp.level_reference(level)[0])==old
    engine=FormationLoadouts.__new__(FormationLoadouts)
    engine.snapshot=current()
    engine.weapons={'w':dict(item_id=str(model),level=str(level),rank='1',
        level_reference_status='within_observed_positive_range',rank_reference_status='within_observed_positive_range')}
    result=engine.contributions({'weapon':'w','parts':{},'keys':[]})['weapon']
    assert result[2]==Fraction(expected)
    assert result[29]==15


def test_all_legal_weapon_levels_share_panel_coefficients():
    scales=read_static_csv()[5][0]
    engine=FormationLoadouts.__new__(FormationLoadouts)
    engine.snapshot=current()
    for model,(cap,rankcap) in limits().items():
        raw={p.field_code:p.value_units for p in wp.base_properties(model)}
        for level in range(1,cap+1):
            engine.weapons={'w':dict(item_id=str(model),level=str(level),rank=str(rankcap),
                level_reference_status='within_observed_positive_range',rank_reference_status='within_observed_positive_range')}
            result=engine.contributions({'weapon':'w','parts':{},'keys':[]})['weapon']
            assert wp.panel_level_reference(level)==scales[level][1]
            for i,f in enumerate((2,5,3)):
                assert result[f]==-(-raw.get(f,0)*scales[level][1][i]//1000)
            for f in (29,32,30,9,10):
                assert result[f]==Fraction(raw.get(f,0),10)


def test_independent_core_growth_and_invalid_level():
    assert wp.level_reference(60)==(7000,7000,7000)
    assert wp.panel_level_reference(60)==(6950,6950,6950)
    for x in (0,61,None,True,'46'):
        assert wp.panel_level_reference(x) is None
    for base,factor in ((-1,1000),(1,0),(True,1000),(1,1.1)):
        with pytest.raises(ValueError):
            wp.panel_flat_value(base,factor)
