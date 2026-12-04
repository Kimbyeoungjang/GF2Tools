"""Snapshot-local inventory allocation, strict panel modes and paired replay."""
from copy import deepcopy
from decimal import Decimal
import json

import pytest

from gfl2tool.services.doll_combat.team_account_weapons import (
    account_weapon_pool, compare_account_weapons, enumerate_account_weapon_assignments)
from gfl2tool.services.doll_combat.team_loadout_compare import compare_team_loadouts
from test_team_account import equipped, synthetic
from test_integrated_search import account_input
from test_loadout_compare import example

REV='1216453'


def add_weapon(b,uid,rank=2,owner='0'):
    row=deepcopy(b.rows['weapons.csv'][0])
    row.update(uid=str(uid),rank=str(rank),equipped_doll_id=owner,
               owner_reference_status='no_link_observed' if owner=='0' else 'verified')
    b.rows['weapons.csv'].append(row)
    b.rows['weapon_slot_observations.csv'].extend(dict(weapon_uid=str(uid),wire_position=str(i),attachment_uid='0') for i in range(1,5))


def inventory(two=False,extras=1):
    b,_=equipped()
    b.archive_sha256='a'*64
    b.rows['weapons.csv'][0]['owner_reference_status']='verified'
    for r in b.rows['doll_key_values.csv']:
        if r['kind']=='expansion_keys':r['value']='0'
    for i in range(extras):add_weapon(b,987654322+i,rank=2 if i%2==0 else 3)
    ids=[1051]
    if two:
        ids.append(1022)
        other=synthetic(1022,0,None)
        other.rows['dolls.csv'][0]['weapon_uid']='987654322'
        b.rows['weapons.csv'][1].update(equipped_doll_id='1022',owner_reference_status='verified')
        # Explicitly empty core slots; the original fixture's core model is
        # not reused for this other doll.
        from gf2_account_import.doll_growth_catalog import core_models
        other.rows['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',core_model_id=str(core_models()[1022]),core_level='60')
        other.rows['doll_core_slots.csv']=[dict(doll_id='1022',slot=str(i),uid='0') for i in range(1,7)]
        for name,rows in other.rows.items():b.rows[name].extend(rows)
    return b,ids


def pool(b,ids):
    return account_weapon_pool(b,revision=REV,doll_ids=ids)


def args_for(b,ids):
    _,a=account_input()
    a['doll_ids']=ids
    a['confirm_equipment']=ids
    a['rounds'][0]['actions'][0]['events'][0]['hit_observations'].append(dict(event='team_equipment_hit',confirmed_no_overlap=True,state=dict(hp_permille=1000,out_of_turn=False,shielded=False,melee=False,nearby_allies_5=1)))
    return a


def variant(*pairs, panels=None):
    v=dict(id='alternative',assignments=[dict(doll_id=d,choice_id=c) for d,c in pairs])
    if panels is not None:v['panels']=panels
    return v


def compare(b,ids,v,mode='fixed',**kwargs):
    return compare_account_weapons(b,account=args_for(b,ids),pool_token=pool(b,ids)['pool_token'],variants=[v],confirmed_set_candidates=True,panel_mode=mode,**kwargs)


def replacement(attack=1200):
    return dict(unit_id=1,panel=dict(attack=attack,crit_rate=20,crit_damage=150),confirmed_no_overlap=True)


def test_pool_private_and_snapshot_bound():
    b,ids=inventory(); before=deepcopy(b.rows)
    out=pool(b,ids)
    assert out['baseline_ready'] and out['baseline']=={1051:1}
    assert [r['rank'] for r in out['choices']]==[1,2]
    assert [r['choice_id'] for r in out['choices']]==[1,2]
    assert '987654321' not in json.dumps(out) and '987654322' not in json.dumps(out)
    assert b.rows==before
    b.archive_sha256='b'*64
    assert pool(b,ids)['pool_token']!=out['pool_token']


@pytest.mark.parametrize('issue,reason',[('blank_owner','unassigned_state_unobserved'),('additional','additional_form_claim'),('missing_slot','attachment_positions_unobserved'),('bad_rank','weapon_rank_unresolved')])
def test_excluded_weapon(issue,reason):
    b,ids=inventory()
    if issue=='blank_owner':b.rows['weapons.csv'][1]['equipped_doll_id']=''
    if issue=='additional':b.rows['additional_doll_observations.csv']=[dict(doll_id='1051',weapon_uid='987654322')]
    if issue=='missing_slot':b.rows['weapon_slot_observations.csv'].pop()
    if issue=='bad_rank':b.rows['weapons.csv'][1]['rank_reference_status']='field_absent'
    out=pool(b,ids)
    assert out['excluded_counts']=={reason:1} and len(out['choices'])==1


def test_outside_owner_not_borrowed():
    b,ids=inventory(two=True)
    out=pool(b,ids[:1])
    assert out['excluded_counts']=={'outside_selection_or_unverified_owner':1}
    assert len(out['choices'])==1


def test_invalid_graph_blocks_pool():
    b,ids=inventory();b.rows['weapons.csv'][1]['equipped_doll_id']='1051'
    with pytest.raises(ValueError,match='소유 관계'):pool(b,ids)


def test_missing_archive_hash_blocks_pool():
    b,ids=inventory();b.archive_sha256=None
    with pytest.raises(ValueError,match='원본 해시'):pool(b,ids)


def test_fixed_and_explicit_panel_modes():
    b,ids=inventory();before=deepcopy(b.rows)
    fixed=compare(b,ids,variant((1051,2)))
    changed=compare(b,ids,variant((1051,2),panels=[replacement()]),mode='explicit')
    assert fixed['result']['status']==changed['result']['status']=='complete'
    assert fixed['allocations'][0]['unchanged_panel_dolls']==[1051]
    assert changed['allocations'][0]['unchanged_panel_dolls']==[]
    f=fixed['result']['variants'][1]['best_expected_damage'];c=changed['result']['variants'][1]['best_expected_damage']
    # Separate ceil on the normal/critical hit: 848 / 1272 and
    # 1018 / 1527, not a scaled already-rounded expectation.
    assert f==Decimal('932.8')
    assert c==Decimal('1119.8')
    assert b.rows==before
    assert '98765432' not in json.dumps(changed,default=str)


@pytest.mark.parametrize('mode,panels',[('fixed',[replacement()]),('explicit',None),('explicit',[dict(replacement(),confirmed_no_overlap=False)]),('explicit',[replacement(),replacement()]),('unknown',None)])
def test_modes_fail_closed(mode,panels):
    b,ids=inventory()
    with pytest.raises(ValueError):compare(b,ids,variant((1051,2),panels=panels),mode=mode)


def test_stale_token_and_unconfirmed_sets():
    b,ids=inventory(); a=args_for(b,ids)
    for token,confirmation in [('stale',True),(pool(b,ids)['pool_token'],False)]:
        with pytest.raises(ValueError):compare_account_weapons(b,account=a,pool_token=token,variants=[variant((1051,2))],confirmed_set_candidates=confirmation,panel_mode='fixed')


@pytest.mark.parametrize('pairs',[((1051,2),(1022,2)),((1051,1),(1051,2)),((1051,2),),((1051,1),(1022,2)),((1051,99),(1022,1))])
def test_invalid_whole_assignment(pairs):
    b,ids=inventory(two=True)
    with pytest.raises(ValueError):compare(b,ids,variant(*pairs))


def test_two_doll_swap_and_injective_enumeration():
    b,ids=inventory(two=True,extras=2)
    p=pool(b,ids);assert p['baseline']=={1051:1,1022:2}
    options=[dict(doll_id=d,choice_ids=[1,2,3]) for d in ids]
    out=enumerate_account_weapon_assignments(b,revision=REV,doll_ids=ids,pool_token=p['pool_token'],choices_by_doll=options)
    assert len(out['variants'])==5
    pairs=[tuple(r['choice_id'] for r in v['assignments']) for v in out['variants']]
    assert set(pairs)=={(1,3),(2,1),(2,3),(3,1),(3,2)}
    comparison=compare(b,ids,variant((1051,2),(1022,1)))
    assert comparison['result']['status']=='complete'
    assert comparison['allocations'][0]['assignments']=={1051:2,1022:1}


def test_enumeration_limit_no_partial():
    b,ids=inventory(two=True,extras=4)
    options=[dict(doll_id=d,choice_ids=[1,2,3,4,5]) for d in ids]
    with pytest.raises(ValueError,match='최대 8개'):
        enumerate_account_weapon_assignments(b,revision=REV,doll_ids=ids,pool_token=pool(b,ids)['pool_token'],choices_by_doll=options)


def test_panel_only_difference_and_replay():
    a=example();base=next(e for e in a['scenario']['events'] if e['event']=='team_equipment_loadout')
    a['variants']=[dict(id='panel',loadouts=[{k:base[k] for k in ('unit_id','weapon_skill_id','set_skill_id','rolled_option_ids')}],panels=[replacement()])]
    before=deepcopy(a)
    out=compare_team_loadouts(**a)
    assert a==before and out['status']=='complete' and out['explicit_panel_units']==[1]
    assert out['variants'][1]['best_expected_damage']>out['variants'][0]['best_expected_damage']
    from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
    replay=replay_team_sequence(**{k:v for k,v in a['scenario'].items() if k not in ('rounds','events')},events=out['variants'][1]['best_replay_events'])
    assert sum(h['after']['expected_damage'] for h in replay['hits'])==out['variants'][1]['best_expected_damage']


def test_inconsistent_original_panel_rejected():
    a=example();a['scenario']['rounds'][1]['actions'][0]['events'][0]['hit']['panel']['attack']=1111
    a['variants'][0]['panels']=[replacement()]
    with pytest.raises(ValueError,match='초기 타격 패널'):compare_team_loadouts(**a)


def test_cli_pool_and_plans(tmp_path,monkeypatch,capsys):
    from gfl2tool.cli import main
    import gfl2tool.services.account_reference_bridge as bridge
    b,ids=inventory();monkeypatch.setattr(bridge,'read_application_session',lambda path,include_bundle: ({},b))
    path=tmp_path/'input.json';path.write_text(json.dumps(dict(revision=REV,doll_ids=ids)))
    main(['combat-team-account-weapon-pool',str(path),'--bundle','synthetic.zip'])
    result=json.loads(capsys.readouterr().out);assert result['baseline_ready']
    path.write_text(json.dumps(dict(revision=REV,doll_ids=ids,pool_token=result['pool_token'],choices_by_doll=[dict(doll_id=1051,choice_ids=[1,2])])))
    main(['combat-team-account-weapon-plans',str(path),'--bundle','synthetic.zip'])
    assert json.loads(capsys.readouterr().out)['variants'][0]['assignments']==[dict(doll_id=1051,choice_id=2)]


def calculated_fixture():
    from gf2_account_import.account_panel import term, primary_projection, combine
    from test_calculated_panel import complete
    b,ids=inventory()
    for row,level in zip(b.rows['weapons.csv'],(1,60),strict=True):
        row.update(level=str(level),level_reference_status='within_observed_positive_range')
    p=pool(b,ids)
    old=p['choices'][0]['weapon_panel_vector']
    assert old is not None and p['choices'][1]['weapon_panel_vector'] is not None
    assert p['choices'][0]['part_panel_vector']==['0']*4
    session=complete()
    metrics={}
    metrics['attack']=primary_projection(
        dict(doll=term(1000,'growth'),weapon=term(old[0],'weapon'),parts=term(0,'parts'),remolding=term(0,'core')),
        dict(doll=term(10,'growth'),weapon=term(old[1],'weapon'),parts=term(0,'parts'),remolding=term(0,'core')),term(3,'emblem'))
    for i,name,value in ((2,'crit_pp',20),(3,'crit_damage_pp',150)):
        metrics[name]=combine(dict(doll=term(value,'doll'),weapon=term(old[i],'weapon'),parts=term(0,'parts')))
        metrics[name]['unresolved_rules']=[]
    session['panel']['private_results']={1051:dict(metrics=metrics)}
    a=args_for(b,ids)
    a.update(account_panel_doll_ids=ids,confirmed_account_panel_no_overlap=True,panel_session=session)
    a['rounds'][0]['actions'][0]['events'][0]['hit']['panel']=None
    return b,ids,a,p


def test_calculated_weapon_panel_rebases_exactly():
    from fractions import Fraction as F
    b,ids,a,p=calculated_fixture()
    before=deepcopy(a)
    r=compare_account_weapons(b,account=a,pool_token=p['pool_token'],variants=[variant((1051,2))],confirmed_set_candidates=True,panel_mode='calculated')
    assert a==before and r['result']['status']=='complete'
    expected=p['choices'][1]['weapon_panel_vector']
    attack=(1000+F(expected[0]))*(1+(10+F(expected[1]))/100)+3
    hit=next(e['hit'] for e in r['result']['variants'][1]['best_replay_events'] if e['event']=='confirmed_hit')
    assert F(hit['panel']['attack'])==attack
    assert F(hit['panel']['crit_rate'])==20+F(expected[2])
    assert F(hit['panel']['crit_damage'])==150+F(expected[3])
    assert r['panel_coverage'][0]['status']=='calculated_not_game_verified'
    assert r['result']['variants'][1]['best_expected_damage']>r['result']['variants'][0]['best_expected_damage']


@pytest.mark.parametrize('bad',['new_level','old_component','stale','manual_panel','missing_selection','missing_part_affix'])
def test_calculated_panel_rejects_unverified_inputs(bad):
    from gf2_account_import.account_panel import term
    b,ids,a,p=calculated_fixture()
    v=variant((1051,2))
    if bad=='new_level':b.rows['weapons.csv'][1]['level_reference_status']='field_absent'
    elif bad=='old_component':a['panel_session']['panel']['private_results'][1051]['metrics']['attack']['base']['terms']['weapon']=term(999,'mismatch')
    elif bad=='stale':a['panel_session']['bundle_sha256']='b'*64
    elif bad=='manual_panel':v['panels']=[replacement()]
    elif bad=='missing_selection':a['account_panel_doll_ids']=[]
    elif bad=='missing_part_affix':
        from gfl2tool.services.doll_combat.team_account import bundled_compatibility
        c=bundled_compatibility();wt=c['dolls']['1051']
        model=next(k for k,v in c['parts'].items() if c['types'].get(str(v[0]),[])[:2]==[wt,2])
        b.rows['weapon_slot_observations.csv'][4]['attachment_uid']='987650001'
        b.rows['attachments.csv'].append(dict(uid='987650001',part_id=model,weapon_uid='987654322',upgrade_reference_status='field_absent',upgrade_level_candidate=''))
    with pytest.raises(ValueError):compare_account_weapons(b,account=a,pool_token=p['pool_token'],variants=[v],confirmed_set_candidates=True,panel_mode='calculated')


def test_weapon_keeps_its_attachment_set_and_exact_zero_vector():
    from pathlib import Path
    from gf2_account_import.account_semantics import set_catalog
    from gf2_account_import.reference_data import load_index,use_snapshot
    from gfl2tool.services.doll_combat import team_account as ta
    b,ids=inventory(); rows=b.rows
    c=ta.bundled_compatibility();wt=c['dolls']['1051']
    snap=load_index(Path(ta.__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json')
    with use_snapshot(snap):
        models,effects=set_catalog()
        for i,slot in enumerate((12,2,1,3),1):
            model=next(k for k,v in c['parts'].items() if c['types'].get(str(v[0]),[])[:2]==[wt,slot]
                       and int(k) in models and (slot==2 or 1 in models[int(k)][1]))
            uid=str(987650000+i)
            rows['weapon_slot_observations.csv'][i+3]['attachment_uid']=uid
            rows['attachments.csv'].append(dict(uid=uid,part_id=model,weapon_uid='987654322',
                upgrade_reference_status='field_absent' if slot==2 else 'catalog_consistent_candidate',
                upgrade_level_candidate='' if slot==2 else '1',affix_reference_status='explicit_zero',affix_count='0'))
    result=pool(b,ids)
    assert result['choices'][0]['set_skill_id']==0
    assert result['choices'][1]['set_skill_id']==effects[1][1]
    assert result['choices'][1]['part_panel_vector']==['0']*4


def test_calculated_panel_rebases_calibrated_attachment_options():
    from fractions import Fraction as F
    from gfl2tool.services.doll_combat.team_account import bundled_compatibility
    from test_normalized_part_scoring import option,parent
    b,ids,a,p=calculated_fixture()
    c=bundled_compatibility();wt=c['dolls']['1051']
    model=next(k for k,v in c['parts'].items() if c['types'].get(str(v[0]),[])[:2]==[wt,2])
    uid='987650001'
    b.rows['weapon_slot_observations.csv'][4]['attachment_uid']=uid
    opts=[option(1,19,1800,uid=uid),option(9,40,700,2,uid=uid),option(10,50,1400,3,uid=uid),option(29,38,1100,4,uid=uid)]
    part=parent(*opts,uid=uid)
    part.pop('normalized_affixes')
    b.rows['attachments.csv'].append(dict(part,uid=uid,part_id=model,weapon_uid='987654322',upgrade_reference_status='field_absent',upgrade_level_candidate=''))
    b.rows['attachment_affixes.csv']=opts
    p=pool(b,ids)
    new=p['choices'][1]
    assert list(map(F,new['part_panel_vector']))==[54,8,F('6.8'),12]
    r=compare_account_weapons(b,account=a,pool_token=p['pool_token'],variants=[variant((1051,2))],confirmed_set_candidates=True,panel_mode='calculated')
    assert r['result']['status']=='complete'
    w=list(map(F,new['weapon_panel_vector']))
    h=next(e['hit'] for e in r['result']['variants'][1]['best_replay_events'] if e['event']=='confirmed_hit')
    assert F(h['panel']['attack'])==(1000+w[0]+54)*(1+(10+w[1]+8)/100)+3
    assert F(h['panel']['crit_rate'])==20+w[2]+F('6.8')
    assert F(h['panel']['crit_damage'])==150+w[3]+12


def test_cli_compare(tmp_path,monkeypatch,capsys):
    from gfl2tool.cli import main
    import gfl2tool.services.account_reference_bridge as bridge
    b,ids,a,p=calculated_fixture()
    session=a.pop('panel_session')
    monkeypatch.setattr(bridge,'read_application_session',lambda path,include_bundle: (session,b))
    path=tmp_path/'input.json'
    path.write_text(json.dumps(dict(account=a,pool_token=p['pool_token'],variants=[variant((1051,2))],confirmed_set_candidates=True,panel_mode='calculated')))
    main(['combat-team-account-weapon-compare',str(path),'--bundle','synthetic.zip'])
    result=json.loads(capsys.readouterr().out)
    assert result['result']['status']=='complete' and result['panel_mode']=='calculated'
