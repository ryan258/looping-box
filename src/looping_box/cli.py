"""One `looping-box` entry point over the existing tools (the old console scripts keep working)."""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path
from typing import Callable

from . import __version__, bundle, doctor, gate, phase1, report, review, scaffold, supervisor, worker
from ._util import default_root

USAGE = """usage: looping-box <command> [args]

  init [DIR] [--profile notes|deals]  create a workspace with default config (never overwrites);
                        the notes profile holds fewer everyday words
  run [--root R] [--json]  ingest the inbox, then one supervisor pass (what ./startday.sh does)
  status [--json]       supervisor status, including live pending reviews
  review <sub> [--root R]  list | next | show | approve | reject | key | audit
                           Approval makes the item eligible for local drafting only.
  worker <id>           run one worker pass (context_builder | execution_engine)
  gate [--root R] explain FILE | eval DIR
                        why a file would be held; score the gate on DIR/hold and DIR/pass
  export --out F.tar.gz  evidence bundle: config, decisions, verifier results, drafts, logs
  backup --out F.tar.gz  whole workspace except .env; restore F.tar.gz DIR into an empty DIR
  verify F.tar.gz       check bundle hashes, audit chains, and (with the key) decision signatures
  anchor [--to FILE | --check FILE]  record or check audit-chain heads outside the workspace
  doctor [--json]       read-only health check with remedies
  report [--since D] [--json]  audit logs and decisions as one markdown summary
  reset [--yes]         delete what runs made (note copies, drafts, decisions, logs), never the
                        inbox, config or review key; without --yes it only shows what would go
  phase1, supervisor    low-level entry points (same flags as looping-box-phase1 / -supervisor)
  completion zsh|bash   print a shell completion script: eval "$(looping-box completion zsh)"
  --version             print the installed version

Root: --root > LOOPING_BOX_ROOT > cwd. init [DIR] uses DIR (default cwd).
run accepts only --root and --json; custom paths belong to phase1.
--json prints one JSON document on stdout; exit codes are unchanged.
"""

_TOOLS: dict[str, Callable[[], int]] = {
    "phase1": phase1.main,
    "supervisor": supervisor.main,
    "review": review.main,
    "worker": worker.main,
    "doctor": doctor.main,
    "report": report.main,
    "init": scaffold.main,
    "reset": scaffold.reset_main,
    "gate": gate.main,
    **{name: (lambda name=name: bundle.main(name)) for name in ("export", "backup", "verify", "restore", "anchor")},
}

# Static: bash syntax that zsh runs through bashcompinit. Review IDs are read at TAB time
# with the read-only `review list`; a missing or invalid workspace offers nothing.
_COMPLETION = r"""_looping_box() {
    local cur="${COMP_WORDS[COMP_CWORD]}" prev="${COMP_WORDS[COMP_CWORD-1]}"
    local cmd="" sub="" id="" root="" words="" word i=1
    COMPREPLY=()
    while [ "$i" -lt "$COMP_CWORD" ]; do
        word="${COMP_WORDS[i]}"
        case "$word" in
            --root) i=$((i + 1)); root="${COMP_WORDS[i]}" ;;
            --profile|--note|--since|--out|--to|--check|--input-dir|--sop|--state|--delta-dir|--staging-dir) i=$((i + 1)) ;;
            -*) ;;
            *) if [ -z "$cmd" ]; then cmd="$word"; elif [ -z "$sub" ]; then sub="$word"; else id="$word"; fi ;;
        esac
        i=$((i + 1))
    done
    case "$root" in  # the raw word as typed: take off the quoting, never eval it
        \'*\') root=${root#\'}; root=${root%\'} ;;
        \"*\") root=${root#\"}; root=${root%\"}; root=${root/#\$HOME\//"$HOME"/} ;;
        ?*) word=$root; root=${root//[\'\"]/}; root=${root//\\/}  # mixed: drop quote marks and escapes
            root=${root/#\$HOME\//"$HOME"/}; root=${root:-$word} ;;  # a lone quote mark or backslash stays
    esac
    case "$prev" in
        --profile) COMPREPLY=($(compgen -W "default notes deals" -- "$cur")); return 0 ;;
        --root|--note|--since|--out|--to|--check|--input-dir|--sop|--state|--delta-dir|--staging-dir) return 0 ;;
    esac
    case "$cmd" in
        "") words="init run status review worker gate export backup restore verify anchor doctor report reset phase1 supervisor completion --help --version" ;;
        init) words="--profile" ;;
        run|status|doctor) words="--root --json" ;;
        report) words="--root --since --json" ;;
        reset) words="--root --yes" ;;
        worker) words="--root --dry-run"; [ -n "$sub" ] || words="context_builder execution_engine $words" ;;
        gate) [ -n "$sub" ] || words="--root explain eval" ;;
        export|backup) words="--root --out" ;;
        anchor) words="--root --to --check" ;;
        phase1) words="--root --input-dir --sop --state --delta-dir --staging-dir" ;;
        supervisor) words="--root --once --status --json" ;;
        completion) words="zsh bash" ;;
        review)
            case "$sub" in
                "") words="--root list next show approve reject key audit" ;;
                list) words="--root --json" ;;
                next|show|key|audit) words="--root" ;;
                approve) words="--root --note --allow-blocked" ;;
                reject) words="--root --note" ;;
            esac
            case "$sub:$id:$cur" in
                show::*|approve::[!-]*|approve::|reject::[!-]*|reject::)
                    words="$(LOOPING_BOX_ROOT="${root:-${LOOPING_BOX_ROOT:-.}}" "${COMP_WORDS[0]}" review list 2>/dev/null | cut -d' ' -f1)" ;;
            esac ;;
    esac
    COMPREPLY=($(compgen -W "$words" -- "$cur"))
}
complete -o default -F _looping_box looping-box
"""
_ZSH_PREAMBLE = """(( $+functions[compdef] )) || { autoload -U compinit && compinit; }
autoload -U +X bashcompinit && bashcompinit
"""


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
        parser.add_argument("--json", action="store_true", help="Print one JSON summary; the text lines go to stderr.")
        known = parser.parse_args(rest)
        try:
            root = str(Path(known.root).expanduser().resolve())
        except (ValueError, OSError, RuntimeError) as exc:
            print(f"invalid_root: {known.root}: {exc}", file=sys.stderr)
            return 1
        # --json: stdout carries only the final summary, and only when the pass finished (exit 0 or 2).
        with contextlib.redirect_stdout(sys.stderr if known.json else sys.stdout):
            code = _call("phase1", lambda: phase1.main(show_next=False), ["--root", root])
            if not code:
                code = _call("supervisor", supervisor.main, ["--root", root, "--once"])
        if known.json and code != 1:
            try:
                print(json.dumps({"exit_code": code, **supervisor.status_data(root)}, indent=2))
            except (ValueError, OSError) as exc:
                print(f"error: evidence unavailable: {exc}", file=sys.stderr)
                return 1
        return code
    if command == "status":
        return _call("status", supervisor.main, ["--status", *rest])
    if command == "completion":
        if rest not in (["zsh"], ["bash"]):
            print("usage: looping-box completion zsh|bash", file=sys.stderr)
            return 2
        print((_ZSH_PREAMBLE if rest == ["zsh"] else "") + _COMPLETION, end="")
        return 0
    if command in _TOOLS:
        return _call(command, _TOOLS[command], rest)

    print(f"looping-box: unknown command {command!r}\n\n{USAGE}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
