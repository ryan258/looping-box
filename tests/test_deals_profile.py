"""The deals profile routes client call notes to proposal/follow-up drafts."""
import json
import tempfile
from pathlib import Path

try:
    from test_cli import _IsolatedCliTest, _run
except ImportError:  # run as tests.test_deals_profile
    from tests.test_cli import _IsolatedCliTest, _run

CALL = ("Discovery call with Dana (fictional landscaping crew).\n"
        "Quotes take two evenings a week; two jobs lost to faster competitors.\n"
        "Budget is unclear. Scope: one quote template plus intake form.\n")
DONE = ("Delivered the intake form to Priya (fictional bakery). Before and after: orders typed twice, now once.\n"
        "Testimonial: \"Mornings are calm again.\" Next: propose routing as a follow-on.\n")
CLINIC = "Clinic with L. (booking app). Buyer: studio owners. Next step: ask three owners about no-shows by Dec 22.\n"
FIX = "Help desk: one-hour fix with W. (fictional lawn crew). Set up a missed-call text-back; he was losing about two jobs a week. Check in Dec 22.\n"
QUIET = "Marcus went quiet after the phase one offer. Plan a follow up next week.\n"


class DealsProfileTests(_IsolatedCliTest):
    def test_call_notes_route_to_proposal_and_follow_up_without_review_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "ws"
            self.assertEqual(_run("init", str(root), "--profile", "deals")[0], 0)
            self.assertIn("## Options", (root / "config/drafts/proposal.md").read_text())
            self.assertTrue((root / "config/drafts/follow_up.md").is_file())
            (root / "inbox/dana-call.md").write_text(CALL)
            (root / "inbox/marcus.md").write_text(QUIET)
            (root / "inbox/priya-done.md").write_text(DONE)
            (root / "inbox/l-clinic.md").write_text(CLINIC)
            (root / "inbox/w-fix.md").write_text(FIX)
            self.assertEqual(_run("run", "--root", str(root))[0], 0)
            code, out = _run("review", "--root", str(root), "list", "--json")
            self.assertEqual((code, json.loads(out)), (0, []))  # prices and budgets are not outward actions
            draft = json.loads((root / "cache/workers/execution_engine/draft.json").read_text())
            routes = {item["relative_path"]: item["matched_routes"] for item in draft["items"]}
            self.assertEqual(routes["inbox/dana-call.md"][0], "proposal")
            self.assertEqual(routes["inbox/marcus.md"][0], "follow_up")
            self.assertEqual(routes["inbox/priya-done.md"][0], "case_study")
            self.assertEqual(routes["inbox/l-clinic.md"][0], "clinic_follow_up")
            self.assertEqual(routes["inbox/w-fix.md"][0], "fix_follow_up")
            self.assertIn("## Clinic log line", (root / "config/drafts/fix_follow_up.md").read_text())
            self.assertIn("[ASK FOR QUOTE]", (root / "config/drafts/case_study.md").read_text())
