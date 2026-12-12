# Known issues / current status — r5 provisional assembly

Кандидат **не принят**. Prior IDs сохранены; ниже актуальный статус.

## Calendar combined 0caf — PROVISIONAL (approval нет)
- Frozen combined `0caf6d16…` (tree `701ccaf9…`, parent `1fd`), r7-combined MANIFEST
  `02241daf…` (22 files), author patch `3419468c…`, service `fc94bd6d…`.
- Интегрирована минимальная дельта `1fd→0caf` на `9adc`: `services/shop_service.py`
  (SC01 reverse context before precheckout validation; SC02 live base/factor price
  freshness inside existing claims assertion → canonical refund once/no effect) +
  новый `tests/test_shop_calendar_reverse_consumer.py`.
- Calendar Reviewer 27 + independent moderation executor 68 **активны** на target
  `0caf`; approval нет. Author 24 terminal (competing write нет).

## Financial 45 / TX 38 — approved bounded
- TX `041679` атомарный settlement — approved bounded (38).
- Financial `2fe`/`7e6` — accepted/independent; original final pending по 7e6.

## Frontend a68 — PROVISIONAL; author 62 сейчас чинит
- F1+F2–F5 интегрированы в r4 (`9adc`); 05aa CAS/consent сохранён.
- Author 62 **сейчас** чинит F3 nested params / F5 confirm second await / ownbot
  reply target failure. **Не трогать intake/web и не копировать WIP** — ждать
  следующий frozen frontend input.
- Известные `a68` UI/ownbot failures **не waive**: это не мой author-fix, финальная
  UI-приёмка позже на одном кандидате.

## Frozen 1fd TASK real-LLM executor 51 — active
- Executor 51 гоняет на exact `1fd`; его frozen artifact **не модифицировать**.

## Prior known issues (сохранены)
- Pre-existing baseline: 13 JS-unit failures (`test_webapp_js_unit.py`) подтверждены
  на base `1fd` (15 failed/40 passed) и не являются регрессией r4/r5.
- `test_changing_human_target_to_bot_is_refused_not_restored` — pre-existing fail
  (accepted r2 evidence), не переписывался.
- `config/test_environment.py` `TEST_CHAT_WEB_PEER_ID` — product config; harness/
  tools/docs/.opencode в кандидат не включены.

## Не заявляется
- Natural C3/render/delivery acceptance, full moderation acceptance, DONE,
  self-approval. Финальная full natural `quote→consent→virtual payment→vote→effect→
  75/50 refund once→restart` + PW/BU official desktop/mobile — позже на одном
  координированном кандидате.

## Retention
- Worktree `…/SHOP-ENABLEMENT-01-ac2d5418c9b5-a766f1e1` сохранён (recovery запрещает
  destructive cleanup; нужен Reviewer/executor). Evidence r3/r4/r5 сохранён (tags).
  Удаление — только по явному разрешению. Своих процессов — 0.
