"""Exporter 1.6.0 CSV adapter. Validated snapshot, legacy UI projections only."""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import tempfile

from .account_reference_bridge import (read_application_session,
                                       backup_reference, reference_for_identity)
from gf2_account_import.bundle_import import archive_snapshot, CONTRACT, MAX_ARCHIVE

from .. import reference
from ..account_extension import VERSION, validate_document
from ..atomic_io import atomic_text_writer, atomic_write_bytes, atomic_write_json
from .account_captures import save_import, current_capture
from .integrated_apply_recovery import account_import_transaction


def _write_csv(path, fields, rows):
    with atomic_text_writer(path, encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def _legacy_option_code(option_id):
    # The legacy UI catalog uses three-byte option keys, omitting the final
    # 01 extension marker of the elemental IDs. No capture input is read.
    n = int(option_id)
    if n <= 0:
        raise ValueError('리몰딩 옵션 ID 오류')
    parts = []
    while n >= 128:
        parts.append((n & 127) | 128)
        n >>= 7
    parts.append(n)
    if len(parts) == 4 and parts[-1] == 1:
        parts.pop()
    if len(parts) != 3:
        raise ValueError('지원하지 않는 리몰딩 옵션 코드 길이')
    return bytes(parts).hex(' ')


def _legacy_extension(bundle):
    document = copy.deepcopy(bundle.extension)
    document['schema_version'] = VERSION
    for doll in document['sections'].get('dolls', {}).get('rows', {}).values():
        skill = doll['skill_setting_raw']
        if skill is not None:
            skill.pop('variant_count', None)
            skill.pop('active_variant_position', None)
    for formation in document['sections'].get('support_formations', {}).get('formations', []):
        for unit in formation['units']:
            if unit is not None:
                unit['extra_ids_raw'] = unit.pop('ammunition_ids')
        for frame in formation['frames'].values():
            # The modern contract does not expose the old unknown header.
            frame['header_raw'] = [None, None]
    return validate_document(document, doll_ids=[int(r['doll_id']) for r in bundle.rows['dolls.csv']],
                             remolding_uids=[r['uid'] for r in bundle.rows['remolding_details.csv']])


def _project(root, bundle, session, previous_ranks):
    rows = bundle.rows
    rank_unknown = []
    dolls = []
    for row in rows['dolls.csv']:
        did = int(row['doll_id'])
        if not row['level']:
            raise ValueError('인형 레벨 미관측: 기존 인벤토리에 투영할 수 없습니다.')
        rank = row['rank']
        if row['rank_reference_status'] != 'catalog_consistent' or rank == '':
            rank_unknown.append(did)
            # Legacy SQLite requires a non-null integer. This is a UI
            # compatibility value, never an observed rank in the V35 snapshot.
            rank = previous_ranks.get(did, 0)
        dolls.append({'doll_id': did, 'level': row['level'], 'rank': rank})
    _write_csv(root/'dolls.csv', ['doll_id','level','rank'], dolls)
    options = defaultdict(list)
    unknown_options = 0
    catalog = reference.remolding_code_index()
    for row in rows['remolding_options.csv']:
        code = _legacy_option_code(row['option_id'])
        unknown_options += code not in catalog
        options[row['uid']].append((int(row['position']), code))
    remoldings = []
    for row in rows['remolding_details.csv']:
        codes = [code for _,code in sorted(options[row['uid']])]
        if len(codes) > 3:
            raise ValueError('기존 UI가 지원하는 리몰딩 옵션 수를 초과했습니다.')
        remoldings.append({'uid':row['uid'], **{f'stat{i}':code for i,code in enumerate(codes,1)}})
    _write_csv(root/'remoldings.csv', ['uid','stat1','stat2','stat3'], remoldings)
    from .saved_formations import group_names
    groups = group_names(rows['formation_saved_groups.csv'])
    formations = []
    occupied_slots = defaultdict(list)
    for row in rows['formation_slots.csv']:
        if int(row['doll_id'] or 0) > 0:
            occupied_slots[row['formation_position']].append(row)
    for position,name in groups.items():
        slots = occupied_slots[position]
        formations.extend([{'formation_name':name,'position':r['slot_position'],'doll_id':r['doll_id']} for r in slots]
                          or [{'formation_name':name,'position':0,'doll_id':''}])
    _write_csv(root/'formations.csv', ['formation_name','position','doll_id'], formations)
    extension = _legacy_extension(bundle)
    doll_progress = extension['sections']['dolls']['rows']
    payload = {'schema':1, 'dolls':{}, 'weapons_by_uid':{}, 'attachments_by_uid':{}, 'common_keys_by_uid':{}, 'items_by_id':{}}
    unknown_set = {str(x) for x in rank_unknown}
    for row in rows['dolls.csv']:
        did = row['doll_id']
        d = doll_progress[did]
        p = {'weapon_uid':int(row['weapon_uid']) if row['weapon_uid'] != '' else None, 'rank_observed':int(row['rank']) if did not in unknown_set else None,
             'rank_reference_status':row['rank_reference_status'],
             'common_uids_observed':d['common_key_uids_raw'] is not None}
        for target,source in [('fixed_key_ids','fixed_key_ids_raw'),('common_key_ids','common_key_ids_raw'),('common_key_uids','common_key_uids_raw'),('expansion_key_ids','expansion_key_ids_raw')]:
            p[target] = [int(x) for x in d[source] or [] if x and int(x)>0]
        payload['dolls'][did] = p
    for r in rows['weapons.csv']:
        payload['weapons_by_uid'][r['uid']] = {**r, **{k:int(r[k]) if r[k] else None for k in ('uid','item_id','level','rank','equipped_doll_id')}}
    sets = {str(r['uid']):r for r in session['semantics']['attachment_sets']['parts']}
    states = {str(r['uid']):r for r in session['semantics'].get('equipment_state',{}).get('attachments',[])}
    affixes = defaultdict(list)
    for r in rows['attachment_affixes.csv']:
        affixes[r['uid']].append(r)
    for r in rows['attachments.csv']:
        uid = r['uid']
        state = states.get(uid,{})
        payload['attachments_by_uid'][uid] = {**r,'uid':int(uid),'part_id':int(r['part_id']),'weapon_uid':int(r['weapon_uid']) if r['weapon_uid'] != '' else None,
             'effect_id':sets.get(uid,{}).get('set_effect_id_candidate'), 'set_name_candidate':sets.get(uid,{}).get('set_name_ko'),
             'state_raw':state.get('lock_candidate'),'state_observation':state.get('observation','unavailable'),
             'normalized_affixes':sorted(affixes[uid],key=lambda a:int(a['position']))}
    key_owners = {r['uid']: r for r in rows.get('equipment_owner_links.csv', []) if r['kind'] == 'common_key'}
    for r in rows['common_keys.csv']:
        # Keep the reverse link separate from the current doll's forward slots.
        # A missing owner field is not an explicitly detached physical key.
        payload['common_keys_by_uid'][r['uid']] = {**r,'uid':int(r['uid']),'key_id':int(r['key_id']),
            'owner_link': key_owners.get(r['uid']),
            'copy_observation': (session.get('common_key_copy_links') or {}).get(r['uid'])}
    for r in rows['items.csv']:
        payload['items_by_id'][r['item_id']] = {**r,'item_id':int(r['item_id']),'quantity':int(r['quantity'])}
    return extension,payload,rank_unknown,unknown_options


def import_v35(repo, source, *, replace):
    """Full replacement only; a capture must not be merged across accounts."""
    from .data_exchange import import_dolls_csv, import_remoldings_csv, import_formations_csv
    if not replace:
        raise ValueError('Exporter 1.6.0 계정 백업은 전체 교체로 가져와야 합니다.')
    repo.v35_read_cache.clear()
    data = archive_snapshot(source)
    with tempfile.TemporaryDirectory(prefix='gf2-v35-') as directory:
        root = Path(directory)
        path = root/'capture.zip'
        atomic_write_bytes(path,data)
        session, bundle = read_application_session(path, repo.path.parent, include_bundle=True)
        if session['bundle_sha256'] != hashlib.sha256(data).hexdigest():
            raise ValueError('계정 ZIP 스냅샷 무결성 오류')
        if 'invalid' in session['sidecar_status'].values():
            raise ValueError('능력치 또는 장비 상태 CSV 검증 실패')
        previous_ranks = {int(r[0]):int(r[1]) for r in repo.con.execute('SELECT doll_id,rank FROM dolls')}
        extension,payload,unknown_ranks,unknown_options = _project(root,bundle,session,previous_ranks)
        payload['v35_snapshot'] = {'schema':1,'sha256':session['bundle_sha256'],
            'archive_b64':base64.b64encode(data).decode('ascii'), 'sidecar_status':session['sidecar_status'],
            'reference_data':session['reference_data'],
            'rank_unobserved':len(unknown_ranks),'unknown_remolding_options':unknown_options,
            'csv_count':len(session['rows'])+sum(x=='valid' for x in session['sidecar_status'].values())}
        with account_import_transaction(repo, payload, atomic_write_json):
            results = {'dolls':import_dolls_csv(repo,root/'dolls.csv'),
                       'remoldings':import_remoldings_csv(repo,root/'remoldings.csv'),
                       'formations':import_formations_csv(repo,root/'formations.csv')}
            # Keep explicit occupied slot positions without changing the SQLite schema.
            from .saved_formations import group_names
            names = group_names(bundle.rows['formation_saved_groups.csv'])
            positions = defaultdict(list)
            for slot in bundle.rows['formation_slots.csv']:
                if int(slot['doll_id'] or 0) > 0:
                    positions[names[slot['formation_position']]].append(int(slot['slot_position']))
            for game in repo.con.execute('SELECT id,name,members_json FROM game_formations').fetchall():
                members = json.loads(game['members_json'])
                slots = sorted(positions[game['name']])
                if len(members) != len(slots):
                    raise ValueError('저장 제대 위치 투영 불일치')
                for member, position in zip(members, slots):
                    member['position'] = position
                repo.con.execute('UPDATE game_formations SET members_json=? WHERE id=?',
                                  (json.dumps(members, ensure_ascii=False), game['id']))
            save_import(repo,extension,source_sha256=session['bundle_sha256'],source_schema=f'exporter-v35/{bundle.manifest["account_data_contract"]}')
        results.update(equipment_dolls=len(payload['dolls']),weapons=len(payload['weapons_by_uid']),
                       attachments_by_uid=len(payload['attachments_by_uid']),common_keys_by_uid=len(payload['common_keys_by_uid']),
                       items_by_id=len(payload['items_by_id']),rank_unobserved=len(unknown_ranks),v35_csv_count=payload['v35_snapshot']['csv_count'])
        return results


def read_saved_v35(repo):
    """Read the original imported observation, not a live/current loadout."""
    return _read_saved_v35(repo, read_application_session, cache_key='session')


def _read_saved_v35(repo, reader, *, cache_key=None):
    """Recheck the account, capture and trusted reference before any cache hit.

    Cache one default session and the most recent explicitly named research
    scenario per repository. A custom reader without a key is never cached.
    Return independent mutable copies; never hand out the cached object itself.
    """
    cache = repo.v35_read_cache
    try:
        return _read_guarded(repo, reader, cache_key)
    except Exception:
        cache.clear()
        raise


def _read_guarded(repo, reader, cache_key):
    cache = repo.v35_read_cache
    target = repo.path.parent/'master_data'/'tactic_equipment_user.json'
    if not target.is_file():
        cache.clear()
        return None
    payload = json.loads(target.read_text(encoding='utf-8'))
    meta = payload.get('v35_snapshot')
    if not isinstance(meta,dict) or meta.get('schema')!=1:
        cache.clear()
        return None
    # Bind to the current capture history; stale inventory is not current data.
    capture = current_capture(repo)
    if capture is None or capture['stale'] or capture['source_schema'] not in ('exporter-v35/35', f'exporter-v35/{CONTRACT}'):
        cache.clear()
        return None
    digest = capture['source_sha256']
    encoded = meta['archive_b64']
    if not isinstance(encoded,str) or len(encoded) > ((MAX_ARCHIVE + 2)//3)*4:
        raise ValueError('저장된 계정 관측 ZIP 크기 제한')
    data = base64.b64decode(encoded,validate=True)
    if len(data) > MAX_ARCHIVE:
        raise ValueError('저장된 계정 관측 ZIP 크기 제한')
    if hashlib.sha256(data).hexdigest()!=digest or meta['sha256']!=digest:
        raise ValueError('저장된 계정 관측 ZIP 무결성 오류')
    binding = (capture['id'], digest)
    if cache.get('binding') != binding:
        cache.clear()
        cache['binding'] = binding
    bucket = 'session' if cache_key == 'session' else 'research'
    hit = cache.get(bucket) if cache_key is not None else None
    if hit is not None and hit[0] == cache_key:
        # Resolve again, including current index and archive bytes validation.
        # A removed or damaged reference cannot be hidden by this cache.
        reference_for_identity(hit[1], repo.path.parent)
        return copy.deepcopy(hit[2])
    with tempfile.TemporaryDirectory(prefix='gf2-v35-read-') as directory:
        path = Path(directory)/'capture.zip'
        atomic_write_bytes(path,data)
        result = reader(path, repo.path.parent)
        if cache_key is None:
            return result
        identity, verified_digest = backup_reference(path)
        if verified_digest != digest:
            raise ValueError('저장된 계정 관측 ZIP 무결성 오류')
        cache[bucket] = (cache_key, identity, result)
        return copy.deepcopy(result)
