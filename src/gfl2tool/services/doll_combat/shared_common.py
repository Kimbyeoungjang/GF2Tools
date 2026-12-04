"""Shared common keys (transferable): reviewed data only; no automatic execution."""

DOLL_ID = 0

KEY_EFFECTS = {901001: ((100109071, 'hit_damage', 50, 'hit_damage', 1, '연소계 버프 보유'),),
 901015: ((101509071, 'behit_damage', 70, 'target_damage_taken', 1, '자신 이동력 ≥ 대상 이동력'),),
 901021: ((102109071, 'hit_damage', 70, 'hit_damage', 1, '액티브 2기 이상 명중'),),
 901022: ((102209071, 'hit_damage', 70, 'hit_damage', 1, '버프 2개 이상'),),
 901023: ((102309071, 'element_against_ice', -100, 'target_damage_taken', 1, '이동 조건 충족 위상 타격'),),
 901025: ((102509071, 'hit_damage', 70, 'hit_damage', 1, '리몰딩 지수 최대 미만'),),
 901026: ((102609071, 'behit_damage', 70, 'target_damage_taken', 1, '대상 안정 지수가 자신보다 낮음'),),
 901027: ((10270907, 'outround_dam', 70, 'outround_dam', 1, '턴 외 타격'),),
 901033: ((103309071, 'hit_damage', 70, 'hit_damage', 1, '지정 효과 보유'),),
 901035: ((100509071, 'hit_damage', 100, 'hit_damage', 1, '대상 안정 붕괴'),),
 901037: ((103709072, 'hit_damage', 70, 'hit_damage', 1, '공격 전 대상 체력 최대 미만'),),
 901038: ((103809071, 'behit_damage', 70, 'target_damage_taken', 1, '대상 방어 디버프'),),
 901040: ((10400907, 'hit_damage', 100, 'ally_damage_auxiliary', 1, '다른 아군 지원 공격'),),
 901041: ((104109071, 'hit_damage', 70, 'hit_damage', 1, '대상 이동 디버프'),),
 901042: ((10420919, 'hit_damage', 50, 'hit_damage', 2, '턴 시작 전도 디버프 기반 수신 스택'),),
 901043: ((10430907, 'element_against_physics', -50, 'target_damage_taken', 1, '반경 3칸 적의 물리 피해 수신'),),
 901044: ((104409071, 'pow', 80, 'attack_buff', 1, '턴 시작 연소 디버프 기반 공격력 버프'),),
 901045: ((104509071, 'hit_damage', 100, 'hit_damage', 1, '이동력 소비 직후 공격'),),
 901048: ((104809071, 'hit_damage', 100, 'hit_damage', 1, '지정 연소 타격'),),
 901049: ((104909071, 'hit_damage', 100, 'hit_damage', 1, '디버프 부여 후 지속 효과'),),
 901050: ((105009072, 'crit_mult', 100, 'crit_mult', 1, '준비된 다음 액티브 타격'),),
 901051: ((105109072, 'hit_damage', 200, 'hit_damage', 1, '일반 공격'),),
 901052: ((105209072, 'hit_damage', 100, 'hit_damage', 1, '지수 최대에서 준비된 다음 액티브 범위 타격'),),
 901053: ((105309074, 'element_against_ice', -100, 'target_damage_taken', 1, '동일 대상 반복 위상 타격'),),
 901054: ((10540917, 'hit_damage', 100, 'hit_damage', 1, '탄종 피해'),),
 901055: ((105509071, 'crit', 100, 'crit_rate', 1, '탁류 버프 보유'),),
 901056: ((105609071, 'hit_damage', 70, 'hit_damage', 1, '대상 전도계 디버프'),),
 901057: ((105709072, 'element_add_ice', 100, 'hit_damage', 1, '지정 효과 보유 위상 타격'),),
 901058: ((10580907, 'hit_damage', 100, 'hit_damage', 1, '대상 방어력 0 이하'),),
 901059: ((105909072, 'element_add_ice', 100, 'hit_damage', 1, '디버프 대상 위상 타격'),),
 901060: ((106009071, 'hit_damage', 100, 'hit_damage', 1, '전체턴 내 리몰딩 지수 0 도달 후'),),
 901061: ((106109071, 'shield_armor', 70, 'summon_defense_auxiliary', 1, '실체 소환물 방어력'),),
 901062: ((106209071, 'hit_damage', 100, 'hit_damage', 1, '결전기 타격'),),
 901063: ((106309071, 'element_against_ice', -100, 'target_damage_taken', 1, '체력 비율 비교 충족 위상 타격'),),
 901064: ((106409071, 'pow', 70, 'summon_attack_auxiliary', 1, '실체 소환물 공격력'),),
 901065: ((106509072, 'element_add_ice', 100, 'hit_damage', 1, '보호막 대상 위상 타격'),),
 901066: ((10660907, 'element_add_physics', 100, 'hit_damage', 1, '근접 피해 후 지속 물리 강화'),),
 901067: ((106709071, 'hit_damage', 100, 'hit_damage', 1, '자신 방어력 ≥ 대상 방어력'),),
 901068: ((106809071, 'aoe_dam', 100, 'aoe_dam', 1, '디버프 대상 범위 타격'),),
 901069: ((106909071, 'crit', 100, 'crit_rate', 1, '연소계 버프 보유'),),
 901070: ((10700907, 'hit_damage', 100, 'hit_damage', 1, '대상의 현재 체력이 더 높음'),),
 901071: ((107109071, 'element_against_ice', -100, 'target_damage_taken', 1, '산성 타일 대상 위상 타격'),),
 901072: ((107209071, 'hit_damage', 100, 'other_recipient_damage_auxiliary', 1, '지정 효과 수신자의 피해 (대상 해석 보류)'),),
 901073: ((107309071, 'hit_damage', 100, 'hit_damage', 1, '근접 타격'),),
 901074: ((10740907, 'fixed_dam_add', 100, 'fixed_damage_bonus_unapplied', 1, '고정 피해 증가'),),
 901075: ((1075090712, 'hit_damage', 100, 'hit_damage', 1, '전투 시작 제대 구성 조건 충족'),),
 901076: ((1076090711, 'element_add_ice', 100, 'hit_damage', 1, '빙결·연소 타일 대상 위상 타격'),),
 901077: ((10770907, 'hit_damage', 100, 'hit_damage', 1, '자신 탁류 타일'),),
 901078: ((107809071, 'aoe_dam', 100, 'aoe_dam', 1, '3레벨 타일 시작 조건의 범위 피해 버프'),),
 901079: ((107909072, 'behit_damage', 100, 'movement_damage_auxiliary', 1, '자신 또는 소환물 이동력 조건'),
          (107909075, 'behit_damage', 100, 'movement_damage_auxiliary', 1, '자신 또는 소환물 이동력 조건')),
 901080: ((10800907, 'hit_damage', 100, 'hit_damage', 1, '결전기 사용 후 이번 턴 효과'),),
 901081: ((10810907, 'hit_damage', 100, 'hit_damage', 1, '리몰딩 지수 비소모 스킬'),),
 901082: ((1082090711, 'element_add_fire', 100, 'hit_damage', 1, '보호막 보유 연소 타격'),),
 901083: ((108309071, 'aoe_dam', 50, 'aoe_dam', 1, '기본 범위 피해'),
          (10830907, 'aoe_dam', 50, 'aoe_dam', 1, '범위 피해 10회 누적 후 추가 효과')),
 901084: ((108409071, 'shield_armor', 70, 'defense_auxiliary', 1, '디버프 부여 후 방어력 강화'),)}

PARTIAL_KEYS = (901001, 901040, 901043, 901061, 901064, 901072, 901074, 901079, 901084)

START_KEYS = ()

KEY_EVENTS = {}

TURN_LIMITS = {}

COOLDOWN_RULES = {}

SKILL_GAINS = {}

HIT_GUARDS = {901023: (('element', 'eq', 'physical', None),),
 901027: (('out_of_turn', 'is', False, None),),
 901043: (('element', 'not_in', (None, 'physical'), None),),
 901048: (('element', 'not_in', (None, 'fire'), None),),
 901052: (('damage_kind', 'not_in', (None, 'area'), None),),
 901053: (('element', 'eq', 'physical', None),),
 901057: (('element', 'eq', 'physical', None),),
 901059: (('element', 'eq', 'physical', None),),
 901063: (('element', 'eq', 'physical', None),),
 901065: (('element', 'eq', 'physical', None),),
 901066: (('element', 'not_in', (None, 'physical'), None),),
 901068: (('damage_kind', 'not_in', (None, 'area'), None),),
 901071: (('element', 'eq', 'physical', None),),
 901073: (('melee', 'is', False, None),),
 901076: (('element', 'eq', 'physical', None),),
 901078: (('damage_kind', 'not_in', (None, 'area'), None),),
 901082: (('element', 'not_in', (None, 'fire'), None),),
 901083: (('damage_kind', 'not_in', (None, 'area'), None),)}

PROPERTY_ELEMENTS = {}

REQUIRES_EFFECTS = {901083: (108309071, 10830907)}

SKILL_TERMS = {}

SKILL_RECAST_RULES = {}

SKILL_COMPONENTS = {}

# RC199: opt-in predicate projection from observed pre-hit state, not automatic game callbacks.
OBSERVED_KEY_PREDICATES = {901026: (102609071, 'target_stability_lower'), 901035: (100509071, 'target_broken'), 901037: (103709072, 'target_hp_not_full'),
                           901065: (106509072, 'target_shield_elemental'),
                           901070: (10700907, 'target_hp_higher'),
                           901082: (1082090711, 'self_shield_fire')}

# RC201: reviewed per-hit category or explicit guard projection.
OBSERVED_KEY_PREDICATES.update({901027: (10270907, 'out_of_turn'), 901073: (107309071, 'melee'), 901051: (105109072, 'basic_attack'), 901062: (106209071, 'ultimate_attack')})
