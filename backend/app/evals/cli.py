"""Command line for evals.

    python -m app.evals.cli run --mode fake            # CI: no network, no cost
    python -m app.evals.cli run --mode live --case acme-robotics    # costs money
    python -m app.evals.cli export-feedback --deal <id> --out fixtures/<new-case>

Exit code 0 when the gate passes, 1 when it does not.
"""

import argparse
import json
import sys
import uuid
from pathlib import Path

from app.config import get_settings
from app.db import get_session_factory
from app.log import configure_logging


def _run(args: argparse.Namespace) -> int:
    from app.evals.runner import run_suite

    settings = get_settings()
    if args.mode == "live" and settings.llm_mode == "fake":
        sys.stderr.write("LLM_MODE is fake; set LLM_MODE=live for a live eval.\n")
        return 2
    record = run_suite(settings, get_session_factory(), mode=args.mode, only=args.case)
    summary = {k: v for k, v in record.metrics.items()}
    sys.stdout.write(json.dumps(summary, indent=2, default=str) + "\n")
    for case in record.cases:
        line = (
            f"{case['name']}: label {case['fit_label']} (expected {case['expected_fit_label']}), "
            + (
                f"deep label {case['deep_fit_label']} "
                f"(expected {case['expected_deep_fit_label']}), "
                if case.get("expected_deep_fit_label") or case.get("deep_fit_label")
                else ""
            )
            + f"claims {case['claims_found']}/{case['claims_expected']}, "
            f"conflicts {case['conflicts_found']}/{case['conflicts_expected']}, "
            f"shown citations {case['shown_citations_ok']}/{case['shown_citations']}, "
            f"{case.get('model_calls', 0)} model calls, ${case.get('cost_usd', 0.0):.4f}"
        )
        if case["error"]:
            line += f" ERROR {case['error']}"
        sys.stdout.write(line + "\n")
        if case["label_agrees"] is False:
            for reason in case["outcome"].get("fit_reasoning", []):
                sys.stdout.write(f"    {reason}\n")
    return 0 if record.passed_gate else 1


def _export(args: argparse.Namespace) -> int:
    from app.evals.feedback import export_case

    path = export_case(get_session_factory(), uuid.UUID(args.deal), Path(args.out))
    sys.stdout.write(f"Wrote {path}\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    parser = argparse.ArgumentParser(prog="app.evals.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the golden suite")
    run.add_argument("--mode", choices=("fake", "live"), default="fake")
    run.add_argument("--case", default=None)
    run.set_defaults(handler=_run)
    export = commands.add_parser("export-feedback", help="turn a reviewed deal into a case")
    export.add_argument("--deal", required=True)
    export.add_argument("--out", required=True)
    export.set_defaults(handler=_export)
    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
