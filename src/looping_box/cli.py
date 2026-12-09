"""One `looping-box` entry point over the existing tools (the old console scripts keep working)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable

from . import __version__, bundle, doctor, gate, phase1, report, review, scaffold, supervisor, worker
from ._util import default_root

USAGE = """usage: looping-box <command> [args]

  init [DIR] [--profile notes|deals]  create a workspace with default config (never overwrites);
                        the notes profile holds fewer everyday words
  run [--root R]        ingest the inbox, then one supervisor pass (what ./startday.sh does)
  status                supervisor status, including live pending reviews
  review [--root R] <sub>  list | next | show | approve | reject | key | audit
                           Approval makes the item eligible for local drafting only.
  worker <id>           run one worker pass (context_builder | execution_engine)
  gate [--root R] explain FILE | eval DIR
                        why a file would be held; score the gate on DIR/hold and DIR/pass
  export --out F.tar.gz  evidence bundle: config, decisions, verifier results, drafts, logs
  backup --out F.tar.gz  whole workspace except .env; restore F.tar.gz DIR into an empty DIR
  verify F.tar.gz       check bundle hashes, audit chains, and (with the key) decision signatures
  anchor [--to FILE | --check FILE]  record or check audit-chain heads outside the workspace
  doctor                read-only health check with remedies
  report [--since D]    audit logs and decisions as one markdown summary
  phase1, supervisor    low-level entry points (same flags as looping-box-phase1 / -supervisor)
  --version             print the installed version

Root: --root > LOOPING_BOX_ROOT > cwd. init [DIR] uses DIR (default cwd).
run accepts only --root; custom paths belong to phase1.
"""

_TOOLS: dict[str, Callable[[], int]] = {
    "phase1": phase1.main,
    "supervisor": supervisor.main,
    "review": review.main,
    "worker": worker.main,
    "doctor": doctor.main,
    "report": report.main,
    "init": scaffold.main,
    "gate": gate.main,
    **{name: (lambda name=name: bundle.main(name)) for name in ("export", "backup", "verify", "restore", "anchor")},
}


def _call(command: str, entry: Callable[[], int], args: list[str]) -> int:
    saved = sys.argv
    sys.argv = [f"looping-box {command}", *args]
    try:
        return entry()
    finally:
        sys.argv = saved


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help", "help"}:
        print(USAGE)
        return 0
    if args[0] in {"--version", "-V", "version"}:
        print(f"looping-box {__version__}")
        return 0
    command, rest = args[0], args[1:]

    if command == "run":
        parser = argparse.ArgumentParser(prog="looping-box run")
        parser.add_argument("--root", default=default_root())
        known = parser.parse_args(rest)
        try:
            root = str(Path(known.root).expanduser().resolve())
        except (ValueError, OSError, RuntimeError) as exc:
            print(f"invalid_root: {known.root}: {exc}", file=sys.stderr)
            return 1
        code = _call("phase1", phase1.main, ["--root", root])
        if code:
            return code
        return _call("supervisor", supervisor.main, ["--root", root, "--once"])
    if command == "status":
        return _call("status", supervisor.main, ["--status", *rest])
    if command in _TOOLS:
        return _call(command, _TOOLS[command], rest)

    print(f"looping-box: unknown command {command!r}\n\n{USAGE}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
