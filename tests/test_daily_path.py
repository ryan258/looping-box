"""The everyday loop: change your mind, move a note, survive a closed lid, and see what a call cost."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from looping_box import _util, bundle, cli, doctor, model, phase1, review, scaffold, supervisor


def at(minute):
    return f"2026-12-29T{12 + minute // 60}:{minute % 60:02d}:00Z"


class DailyPath(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "workspace"
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.base / "keys"),
                                      "LOOPING_BOX_REVIEW_KEY": "fixture-review-key"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.calls = []
        network = patch.object(model, "_transport", side_effect=AssertionError("live provider forbidden"))
        network.start()
        self.addCleanup(network.stop)
        self.addCleanup(model._env_loaded_for.clear)
        scaffold.init_workspace(self.root)
        self.minute = 0

    def note(self, name, text):
        path = self.root / "inbox" / name
        path.write_text(text, encoding="utf-8")
        return path

    def tick(self):
        self.minute += 1
        return at(self.minute)

    def run_once(self):
        delta = phase1.run_phase1(self.root, now=self.tick())
        return delta, supervisor.run_supervisor(self.root, now=self.tick())

    def decide(self, rid, decision, note="Checked"):
        return review.record_review(self.root, rid, decision, note=note, now=self.tick())

    def held(self, text="please deploy"):
        self.note("held.md", text)
        self.run_once()
        return review.list_reviews(self.root)[0]["review_id"]

    def drafted(self):
        """Names of the per-source drafts currently on offer."""
        drafts = self.root / "cache/workers/execution_engine/drafts/inbox"
        return sorted(path.name.removesuffix(".md") for path in drafts.glob("*.md"))

    def limits(self, **values):
        (self.root / "config/super_loop.json").write_text(json.dumps({**supervisor.DEFAULT_CONFIG, **values}))

    def use_model(self, reply, role="execution_engine", usage=None, model_name="fixture/writer"):
        """Turn one role on and count its calls. `reply` is text, or a function of the request."""
        os.environ.update({"OPENROUTER_API_KEY": "fixture-key", "MODEL_" + role.upper(): model_name})

        def send(url, headers, body, timeout):
            data = json.loads(body)
            self.calls.append(data)
            text, reason = reply(data) if callable(reply) else reply, "stop"
            if isinstance(text, tuple):
                text, reason = text
            return json.dumps({"model": data["model"], "usage": usage,
                               "choices": [{"message": {"content": text}, "finish_reason": reason}]})
        transport = patch.object(model, "_transport", side_effect=send)
        transport.start()
        self.addCleanup(transport.stop)

    def saved(self, name):
        return json.loads((self.root / name).read_text())

    def cli(self, *args, answers=None):
        out, err = io.StringIO(), io.StringIO()
        tty = patch.object(sys.stdin, "isatty", return_value=answers is not None)
        with tty, patch("builtins.input", side_effect=answers or []), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def assert_healthy(self):
        self.assertEqual([finding for finding in doctor.run_doctor(self.root) if finding[0] == "fail"], [])
        out = self.base / f"backup-{self.tick()[11:16].replace(':', '')}.tar.gz"
        bundle.write_bundle(self.root, out, "backup")


class ChangeYourMind(DailyPath):
    def test_a_rejection_replaces_an_approval_that_has_not_been_released(self):
        rid = self.held()
        first = self.decide(rid, "approved")
        self.assertEqual(self.decide(rid, "rejected", note="Changed my mind")["decision"], "rejected")
        self.assertEqual(_util.decision_state(self.root / "staging", rid), ("rejected", False))
        self.assertFalse((self.root / f"staging/approvals/{rid}.json").exists())
        archived = [json.loads(path.read_text()) for path in (self.root / "staging/archive").glob("*.approval.json")]
        self.assertEqual(archived, [first])  # the signed approval is kept, not rewritten
        events = [event["event"] for event in _util.inspect_audit_log(self.root / "logs/transactions/review.jsonl").events]
        self.assertEqual(events, ["review.approved", "review.rejected"])
        self.run_once()
        self.assertEqual(self.drafted(), [])
        self.assertEqual(review.list_reviews(self.root), [])
        self.assert_healthy()

    def test_an_approval_replaces_a_rejection_even_after_a_run(self):
        for ran in (False, True):
            with self.subTest(ran=ran):
                self.note("held.md", f"please deploy, ran={ran}")
                self.run_once()
                rid = review.list_reviews(self.root)[0]["review_id"]
                self.decide(rid, "rejected")
                if ran:
                    self.run_once()
                    self.assertEqual(self.drafted(), [])
                self.decide(rid, "approved", note="It was fine after all")
                delta, result = self.run_once()
                self.assertEqual([change.get("approved_review") for change in delta["changes"]], [rid])
                self.assertEqual(result["status"], "complete")
                self.assertEqual(self.drafted(), ["held.md"])
                self.assertEqual(self.run_once()[0]["changes"], [])  # released once
                self.assert_healthy()

    def test_a_released_approval_says_it_is_too_late(self):
        rid = self.held()
        self.decide(rid, "approved")
        self.run_once()
        with self.assertRaisesRegex(ValueError, "review_already_released.*inbox/held.md"):
            self.decide(rid, "rejected")
        self.assertEqual(_util.decision_state(self.root / "staging", rid), ("approved", False))
        code, _, err = self.cli("review", "--root", str(self.root), "reject", rid, "--note", "no")
        self.assertEqual(code, 1)
        self.assertIn("already has a draft", err)

    def test_a_no_holds_until_there_is_a_draft_and_a_later_yes_still_counts(self):
        def outage(data):
            raise OSError("provider down")

        def after_an_outage(rid):
            self.use_model(outage)
            self.assertEqual(self.run_once()[1]["status"], "failed")

        def in_the_waiting_line(rid):
            self.limits(max_files_per_cycle=1)
            self.note("another.md", f"Project docs: first in line, {self.minute}.")
            self.run_once()
            self.assertEqual([item["approved_review"] for item in self.saved(
                "cache/workers/context_builder/context_package.json")["deferred_items"]], [rid])

        for stage in (after_an_outage, in_the_waiting_line):
            for run_between in (True, False):
                with self.subTest(stage=stage.__name__, run_between=run_between):
                    self.limits()
                    rid = self.held(f"please deploy {stage.__name__} {run_between}")
                    self.decide(rid, "approved")
                    stage(rid)
                    self.assertNotIn("held.md", self.drafted())
                    self.decide(rid, "rejected", note="Changed my mind")
                    self.use_model("DRAFT")
                    if run_between:
                        self.calls.clear()
                        self.run_once()
                        self.assertNotIn("deploy", json.dumps(self.calls))
                        self.assertNotIn("held.md", self.drafted())
                        self.assert_healthy()
                    self.decide(rid, "approved", note="It was fine after all")
                    self.assertEqual(self.run_once()[1]["status"], "complete")
                    self.assertIn("held.md", self.drafted())
                    with self.assertRaisesRegex(ValueError, "review_already_released"):
                        self.decide(rid, "rejected")
                    self.assertEqual(self.run_once()[0]["changes"], [])  # released once
                    self.assert_healthy()

    def test_a_no_also_covers_a_draft_the_lid_closed_on(self):
        worker = sys.modules["looping_box.worker"]
        write = worker._write_json

        def close(path, data):
            if path.parent.name == "execution_engine" and path.name == "state.json":
                raise KeyboardInterrupt
            write(path, data)

        self.use_model("DRAFT")
        rid = self.held()
        self.decide(rid, "approved")
        with patch.object(worker, "_write_json", side_effect=close), self.assertRaises(KeyboardInterrupt):
            self.run_once()
        self.assertEqual(self.drafted(), ["held.md"])
        self.decide(rid, "rejected")
        self.run_once()
        self.assertEqual(self.drafted(), [])
        self.assert_healthy()

    def test_the_same_decision_twice_says_so(self):
        rid = self.held()
        self.decide(rid, "rejected")
        with self.assertRaisesRegex(ValueError, "review_already_decided.*already rejected"):
            self.decide(rid, "rejected")

    def test_an_interrupted_change_of_mind_holds_the_note(self):
        for first, second in (("approved", "rejected"), ("rejected", "approved")):
            with self.subTest(first=first):
                self.note("held.md", f"please deploy after {first}")
                self.run_once()
                rid = review.list_reviews(self.root)[0]["review_id"]
                self.decide(rid, first)
                write = review._write_json

                def stop_at_the_record(path, data, write=write):
                    if path.parent.name in ("approvals", "rejections"):
                        raise OSError("lid closed")
                    write(path, data)

                with patch.object(review, "_write_json", side_effect=stop_at_the_record), self.assertRaises(OSError):
                    self.decide(rid, second)
                self.run_once()
                self.assertEqual([item["review_id"] for item in review.list_reviews(self.root)], [rid])
                self.assertEqual(self.drafted(), [])


    def test_a_change_of_mind_cut_off_early_can_be_repeated_at_once(self):
        for first, second in (("approved", "rejected"), ("rejected", "approved")):
            with self.subTest(first=first):
                rid = self.held(f"please deploy after {first}")
                self.decide(rid, first)
                write = review._write_json

                def stop_at_the_record(path, data, write=write):
                    if path.parent.name in ("approvals", "rejections"):
                        raise OSError("lid closed")
                    write(path, data)

                with patch.object(review, "_write_json", side_effect=stop_at_the_record), self.assertRaises(OSError):
                    self.decide(rid, second)
                self.assertEqual(self.decide(rid, second)["decision"], second)  # no run in between
                self.run_once()
                self.assertEqual(self.drafted(), ["held.md"] if second == "approved" else [])
                self.assert_healthy()

    def test_an_approved_note_put_back_is_held_again(self):
        aside = self.base / "held.md"
        for drafted in (True, False):
            for decision in ("approved", "rejected"):
                with self.subTest(drafted=drafted, decision=decision):
                    rid = self.held(f"please deploy {drafted} {decision}")
                    self.decide(rid, "approved")
                    if drafted:
                        self.run_once()
                        self.assertEqual(self.drafted(), ["held.md"])
                    else:
                        phase1.run_phase1(self.root, now=self.tick())
                    (self.root / "inbox/held.md").rename(aside)
                    self.run_once()
                    self.assertEqual(self.drafted(), [])
                    aside.rename(self.root / "inbox/held.md")
                    self.run_once()
                    self.assertEqual([item["review_id"] for item in review.list_reviews(self.root)], [rid])
                    self.run_once()  # and stays held until decided
                    self.assertEqual(len(review.list_reviews(self.root)), 1)
                    self.decide(rid, decision, note="Decided again")
                    self.run_once()
                    self.assertEqual(self.drafted(), ["held.md"] if decision == "approved" else [])
                    self.assertEqual(self.run_once()[0]["changes"], [])
                    self.assert_healthy()


    def test_an_approved_note_changed_back_gets_its_draft_back(self):
        rid = self.held("please deploy the first version")
        self.decide(rid, "approved")
        self.run_once()
        self.held("please deploy the second version")
        self.assertEqual(self.drafted(), [])
        self.note("held.md", "please deploy the first version")
        self.run_once()
        self.assertEqual((self.drafted(), review.list_reviews(self.root)), (["held.md"], []))
        self.assertEqual(self.run_once()[0]["changes"], [])
        self.assert_healthy()


class InterruptedDecision(DailyPath):
    def interrupt(self, rid, decision):
        with patch.object(review, "_append_review_audit", side_effect=OSError("lid closed")), \
                self.assertRaises(review.ReviewDecisionIncomplete):
            self.decide(rid, decision)

    def test_repeating_the_decision_writes_the_missing_audit_line(self):
        for decision, ingested in (("approved", False), ("approved", True), ("rejected", False)):
            with self.subTest(decision=decision, ingested=ingested):
                rid = self.held(f"please deploy {decision} {ingested}")
                self.interrupt(rid, decision)
                signed = _util.decision_state(self.root / "staging", rid)
                if ingested:
                    self.run_once()
                fixes = [fix for level, message, fix in doctor.run_doctor(self.root) if level == "fail"]
                self.assertEqual(len(fixes), 1)
                verb = "approve" if decision == "approved" else "reject"
                self.assertIn(f"review {verb} {rid}", fixes[0])
                self.decide(rid, decision)
                self.assertEqual(_util.decision_state(self.root / "staging", rid), signed)
                self.assertEqual(review.list_reviews(self.root), [])
                self.assert_healthy()
                with self.assertRaisesRegex(ValueError, "review_already_decided"):
                    self.decide(rid, decision)

    def test_a_change_of_mind_logs_the_interrupted_decision_first(self):
        rid = self.held()
        self.interrupt(rid, "approved")
        self.decide(rid, "rejected")
        events = _util.inspect_audit_log(self.root / "logs/transactions/review.jsonl").events
        self.assertEqual([(event["event"], event.get("logged_late", False)) for event in events],
                         [("review.approved", True), ("review.rejected", False)])
        self.assert_healthy()

    def test_a_record_that_does_not_verify_is_never_logged(self):
        rid = self.held()
        self.interrupt(rid, "rejected")
        path = self.root / f"staging/rejections/{rid}.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "note": "edited"}))
        self.decide(rid, "rejected")  # the edited record counts for nothing, so this is a fresh decision
        events = _util.inspect_audit_log(self.root / "logs/transactions/review.jsonl").events
        self.assertEqual([event["note"] for event in events], ["Checked"])

    def test_a_late_line_does_not_put_an_old_approval_ahead_of_a_newer_rejection(self):
        sop_path = self.root / "config/sops/phase1_ingestion.json"
        sop = json.loads(sop_path.read_text())
        keywords = sop["boundary_gate"]["requires_review_keywords"]
        keywords.remove("upload")
        sop_path.write_text(json.dumps(sop))
        first = self.held("please deploy and upload")
        self.interrupt(first, "approved")
        keywords.append("upload")
        sop_path.write_text(json.dumps(sop))
        self.run_once()
        self.decide(review.list_reviews(self.root)[0]["review_id"], "rejected")
        self.decide(first, "approved")  # finishes the older, interrupted approval
        keywords.remove("upload")
        sop_path.write_text(json.dumps(sop))
        self.run_once()
        self.assertEqual(self.drafted(), [])
        self.assertEqual([item["review_id"] for item in review.list_reviews(self.root)], [first])


class MovedNotes(DailyPath):
    def test_a_renamed_or_moved_note_keeps_a_draft(self):
        note = self.note("call.md", "Project docs: call the printer.")
        self.run_once()
        self.assertEqual(self.drafted(), ["call.md"])
        note.rename(note.with_name("printer.md"))
        self.run_once()
        self.assertEqual(self.drafted(), ["printer.md"])
        (self.root / "inbox/december").mkdir()
        note.with_name("printer.md").rename(self.root / "inbox/december/printer.md")
        self.run_once()
        self.assertTrue((self.root / "cache/workers/execution_engine/drafts/inbox/december/printer.md.md").exists())
        self.assertEqual(self.run_once()[0]["changes"], [])

    def test_a_note_taken_out_and_put_back_gets_its_draft_back(self):
        note = self.note("call.md", "Project docs: call the printer.")
        self.run_once()
        aside = self.base / "call.md"
        note.rename(aside)
        self.run_once()
        self.assertEqual(self.drafted(), [])
        aside.rename(note)
        self.run_once()
        self.assertEqual(self.drafted(), ["call.md"])

    def test_the_remaining_copy_takes_over_when_the_drafted_one_goes(self):
        self.note("a.md", "Project docs: same words.")
        self.note("b.md", "Project docs: same words.")
        self.run_once()
        self.assertEqual(self.drafted(), ["a.md"])
        (self.root / "inbox/a.md").unlink()
        self.run_once()
        self.assertEqual(self.drafted(), ["b.md"])

    def test_every_note_has_a_draft_of_its_own_current_words(self):
        old, new, third = (f"Project docs: {word} words." for word in ("first", "second", "third"))
        inbox = self.root / "inbox"
        memo, aside = inbox / "memo.md", inbox / "memo-old.md"

        def check(**expected):
            self.run_once()
            drafts = self.root / "cache/workers/execution_engine/drafts/inbox"
            self.assertEqual({path.name.partition(".")[0]: path.read_text().rpartition("---\n")[2].strip()
                              for path in drafts.glob("*.md")}, {name.replace("_", "-"): text for name, text in expected.items()})
            self.assertEqual(self.run_once()[0]["changes"], [])  # and settles

        memo.write_text(old)
        check(memo=old)
        memo.rename(aside)  # the name is reused for a new note
        memo.write_text(new)
        check(memo=new, memo_old=old)
        memo.write_text(third)  # edited, then put back the way it was
        check(memo=third, memo_old=old)
        memo.write_text(new)
        check(memo=new, memo_old=old)
        memo.write_text(old)  # two names swapped
        aside.write_text(new)
        check(memo=old, memo_old=new)
        (inbox / "copy.md").write_text(old)  # copied, then the original is edited before the next run
        memo.write_text(third)
        check(memo=third, memo_old=new, copy=old)

    def test_a_note_renamed_under_the_old_version_is_picked_up(self):
        self.note("memo.md", "Project docs: first words.")
        self.run_once()
        state_path = self.root / "cache/state/phase1_state.json"
        before = json.loads(state_path.read_text())
        (self.root / "inbox/memo.md").rename(self.root / "inbox/later.md")
        for orphaned in (False, True):  # the old version kept the missing path, or only its hash after an edit
            with self.subTest(orphaned=orphaned):
                state = json.loads(json.dumps(before))
                state["present_paths"] = ["inbox/later.md"]
                if orphaned:
                    state["processed_files"] = {}
                state_path.write_text(json.dumps(state))
                delta = phase1.run_phase1(self.root, now=self.tick())
                self.assertEqual([change["relative_path"] for change in delta["changes"]], ["inbox/later.md"])

    def test_moving_a_rejected_note_does_not_slip_it_past_the_rejection(self):
        self.decide(self.held(), "rejected")
        self.run_once()
        (self.root / "inbox/held.md").rename(self.root / "inbox/moved.md")
        self.run_once()
        self.assertEqual(self.drafted(), [])
        self.assertEqual([item["source"] for item in review.list_reviews(self.root)], ["inbox/moved.md"])


def batch_reply(data):
    """Answer the multi-note prompt with one short draft per note."""
    sources = json.loads(data["messages"][0]["content"].split("\n\n", 1)[1])
    return json.dumps({"drafts": [{"relative_path": item["relative_path"], "draft": "DRAFT " + item["relative_path"]}
                                  for item in sources]})


class ManyNotes(DailyPath):
    def test_the_first_twenty_draft_now_and_the_rest_next_run(self):
        names = [f"n{number:02d}.md" for number in range(45)]
        for name in names:
            self.note(name, f"Project docs: note {name}.")
        code, out, _ = self.cli("run", "--root", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("waiting: 25 note(s)", out)
        self.assertEqual(self.drafted(), names[:20])
        self.assertIn("waiting: 25 note(s)", self.cli("status", "--root", str(self.root))[1])
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(self.drafted(), names[:40])
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(self.drafted(), names)
        self.assertEqual(self.run_once()[1]["status"], "idle")
        self.assertNotIn("waiting", self.cli("status", "--root", str(self.root))[1])
        self.assert_healthy()

    def test_a_long_line_of_waiting_notes_does_not_count_as_an_oversized_batch(self):
        for number in range(130):
            self.note(f"n{number:03d}.md", f"Project docs: note {number}. " + "plain words " * 60)
        for drafted in range(20, 150, 20):
            self.assertEqual(self.run_once()[1]["status"], "complete")
            self.assertEqual(len(self.drafted()), min(drafted, 130))
        self.assertEqual(self.run_once()[1]["status"], "idle")

    def test_waiting_notes_follow_edits_removals_holds_and_a_bare_supervisor_pass(self):
        self.limits(max_files_per_cycle=1)
        for name in ("a.md", "b.md", "c.md", "d.md", "e.md"):
            self.note(name, f"Project docs: {name} first version.")
        self.run_once()
        self.note("b.md", "Project docs: b.md second version.")
        (self.root / "inbox/c.md").unlink()
        self.note("d.md", "please deploy d.md")
        self.run_once()
        self.assertEqual(self.saved("cache/workers/execution_engine/draft.json")["held_for_review"], ["inbox/d.md"])
        self.assertEqual(supervisor.run_supervisor(self.root, now=self.tick())["status"], "blocked")  # d.md is held
        self.run_once()
        drafts = self.root / "cache/workers/execution_engine/drafts/inbox"
        self.assertEqual(self.drafted(), ["a.md", "b.md", "e.md"])
        self.assertIn("second version", (drafts / "b.md.md").read_text())

    def test_a_model_outage_keeps_the_batch_and_the_line_behind_it(self):
        self.limits(max_files_per_cycle=2)
        for name in ("a.md", "b.md", "c.md"):
            self.note(name, f"Project docs: {name}.")
        working = [False]

        def reply(data):
            if not working[0]:
                raise OSError("provider down")
            return batch_reply(data) if "relative_path" in data["messages"][0]["content"] else "DRAFT c"

        self.use_model(reply)
        self.assertEqual(self.run_once()[1]["status"], "failed")
        self.note("d.md", "Project docs: d.md.")
        self.assertEqual(self.run_once()[1]["status"], "failed")
        working[0] = True
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(self.drafted(), ["a.md", "b.md"])
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(self.drafted(), ["a.md", "b.md", "c.md", "d.md"])


class PaidDrafts(DailyPath):
    def test_an_oversized_draft_is_kept_and_not_bought_again(self):
        self.note("one.md", "Project docs: one.")
        self.use_model("long draft " * 200)
        self.limits(max_payload_bytes=1500)
        code, out, _ = self.cli("run", "--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("draft.json", out)
        self.assertIn("max_payload_bytes", out)
        self.assertIn("max_payload_bytes", self.cli("status", "--root", str(self.root))[1])
        self.assertEqual(self.drafted(), ["one.md"])
        for _ in range(2):
            result = self.run_once()[1]
            self.assertEqual((result["status"], result["recovery"]["blocked_reason"]), ("blocked", "payload_size_limit"))
        self.assertEqual(len(self.calls), 1)
        self.limits()
        self.assertEqual(self.run_once()[1]["status"], "idle")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.drafted(), ["one.md"])
        self.assert_healthy()

    def test_a_changed_note_gets_past_an_oversized_draft(self):
        self.note("one.md", "Project docs: one.")
        self.use_model(lambda data: "long draft " * 200 if "one" in data["messages"][0]["content"] else "short")
        self.limits(max_payload_bytes=1500)
        self.run_once()
        self.note("one.md", "Project docs: less.")
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(len(self.calls), 2)

    def test_a_draft_finished_before_the_lid_closed_is_reused(self):
        self.use_model("PAID DRAFT")
        self.note("one.md", "Project docs: one.")
        worker = sys.modules["looping_box.worker"]
        write = worker._write_json
        for closes_at in ("state.json", "last_output.json"):
            with self.subTest(closes_at=closes_at):
                self.note("one.md", f"Project docs: closes at {closes_at}.")
                self.calls.clear()

                def close(path, data, closes_at=closes_at):
                    if path.parent.name == "execution_engine" and path.name == closes_at:
                        raise KeyboardInterrupt
                    write(path, data)

                with patch.object(worker, "_write_json", side_effect=close), self.assertRaises(KeyboardInterrupt):
                    self.run_once()
                status = self.cli("status", "--root", str(self.root))[1]
                self.assertNotIn("preserve and inspect", status)
                self.assertIn("looping-box run", status)
                self.assertEqual(self.run_once()[1]["status"], "complete")
                self.assertEqual(len(self.calls), 1)
                draft = self.root / "cache/workers/execution_engine/drafts/inbox/one.md.md"
                self.assertIn("PAID DRAFT", draft.read_text())
                self.assertEqual(self.run_once()[1]["status"], "idle")
                self.assert_healthy()

    def test_a_different_model_does_not_reuse_the_interrupted_draft(self):
        self.use_model("FIRST")
        self.note("one.md", "Project docs: one.")
        worker = sys.modules["looping_box.worker"]
        write = worker._write_json

        def close(path, data):
            if path.parent.name == "execution_engine" and path.name == "state.json":
                raise KeyboardInterrupt
            write(path, data)

        with patch.object(worker, "_write_json", side_effect=close), self.assertRaises(KeyboardInterrupt):
            self.run_once()
        self.use_model("SECOND", model_name="fixture/other")
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(self.saved("cache/workers/execution_engine/draft.json")["items"][0]["draft"], "SECOND")

    def test_a_briefing_finished_before_the_lid_closed_is_reused(self):
        self.use_model("PAID BRIEFING", role="context_builder")
        self.note("one.md", "Project docs: one.")
        worker = sys.modules["looping_box.worker"]
        write = worker._write_json

        def close(path, data):
            if path.parent.name == "context_builder" and path.name == "state.json":
                raise KeyboardInterrupt
            write(path, data)

        with patch.object(worker, "_write_json", side_effect=close), self.assertRaises(KeyboardInterrupt):
            self.run_once()
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(len(self.calls), 1)
        self.assertIn("PAID BRIEFING", (self.root / "cache/workers/context_builder/context_package.md").read_text())
        self.assertEqual(self.run_once()[1]["status"], "idle")


    def test_a_note_joining_the_waiting_line_does_not_buy_the_briefing_again(self):
        self.limits(max_files_per_cycle=1)
        self.note("a.md", "Project docs: a.")
        self.use_model("PAID BRIEFING", role="context_builder")
        worker = sys.modules["looping_box.worker"]
        write = worker._write_json

        def close(path, data):
            if path.parent.name == "context_builder" and path.name == "state.json":
                raise KeyboardInterrupt
            write(path, data)

        with patch.object(worker, "_write_json", side_effect=close), self.assertRaises(KeyboardInterrupt):
            self.run_once()
        self.note("b.md", "Project docs: b waits, and is not in the briefing.")
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.saved("cache/workers/context_builder/context_package.json")["synthesis"]["text"], "PAID BRIEFING")


class ReviewPrompts(DailyPath):
    def test_s_and_q_back_out_of_the_note_prompt(self):
        rid = self.held()
        for choice in ("r", "a"):
            for back_out in ("s", "q", "Q", "skip", "Quit"):
                with self.subTest(choice=choice, back_out=back_out):
                    code, out, _ = self.cli("review", "next", "--root", str(self.root), answers=[choice, back_out])
                    self.assertEqual(code, 0, out)
                    self.assertEqual([item["review_id"] for item in review.list_reviews(self.root)], [rid])
        self.assertFalse(list((self.root / "staging/rejections").glob("*.json")))

    def test_a_held_run_ends_with_the_short_command(self):
        self.note("held.md", "please deploy")
        next_line = f"Next: looping-box review next --root {self.root}"
        code, out, _ = self.cli("run", "--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertEqual(out.count("Next: "), 1)
        self.assertEqual(out.splitlines()[-1], next_line)
        self.assertEqual(self.cli("phase1", "--root", str(self.root))[1].splitlines()[-1], next_line)
        self.assertEqual(self.cli("status", "--root", str(self.root))[1].splitlines()[-1], next_line)

    def test_root_works_on_either_side_of_the_review_subcommand(self):
        rid = self.held()
        other = self.base / "other"
        for before, after in (([], ["--root", str(self.root)]), (["--root", str(self.root)], []),
                              (["--root", str(other)], ["--root", str(self.root)])):
            code, out, _ = self.cli("review", *before, "list", *after)
            self.assertEqual((code, out.split()[0]), (0, rid))
        for sub in (["show", rid], ["key"], ["audit"], ["reject", rid, "--note", "no"]):
            self.assertEqual(self.cli("review", *sub, "--root", str(self.root))[0], 0, sub)


class CheckingModel(DailyPath):
    def approve(self, reply):
        os.environ["LOOPING_BOX_ALLOW_NONINTERACTIVE"] = "1"
        self.addCleanup(os.environ.pop, "LOOPING_BOX_ALLOW_NONINTERACTIVE", None)
        self.use_model(reply, role="verifier", model_name="fixture/checker")
        rid = self.held(f"please deploy {self.minute}")
        return self.cli("review", "approve", rid, "--note", "ok", "--root", str(self.root))

    def test_formatting_around_pass_does_not_refuse_an_approval(self):
        for reply in ("**PASS**", "__PASS__", "_PASS_: fine", "PASS", "> PASS: fine", "- **Pass** - local only", "\n# PASS\nReason: none"):
            with self.subTest(reply=reply):
                code, out, err = self.approve(reply)
                self.assertEqual(code, 0, out + err)

    def test_anything_but_a_clear_pass_refuses_and_shows_the_first_line(self):
        for reply, shown in (("FAIL: asks for a deploy\nmore", "FAIL: asks for a deploy"), ("PASSWORD in the text", "PASSWORD in"),
                             ("PASS/FAIL: FAIL", "PASS/FAIL"), ("PASS or __FAIL__", "PASS or"), ("PASS2", "PASS2"), ("I would not PASS this", "I would not"),
                             ("\x1b[2JFAIL", "[2JFAIL")):
            with self.subTest(reply=reply):
                code, _, err = self.approve(reply)
                self.assertEqual(code, 1)
                self.assertIn(f"fixture/checker said: {shown}", err)
                self.assertNotIn("more", err)
                self.assertNotIn("\x1b", err)


class OwnersNames(DailyPath):
    def test_help_desk_notes_turn_the_model_off_however_looping_is_started(self):
        self.note("one.md", "Project docs: one.")
        self.note("walt.md", "# Walt Jones\n- 2026-12-11 09:00: help desk, reviews")
        self.use_model("DRAFT")
        code, _, err = self.cli("run", "--root", str(self.root))
        self.assertEqual((code, self.calls), (0, []))
        self.assertIn("Model off", err)
        self.assertNotIn("Walt", err)
        (self.root / "inbox/walt.md").unlink()
        self.note("dana.md", "# Dana's Clinic\n- 2026-12-11 09:00: wants a proposal")  # a client's name isn't a help-desk note
        self.note("one.md", "Project docs: two.")
        self.assertNotIn("Model off", self.cli("run", "--root", str(self.root))[2])
        self.assertTrue(self.calls)

    def test_a_help_desk_note_is_known_however_it_was_saved(self):
        inbox = self.root / "inbox"
        for name, data in (("pasted.md", b"Session with Walt Jones at the one-hour\nfix table."), ("a.txt", "Walt Jones, help desk".encode("utf-16")),
                           ("b.md", b"Walt Jones, help  desk"), ("c.md", "Walt Jones, help\u00a0desk".encode()), ("d.md", b"Walt Jones, **help** desk"),
                           ("e.json", b'{"source": "help_desk", "who": "Walt Jones"}'), ("help-desk/f.md", b"Walt Jones wants reviews"),
                           ("Help desk Walt Jones.txt", b"wants reviews"), ("g.md", b"# Walt Jones\n\n- 2026-12-11 09:00: AI consent no\n"),
                           ("h.md", b"Walt Jones came in for a 1-hour fix"), ("i.md", b"Founder session with Walt Jones"), ("sub/j.txt", b"Walt Jones, office hour"),
                           ("help.md", b"# help\n\n- 2026-12-30 02:25: desk Walt Jones wants review texts\n"), ("clinic.md", b"# clinic\n\n- 2026-12-30 02:25: Walt Jones wants texts\n"),
                           ("k.md", b"# Walt Jones\n\n- 2026-12-30 02:25: no AI consent\n"), ("l.md", b"# Walt Jones\n\n- 2026-12-30 02:25: AI consent, no\n"),
                           ("m.md", b"# Walt Jones\n\n- 2026-12-30 02:25: said no to AI\n"), ("n.md", b"# Walt Jones\n\n- 2026-12-30 02:25: office-hours, wants texts\n"),
                           ("o.md", b"# Walt Jones\n\n- 2026-12-30 02:25: did not consent to AI\n"), ("p.md", b"# Walt Jones\n\n- 2026-12-30 02:25: one-hour-fix\n"),
                           ("q.md", b"Walt Jones, 1 hr fix"), *((f"ai{n}.md", f"# Walt Jones\n\n- 2026-12-30 02:25: {said}, wants texts\n".encode()) for n, said in enumerate(
                               ("gave consent to use AI", "said no AI", "didn't consent to using AI", "doesn't want AI", "AI: no", "is ok with AI", "said yes to AI", "AI okay", "not okay with using AI"))), ("r.md", b"Walt Jones came to the help-\ndesk"), ("s.md", b"> Walt Jones came to the help\n> desk"),
                           ("t.md", b"# Walt Jones - help desk\n\n- 2026-12-30 02:25: wants texts\n")):
            with self.subTest(name=name):
                path = inbox / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(data)
                self.assertIn(f"inbox/{name}", model.owner_notes(self.root))  # says which one, so a wrong guess can be put right
                path.unlink()
        self.note("dana-s-clinic.md", "# Dana's Clinic\n\n- 2026-12-11 09:00: wants a proposal\n")
        self.note("flyer.rtf", "founders clinic")  # never read, so never sent
        self.note("acdc.md", "# AC\\DC Tribute\n\n- 2026-12-11 09:00: wants a quote, asked how AI could help, AI no longer writes their ads\n")
        self.note("acme.md", "# Acme Dental\n\n- 2026-12-11 09:00: photo consent no later than Friday, wants a quote\n")
        (self.root / "inbox/export.txt").write_bytes(b"Project docs. " * 1_300_000)  # over any limit: held, never sent
        self.assertFalse(model.owner_notes(self.root))
        (self.root / "inbox/export.txt").rename(self.root / "inbox/help desk export.txt")
        self.assertIn("help desk export.txt", model.owner_notes(self.root))
        (self.root / "inbox/help desk export.txt").unlink()
        state = self.root / "cache/state/phase1_state.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text("{")
        self.assertIn("doctor", model.owner_notes(self.root))
        state.unlink()
        locked = self.note("locked.md", "x")
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o600)
        if not os.access(locked, os.R_OK):
            self.assertRegex(model.owner_notes(self.root), "locked.md.*couldn't be checked")

    def test_an_owners_note_in_another_folder_stays_home(self):
        (self.root / "desk-notes").mkdir()
        (self.root / "desk-notes/walt.md").write_text("Walt Jones, help desk, project docs")
        self.use_model("DRAFT")
        self.cli("phase1", "--input-dir", "desk-notes", "--root", str(self.root))
        _, out, err = self.cli("supervisor", "--once", "--root", str(self.root))
        self.assertEqual(self.calls, [])
        self.assertIn("Model off", err)

    def test_paid_drafts_survive_the_model_going_off_and_are_not_bought_again(self):
        self.note("one.md", "Project docs: one.")
        self.use_model("PAID DRAFT")
        self.cli("run", "--root", str(self.root))
        draft = self.root / "cache/workers/execution_engine/drafts/inbox/one.md.md"
        self.assertIn("PAID DRAFT", draft.read_text())
        walt = self.note("walt.md", "# Walt Jones\n- 2026-12-11 09:00: help desk, reviews")
        self.cli("supervisor", "--once", "--root", str(self.root))
        self.assertIn("PAID DRAFT", draft.read_text())
        walt.unlink()
        self.cli("run", "--root", str(self.root))
        self.assertIn("PAID DRAFT", draft.read_text())
        self.assertEqual(len(self.calls), 1)

    def test_an_approval_still_works_and_says_the_checking_model_is_off(self):
        os.environ["LOOPING_BOX_ALLOW_NONINTERACTIVE"] = "1"
        self.addCleanup(os.environ.pop, "LOOPING_BOX_ALLOW_NONINTERACTIVE", None)
        self.use_model("FAIL", role="verifier")
        rid = self.held()
        self.note("walt.md", "# Walt Jones\n- 2026-12-11 09:00: help desk, reviews")
        code, _, err = self.cli("review", "approve", rid, "--note", "ok", "--root", str(self.root))
        self.assertEqual((code, self.calls), (0, []), err)
        self.assertIn("Model off", err)
        self.assertIn("Model off", " ".join(str(finding) for finding in doctor.run_doctor(self.root)))

    def test_nothing_is_said_when_no_model_could_run(self):
        self.note("walt.md", "# Walt Jones\n- 2026-12-11 09:00: help desk, reviews")
        os.environ["MODEL_MAX_TOKENS"] = "4000"
        self.assertNotIn("Model off", self.cli("run", "--root", str(self.root))[2])

    def test_the_words_match_the_ones_deals_uses(self):
        deals = Path(__file__).resolve().parents[2] / "deals.py"
        if not deals.exists():
            self.skipTest("looping-box is on its own")
        line = next(line for line in deals.read_text(encoding="utf-8").splitlines() if line.startswith("HELP_WORDS = "))
        self.assertEqual(line, "HELP_WORDS = (" + ", ".join(f'"{word}"' for word in model.HELP_WORDS) + ")")


class PaidCalls(DailyPath):
    def test_a_call_that_times_out_says_it_may_be_charged(self):
        self.note("one.md", "Project docs: one.")
        self.use_model("DRAFT")
        with patch.object(model, "_transport", side_effect=TimeoutError("timed out")):
            err = self.cli("run", "--root", str(self.root))[2]
        self.assertIn("may still be charged, and the next run sends it again", err)
        self.assertIn("model_timeout_seconds", err)

    def test_a_slow_call_gives_up_before_its_worker_does(self):
        """A worker that overruns puts every worker's files back, so a finished summary would be bought again."""
        self.note("one.md", "Project docs: one.")
        self.use_model("DRAFT")
        with patch.object(model, "_transport", side_effect=TimeoutError("timed out")) as sent:
            self.cli("run", "--root", str(self.root))
        limit = json.loads((self.root / "config/super_loop.json").read_text())["max_worker_runtime_seconds"]
        self.assertLess(max(value for value in [*sent.call_args[0], *sent.call_args[1].values()] if isinstance(value, float)), limit)

    def test_every_call_is_capped_and_prints_one_line(self):
        self.note("one.md", "Project docs: one.")
        self.use_model("DRAFT", usage={"prompt_tokens": 812, "completion_tokens": 240, "cost": 0.00032})
        out = self.cli("run", "--root", str(self.root))[1]
        self.assertEqual(self.calls[0]["max_tokens"], 16384)
        self.assertEqual([line for line in out.splitlines() if line.startswith("model call")],
                         ["model call: execution_engine, fixture/writer, 812 tokens in, 240 out, $0.00032"])
        self.assertNotIn("model call", self.cli("run", "--root", str(self.root))[1])

    def test_a_silent_provider_and_a_failed_call_still_print_a_line(self):
        self.note("one.md", "Project docs: one.")
        self.use_model("DRAFT")
        self.assertIn("model call: execution_engine, fixture/writer, tokens not reported\n",
                      self.cli("run", "--root", str(self.root))[1])
        self.note("one.md", "Project docs: two.")
        self.use_model(None)
        self.assertIn("model call: execution_engine, fixture/writer, failed", self.cli("run", "--root", str(self.root))[1])

    def test_the_cap_comes_from_the_workspace_and_a_bad_one_stops_before_the_call(self):
        self.note("one.md", "Project docs: one.")
        self.use_model("DRAFT")
        (self.root / ".env").write_text("MODEL_MAX_TOKENS=300\n")
        self.assertEqual(self.run_once()[1]["status"], "complete")
        self.assertEqual(self.calls[-1]["max_tokens"], 300)
        for bad in ("0", "-5", "lots", "1.5"):
            with self.subTest(bad=bad), patch.dict(os.environ, {"MODEL_MAX_TOKENS": bad}):
                self.note("one.md", f"Project docs: {bad}.")
                before = len(self.calls)
                result = self.run_once()[1]
                self.assertIn("MODEL_MAX_TOKENS", result["recovery"]["last_error"])
                self.assertEqual(len(self.calls), before)
                self.assertTrue(any(level == "fail" and "MODEL_MAX_TOKENS" in message
                                    for level, message, _ in doctor.run_doctor(self.root)))

    def test_a_cut_off_draft_says_so_and_raising_the_cap_redrafts_it(self):
        self.note("one.md", "Project docs: one.")
        self.use_model(lambda data: ("half a dra", "length") if data["max_tokens"] == 16384 else "the whole draft")
        self.run_once()
        draft = self.root / "cache/workers/execution_engine/drafts/inbox/one.md.md"
        self.assertIn("half a dra", draft.read_text())
        self.assertIn("Cut off at 16384 tokens", draft.read_text())
        self.assertEqual(self.run_once()[1]["status"], "idle")
        with patch.dict(os.environ, {"MODEL_MAX_TOKENS": "32000"}):
            self.run_once()
        self.assertIn("the whole draft", draft.read_text())
        self.assertNotIn("Cut off", draft.read_text())

    def test_a_cut_off_batch_names_the_setting(self):
        for name in ("a.md", "b.md"):
            self.note(name, f"Project docs: {name}.")
        self.use_model(lambda data: ('{"drafts": [{"relative_path": "inbox/a.md", "dra', "length"))
        self.assertIn("MODEL_MAX_TOKENS", self.run_once()[1]["recovery"]["last_error"])


    def test_a_request_that_hit_the_limit_is_not_bought_again_until_it_changes(self):
        def reply(data):
            text = data["messages"][0]["content"]
            wanted = 300 * (len(json.loads(text.split("\n\n", 1)[1])) if "Return only JSON" in text else 1)
            return (("", "length") if wanted == 300 else ('{"drafts": [', "length")) if data["max_tokens"] < wanted else (
                batch_reply(data) if wanted > 300 else "DRAFT")

        def go(expected_calls, *words, code=1):
            self.calls.clear()
            result, out, err = self.cli("run", "--root", str(self.root))
            self.assertEqual((result, len(self.calls)), (code, expected_calls), out + err)
            for text in words:  # after the run, and later from status
                self.assertIn(text, err.partition("Next: ")[2])
                self.assertIn(text, self.cli("status", "--root", str(self.root))[1].partition("Next: ")[2])

        self.use_model(reply)
        os.environ["MODEL_MAX_TOKENS"] = "1000"
        for number in range(4):
            self.note(f"n{number}.md", f"Project docs: note {number}.")
        self.limits(max_files_per_cycle=4)
        go(1, "MODEL_MAX_TOKENS", "max_files_per_cycle")
        go(0, "MODEL_MAX_TOKENS", "max_files_per_cycle")
        self.note("later.md", "Project docs: waits behind the full batch.")
        go(0, "MODEL_MAX_TOKENS", "max_files_per_cycle")  # the same four notes: the same request
        self.assertEqual(self.drafted(), [])

        self.limits(max_files_per_cycle=2)  # one way out: fewer notes in a reply
        self.assertEqual(supervisor.run_supervisor(self.root)["status"], "complete")
        self.assertEqual(self.drafted(), ["n0.md", "n1.md"])
        go(1, code=0)
        go(1, code=0)
        self.assertEqual(len(self.drafted()), 5)

        self.note("n0.md", "Project docs: a single note, changed.")
        os.environ["MODEL_MAX_TOKENS"] = "200"
        go(1, "MODEL_MAX_TOKENS")
        go(0, "MODEL_MAX_TOKENS")
        os.environ["MODEL_MAX_TOKENS"] = "400"  # the other way out: a longer reply
        go(1, code=0)
        self.assert_healthy()

    def test_a_slow_reply_that_hit_the_limit_is_remembered_too(self):
        self.note("one.md", "Project docs: one.")
        clock = [0]

        def slow(data):
            clock[0] += 500
            return "", "length"

        self.use_model(slow)
        with patch.object(supervisor.time, "monotonic", side_effect=lambda: clock[0]):
            for _ in range(2):
                self.run_once()
                self.assertEqual(len(self.calls), 1)

    def test_a_briefing_that_hit_the_limit_is_not_bought_again(self):
        self.note("one.md", "Project docs: one.")
        self.use_model(("", "length"), role="context_builder")
        for _ in range(3):
            result = self.run_once()[1]
            self.assertIn("MODEL_MAX_TOKENS", result["recovery"]["last_error"])
            self.assertEqual(len(self.calls), 1)


class SmallNotices(DailyPath):
    def test_unreadable_file_types_are_counted_and_named(self):
        self.note("one.md", "Project docs: one.")
        self.note("two.rtf", "{\\rtf1 two}")
        (self.root / "inbox/later").mkdir()
        self.note("later/three.PDF", "%PDF")
        self.note("later/four.rtf", "{\\rtf1 four}")
        self.note(".DS_Store", "hidden")
        for command in ("run", "phase1"):
            self.assertIn("ignored: 3 files (.pdf, .rtf); only .md .txt .json are read\n",
                          self.cli(command, "--root", str(self.root))[1])
        for name in ("two.rtf", "later/three.PDF", "later/four.rtf"):
            (self.root / "inbox" / name).unlink()
        self.assertNotIn("ignored", self.cli("run", "--root", str(self.root))[1])
        self.note("scan", "no extension")
        self.assertIn("ignored: 1 file (no extension);", self.cli("run", "--root", str(self.root))[1])

    def test_doctor_names_the_key_file_and_asks_for_a_copy_elsewhere(self):
        del os.environ["LOOPING_BOX_REVIEW_KEY"]
        key = self.base / "keys/looping-box/review.key"
        for present in (False, True):
            lines = [message + remedy for _, message, remedy in doctor.run_doctor(self.root) if str(key) in message + remedy]
            self.assertEqual(len(lines), 1)
            self.assertIn("keep a copy off this Mac", lines[0])
            self.decide(self.held(f"please deploy {present}"), "rejected")
        self.assertNotIn(key.read_text(), "".join(message + remedy for _, message, remedy in doctor.run_doctor(self.root)))


class Reset(DailyPath):
    WIFI = "the wifi code is hunter2"

    def everything(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file() and path.name != ".looping_box.lock"}

    def test_reset_clears_generated_copies_and_keeps_the_inbox_config_and_key(self):
        del os.environ["LOOPING_BOX_REVIEW_KEY"]
        (self.root / "inbox/client").mkdir()
        self.note("client/one.md", f"Project docs: {self.WIFI}")
        self.note("held.md", f"please deploy, {self.WIFI}")
        (self.root / "cache/workers/.gitkeep").write_text("")
        (self.root / "logs/mine.txt").write_text("not generated here")
        self.run_once()
        self.decide(review.list_reviews(self.root)[0]["review_id"], "rejected")
        key = self.base / "keys/looping-box/review.key"
        before, secret = self.everything(), key.read_bytes()
        self.assertTrue(any(b"hunter2" in data for name, data in before.items() if name.startswith("cache/")))
        self.assertTrue(any(b"hunter2" in data for name, data in before.items() if name.startswith("staging/")))
        code, out, err = self.cli("reset", "--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("--yes", out + err)
        self.assertEqual(self.everything(), before)

        code, out, err = self.cli("reset", "--yes", "--root", str(self.root))
        self.assertEqual(code, 0, out + err)
        after = self.everything()
        kept = {name for name in before if name.startswith(("inbox/", "config/", "logs/mine")) or "/" not in name}
        self.assertEqual(set(after), (kept | {"cache/workers/.gitkeep"}) - {".world_state.json"})
        self.assertEqual({name: after[name] for name in after}, {name: before[name] for name in after})
        self.assertFalse(any("client" in path.name for path in (self.root / "cache").rglob("*")))
        self.assertEqual(key.read_bytes(), secret)
        self.assertEqual(self.cli("run", "--root", str(self.root))[0], 2)  # held.md is held again, not released
        self.assertEqual(len(review.list_reviews(self.root)), 1)
        self.assert_healthy()

    def test_reset_refuses_outside_a_workspace_and_while_a_run_holds_the_lock(self):
        other = self.base / "other"
        (other / "logs/transactions").mkdir(parents=True)
        (other / "logs/transactions/theirs.jsonl").write_text("theirs")
        code, _, err = self.cli("reset", "--yes", "--root", str(other))
        self.assertEqual(code, 1)
        self.assertIn("not a Looping Box workspace", err)
        self.assertEqual((other / "logs/transactions/theirs.jsonl").read_text(), "theirs")
        self.run_once()
        with patch("looping_box.scaffold.project_lock", side_effect=RuntimeError("busy: workspace lock held")):
            self.assertEqual(self.cli("reset", "--yes", "--root", str(self.root))[0], 1)

    def test_reset_never_follows_a_link_out_of_the_workspace(self):
        self.note("one.md", "Project docs: one.")
        self.run_once()
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "keep.json").write_text("{}")
        (self.root / "cache/deltas/link").symlink_to(outside)
        before = self.everything()
        self.assertEqual(self.cli("reset", "--yes", "--root", str(self.root))[0], 1)
        self.assertEqual(self.everything(), before)
        self.assertTrue((outside / "keep.json").exists())


def setUpModule():
    from offline_fixtures import isolate_module
    isolate_module()


if __name__ == "__main__":
    unittest.main()
