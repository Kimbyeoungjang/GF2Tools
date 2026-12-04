from decimal import Decimal
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.skill_graph import inspect_doll_skill_graph, compare_variant_graph
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.summon_source_catalog import SUMMON_LINKS,SUMMON_RECORDS,DISPATCH_OPERANDS
from gfl2tool.services.doll_combat.summon_sources import observed_summon_component,node_summon_references,node_dispatch_references
from gfl2tool.services.doll_combat.skill_sources import replacement_references
from gfl2tool.services.doll_combat.profile import _rank_catalog
REV='1216453'
PAPASHA=dict(revision=REV,doll_id=1040,rank=0,root_type='rank_auxiliary',root_id=10400831,source_type='skill',source_id=10400831,summon_command_index=0,summon_model_id=10401,skill_id=10401101,attack_command_index=0,summon_attack='1000.125')
PAIRS=sorted({(d,r,x['source_skill_id'],x['variant_skill_id']) for d,r in _rank_catalog()[0] for row in replacement_references(d,r) for x in row['field10_links']})

@pytest.mark.parametrize('key',sorted(SUMMON_LINKS))
def test_summon_link(key):
    k,i,j=key; m=SUMMON_LINKS[key]
    assert GRAPH_NODES[k,i][2][j]==10
    rows=node_summon_references(k,i)
    row=next(x for x in rows if x['command_index']==j)
    assert row['summon_model_id']==m
    assert row['field2_skill_ids']==list(SUMMON_RECORDS[m][0])
    assert not row['activation_confirmed']
    for x in row['literal_attack_components']:
        assert x['skill_id'] in row['field2_skill_ids'] and x['raw_pow']>=0
    row['field2_skill_ids'].clear()
    assert next(x for x in node_summon_references(k,i) if x['command_index']==j)['field2_skill_ids']==list(SUMMON_RECORDS[m][0])

@pytest.mark.parametrize('key',sorted(DISPATCH_OPERANDS))
def test_dispatch_is_raw_only(key):
    k,i,j=key
    assert GRAPH_NODES[k,i][2][j]==24
    assert dict(command_index=j,raw_actor_operand=DISPATCH_OPERANDS[key],activation_confirmed=False) in node_dispatch_references(k,i)

@pytest.mark.parametrize('attack',['0','1000.125','1234.56789','999999999.01'])
def test_observed_papasha_nominal(attack):
    out=observed_summon_component(**(PAPASHA|dict(summon_attack=attack)))
    assert Fraction(out['nominal_attack_component'])==Fraction(attack)*Fraction(4,5)
    assert out['stability_arguments']==[dict(command_index=1,raw_value=3)]
    assert not out['runtime_activation_confirmed']

@pytest.mark.parametrize('patch',[dict(rank=6,root_id=10400836),dict(doll_id=1021),dict(summon_model_id=10402),dict(summon_command_index=True),dict(attack_command_index=1),dict(skill_id=10401199),dict(summon_attack='NaN'),dict(summon_attack=-1),dict(source_type='buff'),dict(source_id=10400836)])
def test_invalid_summon(patch):
    with pytest.raises(ValueError):observed_summon_component(**(PAPASHA|patch))

@pytest.mark.parametrize('did,rank,a,b',PAIRS)
def test_rank_bound_variant_closures(did,rank,a,b):
    out=compare_variant_graph(revision=REV,doll_id=did,rank=rank,source_skill_id=a,variant_skill_id=b)
    args=dict(revision=REV,doll_id=did,rank=rank)
    old=inspect_doll_skill_graph(**args,root_type='rank_skill',root_id=a)
    new=inspect_doll_skill_graph(**args,root_type='replacement_variant',root_id=b)
    def ids(rows):return {(n['record_type'],n['reference_id']) for n in rows}
    x=ids(old['nodes'])-{('skill',a)};y=ids(new['nodes'])-{('skill',b)}
    assert ids(out['added_reachable_nodes'])==y-x
    assert ids(out['removed_reachable_nodes'])==x-y
    assert ids(out['shared_reachable_nodes'])==x&y
    assert not out['runtime_equivalence_confirmed']


def test_makiatto_descendant_changes():
    out=compare_variant_graph(revision=REV,doll_id=1034,rank=1,source_skill_id=10340701,variant_skill_id=10340711)
    assert {10340711,103407111,103407112}<={n['reference_id'] for n in out['added_reachable_nodes'] if n['record_type']=='buff'}
    with pytest.raises(ValueError):compare_variant_graph(revision=REV,doll_id=1034,rank=0,source_skill_id=10340502,variant_skill_id=10340512)


def test_all_rank_reachable_literal_summons():
    from gfl2tool.services.doll_combat.skill_graph_catalog import GRADE_AUXILIARY_IDS
    examples={}
    for (did,rank),rows in _rank_catalog()[0].items():
        for kind,roots in [('rank_skill',[x['skill_id'] for x in rows]),('rank_auxiliary',GRADE_AUXILIARY_IDS[did,rank])]:
            for root in roots:
                args=dict(revision=REV,doll_id=did,rank=rank,root_type=kind,root_id=root)
                for node in inspect_doll_skill_graph(**args)['nodes']:
                    for ref in node['summon_references']:
                        for component in ref['literal_attack_components']:
                            key=(node['record_type'],node['reference_id'],ref['command_index'],ref['summon_model_id'],component['skill_id'],component['command_index'])
                            examples.setdefault(key,(args,component['raw_pow']))
    assert examples
    for (kind,sid,j,model,skill,command),(args,pow_raw) in examples.items():
        result=observed_summon_component(**args,source_type=kind,source_id=sid,summon_command_index=j,summon_model_id=model,skill_id=skill,attack_command_index=command,summon_attack='1234.567')
        assert Fraction(result['nominal_attack_component'])==Fraction('1234.567')*Fraction(pow_raw,1000)
    assert {k[3] for k in examples}=={10401,10402,10403,10404,10405,10406,10601,10602,10603,10770501,10770502,10770511,10770512,10840802,10840803,10840811}
