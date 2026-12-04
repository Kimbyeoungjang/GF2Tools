"""Joint owned equipment, set rebuilding, exact panel, and exhaustive slot plans."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import json

import pytest

from gf2_account_import.account_semantics import set_catalog
from gf2_account_import.reference_data import load_index, use_snapshot
from gfl2tool.services.doll_combat import team_account as ta
from gfl2tool.services.doll_combat.team_account_parts import (
    account_part_pool, compare_account_parts, enumerate_account_part_assignments)
from test_owned_weapons import REV, inventory, args_for, calculated_fixture
from test_normalized_part_scoring import option, parent


def model(slot, effect=None):
    c=ta.bundled_compatibility();wt=c['dolls']['1051']
    snap=load_index(Path(ta.__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json')
    with use_snapshot(snap):
        models,_=set_catalog()
        return next(k for k,v in c['parts'].items() if c['types'].get(str(v[0]),[])[:2]==[wt,slot]
                    and (effect is None or int(k) in models and effect in models[int(k)][1]))


def add_part(b,n,slot,owner='0',position=None,calibrated=False,effect=None):
    uid=str(987650000+n)
    row=dict(uid=uid,part_id=model(slot,effect),weapon_uid=owner,
             upgrade_reference_status='field_absent' if effect is None else 'catalog_consistent_candidate',
             upgrade_level_candidate='' if effect is None else '1',affix_reference_status='explicit_zero',affix_count='0')
    if calibrated:
        opts=[option(1,19,1800,uid=uid),option(9,40,700,2,uid=uid),option(10,50,1400,3,uid=uid),option(29,38,1100,4,uid=uid)]
        values=parent(*opts,uid=uid);values.pop('normalized_affixes')
        row.update(values,uid=uid)
        b.rows.setdefault('attachment_affixes.csv',[]).extend(opts)
    b.rows['attachments.csv'].append(row)
    if position is not None:
        next(r for r in b.rows['weapon_slot_observations.csv'] if r['weapon_uid']==owner and int(r['wire_position'])==position)['attachment_uid']=uid
    return uid


def pool(b,ids):
    return account_part_pool(b,revision=REV,doll_ids=ids)


def plan(p,changes,weapon=None):
    r=deepcopy(p['baseline'])
    for d,s,c in changes:
        next(x for x in next(x for x in r if x['doll_id']==d)['parts'] if x['slot_type']==s)['choice_id']=c
    if weapon is not None:
        r[0]['weapon_choice_id']=weapon
    return dict(id='candidate',assignments=r)


def compare(b,ids,p,v,a=None,mode='fixed',**kwargs):
    return compare_account_parts(b,account=a or args_for(b,ids),pool_token=p['pool_token'],variants=[v],confirmed_set_candidates=True,panel_mode=mode,**kwargs)


def test_part_pool_local_choices_and_observed_owner():
    b,ids=inventory();add_part(b,1,2);add_part(b,2,2,owner='');add_part(b,3,2,'987654322',1)
    before=deepcopy(b.rows);p=pool(b,ids)
    assert len(p['part_choices'])==2 and p['excluded_counts']=={'outside_or_unobserved_owner':1}
    assert p['part_choices'][1]['current_weapon_choice_id']==2
    assert b.rows==before and '98765' not in json.dumps(p)
    b.archive_sha256='b'*64;assert pool(b,ids)['pool_token']!=p['pool_token']


def test_calculated_independent_attachment_and_joint_weapon():
    b,ids,a,_=calculated_fixture();add_part(b,1,2,calibrated=True);p=pool(b,ids)
    original=deepcopy(b.rows)
    assert list(map(Fraction,p['part_choices'][0]['panel_vector']))==[54,8,Fraction('6.8'),12]
    for weapon in (1,2):
        v=plan(p,[(1051,2,1)],weapon)
        result=compare(b,ids,p,v,a,mode='calculated')['result']
        assert result['status']=='complete'
        w=list(map(Fraction,p['weapon_choices'][weapon-1]['weapon_panel_vector']))
        h=next(e['hit'] for e in result['variants'][1]['best_replay_events'] if e['event']=='confirmed_hit')
        assert Fraction(h['panel']['attack'])==(1000+w[0]+54)*(1+(10+w[1]+8)/100)+3
        assert Fraction(h['panel']['crit_rate'])==20+w[2]+Fraction('6.8')
        assert Fraction(h['panel']['crit_damage'])==150+w[3]+12
        assert result['variants'][1]['best_expected_damage']>result['variants'][0]['best_expected_damage']
    assert b.rows==original


def test_rebuild_three_piece_set_and_exclude_muzzle():
    b,ids=inventory()
    for i,s in enumerate((1,3,12),1):add_part(b,i,s,effect=1)
    add_part(b,4,2)
    p=pool(b,ids)
    v=plan(p,[(1051,s,i) for i,s in enumerate((1,3,12,2),1)])
    # Shared conditions permits additional known set fields, but the
    # result still requires complete observed hit eligibility.
    a=args_for(b,ids)
    a['rounds'][0]['actions'][0]['events'][0]['hit_observations'][1]['state'].update(ultimate_hit=False,ultimate_stacks=0)
    result=compare(b,ids,p,v,a,shared_conditions=True)
    assert result['allocations'][0]['set_candidates'][1051]>0
    assert result['result']['status']=='complete'


@pytest.mark.parametrize('bad',['wrong_slot','missing_slot','duplicate_slot','unknown_part','same','stale','boolean','unverified_set'])
def test_invalid_part_assignments(bad):
    b,ids=inventory();add_part(b,1,2);p=pool(b,ids);v=plan(p,[(1051,2,1)],2)
    if bad=='wrong_slot':v=plan(p,[(1051,1,1)],2)
    elif bad=='missing_slot':v['assignments'][0]['parts'].pop()
    elif bad=='duplicate_slot':v['assignments'][0]['parts'][0]=deepcopy(v['assignments'][0]['parts'][1])
    elif bad=='unknown_part':v=plan(p,[(1051,2,2)],2)
    elif bad=='same':v=plan(p,[])
    elif bad=='stale':b.archive_sha256='b'*64
    elif bad=='boolean':v=plan(p,[(1051,2,True)],2)
    elif bad=='unverified_set':
        add_part(b,2,1,effect=1);b.rows['attachments.csv'][-1]['upgrade_reference_status']='snapshot_unavailable';p=pool(b,ids);v=plan(p,[(1051,1,2)],2)
    with pytest.raises(ValueError):compare(b,ids,p,v)


def test_enumeration_slots_and_cross_doll_collision():
    b,ids=inventory(two=True);add_part(b,1,2);add_part(b,2,2);p=pool(b,ids)
    choices=[dict(doll_id=d,slot_type=2,choice_ids=[0,1,2]) for d in ids]
    result=enumerate_account_part_assignments(b,revision=REV,doll_ids=ids,pool_token=p['pool_token'],choices_by_slot=choices)
    # 9 Cartesian pairs, minus two physical collisions and the baseline.
    assert len(result['variants'])==6
    for v in result['variants']:
        nonzero=[p['choice_id'] for a in v['assignments'] for p in a['parts'] if p['choice_id']]
        assert len(nonzero)==len(set(nonzero))
    bad=plan(p,[(d,2,1) for d in ids])
    with pytest.raises(ValueError,match='부착물 중복'):compare(b,ids,p,bad)


def test_enumeration_no_silent_truncation():
    b,ids=inventory();
    for i in range(1,11):add_part(b,i,2)
    p=pool(b,ids)
    with pytest.raises(ValueError,match='최대 8개'):
        enumerate_account_part_assignments(b,revision=REV,doll_ids=ids,pool_token=p['pool_token'],choices_by_slot=[dict(doll_id=1051,slot_type=2,choice_ids=list(range(11)))])


def test_cli_part_pool_and_plans(tmp_path,monkeypatch,capsys):
    from gfl2tool.cli import main
    import gfl2tool.services.account_reference_bridge as bridge
    b,ids=inventory();add_part(b,1,2);monkeypatch.setattr(bridge,'read_application_session',lambda path,include_bundle: ({},b))
    path=tmp_path/'input.json';path.write_text(json.dumps(dict(revision=REV,doll_ids=ids)))
    main(['combat-team-account-part-pool',str(path),'--bundle','synthetic.zip'])
    p=json.loads(capsys.readouterr().out)
    path.write_text(json.dumps(dict(revision=REV,doll_ids=ids,pool_token=p['pool_token'],choices_by_slot=[dict(doll_id=1051,slot_type=2,choice_ids=[0,1])])))
    main(['combat-team-account-part-plans',str(path),'--bundle','synthetic.zip'])
    assert len(json.loads(capsys.readouterr().out)['variants'])==1


def test_joint_enumeration_matches_cartesian_oracle():
    from itertools import product
    b,ids=inventory(two=True);add_part(b,1,2);p=pool(b,ids)
    result=enumerate_account_part_assignments(b,revision=REV,doll_ids=ids,pool_token=p['pool_token'],
        choices_by_slot=[dict(doll_id=d,slot_type=2,choice_ids=[0,1]) for d in ids],
        choices_by_doll=[dict(doll_id=d,choice_ids=[1,2]) for d in ids])
    expected={(a,b,x,y) for a,b,x,y in product((1,2),(1,2),(0,1),(0,1)) if a!=b and not x==y==1}-{(1,2,0,0)}
    actual=set()
    for v in result['variants']:
        a,b=v['assignments']
        actual.add((a['weapon_choice_id'],b['weapon_choice_id'],next(p['choice_id'] for p in a['parts'] if p['slot_type']==2),next(p['choice_id'] for p in b['parts'] if p['slot_type']==2)))
    assert actual==expected


def test_calculated_set_only_change_with_unchanged_panel():
    b,ids,a,_=calculated_fixture()
    for i,s in enumerate((1,3,12),1):add_part(b,i,s,effect=1)
    p=pool(b,ids);v=plan(p,[(1051,s,i) for i,s in enumerate((1,3,12),1)])
    a['rounds'][0]['actions'][0]['events'][0]['hit_observations'][1]['state'].update(ultimate_hit=True,ultimate_stacks=1)
    r=compare(b,ids,p,v,a,mode='calculated',shared_conditions=True)['result']
    assert r['status']=='complete'
    for variant in r['variants']:
        assert variant['best_replay_events']
    first,second=(next(e['hit']['panel'] for e in variant['best_replay_events'] if e['event']=='confirmed_hit') for variant in r['variants'])
    assert first==second


def test_missing_new_panel_is_not_assumed_zero():
    b,ids,a,_=calculated_fixture();add_part(b,1,2);b.rows['attachments.csv'][-1]['affix_reference_status']='field_absent';p=pool(b,ids)
    with pytest.raises(ValueError,match='능력치 미확인'):
        compare(b,ids,p,plan(p,[(1051,2,1)]),a,mode='calculated')


def test_set_removed_when_one_of_three_parts_reassigned():
    b,ids=inventory()
    for i,s in enumerate((1,3,12),1):add_part(b,i,s,owner='987654321',position=i,effect=1)
    p=pool(b,ids)
    a=args_for(b,ids)
    a['rounds'][0]['actions'][0]['events'][0]['hit_observations'][1]['state'].update(ultimate_hit=True,ultimate_stacks=1)
    r=compare(b,ids,p,plan(p,[(1051,12,0)]),a,shared_conditions=True)
    assert r['allocations'][0]['set_candidates']=={1051:0}
    assert r['result']['status']=='complete'
    assert r['result']['variants'][1]['best_expected_damage']<r['result']['variants'][0]['best_expected_damage']


def test_two_doll_joint_transfer_with_no_mutation():
    b,ids=inventory(two=True)
    add_part(b,1,2,owner='987654321',position=1)
    p=pool(b,ids);v=plan(p,[(1051,2,0),(1022,2,1)])
    v['assignments'][0]['weapon_choice_id']=2
    v['assignments'][1]['weapon_choice_id']=1
    before=deepcopy(b.rows)
    r=compare(b,ids,p,v)
    assert r['result']['status']=='complete'
    assert b.rows==before and '98765' not in json.dumps(r,default=str)


def test_missing_set_condition_never_ranked():
    b,ids=inventory()
    for i,s in enumerate((1,3,12),1):add_part(b,i,s,effect=1)
    p=pool(b,ids);r=compare(b,ids,p,plan(p,[(1051,s,i) for i,s in enumerate((1,3,12),1)]),shared_conditions=True)
    assert r['result']['status']=='incomplete'
    assert r['result']['best_variants']==[]


def test_outside_weapon_parts_excluded():
    b,ids=inventory(two=True);add_part(b,1,2,owner='987654322',position=1)
    p=pool(b,ids[:1]);assert not p['part_choices']
    assert p['excluded_counts']=={'outside_or_unobserved_owner':1}


@pytest.mark.parametrize('bad',['duplicate_doll','duplicate_weapon','unconfirmed','explicit_missing','fixed_panel'])
def test_joint_weapon_and_mode_safety(bad):
    b,ids=inventory(two=True);p=pool(b,ids);v=deepcopy(dict(id='candidate',assignments=p['baseline']))
    v['assignments'][0]['weapon_choice_id']=2
    v['assignments'][1]['weapon_choice_id']=1
    mode='fixed';confirmed=True
    if bad=='duplicate_doll':v['assignments'][1]['doll_id']=1051
    elif bad=='duplicate_weapon':v['assignments'][1]['weapon_choice_id']=2
    elif bad=='unconfirmed':confirmed=False
    elif bad=='explicit_missing':mode='explicit'
    elif bad=='fixed_panel':v['panels']=[dict(unit_id=1,panel=dict(attack=1200,crit_rate=20,crit_damage=150),confirmed_no_overlap=True)]
    with pytest.raises(ValueError):
        compare_account_parts(b,account=args_for(b,ids),pool_token=p['pool_token'],variants=[v],confirmed_set_candidates=confirmed,panel_mode=mode)


def test_cli_joint_compare(tmp_path,monkeypatch,capsys):
    from gfl2tool.cli import main
    import gfl2tool.services.account_reference_bridge as bridge
    b,ids=inventory();p=pool(b,ids)
    monkeypatch.setattr(bridge,'read_application_session',lambda path,include_bundle: ({},b))
    path=tmp_path/'input.json';path.write_text(json.dumps(dict(account=args_for(b,ids),pool_token=p['pool_token'],variants=[plan(p,[],2)],confirmed_set_candidates=True,panel_mode='fixed')))
    main(['combat-team-account-part-compare',str(path),'--bundle','synthetic.zip'])
    assert json.loads(capsys.readouterr().out)['result']['status']=='complete'
