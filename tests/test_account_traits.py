"""Physical key/core projection and direct-only battle comparison."""
from copy import deepcopy
from decimal import Decimal
from itertools import product
import json

import pytest

from gfl2tool.services.doll_combat.team_account_traits import (
    account_trait_pool, preview_account_traits, enumerate_account_trait_assignments,
    compare_account_remolding_traits)
from test_owned_weapons import REV, inventory, args_for


def owner(b,kind,uid,d=None):
    b.rows['equipment_owner_links.csv'].append(dict(kind=kind,uid=uid,
        owner_doll_id=str(d) if d is not None else '',owner_field_present='1' if d is not None else '0',
        reference_status='verified' if d is not None else 'detached'))


def key(b,n,model=91001,d=None,slot=1,**fields):
    uid=str(987640000+n)
    b.rows['common_keys.csv'].append(dict(uid=uid,key_id=str(model),key_type='2',
        evolution_observation_status='explicit_zero',evolution_option_count_candidate='0') | fields)
    owner(b,'common_key',uid,d)
    if d is not None:
        for r in b.rows['doll_key_values.csv']:
            if r['doll_id']==str(d) and r['position']==str(slot):
                if r['kind']=='common_keys':
                    r['value']=str(model)
                elif r['kind']=='common_uids':
                    r['value']=uid
    return uid


def piece(b,n,oid,d=None,slot=1,model=983101):
    uid=str(987650000+n)
    b.rows['remolding_details.csv'].append(dict(uid=uid,model_id=str(model),model_reference_status='catalog_consistent'))
    b.rows['remolding_options.csv'].append(dict(uid=uid,position='1',option_id=str(oid),
        feature_group_id=str(oid//100),option_level=str(oid%100),option_reference_status='catalog_consistent'))
    owner(b,'remolding',uid,d)
    if d is not None:
        next(r for r in b.rows['doll_core_slots.csv'] if r['doll_id']==str(d) and r['slot']==str(slot))['uid']=uid
    return uid


def pool(b,ids):
    return account_trait_pool(b,revision=REV,doll_ids=ids)


def base(p):
    return [{k:deepcopy(r[k]) for k in ('doll_id','keys','remoldings')} for r in p['baseline']]


def preview(b,ids,p,a):
    return preview_account_traits(b,revision=REV,doll_ids=ids,pool_token=p['pool_token'],assignments=a)['projections']


def test_physical_key_inventory_and_stats():
    b,ids=inventory();key(b,1,d=1051);key(b,2,model=91001);key(b,3,model=91001,evolution_observation_status='field_absent')
    before=deepcopy(b.rows);p=pool(b,ids)
    assert p['baseline'][0]['keys']==[1,0,0]
    assert p['key_choices'][0]['panel_properties']['29']=='3'
    assert p['key_choices'][2]['panel_properties'] is None
    a=base(p);a[0]['keys'][0]=2
    r=preview(b,ids,p,a)[0]
    assert r['key_ids']==[91001]
    assert r['blocking_reasons']==['physical_keys_changed_requires_panel_and_trigger_validation']
    assert '98764' not in json.dumps(p) and b.rows==before


def test_enhanced_key_overlay_and_uncertain_stage():
    b,ids=inventory()
    for n,stage in [(1,10),(2,5)]:
        key(b,n,model=901044,evolution_observation_status='structure_candidate',evolution_option_count_candidate='1',evolution_stat_code_1='29',evolution_stage_candidate_1=str(stage))
    p=pool(b,ids)
    assert p['key_choices'][0]['panel_properties']['29']=='5'
    assert p['key_choices'][1]['panel_properties'] is None


def test_key_excludes_additional_form_and_unobserved_owner():
    b,ids=inventory();uid=key(b,1);key(b,2)
    b.rows['additional_doll_key_slots.csv']=[dict(doll_id='1051',key_uid=uid)]
    b.rows['equipment_owner_links.csv'][-1]['reference_status']='unknown'
    p=pool(b,ids)
    assert p['key_choices']==[] and p['excluded_counts']['key_owner_or_separate_form']==2


def test_core_same_factor_direct_battle_comparison():
    b,ids=inventory();piece(b,1,1400401,1051);piece(b,2,1400301)
    p=pool(b,ids);a=base(p);a[0]['remoldings'][0]=2
    r=preview(b,ids,p,a)[0]
    assert r['blocking_reasons']==[] and r['factor_levels']['sentinel']==1
    before=deepcopy(b.rows)
    out=compare_account_remolding_traits(b,account=args_for(b,ids),pool_token=p['pool_token'],variants=[dict(id='single',assignments=a)])
    assert out['status']=='complete' and out['best_variants']==['single']
    assert out['variants'][1]['best_expected_damage']>out['variants'][0]['best_expected_damage']
    assert b.rows==before


@pytest.mark.parametrize('oid,reason',[(1400302,'phenomenon_factors_changed'),(1400101,'non_direct_traits_changed'),(1200301,'phenomenon_factors_changed')])
def test_core_changed_factors_or_other_traits(oid,reason):
    b,ids=inventory();piece(b,1,1400401,1051);piece(b,2,oid)
    p=pool(b,ids);a=base(p);a[0]['remoldings'][0]=2
    assert reason in preview(b,ids,p,a)[0]['blocking_reasons']
    with pytest.raises(ValueError,match='직접 피해 비교 불가'):
        compare_account_remolding_traits(b,account=args_for(b,ids),pool_token=p['pool_token'],variants=[dict(id='bad',assignments=a)])


@pytest.mark.parametrize('bad',['duplicate_key','duplicate_piece','wrong_model','empty_core','missing_slot','stale','boolean'])
def test_invalid_assignments(bad):
    b,ids=inventory(two=True);key(b,1);piece(b,1,1400401,1051);piece(b,2,1400401,1022);piece(b,3,1400301,model=983201)
    p=pool(b,ids);a=base(p)
    if bad=='duplicate_key':a[0]['keys'][0]=a[1]['keys'][0]=1
    elif bad=='duplicate_piece':a[1]['remoldings'][0]=1
    elif bad=='wrong_model':a[0]['remoldings'][0]=3
    elif bad=='empty_core':a[0]['remoldings'][0]=0
    elif bad=='missing_slot':a[0]['keys'].pop()
    elif bad=='stale':b.archive_sha256='b'*64
    elif bad=='boolean':a[0]['keys'][0]=True
    with pytest.raises(ValueError):preview(b,ids,p,a)


def test_joint_enumeration_matches_independent_oracle():
    b,ids=inventory(two=True);key(b,1);key(b,2,model=91002)
    p=pool(b,ids)
    opts=[dict(doll_id=d,kind='keys',slot=1,choice_ids=[0,1,2]) for d in ids]
    out=enumerate_account_trait_assignments(b,revision=REV,doll_ids=ids,pool_token=p['pool_token'],choices_by_slot=opts)
    actual={tuple(r['keys'][0] for r in v['assignments']) for v in out['variants']}
    assert actual=={(a,b) for a,b in product(range(3),repeat=2) if not (a==b!=0) and (a,b)!=(0,0)}


def test_overflow_not_silent():
    b,ids=inventory()
    for n in range(1,11):key(b,n)
    p=pool(b,ids)
    with pytest.raises(ValueError,match='최대 8개'):
        enumerate_account_trait_assignments(b,revision=REV,doll_ids=ids,pool_token=p['pool_token'],choices_by_slot=[dict(doll_id=1051,kind='keys',slot=1,choice_ids=list(range(11)))])


def test_cli_preview(tmp_path,monkeypatch,capsys):
    from gfl2tool.cli import main
    import gfl2tool.services.account_reference_bridge as bridge
    b,ids=inventory();key(b,1)
    monkeypatch.setattr(bridge,'read_application_session',lambda path,include_bundle: ({},b))
    path=tmp_path/'input.json';path.write_text(json.dumps(dict(revision=REV,doll_ids=ids)))
    main(['combat-team-account-trait-pool',str(path),'--bundle','synthetic.zip'])
    p=json.loads(capsys.readouterr().out);a=base(p);a[0]['keys'][0]=1
    path.write_text(json.dumps(dict(revision=REV,doll_ids=ids,pool_token=p['pool_token'],assignments=a)))
    main(['combat-team-account-trait-preview',str(path),'--bundle','synthetic.zip'])
    assert json.loads(capsys.readouterr().out)['projections'][0]['key_ids']==[91001]


def key_panel_fixture():
    from test_owned_weapons import calculated_fixture
    from gf2_account_import.account_panel import term, primary_projection, combine
    b,ids,a,_=calculated_fixture()
    key(b,1,model=901044,d=1051)
    key(b,2,model=901044,evolution_observation_status='structure_candidate',evolution_option_count_candidate='3',
        evolution_stat_code_1='29',evolution_stage_candidate_1='10',evolution_stat_code_2='10',evolution_stage_candidate_2='10',
        evolution_stat_code_3='9',evolution_stage_candidate_3='1')
    m=a['panel_session']['panel']['private_results'][1051]['metrics']
    attack=m['attack']; flat=deepcopy(attack['base']['terms']); rates=deepcopy(attack['bonus_pp']['terms'])
    flat['keys']=term(0,'keys');rates['keys']=term(6,'keys')
    m['attack']=primary_projection(flat,rates,term(3,'emblem'))
    for field in ('crit_pp','crit_damage_pp'):
        terms=deepcopy(m[field]['terms']); terms['keys']=term(1,'keys');m[field]=combine(terms);m[field]['unresolved_rules']=[]
    for obs in a['rounds'][0]['actions'][0]['events'][0]['hit_observations']:
        if obs['event']=='team_key_hit':obs['confirmations']={'901044:104409071':False}
    return b,ids,a


def test_same_model_key_rebase_joint_traits():
    from fractions import Fraction
    b,ids,a=key_panel_fixture();piece(b,1,1400401,1051);piece(b,2,1400301)
    p=pool(b,ids);plan=base(p);plan[0]['keys'][0]=2;plan[0]['remoldings'][0]=2
    before=deepcopy(b.rows)
    result=compare_account_remolding_traits(b,account=a,pool_token=p['pool_token'],variants=[dict(id='joint',assignments=plan)])
    assert result['status']=='complete' and result['best_variants']==['joint']
    hit=next(e['hit'] for e in result['variants'][1]['best_replay_events'] if e['event']=='confirmed_hit')
    assert Fraction(hit['panel']['crit_rate'])==Fraction('21.5')
    assert Fraction(hit['panel']['crit_damage'])==156
    assert b.rows==before


@pytest.mark.parametrize('bad',['model','unknown','panel','bond'])
def test_same_model_key_rebase_guards(bad):
    from gf2_account_import.account_panel import term
    b,ids,a=key_panel_fixture()
    if bad=='model':b.rows['common_keys.csv'][1].update(key_id='91001',evolution_observation_status='explicit_zero')
    elif bad=='unknown':b.rows['common_keys.csv'][1]['evolution_stage_candidate_3']='2'
    elif bad=='panel':a['panel_session']['panel']['private_results'][1051]['metrics']['crit_pp']['terms']['keys']=term(2,'mismatch')
    elif bad=='bond':
        # Direct rebase guard for a separate type-4 slot.
        from gfl2tool.services.doll_combat.team_account_traits import _key_panel
        from gfl2tool.services.combat_key_catalog import KEY_CATALOG
        from gfl2tool.services.panel_calculation import AccountPanel
        p=pool(b,ids);old=deepcopy(p['baseline'][0]);old['fixed_key_ids']=[next(k for k,v in KEY_CATALOG.items() if v[0]==4)]
        new=base(p)[0];new['keys'][0]=2
        with pytest.raises(ValueError,match='결합키'):_key_panel(p,AccountPanel(a['panel_session']),1051,old,new)
        return
    p=pool(b,ids);plan=base(p);plan[0]['keys'][0]=2
    with pytest.raises(ValueError):compare_account_remolding_traits(b,account=a,pool_token=p['pool_token'],variants=[dict(id='bad',assignments=plan)])


def test_preview_recalculates_phenomenon_candidates_without_activating():
    b,ids=inventory()
    # Core 31's first stage needs 2 bulwark and 4 support factors.
    piece(b,1,1100102,1051,slot=1);piece(b,2,1300103,1051,slot=2);piece(b,3,1300104)
    p=pool(b,ids);a=base(p)
    before=preview(b,ids,p,a)[0]
    a[0]['remoldings'][1]=3
    after=preview(b,ids,p,a)[0]
    assert before['phenomenon_candidate_ids']==[]
    assert after['phenomenon_candidate_ids']==[40010190]
    assert after['runtime_phenomenon_activation_confirmed'] is False
    assert 'phenomenon_factors_changed' in after['blocking_reasons']
