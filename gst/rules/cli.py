"""Inspect gst_rules.yaml.  Usage: python -m gst.rules.cli --unverified"""
from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from gst.rules.config import load_rules


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect gst_rules.yaml")
    parser.add_argument("--unverified", action="store_true", help="list values not yet verified")
    args = parser.parse_args(argv)
    rules = load_rules()
    print(f"rules_version {rules.rules_version}")
    if args.unverified:
        pending = rules.unverified()
        print(f"{len(pending)} unverified value(s):")
        for v in pending:
            print(f"- {v.key} (from {v.effective_from}): {v.todo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
