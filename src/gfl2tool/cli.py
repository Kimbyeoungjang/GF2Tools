from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from . import reference
from .repository import Repository
from .services.formations import FormationService
from .services.remoldings import RemoldingPatternService
from .services.remolding_recommendation import RemoldingRecommendationService
from .snapshot import export_snapshot, import_snapshot

DEFAULT_DB = Path("data/gfl2.db")
DEFAULT_SNAPSHOT = Path("data/latest.json")


def _csv_str(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def _print(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gfl2tool",
        description="GFL2 offline planner and data interchange tools",
    )
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite DB path")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("gui")
    sub.add_parser("summary")
    sub.add_parser("combat-reference-audit", help="Inspect bundled combat reference coverage")
    sub.add_parser("combat-effect-rules", help="List reviewed own-hit effect rules")
    scenario = sub.add_parser("combat-scenario", help="Read-only explicit combat research scenario")
    scenario.add_argument("path", help="JSON scenario path")

    effect = sub.add_parser("combat-effect-scenario", help="Explicit reviewed-effect research scenario")
    effect.add_argument("path", help="JSON scenario path")
    sequence = sub.add_parser("combat-effect-sequence", help="Replay explicit combat stack events")
    sequence.add_argument("path", help="JSON sequence path")

    review = sub.add_parser("combat-plan-review", help="Review fixed whole plans across explicit scenarios")
    review.add_argument("path", help="JSON plan review path")
    candidates = sub.add_parser("combat-plan-candidates", help="Screen whole candidate plans under identical explicit conditions")
    candidates.add_argument("path", help="JSON candidate comparison path")

    sub.add_parser("combat-remolding-rules", help="List reviewed conditional remolding options")
    inspect_remolding = sub.add_parser("combat-remolding-loadout", help="Inspect capped rolled traits and reviewed effect scopes")
    inspect_remolding.add_argument("path", help="JSON rolled option IDs path")
    skill_inspect = sub.add_parser("combat-skill-coefficients", help="Inspect reviewed numeric skill coefficient candidates")
    skill_inspect.add_argument("path", help="JSON skill IDs and revision path")
    skill_current = sub.add_parser("combat-skill-current", help="Inspect coefficients in observed tactic entries")
    skill_current.add_argument("path", help="JSON doll IDs and revision path")
    skill_current.add_argument("--bundle", required=True, help="Validated account CSV ZIP path")
    mechanics = sub.add_parser("combat-doll-mechanics", help="Replay reviewed doll-specific state")
    mechanics.add_argument("path", help="JSON mechanic state path")
    team_buffs = sub.add_parser("combat-team-buffs", help="Replay confirmed team buff state")
    team_buffs.add_argument("path", help="JSON team buff state path")
    buff_damage = sub.add_parser("combat-team-buff-damage", help="Compare selected hits against confirmed team buff snapshots")
    buff_damage.add_argument("path", help="JSON team buff damage path")
    team_account = sub.add_parser("combat-team-account", help="Prepare observed team loadouts from a validated account CSV")
    team_account.add_argument("path", help="JSON revision and doll IDs path")
    team_account.add_argument("--bundle", required=True, help="Validated account CSV ZIP path")
    roster = sub.add_parser("combat-roster-search", help="Compare bounded N-doll combinations using reusable reviewed action templates")
    roster.add_argument("path", help="Roster template JSON path")
    roster.add_argument("--bundle", help="Validated account CSV ZIP (omit only for synthetic input)")
    for command, help_text in (
            ("combat-roster-template-review", "Discover account-bound active skills and compact review drafts"),
            ("combat-roster-reviewed-search", "Compile compact reviewed skills and search owned N-doll teams")):
        review_parser = sub.add_parser(command, help=help_text)
        review_parser.add_argument("path", help="JSON discovery or reviewed search request")
        review_parser.add_argument("--bundle", required=True, help="Validated account CSV ZIP")
    account_round = sub.add_parser("combat-team-account-round-search", help="Compare explicit round plans with validated account loadouts")
    account_round.add_argument("path", help="JSON account round plan path")
    account_round.add_argument("--bundle", required=True, help="Validated account CSV ZIP path")
    for command, help_text in (
            ("combat-team-account-weapon-pool", "List snapshot-local owned weapon choices"),
            ("combat-team-account-weapon-plans", "Enumerate bounded unique weapon assignments"),
            ("combat-team-account-weapon-compare", "Compare validated owned weapon assignments"),
            ("combat-team-account-part-pool", "List independent physical attachment choices"),
            ("combat-team-account-part-plans", "Enumerate joint weapon and attachment choices"),
            ("combat-team-account-part-compare", "Compare joint weapon and attachment assignments"),
            ("combat-team-account-trait-pool", "List physical common keys and remolding choices"),
            ("combat-team-account-trait-plans", "Enumerate bounded common key and remolding assignments"),
            ("combat-team-account-trait-preview", "Project hypothetical key and remolding assignments"),
            ("combat-team-account-trait-compare", "Compare direct-only remolding assignments"),
            ("combat-team-account-joint-pool", "List all four inventory choice classes"),
            ("combat-team-account-joint-plans", "Enumerate bounded joint equipment choices"),
            ("combat-team-account-joint-compare", "Compare joint physical equipment assignments")):
        weapon_parser = sub.add_parser(command, help=help_text)
        weapon_parser.add_argument("path", help="JSON weapon allocation input")
        weapon_parser.add_argument("--bundle", required=True, help="Validated account CSV ZIP path")
    team_sequence = sub.add_parser("combat-team-sequence", help="Replay confirmed cross-doll hit and mechanic sequence")
    team_sequence.add_argument("path", help="JSON confirmed team sequence path")
    team_branches = sub.add_parser("combat-team-branches", help="Compare explicit alternative team action branches")
    team_branches.add_argument("path", help="JSON branch tree path")
    team_search = sub.add_parser("combat-team-search", help="Enumerate explicit team action template orders")
    team_search.add_argument("path", help="JSON action templates path")
    round_search = sub.add_parser("combat-team-round-search", help="Compare bounded multi-round action templates")
    round_search.add_argument("path", help="JSON round plan path")
    priority_plan = sub.add_parser("combat-team-priority-plan", help="Replay an explicit priority policy against bounded paths")
    priority_plan.add_argument("path", help="JSON scenario and confirmed priority policy")
    timeline_plan = sub.add_parser("combat-team-timeline-plan", help="Replay explicit chronological slots and target rules")
    timeline_plan.add_argument("path", help="JSON scenario and confirmed chronological slots")
    account_directives = sub.add_parser("combat-account-directives", help="Inspect active account directive positions and compatibility")
    account_directives.add_argument("--bundle", required=True, help="Validated local account CSV ZIP")
    account_policy = sub.add_parser("combat-team-account-directives", help="Replay confirmed active account directive bindings")
    account_policy.add_argument("path", help="JSON scenario and positional bindings")
    account_policy.add_argument("--bundle", required=True, help="Validated local account CSV ZIP")
    account_loadout_policy = sub.add_parser("combat-team-account-loadout-directives", help="Replay account loadouts and active directive bindings together")
    account_loadout_policy.add_argument("path", help="JSON account preparation, bindings and optional dummy protocol")
    account_loadout_policy.add_argument("--bundle", required=True, help="Validated local account CSV ZIP")
    loadout_compare = sub.add_parser("combat-team-loadout-compare", help="Compare reviewed conditional equipment on common round paths")
    loadout_compare.add_argument("path", help="JSON common scenario and equipment alternatives")
    for command, help_text in (
            ("combat-team-damage-ledger", "Summarize observed replay damage by turn and owner"),
            ("combat-team-dummy-plan", "Prepare a fixed replay validation protocol"),
            ("combat-team-dummy-compare", "Compare manual repeated dummy observations"),
            ("combat-team-dummy-path-range", "Inspect modeled range of supplied action paths"),
            ("combat-team-dummy-select-path", "Prepare an explicitly selected search path"),
            ("combat-team-dummy-account-plan", "Prepare a selected path from validated account CSV"),
            ("combat-team-dummy-cohort-plan", "Prepare common automatic-battle path cohort"),
            ("combat-team-dummy-cohort-compare", "Compare repeated runs stratified by observed path"),
            ("combat-team-dummy-distribution", "Inspect exact bounded critical outcome distribution"),
            ("combat-team-dummy-hit-compare", "Compare explicitly aligned manual hit observations"),
            ("combat-team-dummy-state-compare", "Compare manually aligned resource checkpoint observations")):
        parser_entry = sub.add_parser(command, help=help_text)
        parser_entry.add_argument("path", help="Local JSON validation input")
        if command == "combat-team-dummy-compare":
            parser_entry.add_argument("--runs-csv", help="Manually entered UTF-8 dummy observation totals")
        if command == "combat-team-dummy-account-plan":
            parser_entry.add_argument("--bundle", required=True, help="Validated local account CSV ZIP")
    acid_dummy_plan = sub.add_parser("combat-acid-dummy-plan", help="Prepare conditional acid counter-delta validation")
    acid_dummy_plan.add_argument("path", help="Local JSON scenario and protocol")
    acid_dummy_compare = sub.add_parser("combat-acid-dummy-compare", help="Compare manually entered acid dummy counter deltas")
    acid_dummy_compare.add_argument("path", help="Local JSON scenario, protocol and plan token")
    acid_dummy_compare.add_argument("--runs-csv", required=True, help="Manually entered UTF-8 observation totals")
    acid_hypothesis_plan = sub.add_parser("combat-acid-hypothesis-plan", help="Compare conditional acid research distributions")
    acid_hypothesis_plan.add_argument("path", help="Local JSON common scenario, protocol and variants")
    acid_hypothesis_compare = sub.add_parser("combat-acid-hypothesis-compare", help="Compare conditional hypotheses with shared manual observations")
    acid_hypothesis_compare.add_argument("path", help="Local JSON scenario, protocol, variants and plan token")
    acid_hypothesis_compare.add_argument("--runs-csv", required=True, help="Manually entered UTF-8 observation totals")
    acid_experiment_plan = sub.add_parser("combat-acid-experiment-plan", help="Select supplied manual research conditions by distribution separation")
    acid_experiment_plan.add_argument("path", help="Local JSON experiments and common variants")
    acid_stat_plan = sub.add_parser("combat-acid-statistical-plan", help="Plan fixed-size manual dummy tests with family error control")
    acid_stat_plan.add_argument("path", help="Local JSON experiments, variants and statistics")
    acid_stat_compare = sub.add_parser("combat-acid-statistical-compare", help="Test preregistered manual dummy observations")
    acid_stat_compare.add_argument("path", help="Local JSON plan inputs and plan token")
    acid_stat_compare.add_argument("--observations", nargs=2, action="append", required=True, metavar=("LABEL", "CSV"))
    doll_catalog = sub.add_parser("combat-doll-catalog", help="List named doll modules and partial rule coverage")
    doll_catalog.add_argument("path", help="JSON revision path")
    doll_term = sub.add_parser("combat-doll-skill-term", help="Resolve a reviewed rank-bound skill damage term")
    doll_term.add_argument("path", help="JSON skill term path")
    doll_components = sub.add_parser("combat-doll-skill-components", help="Resolve reviewed multi-component skill terms")
    doll_components.add_argument("path", help="JSON skill component path")
    doll_damage = sub.add_parser("combat-doll-skill-damage", help="Compare reviewed rank-bound attack components")
    doll_damage.add_argument("path", help="JSON doll skill damage scenario path")
    doll_profile = sub.add_parser("combat-doll-profile", help="Inspect a revision-pinned doll module and rank")
    doll_profile.add_argument("path", help="JSON revision, doll ID and rank path")
    mirage_catalog = sub.add_parser("combat-mirage-catalog", help="Inspect revision-pinned mirage reference rows")
    mirage_catalog.add_argument("path", help="JSON revision path")
    mirage_lifecycle = sub.add_parser("combat-mirage-lifecycle", help="Replay explicit Mityl and Colphne mirage observations")
    mirage_lifecycle.add_argument("path", help="JSON observed mirage lifecycle")
    mirage_stats = sub.add_parser("combat-mirage-stats", help="Compare explicitly observed source and mirage stats")
    mirage_stats.add_argument("path", help="JSON paired stat observations")
    formula_operands = sub.add_parser("combat-doll-formula-operands", help="Evaluate reviewed raw formula with explicitly supplied operands")
    formula_operands.add_argument("path", help="JSON observed operands or explicit frame context path")
    shield_component = sub.add_parser("combat-shield-component", help="Calculate a reviewed nominal shield amount or cap")
    shield_component.add_argument("path", help="JSON observed shield basis path")
    resource_evidence = sub.add_parser("combat-doll-resource-evidence", help="Inspect rank-bound raw resource fields")
    resource_evidence.add_argument("path", help="JSON revision, doll ID and rank path")
    core_sensitivity = sub.add_parser("panel-core-sensitivity", help="Compare intermediate core rounding hypotheses")
    core_sensitivity.add_argument("--bundle", required=True, help="Validated local account CSV ZIP")
    core_sensitivity.add_argument("--doll-id", required=True, type=int)
    core_sensitivity.add_argument("--metric", choices=("attack", "defense", "hp"), required=True)
    core_sensitivity.add_argument("--observed", help="Optional same-state game display")
    core_sensitivity.add_argument("--display-mode", choices=("detail", "overview"), default="detail")
    doll_graph = sub.add_parser("combat-doll-skill-graph", help="Trace static rank-bound skill and buff references")
    doll_graph.add_argument("path", help="JSON revision, doll, rank and root reference")
    variant_graph = sub.add_parser("combat-doll-variant-graph", help="Compare bounded original and replacement skill references")
    variant_graph.add_argument("path", help="JSON rank-bound skill pair")
    callback_component = sub.add_parser("combat-doll-callback-component", help="Calculate a reviewed explicitly observed callback attack component")
    callback_component.add_argument("path", help="JSON rank-bound callback observation")
    typed_callback = sub.add_parser("combat-doll-typed-callback-component", help="Calculate a rank-bound observed callback with unresolved trigger semantics")
    typed_callback.add_argument("path", help="JSON rank-bound typed callback observation")
    summon_component = sub.add_parser("combat-doll-summon-component", help="Calculate one explicitly observed summon attack component")
    summon_component.add_argument("path", help="JSON summon observation path")
    doll_current = sub.add_parser("combat-doll-current", help="Inspect observed keys and tactics by doll")
    doll_current.add_argument("path", help="JSON revision and doll IDs path")
    doll_current.add_argument("--bundle", required=True, help="Validated account CSV ZIP path")
    doll_timeline = sub.add_parser("combat-doll-timeline", help="Replay rank-bound skill and key resource receipts")
    doll_timeline.add_argument("path", help="JSON doll timeline path")
    sub.add_parser("combat-key-rules", help="List reviewed key effect coefficients and confirmation fields")
    key_inspect = sub.add_parser("combat-key-effects", help="Resolve explicitly confirmed key effects")
    key_inspect.add_argument("path", help="JSON key effect input path")
    key_events = sub.add_parser("combat-key-events", help="Replay confirmed nominal key resource events")
    key_events.add_argument("path", help="JSON key event path")
    sub.add_parser("combat-key-cooldown-rules", help="List reviewed named cooldown key operations")
    key_timeline = sub.add_parser("combat-key-timeline", help="Replay explicit resource and cooldown receipts")
    key_timeline.add_argument("path", help="JSON key timeline path")
    key_current = sub.add_parser("combat-key-current", help="Inspect current observed key skill references")
    key_current.add_argument("path", help="JSON doll IDs and revision path")
    key_current.add_argument("--bundle", required=True, help="Validated account CSV ZIP path")
    sub.add_parser("combat-phenomenon-rules", help="List reviewed own-hit phenomenon skills")
    sub.add_parser("combat-phenomenon-support-rules", help="List reviewed auxiliary phenomenon rules")
    support = sub.add_parser("combat-phenomenon-support", help="Inspect explicit phenomenon receipts and own auxiliary effects")
    support.add_argument("path", help="JSON phenomenon receipt path")
    phen_events = sub.add_parser("combat-phenomenon-events", help="Replay confirmed phenomenon events")
    phen_events.add_argument("path", help="JSON phenomenon event path")
    current_phen = sub.add_parser("combat-phenomenon-current", help="Project current phenomenon stages from an explicit account CSV ZIP")
    current_phen.add_argument("path", help="JSON doll IDs and revision path")
    current_phen.add_argument("--bundle", required=True, help="Validated account CSV ZIP path")
    phenomenon = sub.add_parser("combat-phenomenon-scenario", help="Compare explicitly active phenomenon skill effects")
    phenomenon.add_argument("path", help="JSON phenomenon scenario path")
    replacement = sub.add_parser("combat-remolding-replacement", help="Inspect one same-model detached replacement from an explicit account CSV ZIP")
    replacement.add_argument("path", help="JSON replacement input path")
    replacement.add_argument("--bundle", required=True, help="Validated account CSV ZIP path")
    auras = sub.add_parser("combat-remolding-auras", help="Inspect nonstacking remolding aura candidates")
    auras.add_argument("path", help="JSON aura providers path")
    dynamic_remolding = sub.add_parser("combat-remolding-events", help="Replay confirmed dynamic remolding events")
    dynamic_remolding.add_argument("path", help="JSON dynamic remolding events path")
    remolding = sub.add_parser("combat-remolding-scenario", help="Compare explicit conditional remolding options")
    remolding.add_argument("path", help="JSON remolding scenario path")

    list_parser = sub.add_parser("list")
    list_parser.add_argument(
        "kind",
        choices=[
            "dolls",
            "remoldings",
            "game_formations",
            "formation_plans",
            "formation_members",
            "remolding_patterns",
            "remolding_pattern_slots",
        ],
    )

    export = sub.add_parser("export")
    export.add_argument("path", nargs="?", default=str(DEFAULT_SNAPSHOT))

    import_parser = sub.add_parser("import")
    import_parser.add_argument("path")
    import_parser.add_argument("--merge", action="store_true")

    csv_export = sub.add_parser("user-csv-export")
    csv_export.add_argument("path", help="ZIP path")
    csv_import = sub.add_parser("user-csv-import")
    csv_import.add_argument("path", help="ZIP path")
    csv_import.add_argument("--merge", action="store_true")

    user_export = sub.add_parser("user-data-export")
    user_export.add_argument("path", help="ZIP path")
    user_import = sub.add_parser("user-data-import")
    user_import.add_argument("path", help="ZIP path")
    user_import.add_argument("--merge", action="store_true")

    reference_export = sub.add_parser("reference-export")
    reference_export.add_argument("path", help="ZIP path")
    reference_import = sub.add_parser("reference-import")
    reference_import.add_argument("path", help="ZIP path")

    _add_formation_commands(sub)
    _add_remolding_pattern_commands(sub)
    _add_remolding_optimizer_commands(sub)
    return parser


def _add_formation_commands(sub) -> None:
    formation = sub.add_parser("formation")
    actions = formation.add_subparsers(dest="action", required=True)

    create = actions.add_parser("create")
    create.add_argument("name")
    create.add_argument("--notes", default="")
    actions.add_parser("list")

    show = actions.add_parser("show")
    show.add_argument("id", type=int)

    delete = actions.add_parser("delete")
    delete.add_argument("id", type=int)

    set_member = actions.add_parser("set-member")
    set_member.add_argument("id", type=int)
    set_member.add_argument("position", type=int)
    set_member.add_argument("doll_id", type=int)
    set_member.add_argument("--remoldings", help="comma-separated owned remolding UIDs")

    remove_member = actions.add_parser("remove-member")
    remove_member.add_argument("id", type=int)
    remove_member.add_argument("position", type=int)

    import_game = actions.add_parser("import-game")
    import_game.add_argument("game_formation_id", type=int)
    import_game.add_argument("--name")


def _add_remolding_pattern_commands(sub) -> None:
    remolding = sub.add_parser("remolding-pattern")
    actions = remolding.add_subparsers(dest="action", required=True)

    create = actions.add_parser("create")
    create.add_argument("name")
    create.add_argument("--doll-id", type=int)
    create.add_argument("--character-key")
    create.add_argument("--notes", default="")
    actions.add_parser("list")

    show = actions.add_parser("show")
    show.add_argument("id", type=int)

    delete = actions.add_parser("delete")
    delete.add_argument("id", type=int)

    set_slot = actions.add_parser("set-slot")
    set_slot.add_argument("id", type=int)
    set_slot.add_argument("slot", type=int)
    target = set_slot.add_mutually_exclusive_group(required=True)
    target.add_argument("--code")
    target.add_argument("--name")
    target.add_argument("--option-key")
    set_slot.add_argument("--source-uid")

    matches = actions.add_parser("matches")
    matches.add_argument("id", type=int)


def _add_remolding_optimizer_commands(sub) -> None:
    optimizer = sub.add_parser("remolding-optimize")
    actions = optimizer.add_subparsers(dest="action", required=True)
    actions.add_parser("characters")

    recommend = actions.add_parser("recommend")
    recommend.add_argument("character_key")
    recommend.add_argument("--factor", choices=["sentinel", "vanguard", "bulwark", "support"])

    owned = actions.add_parser("owned")
    owned.add_argument("character_key")


def _handle_formation(repo: Repository, args) -> None:
    service = FormationService(repo)
    if args.action == "create":
        _print({"id": service.create(args.name, args.notes)})
    elif args.action == "list":
        _print(service.list())
    elif args.action == "show":
        _print(service.get(args.id))
    elif args.action == "delete":
        service.delete(args.id)
        _print({"deleted": args.id})
    elif args.action == "set-member":
        service.set_member(args.id, args.position, args.doll_id, remolding_uids=_csv_str(args.remoldings))
        _print(service.get(args.id))
    elif args.action == "remove-member":
        service.remove_member(args.id, args.position)
        _print(service.get(args.id))
    elif args.action == "import-game":
        _print({"id": service.import_game_formation(args.game_formation_id, args.name)})


def _handle_remolding_pattern(repo: Repository, args) -> None:
    service = RemoldingPatternService(repo)
    if args.action == "create":
        _print({"id": service.create(args.name, args.doll_id, args.notes, args.character_key)})
    elif args.action == "list":
        _print(service.list())
    elif args.action == "show":
        _print(service.get(args.id))
    elif args.action == "delete":
        service.delete(args.id)
        _print({"deleted": args.id})
    elif args.action == "set-slot":
        service.set_slot(
            args.id, args.slot, code=args.code, name=args.name,
            option_key=args.option_key, source_uid=args.source_uid,
        )
        _print(service.get(args.id))
    elif args.action == "matches":
        _print(service.matches(args.id))


def _handle_remolding_optimizer(repo: Repository, args) -> None:
    service = RemoldingRecommendationService(repo)
    if args.action == "characters":
        _print(service.list_characters())
    elif args.action == "recommend":
        _print(service.recommendations(args.character_key, args.factor))
    elif args.action == "owned":
        _print(service.score_owned_remoldings(args.character_key))


def _handle_repository_command(repo: Repository, args) -> None:
    if args.cmd == "init":
        _print({"database": str(repo.path), "schema": "ready"})
    elif args.cmd == "summary":
        _print(repo.inventory_summary())
    elif args.cmd == "list":
        _print(repo.rows(args.kind))
    elif args.cmd == "export":
        _print({"snapshot": str(export_snapshot(repo, args.path))})
    elif args.cmd == "import":
        import_snapshot(repo, args.path, replace=not args.merge)
        _print({"imported": args.path})
    elif args.cmd == "formation":
        _handle_formation(repo, args)
    elif args.cmd == "remolding-pattern":
        _handle_remolding_pattern(repo, args)
    elif args.cmd == "remolding-optimize":
        _handle_remolding_optimizer(repo, args)
    elif args.cmd == "user-csv-export":
        from .services.data_exchange import export_user_csv_bundle
        _print({"path": str(export_user_csv_bundle(repo, args.path))})
    elif args.cmd == "user-csv-import":
        from .services.data_exchange import import_user_csv_bundle
        _print(import_user_csv_bundle(repo, args.path, replace=not args.merge))
    elif args.cmd == "user-data-export":
        from .services.data_exchange import export_all_user_data
        _print({"path": str(export_all_user_data(repo, args.path))})
    elif args.cmd == "user-data-import":
        from .services.data_exchange import import_all_user_data
        _print({"datasets": sorted(import_all_user_data(repo, args.path, replace=not args.merge))})
    elif args.cmd == "reference-export":
        from .services.data_exchange import export_all_reference_data
        _print({"path": str(export_all_reference_data(repo.path.parent, args.path))})
    elif args.cmd == "reference-import":
        from .services.data_exchange import import_all_reference_data
        _print({"datasets": sorted(import_all_reference_data(repo.path.parent, args.path))})


def main(argv: list[str] | None = None) -> None:
    from .runtime_paths import interrupted_update_message
    recovery_message = interrupted_update_message()
    if recovery_message:
        raise SystemExit(recovery_message)
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.cmd in ("combat-roster-template-review", "combat-roster-reviewed-search"):
        from decimal import Decimal
        from .services.account_reference_bridge import read_application_session
        from .services.doll_combat.roster_templates import inspect_account_roster_templates, search_reviewed_account_roster
        try:
            with Path(args.path).open('rb') as fp:
                raw = fp.read(256*1024+1)
            if len(raw)>256*1024:
                raise ValueError('검토 입력 JSON 256 KiB 이하 필요')
            data = json.loads(raw, parse_float=Decimal)
            if args.cmd == "combat-roster-template-review":
                if not isinstance(data, dict) or not {"revision"} <= set(data) <= {"revision", "pool"}:
                    raise ValueError('계정 스킬 탐색 입력 오류')
                _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(inspect_account_roster_templates(bundle, **data))
            else:
                required = {"revision", "team_size", "required", "excluded", "target", "reviews", "confirmed_account_panel_no_overlap"}
                optional = {"pool", "templates", "offset", "max_teams", "path_budget", "path_strategy", "team_budget", "team_strategy", "refine_top", "refine_path_budget", "refine_total_budget", "refine_policy", "turns", "turn_boundary", "auto_mechty_awaken", "acid_auto"}
                if not isinstance(data, dict) or not required <= set(data) <= required | optional:
                    raise ValueError('검토 제대 탐색 입력 오류')
                session, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(search_reviewed_account_roster(bundle, **data, panel_session=session))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SystemExit(str(exc)) from exc
        return

    if args.cmd in ("combat-acid-dummy-plan", "combat-acid-dummy-compare", "combat-acid-hypothesis-plan", "combat-acid-hypothesis-compare", "combat-acid-experiment-plan", "combat-acid-statistical-plan", "combat-acid-statistical-compare"):
        from decimal import Decimal
        from .services.doll_combat.acid_dummy_validation import prepare_acid_dummy_plan, compare_acid_dummy_runs
        from .services.doll_combat.acid_dummy_hypotheses import prepare_acid_hypothesis_plan, compare_acid_hypothesis_runs
        from .services.doll_combat.dummy_observation_csv import MAX_BYTES
        from .services.doll_combat.acid_dummy_experiments import prepare_acid_experiment_plan
        from .services.doll_combat.acid_dummy_statistics import prepare_acid_statistical_plan, compare_acid_statistical_runs
        try:
            with Path(args.path).open('rb') as fp:
                raw = fp.read(256*1024+1)
            if len(raw)>256*1024:
                raise ValueError('실측 시나리오 JSON 256 KiB 이하 필요')
            comparing = args.cmd.endswith("-compare")
            hypotheses = args.cmd.startswith("combat-acid-hypothesis-")
            statistical = args.cmd.startswith("combat-acid-statistical-")
            experiments = statistical or args.cmd == "combat-acid-experiment-plan"
            required = {"experiments", "variants"} if experiments else {"protocol", "scenario"} | ({"plan_token"} if comparing else set()) | ({"variants"} if hypotheses else set())
            if statistical:
                from .services.doll_combat.acid_dummy_workbench import parse_statistical_input
                data = parse_statistical_input(raw, comparing=comparing)
            else:
                data = json.loads(raw,parse_float=Decimal)
                if not isinstance(data,dict) or (set(data)!=required and not (experiments and not statistical and set(data)==required | {"repetitions"} and data["repetitions"] is not None)):
                    raise ValueError('산성 실측 입력 항목 오류')
                if experiments and (not isinstance(data['experiments'],list) or not 1<=len(data['experiments'])<=6):
                    raise ValueError('실험 조건 1~6개 필요')
                scenarios = [e['scenario'] for e in data['experiments']] if experiments else [data['scenario']]
                for scenario in scenarios:
                    for field in ('states','timelines','future_actions'):
                        mapping = scenario[field]
                        if not isinstance(mapping,dict) or any(not k.isascii() or not k.isdecimal() or len(k)>7 or str(int(k))!=k or not 1<=int(k)<=1000000 for k in mapping):
                            raise ValueError('실측 ID 맵 오류')
                        scenario[field] = {int(k):v for k,v in mapping.items()}
            if statistical:
                if comparing:
                    observations = {}
                    if len(args.observations)>6:
                        raise ValueError("실측 CSV 최대 6개")
                    for label, path in args.observations:
                        if label in observations:
                            raise ValueError("중복 실험 CSV")
                        with Path(path).open("rb") as fp:
                            observations[label] = fp.read(MAX_BYTES+1)
                    _print(compare_acid_statistical_runs(**data, observations=observations))
                else:
                    _print(prepare_acid_statistical_plan(**data))
                return
            if experiments:
                _print(prepare_acid_experiment_plan(**data))
                return
            if comparing:
                with Path(args.runs_csv).open('rb') as fp:
                    data['raw_csv'] = fp.read(MAX_BYTES+1)
                _print((compare_acid_hypothesis_runs if hypotheses else compare_acid_dummy_runs)(**data))
            else:
                _print((prepare_acid_hypothesis_plan if hypotheses else prepare_acid_dummy_plan)(**data))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SystemExit(f'산성 실측 입력 오류: {exc}') from None
        return

    if args.cmd == "combat-account-directives":
        from .services.account_reference_bridge import read_application_session
        from .services.doll_combat.team_account_policy import inspect_account_directives
        _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
        _print(inspect_account_directives(bundle))
        return

    if args.cmd == "panel-core-sensitivity":
        from .services.account_reference_bridge import read_application_session
        from .services.panel_calculation import AccountPanel
        panel = AccountPanel(read_application_session(Path(args.bundle)))
        _print(panel.core_rounding_sensitivity(args.doll_id, args.metric,
                                               observed=args.observed, display_mode=args.display_mode))
        return

    if args.cmd == "combat-effect-rules":
        from .services.combat_effect_rules import REVISION, supported_effect_rules, required_effect_state_fields
        rules = supported_effect_rules()
        for sid, rule in rules.items():
            ids = (sid, 0) if rule["kind"] == "weapon" else (0, sid)
            rule["required_extra_state"] = required_effect_state_fields(*ids)
        _print({"revision": REVISION, "scope": "reviewed own-hit subset; additive hypothesis only", "rules": rules})
        return

    if args.cmd == "combat-remolding-rules":
        from .services.combat_remolding_effects import REVISION, supported_remolding_hit_rules
        _print({"revision": REVISION, "rules": supported_remolding_hit_rules(), "scope": "conditional selected options only"})
        return

    if args.cmd == "combat-key-cooldown-rules":
        from .services.combat_key_timeline import key_cooldown_rules
        _print(key_cooldown_rules())
        return
    if args.cmd == "combat-key-rules":
        from .services.combat_key_effects import REVISION, key_effect_rules
        from .services.combat_key_events import key_event_rules
        _print({"revision": REVISION, "rules": key_effect_rules(), "event_rules": key_event_rules(), "scope": "explicitly confirmed per-hit properties only"})
        return

    if args.cmd == "combat-phenomenon-support-rules":
        from .services.combat_phenomenon_support import phenomenon_support_rules, REVISION
        _print({"revision": REVISION, "rules": phenomenon_support_rules()})
        return

    if args.cmd == "combat-phenomenon-rules":
        from .services.combat_phenomenon_effects import REVISION, supported_phenomenon_hit_rules, known_phenomenon_skills
        _print({"revision": REVISION, "rules": supported_phenomenon_hit_rules(), "known_skill_count": len(known_phenomenon_skills())})
        return

    if args.cmd == "combat-reference-audit":
        from gf2_account_import.reference_data import load_index
        from .services.combat_reference_audit import audit_combat_reference
        index = Path(__file__).resolve().parent / 'reference_data' / 'approved_reference' / 'reference_data.json'
        _print(audit_combat_reference(load_index(index)))
        return

    if args.cmd in ("combat-scenario", "combat-effect-scenario", "combat-effect-sequence", "combat-plan-review", "combat-plan-candidates", "combat-remolding-scenario", "combat-remolding-loadout", "combat-remolding-events", "combat-phenomenon-scenario", "combat-remolding-auras", "combat-remolding-replacement", "combat-phenomenon-support", "combat-phenomenon-events", "combat-phenomenon-current", "combat-key-current", "combat-key-effects", "combat-key-events", "combat-key-timeline", "combat-skill-coefficients", "combat-skill-current", "combat-doll-profile", "combat-mirage-catalog", "combat-mirage-lifecycle", "combat-mirage-stats", "combat-doll-formula-operands", "combat-shield-component", "combat-doll-resource-evidence", "combat-doll-skill-graph", "combat-doll-variant-graph", "combat-doll-summon-component", "combat-doll-callback-component", "combat-doll-typed-callback-component", "combat-doll-current", "combat-doll-timeline", "combat-doll-catalog", "combat-doll-skill-term", "combat-doll-skill-components", "combat-doll-skill-damage", "combat-doll-mechanics", "combat-team-buffs", "combat-team-buff-damage", "combat-team-sequence", "combat-team-account", "combat-team-account-round-search", "combat-roster-search", "combat-team-branches", "combat-team-search", "combat-team-round-search", "combat-team-priority-plan", "combat-team-timeline-plan", "combat-team-account-directives", "combat-team-account-loadout-directives", "combat-team-loadout-compare", "combat-team-account-weapon-pool", "combat-team-account-weapon-plans", "combat-team-account-weapon-compare", "combat-team-account-part-pool", "combat-team-account-part-plans", "combat-team-account-part-compare", "combat-team-account-trait-pool", "combat-team-account-trait-plans", "combat-team-account-trait-preview", "combat-team-account-trait-compare", "combat-team-account-joint-pool", "combat-team-account-joint-plans", "combat-team-account-joint-compare", "combat-team-damage-ledger", "combat-team-dummy-plan", "combat-team-dummy-compare", "combat-team-dummy-path-range", "combat-team-dummy-select-path", "combat-team-dummy-account-plan", "combat-team-dummy-cohort-plan", "combat-team-dummy-cohort-compare", "combat-team-dummy-distribution", "combat-team-dummy-hit-compare", "combat-team-dummy-state-compare"):
        from decimal import Decimal
        from .services.combat_scenarios import compare_combat_scenarios
        with Path(args.path).open('rb') as fp:
            raw = fp.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise SystemExit('전투 시나리오 파일은 256 KiB 이하여야 합니다.')
        try:
            scenario = json.loads(raw, parse_float=Decimal)
            keys = {'before', 'after', 'hits'}
            if args.cmd in ("combat-team-damage-ledger", "combat-team-dummy-plan", "combat-team-dummy-compare", "combat-team-dummy-path-range", "combat-team-dummy-select-path", "combat-team-dummy-account-plan", "combat-team-dummy-cohort-plan", "combat-team-dummy-cohort-compare", "combat-team-dummy-distribution", "combat-team-dummy-hit-compare", "combat-team-dummy-state-compare"):
                from .services.doll_combat.damage_ledger import replay_damage_ledger
                from .services.doll_combat.dummy_validation import prepare_dummy_plan, compare_dummy_runs, inspect_dummy_path_range, select_dummy_path, prepare_account_dummy_path, prepare_dummy_cohort, compare_dummy_cohort
                from .services.doll_combat.dummy_hit_validation import inspect_dummy_distribution, compare_dummy_hits
                from .services.doll_combat.dummy_state_validation import compare_dummy_states
                commands = {"combat-team-dummy-state-compare": compare_dummy_states, "combat-team-dummy-distribution": inspect_dummy_distribution, "combat-team-dummy-hit-compare": compare_dummy_hits,
                            "combat-team-damage-ledger": replay_damage_ledger, "combat-team-dummy-plan": prepare_dummy_plan,
                            "combat-team-dummy-compare": compare_dummy_runs, "combat-team-dummy-path-range": inspect_dummy_path_range,
                            "combat-team-dummy-select-path": select_dummy_path,
                            "combat-team-dummy-cohort-plan": prepare_dummy_cohort, "combat-team-dummy-cohort-compare": compare_dummy_cohort}
                if not isinstance(scenario, dict):
                    raise ValueError("허수아비 검증 입력 오류")
                if args.cmd == "combat-team-dummy-account-plan":
                    from .services.account_reference_bridge import read_application_session
                    if set(scenario) != {"account", "path", "protocol"} or not isinstance(scenario["account"],dict):
                        raise ValueError("계정 허수아비 검증 계획 입력 오류")
                    session, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                    _print(prepare_account_dummy_path(bundle, **scenario,
                            panel_session=session if "account_panel_doll_ids" in scenario["account"] else None))
                else:
                    if args.cmd == "combat-team-dummy-compare" and args.runs_csv:
                        from .services.doll_combat.dummy_observation_csv import read_dummy_observation_csv, MAX_BYTES
                        if "runs" in scenario:
                            raise ValueError("실측 JSON 또는 CSV 중 하나만 입력 필요")
                        with Path(args.runs_csv).open('rb') as fp:
                            scenario["runs"] = read_dummy_observation_csv(fp.read(MAX_BYTES+1))
                    if args.cmd == "combat-team-damage-ledger" and "observed_team" in scenario:
                        from .services.doll_combat.team_observed import replay_observed_team_ledger
                        _print(replay_observed_team_ledger(**scenario))
                    elif args.cmd == "combat-team-damage-ledger" and "observed_pair" in scenario:
                        from .services.doll_combat.team_observed_pair import replay_observed_pair_ledger
                        _print(replay_observed_pair_ledger(**scenario))
                    else:
                        _print(commands[args.cmd](**scenario))
            elif args.cmd == "combat-remolding-loadout":
                from .services.combat_remolding_auxiliary import inspect_remolding_loadout
                if not isinstance(scenario,dict) or set(scenario)!={'revision','rolled_option_ids'}:
                    raise ValueError('리몰딩 장착 검사 입력 오류')
                _print(inspect_remolding_loadout(**scenario))
            elif args.cmd == "combat-key-current":
                from .services.account_reference_bridge import read_application_session
                from .services.combat_key_capture import current_key_projection
                if not isinstance(scenario,dict) or set(scenario)!={"revision","doll_ids"}:
                    raise ValueError("현재 키 입력 오류")
                _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(current_key_projection(bundle, **scenario))
            elif args.cmd == "combat-skill-coefficients":
                from .services.combat_skill_coefficients import inspect_skill_coefficients
                if not isinstance(scenario,dict) or set(scenario)!={"revision","skill_ids"}:
                    raise ValueError("스킬 계수 조회 입력 오류")
                _print(inspect_skill_coefficients(**scenario))
            elif args.cmd == "combat-skill-current":
                from .services.account_reference_bridge import read_application_session
                from .services.combat_skill_coefficients import current_skill_coefficients
                if not isinstance(scenario,dict) or set(scenario)!={"revision","doll_ids"}:
                    raise ValueError("현재 스킬 계수 조회 입력 오류")
                _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(current_skill_coefficients(bundle, **scenario))
            elif args.cmd == "combat-team-account":
                from .services.account_reference_bridge import read_application_session
                from .services.doll_combat.team_account import prepare_account_team
                if not isinstance(scenario, dict) or set(scenario) != {"revision", "doll_ids"}:
                    raise ValueError("계정 제대 준비 입력 오류")
                _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(prepare_account_team(bundle, **scenario))
            elif args.cmd == "combat-roster-search":
                from .services.doll_combat.roster_search import search_roster
                required = {"revision", "team_size", "required", "excluded", "templates", "target"}
                optional = {"pool", "offset", "max_teams", "confirmed_account_panel_no_overlap", "path_budget", "path_strategy", "team_budget", "team_strategy", "refine_top", "refine_path_budget", "refine_total_budget", "refine_policy", "turns", "turn_boundary", "auto_mechty_awaken"}
                if not isinstance(scenario, dict) or not required <= set(scenario) <= required | optional:
                    raise ValueError("제대 조합 탐색 입력 오류")
                if args.bundle:
                    from .services.account_reference_bridge import read_application_session
                    session, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                    _print(search_roster(**scenario, bundle=bundle, panel_session=session))
                else:
                    _print(search_roster(**scenario))
            elif args.cmd == "combat-team-account-round-search":
                from .services.account_reference_bridge import read_application_session
                from .services.doll_combat.team_account import search_account_rounds
                required = {"revision", "doll_ids", "model", "tololo_initial", "events", "rounds", "confirm_equipment", "confirm_phenomena"}
                optional = {"account_panel_doll_ids", "confirmed_account_panel_no_overlap"}
                if not isinstance(scenario, dict) or set(scenario) - {"action_library"} not in (required, required | optional, required | optional | {"confirmed_static_callback_panels"}):
                    raise ValueError("계정 제대 다중 턴 탐색 입력 오류")
                session, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                if "account_panel_doll_ids" in scenario:
                    scenario["panel_session"] = session
                _print(search_account_rounds(bundle, **scenario))
            elif args.cmd in ("combat-team-account-joint-pool", "combat-team-account-joint-plans", "combat-team-account-joint-compare"):
                from .services.account_reference_bridge import read_application_session
                from .services.doll_combat.team_account_joint import account_joint_pool, compare_account_joint, enumerate_account_joint_assignments
                session, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                if not isinstance(scenario, dict):
                    raise ValueError("통합 장비 입력 오류")
                if args.cmd == "combat-team-account-joint-pool" and set(scenario) == {"revision", "doll_ids"}:
                    _print(account_joint_pool(bundle, **scenario))
                elif args.cmd == "combat-team-account-joint-plans":
                    fields = {"revision", "doll_ids", "pool_token", "choices_by_part_slot", "choices_by_trait_slot"}
                    if set(scenario) not in (fields, fields | {"choices_by_doll"}):
                        raise ValueError("통합 장비 후보 입력 오류")
                    _print(enumerate_account_joint_assignments(bundle, **scenario))
                elif args.cmd == "combat-team-account-joint-compare":
                    fields = {"account", "pool_token", "variants", "confirmed_set_candidates"}
                    required = {"revision", "doll_ids", "model", "tololo_initial", "events", "rounds", "confirm_equipment", "confirm_phenomena", "account_panel_doll_ids", "confirmed_account_panel_no_overlap"}
                    if not fields <= set(scenario) <= fields | {"shared_conditions", "callback_objective"} or not isinstance(scenario["account"], dict) or set(scenario["account"]) - {"action_library"} != required:
                        raise ValueError("통합 장비 비교 입력 오류")
                    scenario["account"]["panel_session"] = session
                    _print(compare_account_joint(bundle, **scenario))
                else:
                    raise ValueError("통합 장비 입력 오류")
            elif args.cmd in ("combat-team-account-trait-pool", "combat-team-account-trait-plans", "combat-team-account-trait-preview", "combat-team-account-trait-compare"):
                from .services.account_reference_bridge import read_application_session
                from .services.doll_combat.team_account_traits import account_trait_pool, enumerate_account_trait_assignments, preview_account_traits, compare_account_remolding_traits
                session, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                fields = {"revision", "doll_ids"}
                if not isinstance(scenario, dict):
                    raise ValueError("계정 특성 배분 입력 오류")
                if args.cmd == "combat-team-account-trait-pool" and set(scenario) == fields:
                    _print(account_trait_pool(bundle, **scenario))
                elif args.cmd == "combat-team-account-trait-plans" and set(scenario) == fields | {"pool_token", "choices_by_slot"}:
                    _print(enumerate_account_trait_assignments(bundle, **scenario))
                elif args.cmd == "combat-team-account-trait-preview" and set(scenario) == fields | {"pool_token", "assignments"}:
                    _print(preview_account_traits(bundle, **scenario))
                elif args.cmd == "combat-team-account-trait-compare" and set(scenario) in ({"account", "pool_token", "variants"}, {"account", "pool_token", "variants", "shared_conditions"}):
                    account = scenario["account"]
                    required = {"revision", "doll_ids", "model", "tololo_initial", "events", "rounds", "confirm_equipment", "confirm_phenomena"}
                    optional = {"account_panel_doll_ids", "confirmed_account_panel_no_overlap"}
                    if not isinstance(account, dict) or set(account) - {"action_library"} not in (required, required | optional):
                        raise ValueError("계정 전투 입력 오류")
                    if "account_panel_doll_ids" in account:
                        account["panel_session"] = session
                    _print(compare_account_remolding_traits(bundle, **scenario))
                else:
                    raise ValueError("계정 특성 배분 입력 오류")
            elif args.cmd in ("combat-team-account-weapon-pool", "combat-team-account-weapon-plans", "combat-team-account-weapon-compare", "combat-team-account-part-pool", "combat-team-account-part-plans", "combat-team-account-part-compare"):
                from .services.account_reference_bridge import read_application_session
                from .services.doll_combat.team_account_weapons import account_weapon_pool, enumerate_account_weapon_assignments, compare_account_weapons
                from .services.doll_combat.team_account_parts import account_part_pool, enumerate_account_part_assignments, compare_account_parts
                session, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                if not isinstance(scenario, dict):
                    raise ValueError("계정 장비 배분 입력 오류")
                if args.cmd == "combat-team-account-part-pool":
                    if set(scenario) != {"revision", "doll_ids"}:
                        raise ValueError("계정 부착물 선택 입력 오류")
                    _print(account_part_pool(bundle, **scenario))
                elif args.cmd == "combat-team-account-part-plans":
                    if set(scenario) not in ({"revision", "doll_ids", "pool_token", "choices_by_slot"}, {"revision", "doll_ids", "pool_token", "choices_by_slot", "choices_by_doll"}):
                        raise ValueError("계정 부착물 배분 입력 오류")
                    _print(enumerate_account_part_assignments(bundle, **scenario))
                elif args.cmd == "combat-team-account-weapon-pool":
                    if set(scenario) != {"revision", "doll_ids"}:
                        raise ValueError("계정 무기 선택 입력 오류")
                    _print(account_weapon_pool(bundle, **scenario))
                elif args.cmd == "combat-team-account-weapon-plans":
                    if set(scenario) != {"revision", "doll_ids", "pool_token", "choices_by_doll"}:
                        raise ValueError("계정 무기 배분 입력 오류")
                    _print(enumerate_account_weapon_assignments(bundle, **scenario))
                else:
                    required = {"account", "pool_token", "variants", "confirmed_set_candidates", "panel_mode"}
                    if set(scenario) not in (required, required | {"shared_conditions"}) or not isinstance(scenario["account"], dict):
                        raise ValueError("계정 무기 비교 입력 오류")
                    account = scenario["account"]
                    required = {"revision", "doll_ids", "model", "tololo_initial", "events", "rounds", "confirm_equipment", "confirm_phenomena"}
                    optional = {"account_panel_doll_ids", "confirmed_account_panel_no_overlap"}
                    if set(account) - {"action_library"} not in (required, required | optional):
                        raise ValueError("계정 전투 입력 오류")
                    if "account_panel_doll_ids" in account:
                        account["panel_session"] = session
                    compare = compare_account_parts if args.cmd == "combat-team-account-part-compare" else compare_account_weapons
                    _print(compare(bundle, **scenario))
            elif args.cmd == "combat-team-loadout-compare":
                from .services.doll_combat.team_loadout_compare import compare_team_loadouts
                if not isinstance(scenario, dict) or not {"scenario", "variants"} <= set(scenario) <= {"scenario", "variants", "shared_conditions", "callback_objective"}:
                    raise ValueError("제대 장비 비교 입력 오류")
                _print(compare_team_loadouts(**scenario))
            elif args.cmd == "combat-team-priority-plan":
                from .services.doll_combat.team_priority import plan_team_priority
                if not isinstance(scenario, dict) or set(scenario) != {"scenario", "round_priorities", "once_only"}:
                    raise ValueError("제대 우선순위 정책 입력 오류")
                _print(plan_team_priority(**scenario))
            elif args.cmd == "combat-team-account-loadout-directives":
                from .services.account_reference_bridge import read_application_session
                from .services.doll_combat.team_account_policy import plan_account_loadout_directives
                required = {"account", "once_only"}
                bindings = {"round_bindings", "round_orders"}
                if (not isinstance(scenario, dict) or len(set(scenario) & bindings) != 1
                        or not required <= set(scenario) <= required | bindings | {"protocol"}
                        or not isinstance(scenario["account"], dict)):
                    raise ValueError("계정 장착 전술 정책 입력 오류")
                session, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(plan_account_loadout_directives(bundle, **scenario,
                        panel_session=session if "account_panel_doll_ids" in scenario["account"] else None))
            elif args.cmd == "combat-team-account-directives":
                from .services.account_reference_bridge import read_application_session
                from .services.doll_combat.team_account_policy import plan_account_directives
                if not isinstance(scenario, dict) or set(scenario) not in (
                        {"scenario", "round_bindings", "once_only"}, {"scenario", "round_orders", "once_only"}):
                    raise ValueError("계정 전술 지침 연결 입력 오류")
                _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(plan_account_directives(bundle, **scenario))
            elif args.cmd == "combat-team-timeline-plan":
                from .services.doll_combat.team_priority import plan_team_timeline
                if not isinstance(scenario, dict) or set(scenario) != {"scenario", "round_slots", "once_only"}:
                    raise ValueError("제대 시간 순서 정책 입력 오류")
                _print(plan_team_timeline(**scenario))
            elif args.cmd == "combat-team-round-search":
                from .services.doll_combat.team_round_search import search_team_rounds
                if not isinstance(scenario, dict) or set(scenario) - {"action_library"} != {"revision", "members", "model", "tololo_initial", "events", "rounds"}:
                    raise ValueError("제대 다중 턴 탐색 입력 오류")
                _print(search_team_rounds(**scenario))
            elif args.cmd == "combat-team-search":
                from .services.doll_combat.team_search import search_team_orders
                if not isinstance(scenario, dict) or set(scenario) != {"revision", "members", "model", "tololo_initial", "events", "actions", "action_count"}:
                    raise ValueError("제대 자동 탐색 입력 오류")
                _print(search_team_orders(**scenario))
            elif args.cmd == "combat-team-branches":
                from .services.doll_combat.team_branches import compare_team_branches
                if not isinstance(scenario, dict) or set(scenario) != {"revision", "members", "model", "tololo_initial", "events", "branches"}:
                    raise ValueError("제대 분기 입력 오류")
                _print(compare_team_branches(**scenario))
            elif args.cmd == "combat-team-sequence":
                from .services.doll_combat.team_sequence import replay_team_sequence
                fields = {"revision", "members", "model", "tololo_initial", "events"}
                if not isinstance(scenario, dict) or not fields <= set(scenario) <= fields | {"formula_observations", "record_observations"}:
                    raise ValueError("제대 순서 입력 오류")
                _print(replay_team_sequence(**scenario))
            elif args.cmd == "combat-team-buff-damage":
                from .services.doll_combat.buff_damage import compare_team_buff_damage
                if not isinstance(scenario, dict) or set(scenario) != {"revision", "members", "model", "events", "hits"}:
                    raise ValueError("제대 버프 피해 입력 오류")
                _print(compare_team_buff_damage(**scenario))
            elif args.cmd == "combat-team-buffs":
                from .services.doll_combat.active_buffs import replay_team_buffs
                if not isinstance(scenario,dict) or set(scenario) not in ({"revision","members","summation_model","events"}, {"revision","members","summation_model","events","reference_bases"}):
                    raise ValueError("제대 버프 입력 오류")
                _print(replay_team_buffs(**scenario))
            elif args.cmd == "combat-doll-mechanics":
                from .services.doll_combat.mechanics import resolve_doll_mechanics
                if not isinstance(scenario, dict) or set(scenario) != {"revision", "doll_id", "rank", "mechanic", "state"}:
                    raise ValueError("인형 고유 상태 입력 오류")
                _print(resolve_doll_mechanics(**scenario))
            elif args.cmd == "combat-doll-catalog":
                from .services.doll_combat.profile import doll_combat_catalog
                if not isinstance(scenario,dict) or set(scenario)!={"revision"}:
                    raise ValueError("인형 카탈로그 입력 오류")
                _print(doll_combat_catalog(**scenario))
            elif args.cmd == "combat-doll-skill-term":
                from .services.doll_combat.profile import resolve_doll_skill_term
                if not isinstance(scenario,dict) or not {"revision","doll_id","rank","skill_id"} <= set(scenario) <= {"revision","doll_id","rank","skill_id","spent_points"}:
                    raise ValueError("인형 스킬 계수 입력 오류")
                _print(resolve_doll_skill_term(**scenario))
            elif args.cmd == "combat-doll-skill-components":
                from .services.doll_combat.profile import resolve_doll_skill_components
                if not isinstance(scenario, dict) or set(scenario) != {"revision", "doll_id", "rank", "skill_id", "second_target_stacks"}:
                    raise ValueError("인형 다중 피해 구성 입력 오류")
                _print(resolve_doll_skill_components(**scenario))
            elif args.cmd == "combat-doll-skill-damage":
                from .services.doll_combat.damage import compare_doll_skill_damage
                if not isinstance(scenario, dict) or set(scenario) != {"revision", "doll_id", "stacking_model", "before", "after", "before_selection", "after_selection", "hits"}:
                    raise ValueError("인형 피해 비교 입력 오류")
                _print(compare_doll_skill_damage(**scenario))
            elif args.cmd == "combat-doll-resource-evidence":
                from .services.doll_combat.skill_sources import skill_resource_evidence
                if not isinstance(scenario, dict) or set(scenario) != {"revision", "doll_id", "rank"}:
                    raise ValueError("인형 지수 원본 참조 입력 오류")
                _print(skill_resource_evidence(**scenario))
            elif args.cmd == "combat-doll-skill-graph":
                from .services.doll_combat.skill_graph import inspect_doll_skill_graph
                if not isinstance(scenario,dict) or not {"revision","doll_id","rank","root_type","root_id"} <= set(scenario) <= {"revision","doll_id","rank","root_type","root_id","max_depth"}:
                    raise ValueError("인형 스킬 그래프 입력 오류")
                _print(inspect_doll_skill_graph(**scenario))
            elif args.cmd == "combat-doll-variant-graph":
                from .services.doll_combat.skill_graph import compare_variant_graph
                if not isinstance(scenario,dict) or not {"revision","doll_id","rank","source_skill_id","variant_skill_id"} <= set(scenario) <= {"revision","doll_id","rank","source_skill_id","variant_skill_id","max_depth"}:
                    raise ValueError("교체 스킬 그래프 입력 오류")
                _print(compare_variant_graph(**scenario))
            elif args.cmd in ("combat-doll-callback-component", "combat-doll-typed-callback-component"):
                from .services.doll_combat.callback_components import observed_single_callback_component
                required = {"revision", "doll_id", "rank", "buff_id", "skill_id", "effective_attack", "activation_observed"}
                if not isinstance(scenario, dict) or not required <= set(scenario) <= required | {"damage_context"}:
                    raise ValueError("후속 공격 관측 입력 오류")
                if "damage_context" in scenario and scenario["damage_context"] is None:
                    raise ValueError("피해 계산 조건 필요")
                if args.cmd == "combat-doll-typed-callback-component":
                    from .services.doll_combat.typed_callbacks import observed_typed_callback_component
                    _print(observed_typed_callback_component(**scenario))
                else:
                    _print(observed_single_callback_component(**scenario))
            elif args.cmd == "combat-doll-summon-component":
                from .services.doll_combat.summon_sources import observed_summon_component, observed_summon_basis_component
                fields = {"revision","doll_id","rank","root_type","root_id","source_type","source_id","summon_command_index","summon_model_id","skill_id","attack_command_index"}
                if not isinstance(scenario,dict):
                    raise ValueError("소환물 원본 명령 입력 오류")
                if set(scenario)==fields|{"basis_observation"}:
                    _print(observed_summon_basis_component(**scenario))
                elif set(scenario)==fields|{"summon_attack"}:
                    _print(observed_summon_component(**scenario))
                else:
                    raise ValueError("소환물 원본 명령 입력 오류")
            elif args.cmd == "combat-shield-component":
                from .services.doll_combat.shield_components import calculate_shield_component
                if not isinstance(scenario, dict) or set(scenario)!={"revision","buff_id","operands","confirmed"}:
                    raise ValueError("보호막 성분 입력 오류")
                _print(calculate_shield_component(**scenario))
            elif args.cmd == "combat-doll-formula-operands":
                from .services.doll_combat.raw_formula_operands import calculate_formula_operands
                fields = {"revision","doll_id","rank","formula_id","confirmed"}
                if isinstance(scenario,dict) and set(scenario)==fields|{"operands"}:
                    _print(calculate_formula_operands(**scenario))
                elif isinstance(scenario,dict) and set(scenario)==fields|{"snapshot","bindings"}:
                    from .services.doll_combat.formula_context import calculate_formula_context
                    _print(calculate_formula_context(**scenario))
                elif isinstance(scenario,dict) and set(scenario)=={"revision","members","events","initial_units","queries","confirmed"}:
                    from .services.doll_combat.formula_ledger import calculate_formula_ledger
                    _print(calculate_formula_ledger(**scenario))
                else:
                    raise ValueError("원본 수식 관측 입력 오류")
            elif args.cmd == "combat-mirage-catalog":
                from .services.doll_combat.mirage_sources import mirage_catalog
                if not isinstance(scenario,dict) or set(scenario)!={"revision"}:
                    raise ValueError("분신 참조 입력 오류")
                _print(mirage_catalog(**scenario))
            elif args.cmd == "combat-mirage-lifecycle":
                from .services.doll_combat.mirage_lifecycle import replay_mirage_lifecycle
                if not isinstance(scenario,dict) or set(scenario)!={"revision","doll_id","rank","owner_id","events","confirmed"}:
                    raise ValueError("분신 생명주기 관측 입력 오류")
                _print(replay_mirage_lifecycle(**scenario))
            elif args.cmd == "combat-mirage-stats":
                from .services.doll_combat.mirage_sources import compare_mirage_stats
                if not isinstance(scenario,dict) or set(scenario)!={"revision","doll_id","rank","model_id","frame_id","source_unit_id","mirage_unit_id","observations","confirmed"}:
                    raise ValueError("분신 능력치 관측 입력 오류")
                _print(compare_mirage_stats(**scenario))
            elif args.cmd == "combat-doll-profile":
                from .services.doll_combat.profile import doll_combat_profile
                if not isinstance(scenario,dict) or set(scenario)!={"revision","doll_id","rank"}:
                    raise ValueError("인형 프로필 입력 오류")
                _print(doll_combat_profile(**scenario))
            elif args.cmd == "combat-doll-current":
                from .services.account_reference_bridge import read_application_session
                from .services.doll_combat.profile import current_doll_combat_profiles
                if not isinstance(scenario,dict) or set(scenario)!={"revision","doll_ids"}:
                    raise ValueError("현재 인형 프로필 입력 오류")
                _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(current_doll_combat_profiles(bundle, **scenario))
            elif args.cmd == "combat-doll-timeline":
                from .services.doll_combat.profile import replay_doll_timeline
                if not isinstance(scenario,dict) or set(scenario)!={"revision","doll_id","rank","key_ids","initial_points","point_cap","initial_cooldowns","events"}:
                    raise ValueError("인형 타임라인 입력 오류")
                _print(replay_doll_timeline(**scenario))
            elif args.cmd == "combat-key-timeline":
                from .services.combat_key_timeline import replay_key_timeline
                if not isinstance(scenario,dict) or set(scenario)!={"revision","key_ids","initial_points","point_cap","initial_cooldowns","events"}:
                    raise ValueError("키 타임라인 입력 오류")
                _print(replay_key_timeline(**scenario))
            elif args.cmd == "combat-key-events":
                from .services.combat_key_events import replay_key_events
                if not isinstance(scenario,dict) or set(scenario)!={"revision","key_ids","events"}:
                    raise ValueError("키 이벤트 입력 오류")
                _print(replay_key_events(**scenario))
            elif args.cmd == "combat-key-effects":
                from .services.combat_key_effects import resolve_key_effects
                if not isinstance(scenario,dict) or set(scenario) not in ({"revision","key_ids","confirmations"},{"revision","key_ids","confirmations","hit_state"}):
                    raise ValueError("키 효과 입력 오류")
                _print(resolve_key_effects(**scenario))
            elif args.cmd == "combat-phenomenon-current":
                from .services.account_reference_bridge import read_application_session
                from .services.combat_phenomenon_capture import current_phenomenon_projection
                if not isinstance(scenario,dict) or set(scenario)!={"revision","doll_ids"}:
                    raise ValueError("현재 현상 입력 오류")
                _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(current_phenomenon_projection(bundle, **scenario))
            elif args.cmd == "combat-phenomenon-support":
                from .services.combat_phenomenon_support import resolve_phenomenon_support
                if not isinstance(scenario,dict) or set(scenario)!={"revision","members","own_states","receipts"}:
                    raise ValueError("현상 보조 효과 입력 오류")
                _print(resolve_phenomenon_support(**scenario))
            elif args.cmd == "combat-phenomenon-events":
                from .services.combat_phenomenon_support import replay_phenomenon_events
                if not isinstance(scenario,dict) or set(scenario)!={"revision","members","events"}:
                    raise ValueError("현상 이벤트 입력 오류")
                _print(replay_phenomenon_events(**scenario))
            elif args.cmd == "combat-phenomenon-scenario":
                from .services.combat_phenomenon_effects import compare_phenomenon_hit_scenarios
                keys |= {"revision", "stacking_model", "before_skill_ids", "after_skill_ids"}
                if not isinstance(scenario,dict) or set(scenario)!=keys:
                    raise ValueError("현상 비교 입력 오류")
                _print(compare_phenomenon_hit_scenarios(**scenario))
            elif args.cmd == "combat-remolding-replacement":
                from .services.account_reference_bridge import read_application_session
                from .services.combat_remolding_capture import preview_single_remolding_replacement
                if not isinstance(scenario,dict) or set(scenario)!={"doll_id","slot","replacement_uid"}:
                    raise ValueError("리몰딩 교체 입력 오류")
                _, bundle = read_application_session(Path(args.bundle), include_bundle=True)
                _print(preview_single_remolding_replacement(bundle, **scenario))
            elif args.cmd == "combat-remolding-auras":
                from .services.combat_remolding_auxiliary import inspect_remolding_auras
                if not isinstance(scenario,dict) or set(scenario)!={"revision","members","selected_providers"}:
                    raise ValueError("리몰딩 오라 입력 오류")
                _print(inspect_remolding_auras(**scenario))
            elif args.cmd == "combat-remolding-events":
                from .services.combat_remolding_dynamic import replay_remolding_events
                if not isinstance(scenario,dict) or set(scenario)!={"revision","rolled_option_ids","initial","events"}:
                    raise ValueError("리몰딩 이벤트 입력 오류")
                _print(replay_remolding_events(**scenario))
            elif args.cmd == "combat-remolding-scenario":
                from .services.combat_remolding_effects import compare_remolding_hit_scenarios
                keys |= {"revision", "stacking_model", "before_option_ids", "after_option_ids"}
                if not isinstance(scenario, dict) or set(scenario) != keys:
                    raise ValueError("리몰딩 비교 형식 오류")
                _print(compare_remolding_hit_scenarios(**scenario))
            elif args.cmd == "combat-plan-candidates":
                from .services.combat_plan_candidates import compare_plan_candidates
                if not isinstance(scenario,dict) or set(scenario)!={"schema","candidates"}:
                    raise ValueError("후보 비교 형식 오류")
                _print(compare_plan_candidates(**scenario))
            elif args.cmd == "combat-plan-review":
                from .services.combat_plan_review import compare_plan_review
                if not isinstance(scenario,dict) or set(scenario) != {"schema","revision","stacking_model","members","scenarios"}:
                    raise ValueError("제대 비교 형식 오류")
                _print(compare_plan_review(**scenario))
            elif args.cmd == "combat-effect-sequence":
                from .services.combat_effect_sequence import compare_effect_sequence
                keys |= {"revision", "stacking_model", "equipment"}
                if not isinstance(scenario, dict) or set(scenario) != keys:
                    raise ValueError("이벤트 시나리오 형식 오류")
                _print(compare_effect_sequence(**scenario))
            elif args.cmd == "combat-effect-scenario":
                from .services.combat_effect_rules import compare_effect_scenarios
                keys |= {'revision', 'stacking_model'}
                if not isinstance(scenario, dict) or set(scenario) != keys:
                    raise ValueError('효과 시나리오 형식 오류')
                _print(compare_effect_scenarios(**scenario))
            else:
                if not isinstance(scenario, dict) or set(scenario) != keys:
                    raise ValueError('시나리오 형식 오류')
                _print(compare_combat_scenarios(**scenario))
        except (ValueError, TypeError) as exc:
            raise SystemExit(str(exc)) from exc
        return

    if args.cmd == "gui":
        from .qtgui import main as gui_main
        gui_main(args.db)
        return

    from .runtime_paths import SessionBusy, application_session
    try:
        with application_session(args.db):
            # Repeat after acquiring the lock to close the startup/update race.
            recovery_message = interrupted_update_message()
            if recovery_message:
                raise SystemExit(recovery_message)
            from .services.data_backup import pending_restore_info
            pending = pending_restore_info(Path(args.db).parent)
            if pending is not None:
                raise SystemExit("예약된 백업 복원을 GUI에서 완료하거나 취소하세요.")
            from .services.remote_catalog import RemoteCatalogBootstrap
            RemoteCatalogBootstrap(Path(args.db).parent).recover_interrupted_install()
            with Repository(args.db) as repo:
                reference.configure_override_root(repo.path.parent)
                _handle_repository_command(repo, args)
    except SessionBusy as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
