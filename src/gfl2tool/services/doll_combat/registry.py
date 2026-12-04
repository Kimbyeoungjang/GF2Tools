"""Single registry of character-owned and transferable rule modules.
No runtime discovery or duplicate implementation of combat arithmetic.
"""
import re
import unicodedata

from ..combat_key_catalog import KEY_CATALOG
from . import shared_common
from . import vanguard_krolik
from . import sentinel_nemesis
from . import support_colphne
from . import support_lenna
from . import vanguard_vepley
from . import bulwark_groza
from . import sentinel_peritya
from . import sentinel_sharkry
from . import support_dushevnaya
from . import support_cheeta
from . import sentinel_tololo
from . import support_nagant
from . import sentinel_qiongjiu
from . import support_centaureissi
from . import bulwark_sabrina
from . import vanguard_daiyan
from . import sentinel_mosin_nagant
from . import sentinel_makiatto
from . import support_jiangyu
from . import support_ksenia
from . import vanguard_ullrid
from . import sentinel_littara
from . import support_suomi
from . import sentinel_papasha
from . import sentinel_lotta
from . import bulwark_andoris
from . import vanguard_faye
from . import support_vector
from . import vanguard_belka
from . import support_springfield
from . import vanguard_qiuhua
from . import vanguard_harpsy
from . import vanguard_zhaohui
from . import support_mechty
from . import sentinel_klukai
from . import bulwark_peri
from . import support_yoohee
from . import sentinel_nikketa
from . import sentinel_leva
from . import sentinel_robella
from . import sentinel_lainie
from . import sentinel_lind
from . import sentinel_phaetusa
from . import support_balthilde
from . import sentinel_lewis
from . import bulwark_welrod
from . import support_florence
from . import support_alva
from . import sentinel_voymastina
from . import bulwark_helen
from . import vanguard_sakura
from . import support_loreley
from . import sentinel_cheyanne
from . import support_basti
from . import sentinel_liushih
from . import support_sextans
from . import sentinel_ots_14
from . import sentinel_nemesis_gnosis
from . import sentinel_soppo
from . import sentinel_mityl
from . import sentinel_faelynn
from . import vanguard_koleda
from . import support_asteria
from . import sentinel_eagletta
from . import sentinel_cecilia
from . import sentinel_agent
from . import support_colphne_doppelganger

MODULES = (
    shared_common,
    vanguard_krolik,
    sentinel_nemesis,
    support_colphne,
    support_lenna,
    vanguard_vepley,
    bulwark_groza,
    sentinel_peritya,
    sentinel_sharkry,
    support_dushevnaya,
    support_cheeta,
    sentinel_tololo,
    support_nagant,
    sentinel_qiongjiu,
    support_centaureissi,
    bulwark_sabrina,
    vanguard_daiyan,
    sentinel_mosin_nagant,
    sentinel_makiatto,
    support_jiangyu,
    support_ksenia,
    vanguard_ullrid,
    sentinel_littara,
    support_suomi,
    sentinel_papasha,
    sentinel_lotta,
    bulwark_andoris,
    vanguard_faye,
    support_vector,
    vanguard_belka,
    support_springfield,
    vanguard_qiuhua,
    vanguard_harpsy,
    vanguard_zhaohui,
    support_mechty,
    sentinel_klukai,
    bulwark_peri,
    support_yoohee,
    sentinel_nikketa,
    sentinel_leva,
    sentinel_robella,
    sentinel_lainie,
    sentinel_lind,
    sentinel_phaetusa,
    support_balthilde,
    sentinel_lewis,
    bulwark_welrod,
    support_florence,
    support_alva,
    sentinel_voymastina,
    bulwark_helen,
    vanguard_sakura,
    support_loreley,
    sentinel_cheyanne,
    support_basti,
    sentinel_liushih,
    support_sextans,
    sentinel_ots_14,
    sentinel_nemesis_gnosis,
    sentinel_soppo,
    sentinel_mityl,
    sentinel_faelynn,
    vanguard_koleda,
    support_asteria,
    sentinel_eagletta,
    sentinel_cecilia,
    sentinel_agent,
    support_colphne_doppelganger,
)
BY_DOLL = {m.DOLL_ID: m for m in MODULES}
if len(BY_DOLL) != len(MODULES):
    raise ValueError('인형 모듈 ID 중복')
for module in MODULES:
    if module.DOLL_ID == 0:
        continue
    slug = re.sub('[^a-z0-9]+', '_', unicodedata.normalize('NFKD', module.DOLL_NAME_EN).encode('ascii', 'ignore').decode().lower()).strip('_')
    if not slug or module.DOLL_ROLE not in ('bulwark', 'vanguard', 'support', 'sentinel') or module.__name__.rsplit('.', 1)[-1] != f'{module.DOLL_ROLE}_{slug}':
        raise ValueError(f'인형 모듈 이름 오류: {module.DOLL_ID}')


def _merge(field):
    result = {}
    for module in MODULES:
        rows = getattr(module, field, {}) if field == 'OBSERVED_KEY_PREDICATES' else getattr(module, field)
        for item, value in rows.items():
            if item in result:
                raise ValueError(f'중복 규칙: {field}/{item}')
            if field != 'SKILL_GAINS':
                entry = KEY_CATALOG[item]
                owner = 0 if entry[0] == 2 else entry[3]
                if owner != module.DOLL_ID:
                    raise ValueError(f'인형 키 규칙 소유자 불일치: {item}')
            result[item] = value
    return result


def _collect(field):
    result = set()
    for module in MODULES:
        for item in getattr(module, field):
            entry = KEY_CATALOG[item]
            owner = 0 if entry[0] == 2 else entry[3]
            if owner != module.DOLL_ID or item in result:
                raise ValueError(f'인형 키 목록 충돌: {item}')
            result.add(item)
    return frozenset(result)


KEY_EFFECTS = _merge('KEY_EFFECTS')
PARTIAL_KEYS = _collect('PARTIAL_KEYS')
START_KEYS = _collect('START_KEYS')
KEY_EVENTS = _merge('KEY_EVENTS')
TURN_LIMITS = _merge('TURN_LIMITS')
COOLDOWN_RULES = _merge('COOLDOWN_RULES')
SKILL_GAINS = _merge('SKILL_GAINS')

HIT_GUARDS = _merge('HIT_GUARDS')
PROPERTY_ELEMENTS = _merge('PROPERTY_ELEMENTS')
REQUIRES_EFFECTS = _merge('REQUIRES_EFFECTS')

OBSERVED_KEY_PREDICATES = _merge('OBSERVED_KEY_PREDICATES')
for _kid, (_bid, _predicate) in OBSERVED_KEY_PREDICATES.items():
    if not any(row[0] == _bid and row[4] == 1 for row in KEY_EFFECTS[_kid]):
        raise ValueError(f'관측 키 단일 효과 규칙 불일치: {_kid}')
