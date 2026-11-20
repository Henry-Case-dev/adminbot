# B2 review r1 - addendum: approved postrelease wait for MAC-S6-346

- Reviewer: independent Reviewer (B2 review-r1 owner).
- Candidate/deploy: `release/mod-acl-m4b2-2.58.225` @ `1b7d43333b5be8fcbceff2fc82ff8436e5947e9d` (2.58.225, deployed).
- Product: `db92c73ce122ee09a461696ba4d0a8c69b07cbb6`; base: `275a1b7cd320f67e0ac089d8d5c4b14ca31dbcfa` / 2.58.224.
- B2 review-r1: `plans/features/mod-acl-ux-01/evidence/m4b/b2/review-r1.md`, sha256 `e8b957b8c625ab179cdd356e7fdd6b3911a292e90b2707d13a22508b5f6ca8ff`.
- Facts: deployed-byte B2 e2e 92/0; B1 e2e 138/0; image-only state verified only by a deterministic stub. No natural image-only event was observed; live TMA is unavailable (401 / no initData). No event was fabricated.
- Status: `MAC-S6-346` remains `READY_FOR_LIVE`; this addendum is not VERIFIED and does not claim production acceptance. It approves a nonblocking postrelease wait only.

## approved_postrelease_wait

```json
{
  "nonblocking": true,
  "reason": "Acceptance требует натурального image-only последнего вызова; такое событие не наблюдалось, а image-only проверен только детерминированным stub на served-байтах. Легитимной TMA-сессии нет (/api/config 401, initData length 0, initData не фабриковался).",
  "trigger": "Реальный вызов изображения становится последним LLM-вызовом в production, и «Статус» открывается в легитимной TMA-сессии.",
  "next_check": "Read-only: вызов изображения назван отдельно, «изображений 0/0» не выдаётся за LLM-вызов, per-chat стоимость не смешивается с global; строка компактна, без переполнения.",
  "owner": "agents",
  "contract_ref": "Вызов изображения назван отдельно; «изображений 0/0» не выдаётся за последний LLM-вызов, per-chat данные не смешиваются с global costs."
}
```

No VERIFIED; no owner QA. The check re-enters on the real trigger, in a legitimate TMA session.