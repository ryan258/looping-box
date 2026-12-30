"""`looping-box init` creates a workspace from the bundled defaults; `reset` clears what runs made in it."""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from importlib import resources
from pathlib import Path

from ._util import default_root, project_lock, utc_now, write_text
from .paths import contained_path, directory_path, file_path, read_validated, tree_entries
from .validation import validate_data, validate_policy

# template (inside looping_box/templates) -> path in the workspace
TEMPLATES = {
    "action_classes.json": "config/action_classes.json",
    "super_loop.json": "config/super_loop.json",
    "sops/phase1_ingestion.json": "config/sops/phase1_ingestion.json",
    "sops/phase1_ingestion.md": "config/sops/phase1_ingestion.md",
    "drafts/context_package.md": "config/drafts/context_package.md",
    "drafts/meeting_notes.md": "config/drafts/meeting_notes.md",
    "drafts/task_backlog.md": "config/drafts/task_backlog.md",
    "drafts/documentation.md": "config/drafts/documentation.md",
    "drafts/proposal.md": "config/drafts/proposal.md",
    "drafts/follow_up.md": "config/drafts/follow_up.md",
    "drafts/case_study.md": "config/drafts/case_study.md",
    "drafts/clinic_follow_up.md": "config/drafts/clinic_follow_up.md",
    "drafts/fix_follow_up.md": "config/drafts/fix_follow_up.md",
    "env.example": ".env.example",
    "gitignore": ".gitignore",
}

DIRECTORIES = [
    "inbox",
    "cache/state",
    "cache/deltas",
    "cache/supervisor",
    "cache/verifiers",
    "cache/workers/context_builder",
    "cache/workers/execution_engine",
    "staging/approvals",
    "staging/rejections",
    "staging/reviews",
    "logs/transactions",
]


def template_text(name: str) -> str:
    node = resources.files("looping_box") / "templates"
    for part in name.split("/"):
        node = node / part
    return node.read_text(encoding="utf-8")


# Gate profiles swap bundled templates. "notes" holds only commands, money-movement
# phrases, credential words and detected secrets, for ordinary professional prose.
PROFILES = {
    "default": {},
    "notes": {"sops/phase1_ingestion.json": "profiles/notes/phase1_ingestion.json"},
    # ponytail: deals = notes gate + proposal/follow-up routes first, for client call notes.
    "deals": {"sops/phase1_ingestion.json": "profiles/deals/phase1_ingestion.json"},
}


def _profile_templates(profile: str) -> dict[str, str]:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}; choose one of: {', '.join(PROFILES)}")
    return {PROFILES[profile].get(template, template): destination for template, destination in TEMPLATES.items()}


def _validate_scaffold_config(root: Path, templates: dict[str, str]) -> None:
    configs = {}
    kinds = {"config/action_classes.json": "action_classes", "config/super_loop.json": "super_loop",
             "config/sops/phase1_ingestion.json": "phase1_ingestion"}
    for template, destination in templates.items():
        kind = kinds.get(destination)
        if kind is None:
            continue
        path = file_path(contained_path(root, destination))
        configs[kind] = (read_validated(path, kind) if path.exists()
                         else validate_data(json.loads(template_text(template)), kind, f"bundled:{template}"))
    validate_policy(configs["phase1_ingestion"], configs["action_classes"], "config/sops/phase1_ingestion.json")


def init_workspace(target: Path | str, profile: str = "default") -> list[tuple[str, str]]:
    """Create the workspace tree and default config. Never overwrites an existing file.

    Returns (status, relative_path) pairs where status is "created" or "kept".
    """
    templates = _profile_templates(profile)
    root = directory_path(Path(target).expanduser().resolve())
    # Preflight every destination before creating even the first directory.
    for directory in DIRECTORIES:
        directory_path(contained_path(root, directory))
    for destination in templates.values():
        file_path(contained_path(root, destination))
    _validate_scaffold_config(root, templates)
    with project_lock(root, utc_now()):
        _validate_scaffold_config(root, templates)
        results: list[tuple[str, str]] = []
        for directory in DIRECTORIES:
            directory_path(contained_path(root, directory)).mkdir(parents=True, exist_ok=True)
        for template, destination in templates.items():
            path = file_path(contained_path(root, destination))
            if path.exists():
                results.append(("kept", destination))
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            write_text(path, template_text(template))
            results.append(("created", destination))
        return results


# Everything a run writes, staging first. Nothing else in the workspace is touched.
_GENERATED = ("staging/approvals", "staging/rejections", "staging/reviews", "staging/archive", "staging/pending_review.json",
              "cache/state", "cache/deltas", "cache/supervisor", "cache/verifiers", "cache/workers",
              "logs/transactions", ".world_state.json")
_KEPT_NAMES = {".gitkeep", "review.key"}


def reset_workspace(target: Path | str, *, confirmed: bool) -> list[str]:
    """List the generated files in a workspace and, once confirmed, delete them.

    A link or special file inside a generated folder stops the reset before anything is deleted.
    """
    root = directory_path(Path(target).expanduser().resolve())
    if not file_path(contained_path(root, "config/sops/phase1_ingestion.json")).exists():
        raise ValueError(f"not a Looping Box workspace: {root}")
    with project_lock(root, utc_now()):
        files: list[Path] = []
        folders: list[Path] = []
        for name in _GENERATED:
            path = contained_path(root, name)
            entries = tree_entries(path) if path.is_dir() else [path] if path.exists() else []
            files += [entry for entry in entries if entry.is_file() and entry.name not in _KEPT_NAMES]
            folders += [entry for entry in entries if entry.is_dir()]
        if confirmed:
            for path in files:
                path.unlink()
            for folder in reversed(folders):  # their names repeat inbox folder names
                if folder.relative_to(root).as_posix() not in DIRECTORIES and not any(folder.iterdir()):
                    folder.rmdir()
        return [path.relative_to(root).as_posix() for path in files]


def reset_main() -> int:
    parser = argparse.ArgumentParser(
        description="Delete what runs made: note copies, drafts, decisions and logs. Never the inbox, config or review key.")
    parser.add_argument("--root", default=default_root(), help="Project root. Defaults to $LOOPING_BOX_ROOT, else the current directory.")
    parser.add_argument("--yes", action="store_true", help="Delete. Without it, only show what would go.")
    args = parser.parse_args()
    try:
        files = reset_workspace(args.root, confirmed=args.yes)
        root = Path(args.root).expanduser().resolve()
    except RuntimeError as exc:
        print(f"busy: {exc}", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"error: reset_error: {exc}", file=sys.stderr)
        return 1
    flag = f"--root {shlex.quote(str(root))}"
    print(f"{'deleted' if args.yes else 'would delete'}: {len(files)} generated file(s) in {root}")
    for folder, contents in (("staging", "note copies held for review, signed decisions"),
                             ("cache", "note excerpts, drafts, state"), ("logs", "the audit log")):
        print(f"  {folder}/: {sum(name.startswith(folder + '/') for name in files)} ({contents})")
    print("kept: inbox, config, .env, the review key")
    if args.yes:
        print(f"Next: looping-box run {flag}  (every note is read again; a held note needs a new decision)")
        return 0
    print(f"Nothing was deleted. To keep a copy first: looping-box backup {flag} --out FILE.tar.gz\n"
          f"Then: looping-box reset {flag} --yes")
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a Looping Box workspace (never overwrites).")
    parser.add_argument(
        "directory",
        nargs="?",
        default=".",
        help="Workspace directory. Defaults to the current directory (ignores LOOPING_BOX_ROOT).",
    )
    parser.add_argument(
        "--profile", choices=sorted(PROFILES), default="default",
        help="Gate profile: default holds outward-action words; notes holds only commands, "
             "money-movement phrases, credentials and detected secrets; deals uses the notes gate and drafts proposals and "
             "follow-ups from client call notes. Existing files are kept.",
    )
    args = parser.parse_args()
    try:
        results = init_workspace(args.directory, args.profile)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"error: init_error: {exc}", file=sys.stderr)
        return 1
    for status, path in results:
        print(f"{status:7} {path}")
    print(
        f"\nWorkspace ready: {Path(args.directory).expanduser().resolve()}\n"
        "Next: cd there, drop .md/.txt/.json files in inbox/, then:\n"
        "  looping-box doctor\n"
        "  looping-box run"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
