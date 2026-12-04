"""Synthetic validated-shape account rows, no private account data."""
from copy import deepcopy
from types import SimpleNamespace
import json

import pytest

from gf2_account_import.doll_growth_catalog import core_models
from gf2_account_import.reference_data import load_index, use_snapshot
from gfl2tool.services.doll_combat import team_account as ta
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.combat_key_catalog import KEY_CATALOG
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.panel_calculation import VALIDATED_PANEL_REFERENCE
from pathlib import Path

REV = '1216453'


def synthetic(did=1051, rank=0, key=921051):
    # Fabricated data at the post-import boundary. All identities here are
    # synthetic; explicit zero slots rather than omitted rows.
    rows = {name: [] for name in ('dolls.csv', 'doll_progress.csv', 'common_keys.csv',
        'doll_key_values.csv', 'weapons.csv', 'attachments.csv', 'doll_core_slots.csv',
        'remolding_details.csv', 'remolding_options.csv', 'equipment_owner_links.csv',
        'weapon_slot_observations.csv')}
    rows['dolls.csv'] = [dict(doll_id=str(did), rank=str(rank), rank_reference_status='catalog_consistent', weapon_uid='')]
    rows['doll_progress.csv'] = [dict(doll_id=str(did), expansion_stage_raw='2', core_slots_present='0')]
    for kind, vals in [('fixed_keys',[key if key and KEY_CATALOG[key][0]==1 else 0,0,0]),
                       ('common_keys',[0,0,0]), ('common_uids',[0,0,0]),
                       ('bond_keys',[0]), ('bond_uids',[0]),
                       ('expansion_keys',[key if key and KEY_CATALOG[key][0] in (3,5) else 0])]:
        rows['doll_key_values.csv'].extend(dict(doll_id=str(did),kind=kind,position=str(i),value=str(v)) for i,v in enumerate(vals,1))
    return SimpleNamespace(complete_capture=True, rows=rows, extension={'status':{'dolls':'observed'}},
        manifest={'reference_data':{'sha256':VALIDATED_PANEL_REFERENCE},
                  'account_packet_coverage':{'packets':[dict(packet_id=n,capture_state='partial_decoder_observed') for n in (11101,11021,11061,11138,11163)]},
                  'weapon_slot_observations':{'status':'validated_observed_links'}})


def prepare(bundle, ids):
    return ta.prepare_account_team(bundle, revision=REV, doll_ids=ids)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('did,key,skill',[(1051,921051,105109089),(1059,205903,105909031)])
def test_rank_key_links_and_replay(rank,did,key,skill):
    b=synthetic(did,rank,key)
    before=deepcopy(b.rows)
    r=prepare(b,[did]); row=r['dolls'][0]
    assert row['rank']==rank and row['key_ids']==[key]
    entry=next(x for x in row['key_skill_references'] if x['key_id']==key)
    assert entry['observed_link'] and not entry['runtime_replacement_confirmed']
    assert [x['skill_id'] for x in entry['rank_key_skill_references']]==[skill]
    assert replay_team_sequence(revision=REV,members=r['members'],model='assume_additive_confirmed_sequence',tololo_initial=[],events=r['key_loadout_events'])['team_key_loadouts'][1]['key_ids']==[key]
    assert b.rows==before


@pytest.mark.parametrize('did',[i for i in BY_DOLL if i])
def test_all_roster_reference_and_type(did):
    b=synthetic(did,0,None)
    row=prepare(b,[did])['dolls'][0]
    assert row['rank']==0
    assert row['key_ids']==[]
    expected={k for k,v in KEY_CATALOG.items() if v[3]==did and v[0] in (3,5) and v[1]}
    assert expected <= {r['key_id'] for r in row['key_skill_references']}
    assert all(not r['runtime_replacement_confirmed'] for r in row['key_skill_references'])


def test_missing_key_slot_not_empty():
    b=synthetic(); b.rows['doll_key_values.csv'].pop()
    r=prepare(b,[1051]); row=r['dolls'][0]
    assert row['key_ids'] is None and row['key_loadout_status']=='slots_unresolved'
    assert r['key_loadout_events']==[]


def test_missing_rank_or_unowned_not_guessed():
    b=synthetic(); b.rows['dolls.csv'][0].update(rank='',rank_reference_status='field_absent')
    r=prepare(b,[1051,1059])
    assert r['members'] is None and r['key_loadout_events'] is None
    assert [x['status'] for x in r['dolls']]==['rank_unobserved','normal_doll_unobserved']


def test_owner_graph_rejects_unmatched_reverse():
    b=synthetic(); b.rows['common_keys.csv'].append(dict(uid='987654321',key_id='91001',key_type='2'))
    b.rows['equipment_owner_links.csv'].append(dict(kind='common_key',uid='987654321',owner_doll_id='1051'))
    r=prepare(b,[1051]); assert r['dolls'][0]['key_loadout_status']=='owner_graph_unresolved'
    assert r['key_loadout_events']==[] and '987654321' not in json.dumps(r,default=str)


@pytest.mark.parametrize('ids',[[],[1051,1051],[False],[0],[999999],[str(1051)]])
def test_bad_selection(ids):
    with pytest.raises(ValueError): prepare(synthetic(),ids)


def test_revision_and_incomplete():
    b=synthetic(); b.complete_capture=False
    with pytest.raises(ValueError): prepare(b,[1051])
    b.complete_capture=True; b.manifest['reference_data']['sha256']='wrong'
    with pytest.raises(ValueError): prepare(b,[1051])


def equipped():
    from gf2_account_import.weapon_property_catalog import break_reference
    from gfl2tool.services.combat_effect_rules import required_effect_state_fields
    compat=ta.bundled_compatibility(); did=1051; wt=compat['dolls'][str(did)]
    snap=load_index(Path(ta.__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json')
    with use_snapshot(snap):
        model=None
        for key,v in compat['weapons'].items():
            if v[0]!=wt: continue
            ref=break_reference(int(key),1)
            if not ref: continue
            try: required_effect_state_fields(ref.skill_id,0)
            except ValueError: continue
            model=key; skill=ref.skill_id; break
        assert model
        core=core_models()[did]
    b=synthetic(); r=b.rows
    r['dolls.csv'][0]['weapon_uid']='987654321'
    r['weapons.csv']=[dict(uid='987654321',item_id=model,equipped_doll_id=str(did),rank='1',rank_reference_status='within_observed_positive_range')]
    r['weapon_slot_observations.csv']=[dict(weapon_uid='987654321',wire_position=str(i),attachment_uid='0') for i in range(1,5)]
    r['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',core_model_id=str(core),core_level='60')
    r['doll_core_slots.csv']=[dict(doll_id=str(did),slot=str(i),uid='0') for i in range(1,7)]
    return b,skill


def test_equipment_candidate_not_auto_and_phenomenon():
    b,skill=equipped(); r=prepare(b,[1051]); row=r['dolls'][0]
    assert row['equipment']['candidate_event']==dict(event='team_equipment_loadout',unit_id=1,weapon_skill_id=skill,set_skill_id=0,rolled_option_ids=[])
    assert row['phenomenon_candidate']['runtime_activation_confirmed'] is False
    assert row['phenomenon_candidate']['projected_active_skill_ids']==[]
    assert all(e['event']=='team_key_loadout' for e in r['key_loadout_events'])
    assert '987654321' not in json.dumps(r,default=str)


def test_missing_part_position_or_rank_blocks_equipment():
    b,_=equipped(); b.rows['weapon_slot_observations.csv'].pop()
    row=prepare(b,[1051])['dolls'][0]['equipment']
    assert row['candidate_event'] is None and row['set_skill_id'] is None
    b.rows['weapons.csv'][0].update(rank='',rank_reference_status='field_absent')
    row=prepare(b,[1051])['dolls'][0]['equipment']
    assert row['weapon_skill_id'] is None


def test_raw_remolding_overcap_preserved():
    b,_=equipped(); rows=b.rows
    for i in (1,2,3):
        uid=str(987654320+i)
        rows['doll_core_slots.csv'][i-1]['uid']=uid
        rows['remolding_details.csv'].append(dict(uid=uid,model_reference_status='catalog_consistent'))
        rows['remolding_options.csv'].append(dict(uid=uid,position='1',option_id='1400103',feature_group_id='14001',option_level='3',option_reference_status='catalog_consistent'))
        rows['equipment_owner_links.csv'].append(dict(kind='remolding',uid=uid,owner_doll_id='1051'))
    row=prepare(b,[1051])['dolls'][0]
    assert row['equipment']['rolled_option_ids']==[1400103]*3
    assert row['phenomenon_candidate']['factor_levels']['sentinel']==9


def test_cli_projection(monkeypatch,tmp_path,capsys):
    from gfl2tool.cli import main
    import gfl2tool.services.account_reference_bridge as bridge
    path=tmp_path/'selection.json'; path.write_text(json.dumps({'revision':REV,'doll_ids':[1051]}))
    monkeypatch.setattr(bridge,'read_application_session',lambda path,include_bundle: ({},synthetic()))
    main(['combat-team-account',str(path),'--bundle',str(tmp_path/'synthetic.zip')])
    assert json.loads(capsys.readouterr().out)['members']==[dict(unit_id=1,doll_id=1051,rank=0)]


def test_additional_form_kept_out_of_normal_account_team():
    b=synthetic(); b.rows['additional_doll_observations.csv']=[dict(doll_id='1051',rank='6',weapon_uid='')]
    b.rows['additional_doll_skills.csv']=[dict(doll_id='1051',position='1',skill_id='105109089')]
    row=prepare(b,[1051])['dolls'][0]
    assert row['rank']==0 and row['observed_tactic_entries']==[]


def test_two_members_partial_key_prefix():
    b=synthetic(); second=synthetic(1059,3,205903)
    for name,rows in second.rows.items():
        b.rows[name].extend(rows)
    b.rows['doll_key_values.csv'].pop()
    r=prepare(b,[1059,1051])
    assert [m['unit_id'] for m in r['members']]==[1,2]
    assert not r['all_key_loadouts_ready']
    assert r['key_loadout_events']==[dict(event='team_key_loadout',occurrence=1,unit_id=2,key_ids=[921051])]


def test_approved_reference_archive_import(tmp_path,monkeypatch):
    # Exercise the real ZIP validation + application reader, not a mocked reader.
    from test_v35_synthetic_integration import synthetic_bundle
    import test_v35_synthetic_integration as fixture
    from gfl2tool.services.account_reference_bridge import read_application_session
    snap=load_index(Path(ta.__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json')
    monkeypatch.setattr(fixture,'baseline',lambda:snap)
    with use_snapshot(snap):
        archive=synthetic_bundle(tmp_path/'fixture',panel_ready=True)
    _,b=read_application_session(archive,include_bundle=True)
    r=prepare(b,[1008]); row=r['dolls'][0]
    assert row['rank']==0 and row['key_ids'] is None
    assert row['equipment']['rolled_option_ids']==[]
    assert row['phenomenon_candidate']['projected_active_skill_ids']==[]


def test_three_piece_set_candidate_ignores_muzzle_and_wire_order():
    from gf2_account_import.account_semantics import set_catalog
    b,_=equipped(); rows=b.rows
    c=ta.bundled_compatibility(); wt=c['dolls']['1051']
    snap=load_index(Path(ta.__file__).resolve().parents[2]/'reference_data'/'approved_reference'/'reference_data.json')
    with use_snapshot(snap):
        models,effects=set_catalog()
        for i,slot in enumerate((12,2,1,3),1):
            model=next(k for k,v in c['parts'].items() if c['types'].get(str(v[0]),[])[:2]==[wt,slot]
                       and int(k) in models and (slot==2 or 1 in models[int(k)][1]))
            uid=str(987650000+i)
            rows['weapon_slot_observations.csv'][i-1]['attachment_uid']=uid
            rows['attachments.csv'].append(dict(uid=uid,part_id=model,weapon_uid='987654321',
                upgrade_reference_status='field_absent' if slot==2 else 'catalog_consistent_candidate',
                upgrade_level_candidate='' if slot==2 else '1'))
    result=prepare(b,[1051])['dolls'][0]['equipment']
    assert result['set_skill_id']==effects[1][1] and result['candidate_event'] is not None
    rows['attachments.csv'][0].update(upgrade_reference_status='field_absent',upgrade_level_candidate='')
    result=prepare(b,[1051])['dolls'][0]['equipment']
    assert result['set_skill_id'] is None and result['candidate_event'] is None


def test_duplicated_physical_attachment_slot_rejected():
    b,_=equipped(); rows=b.rows
    c=ta.bundled_compatibility(); wt=c['dolls']['1051']
    model=next(k for k,v in c['parts'].items() if c['types'].get(str(v[0]),[])[:2]==[wt,2])
    for i in (1,2):
        uid=str(987650000+i)
        rows['weapon_slot_observations.csv'][i-1]['attachment_uid']=uid
        rows['attachments.csv'].append(dict(uid=uid,part_id=model,weapon_uid='987654321',upgrade_reference_status='field_absent',upgrade_level_candidate=''))
    r=prepare(b,[1051])['dolls'][0]['equipment']
    assert 'attachment_compatibility_unresolved' in r['reasons']
