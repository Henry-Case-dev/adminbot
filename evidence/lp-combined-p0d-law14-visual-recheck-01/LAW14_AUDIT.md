# LAW14_AUDIT — LP-COMBINED-P0D-LAW14-VISUAL-RECHECK-01

Кандидат: `905eb294deb0429d3cd2e006e5295bd330484021`
(tree `5b58214a23afcc859b9aff5f50c1f8960d8a4674`).
Проверка read-only; продуктовые/тестовые/версионные/workflow/AGENTS файлы не
изменялись. Машинные результаты: `checks/law14_audit.txt`,
`json/law14_audit.json`, `checks/source_contract.txt`,
`checks/identity_smoke.txt`.

## 1. Активный fallback и код

| Проверка | Результат |
|---|---|
| `CHAT_ERROR_PHRASES` дословно равен исходному 3-фразовому пулу | PASS |
| `CHAT_LLM_DOWN_PHRASES` (4 фразы) отделён и не пересекается с авторским пулом | PASS |
| `_deliver_error_fallback` использует `random.choice(CHAT_ERROR_PHRASES)` | PASS |
| Обе error-ветки (`LLMError`, `Exception`) вызывают `_deliver_error_fallback` (`llm_error`, `unexpected_error`) | PASS |
| В fallback нет `random.choice(CHAT_LLM_DOWN_PHRASES)` | PASS |
| В fallback нет запретов повторов, фильтров, ротации, cooldown, unique/suppress-токенов | PASS |
| `CHAT_LLM_DOWN_PHRASES` используется только в исходной CB OPEN ветке (1 вызов) | PASS |
| `services/smartmodule_phrases.py`, `bot_persona.py`, `mca_expression.py`, `style_policy.py` не изменены vs pre-P0D `960994a0` | PASS (SHA256 совпадают) |
| Промпты: `factory_set 1ade908a92cc`, `seal_integrity {}`, audit `401/96/94/2/0` | PASS (не изменены) |
| `AGENTS.md` содержит Law 14; SHA совпадает с `/workspace/adminbot/AGENTS.md` | PASS |

Свободная речь/персонаж не проверялись на «вежливость», «нейтральность»,
отсутствие мата или позитивный sentiment: по Law 14 это не критерии дефекта.
Проверяемые утверждённые владельцем детерминированные реплики оцениваются
по принадлежности исходному набору и отсутствию самовольных ограничений.

## 2. Активные тесты и критерии приёмки

- `tests/test_p0d_reply_duplication_quality.py`: outage-сценарий ожидает
  `replies[0]["text"] in CHAT_ERROR_PHRASES` и `not in CHAT_LLM_DOWN_PHRASES`;
  recovery-ответ отдельно проверяется как не-аварийный (`not in` обоих
  пулов) — это корректная проверка восстановления, не требование
  нейтрального аварийного ответа.
- `tests/test_direct_chat.py`: `test_error_fallback_preserves_author_pool_and_random_choice`
  проверяет `calls == [CHAT_ERROR_PHRASES]`, точную фразу
  «мои мозги расплавились от твоего бреда» и reply target;
  `test_identical_error_phrase_is_not_suppressed` проверяет две одинаковые
  независимые реплики (нет запрета повтора).
- `tests/test_rlr_no_second_author.py`: проверяет fallback в `CHAT_ERROR_PHRASES`.
- Все 4 использования `in CHAT_LLM_DOWN_PHRASES` в `test_direct_chat.py`
  относятся к существующим CB OPEN/HALF_OPEN тестам
  (`test_cb_open_skips_llm_and_sends_down_phrase`,
  `test_three_transient_failures_open_fourth_skips_llm`,
  `test_half_open_concurrent_handles_single_probe`,
  `test_throttle_charge_spent_when_cb_open`) — не к error fallback.
- Поиск в активных `tests/`, `docs/`, `README.md` по маркерам
  `not in CHAT_ERROR_PHRASES|не агрессивн|exclusively neutral|neutral-only|исключительно нейтральн`
  не нашёл активных требований нейтрального fallback (`law14_audit.txt`).

## 3. Исторические упоминания (не активные критерии)

Сохранены как история и **не переписывались** (переписывание исторических
evidence-доказательств запрещено; correction note — в новом пакете):

- `evidence/p0d-reply-duplication-quality-01/REPORT.md`
- `evidence/p0d-reply-duplication-quality-visual/README.md`,
  `REVIEW.md`, `findings/result.md` (относятся к старому кандидату
  `1e22471b` и старому визуальному критерию «исключительно нейтральный
  fallback»)
- `evidence/p0-release-integration-01/README.md`, `REVIEW.md`
- историческая строка `CHANGELOG.md` для релиза `2.58.351` («нейтральной
  фразой в характере»); активная запись `2.58.352` содержит корректировку
  P0D и авторский пул.
- исторический комментарий `APP_VERSION` в `config/settings.py` в описании
  прошлого релиза 2.58.351 упоминает «neutral in-character model-outage
  fallback»; runtime-текст/версия/активные записи 2.58.352 корректны.

Эти совпадения не являются продуктовым поведением или активным тестом. Новый
пакет и `evidence/p0d-personality-restore-01/` + коммит `18b39bb3`/`905eb294`
перекрывают старый критерий; `README.md`, `RESULTS.md`, `LAW14_AUDIT.md`
данного пакета — актуальная correction note. Материального противоречия Law 14
в активном продукте/тестах не найдено.

## Итог

`VERDICT=PASS` по Law 14 аудиту. `NEEDS_FIXES` не требуется; блокирующих
дефектов не обнаружено. Неблокирующие наблюдения перечислены в `FINDINGS.md`.
