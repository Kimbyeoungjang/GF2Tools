from fractions import Fraction
from math import ceil
import pytest
from gf2_account_import import doll_stat_catalog as ds
from gf2_account_import.panel_references import read_static_csv
from gf2_account_import.weapon_property_catalog import panel_flat_value
from gfl2tool.services.account_reference import doll_level_stats, promotion_stats, empty_reference
from gfl2tool.services.equipment_planner import weapon_stats


def test_catalog_growth_and_class_shared_arithmetic():
    cat = ds.catalog()
    scales = read_static_csv()[5][0]
    p = empty_reference()
    p['source_table_version'] = '1212770'
    p['doll_base_properties'] = [{'id': d, 'class_group_id': m.class_group_id,
        'property_raw': {str(k): v for k,v in m.base.values}} for d,m in cat.models.items()]
    p['doll_level_rates'] = [{'id': level, 'property_raw': dict(zip(('2','5','3'), row[1]))} for level,row in scales.items()]
    p['doll_class_stages'] = [{'id': x.record_id, 'class_group_id': group, 'stage': stage,
        'level_cap': x.level_cap, 'property_id': x.property.property_id,
        'property_raw': {str(k):v for k,v in x.property.values}} for (group,stage),x in cat.classes.items()]
    for did,m in cat.models.items():
        for level, (_, rates) in scales.items():
            actual = doll_level_stats(p,did,level)
            assert actual is not None
            for stage in range(1,6):
                if level > ds.class_reference(did,stage).level_cap:
                    continue
                promo = promotion_stats(p,did,level,stage)
                assert promo is not None
                for name, code, rate in zip(('attack','defense','hp'),(2,5,3),rates):
                    additions = [ds.class_reference(did,s).property.value(code) or 0 for s in range(1,stage+1)]
                    expected = ceil(Fraction(m.base.value(code)*rate,1000)) + sum(additions)
                    assert ds.panel_growth_fixed(m.base.value(code),rate,additions) == expected
                    assert actual[name] + promo['fixed'][name] == expected


def test_reject_invalid_growth_input():
    p=empty_reference(); p.update(source_table_version='1212770',
        doll_base_properties=[{'id':1,'property_raw':{'2':1,'3':1,'5':1}}],
        weapon_models=[{'id':1,'property_raw':{'2':1}}],
        doll_level_rates=[{'id':1,'property_raw':{'2':1000,'3':1000,'5':1000}}],
        weapon_level_rates=[{'id':1,'property_raw':{'2':1000,'3':1000,'5':1000}}])
    assert doll_level_stats(p,1,1)['attack']==1
    assert weapon_stats(p,1,1)['fixed']['attack']==1
    for f in (doll_level_stats,weapon_stats):
        for level in (0,61,True,'1'):
            assert f(p,1,level) is None
        assert f(p,True,1) is None
    for section in ('doll_level_rates','weapon_level_rates'):
        p[section][0]['property_raw']['2']=0
    assert doll_level_stats(p,1,1) is None
    assert weapon_stats(p,1,1) is None
    with pytest.raises(ValueError):
        ds.panel_growth_fixed(2,1000,[-1])


def test_doll_rounding_precedes_class_addition():
    assert ds.panel_growth_fixed(47,4930,[4,7]) == panel_flat_value(47,4930)+11==243


@pytest.mark.parametrize('did,core,expected_doll,expected_core',[
    (1052,11,(827,504,1893),(252,217,679)),
    (1079,62,(767,494,1988),(231,210,714)),
])
def test_historical_level60_component_transcriptions(did,core,expected_doll,expected_core):
    # Historical screen transcriptions; no personal inventory data.
    from gf2_account_import.weapon_property_catalog import level_reference
    m=ds.model_reference(did)
    _,_,_,_,_,(scales,_,cores,_,_)=read_static_csv()
    got=tuple(ds.panel_growth_fixed(m.base.value(code),scales[60][1][i],
        (ds.class_reference(did,s).property.value(code) or 0 for s in range(1,6)))
        for i,code in enumerate((2,5,3)))
    assert got==expected_doll
    assert tuple(Fraction(v*r,1000) for v,r in zip(cores[core],level_reference(60)))==expected_core
