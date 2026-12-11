"""Command line entry for route, triage, gate, and the demo pipeline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from orca_governor.pipeline import check_expect, dump_data, load_case, render_report, route_case, run_case, triage_case


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="orca-governor",
        description="Budgeted routing, evidence triage, assurance, and a single-commit gate.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("route", "triage", "gate", "pipeline"):
        command = sub.add_parser(name)
        command.add_argument("case", type=Path)
    demo = sub.add_parser("demo")
    demo.add_argument("--root", type=Path, default=None, help="Repository root that contains examples/fixtures.")
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            return _demo(_root(args.root))
        case = load_case(args.case)
        if args.command == "route":
            print(dump_data(route_case(case)))
            return 0
        if args.command == "triage":
            print(dump_data(triage_case(case)))
            return 0
        result = run_case(case)
        if args.command == "gate":
            print(dump_data({"assurance": result["assurance"], "gate": result["gate"], "state": result["state"].to_dict()}))
            return 0
        print(render_report(result))
        problems = check_expect(case, result)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 1
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


def _root(value: Path | None) -> Path:
    if value is not None:
        return value
    return Path(__file__).resolve().parents[2]


def _demo(root: Path) -> int:
    fixtures = root / "examples" / "fixtures"
    failed = False
    for name in ("blocked_case.json", "passed_case.json"):
        case = load_case(fixtures / name)
        result = run_case(case)
        print(render_report(result))
        print()
        problems = check_expect(case, result)
        if problems:
            failed = True
            print("\n".join(problems), file=sys.stderr)
    return 1 if failed else 0
