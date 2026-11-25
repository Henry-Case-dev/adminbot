# P0 addendum 2026-11-26 — Direct trigger / L1 autonomy / forward provenance / media binding: mapping

Owner input: `plans/owner_inputs/2026-11-26-p0-direct-trigger-l1-media.md` (sha256 `528eac7f41c79373676df80f4b4dc32ddf7d4fb9d3ccf3debe9b2f731a2275b2`, 5 sections, acceptance table in §5 line 214).
Registered as `OI-2026-11-26-P0-DIRECT-TRIGGER-L1-MEDIA` in `plans/progress_scope.json`, now `reconciled: true`.
Part of the P0 corrective package of 2026-11-25; no new task, epic, queue entry, gate or research programme.

## Sections → maps → rows

| § | Obligation | Map | Row |
|---|---|---|---|
| §2 | Keyword fires only on the participant's own text/caption; forwarded, quoted, advertising, third-party and nested material never fires it; the configurable keyword family, persona name, mentions and commands keep their current scope | `unified-reply/requirements-map-p0-trigger-2026-11-26.json` (slice `P0-TRIGGER`) | `P0T-OWN-01` |
| §2 | Forward is detected by Telegram metadata, not by whether the source author name could be extracted; a hidden source never becomes own text | same | `P0T-OWN-02` |
| §2 | Keyword inside a native quote does not fire; the same word in the participant's own text outside the quote does; reply to a forwarded track/photo is still a valid address, and no blanket ban on quotes/replies is introduced | same | `P0T-QUOTE-01` |
| §2 | One command/provenance decision is computed once and carried along the existing contour; the service does not reclassify the same text with its own `\bбот\w*` regex, and overlapping routes do not re-derive the command | same | `P0T-PROV-01` |
| §2 | Forwarded text, quotes, captions and media stay in context and memory; the restriction is on command activation only; no ad-phrase blacklist, no excluded users/bots, no special music rules | same | `P0T-KEEP-01` |
| §3, §2 | No mechanism makes a text reply mandatory because the keyword matched: `force_reply_required`, `TRIGGER_FORCE_KEYWORD`, `FORCE_LINE`, pre-set `ACTION_REPLY`, narrowed action set, post-L1 `l1_plan.action = "reply"` override, and fallback branches that restore the obligation. Removed/simplified, not excepted, not renamed | same | `P0T-FORCE-01` |
| §3 | After a real address, L1 `silent` yields the existing 🗿 acknowledgement (`DIRECT_SILENT_ACK`) with no text; without a real address 🗿 is not placed automatically | same | `P0T-SILENT-01` |
| §3 | Another permitted L1 action (`react`, chosen emoji) executes as chosen without forced text; `silent`/`react` are not demoted to reply without a cause tied to this defect | same | `P0T-REACT-01` |
| §3 | Empty, broken or provider-failed L1 is not treated as deliberate silence: existing recovery runs, turn state stays honest, no imitation of a successful decision | same | `P0T-RECOV-01` |
| §3 | A concrete user task is still executed after a genuine address; the meaning/action decision stays with the semantic model, not a regex; functional commands keep their contracts | same | `P0T-TASK-01` |
| §4 | `reply_to_message_id` follows the meaning of the answer, not the triggering event, the last window message or the last processed media; initiative, forwarded-material handling and natural comments are preserved | same | `P0T-REPLY-01` |
| §4 | Transcript/description/metadata ownership is bound to the originating chat/message across sequential and async processing: no image description attached to audio, no track cover replacing a separate photo, no neighbouring/last image used as an implicit substitute; no TTL/cooldown/frequency fix | `smart-module-semantic-routing/requirements-map-p0-trigger-2026-11-26.json` (slice `P0-MEDIA-BIND`) | `P0T-MEDIA-01` |

All 12 rows: `status: PENDING`, `live_required: false`, `live_when: preprod`, concrete contract acceptance, no quality claim.
`requirements_gate.py check --stage plan` on both maps: `inventory=38 manual=11 errors=0` and `inventory=38 manual=1 errors=0`.

Why two new compact maps instead of editing the 2026-11-25 P0 maps: a coverage map has exactly one inventoried `source_path` and every row's `source_line`/`source_text_sha256` is validated against it. This addendum is its own owner snapshot, so it gets its own compact amendment map per epic — the same pattern the 2026-11-25 delta used. The 2026-11-25 maps, their rows and verdicts are untouched.

## Reused rows (no reopening, no verdict change)

- `P0R-MEDIA-01` / `P0R-MEDIA-02` — no unjustified media tool call, requested operation not substituted. Covers the tool/operation half of the incident for `smart-module-semantic-routing-p0`.
- `P0I-GOAL-01` / `P0I-GOAL-02` — the final goal survives L1 → tools → Writer → delivery on media turns.
- `P0E-RECOV-01`, `P0I-FIN-01` — existing recovery and honest turn state; `P0T-RECOV-01` only fixes the "empty L1 = deliberate silence" misreading, it does not add a second recovery.
- `BGS-ANC-11` — "no TTL/cooldown/frequency-limit as the fix, existing anti-flood stays". Carries the only clause of the input that belongs to `behavior-gates-simplification-01`; force-reply removal and silent/react demotion were deliberately not duplicated into BGS because contract and code live on the direct contour.
- `UR-01.1`, `UR-01.6`, `UR-02.7`, `UR-06.5`, `UR-ACC-A3`, `UR-23.2` — neighbouring direct/initiative delivery and context contract.
- Narrow supersession recorded in the map (`supersessions_2026_11_26`, statuses unchanged): the "mandatory reply on a direct address" clause of `UR-02.4` and the "force/direct semantics" clause of `UR-05.1` are replaced by `P0T-FORCE-01`, as the owner explicitly made the keyword a start command, not an obligation to publish text.

## What the two running Builder lanes satisfy

- **Lane 1 — trigger/force fix** (`ses_ded186f3cffehgIXVIBT37AqK6`, branch `fix/p0-trigger-force` from `f2cb38c84`): candidate evidence for `P0T-OWN-01`, `P0T-OWN-02`, `P0T-QUOTE-01`, `P0T-PROV-01`, `P0T-KEEP-01`, `P0T-FORCE-01`, `P0T-SILENT-01`, `P0T-REACT-01`, `P0T-TASK-01`, `P0T-REPLY-01` — every deterministic contract of §2–§3 plus the reply-target half of §4. `P0T-RECOV-01` is satisfied only if the lane leaves the existing recovery path intact and proves it with an empty/failed L1 case; otherwise it stays open for the recovery owner.
- **Lane 2 — media-binding diagnosis** (`ses_ded1818b2ffe4uqGoqqYA3sFWK`, read-only, detached at `f2cb38c84`): diagnosis input for `P0T-MEDIA-01`. A diagnosis alone cannot close the row: the row needs the ownership contract proven after the fix, and the addendum explicitly forbids presenting a presumed cause as confirmed.

## Validation (2026-11-26, canonical checkout, branch `master`)

- `requirements_gate.py check --stage plan` → new unified map `inventory=38 manual=11 scoped=0 errors=0`; new routing map `inventory=38 manual=1 scoped=0 errors=0`; both 2026-11-25 P0 maps unchanged and still `errors=0`.
- `workflow_progress.py --scope-file plans/progress_scope.json --require-queue --json` → rc 0, `measurable=true`, `stale_sources=[]`, owner inputs `108 registered / 108 reconciled / pending []`, `execution_queue.complete=true`, `issues=[]`, requirements `5128/7536`, slices `366/627`. One pre-existing `status_drift_candidates` entry (`add-exp-2026-10-19`), unrelated to this input.

Deliberately unmapped: §1 code pointers (already-confirmed causes, not requirements), the §5 boundaries (BOUNDED ACCEPTANCE frame), the final-report items (line 250) and the "no mass LLM generation" checks — they are execution/report frames, not acceptance rows. No AI-quality, naturalness or initiative metric was created anywhere.
