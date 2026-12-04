"""Offline, read-only CLI companion to the GF2Tools APC analyzer.

    python tools/analyze_apc.py 'APC:...'
    python tools/analyze_apc.py --json 'APC:...'
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gfl2tool.services.apc_share import compare_apc_shares, decode_apc  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GF2 APC 공유 코드 읽기 전용 분석")
    parser.add_argument("code", help="APC:... 코드")
    parser.add_argument("--json", action="store_true", help="구조화된 JSON 결과 출력")
    parser.add_argument("--compare", metavar="APC", help="두 번째 APC 코드와 원시 필드·행동 배열 비교")
    args = parser.parse_args(argv)
    try:
        parsed = decode_apc(args.code)
        compared = decode_apc(args.compare) if args.compare is not None else None
    except ValueError as exc:
        parser.error(str(exc))
    result = {
        "version": parsed.version,
        "doll_id_candidate": parsed.doll_id_candidate,
        "character_key": parsed.character_key,
        "character_variant": parsed.character_variant,
        "metadata_word": parsed.metadata_word,
        "actions_raw": list(parsed.actions_raw),
        "known_skills": list(parsed.skills),
        "unknown_action_words": list(parsed.unknown_words),
        "special_action_candidates": [
            {"position": position, "raw": word, "skill_candidate": skill, "suffix": suffix}
            for position, word, skill, suffix in parsed.special_action_candidates
        ],
        "raw_hex": parsed.raw.hex(" ").upper(),
        "confidence": "partial inferred format; unknown values are preserved",
    }
    if compared is not None:
        delta = compare_apc_shares(parsed, compared)
        result["comparison"] = {
            "before_doll_id": parsed.doll_id_candidate,
            "after_doll_id": compared.doll_id_candidate,
            "before_metadata_word": parsed.metadata_word,
            "after_metadata_word": compared.metadata_word,
            "same_doll_id": delta.same_doll_id,
            "same_character_variant": delta.same_character_variant,
            "state": delta.state,
            "changed_header_fields": list(delta.changed_header_fields),
            "before_count": delta.length_before,
            "after_count": delta.length_after,
            "common_prefix": delta.common_prefix,
            "common_suffix": delta.common_suffix,
            "action_changes": [
                {
                    "kind": edit.kind,
                    "before_positions": [edit.before_start, edit.before_end],
                    "after_positions": [edit.after_start, edit.after_end],
                    "before_raw": list(edit.before_raw),
                    "after_raw": list(edit.after_raw),
                }
                for edit in delta.action_changes
            ],
        }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("인형 ID 후보:", result["doll_id_candidate"])
        print("헤더 메타데이터(미해독):", f"0x{parsed.metadata_word:04X}")
        print("스킬 순서(미해독은 ?):", parsed.sequence_label)
        print("원시 행동값:", ", ".join(map(str, parsed.actions_raw)))
        if parsed.unknown_words:
            print("미해독 값:", ", ".join(map(str, parsed.unknown_words)))
        if parsed.special_action_candidates:
            print("미확정 계열 후보 (위치/원시값/스킬 후보/하위값):", parsed.special_action_candidates)
        if compared is not None:
            delta = result["comparison"]
            print("APC 비교:", delta["state"], "· 헤더 차이:", ", ".join(delta["changed_header_fields"]) or "없음")
            print("공통 행동 접두/접미:", delta["common_prefix"], delta["common_suffix"])
            for change in delta["action_changes"]:
                print("  -", change["kind"], change["before_positions"], "→", change["after_positions"],
                      change["before_raw"], "→", change["after_raw"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
