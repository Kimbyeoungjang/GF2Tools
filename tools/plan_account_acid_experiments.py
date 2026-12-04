"""Plan offline damage experiments using a validated current account CSV ZIP."""
import argparse
import json
from pathlib import Path

from gfl2tool.atomic_io import atomic_write_bytes
from gfl2tool.services.account_reference_bridge import read_application_session
from gfl2tool.services.doll_combat.acid_account_experiments import plan_account_acid_experiments
from gfl2tool.services.doll_combat.acid_account_weapon_experiments import plan_account_acid_weapon_experiments

from gfl2tool.services.doll_combat.acid_account_slot_experiments import plan_account_acid_slot_experiments
from gfl2tool.services.doll_combat.acid_account_joint_experiments import plan_account_acid_joint_experiments


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--joint-variants', action='store_true', help='제대 전체 장비 조합 비교 (choices 또는 auto_search)' )
    modes.add_argument('--slot-variants', action='store_true', help='미장착 부착물·공용키·리몰딩 단일 슬롯 비교')
    modes.add_argument('--weapon-variants', action='store_true', help='현재 및 미장착 무기 후보 비교')
    args = parser.parse_args()
    if args.output.resolve() in (args.input.resolve(), args.bundle.resolve()):
        parser.error('입력 파일을 출력으로 덮어쓸 수 없습니다.')
    payload = json.loads(args.input.read_text(encoding='utf-8-sig'))
    session, bundle = read_application_session(args.bundle, include_bundle=True)
    planner = plan_account_acid_weapon_experiments if args.weapon_variants else plan_account_acid_experiments
    if args.slot_variants or args.joint_variants:
        planner = plan_account_acid_joint_experiments if args.joint_variants else plan_account_acid_slot_experiments
        # Only the same locally imported session may supply a static projection.
        if "panel_session" in payload:
            parser.error("패널 세션은 CSV 가져오기 결과만 사용합니다.")
        payload["panel_session"] = session if "panel" in session else None
    result = planner(bundle, **payload)
    atomic_write_bytes(args.output, (json.dumps(result, ensure_ascii=False, indent=2)+'\n').encode('utf-8'))


if __name__ == '__main__':
    main()
