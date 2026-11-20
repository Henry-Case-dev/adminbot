# M4B B1 - review-level approved_postrelease_wait (2.58.224)

**Review-level wait approval, nonblocking future evidence. NOT VERIFIED.** This addendum covers only
`MAC-S6-307`, `MAC-S6-FEED-03`, `MAC-S15-03`; it does not change their `READY_FOR_LIVE` status and
does not waive engineering acceptance.

- Base: `40fe603f0aac853af99656bac1934ec5f3d160f9` / 2.58.223.
- Candidate: `275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa` / 2.58.224 (product `5f8026b2`).
- Review r2: `plans/features/mod-acl-ux-01/evidence/m4b/b1/review-r2.md`, sha256 `9c5005663e58b4e140c5323144ed4ca681ed358c8beb092e367c567e79dd7e34`, verdict `APPROVED_FOR_RELEASE_PREPARATION`.
- Release delta review: `.../release-2.58.224/delta-review-r1.md`, sha256 `aa8f7b9ce492facae5bbb4eeee4a791faa47255301b5149b3dd50e6f0f3fc1b6`, verdict `APPROVED_FOR_DEPLOY` for exact `275a1b7c`.

## 1. Why this is a channel, not a defect

PM binding 2026-11-21: 2.58.224 is deployed at `275a1b7c`; 4 B1 rows are VERIFIED on served bytes
(`MAC-AC-16`, `MAC-S6-FEED-01`, `MAC-S6-FEED-02`, `MAC-S15-15`). The three rows below require a real
authenticated TMA session. Browser Use on the public page at 1440x900 and 390x844 observed
`initData` length 0, `/api/config` 401 and `/api/oversight/summary` 401, with the honest no-Telegram
gate; `initData` was not fabricated. Served-byte e2e on byte-identical candidate files is 138 checks /
0 failures across 6 viewports; deploy identity is `verified_deployed`. Therefore live S6-307/FEED-03/
S15-03 were not observed, but this is an access-channel limitation, not a product defect.

## 2. Machine-readable approval (JSON)

```json
{
  "schema": "mod-acl-b1-postrelease-wait/1",
  "feature": "MOD-ACL-UX-01",
  "increment": "M4B B1",
  "base": "40fe603f0aac853af99656bac1934ec5f3d160f9",
  "candidate": "275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa",
  "version": "2.58.224",
  "review": {
    "artifact": "plans/features/mod-acl-ux-01/evidence/m4b/b1/review-r2.md",
    "sha256": "9c5005663e58b4e140c5323144ed4ca681ed358c8beb092e367c567e79dd7e34",
    "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
    "reviewer_role": "Reviewer",
    "product_commit": "5f8026b2fb9a1509c09df834b2154d8c3c71d393"
  },
  "release_review": {
    "artifact": "plans/features/mod-acl-ux-01/evidence/m4b/b1/release-2.58.224/delta-review-r1.md",
    "sha256": "aa8f7b9ce492facae5bbb4eeee4a791faa47255301b5149b3dd50e6f0f3fc1b6",
    "verdict": "APPROVED_FOR_DEPLOY",
    "candidate": "275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa"
  },
  "approval_level": "review-level approved_postrelease_wait; nonblocking future evidence; NOT VERIFIED",
  "live_channel": {
    "state": "unauthenticated_public_page",
    "observed": "real Chrome 1440x900 and 390x844 on https://admin-bot.duckdns.org/web/#/: Telegram.WebApp present, initData length 0, GET /api/config 401, GET /api/oversight/summary 401, honest no-Telegram gate; initData not fabricated",
    "product_proof": "served bytes = checkout 275a1b7c; B1 e2e 138 checks / 0 failures on 6 viewports; deploy identity verified_deployed; product core on deployed bytes proven",
    "conclusion": "absence of a legitimate TMA session is a channel limitation, not a B1 defect; live S6-307/FEED-03/S15-03 were not observed"
  },
  "approved_postrelease_wait": {
    "MAC-S6-307": {
      "nonblocking": true,
      "reason": "Acceptance строки требует реального production-состояния/аутентифицированной TMA-сессии, которой нет: Browser Use на публичной странице получает /api/config 401 при initData length 0, initData не фабрикуется. Deployed-byte доказательство (served-байты 2.58.224 байт-в-байт = checkout 275a1b7c) снято и сохранено; натуральное событие не имитировалось.",
      "trigger": "Легитимная TMA-сессия открывает «Статус» на 2.58.224: пять лент с реальными данными «Мониторинга интеллекта».",
      "next_check": "Read-only: 5 секций в порядке facts/beliefs/paradigms/traits/dossier; person-строки с датой created_at и provenance; пустой чат — честная строка без чужих имён; при переключении scope старые строки не появляются; 5 viewport без горизонтального скролла.",
      "owner": "agents",
      "contract_ref": "Мониторинг интеллекта содержит пять живых потоков: факты, убеждения, парадигмы, эволюция характера и досье; досье перенесено сюда без второго API."
    },
    "MAC-S6-FEED-03": {
      "nonblocking": true,
      "reason": "Acceptance строки требует реального production-состояния/аутентифицированной TMA-сессии, которой нет: Browser Use на публичной странице получает /api/config 401 при initData length 0, initData не фабрикуется. Deployed-byte доказательство (served-байты 2.58.224 байт-в-байт = checkout 275a1b7c) снято и сохранено; натуральное событие не имитировалось.",
      "trigger": "Та же сессия: досье в выбранном чате и в global отвечает реальным dossier_feed под действующим ACL; пустой чат показывает информативную строку.",
      "next_check": "Read-only: 5 секций в порядке facts/beliefs/paradigms/traits/dossier; person-строки с датой created_at и provenance; пустой чат — честная строка без чужих имён; при переключении scope старые строки не появляются; 5 viewport без горизонтального скролла.",
      "owner": "agents",
      "contract_ref": "Досье читается через /api/oversight/dossier_feed с действующими ACL без shadow-проекции; пустая лента по чату показывает информативную строку, а чатовый фильтр действительно работает."
    },
    "MAC-S15-03": {
      "nonblocking": true,
      "reason": "Acceptance строки требует реального production-состояния/аутентифицированной TMA-сессии, которой нет: Browser Use на публичной странице получает /api/config 401 при initData length 0, initData не фабрикуется. Deployed-byte доказательство (served-байты 2.58.224 байт-в-байт = checkout 275a1b7c) снято и сохранено; натуральное событие не имитировалось.",
      "trigger": "Та же сессия: переключение между чатом с досье и чатом без досье (или global) не показывает строки прежнего чата.",
      "next_check": "Read-only: 5 секций в порядке facts/beliefs/paradigms/traits/dossier; person-строки с датой created_at и provenance; пустой чат — честная строка без чужих имён; при переключении scope старые строки не появляются; 5 viewport без горизонтального скролла.",
      "owner": "agents",
      "contract_ref": "Переключение scope не смешивает чаты с досье и без него и не показывает чужую личную историю."
    }
  },
  "map_binding": {
    "target": "existing per-row review evidence entry (type=review, verdict=Approved, reviewer_role=Reviewer, artifact_path=release-2.58.224/delta-review-r1.md) OR a new review entry pointing to this addendum",
    "action": "add approved_postrelease_wait = approved_postrelease_wait[<row>] exactly (deep equality with row.postrelease_wait); keep nonblocking=true",
    "new_entry_if_used": "type=review, verdict=Approved, reviewer_role=Reviewer, candidate_commit=275a1b7c..., artifact_path=plans/features/mod-acl-ux-01/evidence/m4b/b1/release-2.58.224/review-r2-wait-addendum.md, artifact_sha256=<computed after write>, ref/observation non-empty",
    "gate": "C:/Users/main/.config/opencode/tools/requirements_gate.py check --stage review|deploy --slice M4B --candidate 275a1b7c... --deployed-commit 275a1b7c... --repo C:/Code/Python/adminbot",
    "effect": "removes only the 3 missing candidate-bound independent Reviewer approval errors; B2/B3 PENDING and dependency-closure errors remain and are not waived"
  }
}
```

## 3. Per-row wait (status remains READY_FOR_LIVE)

| Row | nonblocking | owner | trigger | next_check |
|---|---|---|---|---|
| MAC-S6-307 | true | agents | Легитимная TMA-сессия открывает «Статус» на 2.58.224: пять лент с реальными данными «Мониторинга интеллекта». | Read-only: 5 секций в порядке facts/beliefs/paradigms/traits/dossier; person-строки с датой created_at и provenance; пустой чат — честная строка без чужих имён; при переключении scope старые строки не появляются; 5 viewport без горизонтального скролла. |
| MAC-S6-FEED-03 | true | agents | Та же сессия: досье в выбранном чате и в global отвечает реальным dossier_feed под действующим ACL; пустой чат показывает информативную строку. | Read-only: 5 секций в порядке facts/beliefs/paradigms/traits/dossier; person-строки с датой created_at и provenance; пустой чат — честная строка без чужих имён; при переключении scope старые строки не появляются; 5 viewport без горизонтального скролла. |
| MAC-S15-03 | true | agents | Та же сессия: переключение между чатом с досье и чатом без досье (или global) не показывает строки прежнего чата. | Read-only: 5 секций в порядке facts/beliefs/paradigms/traits/dossier; person-строки с датой created_at и provenance; пустой чат — честная строка без чужих имён; при переключении scope старые строки не появляются; 5 viewport без горизонтального скролла. |

The JSON `approved_postrelease_wait` objects are extracted verbatim from the current map rows and
are the exact values the gate compares. For map binding: add the object to the existing per-row
review evidence entry (`type=review`, `verdict=Approved`, `reviewer_role=Reviewer`) or to a new
review entry pointing to this file. The file sha256 is computed after writing; the addendum does
not contain a self-referential sha.

## 4. Explicit non-claims

- These 3 rows are **not** VERIFIED; no live TMA observation was made.
- The addendum does **not** change statuses, map, product or tests.
- Natural 503/empty chat and the full S15-04 resilience set remain RFL/B3, not covered here.
- The review/deploy gate remains red on B2/B3 PENDING and dependency closure; only the 3 structural
  `missing candidate-bound independent Reviewer approval` errors are addressed by this approval.
## 5. Structural validation (temp map, not committed)

- A temporary copy of the map with these exact objects added to the 3 existing review evidence entries
  changed the installed gate from `review errors=37` to `errors=34` and from `deploy errors=96` to
  `errors=93`; exactly the 3 `missing candidate-bound independent Reviewer approval` errors disappeared.
- No new errors were introduced by the binding. The gate remains red on B2/B3 `PENDING` rows and
  dependency closure; this addendum does not waive them.
- The temporary map was not committed; the canonical map is unchanged by this review.

