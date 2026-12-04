"""Account capture v2: independent, typed, normalized CSV files.

Shared (verbatim) by GF2-csv_exporter and GF2Tools. Read/write data, never game
files or process memory. A missing dataset is not an empty observed dataset.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

from .account_extension import TYPES, validate_document

STATUS_FILE = 'account_status.csv'
CSV_SCHEMA = 1
MAX_ROWS = 200_000
MAX_BYTES = 24 * 1024 * 1024

HEADERS = {
    'account_status.csv': 'format_version section status',
    'doll_progress.csv': 'doll_id costume_id costume_state_raw affinity_present affinity_level affinity_cumulative_xp core_present core_level core_model_id core_slots_present skill_present skill_mode_raw skill_submode_raw fixed_keys_present common_keys_present common_uids_present helix_present expansion_keys_present expansion_stage_raw bond_keys_present bond_uids_present',
    'doll_core_slots.csv': 'doll_id slot uid',
    'doll_key_values.csv': 'doll_id kind position value',
    'doll_helix.csv': 'doll_id position value_raw',
    'doll_skills.csv': 'doll_id position skill_id parameter_raw',
    'doll_saved_strategies.csv': 'doll_id strategy_position submode_raw',
    'doll_saved_strategy_skills.csv': 'doll_id strategy_position position skill_id parameter_raw',
    'doll_costumes.csv': 'source costume_id state_raw',
    'remolding_details.csv': 'uid model_id',
    'remolding_options.csv': 'uid position option_id',
    'support_settings.csv': 'level selected_position_raw',
    'support_formations.csv': 'position used_capacity special_slots_present',
    'support_units.csv': 'formation_position slot_position present unit_id skill_id',
    'support_unit_extras.csv': 'formation_position slot_position position value_raw',
    'support_attributes.csv': 'formation_position attribute_id value',
    'support_frames.csv': 'formation_position frame_id header_1 header_2',
    'support_frame_slots.csv': 'formation_position frame_id slot_position uid',
    'support_special_slots.csv': 'formation_position slot_position uid',
    'support_ammunition.csv': 'position value_raw',
    'support_chips.csv': 'kind uid model_id attr_1 attr_2 attr_3 attr_4 attr_5 attr_6 player_amplification_level',
    'support_owned_units.csv': 'position unit_id',
    'achievements.csv': 'achievement_id state_raw',
}
HEADERS = {key: value.split() for key, value in HEADERS.items()}
SECTION_FILES = {
    'dolls': ('doll_progress.csv','doll_core_slots.csv','doll_key_values.csv','doll_helix.csv','doll_skills.csv','doll_costumes.csv'),
    'remoldings': ('remolding_details.csv','remolding_options.csv'),
    'support_formations': ('support_settings.csv','support_formations.csv','support_units.csv','support_unit_extras.csv','support_attributes.csv','support_frames.csv','support_frame_slots.csv','support_special_slots.csv','support_ammunition.csv'),
    'support_chips': ('support_chips.csv',),
    'support_unit_ids': ('support_owned_units.csv',),
    'achievement_states': ('achievements.csv',),
    'wardrobe_11627': ('doll_costumes.csv',),
}
OPTIONAL_FILES = frozenset(HEADERS)
KINDS = {
    'fixed_key_ids_raw': 'fixed_keys',
    'common_key_ids_raw': 'common_keys',
    'common_key_uids_raw': 'common_uids',
    'expansion_key_ids_raw': 'expansion_keys',
    'bond_key_ids_raw': 'bond_keys',
    'bond_key_uids_raw': 'bond_uids',
}
REVERSE_KINDS = {v: k for k, v in KINDS.items()}


def _csv_bytes(name, rows):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(HEADERS[name])
    for row in rows:
        if len(row) != len(HEADERS[name]):
            raise ValueError('CSV column mismatch: ' + name)
        writer.writerow(['' if x is None else x for x in row])
    result = stream.getvalue().encode('utf-8-sig')
    if len(result) > MAX_BYTES:
        raise ValueError('CSV size limit: ' + name)
    return result


def serialize(document):
    """Return filename->CSV UTF-8 BOM bytes (no account_extension.json)."""
    validate_document(document)
    if not document['sections'] and all(status == 'missing' for status in document['status'].values()):
        return {}
    out = {name: [] for key in document['sections'] for name in SECTION_FILES[key]}
    out[STATUS_FILE] = [(CSV_SCHEMA, k, document['status'][k]) for k in TYPES.values()]
    sec = document['sections']
    if 'dolls' in sec:
        d = sec['dolls']
        for doll_id, r in sorted(d['rows'].items(), key=lambda x: int(x[0])):
            a, c, skill = r['affinity'], r['core'], r['skill_setting_raw']
            out['doll_progress.csv'].append((doll_id,r['costume_id'],r['costume_state_raw'],int(a is not None),a['level'] if a else None,a['cumulative_xp'] if a else None,int(c is not None),c['level'] if c else None,c['model_id'] if c else None,int(c is not None and c['remolding_slots'] is not None),int(skill is not None),skill['mode_raw'] if skill else None,skill['submode_raw'] if skill else None,int(r['fixed_key_ids_raw'] is not None),int(r['common_key_ids_raw'] is not None),int(r['common_key_uids_raw'] is not None),int(r['helix_values_raw'] is not None),int(r['expansion_key_ids_raw'] is not None),r['expansion_stage_raw'],int(r['bond_key_ids_raw'] is not None),int(r['bond_key_uids_raw'] is not None)))
            if c and c['remolding_slots'] is not None:
                out['doll_core_slots.csv'].extend((doll_id,i,x) for i,x in enumerate(c['remolding_slots'],1))
            for key,kind in KINDS.items():
                if r[key] is not None:
                    out['doll_key_values.csv'].extend((doll_id,kind,i,x) for i,x in enumerate(r[key],1))
            if r['helix_values_raw'] is not None:
                out['doll_helix.csv'].extend((doll_id,i,x) for i,x in enumerate(r['helix_values_raw'],1))
            if skill is not None:
                out['doll_skills.csv'].extend((doll_id,i,x['skill_id'],x['parameter_raw']) for i,x in enumerate(skill['entries'],1))
                if 'saved_variants_raw' in skill:
                    out.setdefault('doll_saved_strategies.csv', [])
                    out.setdefault('doll_saved_strategy_skills.csv', [])
                    for position, variant in enumerate(skill['saved_variants_raw'], 1):
                        out['doll_saved_strategies.csv'].append((doll_id, position, variant['submode_raw']))
                        out['doll_saved_strategy_skills.csv'].extend(
                            (doll_id, position, i, entry['skill_id'], entry['parameter_raw'])
                            for i, entry in enumerate(variant['entries'], 1))
        out['doll_costumes.csv'].extend(('11101',r['costume_id'],r['state_raw']) for r in d['wardrobe_11101'].values())
    if 'wardrobe_11627' in sec:
        out['doll_costumes.csv'].extend(('11627',r['costume_id'],r['state_raw']) for r in sec['wardrobe_11627'].values())
    if 'remoldings' in sec:
        for uid,r in sorted(sec['remoldings'].items(),key=lambda x:int(x[0])):
            out['remolding_details.csv'].append((uid,r['model_id']))
            out['remolding_options.csv'].extend((uid,i,x) for i,x in enumerate(r['option_ids'],1))
    if 'support_formations' in sec:
        sf = sec['support_formations']
        out['support_settings.csv'].append((sf['level'],sf['selected_position_raw']))
        out['support_ammunition.csv'].extend((i,x) for i,x in enumerate(sf['ammunition_ids'],1))
        for r in sf['formations']:
            position = r['position']
            out['support_formations.csv'].append((position,r['used_capacity'],int(r['special_slots'] is not None)))
            for i,u in enumerate(r['units'],1):
                out['support_units.csv'].append((position,i,int(u is not None),u['unit_id'] if u else None,u['skill_id'] if u else None))
                if u is not None:
                    out['support_unit_extras.csv'].extend((position,i,j,x) for j,x in enumerate(u['extra_ids_raw'],1))
            out['support_attributes.csv'].extend((position,a['attribute_id'],a['value']) for a in r['attributes'].values())
            for f in r['frames'].values():
                out['support_frames.csv'].append((position,f['frame_id'],*f['header_raw']))
                out['support_frame_slots.csv'].extend((position,f['frame_id'],i,x) for i,x in enumerate(f['slots'],1))
            if r['special_slots'] is not None:
                out['support_special_slots.csv'].extend((position,i,x) for i,x in enumerate(r['special_slots'],1))
    if 'support_chips' in sec:
        for kind in ('normal','special'):
            for r in sec['support_chips'][kind].values():
                attrs = r['attributes'] if kind == 'normal' else [None]*6
                out['support_chips.csv'].append((kind,r['uid'],r['model_id'],*attrs,r.get('current_player_amplification_level') if kind == 'special' else None))
    if 'support_unit_ids' in sec:
        out['support_owned_units.csv'].extend((i,x) for i,x in enumerate(sec['support_unit_ids'],1))
    if 'achievement_states' in sec:
        out['achievements.csv'].extend((r['achievement_id'],r['state_raw']) for r in sec['achievement_states']['rows'].values())
    return {name: _csv_bytes(name,rows) for name,rows in out.items()}


def _read(name, raw):
    if len(raw) > MAX_BYTES:
        raise ValueError('CSV file too large: ' + name)
    try:
        stream = io.StringIO(raw.decode('utf-8-sig'),newline='')
        reader = csv.DictReader(stream,restkey='_extra')
        if reader.fieldnames != HEADERS[name]:
            raise ValueError('CSV header mismatch: '+name)
        rows=[]
        for row in reader:
            if len(rows)>=MAX_ROWS or '_extra' in row or None in row or any(v is None for v in row.values()):
                raise ValueError('Invalid CSV row: ' + name)
            rows.append(row)
        return rows
    except UnicodeDecodeError as e:
        raise ValueError('CSV encoding error: ' + name) from e


def _num(value, *, nullable=False, zero=True):
    if value=='' and nullable:
        return None
    if not isinstance(value,str) or not value.isascii() or not value.isdecimal() or len(value)>20:
        raise ValueError('Invalid numeric field')
    result=int(value)
    if result>=2**64 or (not zero and result==0):
        raise ValueError('Numeric out of range')
    return result


def _flag(value):
    if value not in ('0','1'):
        raise ValueError('Invalid presence flag')
    return value=='1'


def _uid(value):
    result = _num(value,nullable=True,zero=False)
    return str(result) if result is not None else None


def _sequence(indexed):
    if not indexed:
        return []
    if sorted(indexed)!=list(range(1,len(indexed)+1)):
        raise ValueError('Missing or duplicate sequence index')
    return [indexed[i] for i in range(1,len(indexed)+1)]


def deserialize(files: dict[str,bytes], *, doll_ids=None, remolding_uids=None):
    """Rebuild validated document; rejects ambiguous/missing CSVs and bad refs."""
    if STATUS_FILE not in files:
        raise ValueError('account_status.csv not found')
    illegal=set(files)-OPTIONAL_FILES
    if illegal:
        raise ValueError('Unexpected account CSVs: '+repr(illegal))
    data={name:_read(name,raw) for name,raw in files.items()}
    statuses={}
    for row in data[STATUS_FILE]:
        if _num(row['format_version']) != CSV_SCHEMA:
            raise ValueError('Unsupported account CSV schema version')
        k=row['section']
        if k in statuses or k not in TYPES.values():
            raise ValueError('Invalid account section name')
        statuses[k]=row['status']
    if set(statuses)!=set(TYPES.values()):
        raise ValueError('Missing section status')
    observed={name for name,s in statuses.items() if s=='observed'}
    if any(v not in {'observed','missing','invalid','conflict','core_mismatch','reference_mismatch'} for v in statuses.values()):
        raise ValueError('Invalid capture status')
    expected={STATUS_FILE}
    for name in observed:
        expected.update(SECTION_FILES[name])
    # The pair of sidecars is optional for old captures, but must appear
    # together whenever an inactive strategy was observed.
    saved_pair = {'doll_saved_strategies.csv', 'doll_saved_strategy_skills.csv'}
    if saved_pair & set(data):
        if 'dolls' not in observed or not saved_pair <= set(data):
            raise ValueError('Incomplete saved strategy CSV pair')
        expected.update(saved_pair)
        if not data['doll_saved_strategies.csv']:
            raise ValueError('Empty saved strategy CSV pair')
    if set(data)!=expected:
        raise ValueError('Account dataset CSV set mismatch: '+str(sorted(expected-set(data)))+' unexpected='+str(sorted(set(data)-expected)))
    sec={}
    def rows(name):return data.get(name,[])
    def indexed(name, filter_values, idx='position'):
        result={}
        for r in rows(name):
            if any(r[k]!=str(v) for k,v in filter_values.items()):
                continue
            number=_num(r[idx],zero=False)
            if number in result:
                raise ValueError('Duplicate sequence index: '+name)
            result[number]=r
        return _sequence(result)
    def unique(name,keys):
        seen=set()
        for r in rows(name):
            tup=tuple(r[k] for k in keys)
            if tup in seen:
                raise ValueError('Duplicate account key: '+name)
            seen.add(tup)
    unique_keys = {
        STATUS_FILE: ('section',),
        'doll_progress.csv': ('doll_id',),
        'doll_core_slots.csv': ('doll_id','slot'),
        'doll_key_values.csv': ('doll_id','kind','position'),
        'doll_helix.csv': ('doll_id','position'),
        'doll_skills.csv': ('doll_id','position'),
        'doll_saved_strategies.csv': ('doll_id','strategy_position'),
        'doll_saved_strategy_skills.csv': ('doll_id','strategy_position','position'),
        'doll_costumes.csv': ('source','costume_id'),
        'remolding_details.csv': ('uid',),
        'remolding_options.csv': ('uid','position'),
        'support_settings.csv': ('level','selected_position_raw'),
        'support_formations.csv': ('position',),
        'support_units.csv': ('formation_position','slot_position'),
        'support_unit_extras.csv': ('formation_position','slot_position','position'),
        'support_attributes.csv': ('formation_position','attribute_id'),
        'support_frames.csv': ('formation_position','frame_id'),
        'support_frame_slots.csv': ('formation_position','frame_id','slot_position'),
        'support_special_slots.csv': ('formation_position','slot_position'),
        'support_ammunition.csv': ('position',),
        'support_chips.csv': ('kind','uid'),
        'support_owned_units.csv': ('position',),
        'achievements.csv': ('achievement_id',),
    }
    for name in data:
        unique(name, unique_keys[name])
    # Validate linked rows as we consume them, and reject every orphan later.
    consumed={name:set() for name in data}
    def take(name,pred):
        selected=[]
        for i,r in enumerate(rows(name)):
            if pred(r):
                consumed[name].add(i)
                selected.append(r)
        return selected
    consumed[STATUS_FILE]=set(range(len(data[STATUS_FILE])))
    if 'dolls' in observed:
        ds={}
        for dr in take('doll_progress.csv',lambda r: True):
            did=_num(dr['doll_id'],zero=False)
            if str(did) in ds:
                raise ValueError('Duplicate doll progress')
            aff={'level':_num(dr['affinity_level'],nullable=True),'cumulative_xp':_num(dr['affinity_cumulative_xp'],nullable=True)} if _flag(dr['affinity_present']) else None
            if aff is None and (dr['affinity_level'] or dr['affinity_cumulative_xp']):raise ValueError('Unexpected affinity')
            core={'level':_num(dr['core_level'],nullable=True),'model_id':_num(dr['core_model_id'],nullable=True),'remolding_slots':None} if _flag(dr['core_present']) else None
            if core is None and (dr['core_level'] or dr['core_model_id'] or _flag(dr['core_slots_present'])):raise ValueError('Unexpected core')
            if core is not None and _flag(dr['core_slots_present']):
                slots=take('doll_core_slots.csv',lambda r:r['doll_id']==str(did))
                if len(slots)!=6:raise ValueError('Exactly six core slots required')
                core['remolding_slots']=[_uid(r['uid']) for r in indexed_rows(slots,'slot')]
            skill={'mode_raw':_num(dr['skill_mode_raw'],nullable=True),'submode_raw':_num(dr['skill_submode_raw'],nullable=True),'entries':[]} if _flag(dr['skill_present']) else None
            if skill is None and (dr['skill_mode_raw'] or dr['skill_submode_raw']):raise ValueError('Unexpected skill mode')
            if skill is not None:
                entries=take('doll_skills.csv',lambda r:r['doll_id']==str(did))
                skill['entries']=[{'skill_id':_num(r['skill_id'],zero=False),'parameter_raw':_num(r['parameter_raw'],nullable=True)} for r in indexed_rows(entries,'position')]
                if saved_pair <= set(data):
                    variants = indexed_rows(take('doll_saved_strategies.csv',
                                                 lambda r: r['doll_id'] == str(did)),
                                            'strategy_position')
                    if variants:
                        skill['saved_variants_raw'] = []
                        for position, variant in enumerate(variants, 1):
                            saved_entries = indexed_rows(take('doll_saved_strategy_skills.csv',
                                lambda r: r['doll_id'] == str(did) and
                                          r['strategy_position'] == str(position)), 'position')
                            skill['saved_variants_raw'].append({
                                'submode_raw': _num(variant['submode_raw'], zero=False),
                                'entries': [{'skill_id': _num(item['skill_id'], zero=False),
                                             'parameter_raw': _num(item['parameter_raw'], nullable=True)}
                                            for item in saved_entries]})
            doll={'doll_id':did,'costume_id':_num(dr['costume_id'],nullable=True),'costume_state_raw':_num(dr['costume_state_raw'],nullable=True),'affinity':aff,'core':core,'skill_setting_raw':skill,'expansion_stage_raw':_num(dr['expansion_stage_raw'],nullable=True)}
            for field,kind in KINDS.items():
                present=_flag(dr[kind+'_present'])
                chosen=take('doll_key_values.csv',lambda r:r['doll_id']==str(did) and r['kind']==kind)
                if chosen and not present:raise ValueError('Orphan key rows')
                doll[field]=[(_uid(r['value']) if 'uids' in kind else _num(r['value'])) for r in indexed_rows(chosen,'position')] if present else None
            hv=take('doll_helix.csv',lambda r:r['doll_id']==str(did))
            hp=_flag(dr['helix_present'])
            if hv and not hp:raise ValueError('Orphan helix rows')
            doll['helix_values_raw']=[_num(r['value_raw']) for r in indexed_rows(hv,'position')] if hp else None
            ds[str(did)]=doll
        wa={}
        for r in take('doll_costumes.csv',lambda r:r['source']=='11101'):
            cid=_num(r['costume_id'],zero=False)
            if str(cid) in wa:raise ValueError('Duplicate costume')
            wa[str(cid)]={'costume_id':cid,'state_raw':_num(r['state_raw'],nullable=True)}
        sec['dolls']={'rows':ds,'wardrobe_11101':wa}
    if 'wardrobe_11627' in observed:
        wa={}
        for r in take('doll_costumes.csv',lambda r:r['source']=='11627'):
            cid=_num(r['costume_id'],zero=False)
            if str(cid) in wa:raise ValueError('Duplicate costume')
            wa[str(cid)]={'costume_id':cid,'state_raw':_num(r['state_raw'],nullable=True)}
        sec['wardrobe_11627']=wa
    if 'remoldings' in observed:
        result={}
        for r in take('remolding_details.csv',lambda r:True):
            uid=_uid(r['uid'])
            if uid in result:raise ValueError('Duplicate remolding')
            opts=take('remolding_options.csv',lambda x:x['uid']==uid)
            result[uid]={'uid':uid,'model_id':_num(r['model_id'],zero=False),'option_ids':[_num(x['option_id']) for x in indexed_rows(opts,'position')]}
        sec['remoldings']=result
    if 'support_formations' in observed:
        settings=rows('support_settings.csv')
        if len(settings)!=1:raise ValueError('One support settings row required')
        consumed['support_settings.csv'].add(0)
        sf={'level':_num(settings[0]['level'],nullable=True),'selected_position_raw':_num(settings[0]['selected_position_raw'],nullable=True),'ammunition_ids':[_num(r['value_raw']) for r in indexed_rows(take('support_ammunition.csv',lambda r:True),'position')], 'formations':[]}
        for form in indexed_rows(take('support_formations.csv',lambda r:True),'position'):
            pos=_num(form['position'],zero=False)
            un=[]
            for r in indexed_rows(take('support_units.csv',lambda r:r['formation_position']==str(pos)),'slot_position'):
                extras=take('support_unit_extras.csv',lambda x:x['formation_position']==str(pos) and x['slot_position']==r['slot_position'])
                if _flag(r['present']):
                    un.append({'unit_id':_num(r['unit_id'],nullable=True),'skill_id':_num(r['skill_id'],nullable=True),'extra_ids_raw':[_num(x['value_raw']) for x in indexed_rows(extras,'position')]})
                else:
                    if extras or r['unit_id'] or r['skill_id']:raise ValueError('Orphan support unit')
                    un.append(None)
            attrs={}
            for r in take('support_attributes.csv',lambda r:r['formation_position']==str(pos)):
                aid=_num(r['attribute_id'],zero=False)
                if str(aid) in attrs:raise ValueError('Duplicate attribute')
                attrs[str(aid)]={'attribute_id':aid,'value':_num(r['value'],nullable=True)}
            frames={}
            for frame in take('support_frames.csv',lambda r:r['formation_position']==str(pos)):
                fid=_num(frame['frame_id'],zero=False)
                if str(fid) in frames:raise ValueError('Duplicate support frame')
                slots=take('support_frame_slots.csv',lambda r:r['formation_position']==str(pos) and r['frame_id']==str(fid))
                if len(slots)!=7:raise ValueError('Each frame must have seven slots')
                frames[str(fid)]={'frame_id':fid,'header_raw':[_num(frame['header_1'],nullable=True),_num(frame['header_2'],nullable=True)],'slots':[_uid(x['uid']) for x in indexed_rows(slots,'slot_position')]}
            ss=take('support_special_slots.csv',lambda r:r['formation_position']==str(pos))
            if ss and not _flag(form['special_slots_present']):raise ValueError('Unexpected special slot')
            sf['formations'].append({'position':pos,'units':un,'attributes':attrs,'used_capacity':_num(form['used_capacity'],nullable=True),'frames':frames,'special_slots':[_uid(x['uid']) for x in indexed_rows(ss,'slot_position')] if _flag(form['special_slots_present']) else None})
        sec['support_formations']=sf
    if 'support_chips' in observed:
        chips={'normal':{},'special':{}}
        for r in take('support_chips.csv',lambda r:True):
            kind=r['kind']
            if kind not in chips:raise ValueError('Invalid chip kind')
            uid=_uid(r['uid'])
            if uid in chips[kind]:raise ValueError('Duplicate chip UID')
            obj={'uid':uid,'model_id':_num(r['model_id'],zero=False)}
            if kind=='normal':
                if r['player_amplification_level']:raise ValueError('Unexpected normal amplification')
                obj['attributes']=[_num(r['attr_'+str(i)]) for i in range(1,7)]
            else:
                if any(r['attr_'+str(i)] for i in range(1,7)):raise ValueError('Unexpected special attributes')
                # Explicit captured Lv.2+ may be present; blank means unknown.
                # Do not fabricate Lv.1 when protobuf field 5 was omitted.
                level=_num(r['player_amplification_level'],nullable=True)
                if level is not None and not 1<=level<=6:
                    raise ValueError('Invalid special amplification level')
                obj['current_player_amplification_level']=level
            chips[kind][uid]=obj
        sec['support_chips']=chips
    if 'support_unit_ids' in observed:
        sec['support_unit_ids']=[_num(r['unit_id'],zero=False) for r in indexed_rows(take('support_owned_units.csv',lambda r:True),'position')]
    if 'achievement_states' in observed:
        ac={}
        for r in take('achievements.csv',lambda r:True):
            aid=_num(r['achievement_id'],zero=False)
            if str(aid) in ac:raise ValueError('Duplicate achievement')
            ac[str(aid)]={'achievement_id':aid,'state_raw':_num(r['state_raw'],nullable=True)}
        sec['achievement_states']={'rows':ac,'counted_state1':sum(r['state_raw']==1 for r in ac.values())}
    for name,rr in data.items():
        if consumed[name]!=set(range(len(rr))):
            raise ValueError('Unreferenced rows: '+name)
    return validate_document({'schema_id':'gf2-account-extension','schema_version':1,'sections':sec,'status':statuses},doll_ids=doll_ids,remolding_uids=remolding_uids)


def indexed_rows(rows,index):
    indexed={}
    for r in rows:
        i=_num(r[index],zero=False)
        if i in indexed:raise ValueError('Duplicate index')
        indexed[i]=r
    return _sequence(indexed)


def import_files(root:Path, *, doll_ids=None, remolding_uids=None):
    if not (root/STATUS_FILE).exists():
        return None
    files={name:(root/name).read_bytes() for name in HEADERS if (root/name).is_file()}
    return deserialize(files,doll_ids=doll_ids,remolding_uids=remolding_uids)
