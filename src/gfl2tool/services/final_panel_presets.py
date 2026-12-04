"""Named, formation-local settings; never save or apply inventory changes."""
from copy import deepcopy

from .final_panel_joint import KINDS, normalize_kinds, normalize_minimum_goals
from .final_panel_keys import FIELDS
from .formation_key_optimizer import is_effect_model_requirement, key_requirement_matches
from .formation_preferences import FormationMemberPreferenceStore

SECTION = 'final_panel_presets'
MAX_PRESETS = 30


def _name(name):
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60 or any(ord(c) < 32 for c in name):
        raise ValueError('프리셋 이름은 1~60자의 일반 문자로 입력하세요.')
    return name.strip()


def _goals(engine, goals, order):
    members = set(engine.members)
    if (not isinstance(goals, dict) or set(goals) != members or not members
            or any(not isinstance(g, str) or g not in FIELDS for g in goals.values())
            or not isinstance(order, (list, tuple)) or len(order) != len(members)
            or any(not isinstance(p, str) or p not in members for p in order)
            or set(order) != members):
        raise ValueError('프리셋 인형별 목표 또는 순위 오류')
    return dict(goals), list(order)


def _options(engine, options):
    if not isinstance(options, dict) or set(options)-{'minimum_goals','preserve_effect_keys'} != {'kinds','locked_members','required_slots','fill_empty_keys','allow_set_changes'}:
        raise ValueError('프리셋 설정 형식 오류')
    raw_kinds = options['kinds']
    if not isinstance(raw_kinds, (tuple,list)) or any(not isinstance(k,str) for k in raw_kinds):
        raise ValueError('프리셋 장비 종류 오류')
    kinds = normalize_kinds(raw_kinds)
    locks = options['locked_members']
    if (not isinstance(locks, (list,tuple)) or any(not isinstance(p,str) or p not in engine.members for p in locks)
            or len(set(locks)) != len(locks) or set(locks) == set(engine.members)):
        raise ValueError('프리셋 고정 인형 오류')
    fill, sets = options['fill_empty_keys'], options['allow_set_changes']
    if type(fill) is not bool or type(sets) is not bool or (fill and 'keys' not in kinds) or (sets and 'parts' not in kinds):
        raise ValueError('프리셋 빈 슬롯 또는 세트 설정 오류')
    required = options['required_slots']
    if not isinstance(required, dict):
        raise ValueError('프리셋 필수 장착품 형식 오류')
    draft = engine.validate(engine.current())
    used = set()
    for address,uid in required.items():
        if not isinstance(address,tuple) or len(address) != 3:
            raise ValueError('프리셋 장착 슬롯 오류')
        p,k,s = address
        if not isinstance(p,str) or p not in draft or p in locks or k not in kinds or not isinstance(uid,str) or not uid:
            raise ValueError('프리셋 장착품 범위 오류')
        row = draft[p][k]
        if k == 'weapon':
            valid = s is None and bool(row)
        elif k == 'keys':
            valid = type(s) is int and 0 <= s < len(row) and (bool(row[s]) or (fill and s in engine.observed_empty_key_slots(engine.members[p])))
        else:
            valid = isinstance(s,str) and s in row and bool(row[s])
        choices = engine.choices(engine.members[p],k,s)
        model = is_effect_model_requirement(uid)
        if not valid or (model and (k != 'keys' or not any(key_requirement_matches(engine,u,uid) for u in choices))) or (not model and (uid not in choices or (k,uid) in used)):
            raise ValueError('프리셋 장착품 슬롯·호환·중복 오류')
        if not model:
            used.add((k,uid))
    normalized = dict(kinds=kinds,locked_members=tuple(locks),required_slots=dict(required),fill_empty_keys=fill,allow_set_changes=sets)
    if 'preserve_effect_keys' in options:
        if type(options['preserve_effect_keys']) is not bool:
            raise ValueError('프리셋 파생키 유지 설정 오류')
        normalized['preserve_effect_keys'] = options['preserve_effect_keys']
    minima = normalize_minimum_goals(options.get('minimum_goals'),engine.members)
    if minima:
        normalized['minimum_goals'] = minima
    return normalized


def _encode(engine, goals, order, options):
    goals,order = _goals(engine,goals,order)
    opts = _options(engine,options)
    opts['required_slots'] = [[*address,uid] for address,uid in opts['required_slots'].items()]
    opts['kinds'] = list(opts['kinds'])
    opts['locked_members'] = list(opts['locked_members'])
    if 'minimum_goals' in opts:
        opts['minimum_goals'] = {p:[[m,str(a),i] for m,a,i in rows] for p,rows in opts['minimum_goals'].items()}
    return dict(version=1,binding=deepcopy(engine._binding()),goals=goals,order=order,options=opts)


def _decode(engine, entry, *, goals_only=False):
    if (not isinstance(entry,dict) or type(entry.get('version')) is not int or entry['version'] != 1
            or not isinstance(entry.get('binding'),dict)):
        raise ValueError('지원하지 않는 프리셋 형식')
    binding, current = entry['binding'],engine._binding()
    if any(binding.get(k) != current[k] for k in ('created_at','members')):
        raise ValueError('제대 구성 또는 생성 정보가 변경되었습니다.')
    goals,order = _goals(engine,entry.get('goals'),entry.get('order'))
    if goals_only:
        opts = dict(kinds=KINDS,locked_members=(),required_slots={},fill_empty_keys=False,allow_set_changes=False)
        raw = entry.get('options')
        minima = normalize_minimum_goals(raw.get('minimum_goals') if isinstance(raw,dict) else None,engine.members)
        if minima:
            opts['minimum_goals']=minima
        return goals,order,opts
    if binding != current:
        raise ValueError('계정 백업 또는 참조 데이터 변경: 목표·순위만 불러올 수 있습니다.')
    opts = entry.get('options')
    if not isinstance(opts,dict) or not isinstance(opts.get('required_slots'),list):
        raise ValueError('프리셋 장착품 형식 오류')
    rows = opts['required_slots']
    required = {}
    for row in rows:
        if not isinstance(row,list) or len(row)!=4 or any(not isinstance(x,(str,int,type(None))) for x in row[:3]):
            raise ValueError('프리셋 장착품 형식 오류')
        address = tuple(row[:3])
        if address in required:
            raise ValueError('프리셋 장착 슬롯 중복')
        required[address] = row[3]
    return goals,order,_options(engine,dict(opts,required_slots=required))


class FinalPanelPresetStore:
    def __init__(self, data_dir):
        self.store = FormationMemberPreferenceStore(data_dir)

    def _payload(self):
        return self.store.load(strict=True)

    def _entries(self,payload,engine):
        entries = payload.get(SECTION,{}).get(str(engine.plan['id']),{})
        if not isinstance(entries,dict):
            raise ValueError('프리셋 목록 형식 오류')
        return entries

    def names(self,engine):
        return sorted(self._entries(self._payload(),engine),key=str.casefold)

    def save(self,engine,name,goals,order,options,*,overwrite=False):
        name = _name(name)
        entry = _encode(engine,goals,order,options)
        payload = self._payload()
        entries = dict(self._entries(payload,engine))
        if name in entries and not overwrite:
            raise ValueError('같은 이름의 프리셋이 있습니다.')
        if name not in entries and len(entries) >= MAX_PRESETS:
            raise ValueError('제대별 프리셋은 최대 30개입니다.')
        entries[name] = entry
        payload.setdefault(SECTION,{})[str(engine.plan['id'])] = entries
        return self.store.save(payload)

    def load(self,engine,name,*,goals_only=False):
        entry = self._entries(self._payload(),engine).get(_name(name))
        if entry is None:
            raise ValueError('프리셋이 없습니다.')
        return _decode(engine,entry,goals_only=goals_only)

    def delete(self,engine,name):
        payload = self._payload()
        entries = dict(self._entries(payload,engine))
        if _name(name) not in entries:
            raise ValueError('프리셋이 없습니다.')
        del entries[_name(name)]
        section = payload[SECTION]
        if entries:
            section[str(engine.plan['id'])] = entries
        else:
            section.pop(str(engine.plan['id']),None)
        return self.store.save(payload)
