"""Read-only gate tools: explain why a file would be held, and score the gate on samples.

Uses the workspace SOP and action classes exactly as phase1 does; writes nothing, takes no lock.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ._util import default_root, resolve_under_root
from .action_policy import SECRET_REASON, _classify, _read_action_config, find_secrets, match_keywords
from .phase1 import DEFAULT_SOP_PATH, _derive_change, _snapshot_input, _validated_sop
from .paths import source_files


def _verdict(sop: dict, path: Path) -> tuple[list[str], str | None]:
    extensions = {extension.lower() for extension in sop["allowed_extensions"]}
    if path.name.startswith(".") or path.suffix.lower() not in extensions:
        raise ValueError(f"file is outside the workspace input policy: {path}")
    snapshot = _snapshot_input(path, sop["max_file_bytes"])
    return _derive_change(path, path.name, sop, snapshot=snapshot)["review_reasons"], snapshot[2]


def explain(root: Path, path: Path) -> int:
    sop = _validated_sop(root, resolve_under_root(root, DEFAULT_SOP_PATH))
    reasons, source = _verdict(sop, path)
    if not reasons:
        print(f"clear: {path} (no gate keyword or secret pattern)")
        return 0
    config = _read_action_config(root)
    print(f"held: {path}")
    for reason in reasons:
        print(f"  {reason} -> {_classify(config, reason)}")
    keywords = sop["boundary_gate"]["requires_review_keywords"]
    secrets = iter(find_secrets(source or ""))
    secret = next(secrets, None)
    offset = 0
    located = set()
    for number, line in enumerate((source or "").splitlines(keepends=True), 1):
        hits = match_keywords(line, keywords)
        if secret is not None and secret.start() < offset + len(line):
            hits.append(SECRET_REASON)
            while secret is not None and secret.start() < offset + len(line):
                secret = next(secrets, None)
        offset += len(line)
        if hits:
            located.update(hits)
            print(f"  line {number}: {','.join(hits)}")
    if source is not None and (unlocated := [reason for reason in reasons if reason not in located]):
        print("  matched in decoded or multiline text; no exact source line: " + ",".join(unlocated))
    return 2


def evaluate(root: Path, samples: Path) -> int:
    sop = _validated_sop(root, resolve_under_root(root, DEFAULT_SOP_PATH))
    extensions = {extension.lower() for extension in sop["allowed_extensions"]}
    groups = {name: source_files(samples / name, extensions) for name in ("hold", "pass")}
    if not all(groups.values()):
        print(f"error: gate_error: both {samples}/hold and {samples}/pass need supported input files", file=sys.stderr)
        return 1
    misses = [p for p in groups["hold"] if not _verdict(sop, p)[0]]
    false_alarms = [(p, r) for p in groups["pass"] if (r := _verdict(sop, p)[0])]
    print(f"caught {len(groups['hold']) - len(misses)}/{len(groups['hold'])} hold samples; "
          f"{len(false_alarms)}/{len(groups['pass'])} false alarms")
    for path in misses:
        print(f"  miss: {path.relative_to(samples / 'hold')}")
    for path, reasons in false_alarms:
        print(f"  false alarm: {path.relative_to(samples / 'pass')} reasons={','.join(reasons)}")
    return 2 if misses or false_alarms else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only gate checks against this workspace's SOP.")
    parser.add_argument("--root", default=default_root(), help="Workspace root (default: $LOOPING_BOX_ROOT, else cwd).")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("explain", help="Why FILE would be held (exit 2) or pass (exit 0).").add_argument("file")
    sub.add_parser("eval", help="Score the gate on DIR/hold/* and DIR/pass/* (exit 2 on any miss or false alarm).").add_argument("dir")
    args = parser.parse_args()
    try:
        root = Path(args.root).expanduser().resolve()
        if args.command == "explain":
            return explain(root, Path(args.file).expanduser())
        return evaluate(root, Path(args.dir).expanduser().resolve())
    except (ValueError, OSError) as exc:
        print(f"error: gate_error: {exc}", file=sys.stderr)
        return 1
