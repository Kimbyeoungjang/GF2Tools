"""Cross-doll variant cast contract, independent resource and damage oracles."""
from copy import deepcopy
from fractions import Fraction as F
from math import ceil
import pytest

from gfl2tool.services.doll_combat.variant_casts import validate_variant_cast
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.profile import _rank_catalog, reviewed_cast_skills
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.team_resources import DEDICATED
from test_skill_sources import _variant_pairs, REV
from test_team_survival import m, start, run
from test_team_resources import init, cast, h, link, receipt
from test_batch_search import single, round_plan


CASES = [x for x in _variant_pairs() if x[0] not in DEDICATED and
         x[3] in reviewed_cast_skills(BY_DOLL[x[0]]) and
         any(r['skill_id']==x[3] and 1<=r['position']<=4 for r in _rank_catalog()[0][x[0],x[1]])]


def replace(rank, record, source, variant):
    return dict(selection=dict(rank=rank,skill_id=variant,source_skill_id=source,
        replacement_record_id=record,replacement_confirmed=True),confirmed_shared_cooldown_slot=True)


def stream(did=1001,rank=0,record=100105,source=10010501,variant=10010511):
    replacement=replace(rank,record,source,variant)
    c=cast(3,1,source,spent=1,cooldown=2)
    c['receipt']['replacement']=replacement
    attack=h(4,1,variant,rank,source_skill_id=source,replacement_record_id=record,replacement_confirmed=True)
    return [init(1,1,[(source,0)],points=4),start(2),c,attack,link(5,1,3,[4])]


@pytest.mark.parametrize('did,rank,record,source,variant,raw_before,raw_after',CASES)
def test_variant_resource_and_direct_damage(did,rank,record,source,variant,raw_before,raw_after):
    es=stream(did,rank,record,source,variant)
    original=deepcopy(es)
    result=run(es,[m(1,did,rank)])
    value=F(4,5)*ceil(raw_after)+F(1,5)*ceil(F(raw_after)*F(3,2))
    assert F(result['expected_total']['after'])==value
    assert result['hits'][0]['replacement_reference']==es[3]['hit']['selection']
    assert result['team_resource_states'][1]['remaining_points']==3
    assert result['team_resource_states'][1]['cooldowns']==[dict(skill_id=source,remaining=2)]
    assert result['team_resource_hit_links'][3]['cast_hit_ids']==[4]
    trace=result['team_resource_states'][1]['events'][0]['skill_receipt']['replacement']
    assert trace['resource_slot_skill_id']==source and not trace['complete_skill_confirmed']
    assert es==original


@pytest.mark.parametrize('did,rank,record,source,variant,raw_before,raw_after',CASES)
def test_variant_single_round_search(did,rank,record,source,variant,raw_before,raw_after):
    es=stream(did,rank,record,source,variant)
    args=single(did,rank,source,[dict(event='confirmed_hit',hit=es[3]['hit']),dict(event='team_resource_cast_hits')])
    args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    result=search_team_orders(**args)
    assert result['ranked_orders']==1
    assert F(result['branches'][0]['modeled_delta']['after'])==F(4,5)*ceil(raw_after)+F(1,5)*ceil(F(raw_after)*F(3,2))


def test_multiround_base_and_variant_share_explicit_cooldown():
    es=stream()
    args=single(1001,0,10010501,[dict(event='confirmed_hit',hit=es[3]['hit']),dict(event='team_resource_cast_hits')])
    a=args.pop('actions')[0]
    args.pop('action_count')
    a['candidate']['replacement']=es[2]['receipt']['replacement']
    a['candidate']['cooldown_on_use']=1
    b=deepcopy(a)
    b['id']='base'
    b['candidate'].pop('replacement')
    b['events'][0]['hit']['selection']=dict(rank=0,skill_id=10010501)
    args['rounds']=[round_plan([a]),round_plan([b])]
    assert search_team_rounds(**args)['ranked_orders']==0
    args['rounds'][1]['before']=[dict(event='cooldown_tick',unit_id=1,skill_id=10010501)]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==1
    assert out['branches'][-1]['snapshot']['resources'][1]['points']==2


@pytest.mark.parametrize('bad',['slot','rank','record','unconfirmed','original_hit','wrong_variant','ordinary_cast','extra_hit','missing_link_hit','inherit_gain','inherit_reduction','inherit_outcome'])
def test_variant_rejects_conflicting_or_inherited_receipts(bad):
    es=stream()
    r=es[2]['receipt']['replacement']
    if bad=='slot': r['confirmed_shared_cooldown_slot']=False
    elif bad=='rank': r['selection']['rank']=1
    elif bad=='record': r['selection']['replacement_record_id']=5
    elif bad=='unconfirmed': r['selection']['replacement_confirmed']=False
    elif bad=='original_hit': es[3]['hit']['selection']=dict(rank=0,skill_id=10010501)
    elif bad=='wrong_variant': es[3]['hit']['selection']['skill_id']=10010512
    elif bad=='ordinary_cast': es[2]['receipt'].pop('replacement')
    elif bad=='extra_hit': es.append(dict(es[3],occurrence=6))
    elif bad=='missing_link_hit': es.insert(4,dict(es[3],occurrence=5)); es[5]['occurrence']=6
    else:
        kinds={'inherit_gain':'confirmed_skill_cast_gain','inherit_reduction':'confirmed_skill_reduction','inherit_outcome':'confirmed_skill_outcome'}
        es.append(receipt(6,1,kinds[bad],skill_id=10010501,cast_occurrence=3,evidence=True))
    with pytest.raises(ValueError): run(es,[m(1,1001)])


def test_partial_variant_flag_in_dummy_ledger():
    from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL
    es=stream()
    result=replay_damage_ledger(revision=REV,members=[m(1,1001)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    assert 'replacement_skill_partial_component' in result['coverage_flags']
    assert not result['full_battle_confirmed']


def test_variant_template_requires_hit_link_and_explicit_selection():
    es=stream()
    args=single(1001,0,10010501,[dict(event='confirmed_hit',hit=es[3]['hit'])])
    args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    with pytest.raises(ValueError): search_team_orders(**args)
    args['actions'][0]['events'].append(dict(event='team_resource_cast_hits'))
    args['actions'][0]['events'][0]['hit']['selection']=dict(rank=0,skill_id=10010501)
    with pytest.raises(ValueError): search_team_orders(**args)


def test_partial_variant_without_hit_still_flagged():
    from gfl2tool.services.doll_combat.team_sequence import SEQUENCE_MODEL
    es=stream()[:3]
    result=replay_damage_ledger(revision=REV,members=[m(1,1001)],model=SEQUENCE_MODEL,tololo_initial=[],events=es)
    assert 'replacement_skill_partial_component' in result['coverage_flags']


def test_variant_blocks_combined_callback_objective():
    es=stream()
    args=single(1001,0,10010501,[dict(event='confirmed_hit',hit=es[3]['hit']),dict(event='team_resource_cast_hits')])
    a=args.pop('actions')[0]
    args.pop('action_count')
    a['candidate']['replacement']=es[2]['receipt']['replacement']
    args['rounds']=[round_plan([a])]
    out=search_team_rounds(**args,collect_callback_objective=True)
    assert out['ranked_orders']==1 and out['callback_objective']['status']=='incomplete'


@pytest.mark.parametrize('did,rank,record,source,variant,raw_before,raw_after',CASES)
def test_variant_stability_uses_actual_command(did,rank,record,source,variant,raw_before,raw_after):
    from gfl2tool.services.doll_combat.skill_graph_catalog import SKILL_OPCODE2_OPERANDS
    from test_team_stability import gauge,loss
    es=stream(did,rank,record,source,variant)
    es.insert(3,gauge(4)); es[4]['occurrence']=5; es[5].update(occurrence=7,cast_hit_ids=[5])
    (command,raw),=SKILL_OPCODE2_OPERANDS[variant]
    es.insert(5,loss(6,trigger_hit=5,command_index=command,current_after=4))
    out=run(es,[m(1,did,rank)])
    rec=out['stability_receipts'][0]['nominal_receipt']
    assert rec['source_skill_id']==variant and rec['replaced_skill_id']==source
    assert rec['raw_value']==raw and not rec['automatic_rule_confirmed']
    assert out['stability_states'][99]['current']==4
    assert out['team_resource_hit_links'][3]['cast_hit_ids']==[5]
    with pytest.raises(ValueError,match='실제 안정 명령'):
        run(es[:5]+[dict(es[5],command_index=command+1)]+es[6:],[m(1,did,rank)])


def test_variant_search_does_not_use_original_opcode_index():
    from test_team_stability import gauge
    # Krolik's variant shifts opcode2 from index 4 to 5.
    es=stream(1001,0,100107,10010701,10010711)
    args=single(1001,0,10010701,[dict(event='confirmed_hit',hit=es[3]['hit'],hit_observations=[dict(event='stability_hit',command_index=5,current_after=6,broken_after=False)]),dict(event='team_resource_cast_hits')],extra=[gauge(3)])
    args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    out=search_team_orders(**args)
    assert out['ranked_orders']==1
    assert out['branches'][0]['snapshot']['stability_states'][99]['current']==6
    args['actions'][0]['events'][0]['hit_observations'][0]['command_index']=4
    assert search_team_orders(**args)['ranked_orders']==0
