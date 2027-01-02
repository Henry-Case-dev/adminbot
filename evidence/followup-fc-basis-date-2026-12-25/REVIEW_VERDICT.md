# Independent Reviewer & executor verdict — FOLLOWUP-FC-BASIS-DATE-2026-12-25

**Verdict: APPROVED / READY_TO_SHIP**

- Candidate: branch `followup-fc-basis-date-2026-12-25`, HEAD
  `a3f7f33ac1d84cc2e18b9627c24d24a83e1bf602` (base production 2.58.392
  `829a835a0a7fd5f3b16ed19cf49481c3ad782548`; origin branch matches; worktree clean).
- Scope: factcheck backend (prompt/model basis contract + publication date provenance).
  Visual scope not applicable: UI components/markup/copy unchanged.
- Independent Reviewer verdict: APPROVED / READY_TO_SHIP (static review of diff,
  tests and code paths; session `ses_d2a46c558ffe3uPhGh441RVu5T`).
- Independent non-authoring executor (`executor log: checks/independent-executor.txt`):
  - identity/clean OK; diff base..HEAD exactly 9 declared files (4 services + 5 tests);
  - changed/targeted tests: 97 passed exit 0; broader 13-file factcheck set: 309 passed exit 0;
  - `TestVoiceCanonRevision`: 6 passed; `test_asap_fc_voice01_verbalizer.py` has 6
    pre-existing composition failures unrelated to candidate (fixture/unchanged
    turn_snapshot mismatch), separated honestly;
  - probes: structured basis contract present in active prompt/payload and
    temporal rules; old string basis instruction absent; `structured_basis_claim_ids`
    rejects strings/placeholders/foreign IDs; URL-only date -> `(None, None)` and
    `published_at None / source "" / date_status unknown`; real meta/JSON-LD/time
    and provider dates retain truthful provenance; seal/fingerprint consistent.

## Fixed owner-review defects (validation.md)

1. Active analyst prompt/payload and `TEMPORAL_ANALYST_SYSTEM` now require structured
   `uncertainty.basis={"kind": calculation|logic|principle|contradiction|formal, "claim_ids":[...]}`;
   old string basis instruction removed; free text/placeholder stays non-authoritative;
   `structured_basis_claim_ids` unchanged; prompt factory label/seal/fingerprint updated.
2. `parse_publication_date` no longer derives dates from URL paths; `fetch_primary_evidence`
   and `enrich_evidence_dates` remove URL fallback and false `page`/`provider` attribution;
   dates only from opened material content or actual provider-supplied date; unknown
   otherwise; legacy URL tests aligned honestly; `url_path` removed from Writer source labels.

## Limitations

- No real paid LLM/Vision/Telegram calls; live model behavior under the new contract
  remains a separate live verification.
- Pre-existing unrelated baseline failures (composition fixture, pointer/evol audit)
  are outside delta scope and were not masked.
- Production integration/deployment is a separate step; read-only Reviewer did not run
  pytest itself — executable checks were independently reproduced by the non-authoring
  executor above.
