# Looping Box — zero-to-hero review and professional-grade proposal

This is the original December 5 baseline review and the four implementation
updates recorded during that session. Its opening inventory describes the tree
before those changes. See [current review status](../REVIEW.md) for Ryan’s
local-use scope and the subsequent corrections.

Review date: December 5, 2026. Reviewed tree: `main` at `0579a0a`, in sync with `origin/main`,
clean working tree, no stash, no tags. Package version `0.2.0` (unreleased local candidate).

Evidence labels used below: **[verified]** = read in source or reproduced with a cheap local probe
during this review; **[inferred]** = reasoned from source, not executed; **[recorded]** = taken from
REVIEW.md / memory, not re-run. The test suite was not run for this review (per standing
instruction); the last recorded full run is 382 tests OK on Python 3.15.0, November 17, 2026.

---

## 1. Verdict

Looping Box is a **well-engineered evidence system wrapped around a thin product.** The trust
machinery is excellent: contained paths, kernel locking, atomic writes, schema-validated artifacts,
HMAC-signed human decisions bound to payload and verifier hashes, hash-chained audit logs, honest
limitation docs. Very few personal tools are this careful.

What a professional actually receives today is weak:

1. **The draft.** Offline, `draft.md` is the compacted first 500 characters of each file. With a
   model, the model also sees only those 500 characters and a hard-coded "short working note"
   prompt. There is no way to say what kind of draft you want.
2. **The gate.** The default keyword list is ordinary business vocabulary. A probe of eight normal
   work notes held seven of them; two landed in the `blocked` class, which needs `--allow-blocked`
   (section 4, C01). In real use nearly every file goes to review.
3. **Review ergonomics.** `review list` prints IDs and payload paths but not the source file, the
   reason, or where the match occurred. `review show` dumps raw JSON.

So the next leap is not more hardening. It is making the **output worth reviewing** and making the
**review fast and precise**, while keeping the evidence layer intact.

North star I recommend: **"a local drafting desk you can hand to an auditor."** Drop files in, get
useful drafts with citations back to the source, clear the few genuinely risky items in seconds,
and export a verifiable evidence bundle.

---

## 2. Where it stands

| Area | State |
|---|---|
| Git | `main` = `origin/main` at `0579a0a`; clean; **no current changes to review**. Last three commits (Nov 17): Python 3.15 declaration, `./box` lab launcher + tests, doc refresh. |
| Release | 0.2.0 "private local release candidate under acceptance"; no tag; license undecided (owner decision). |
| Code | 18 modules, 5,861 lines of stdlib-only Python (`src/looping_box/`). |
| Tests | 25 modules, 383 `def test_` methods, 8,425 lines; offline; last recorded 382 OK / 1 skip on 3.15.0 (99.8 s). [recorded] |
| CI | Ubuntu 3.9 (pinned 24.04) / 3.12 / 3.14 / 3.15, macOS 3.12, wheel install check, Ruff `F,B`. Last recorded run failed only on 3.9 setup; matrix since repinned, unverified. [recorded] |
| Docs | Roughly 4,000+ lines of Markdown across README, REVIEW, ROADMAP, CHANGELOG, acceptance results, two dated reviews, history, demos, 101-ways, 50 examples, sales demos, and a full brand/marketing kit (strategy, SWOT, launch copy, playbook, one-sheet PDF, fonts). |
| Companion spec | `~/Projects/_archive/looping-box-spec/{spec,tasks,plan}.md` (archived) governed 0.2.0 (T01–T12, A01–A31). |

---

## 3. Zero-to-hero: how it works

### 3.1 The loop

```
inbox/*.md|txt|json
   │  looping-box run  (= phase1, then supervisor --once)
   ▼
phase1 (phase1.py)
   • walk inbox (skip links, dotfiles, special files)
   • snapshot each file once: sha256 + decode (≤ max_file_bytes; larger = streamed hash, held as oversized_input)
   • routes = keyword labels (documentation / task_backlog / context_package)
   • gate  = normalized keyword match (action_policy.match_keywords)
   • dedupe by path+hash and by cross-path hash
   • held items → staging/reviews/<review-id>.json + staging/pending_review.json
   • approved items → released once ("approved for drafting")
   • writes cache/deltas/phase1-delta-<ts>.json, cache/state/phase1_state.json, logs/transactions/phase1.jsonl
   ▼
supervisor (supervisor.py)  — one pass, fixed topology
   • resource checks (files/cycle, payload bytes, post-hoc runtime)
   • context_builder  (worker.py) → cache/workers/context_builder/context_package.{json,md}
        optional model "synthesis" (OpenRouter role MODEL_CONTEXT_BUILDER)
   • execution_engine (worker.py) → cache/workers/execution_engine/draft.{json,md}
        offline: draft = excerpt; optional model note per item / one JSON batch call
   • snapshot/rollback worker dirs on resource-limit blocks
   • archive consumed deltas → cache/deltas/archive/
   • .world_state.json + logs/transactions/supervisor.jsonl
   ▼
review (review.py) — human act
   • list / show / approve / reject / key / audit
   • approve: interactive "type approve", nonblank note, current-source recheck,
     deterministic verifier (+ optional MODEL_VERIFIER, can only add a failure),
     HMAC record bound to payload sha + verifier sha, audit append
```

### 3.2 Module map

| Module | Lines | Job |
|---|---:|---|
| `cli.py` | 79 | Umbrella `looping-box` dispatcher; `run` = phase1 + supervisor. |
| `phase1.py` | 1018 | Ingestion, gating, review payloads, release/reconciliation, multi-queue ordering. |
| `worker.py` | 1150 | Delta intake/quarantine, carry-over, freshness, context + draft writing, history. |
| `supervisor.py` | 715 | One pass, limits, rollback, archive, world state, status text. |
| `review.py` | 530 | Decisions, verifier, CLI. |
| `_util.py` | 511 | Atomic writes, signing key, decision state, audit chains, lock facade. |
| `validation.py` / `schema.py` | 349 / 130 | In-code schemas + a small JSON-Schema validator. |
| `paths.py` | 193 | Containment, symlink refusal, safe walks. |
| `phase1`-adjacent: `queue_order.py`, `eligibility.py` | 79 / 51 | Same-second cross-queue ordering; disclosure eligibility. |
| `action_policy.py` | 188 | Keyword normalization/matching, action classes. |
| `model.py` | 236 | OpenRouter-compatible chat call, settings, redaction. |
| `locking.py` | 119 | `flock`, fork-safe ownership. |
| `doctor.py`, `report.py`, `scaffold.py` | 224 / 171 / 111 | Read-only health, Markdown report, `init`. |

### 3.3 Exit codes and roots

0 ok/idle, 1 failed/busy/declined, 2 blocked/usage. Root: `--root` → `LOOPING_BOX_ROOT` → cwd;
`init DIR` and `startday.sh` differ deliberately. Any pending review makes `run` exit 2.

### 3.4 What is worth preserving (do not regress)

- Stdlib-only runtime, offline by default, model roles opt-in per role.
- Every artifact is a readable file with a schema; unknown versions fail visibly.
- Signed decisions bound to evidence; approval means "eligible for drafting" only, never execution.
- Honest limitation language (THREAT-MODEL, "tripwire, not a guarantee").
- Read-only `doctor`/`status`/dry-run; no auto-repair of evidence.

---

## 4. Corrections (bugs, inconsistencies, contradictions)

Priority: **P0** hurts every use · **P1** wrong or misleading · **P2** friction · **P3** tidy.
Effort: S < ½ day · M ≈ 1–2 days · L > 2 days.

| ID | P | Finding | Evidence | Proposed fix | Effort |
|---|---|---|---|---|---|
| C01 | P0 | Default gate holds ordinary professional prose. Probe [verified]: "send the Q3 deck… remove the old slide" → `send, remove`; "merge the proposals, upload final PDF" → `merge, upload`; "production incident" → `production` (blocked); "keep the secret from her sister" → `secret` (blocked); "Pay attention" → `pay`. 7 of 8 held; only "Summarize the backlog" passed. | `config/sops/phase1_ingestion.json`, `action_policy.py:13-73` | Tiered gate (E03). Short-term: move low-precision verbs (`send`, `email`, `remove`, `merge`, `upload`, `pay`, `invoice`, `transfer`, `wire`, `production`, `secret`) out of the default *hold* list into a default *annotate* list; keep high-precision patterns (`rm -rf`, `\| sh`, `terraform apply`, `drop table`, `git reset --hard`, key/token literals). | M |
| C02 | P1 | The optional model verifier receives the excerpt of the item being approved, including `blocked`-class items held because they mention passwords, keys, or tokens. Approval can therefore send the most sensitive text to a remote provider. | `review.py:294-324` | Skip the model verifier for `blocked` class unless explicitly requested (`--model-verify`), or send only reasons and metadata, never the excerpt, for blocked items. Document it in THREAT-MODEL. | S |
| C03 | P1 | The runtime budget equals the per-socket model timeout (`model_timeout = max_runtime`, default 30 s). A slow but successful paid call that crosses 30 s total is marked `worker_timeout` and **rolled back**: the money is spent and the result discarded. Free/slow models routinely take 20–40 s. | `supervisor.py:594-621`, `config/super_loop.json` | Separate `model_timeout_seconds` (default 90–120) from the post-run budget. When the budget is exceeded after a *successful* call, keep the output and warn instead of rolling back; roll back only on failure. | S |
| C04 | P3 | *(Corrected during Burst 1.)* The context builder's model synthesis is **deliberately** kept out of drafting input (`tests/test_freshness_acceptance.py::test_synthesis_never_becomes_execution_input`): chaining model output into another prompt amplifies injection. It is a standalone summary, which the docs did not say. | `worker.py:200-226` | Document it as a standalone summary (done in README and `.env.example`); keep the isolation. | S |
| C05 | P1 | Status/next-step text points to legacy entry points and a checkout-only script: `looping-box-supervisor --once`, `looping-box-review list`, `Next: ./startday.sh`. An `init`-created workspace has no `startday.sh`. | `supervisor.py:129-163` | Emit `looping-box run --root <quoted root>` / `looping-box review list`, matching the approval message in `review.py`. | S |
| C06 | P1 | `review list` omits the source file and the reasons, although `list_reviews` already returns `risk_reasons`. The operator has to open JSON to learn *what* is held and *why*. | `review.py:439-441`, `review.py:61-82` | Print `id · class · source path · reasons`; add `--json`. | S |
| C07 | P2 | The draft ceiling is 500 compacted characters per file, both offline and for the model. For a multi-page note, the draft cannot reflect most of the document. | `phase1.py:605-609`, `worker.py:945-953` | See E01: bounded full-text (or chunked) drafting input, kept separate from the short excerpt used in review payloads. | M |
| C08 | P2 | `doctor` warns on any non-HTTPS endpoint, including loopback. A local model (Ollama / LM Studio at `http://127.0.0.1:…/v1`) is the *most* private configuration but is reported as a warning. | `doctor.py:158-160` | Treat `localhost`/`127.0.0.1`/`::1` HTTP as ok ("local endpoint"). | S |
| C09 | P2 | No `--version` on `looping-box`. | `cli.py:13-27` | `importlib.metadata.version("looping-box")`; print it in `doctor` too. | S |
| C10 | P2 | CI hard-codes the wheel filename `looping_box-0.2.0-py3-none-any.whl`; the next version bump breaks CI. | `.github/workflows/ci.yml:33,35` | Install `"$package_root"/dist/*.whl`. | S |
| C11 | P2 | `requires-python = ">=3.9,<3.16"`: an upper cap makes pip refuse 3.16 outright instead of letting it run. Python 3.9 is past end of life, which adds a CI special case. | `pyproject.toml` | Drop the upper cap and keep CI as the support statement. Owner choice: raise the floor to 3.10 and remove the 24.04 pin. | S |
| C12 | P3 | `stale_lock_seconds` is documented as deprecated and "never permits lock stealing", yet it is still required in the shipped config, validated, and threaded through `_project_lock`/`acquire_lock` signatures. | `supervisor.py:47,63`, `_util.py:494-510`, `validation.py:220` | Accept and ignore it in the schema, remove it from templates and signatures, and keep a doctor note for old configs. | S |
| C13 | P3 | Three sources of default policy: `DEFAULT_ACTION_CLASSES` in `action_policy.py:13`, `DEFAULT_CONFIG` in `supervisor.py:41`, and the template JSON files. Tests keep them aligned, but drift risk is permanent. | as cited | Load built-in defaults from `templates/` via `scaffold.template_text()` and delete the in-code copies. | S |
| C14 | P3 | JSON schemas exist three times: built in code (`validation.py`), mirrored to `docs/schemas/`, and mirrored again to `templates/schemas/`, which ships as package data but is never read at runtime. Tests enforce the mirroring. | `validation.py:6,243-262`, `tests/test_cli_acceptance.py:347-361` | Keep code as the source and one exported copy (`docs/schemas/`), or add `looping-box schema export DIR`. Drop `templates/schemas/`. | S |
| C15 | P3 | Agent instructions contradict each other. `CLAUDE.md`/`AGENTS.md` say GitNexus impact analysis is **MUST** before any edit. Owner policy (memory, Cyborg manual 2026-11-16) says GitNexus is optional and owner-run. The keep-or-drop decision on the generated block and `.claude/skills/gitnexus-*` is still open. | `CLAUDE.md`, `AGENTS.md` | Owner decision: either drop the generated block and skills, or rewrite them as "optional when the owner has indexed". | S |
| C16 | P3 | The approval success message always prints the custom-ingestion branch ("repeat your input, SOP, and state settings…"), which is noise for the default path. | `review.py:520-525` | Print it only when the workspace has registered custom delta dirs. | S |

---

## 5. Simplification (complexity debt)

The 0.2.0 hardening pass solved real problems, but part of the code serves a configuration surface
a single operator never uses. Each item needs an owner decision, because the spec currently
promises these surfaces.

| ID | Finding | Proposal | Payoff |
|---|---|---|---|
| S01 | `phase1 --delta-dir/--staging-dir/--state` (custom queues) drive `queue_order.py`, the `same_time_delta_order` registry, cross-queue tie handling in `_undrafted_release`, `_latest_items`, `_context_queue_deltas`, and a large share of the freshness tests. `run` already refuses these flags, and workers only read `cache/deltas`. | Deprecate custom delta/staging/state paths and keep `--input-dir` and `--sop`. Refuse to start when a workspace has registered custom dirs, with a one-time migration message. | Removes an estimated 300–500 source lines and the hardest-to-reason code paths. [inferred] |
| S02 | `super_loop.json` `workers`/`dependencies` make the topology configurable, but only one topology is valid. Other values just produce `routing_disabled` blocks. | Fix the pipeline in code and accept the fields as ignored for compatibility. | One less concept in config, doctor, status, and docs. |
| S03 | Legacy console scripts `looping-box-phase1/-worker/-supervisor/-review`. | Keep for one release with a deprecation line on stderr, then remove. | Smaller surface; consistent help text (fixes C05 at the root). |
| S04 | Config and SOP are read and validated 2–3 times per entry point (before and under the lock). `classify_reasons` re-reads and re-validates `action_classes.json` for every held item. | Read once under the lock (the pre-lock read only guarantees "no side effects on bad config"; keep that as one cheap parse). Memoize action config per run. | Faster runs on large inboxes. |
| S05 | Retained-history scans (`_retained_source_events`, `_has_drafted_review`) read every archived delta and every historical draft when reconciling a release. Cost grows with workspace age. | Add a compaction/retention command (E12) and a small release ledger in state, so reconciliation reads one file. | Bounded run time over months. |

---

## 6. Documentation and repository harmony

| ID | Finding | Proposal |
|---|---|---|
| D01 | Documentation weight far exceeds product surface. A private, unlicensed, unreleased candidate carries a brand strategy, SWOT, launch copy, marketing playbook, one-sheet PDF, bundled fonts, sales demos, and "101 ways… for fun and profit". | Move brand/marketing/sales material to `docs/archive/` (or a separate repo) until a publication decision exists. Keep README, THREAT-MODEL, RECOVERY, DEMOS, and one examples page. |
| D02 | REVIEW.md and ROADMAP.md narrate test-count history (194 → 301 → 382, with failure transcripts). That is stale evidence presented as status. | Make REVIEW.md a short table (gate, last result, date, environment) and move the narrative to `acceptance-results.md` or `docs/history/`. |
| D03 | The root is cluttered with `demo-1.sh`, `demo-2.sh`, `demo-3.sh`, `demo-env.sh`, `acceptance-results.md`, `box`, and `startday.sh`. | Move demos to `demos/` and acceptance results to `docs/`. See D04 for `box`. Keep `startday.sh` (documented). |
| D04 | `./box` forwards to two unrelated sibling tools (`../sssf`, `../ming`), and the product README has an "Owner lab launcher" section. That is personal lab wiring inside a product package. | Move `box` and its test to the Cyborg/dotfiles bin, and drop the README section. |
| D05 | README "Start offline" uses a 12-line subshell with five env resets before the first value appears. | Lead with three lines (`pipx install .` → `looping-box init ~/lb` → drop a file → `looping-box run`). Move the isolation recipe to DEMOS. |
| D06 | Two dated reviews plus `docs/history/` partly overlap. | Keep dated reviews as history and link only the latest from REVIEW.md. |

---

## 7. Professional-grade enhancement proposals

Ordered by value to a professional user, not by ease. Each one keeps the evidence layer (provenance,
signed decisions, audit append) as an invariant.

### E01 — Draft profiles: say what kind of draft you want · P0 · M

**Problem:** One hard-coded prompt ("short local working note") and a 500-character input.
**Proposal:** Add `config/drafts/<route>.md` prompt templates, selected by route label, e.g.
`meeting_notes → "Decisions / Action items (owner, date) / Open questions"`,
`task_backlog → "Prioritized checklist"`, `documentation → "Changelog-style summary"`.
Send the model a bounded full-text input (`max_draft_input_chars`, default about 12k, cut on a
line boundary), not the review excerpt. Record the template path and sha256 in the draft
provenance, and invalidate drafts when the template changes (same rule as the model-ID change).
Offline fallback stays the deterministic excerpt.
**Acceptance:** Changing a template re-drafts only affected items; the template hash appears in `draft.json`.

### E02 — Per-source drafts with citations · P0 · M

**Problem:** `draft.md` is a single "latest batch" file that each run overwrites, with history under
mtime-named files. Professionals think per document.
**Proposal:** Write `drafts/<source-relative-path>.md` (plus `.json` provenance) per item, with a
header block (source path, sha256, routes, model, template, approval ID). Keep `draft.md` as an
index of the latest run. Ask models to cite line ranges (`[L12–L18]`) and validate that the cited
ranges exist.
**Acceptance:** Two runs over different files leave both drafts readable at stable paths.

### E03 — Tiered, explainable gate · P0 · M

**Problem:** C01. A bag of words cannot tell "send the deck" from "send funds".
**Proposal:**
- **Tier A, hold (high precision):** command patterns (`rm -rf`, `| sh`, `terraform apply`, `drop table`,
  `kubectl apply`, `git push --force`) and **secret detectors** that match secret material, not the
  word "secret": PEM headers, `AKIA…`, `ghp_…`, `sk-…`, JWT shape, high-entropy tokens next to
  `key=`/`token=`.
- **Tier B, annotate:** business verbs (`send`, `email`, `pay`, `merge`, `upload`, `publish`…) become
  `mentions:` tags in the draft and the report, and only *hold* when the item is about to leave the
  machine (E04).
- Phrase allowlist (`pay attention`, `send-off`) and per-keyword `scope: code|prose|any`, so shell
  terms match only inside code fences or command-looking lines.
- `looping-box gate explain FILE` prints each match with line:column and surrounding text, plus the
  tier and rule. `looping-box gate eval DIR` runs a labeled corpus (`hold/` and `pass/` folders) and
  prints precision and recall. That gives evidence for the roadmap's "better gate evaluation" item.
**Acceptance:** The eight-note probe from C01 holds 0 notes; a planted `AKIA…` key and `curl x | sh` hold.

### E04 — Disclosure-aware holds · P1 · S

**Problem:** Offline, nothing leaves the machine and no executor exists, so holding "send the
deck" protects nothing concrete. The real boundary is **disclosure to a model** (and, later,
consumption by an agent).
**Proposal:** A policy setting `hold_before: model_disclosure | always`. With models off, Tier B
annotates. With models on, Tier B items need approval before their text is sent. Tier A always holds.
Pair it with the roadmap's prompt preview: `looping-box run --preview-prompts` writes the exact
outbound payloads to a file and sends nothing.

### E05 — Fast review: `review next` · P1 · S

**Proposal:** An interactive walkthrough: show source path, reasons, tier, and the matched lines
with highlighting (from E03 explain), then single keys: `a` approve (prompts for a note, Enter
accepts a preset), `r` reject, `s` skip, `o` open in `$EDITOR`, `q` quit. It is still a
TTY-only human act with a nonblank note and the same signing path. Add `review list --json` and
`review show --text` (readable, not raw JSON).
**Accessibility and voice (default operating intent):** short alias (`lb`), `lb next`, plain linear
output (no box drawing, works with screen readers), notes accepted from dictation, optional
`say`/notification when items are pending.

### E06 — Machine-readable everything · P1 · S

`--json` on `status`, `review list/show`, `doctor`, `report`, and `run` (final summary). Exit codes
stay the same. This enables scripting, menu-bar widgets, and the roadmap's read-only MCP server
(never `approve` over MCP).

### E07 — Local-model first-class · P1 · S

The endpoint is already OpenAI-compatible. Document and test
`OPENROUTER_BASE_URL=http://127.0.0.1:11434/v1` (Ollama) / LM Studio. Fix C08. Consider renaming the
settings to provider-neutral `LB_MODEL_BASE_URL` / `LB_MODEL_API_KEY`, keeping the old names as
aliases; local endpoints should not require a fake key. This is the strongest privacy story the
tool can tell professionals: drafting with **zero outbound disclosure**.

### E08 — Cost and reliability controls · P1 · M

Record `usage` (tokens, provider-reported cost) per call in the worker output and the audit event,
and add a `report` cost section. Add a spend cap (`max_cost_per_run_usd`, `max_calls_per_run`) that
blocks before calling. Add a bounded, visible retry (1 retry on 429/5xx with `Retry-After`, recorded
in output; never silent). Fix C03 first.

### E09 — More input formats, bounded · P2 · M

Stdlib-only first: `.eml` (`email` package: subject, from, date, text parts), `.html` (`html.parser`
text extraction), `.csv` (header + first N rows). Heavier formats (PDF, DOCX) through an optional
**converter hook** (`config/converters.json`: extension → command such as `pdftotext - -` or macOS
`textutil -convert txt -stdout`). Run it with a timeout and store the converter and its output hash
in provenance. No new Python dependencies.

### E10 — Evidence bundle export · P1 · M

`looping-box export --since 2026-12 --out bundle.zip` packs drafts, their provenance, the review
payloads and signed decisions they cite, the audit logs, and a `VERIFY.md` with a one-line verify
command (`looping-box verify bundle.zip`, which needs the key holder for HMAC checks and anyone for
hash chains). This turns "keep the trail" into something a client, manager, or auditor can receive.

### E11 — Audit anchoring · P2 · S

`report` and `export` print the current chain-head hash of each log. `looping-box audit anchor`
appends that head to a user-chosen external place (a git-tracked file, a note, an email draft the
user sends). Cheap, and it closes the "complete rewrite is undetectable" gap for anyone who anchors.

### E12 — Retention, backup, restore · P1 · M

- `looping-box backup --out FILE.tar.gz` (stdlib `tarfile`; takes the lock; includes state, staging,
  logs, drafts; excludes `.env`) and `restore` into an empty directory with doctor validation.
- `looping-box archive --before DATE`: move old deltas, history, and verifier files into a dated
  tarball with a manifest; never touch decision records or logs; update the release ledger (S05).
These meet the default-intent requirement for backup, export, and interruption recovery, and bound
disk growth.

### E13 — Scheduling recipe, not a daemon · P2 · S

Ship `docs/SCHEDULING.md` with a launchd plist and a cron line for `looping-box run --quiet`, plus a
notification on exit 2 (pending review) via `osascript`/`notify-send`. Watch mode stays out of
scope; the recipe covers the need without a resident process.

### E14 — Workspace registry · P2 · S

`~/.config/looping-box/workspaces.json` maps names to roots; `--ws client-a` resolves a root.
`looping-box workspaces` lists them with pending counts. This handles a professional who keeps one
workspace per client or project.

### E15 — Schema migrations · P2 · M

The CHANGELOG states there is no migration path. Before any v2 artifact, add `looping-box migrate`:
lock, back up (E12), transform, validate, and append an audit event. Without it, every future
schema improvement strands existing workspaces.

### E16 — `doctor --fix` for safe remedies only · P3 · S

Fix only what cannot destroy evidence: `chmod 600 .env` and key file, create missing scaffold
directories, add missing default config. Never touch state, staging, logs, or drafts.

### E17 — Shell completion and short commands · P3 · S

A small static zsh/bash completion file (`looping-box completion zsh`) for subcommands, review IDs
(read from `pending_review.json`), and `--ws` names. With the `lb` alias, this is the "minimize
typing" requirement.

---

## 8. Recommended sequence (bursts, each with a number)

| Burst | Contents | Done when |
|---|---|---|
| **1 · Harmony** (2–3 days) | C02, C03, C04, C05, C06, C08, C09, C10, C12, C13, C14, C16; D03, D04, D05 | Suite + Ruff green; `status` and `review list` show real commands, source paths, and reasons; a slow paid call is no longer discarded. |
| **2 · Precise gate** (≈1 week) | C01 → E03, E04, E05 | Eight-note probe holds 0; planted secret and pipe-to-shell hold; `review next` clears a hold in under 15 s. |
| **3 · Useful drafts** (≈1 week) | C07 → E01, E02, E07, E08 | A meeting note produces a structured per-source draft with line citations from a local model, with cost and usage recorded. |
| **4 · Handoff and longevity** (≈1 week) | E10, E11, E12, E15 | `export` → `verify` round-trips on a clean machine; backup/restore passes doctor; archive bounds disk use. |
| Later | S01–S05, E06, E09, E13, E14, E16, E17, D01, D02, D06 | Owner-chosen. |

Bursts 1–3 deliver the professional experience. Burst 4 is what makes it *trustworthy over time*.

---

## 8a. Burst 1 status (2026-12-05)

Done, uncommitted; owner ran the suite 2026-12-05: 385 tests OK (skipped=1) in 58.6 s; after removing `box` (4 tests), 381 OK (skipped=1) in 55.1 s. Items: C02, C03 (shipped default raised to 120 s; keeping paid output past the
budget remains a spec change for the owner), C04 (docs), C05, C06, C08, C09, C10, C12, C13, C14, D03, D05.
D04 done afterwards: `box` moved to `~/Projects/dotfiles/bin/box`. Deferred: C16 (P3; needs the approved payload in every path),
C11 (Python floor/cap is an owner choice).

## 8b. Burst 2 status (2026-12-05; suite 385 OK, skipped=1)

- **E03, partial.** The default list is unchanged: regression tests encode decisions to
  hold "pay", "merge", "transfer", and "production". Added instead: always-on `secret_pattern`
  (shipped `blocked`) with excerpt redaction, opt-in `init --profile notes` (an 8-note probe
  holds 0), and read-only `gate explain` / `gate eval`. Tiered annotate-vs-hold is deferred.
- **E05 done:** `review next` (TTY only, typed `override` for blocked, no forbidden approval)
  and `review list --json` (part of E06).
- **E04 deferred:** a disclosure-aware hold makes gate results depend on model config and
  changes schemas. Revisit after real use of the notes profile.
- **C01:** answered by the notes profile plus `gate eval`, not by loosening the default.

## 8c. Burst 3 status (2026-12-05; suite 387 OK, skipped=1)

- **C07 + E01 done:** bounded full-text model input (12,000 chars, numbered, redacted,
  hash-bound) and `config/drafts/<route>.md` templates, with redraft on template change.
  The bound is a constant, not a setting.
- **E02 done, adjusted:** per-source drafts live in `cache/workers/execution_engine/drafts/`,
  not a root `drafts/`, so supervisor rollback covers them. Citations are flagged, not
  rejected. Dry-run plans do not list per-source files; removed sources keep their last file.
- **E07 done:** loopback endpoints need no key. The provider-neutral rename
  (`LB_MODEL_*`) is skipped: `OPENROUTER_BASE_URL` already works for any endpoint.
- **E08 partial:** usage recorded per run. Deferred: `report` cost section, spend caps,
  and retry on 429/5xx.

## 8d. Burst 4 status (2026-12-05; suite 391 OK, skipped=1)

- **E10 done:** `export` + `verify` (`.tar.gz`, not zip: one stdlib format shared with
  backup). `--since` is skipped: an evidence subset by date would cut audit chains.
- **E11 done:** `anchor --to/--check`. `report` does not print heads; `export`/`backup` do.
- **E12 partial:** `backup` / `restore` done. `archive --before` deferred: phase1 and the
  workers read retained deltas and history for reconciliation, so moving them needs the
  release ledger (S05) designed first.
- **E15 deferred:** no v2 artifact exists yet, so a migration has nothing to transform.
  Backup/restore, its prerequisite, is now in place.

## 8e. Dec 23 status (2026-12-23)

Update, December 29: the spec that blocks E16, E08, and E09 below is archived at
`~/Projects/_archive/looping-box-spec`. Nobody is amending it, so what these three
wait on is the owner's choice, not a spec change.

- **E06 done:** `--json` on `status`, `doctor`, `report`, and `run` (final summary: the
  status fields plus `exit_code`, on exit 0 or 2), following `review list --json`. Text
  output and exit codes are unchanged. `review show` already prints JSON.
- **E16 not started, blocked on the spec:** OPS-02 says doctor performs no "automatic
  repair, state reset, or file writes", and A27 requires it to classify "without writes".
  An opt-in `--fix` needs the owner to scope that clause to plain `doctor` first.
- **E17 done, adjusted:** `completion zsh|bash` prints one static script (zsh loads it
  through `bashcompinit`). Review IDs come from the read-only `review list` at TAB time,
  so decided items are not offered. `--ws` names are skipped: E14 does not exist.
- **C16 done:** the approval message prints the custom-ingestion follow-up only for an
  item staged with a custom SOP or input directory, or a workspace with a registered
  alternate delta directory. Both are read from existing evidence after the decision;
  unreadable evidence keeps the full text.
- **E08 remainder not started, blocked on the spec:** MOD-04 says "No retry/backoff,
  model fallback, streaming, cost accounting", WRK-09 caps a note at "at most one
  request", and section 19 excludes "model retries/fallback/cost features". The
  December 5 amendment allows usage "reported for the latest completed batch" only.
  A retry and a period cost section each need an owner amendment first.
- **E09 not started, blocked on the spec:** section 19 excludes "new formats", CFG-01
  fixes the default extensions, and ING-03 defines the decoded text the gate, excerpt,
  and approval recheck (REV-04) share. Adding `.eml`, `.html`, or `.csv` to a
  workspace's `allowed_extensions` already ingests them as raw text; encoded mail
  bodies and tag-split HTML words are not decoded for the gate.
- **Defect pass done (five fixed, tests in `tests/test_cli.py::NextStepTests`):**
  1. A failed `run` / `supervisor --once` printed only `status: failed`; it now prints
     `error:` and `Next:` on stderr (CLI-03, README `run --json` paragraph).
  2. `status` after the last decision said to decide reviews with `pending reviews: 0`;
     it now points at `looping-box run --root ROOT` (OPS-01).
  3. `doctor` remedies (and the `restore` notes built from them) omitted `--root`, so a
     pasted remedy inspected the current directory; they now name the workspace (CLI-01).
  4. A `review_state_unavailable` error pointed at `supervisor --once`, which fails the
     same way; it now points at ingestion (REV-02).
  5. `status` on a root without the ingestion SOP pointed at `run`, which exits 1
     there; it now points at `looping-box init ROOT` (CFG-01).
- **Second defect pass done (four fixed, tests in `tests/test_cli.py`, `NextStepTests`
  and `CompletionTests`):**
  1. `_next_action` matched its trigger words against the whole error text, absolute
     path included, so a workspace named `model-notes` with a corrupt world state was
     told to fix the model. It now matches the message with paths removed (OPS-01).
     A code-only match is not possible without a stored change: `last_error` keeps a
     failed worker's message, not its code, and a model failure has no code prefix.
  2. Completion offered no review IDs for a quoted or backslash-escaped `--root`. The
     script now takes off one layer of quotes, or unescapes backslash-space, without
     evaluating the word. Tested under bash 3.2, current bash, and zsh's `sh` emulation
     (how `bashcompinit` runs the function); a live zsh TAB was not driven.
  3. `export`, `backup`, `verify`, `restore`, and `anchor` printed `error: <text>` with
     no operation code, and an unreadable bundle printed gzip or JSON text that named
     no file. They now print `error: <command>_error: ...` and name the bundle (CLI-03).
  4. `gate explain` and `gate eval` had the same gap; they now print
     `error: gate_error: ...` (CLI-03).
- **Third defect pass done (four fixed, plus completion; tests in `tests/test_cli.py`,
  `NextStepTests` and `CompletionTests`):**
  1. `backup --out` and `export --out` into a missing, read-only, or non-directory
     parent named the hidden `.looping-box-XXXX.tmp` file. They now name the `--out`
     value as typed and the resolved directory (CLI-03).
  2. `anchor --check` on a file that is not UTF-8 printed the decode error without the
     file name; it now names the file. `anchor --to` never decodes the file, `gate`
     decodes with replacement, and `phase1 --sop` already names its file (CLI-03).
  3. A failed `restore` left the empty parent directories it had created. It now removes
     the ones it made, deepest first, only while each is still empty.
  4. `worker --dry-run` printed planned files as `artifact:` lines; it now prints
     `planned:`. Nothing in the spec, README, tests, or demo scripts pinned the label
     (WRK-02 names `planned_actions` in the worker output, which is unchanged).
  5. Completion now reads mixed quoting, any backslash escape, and a leading `$HOME/` in
     the `--root` word, by parameter expansion only. A path that really contains a quote
     mark or backslash in an unquoted or mixed word, a word that starts and ends with a
     quote mark and has more inside, and other variables are still offered nothing.
     Tested under bash 3.2, current bash, and zsh's `sh` emulation; a live TAB was not driven.
- **Defect pass, reproduced and left open:**
  - `status` still prints `status: clear` (exit 0) for a root that is not a workspace.
    OPS-01 defines missing world state as never-run, so a different status or exit code
    is an owner decision.
  - `workspace_uninitialized` says `run looping-box init` without the directory, which
    initializes the current directory when `--root` was used. The text is raised in
    `_validated_source_sop` (GitNexus upstream risk CRITICAL through `_validated_sop`), so it
    was not edited.
  - A quarantine note hides the failure that stopped the pass. When one pass has a
    malformed delta beside a valid one and the context build then fails
    (`source_reingest_required`, or `model_error` with a context model configured),
    the worker lists the quarantine note first and the supervisor saves the first
    message. `status` then shows the `moved to ...bad` text with `Next: preserve and
    inspect/restore the named evidence`, not `ingest the changed source with
    looping-box phase1` (WRK-05) or `fix model configuration`. A second
    `supervisor --once` shows the real error. The choice is made in
    `_recovery_from_outputs` and `_blocked` (GitNexus upstream risk HIGH), so neither
    was edited; `test_quarantine_error_provenance_survives_subsequent_model_failure`
    pins the worker's order, so reordering there is not the fix either.
  - Smaller, not fixed: an unsupported-schema delta that also lacks fields reports the
    missing field, so its `Next:` is the generic one; `restore` into an existing parent
    that is not writable names the hidden staging directory
    (`.../.looping-box-restore-XXXX`), not the target.

## 9. Decisions only the owner can make

1. **Target user.** (A) Ryan's personal drafting desk; (B) consultants and client-facing teams who
   need evidence handoff; (C) agent operators who want a preflight gate before agents read files;
   (D) the October review's "loop experimentation workbench". The proposals above favor **A and B**;
   C mostly needs E03, E04, and E06. D is a different product.
2. **Custom-queue deprecation (S01)** changes a spec promise.
3. **Gate default change (C01/E03)** changes what is held out of the box and needs a CHANGELOG
   upgrade note.
4. **Python floor** (3.9 vs 3.10), license, publication, tagging 0.2.0.
5. **GitNexus instructions** (C15): keep, rewrite as optional, or drop.

---

## 10. Connections to the Jarvis-Brain instincts note

- **#28 "Know what your tools actually check"**: the project already applies this well. The gate is
  called a tripwire and the verifier is advisory. E03's `gate eval` turns that honesty into
  measured precision and recall.
- **Trap 2, toolchain as a buffer**: the 0.2.0 cycle hardened same-second, cross-queue delta
  ordering while the draft is still a 500-character excerpt. Burst order (harmony → gate → drafts)
  deliberately points effort at the receiving end.
- **Trap 1 and Trap 4, building for a release that has not been decided; docs that cost more than
  they save**: the brand kit, SWOT, launch copy, and sales demos for an unlicensed private candidate
  (D01, D02).
- **Trap 5, designing for the tool instead of the audience**: the default routes and gate were
  shaped around agent and infrastructure vocabulary, not around the documents professionals
  actually drop in (C01).
