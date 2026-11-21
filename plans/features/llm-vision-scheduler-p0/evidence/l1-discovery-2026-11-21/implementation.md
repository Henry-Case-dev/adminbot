# LVS-L1-07 / LVS-L1-08 / LVS-L1-10 — discovery и частичные карточки

- Queue: `llm-vision-scheduler-p0` #1, lane `lvs-l1-discovery`.
- Deployed base: `1cc019ad55bd26f465353ba97588cfc28ead859b` (2.58.226,
  `release/p0-hc-2.58.226`), production был на этом SHA.
- Candidate: `77d863eb89c15f8dda27edd1568bf7e7a273896d`, branch
  `fix/lvs-l1-discovery`.
- Diff кандидата (`git diff --name-only 1cc019ad5..77d863eb8`):
  `services/model_capacity.py`, `tests/test_lvs_l1_discovery_partial.py`.
  Конфиг/хендлеры/web/`APP_VERSION` не менялись.
- Деплой не выполнялся; prod, БД, SSH, LLM, флаги не затрагивались.

## Вердикт по строкам

| Строка | Вердикт | Доказательство |
|---|---|---|
| LVS-L1-07 | **фикс + RED/GREEN** | Partial-карточка NanoGPT без `context_length` раньше полностью отбрасывалась: терялись `max_output_tokens` и capability-флаги. Теперь возвращает реальные поля карточки; окно остаётся exact registry или planning-оценкой. RED: `max_output is None` на base; GREEN: 4096/capabilities на кандидате. |
| LVS-L1-08 | **уже выполнено (probe)** | На base unknown ID = 1M `estimated_unknown`/`estimated`, `window_estimated=true`, `window_verified=false`; proven 200k становится `proven_limit`/`verified`/effective 200k; публичный контекст OpenRouter 200k сильнее planning-1M. Код не менялся. |
| LVS-L1-10 | **уже выполнено (probe)** | Модель без machine-readable карточки проходит discovery через существующий `resolve_model_capability`: source/confidence видны, route `usable=true`, `model` не подменяется, capability-флаги остаются tri-state (`None` = не подтверждено, не «нет»). Код не менялся. |

## Фактические пробы (детерминированные, без сети)

`probe.py` подменяет только `services.model_capacity._http_get_json`
детерминированными фикстурами; реальных HTTP/LLM/БД вызовов нет.
Полные payload'ы: `probe_base.json` (base), `probe.json` (candidate).

### До фикса / после фикса

| Кейс | base | candidate |
|---|---|---|
| unknown, карточки нет | ctx=1M, source=`estimated_unknown`, conf=`estimated`, verified=false, out=None | без изменений (ожидаемо) |
| карточка: только `context_length=131072` | source=`provider_catalog`, verified=true, out=None | без изменений (ожидаемо) |
| карточка: только `max_output_tokens=4096` + `capabilities.reasoning` | source=`estimated_unknown`, **out=None**, reasoning=None | source=`estimated_unknown` (окно — оценка), **out=4096**, `max_output_source=provider_catalog`, reasoning=true |
| карточка: capabilities + `max_output_tokens=2048`, окна нет | out=None, capability потеряны | out=2048, `max_output_source=provider_catalog`, reasoning/tools=true |
| карточка без machine-readable полей | source=`estimated_unknown`, conf=`estimated` | без изменений: discovery-miss, не «модель отключена» |
| `context_length=null` + `max_output_tokens=4096` | out=None | out=4096, окно 1M estimated |
| OpenRouter public `context_length=200000` + `top_provider.max_completion_tokens=8192` | ctx=200000, source=`provider_catalog`, out=8192 | без изменений |

### L1 route / бюджет

- unknown без карточки: `context_source=estimated_unknown`,
  `window_confidence=estimated`, `window_estimated=true`,
  `max_output_tokens=4608` (2048 план + 2048 reasoning reserve + 512 margin),
  `timeout=180 s`, `deadline=360 s`, `usable=true`, модель не подменена —
  это не 512/15 s.
- partial output-only: `max_output_tokens=4096`, `output_source` оканчивается
  `+max_output`, output-поле `max_completion_tokens` из карточки.
- proven 200k: `context_window=200000`, `context_source=proven_limit`,
  `window_estimated=false`; до proven тот же ID был 1M
  `estimated_unknown/window_estimated=true`.
- L1 context budget для unknown: `source=model_window_estimate`,
  `capacity_source=estimated_unknown`, `window_estimated=true` — 1M не выдаётся
  за `model_window`.

## Что изменено

`services/model_capacity.py`:

1. `_adapter_nanogpt_entry` больше не требует `context_length`: частичная
   карточка с output/capabilities возвращается как `(None, output, item)`;
   полная карточка с окном по-прежнему приоритетнее, если документированные URL
   отдают разные item'ы. Карточка без единого machine-readable поля остаётся
   честным miss (L1-10 behavior не меняется).
2. `_resolve_uncached` для NanoGPT: при отсутствии окна в карточке effective =
   exact registry (source `registry`, confidence `verified`) либо
   `_unknown_window()` (source `estimated_unknown`, confidence `estimated`).
   1M никогда не становится verified. Precedence
   `proven_limit → override → runtime → catalog → registry → estimated_unknown`
   не изменён.
3. Аддитивное поле `max_output_source` в `CapacityResult`/`ModelCapability` и
   в `as_window_meta`/`as_event_fields`: видно, что `max_output_tokens` пришёл
   из `provider_catalog`, даже когда окно осталось оценкой. Публичные дефолты
   не менялись; поле `None` у старых путей.
4. Полные catalog-ветки (NanoGPT/OpenRouter) также заполняют
   `max_output_source=provider_catalog`, когда output есть.

Ключевые точки кандидата: `services/model_capacity.py:683,718,1018,1037,1064`
(поле/метаданные), `:1157-1206` (partial adapter), `:1930-1968` (resolver).

## RED / GREEN

- RED на base `1cc019ad5`: `tests/test_lvs_l1_discovery_partial.py` —
  `2 failed, 5 passed`; оба падения по существу:
  `assert None == 4096` и `assert None == 2048` (output потерян).
  Лог: `tests_red.txt`.
- GREEN на candidate: `7 passed`.
- Обязательный набор (10 файлов, включая новый): `339 passed in 59.31s`
  (base без нового файла: `332 passed`). Лог: `tests_candidate.txt`.

## Смежные проверки

- `tests_candidate.txt`: `test_p0_l1_model_switch`, `test_capacity_resolver_asap31`,
  `test_capacity_nanogpt_asap32`, `test_capacity_stage_d_smart`,
  `test_asap42_step2c_image_capacity`, `test_summary_capacity_asap41`,
  `test_llm_client`, `test_asap7_direct_l1`, `test_direct_l1_l1d_contract`.
- Потребители capacity: `310 passed, 5 failed` в
  `test_direct_fallback_recompose_asap32.py`; те же 5 падений воспроизведены
  на чистом base-файле (`tests_preexisting_base.txt`, `5 failed, 3 passed`).
  Причина — тестовый двойник `_fallback_with_retries` не принимает `sent=`;
  к изменению capacity отношения не имеет. Не регрессия, в scope не чинилось.

## Конфигурация и ограничения

- Effective flags на пробе: `MODEL_CAPACITY_RESOLVER_ENABLED=true`,
  `SUMMARY_CAPACITY_LIVE_PRECEDENCE_ENABLED=true`,
  `chat_context_window_override=None`; `APP_VERSION=2.58.226` не менялся.
- Схема/DDL/миграции/флаги/hot-config/промпты не менялись; live-строки
  `LVS-L1-32`, `LVS-OUT-01..05`, `LVS-EXEC-09` не трогались (им нужен
  провайдер/live close-out).
- Не проверено: реальный ответ каталога провайдера вне документированной
  формы фикстуры; production effective-state до деплоя. Это не заявка на
  VERIFIED — кандидат на независимое ревью.
- `py_compile` изменённых модулей: OK.

## Evidence

- `probe.py` — воспроизводимая проба (без сети).
- `probe_base.json` — base `1cc019ad5`.
- `probe.json` — candidate `77d863eb8` (включая `max_output_source`).
- `tests_red.txt`, `tests_candidate.txt`, `tests_preexisting_base.txt`,
  `tests_consumers.txt` — сырые логи прогонов.

Очистка: временные каталоги/копии не создавались; worktree
`WorkspaceData/worktrees/.../llm-vision-scheduler-p0-...` зарегистрирован,
кандидат закоммичен, prod не затрагивался.
