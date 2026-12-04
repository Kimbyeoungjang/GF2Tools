"""Identifier/description coverage only, from the approved immutable catalog."""
import csv
import io


def audit_combat_reference(snapshot):
    def rows(name):
        return list(csv.DictReader(io.StringIO(snapshot.data[f'static_tables/{name}.csv'].decode('utf-8-sig'))))

    def ids(records, field):
        return {int(r[field]) for r in records if r[field] and int(r[field]) > 0}

    battle = ids(rows('battle_skill_ids'), 'skill_id')
    descriptions = {int(r['skill_id']) for r in rows('support_combat_skills')
                    if r['skill_id'] and r['description_ko'].strip()}
    support_args = rows('support_combat_arguments')
    arguments = ids([r for r in support_args if r['owner_kind'] == 'skill'], 'owner_id')
    linked = ids(rows('support_combat_buff_links'), 'skill_id') | ids(rows('support_skill_buff_links'), 'skill_id')
    groups = {}
    for label, table, field in (
            ('weapon', 'weapon_break_skill_reference', 'skill_id'),
            ('attachment_set', 'attachment_set_effect_reference', 'battle_skill_id'),
            ('doll_rank', 'doll_grade_current_skill_reference', 'skill_id'),
            ('doll_rank_key', 'doll_grade_key_skill_reference', 'skill_id'),
            ('talent_key', 'talent_key_skill_index', 'skill_id'),
            ('support', 'support_battle_skill_links', 'battle_skill_id')):
        values = ids(rows(table), field)
        groups[label] = {'distinct_skill_ids': len(values), 'in_battle_index': len(values & battle),
                         'outside_battle_index': len(values - battle),
                         'with_korean_description': len(values & descriptions),
                         'with_support_raw_arguments': len(values & arguments),
                         'with_support_buff_links': len(values & linked)}
    return {'reference_sha256': snapshot.sha256, 'battle_skill_ids': len(battle),
            'support_description_ids': len(descriptions), 'groups': groups,
            'remolding': {'options': len(rows('remolding_option_catalog')),
                          'feature_groups': len(ids(rows('remolding_option_catalog'), 'feature_group_id')),
                          'combat_formula_coverage': 'not established'},
            'scope': 'identifier joins only; descriptions and raw arguments do not establish trigger, stacking or damage rules'}
