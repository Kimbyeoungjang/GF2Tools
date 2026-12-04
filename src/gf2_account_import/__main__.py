import argparse
import json
from .backup_preflight import check_backup, exit_code

def main():
    parser = argparse.ArgumentParser(description="Check local GF2 account backup")
    parser.add_argument("bundle")
    parser.add_argument("--reference-index")
    args = parser.parse_args()
    report = check_backup(args.bundle, reference_index=args.reference_index)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return exit_code(report)

if __name__ == "__main__":
    raise SystemExit(main())
