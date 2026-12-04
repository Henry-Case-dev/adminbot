# Независимое ревью IMG-ERROR-CLASS-01 — 2026-12-05

- **Кандидат:** `3b2d7974893fd620dc89994e6a5f44aae8219d3b`
  (`feat(image): classify provider failures by real outcome`).
- **База:** `9c4caa67e4624da74f76ff4beec73e6c13bf3000` (2.58.308).
- **Ветка ревью:** `review-img-error-class-01` (от кандидата; в этой ветке —
  только этот отчёт).
- **Вердикт:** **APPROVED** (только non-blocking замечания).

## 1. Маппинг классов — по фактическому исходу вызова

Классификация действительно идёт от HTTP-кода/типа ошибки провайдера, а не от
слов пользователя. Провайдерская граница уже отдавала честный reason и до
кандидата: `services/image_generation.py:922-932` — `_reason_from_status`:
`401->unauthorized`, `402->payment_required`, `403->forbidden`,
`429->rate_limited`, `502->bad_gateway`, `503->unavailable`, иначе `http_<n>`.
Кандидат исправил именно потерянное звено «reason -> класс шаблона»:

`services/capability_registry.py:1285-1303` (`_FAILURE_CODE_BY_REASON`):

| фактический reason | класс | было |
|---|---|---|
| `payment_required` | `payment_required` | `not_configured` |
| `unauthorized`, `forbidden` | `authorization` | `not_configured` |
| `rate_limited` | `rate_limited` | `temporarily_unavailable` |
| `provider_unconfigured`, `key_absent`, `model_absent` | `not_configured` | без изменений |
| `timeout`, `network`, `unreachable`, `bad_gateway`, `unavailable`, `provider_unavailable` | `temporarily_unavailable` | без изменений |

`services/capability_registry.py:1333-1348` (`failure_code_for_reason`) так же
разводит сырые `http_*`: `401/403 -> authorization`, `402 -> payment_required`,
`429 -> rate_limited`, `>=500 -> temporarily_unavailable`, `>=400 ->
unsupported`.

Смысл `not_configured` не потерян: он остаётся только реальному отсутствию
ключа/модели (`provider_unconfigured`/`key_absent`/`model_absent`, строки
1294-1296) и статусу `not_configured` через `failure_code_for_status`
(строки 1316-1319). Смешения классов не найдено.

## 2. Тексты и реальная подключённость блоков реестра

Тексты — `services/chat_prompts.py:2002-2019`: короткие, без суммы баланса,
значений ключей, URL и прочих технических деталей. В частности,
`IMAGE_FAILURE_PAYMENT_REQUIRED_TEXT` говорит «провайдер отвечает, но на его
счёте нет денег на генерацию» и не называет сумму; `authorization` говорит
«ключ доступа … не принят» без значения ключа; `rate_limited` — про частоту
запросов. Все три добавлены в `IMAGE_FAILURE_TEMPLATES`
(`services/chat_prompts.py:2044-2057`).

Блоки реестра — `services/prompt_registry.py:579-581` (печати) и
`services/prompt_registry.py:1407-1444` (`message.image_failure.payment_required`,
`.authorization`, `.rate_limited`, `pg_key=content.image_failure.*`,
`migration=managed_message`). Это не «просто добавленные» блоки: рендер отказа
идёт через `failure_text`/`failure_message_for_reason`
(`services/capability_registry.py:1389-1410`), а `_template_text`
(`:1356-1386`) читает effective-значение через `prompt_registry.block()` и
`effective_prompt()` по `pg_key`. Оба пользовательских пути используют этот
рендер: pre-gate `services/image_generation.py:3062-3073` и tool-путь
`services/tool_router.py:8414-8443`. Тест `test_new_classes_have_distinct_honest_texts`
(`tests/test_img_error_class_01.py:166-183`) проверяет, что каждый класс даёт
свой блок `message.image_failure.<code>` и различимый текст;
`test_maybe_handle_keyword_uses_class_text` (`:188-216`) проверяет, что
пользовательский блок содержит текст именно этого класса.

## 3. Fail-closed на реальной оркестрации

`produce_artifact` при неудачной генерации освобождает резерв ровно один раз:
`services/image_generation.py:2763-2773` вызывает `_commit_or_release(...,
generation_failed=True, error_code=result.reason ...)`; для персонального
резерва это `image_credits.release_credit` (`:2290-2313`). При успехе резерв
остаётся открытым до `deliver_artifact`; при `result.ok=False`
`deliver_artifact` сразу возвращает результат (`:2802-2804`), поэтому
«заказ» не становится доставленным.

Тест `test_402_fail_closed_releases_reservation_no_charge`
(`tests/test_img_error_class_01.py:226-287`) вызывает **реальный**
`produce_artifact` с реальными `image_credits`, реальной SQLite и реальным
`generate`; мокается только граница провайдера `_http_request` (402
`insufficient_balance`). Проверяются: `production.deliverable is False`,
`result.reason == "payment_required"`, строка платного резерва
`status=released`/`error_code=payment_required`, лоты `(consumed,reserved,revoked)
== (0,0,0)`, `paid_available == 2`, `shop_ledger` = 0 строк. Это соответствует
прод-факту из `image-provider-balance-01.md` §5. Дополнительно мокаются
`image_freq_state`, `image_reserve_mode`, `free_daily_limit` — это
детерминированные конфигурационные швы, уже используемые в
`tests/test_shop_image_credits.py`; сама резервная/ledger-логика не подменена.

## 4. Печати, пин и счётчики

Проверено исполнением на кандидате:

- `prompt_registry.factory_set_fingerprint()` -> **`ee1e0cea368b`** (совпадает с
  `FACTORY_SET_SHA256_12`, `services/prompt_registry.py:3260`).
- `prompt_registry.seal_integrity()` -> `{}` (нарушений нет).
- Печати трёх новых блоков совпадают с `sha12` их заводских текстов:
  `f3ca0640a55f`, `955e0bdcc68c`, `527f0ef27e01`
  (`services/prompt_registry.py:579-581`).
- Счётчики: **121** блок, **120** с заводским текстом/печатью, **108** меток,
  **43** блока с `pg_key`, **78** без `pg_key`; совпадает с
  `docs/prompt-versioning-contract.md:65-70` и с
  `tests/test_prompt_field_audit.py:303-316`.
- Тестовые пины не ослаблены: счётчики обновлены на фактическое состояние,
  `NON_CATALOG_SURFACES` дополнен тремя новыми `content.image_failure.*`
  (`tests/test_prompt_versioning_enforcement.py:65-70`) — это тот же механизм,
  что и для прежних managed-message.

## 5. Скорректированные тесты

- `tests/test_soul1_capability_fallbacks.py:45-60` — ожидания
  `unauthorized/forbidden -> authorization`, `payment_required -> payment_required`,
  `rate_limited -> rate_limited`, добавлены `http_402/401/403/429/500`;
  `not_configured`-кейсы не удалены. Это прямое следствие нового контракта, а
  не подгонка: старые ожидания закрепляли именно дефект «провайдер отвечает, но
  показан как не подключённый».
- `tests/test_image_generation_round1023.py:616-627` — ожидаемый блок для
  `unauthorized` изменён с `message.image_failure.not_configured` на
  `message.image_failure.authorization`; проверки «нет ложной фразы» сохранены.
- `tests/test_prompt_field_audit.py` и `tests/test_prompt_versioning_enforcement.py`
  обновлены только по фактическим счётчикам/поверхностям. Удалённых тестов нет.

## 6. Фактические прогоны

### 6.1 RED на базе

Отдельный worktree `IMG-ERROR-CLASS-01-BASE` на `9c4caa67e`; в него скопирован
только новый `tests/test_img_error_class_01.py`:

```
14 failed, 26 passed in 6.61s
```

Падения — ровно проверки нового контракта: `payment_required/http_402 ->
payment_required`, `unauthorized/forbidden/401/403 -> authorization`,
`rate_limited/429 -> rate_limited`, тексты новых классов и
`maybe_handle_keyword` для этих классов. Это воспроизводит заявленный RED
(14/26).

### 6.2 GREEN на кандидате

```
tests/test_img_error_class_01.py -> 40 passed
```

### 6.3 Заявленные 555

Команда Builder восстановлена по его сессии (точный набор файлов + один
`test_prompt_field_audit.py::test_registry_snapshot_counts_are_stable`).
Из-за рестартов сервера прогон выполнен эквивалентными частями на том же
интерпретаторе:

| часть | passed |
|---|---:|
| img_error + soul1_capability_fallbacks + image_generation_round1023 + evol018 + snapshot + prompt_versioning + shop_image_credits | 230 |
| cfg02a + cfg02b | 64 |
| cfg02c + soul1_capability_registry | 49 |
| soul1_capability_intent + soul1_factory_defaults | 36 |
| hotfix5 + image_daily_limit | 34 |
| shop_image_effect + action_runtime_contract::image_generation_without_key | 44 |
| prompt_baseline + evol017 | 36 |
| prompt_readback | 62 |
| **итого** | **555 passed, 0 failed** |

### 6.4 «Pre-existing» падения

- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface` —
  падает и на базе, и на кандидате; причина `direct.base.synthesizer`
  (`prompts.direct_chat_synthesizer_system_prompt`, `ui=catalog`), к
  image-классам отношения не имеет.
- `test_soul1_registry_completeness::test_registry_consumer_pointers_point_at_real_lines`
  — падает и на базе, и на кандидате; сдвиг указателя
  `lore_worker.py:709` (`LORE_INIT_SYSTEM_PROMPT`), к диффу не относится.
- `test_asap5_integration_w3.py::TestNostalgiaProvenance` — **8 failed** и на
  базе, и на кандидате; те же тесты, не связаны с image-классами.
- `test_unified_image_request_round1026.py::TestBoundsA3` — в этом окружении
  **7 passed на базе и 7 passed на кандидате** (весь файл: 31 passed на обоих).
  Заявленный Builder `OSError [WinError 6]` не воспроизвёлся; это не новый
  дефект и не регрессия, просто окруженческий флейк, не входящий в 555.

Новых падений, кроме ожидаемых RED-проверок на базе, не обнаружено.

## 7. Честно объявленные границы

- Живой Telegram E2E с реальным 402 не запускался: 402 — внешний баланс
  провайдера, а не код; проверка сделана на контракте + реальной оркестрации с
  симуляцией только границы провайдера (`AGENTS.md` §5.1). Платный вызов не
  требовался.
- Реальный API/совместимость/экономика провайдера не проверялись.
- Planning-time статус для 402/401 остаётся `ready` (ключ/модель есть), поэтому
  повторная попытка снова дойдёт до провайдера и снова корректно упадёт
  fail-closed — это ожидаемое поведение, а не «исправление баланса».
- Диагностический код `mca_events` для 402 не расширен: `_image_reason_code`
  (`services/image_generation.py:2270-2275`) по-прежнему отдаёт
  `provider_unavailable` для неизвестных причин. Пользовательский текст
  исправлен, диагностика — отдельный вопрос.

## 8. Non-blocking замечания

- **OBS-1.** Диагностика `mca_events` для 402 всё ещё `provider_unavailable`
  (см. §7). Рекомендуется отдельным backlog-пунктом расширить
  `_IMAGE_REASON_TO_CODE`/`REASON_CODES`, но это не влияет на пользовательский
  отказ и не входит в требование задачи.
- **OBS-2.** Fail-closed тест мокает не только `_http_request`, но и
  `image_freq_state`/`image_reserve_mode`/`free_daily_limit`. Это
  конфигурационные швы, а не логика резерва; реальные `produce_artifact`,
  `image_credits`, SQLite и `generate` участвуют. Если требовать буквально
  «только граница провайдера», можно добавить вариант с реальным reserve-mode,
  но текущее покрытие существенно и не маскирует дефект.
- **OBS-3.** После 429 capability-статус может стать `temporarily_unavailable`
  через `_TRANSIENT_CODES` (`services/capability_registry.py:292-311`), тогда
  как непосредственный текст отказа — `rate_limited`. Это разные оси
  (здоровье capability vs текст конкретного отказа); смешения пользовательского
  сообщения нет.
- **OBS-4.** Заявленное четвёртое pre-existing падение (`TestBoundsA3`,
  `OSError WinError 6`) в этом окружении не воспроизвелось: тесты проходят и на
  базе, и на кандидате. Это не создаёт риска; отмечено для честности.

## 9. Итог

Материальных блокеров нет. Классификация соответствует фактическому исходу
внешнего вызова, честные тексты подключены через существующий реестр,
fail-closed и отсутствие списания подтверждены на реальной оркестрации,
печати/пины/счётчики сходятся, скорректированные тесты обоснованы новым
контрактом. **APPROVED.**
