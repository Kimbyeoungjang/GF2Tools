"""Mechty explicit direct attack and separate fixed-damage receipts."""
from fractions import Fraction

from .receipts import _bool, _int, _shape

KEYS = frozenset(range(205101, 205107))
BASIC = (10510101, 10510102)
AREA = (10510501, 10510502, 10510511, 10510512)


def prepare_mechty(scenario, roster):
    values = scenario.get('mechty_observations', [])
    if type(values) is not list or len(values)>4:
        raise ValueError('미슈티 관측 목록 오류')
    configs = {}
    for v in values:
        _shape(v, ('unit_id','keys','imprint','point_cap','attacks'))
        unit = _int(v['unit_id'],1,1000000,'미슈티 ID')
        if unit in configs or roster.get(unit,{}).get('doll_id')!=1051:
            raise ValueError('고유 미슈티 명단 필요')
        keys = v['keys']
        if type(keys) is not list or len(keys)>3 or any(type(k) is not int or k not in KEYS for k in keys) or len(set(keys))!=len(keys):
            raise ValueError('미슈티 고유키 목록 오류')
        if type(v['attacks']) is not list or len(v['attacks'])>64:
            raise ValueError('미슈티 공격 관측 목록 오류')
        attacks = {}
        previous = 0
        for a in v['attacks']:
            _shape(a, ('anchor_occurrence','dreaming','effective_attack','targets','basic_points','bonus_source','fixed_losses'))
            n = _int(a['anchor_occurrence'],previous+1,1000000,'미슈티 공격 발생 번호')
            attacks[n] = a
            previous = n
        configs[unit] = dict(keys=sorted(keys),imprint=_bool(v['imprint']),point_cap=_int(v['point_cap'],1,64,'지수 상한'),attacks=attacks,used_bonus=set())
    return configs


def mechty_kind(config, sid, rank):
    if sid in BASIC:
        return 'active_single'
    expected = (10510502 if rank>=4 else 10510501) + 10*int(205103 in config['keys'])
    if sid==expected:
        return 'active_area'
    raise ValueError('미슈티 돌파/고유키 공격 변형 오류')


def mechty_candidate(config, link, details, rank, anchors, turns):
    a = config['attacks'].get(link['anchor_occurrence'])
    if a is None:
        raise ValueError('미슈티 공격 상태 관측 필요')
    sid, unit, n = link['skill_id'],link['unit_id'],link['anchor_occurrence']
    basic = sid in BASIC
    dreaming = _bool(a['dreaming'])
    if basic and (sid==10510102)!=dreaming:
        raise ValueError('미슈티 상태별 일반공격 변형 오류')
    if basic and len(details)!=1:
        raise ValueError('미슈티 일반공격 단일 대상 필요')
    attack = _int(a['effective_attack'],0,10**9,'미슈티 관측 공격력')
    targets = a['targets']
    if type(targets) is not list or len(targets)!=len(details):
        raise ValueError('미슈티 대상 관측 필요')
    effects = []
    for t,d in zip(targets,details):
        _shape(t, ('target_id','large','weakness','buff_count'))
        if _int(t['target_id'],1,1000000,'대상')!=d['target_id']:
            raise ValueError('미슈티 대상 순서 불일치')
        large, weakness = _bool(t['large']),_bool(t['weakness'])
        count = _int(t['buff_count'],0,64,'대상 버프 수')
        effects.append(dict(target_id=d['target_id'],large=large,weakness=weakness,buff_count=count,
                            large_target_debuff_id=340902 if not basic and large and 205103 in config['keys'] else None,
                            weakness_debuff_id=341101 if weakness and 205102 in config['keys'] else None,
                            dispel_max=min(count,2) if basic and 205105 in config['keys'] else 0))
    gain = None
    if basic:
        p = a['basic_points']
        _shape(p, ('before','after'))
        cap = config['point_cap']
        before, after = (_int(p[k],0,cap,'미슈티 지수') for k in ('before','after'))
        nominal = int(dreaming)
        expected = min(cap,before+nominal)
        gain = dict(before=before,after=after,nominal_gain=nominal,expected_after=expected,error=after-expected,overflow=max(0,before+nominal-cap))
    elif a['basic_points'] is not None:
        raise ValueError('일반공격 지수 관측만 지원')
    source = a['bonus_source']
    if source is not None:
        source = _int(source,1,n-1,'드림 버스트 원인')
        prior = anchors.get(source, {})
        candidate = prior.get('mechty_candidate',{})
        if not basic or rank<4 or prior.get('unit_id')!=unit or prior.get('skill_id') not in (10510502,10510512) or not candidate.get('dreaming') or source in config['used_bonus']:
            raise ValueError('미슈티 다음 일반공격 강화 원인 오류')
        if any(x['unit_id']==unit and x['skill_id'] in BASIC for k,x in anchors.items() if source<k<n):
            raise ValueError('미슈티 다음 일반공격 강화 이미 소비')
        config['used_bonus'].add(source)
    fixed = a['fixed_losses']
    if type(fixed) is not list or len(fixed)>len(details) or any(type(k) is not int or k<=n or k>1000000 for k in fixed) or fixed!=sorted(set(fixed)):
        raise ValueError('미슈티 고정 피해 발생 번호 오류')
    eligible = not basic and rank>=4 and dreaming
    if fixed and not eligible:
        raise ValueError('미슈티 고정 피해 상태/돌파 오류')
    return dict(keys=config['keys'],imprint=config['imprint'],dreaming=dreaming,effective_attack=attack,
                nominal_coefficient_permille=800 if basic else 1300,
                nominal_stability=(5 if dreaming else 3) if basic else (5 if rank>=4 else 3),
                exact_nominal_attack_basis=str(Fraction(attack*(800 if basic else 1300),1000)),
                imprint_basic_damage_percent=20 if basic and config['imprint'] else 0,
                next_basic_damage_percent=100 if source is not None else 0,bonus_source=source,
                random_buff_candidate=basic and 205101 in config['keys'],
                acid_tile_nominal_turns=2 if not basic and dreaming else 0,
                basic_gain=gain,target_effects=effects,fixed_damage_eligible=eligible,
                fixed_losses=fixed,final_damage_confirmed=False)


def fixed_links(anchors, losses, rows, turns):
    fixed = {}
    incomplete = False
    for n,link in anchors.items():
        c = link.get('mechty_candidate')
        if c is None:
            continue
        targets = {t['target_id'] for t in c['target_effects']}
        seen = set()
        for k in c['fixed_losses']:
            if k in fixed or k in losses or k not in rows or rows[k]['event']!='external_loss' or turns[k]!=turns[n]:
                raise ValueError('미슈티 고정 피해 출처 중복 또는 턴 오류')
            # No other Mechty attack can intervene before this child receipt.
            if any(n<j<k and a['unit_id']==link['unit_id'] for j,a in anchors.items()):
                raise ValueError('미슈티 고정 피해 공격 순서 오류')
            d = rows[k]['detail']
            target = d['target_id']
            if target not in targets or target in seen:
                raise ValueError('미슈티 고정 피해 대상 오류')
            seen.add(target)
            basis = Fraction(c['effective_attack'],2)
            offered = d['exact_observed_offered']
            fixed[k] = dict(unit_id=link['unit_id'],skill_id=10510503,source_occurrence=n,
                            exact_nominal_damage_basis=str(basis),exact_damage_basis_error=None if offered is None else str(Fraction(offered)-basis),
                            final_damage_formula_confirmed=False)
        if c['fixed_damage_eligible'] and seen!=targets:
            incomplete = True
    return fixed, incomplete
