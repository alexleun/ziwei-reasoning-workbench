"""Unified verification entry point for the clean-room workbench."""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FAST_COMMANDS = [
    ("anshing rules validate", ["zwds.rules", "validate"]),
    ("knowledge index validate", ["scripts.kb.index", "validate"]),
    ("classical clauses validate", ["scripts.kb.clauses", "validate"]),
    ("derived classical/method rules check", ["scripts.kb.compile_classical_rules", "--check"]),
    ("quanshu claim rules check", ["scripts.kb.compile_quanshu_claim_rules", "--check"]),
    ("quanshu refined rules check", ["scripts.kb.compile_quanshu_refined_rules", "--check"]),
    ("rule audit report check", ["scripts.kb.rule_audit", "--check"]),
    ("agent tools validate", ["scripts.kb.agent_tools", "validate"]),
    ("practice loop validate", ["scripts.kb.practice", "validate"]),
]

FULL_EXTRA_COMMANDS = [
    ("full unittest", ["unittest", "discover", "-s", "tests", "-q"]),
]


def run_command(label: str, args: list[str]) -> bool:
    started = time.monotonic()
    proc = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)
    elapsed = time.monotonic() - started
    if proc.returncode != 0:
        print(f"[FAIL] {label} ({elapsed:.1f}s)", file=sys.stderr)
        if proc.stdout.strip():
            print(proc.stdout.strip(), file=sys.stderr)
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)
        return False
    print(f"[ok] {label} ({elapsed:.1f}s)")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified clean-room verification")
    parser.add_argument("profile", choices=["fast", "full"])
    parser.add_argument("tests", nargs="*", help="optional unittest module targets (fast profile)")
    args = parser.parse_args(argv)
    started = time.monotonic()
    commands = list(FAST_COMMANDS)
    if args.profile == "full":
        commands.extend(FULL_EXTRA_COMMANDS)
    elif args.tests:
        commands.append((f"unittest {' '.join(args.tests)}", ["unittest", *args.tests, "-q"]))
    for label, module_args in commands:
        if not run_command(label, ["-m", *module_args]):
            return 1
    print(f"all checks passed ({args.profile}, {time.monotonic() - started:.1f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
