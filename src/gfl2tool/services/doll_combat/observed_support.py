"""Read-only attribution of reviewed projection inputs, not incremental damage credit."""
from fractions import Fraction


def _exact(value):
    return None if value is None else str(Fraction(value))


def scalar_projection(hit, projection, *, callback=False):
    if projection is None:
        return None
    rows = []
    for status, field in (('included', 'applied_scalars'), ('excluded', 'excluded_scalars')):
        for scalar in projection[field]:
            role = scalar['role']
            source = scalar['source_unit_id']
            recipient = hit['unit_id'] if role == 'attacker' else hit['target_id']
            row = dict(status=status, source_unit_id=source, recipient_id=recipient,
                       role=role, relationship='self' if source == hit['unit_id'] else 'other_provider',
                       buff_id=scalar['buff_id'], channel=scalar['channel'], exact_value=_exact(scalar['value']))
            for k in ('property_index', 'destination', 'reason', 'required_skill_category',
                      'source_skill_category', 'linked_raw_buff_id', 'observed_stack_factor',
                      'basis_kind', 'basis_unit_id', 'reference_value_evaluated'):
                if k in scalar:
                    row[k] = scalar[k]
            if 'basis_value' in scalar:
                row['exact_basis_value'] = _exact(scalar['basis_value'])
            rows.append(row)
    before = projection['pre_buff_damage'] if callback else projection['before']
    before = _exact(before['expected_damage'])
    after = hit['exact_expected_damage']
    return dict(element=projection['element'], attack_type=projection['attack_type'],
                scalars=rows, active_buff_ids_by_role=projection['active_buff_ids_by_role'],
                exact_baseline_expected=before, exact_projected_expected=after,
                exact_combined_model_difference=_exact(Fraction(after)-Fraction(before)) if after is not None and before is not None else None,
                scope='callback_combined_context' if callback else 'direct_combined_context',
                isolated_provider_damage_confirmed=False)


def alva_candidate(projection):
    if projection is None:
        return None
    # Strip occurrence and instance identifiers, not the actual observed basis.
    shield = projection.get('shield_stack_proof')
    shield_basis = None if shield is None else {k: shield[k] for k in ('exact_shield','key_count','damage_stacks','crit_stacks')}
    return dict(provider_id=projection['provider_id'], recipient_id=projection['recipient_id'],
                target_id=projection['target_id'], provider_rank=projection['provider_rank'],
                provider_buff_id=projection['provider_buff_id'],
                target_shield_type_observed=projection['target_shield_type_observed'],
                target_command_buff_id=projection['target_command_buff_id'],
                vulnerability_command_buff_id=projection['vulnerability_command_buff_id'],
                damage_bonus_permille=projection['damage_bonus_permille'],
                crit_damage_bonus_permille=projection['crit_damage_bonus_permille'],
                shield_basis=shield_basis, leap_defense=projection.get('leap_defense'),
                included_in_primary_expected_damage=False, isolated_provider_damage_confirmed=False)


def summarize_support(hits):
    providers = {}
    projected = 0
    candidates = 0
    for hit in hits:
        proof = hit.get('scalar_projection')
        candidate = hit.get('alva_support_candidate')
        if proof is not None:
            projected += 1
        if candidate is not None:
            candidates += 1
        included, excluded, other = set(), set(), set()
        for row in proof['scalars'] if proof is not None else []:
            source = row['source_unit_id']
            group = providers.setdefault(source, dict(included_scalar_count=0, excluded_scalar_count=0,
                included_hit_count=0, excluded_hit_count=0, other_provider_included_hit_count=0,
                candidate_hit_count=0, recipient_ids=set()))
            group[row['status']+'_scalar_count'] += 1
            group['recipient_ids'].add(row['recipient_id'])
            if row['status']=='included':
                included.add(source)
                if row['relationship']=='other_provider':
                    other.add(source)
            else:
                excluded.add(source)
        for sources, field in ((included,'included_hit_count'),(excluded,'excluded_hit_count'),(other,'other_provider_included_hit_count')):
            for source in sources:
                providers[source][field] += 1
        if candidate is not None:
            group = providers.setdefault(candidate['provider_id'], dict(included_scalar_count=0, excluded_scalar_count=0,
                included_hit_count=0, excluded_hit_count=0, other_provider_included_hit_count=0,
                candidate_hit_count=0, recipient_ids=set()))
            group['candidate_hit_count'] += 1
            group['recipient_ids'].add(candidate['recipient_id'])
    for group in providers.values():
        group['recipient_ids'] = sorted(group['recipient_ids'])
    return dict(recorded_hit_count=len(hits), scalar_projected_hit_count=projected,
                scalar_projection_unavailable_hit_count=len(hits)-projected, alva_candidate_hit_count=candidates,
                by_provider=providers, damage_credit_assigned=False, full_support_coverage_confirmed=False,
                scope='Reviewed projection input attribution only; counts are not actual activation or marginal damage. Candidate-only support is excluded from primary expected damage.')
