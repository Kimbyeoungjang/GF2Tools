from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.profile import _rank_catalog,doll_combat_profile
from gfl2tool.services.doll_combat.skill_graph import (grade_auxiliary_references,inspect_doll_skill_graph,
    variant_difference,resource_field_evidence)
from gfl2tool.services.doll_combat.skill_graph_catalog import (GRADE_AUXILIARY_IDS,GRAPH_NODES,
    KEY_ROOT_SKILLS,MISSING_RAW_NODES,VARIANT_FIELD_CHANGES,GRAPH_SOURCE_SHA256)
from gfl2tool.services.doll_combat.skill_source_catalog import SOURCE_SHA256
from gfl2tool.services.doll_combat.skill_sources import replacement_references
from gfl2tool.services.combat_key_catalog import KEY_CATALOG
REV='1216453'

@pytest.mark.parametrize('did,rank',sorted(_rank_catalog()[0]))
def test_rank_auxiliary_scope_and_profile(did,rank):
    p=doll_combat_profile(revision=REV,doll_id=did,rank=rank)
    refs=grade_auxiliary_references(did,rank)
    assert p['grade_auxiliary_references']==refs
    assert tuple(r['reference_id'] for r in refs)==GRADE_AUXILIARY_IDS[did,rank]
    for r in refs:
        assert r['record_types'] and not r['runtime_activation_confirmed']
    for row in p['skills']:
        assert row['resource_field_evidence']==resource_field_evidence(did,rank,row['skill_id'])
        assert not row['resource_field_evidence']['cost_confirmed']
        assert not row['resource_field_evidence']['cooldown_confirmed']
    for r in p['skill_replacement_references']:
        assert r['direct_variant_differences']==[variant_difference(x['source_skill_id'],x['variant_skill_id']) for x in r['field10_links']]

@pytest.mark.parametrize('pair',sorted(VARIANT_FIELD_CHANGES))
def test_direct_variant_difference(pair):
    a,b=pair; result=variant_difference(a,b)
    assert result['source_skill_id']==a and result['variant_skill_id']==b
    assert not result['runtime_equivalence_confirmed']
    assert result['field17_commands_equal']==VARIANT_FIELD_CHANGES[pair][1]
    assert (17 not in result['differing_raw_fields'])==result['field17_commands_equal']
    if result['field17_commands_equal']:
        assert result['before_literal_pow_arguments']==result['after_literal_pow_arguments']

@pytest.mark.parametrize('kid',sorted(KEY_ROOT_SKILLS))
def test_key_graph_scope(kid):
    did=KEY_CATALOG[kid][3]
    g=inspect_doll_skill_graph(revision=REV,doll_id=did,rank=0,root_type='key',root_id=kid)
    assert g['nodes'][0]['reference_id']==KEY_ROOT_SKILLS[kid]
    assert all(r['depth']<=3 for r in g['nodes'])
    assert len({(r['record_type'],r['reference_id']) for r in g['nodes']})==len(g['nodes'])
    assert not g['runtime_activation_confirmed']


def test_makiatto_same_damage_operand_different_buff_graph():
    d=variant_difference(10340701,10340711)
    assert d['before_literal_pow_arguments']==d['after_literal_pow_arguments']==[1300]
    assert not d['field17_commands_equal']
    assert d['added_references']==[dict(field=17,target_type='buff',target_id=10340711,raw_tag=5,count=1)]
    g=inspect_doll_skill_graph(revision=REV,doll_id=1034,rank=1,root_type='replacement_variant',root_id=10340711)
    ids={(r['record_type'],r['reference_id']) for r in g['nodes']}
    assert {('buff',i) for i in (10340711,103407111,103407112,330101)}<=ids
    d=variant_difference(10340502,10340512)
    assert d['field17_commands_equal'] and d['before_literal_pow_arguments']==[1000]
    assert any(r['target_id']==103405121 for r in d['added_references'])
    assert any(r['target_id']==103405021 for r in d['removed_references'])


def test_spend_all_field34_is_not_total_cost():
    e=resource_field_evidence(1065,0,10650401)
    assert e['field34']==1 and e['reviewed_spend_all'] and e['field34_is_total_cost_disproved']
    assert not e['cost_confirmed']


def test_graph_types_depth_and_independent_results():
    kwargs=dict(revision=REV,doll_id=1034,rank=1,root_type='rank_auxiliary',root_id=103405022)
    a=inspect_doll_skill_graph(**kwargs,max_depth=0)
    assert len(a['nodes'])==2 and {r['record_type'] for r in a['nodes']}=={'skill','buff'}
    b=inspect_doll_skill_graph(**kwargs,max_depth=3)
    assert len(b['nodes'])>=2
    assert len({(r['record_type'],r['reference_id']) for r in b['nodes']})==len(b['nodes'])
    original_a=deepcopy(a)
    a['nodes'][0]['edges'].append({'synthetic':True})
    assert inspect_doll_skill_graph(**kwargs,max_depth=0)==original_a
    c=inspect_doll_skill_graph(**kwargs); original=deepcopy(c); c['nodes'].clear()
    assert inspect_doll_skill_graph(**kwargs)==original

@pytest.mark.parametrize('patch',[dict(doll_id=1021),dict(rank=0),dict(root_id=103405021),dict(root_id=True),dict(max_depth=4),dict(max_depth=True),dict(root_type='arbitrary'),dict(revision='wrong')])
def test_invalid_rank_auxiliary_root(patch):
    kwargs=dict(revision=REV,doll_id=1034,rank=1,root_type='rank_auxiliary',root_id=103405022)
    with pytest.raises(ValueError):inspect_doll_skill_graph(**(kwargs|patch))


def test_catalog_integrity_and_remove_edges():
    assert GRAPH_SOURCE_SHA256['BattleSkillData']==SOURCE_SHA256['BattleSkillData']
    assert set(GRADE_AUXILIARY_IDS)==set(_rank_catalog()[0])
    assert not (set(MISSING_RAW_NODES)&set(GRAPH_NODES))
    for (kind,sid),row in GRAPH_NODES.items():
        assert kind in ('skill','buff') and sid>0
        for f,j,k,i,t in row[0]:
            assert k in ('skill','buff') and i>0 and j>=0
    g=inspect_doll_skill_graph(revision=REV,doll_id=1022,rank=0,root_type='rank_skill',root_id=10220501)
    assert any(e['raw_tag']==6 and not e['traversable'] for n in g['nodes'] for e in n['edges'] if e['field']==17)
