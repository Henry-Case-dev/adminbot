# Independent review — OWNER-LIMITS-REMOVAL-01, evidence b566de318

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8b346cbdffebyGmZ6hV7Agecr` (2026-12-14). This is the Reviewer's
> verdict, not an Orchestrator approval. Reviewer was read-only with
> read/glob/grep tools; it inspected `/workspace/adminbot/.review-limits`
> detached at `b566de3186b0d81cca6a6cd128aed632f19406ea`.

## Verdict: NEEDS_FIXES — evidence/provenance gap (not an access or product defect)

The rendered admin proof passes inspection: JSON, screenshots, geometry,
save/reload/reopen, secret scan and named deselected tests are real and
consistent with the changed UI. The remaining blocking gap is that the
artifacts do not establish a distinct authorized non-author executor separate
from the Builder: commit `b566de318` is authored by `Builder <builder@local>`,
and no executor identity, session/tool provenance, execution log or signature
exists in the evidence. `README.md`/scripts self-describe "non-authoring", but
that is self-assertion, not independent provenance. Browser Use has no
committed runner script/log; only result JSON/scans and 18 PNGs. Mandatory UI
proof executed by a separate authorized test executor is not independently
established.

### Exact identity

- Evidence/deliverable HEAD: `b566de3186b0d81cca6a6cd128aed632f19406ea`
  (branch `fix/owner-limits-removal-2026-12-14`, local and origin refs match).
- Parent/prior evidence HEAD: `ba853509161d58062ed514de8a74f4d8fd57111d`.
- Product code commit: `1cd61431c689cf4898e33f87d428f72f04c12b70`; declared
  product tree `381b876cc98a8fac168af0784ab2f920273664f0`; base
  `74fcbadcfcdce7e44f12365b5391d519288b764e`.
- Identity/tree binding is consistently declared in `identity.txt`,
  `README.md`, `visual-rendered/README.md`, `stand-meta.json`, and both result
  JSONs (`stand_head ba853509`, `candidate_code_tree 381b876c…`). Exact tree
  hashes were not recomputed in the read-only session; product files re-read
  match the previous pass and branch log shows `b566de318` is the direct
  evidence-child of `ba853509`.

### Independently verified PASS items

- Playwright (`visual-rendered/json/playwright-result.json`): 375 checks,
  `failures: []`, `passed: true`; widths 320×568, 390×844, 1280×800; empty
  copy present and old `15 с`/`512`/`1600` absent from card; description exact,
  wraps, no x/y clip, no ellipsis; page/card/row geometry within viewport;
  sticky save panel → POST `/api/config` 200 → updated three keys → toast →
  oracle values `20/32000/128000`; reload and reopen inputs/card preserve
  values at all widths.
- Browser Use (`visual-rendered/json/browseruse-result.json`): `checks_total
  93`, `failures: []`, all checks true; all three widths; filled/empty text
  and geometry match; screenshots list 18 `bu-*.png` present; UA
  `HeadlessChrome/156.0.0.0` distinct from Playwright Chromium 160; inspected
  representative screenshots show real rendered admin UI with readable copy and
  no clipping/old placeholders. Caveat: `browseruse-result.json` `generated_at`
  is beside `stand-meta.json`, and no committed Browser Use driver/log exists,
  so independent engine/profile is asserted by metadata and distinct PNGs, not
  reproducible from committed scripts alone.
- Secret scan (`secret-scan.txt`): 21 text files scanned; only 5 generic
  matches in raw test logs and `admin_stand.py` HMAC/test-token placeholder; no
  real secrets. Named deselected IDs are present in
  `visual-rendered/README.md` and match `raw/base-preexisting-failures.log`.
- Non-blocking notes confirmed: «Максимум выбранной модели» remains slightly
  broader than unknown-`max_output` → provider default (self-disclosed);
  pre-existing sticky-save GET race outside this copy change is disclosed; code
  substance from prior pass unchanged (caps removed, L1 output/call caps
  removed, history deadline only explicit fuse, indefinite free interval, shop
  repair by signatures; ACL/payment/idempotency/emergency/operator policies
  preserved).

### Blocking gap (evidence provenance, not access)

- Expected: Playwright + Browser Use on affected UI executed by a separate
  authorized non-authoring executor distinct from Builder, with provenance
  bound to the exact candidate.
- Actual: all evidence is in a Builder-authored commit; JSON/README/stand-meta
  /scripts have no executor identity or session/tool provenance. `stand-meta.json`
  has no executor field; `pw_check.py` reads a local `executor_meta.json`; no
  Browser Use command log/script is committed.
- Required closure: attach distinct-executor provenance for this evidence run
  (executor identity/session/command log or executor-authored/signed evidence
  attribute) or have a distinct authorized executor re-run/attest the
  committed stand scripts + Browser Use suite. No product/code change is needed
  if product tree remains `1cd61431` / `381b876c`.

### visual_review

Not recorded/passed yet. After executor-provenance closure, exact candidate
for `visual_review` is `b566de3186b0d81cca6a6cd128aed632f19406ea` (product
`1cd61431`), with scopes:

- `mod_direct.models.direct_l1_planner_card`
- `mod_direct.limits.limits_direct_l1_copy`

Intended `review_ref`: `evidence/limits-removal-74fc-review/REVIEW-R2.md`
with SHA-256 computed after Orchestrator transcription.

### Russian outcome

Визуальные доказательства реальны и проходят проверку: 375 Playwright + 93
Browser Use проверки без ошибок, скриншоты соответствуют пустому и
заполненному состоянию 20/32000/128000, reload/reopen сохранены,
переполнения и старых подписей в карточке нет, описание лимита перенесено
полностью, секрет-скан чистый, отсеянные тесты названы. Но артефакты не
подтверждают, что прогон выполнял отдельный уполномоченный неавторский
исполнитель: коммит `b566de318` сделан Builder, метаданные исполнителя/сессии
/команд отсутствуют, а для Browser Use нет сохранённого скрипта/лога запуска.
Это обязательный пробел происхождения доказательств, а не дефект продукта;
после приложения подтверждения отдельного исполнителя можно выдать APPROVED
и записать visual_review на `b566de318`.
