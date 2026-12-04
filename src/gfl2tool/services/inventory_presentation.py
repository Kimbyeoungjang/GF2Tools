"""User-facing display rules; never modify imported values or their evidence."""
from __future__ import annotations
import re
import csv
from functools import lru_cache
from importlib import resources

TECHNICAL_COLUMNS = {
    "weapons": (1, 2, 8), "common_keys": (1, 5, 6),
    "fixed_keys": (1, 3, 4), "expansion_keys": (1, 3, 4),
    "attachments": (1, 4), "items": (1,), "equipment_diagnostics": (1,),
}


def key_family(row, item_id=None):
    source = str((row or {}).get("source") or "")
    if "결합키" in source or (row or {}).get("key_family") == "combined":
        return "결합키"
    if "파생키" in source or (row or {}).get("key_family") == "derived":
        return "파생키"
    if item_id is not None:
        from gf2_account_import.key_catalog import catalog
        key_type = catalog().get(item_id, (None, None))[0]
        if key_type in (2, 4):
            return "파생키" if key_type == 2 else "결합키"
    return "기타"


COPY_FILTERS = (("전체 탁본 상태", "all"), ("탁본 원본 확인", "source"),
                ("복각 공용키 확인", "copy"), ("탁본 관계 미확인", "unknown"))


def common_key_copy_roles(row):
    """Only positive validated edges establish a role. Absence is not proof of no copies."""
    obs = row.get('copy_observation')
    if not isinstance(obs, dict):
        return ('unknown',)
    roles = []
    count = obs.get('observed_copy_count')
    if obs.get('field6_status') == 'observed' and type(count) is int and 1 <= count <= 3:
        roles.append('source')
    if obs.get('linked_as_copy') is True and obs.get('original_uid'):
        roles.append('copy')
    return tuple(roles) or ('unknown',)


def common_key_copy_selection(rows, mode='all'):
    if mode not in dict((value, label) for label, value in COPY_FILTERS):
        raise ValueError('unknown copy filter')
    return [row for row in rows if mode == 'all' or mode in common_key_copy_roles(row)]


def common_key_copy_summary(rows):
    """Counts are known roles, not a partition (a key may have both roles)."""
    counts = {role: sum(role in common_key_copy_roles(row) for row in rows)
              for role in ('source', 'copy', 'unknown')}
    return counts


def common_key_instance_detail(row, *, developer=False):
    from .inventory_observations import common_key_evolution
    obs = row.get('copy_observation') or {}
    roles = common_key_copy_roles(row)
    parts = []
    if 'source' in roles:
        parts.append(f"탁본 원본 · 연결 {obs['observed_copy_count']}건")
    if 'copy' in roles:
        parts.append('복각 공용키')
    if 'unknown' in roles:
        parts.append('탁본 관계 정보 없음')
    if developer:
        parts.append(f"UID {row.get('uid', '—')}")
        if 'copy' in roles:
            parts.append(f"원본 UID {obs['original_uid']}")
    return ' · '.join(parts) + '\n  강화: ' + common_key_evolution(row, developer=developer)


ITEM_CATEGORIES = ("RAM", "선물", "재화", "입장권", "육성 재료", "보급 상자", "인형·마인드맵", "무기·부착물", "키", "외형·수집품", "요리", "협동대열", "기타", "이름 없음")
_CATEGORY_CODES = {1: "재화", 2: "입장권", 3: "육성 재료", 5: "보급 상자", 6: "보급 상자", 8: "보급 상자", 10: "인형·마인드맵", 11: "인형·마인드맵", 20: "무기·부착물", 21: "무기·부착물", 22: "육성 재료", 31: "키", 38: "육성 재료", 80: "보급 상자", 105: "보급 상자", 109: "보급 상자", 115: "보급 상자", 122: "선물"}
_CATEGORY_CODES.update({i: "외형·수집품" for i in (12,13,14,36,37,39,60,61,126,127,128,132,133,169,171,186)})
_CATEGORY_CODES.update({i: "요리" for i in (165,172,173,174)})
_CATEGORY_CODES.update({i: "협동대열" for i in (202,203,204)})


@lru_cache(maxsize=1)
def _bundled_item_categories():
    path = resources.files("gf2_account_import.static_tables").joinpath("item_reference.csv")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {int(r["item_id"]): int(r["category_code"]) for r in csv.DictReader(handle) if r["category_code"]}


def item_category(identity, item_id, gift_ids, category_code=None):
    if item_id in (300003, 300004, 300005):
        return "RAM"
    if item_id in gift_ids:
        return "선물"
    if category_code is None:
        category_code = _bundled_item_categories().get(item_id)
    return _CATEGORY_CODES.get(category_code, "기타" if identity else "이름 없음")


def item_inventory_quantity(value):
    """Distinguish explicit zero from missing or malformed legacy stock."""
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            return int(value)
        except ValueError:
            return None
    return None


def item_sort_key(mode, name, quantity, item_id):
    if mode == "quantity_desc":
        return (quantity is None, -(quantity or 0), name.casefold(), item_id)
    if mode == "quantity_asc":
        return (quantity is None, quantity or 0, name.casefold(), item_id)
    if mode == "id":
        return (item_id,)
    return (name.casefold(), item_id)


def concise_observation(text, developer=False):
    if developer:
        return str(text)
    text = str(text)
    # Keep confirmed stat lines, but do not turn an unknown named effect into a real effect.
    if "효과명 미해석" in text:
        text = text.replace("효과명 미해석", "[효과명]")
        text += "\n※ 일부 효과명은 확인이 필요합니다."
    return text.replace(" (후보)", "*").replace("미관측", "정보 없음").replace("미확인", "—").replace("미수집", "—")


def technical_label(label):
    return bool(re.search(r"(?:\bUID\b|\bID\b|출처|원시|참조)", str(label)))


def attachment_effect_name(row, legacy_label, *, developer=False, set_observation=None):
    """V35 effect_id is already a derived effect ID, not a legacy power-map ID."""
    if "normalized_affixes" in row:
        if set_observation is not None and set_observation.get("status") == "no_static_set_plan":
            return "세트 효과 없음"
        name = str((set_observation.get("set_name_ko") if set_observation is not None else row.get("set_name_candidate")) or "").strip()
        return concise_observation(name + " (후보)", developer) if name else "—"
    if legacy_label.effect_known:
        return legacy_label.effect
    return legacy_label.effect if developer else "—"


def equipment_search_text(kind, values, detail="", *, developer=False, extra=()):
    """Search only user-visible fields unless technical mode is enabled."""
    hidden = () if developer else TECHNICAL_COLUMNS.get(kind, ())
    parts = [str(value) for i, value in enumerate(values) if i not in hidden]
    parts.append(str(detail))
    if developer:
        parts.extend(str(value) for value in extra)
    return " ".join(parts).casefold()


def attachment_model_name(part_id, catalog, *, developer=False):
    """Exact model lookup only; a numeric prefix is not a versioned identity."""
    record = (catalog or {}).get('parts', {}).get(str(part_id))
    if isinstance(record, (list, tuple)) and len(record) == 2 and record[1] and str(record[1]) != str(part_id):
        return str(record[1])
    return f'부착물 {part_id}' if developer else '이름 없음'


def attachment_reference_view(repo):
    """Read the current validated capture, then resolve its own catalog.

    A missing compatibility catalog must not hide existing set observations.
    Never use the latest or an unrelated bundled model map as a fallback.
    """
    from .account_v35 import read_saved_v35
    from .account_reference_bridge import reference_for_identity, application_reference_cache
    from .loadout_reference import resolve_compatibility
    from gf2_account_import.reference_data import load_index
    session = read_saved_v35(repo)
    if session is None:
        return {}, {}
    parts = {str(r['uid']): r for r in session['semantics']['attachment_sets']['parts']}
    try:
        index = reference_for_identity(session['reference_data']['sha256'], repo.path.parent)
        catalog = resolve_compatibility(load_index(index), application_reference_cache(repo.path.parent)) if index else {}
    except (OSError, ValueError, KeyError, TypeError):
        catalog = {}
    return catalog, parts


def formation_doll_name(name, doll_id, developer=False):
    """Hide fallback numeric identities, not actual localized doll names."""
    value = str(name or '').strip()
    ident = str(doll_id or '')
    if not value or value in (ident, f'인형 {ident}') or value.isdecimal():
        return f'인형 {ident}' if developer and ident else '이름 없음'
    return value


def formation_piece_rows(summary):
    """Show required slots together before any incompatible/duplicate gear."""
    flat = [dict(piece) for group in ((summary or {}).get('groups') or [])
            for piece in (group.get('pieces') or [])]
    return [p for p in flat if not p.get('extra')] + [p for p in flat if p.get('extra')]


def inventory_doll_entry(entry, *, developer=False):
    """Copy the shared roster row and build a search index from visible labels."""
    row = dict(entry)
    name = formation_doll_name(row.get('name'), row.get('doll_id'), developer)
    row['name'] = name
    fields = [name, row.get('factor_label'), row.get('element_label')]
    if developer:
        fields.append(row.get('doll_id'))
    row['search_text'] = ' '.join(str(value) for value in fields if value is not None).casefold()
    return row


def remolding_search_text(row, *, developer=False):
    """Keep the physical identity available for selection but not normal search."""
    fields = [row.get('name'), row.get('attributes'), row.get('class_label')]
    if developer:
        fields.append(row.get('uid'))
    return ' '.join(str(value) for value in fields if value is not None).casefold()


def item_link_revision(path):
    """Detect the atomic replacement/removal of the manual gift-link sidecar."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def item_inventory_reference(store):
    """Build one reusable classification snapshot for a reference revision."""
    from .. import reference
    from ..affinity import affinity_items
    from .affinity_item_links import UNRESOLVED_GIFT_GROUPS
    from .item_identity import item_identities
    identities = item_identities()
    categories = {r['id']: r.get('category_code') for r in reference.account_reference().get('items', [])}
    gift_ids = {item_id for name, item_id in store.resolved_links().items()
                if name not in {'평범한 RAM', '대용량 RAM', '차세대 RAM'}}
    gift_ids.update(item_id for ids, _names in UNRESOLVED_GIFT_GROUPS for item_id in ids)
    gift_names = {item.name for item in affinity_items() if item.category is not None}
    gift_ids.update(i for i, identity in identities.items() if identity.name in gift_names)
    return identities, categories, gift_ids
