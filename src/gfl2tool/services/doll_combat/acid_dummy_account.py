"""Account CSV candidates for manual single-hit dummy experiment drafts.

Never read live game state, infer effective operands or certify activation.
"""
from copy import deepcopy
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from ..combat_effect_rules import required_effect_state_fields
from ..combat_formula_research import _number
from ..combat_key_effects import REVISION
from ..panel_calculation import AccountPanel
from .acid_account_experiments import ACID_DOLLS, account_acid_experiment_templates
from .acid_matrix_dynamic import OPERANDS
from .acid_schedule_vitals import _nominal_stability


def _panel_candidates(panel, did):
    result = {}
    for field, metric in (('final_attack', 'attack'), ('crit_rate_percent', 'crit_pp'),
                          ('crit_damage_percent', 'crit_damage_pp')):
        row = dict(status='unobserved', candidate=None)
        if panel is not None and did in panel.doll_ids and metric in panel.results[did]['metrics']:
            observed = panel.calculated_combat_metric(did, metric)
            row['status'] = observed['status']
            if observed['status'] == 'calculated' and observed['exact'] is not None:
                exact = Fraction(observed['exact'])
                with localcontext() as ctx:
                    ctx.prec = 256
                    value = Decimal(exact.numerator) / Decimal(exact.denominator)
                if Fraction(value) == exact:
                    try:
                        _number(value, field)
                    except ValueError:
                        row['status'] = 'outside_research_operand_range'
                    else:
                        row.update(status='calculated_not_game_verified', candidate=str(value))
                else:
                    row['status'] = 'nonterminating_decimal'
        result[field] = row
    return result


def _draft(member, skill, token):
    did, sid = member['doll_id'], skill['skill_id']
    operands = dict.fromkeys(OPERANDS)
    # None is a legitimate no-resistance input in the engine. A blank string
    # is deliberately invalid until the user selects None or an actual value.
    operands['effective_resistance_raw'] = ''
    action = dict(turn=1, action_index=2, doll_id=did, skill_id=sid, kind='primary')
    hit = dict(kind='direct', target_id=1, skill_id=sid, case_id=1,
               hit_source='declared_cast', turn=1, action_index=2)
    return dict(label=f'doll-{did}-skill-{sid}',
                protocol=dict(stage=None, game_build=None, setup_label=f'account-{token}-{did}-{sid}',
                              turns=1, mode='manual_replay', damage_scope='predicted_damage', coverage_confirmed=False),
                scenario=dict(config=dict(assume_no_external_changes=False, assume_no_death_effects=False,
                              max_actions=1, critical_branching=dict(assume_independent_conditional_hits=False,
                              max_paths=64, share_action_states=True), conditions=[dict(case_id=1, broken=None,
                              critical=None, operands=operands)]), states={'1':dict(hp=None, stability=None, broken=None)},
                              alternatives=[dict(pair_id=1)], timelines={'1':[hit]}, checkpoint=[1,1],
                              future_actions={'1':[action]}, compare_intermediate=False))


def build_account_dummy_draft(bundle, *, panel_session=None, revision=REVISION, doll_ids=None):
    """Export a safe, editable draft and separate account/loadout evidence.

    Default selection is all three reviewed acid-team dolls. Only a complete
    current-loadout candidate gets a draft; first reviewed direct skill is
    chosen in slot order. It is not a recommendation or full action model.
    """
    selected = list(ACID_DOLLS) if doll_ids is None else doll_ids
    evidence = account_acid_experiment_templates(bundle, revision=revision, doll_ids=selected)
    panel = None
    if panel_session is not None:
        if not isinstance(panel_session, dict) or panel_session.get('bundle_sha256') != bundle.archive_sha256:
            raise ValueError('계정 패널과 CSV 원본 불일치')
        panel = AccountPanel(panel_session)
    rows, experiments = [], []
    for member in evidence['members']:
        row = dict(member, panel_candidates=_panel_candidates(panel, member['doll_id']),
                   selected_skill_id=None, draft_label=None)
        if member['status'] == 'current_loadout_candidate':
            # The existing account template checks ownership and reviewed weapon effects.
            required_effect_state_fields(member['loadout']['weapon_skill_id'], member['loadout']['set_skill_id'])
            skill = next((s for s in member['skills'] if _nominal_stability(s['skill_id']) is not None), None)
            if skill is not None:
                draft = _draft(member, skill, evidence['capture_token'])
                experiments.append(draft)
                row.update(selected_skill_id=skill['skill_id'], draft_label=draft['label'])
        rows.append(row)
    return dict(schema='gf2-acid-dummy-account-draft-1', revision=evidence['revision'],
                capture_token=evidence['capture_token'], members=rows,
                statistical_input=dict(experiments=experiments, variants=[dict(label='base', research_modes={})],
                                       statistics=dict(error_probability='1/20', max_runs=200, assume_independent_runs=False)),
                scope='isolated_direct_hit_draft_only', ready_for_statistical_plan=False,
                effective_operands_confirmed=False, runtime_activation_confirmed=False,
                account_mutated=False, optimizer_changed=False)


def export_draft_input(report, *, use_panel_candidates=False):
    """Optional prefill of exact static candidates, never confirms the draft."""
    if type(use_panel_candidates) is not bool:
        raise ValueError('패널 후보 반영은 참/거짓 선택 필요')
    result = deepcopy(report['statistical_input'])
    if use_panel_candidates:
        members = {m['draft_label']: m for m in report['members'] if m['draft_label'] is not None}
        for exp in result['experiments']:
            row = members[exp['label']]
            operands = exp['scenario']['config']['conditions'][0]['operands']
            for field, metric in row['panel_candidates'].items():
                if metric['status'] == 'calculated_not_game_verified' and metric['candidate'] is not None:
                    operands[field] = metric['candidate']
    return result


def read_account_dummy_draft(path):
    from ..account_reference_bridge import read_application_session
    session, bundle = read_application_session(Path(path), include_bundle=True)
    return build_account_dummy_draft(bundle, panel_session=session)
