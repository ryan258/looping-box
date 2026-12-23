"""Local evidence bundles, private workspace restoration, and audit anchors."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import hmac
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO

from . import __version__
from ._util import (
    _key_file, audit_log_paths, default_root, inspect_audit_log, missing_review_audit_events,
    project_lock, review_evidence_digest, review_identity, review_key, sign_record, utc_now,
)
from .paths import contained_path, file_path, read_validated_snapshot
from .phase1 import DEFAULT_SOP_PATH, _validated_sop

MANIFEST = "MANIFEST.json"
MANIFEST_SCHEMA = "looping-box.bundle-manifest.v1"
EXCLUDED = {".env", ".looping_box.lock", "review.key"}
CHECKOUT_DIRS = {".git", ".gitnexus", ".venv", ".pytest_cache", ".ruff_cache", "__pycache__"}
EVIDENCE = ("config", "staging", "cache/verifiers", "cache/workers/execution_engine", "logs/transactions")
MAX_BUNDLE_BYTES = 2 * 1024**3
MAX_MANIFEST_BYTES = 8 * 1024**2
MAX_MEMBERS = 50_000
_HASH = re.compile(r"[0-9a-f]{64}")
_LOG = re.compile(r"[A-Za-z0-9_.-]+\.jsonl")


def _workspace_files(root: Path, prefixes: tuple[str, ...] | None):
    files, directories, skipped = [], [], []
    key = _key_file().resolve()
    included = tuple(prefix + "/" for prefix in prefixes or ())

    def fail(exc):
        raise exc

    for directory, subdirs, names in os.walk(root, onerror=fail):
        parent = Path(directory)
        for name in sorted(subdirs):
            path = parent / name
            reference = path.relative_to(root).as_posix()
            if included and not any(p.startswith(reference + "/") or (reference + "/").startswith(p)
                                    for p in included):
                subdirs.remove(name)
            elif name in CHECKOUT_DIRS or name in EXCLUDED or path.is_symlink():
                subdirs.remove(name)
                skipped.append(reference + "/")
            else:
                contained_path(root, reference)
                directories.append(reference)
        subdirs.sort()
        for name in sorted(names):
            path = parent / name
            reference = path.relative_to(root).as_posix()
            if included and not reference.startswith(included):
                continue
            if (name in EXCLUDED or name in CHECKOUT_DIRS or name.endswith(".tmp")
                    or path.is_symlink() or path == key or not path.is_file()):
                skipped.append(reference)
                continue
            if reference in {MANIFEST, "VERIFY.md"}:
                raise ValueError(f"workspace file uses reserved bundle name: {reference}")
            files.append((reference, file_path(contained_path(root, reference))))
    return files, directories, skipped


def _audit_heads(logs) -> dict[str, dict[str, Any]]:
    return {name: {"events": len(log.events), "head": log.events[-1]["hash"] if log.events else ""}
            for name, log in logs.items()}


def _inspect_logs(root: Path):
    return {path.name: inspect_audit_log(path) for path in audit_log_paths(root)}


def _audit_problems(root: Path, logs) -> list[str]:
    broken = [f"audit chain broken: {name} line {log.broken_at}" for name, log in logs.items()
              if log.broken_at is not None]
    return broken + [f"audit_incomplete: missing review event for {ref}"
                     for ref in missing_review_audit_events(root, logs.get("review.jsonl"))]


class _HashReader:
    def __init__(self, stream: BinaryIO):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size: int) -> bytes:
        data = self.stream.read(size)
        self.digest.update(data)
        return data


def _add(archive: tarfile.TarFile, name: str, stream: BinaryIO, size: int) -> None:
    member = tarfile.TarInfo(name)
    member.size, member.mode = size, 0o600
    archive.addfile(member, stream)


def write_bundle(root: Path, out: Path, kind: str) -> dict[str, Any]:
    """Snapshot under the workspace lock and publish a private archive without clobbering."""
    typed = out
    root, out = root.resolve(), out.expanduser()
    if out.is_symlink():
        raise ValueError(f"bundle destination is a symbolic link: {out}")
    out = out.resolve()
    if out == root or root in out.parents:
        raise ValueError(f"write the bundle outside the workspace (got {out})")
    if out.exists():
        raise ValueError(f"{out} exists; choose a new name")
    _validated_sop(root, contained_path(root, DEFAULT_SOP_PATH))
    with project_lock(root, utc_now()):
        _validated_sop(root, contained_path(root, DEFAULT_SOP_PATH))
        logs = _inspect_logs(root)
        if problems := _audit_problems(root, logs):
            raise ValueError("cannot write a verified snapshot: " + "; ".join(problems))
        files, directories, skipped = _workspace_files(root, EVIDENCE if kind == "evidence" else None)
        if len(files) + len(directories) + 2 > MAX_MEMBERS:
            raise ValueError(f"bundle exceeds {MAX_MEMBERS} entries")
        manifest = {"schema": MANIFEST_SCHEMA, "kind": kind, "looping_box": __version__,
                    "generated_at": utc_now(), "files": {}, "audit_heads": _audit_heads(logs),
                    "directories": directories, "skipped": skipped}
        try:
            temp = tempfile.NamedTemporaryFile(dir=out.parent, prefix=".looping-box-", suffix=".tmp")
        except OSError as exc:  # name --out and its directory, not the private temporary file
            raise ValueError(f"{typed}: [Errno {exc.errno}] {exc.strerror}: '{out.parent}'") from exc
        with temp:
            total = 0
            with tarfile.open(fileobj=temp, mode="w:gz") as archive:
                for relative, path in files:
                    with path.open("rb") as handle:
                        before = os.fstat(handle.fileno())
                        total += before.st_size
                        if total > MAX_BUNDLE_BYTES:
                            raise ValueError(f"bundle exceeds {MAX_BUNDLE_BYTES} bytes")
                        reader = _HashReader(handle)
                        _add(archive, relative, reader, before.st_size)
                        after = os.fstat(handle.fileno())
                        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                            raise ValueError(f"file changed during snapshot: {relative}")
                        manifest["files"][relative] = reader.digest.hexdigest()
                if kind == "evidence":
                    guide = ("# Verify this evidence bundle\n\n"
                             "Run `looping-box verify` with the bundle filename. Compare the reported heads "
                             "with an independent anchor to detect a complete rewrite.\n").encode("utf-8")
                    _add(archive, "VERIFY.md", io.BytesIO(guide), len(guide))
                    manifest["files"]["VERIFY.md"] = hashlib.sha256(guide).hexdigest()
                    total += len(guide)
                data = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
                if len(data) > MAX_MANIFEST_BYTES or total + len(data) > MAX_BUNDLE_BYTES:
                    raise ValueError("bundle or its manifest exceeds the verification limit")
                _add(archive, MANIFEST, io.BytesIO(data), len(data))
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name, out)  # atomic publication, including the no-overwrite check
    return manifest


def _member_path(root: Path, name: str) -> Path:
    path = contained_path(root, name)
    if any(part in {".env", ".looping_box.lock"} for part in Path(name).parts):
        raise ValueError(f"unsafe or excluded bundle member: {name}")
    return path


def _legacy_exclusion(name: str) -> bool:
    return any(part in CHECKOUT_DIRS or part == "review.key" for part in Path(name).parts)


def _manifest(raw, root: Path) -> dict[str, Any]:
    data = json.load(raw)
    if (not isinstance(data, dict) or data.get("schema") != MANIFEST_SCHEMA
            or data.get("kind") not in ("backup", "evidence")
            or not isinstance(data.get("looping_box"), str)
            or not isinstance(data.get("files"), dict) or not isinstance(data.get("audit_heads"), dict)
            or not isinstance(data.get("directories", []), list) or not isinstance(data.get("skipped", []), list)):
        raise ValueError("invalid bundle manifest")
    _timestamp(data.get("generated_at"))
    directories = data.get("directories", [])
    if (len(data["files"]) + len(directories) + 1 > MAX_MEMBERS
            or not all(isinstance(name, str) for name in directories)
            or not all(isinstance(name, str) for name in data.get("skipped", []))):
        raise ValueError("invalid or oversized manifest inventory")
    if len(directories) != len(set(directories)) or data["files"].keys() & set(directories):
        raise ValueError("conflicting paths in bundle manifest")
    for name, digest in data["files"].items():
        _member_path(root, name)
        if name == MANIFEST or not isinstance(digest, str) or not _HASH.fullmatch(digest):
            raise ValueError(f"invalid manifest file or digest: {name}")
    for name in directories:
        if name in {MANIFEST, "VERIFY.md"}:
            raise ValueError("invalid manifest directory")
        _member_path(root, name)
    for name, head in data["audit_heads"].items():
        if (not _LOG.fullmatch(name) or not isinstance(head, dict) or type(head.get("events")) is not int
                or head["events"] < 0 or not isinstance(head.get("head"), str)
                or (not _HASH.fullmatch(head["head"]) if head["events"] else head["head"] != "")):
            raise ValueError(f"invalid audit head in manifest: {name}")
    return data


def _read_bundle(bundle: Path, root: Path) -> tuple[dict[str, Any], list[str]]:
    """Validate the inventory first, then stream regular files into a private staging tree."""
    files, directories, total = {}, set(), 0
    with tarfile.open(bundle, "r:gz") as archive:
        for member in archive:
            name = member.name.removeprefix("./")
            if member.isdir() and name in {".", ""}:
                continue
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"unsafe bundle member: {member.name}")
            _member_path(root, name)
            if name in files or name in directories:
                raise ValueError(f"duplicate bundle member: {name}")
            if member.isdir():
                directories.add(name)
            else:
                if member.size < 0 or (name == MANIFEST and member.size > MAX_MANIFEST_BYTES):
                    raise ValueError(f"invalid bundle member size: {name}")
                total += member.size
                files[name] = member
            if total > MAX_BUNDLE_BYTES or len(files) + len(directories) > MAX_MEMBERS:
                raise ValueError("bundle exceeds verification limits")
        if MANIFEST not in files:
            raise ValueError("bundle has no MANIFEST.json")
        with archive.extractfile(files.pop(MANIFEST)) as raw:
            manifest = _manifest(raw, root)
        expected = manifest["files"]
        if manifest["kind"] == "evidence" and "VERIFY.md" not in expected:
            files.pop("VERIFY.md", None)  # legacy evidence guide was not covered by its manifest
        problems = [f"missing file: {name}" for name in sorted(expected.keys() - files.keys())]
        problems += [f"unlisted file: {name}" for name in sorted(files.keys() - expected.keys())]
        if problems:
            return manifest, problems
        directories.update(manifest.get("directories", []))
        if len(files) + len(directories) + 1 > MAX_MEMBERS or files.keys() & directories:
            raise ValueError("conflicting or oversized archive inventory")
        legacy_exclusions = sorted(name for name in files.keys() | directories if _legacy_exclusion(name))
        if legacy_exclusions and "directories" in manifest:
            raise ValueError(f"excluded bundle member: {legacy_exclusions[0]}")
        excluded = set(legacy_exclusions)
        manifest["legacy_exclusions"] = legacy_exclusions
        for name in sorted(directories - excluded):
            _member_path(root, name).mkdir(parents=True, exist_ok=True, mode=0o700)
        for name, member in files.items():
            with archive.extractfile(member) as raw:
                reader = _HashReader(raw)
                if name in excluded:
                    while reader.read(64 * 1024):
                        pass  # Legacy backup entries are verified without restoring them.
                else:
                    path = _member_path(root, name)
                    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    with open(path, "xb", opener=lambda file, flags: os.open(file, flags, 0o600)) as dest:
                        shutil.copyfileobj(reader, dest)
            if reader.digest.hexdigest() != expected[name]:
                problems.append(f"hash mismatch: {name}")
    return manifest, problems


def _bound_decision(root: Path, path: Path, folder: str, decision: str, key: bytes) -> None:
    record, raw = read_validated_snapshot(path, "review_record")
    rid = record["review_id"]
    archived = folder == "archive"
    revision = f"-{hashlib.sha256(raw).hexdigest()}" if archived else ""
    kind = ".approval" if decision == "approved" else ".rejection"
    if (path.name != f"{rid}{revision}{kind if archived else ''}.json" or record["decision"] != decision
            or not hmac.compare_digest(record["signature"], sign_record(record, key))):
        raise ValueError("record identity or signature does not match")
    archive = root / "staging/archive"
    payload_hash = record["payload_sha256"]
    payload_path = (archive / f"{rid}-{payload_hash}.payload.json" if archived
                    else root / "staging/reviews" / f"{rid}.json")
    payload, raw = read_validated_snapshot(payload_path, "review_payload")
    if (hashlib.sha256(raw).hexdigest() != payload_hash or payload["review_id"] != rid
            or review_identity(payload["source_items"]) != rid or not payload["risk_reasons"]
            or payload["risk_reasons"] != payload["source_items"][0]["review_reasons"]
            or ("source_evidence_sha256" in payload
                and payload["source_evidence_sha256"] != review_evidence_digest(payload))):
        raise ValueError("bound review payload does not match")
    if decision == "rejected":
        if record["verifier_result"] is not None:
            raise ValueError("a rejection cannot reference an approval verifier")
        return
    reference = f"cache/verifiers/{rid}.json"
    if (record["verifier_result"] != reference or payload["verifier"]["result"] != reference
            or payload["verifier"]["status"] != "passed"):
        raise ValueError("bound verifier does not match")
    digest = record.get("verifier_sha256")
    if archived and digest is None:
        candidates = sorted(archive.glob(f"{rid}-*.verifier.json"))
        if len(candidates) != 1:
            raise ValueError("legacy archived record has no unique verifier revision")
        verifier_path = candidates[0]
    else:
        verifier_path = archive / f"{rid}-{digest}.verifier.json" if archived else root / reference
    verifier, raw = read_validated_snapshot(verifier_path, "verifier_result")
    if (verifier["review_id"] != rid or verifier["status"] != "passed"
            or not all(check["status"] == "passed" for check in verifier["checks"])
            or (digest is not None and hashlib.sha256(raw).hexdigest() != digest)):
        raise ValueError("bound verifier result does not verify")


def _decision_checks(root: Path, problems: list[str], *, restoring: bool) -> list[str]:
    candidates = (("approvals", "*.json", "approved"), ("rejections", "*.json", "rejected"),
                  ("archive", "*.approval.json", "approved"), ("archive", "*.rejection.json", "rejected"))
    records = [(folder, path, decision) for folder, pattern, decision in candidates
               for path in sorted((root / "staging" / folder).glob(pattern))]
    if not records:
        return []
    archived = sum(folder == "archive" for folder, _, _ in records)
    key = review_key()
    if key is None:
        return [f"{len(records)} decision signature(s) not checked ({archived} archived): no review key here"]
    checked = 0
    notes = []
    for folder, path, decision in records:
        try:
            _bound_decision(root, path, folder, decision, key)
            checked += 1
        except (OSError, ValueError) as exc:
            message = f"decision does not verify: {path.relative_to(root)}: {exc}"
            (notes if restoring and folder == "archive" else problems).append(message)
    return notes + [f"{len(records)} decision record(s) checked ({archived} archived, {checked} verified)"]


def _verify_staged(bundle: Path, root: Path, *, restoring: bool = False) -> tuple[list[str], list[str], dict[str, Any]]:
    try:
        manifest, problems = _read_bundle(bundle, root)
    except (OSError, ValueError, EOFError, RecursionError, tarfile.TarError) as exc:
        if getattr(exc, "filename", None):  # an OS error that already names its path
            raise
        raise ValueError(f"{bundle}: {exc}") from exc  # gzip/tar/JSON text alone names no file
    # Missing inventory entries prevent extraction. A hash mismatch can still be
    # reported alongside a broken chain, but nothing from such a bundle is restored.
    if any(problem.startswith(("missing file:", "unlisted file:")) for problem in problems):
        return problems, [], manifest
    logs = _inspect_logs(root)
    problems += _audit_problems(root, logs)
    if _audit_heads(logs) != manifest["audit_heads"]:
        problems.append("audit heads differ from the manifest")
    notes = [f"legacy bundle entries omitted from restore: {len(manifest['legacy_exclusions'])}"] \
        if manifest.get("legacy_exclusions") else []
    notes += _decision_checks(root, problems, restoring=restoring)
    return problems, notes, manifest


def verify_bundle(bundle: Path) -> tuple[list[str], list[str], dict[str, Any]]:
    with tempfile.TemporaryDirectory() as tmp:
        return _verify_staged(bundle, Path(tmp).resolve())


@contextlib.contextmanager
def _missing_parents(target: Path):
    """Create the target's missing parents; afterwards remove the ones made here that are still empty."""
    made = [path for path in (target.parent, *target.parent.parents) if not path.exists()]  # deepest first
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        yield
    finally:
        for path in made:  # a restored target keeps them all in use; rmdir refuses anything not empty
            with contextlib.suppress(OSError):
                path.rmdir()


def restore_bundle(bundle: Path, target: Path) -> tuple[list[str], list[str]]:
    from .doctor import run_doctor

    target = target.expanduser().resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"restore target must be empty: {target}")
    with _missing_parents(target), \
            tempfile.TemporaryDirectory(dir=target.parent, prefix=".looping-box-restore-") as tmp:
        staged = Path(tmp).resolve()
        problems, notes, manifest = _verify_staged(bundle, staged, restoring=True)
        if manifest["kind"] != "backup":
            raise ValueError("only a backup bundle can be restored (this is an evidence export)")
        if problems:
            return problems, notes
        findings = run_doctor(staged, shown_root=target)
        for level, message, remedy in findings:
            if level == "ok":
                continue
            line = f"doctor {level}: {message}" + (f" ({remedy})" if remedy else "")
            (problems if level == "fail" else notes).append(line)
        if not problems:
            os.rename(staged, target)  # atomically replaces only an empty destination directory
        return problems, notes


def _timestamp(stamp: Any) -> None:
    if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp):
        raise ValueError("expected UTC timestamp")
    datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")


def anchor_lines(root: Path) -> list[str]:
    logs = _inspect_logs(root)
    if problems := _audit_problems(root, logs):
        raise ValueError("; ".join(problems))
    stamp = utc_now()
    return [f"{stamp} {name} {head['events']} {head['head']}" for name, head in _audit_heads(logs).items()
            if head["events"]]


def check_anchors(root: Path, anchors: Path) -> list[str]:
    """Compare anchored events only after validating entire live chains."""
    logs = _inspect_logs(root)
    problems = _audit_problems(root, logs)
    count = 0
    try:
        text = anchors.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:  # the decode error alone names no file
        raise ValueError(f"{anchors}: {exc}") from exc
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        if not re.match(r"^[0-9]{4}-", parts[0]):
            continue  # ordinary notes can share the destination
        try:
            stamp, log, position, digest = parts
            _timestamp(stamp)
            if not _LOG.fullmatch(log) or not re.fullmatch(r"[0-9]{1,15}", position):
                raise ValueError
            if position == "0" and digest == "-":  # legacy empty heads carry no evidence
                continue
            index = int(position) - 1
            if index < 0 or not _HASH.fullmatch(digest):
                raise ValueError
        except ValueError:
            problems.append(f"anchor line {number}: malformed anchor")
            continue
        count += 1
        if log not in logs or len(logs[log].events) <= index or logs[log].events[index]["hash"] != digest:
            problems.append(f"anchor line {number}: {log} event {position} no longer has head {digest[:12]}")
    if count == 0:
        problems.append("no valid anchor records")
    return problems


def main(command: str) -> int:
    parser = argparse.ArgumentParser(prog=f"looping-box {command}")
    if command in {"export", "backup", "anchor"}:
        parser.add_argument("--root", default=default_root(), help="Workspace root.")
    if command in {"export", "backup"}:
        parser.add_argument("--out", required=True, help="Bundle path (.tar.gz), outside the workspace.")
    if command in {"verify", "restore"}:
        parser.add_argument("bundle")
    if command == "restore":
        parser.add_argument("target", help="New or empty directory.")
    if command == "anchor":
        selection = parser.add_mutually_exclusive_group()
        selection.add_argument("--to", help="Append heads to this file outside the workspace.")
        selection.add_argument("--check", help="Check heads recorded earlier in this file.")
    args = parser.parse_args()
    try:
        if command in {"export", "backup"}:
            manifest = write_bundle(Path(args.root).expanduser(), Path(args.out), "evidence" if command == "export" else "backup")
            print(f"{command}: {args.out} ({len(manifest['files'])} files)")
            for name in manifest["skipped"]:
                print(f"  skipped: {name}")
            for log, head in manifest["audit_heads"].items():
                print(f"  {log}: {head['events']} events, head {head['head'] or '(empty)'}")
            return 0
        if command == "verify":
            problems, notes, manifest = verify_bundle(Path(args.bundle).expanduser())
            for line in problems + notes:
                print(line)
            status = "FAILED" if problems else "verified file hashes and audit evidence"
            print(f"{status}: {manifest['kind']} bundle, "
                  f"{len(manifest['files'])} files, generated {manifest['generated_at']}")
            return int(bool(problems))
        if command == "restore":
            problems, notes = restore_bundle(Path(args.bundle).expanduser(), Path(args.target))
            for line in problems + notes:
                print(line)
            print("not restored: the bundle or workspace did not verify" if problems
                  else f"restored: {args.target}; doctor passed")
            return int(bool(problems))
        root = Path(args.root).expanduser().resolve()
        if args.check:
            problems = check_anchors(root, Path(args.check).expanduser())
            print("\n".join(problems) or f"anchors hold: {args.check}")
            return int(bool(problems))
        lines = anchor_lines(root)
        if args.to:
            if not lines:
                raise ValueError("no audit events to anchor")
            destination = Path(args.to).expanduser().resolve()
            if root == destination or root in destination.parents:
                raise ValueError("anchor outside the workspace")
            with open(destination, "a+b", opener=lambda file, flags: os.open(file, flags, 0o600)) as handle:
                if handle.seek(0, os.SEEK_END):
                    handle.seek(-1, os.SEEK_END)
                    if handle.read(1) != b"\n":
                        handle.write(b"\n")
                handle.write("".join(line + "\n" for line in lines).encode("utf-8"))
                handle.flush()
                os.fsync(handle.fileno())
        print("\n".join(lines) or "no audit events to anchor")
        return 0
    except (OSError, ValueError, EOFError, RecursionError, tarfile.TarError) as exc:
        print(f"error: {command}_error: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(f"busy: {exc}", file=sys.stderr)
        return 1
