# UR-C-CLOCK — архитектурный preflight для следующего cohesive increment

Дата: 2026-11-29. Роль: Architect. Режим: read-only проверка product/release
base; product code, tests, `plans/progress_scope.json`, `plans/workflow_state.md`,
`media/` и чужие worktrees не менялись.

## Verdict

**ARCHITECT_NOT_NEEDED — новое material architecture decision не требуется.**

Срез должен переиспользовать уже утверждённое решение
`plans/features/unified-reply/evidence/ur-c-clock/arch-2026-11-25.md` (D1–D9) и
контракт `plans/features/unified-reply/arch/unified-reply-contract.md` (§3,
§3.1–§3.3). В release/product tree контракт и реализация уже присутствуют;
нельзя проектировать второй `ChatClock`, новый timezone source или новый
payload-блок. Builder scope ниже — проверка/rebind фактического product base и
только точечное исправление утверждённых residual-поверхностей, если
дискриминирующий тест на exact base это покажет.

## Проверенная база и lineage

- Production identity: **2.58.275**, `9923cc41c1b5dc6508400ead94d4fbdec85640a9`;
  delivery evidence: `plans/reports/release-2.58.275-delivery-9923cc41.md`.
- `9923cc41` имеет product parent
  `7e7f25832270e1bcf2e1d74c623fd2dcb35e9d9a`.
- `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac` — зафиксированная release/base
  identity из delivery record; её production deploy record указывает на
  `9923cc41`, clean tracked tree, schema 50, DDL 0 и rollback dry-run rc=0.
- В exact tree `9923cc41` уже существуют `services/chat_clock.py`,
  `services/tool_router.py`, `services/meme_initiative.py`,
  `services/worker_budget.py`, route/summary clock consumers и
  `tests/test_ur_c_clock.py`, `tests/test_ur26_other_routes_payloads.py`,
  `tests/test_ur26_summary_payloads.py`.
- История содержит approved corrective
  `05bd0d958` (`worker_budget._chat_tz_name` делегирует в
  `chat_clock.resolve_chat_timezone_sync`), а не отдельный второй resolver.

Текущий checkout — planning `master` с чужими/несвязанными dirty-файлами и не
является product base. Builder обязан стартовать от exact release/product ref,
а не восстанавливать clock-код из dirty planning tree.

## Повторно используемое решение и границы

1. **Единственный владелец времени:** `services/chat_clock.py` владеет
   `TimeSnapshot`, canonical async/sync timezone resolution, `LocalInstant`,
   DST gap/fold, `local_date`, `local_wall_to_utc`, рендером единственного
   `<Chat_Time_Context>` и `log_clock_call`.
2. **Адаптеры без собственной семантики:**
   `tool_router._local_epoch`, `meme_initiative.resolve_timezone` и
   `worker_budget._chat_tz_name` сохраняют публичные сигнатуры/форму результата,
   но делегируют в ChatClock. Никаких копий priority chain или calendar math.
3. **Payload ownership:** user-facing search/page/video и summary transport
   получают явно переданный snapshot на boundary и добавляют ровно один блок;
   technical rerank/diagnostic/tool-host paths не получают блок и пишут честный
   `clock_included=false` с причиной. `llm_client` не становится сборщиком
   промпта.
4. **Summary window:** абсолютные UTC-границы берутся из фактических source
   timestamps один раз; ChatClock только отображает каждую границу в зоне чата.
   Дата публикации источника остаётся отдельным полем и не переписывается.
5. `canonical_context.py`, `chat_params.py`, `param_catalog.py`,
   `direct_chat_service.py`, `direct_l1.py`, `direct_execution.py`,
   `factcheck_service.py`, `temporal_factcheck.py` и `web/*` не являются местом
   нового clock redesign на этой базе: уже закрытые маршруты не переоткрывать.
   Изменение любого из них требует stop/report, если только exact regression не
   докажет нарушение утверждённого контракта.

## Builder-ready scope (один writer)

### Разрешённые product surfaces

- Core/adapters: `services/chat_clock.py`, `services/tool_router.py`,
  `services/meme_initiative.py`, `services/worker_budget.py`.
- User-facing clock injection/observability, только если exact-base test
  выявит residual: `services/search_service.py`,
  `services/web_summarizer_service.py`,
  `services/youtube_summarizer_service.py`, `handlers/search.py`,
  `handlers/web.py`, `handlers/youtube.py`,
  `services/summary_l1_clusterizer.py`, `services/summary_l2_writer.py`,
  `services/summary_llm_supervisor.py`, `services/summary_generator.py`.
- Targeted tests/evidence: `tests/test_ur_c_clock.py`,
  `tests/test_ur26_other_routes_payloads.py`,
  `tests/test_ur26_summary_payloads.py`.

`tests/test_p0_hc_coverage.py` — read-only oracle: не изменять. Оригинальный
slice graph перечисляет более узкий declared `write_scope` и отдельно добавляет
`services/worker_budget.py` amendment `URC-CLOCK-R1`; расширение выше уже
зафиксировано approved arch evidence и не является новой архитектурой.

### Состояние и side effects

- Состояние хода — immutable `TimeSnapshot`, созданный на boundary; in-flight
  ход не меняет пояс после изменения настроек, новый ход получает новый snapshot.
- Настройки пояса только читаются через существующие chat/global/legacy layers;
  их миграция, сброс пользовательских override, новая БД-таблица, DDL, флаг,
  UI-поверхность и process timezone запрещены.
- В payload блок добавляется до transport call, идемпотентно и в последнем
  user message. Один logical stage = один snapshot; fallback/retry сохраняет
  блок и source-date/window semantics.

## Failure, cancellation, compatibility и rollback

- Invalid IANA или отсутствующий tzdata: явный `UTC` fallback с
  `timezone_source="utc_fallback"`; не подменять зону молча. Sync production
  resolver fail-open, `strict=True` остаётся диагностическим исключением.
- Ошибка/отмена до transport не пишет новое состояние и не публикует частичный
  результат; повтор использует существующий snapshot/window contract, без
  второго поиска или второго блока. Technical calls не маскируются под
  user-facing clock success.
- Сохранить совместимость сигнатур `_local_epoch`, `resolve_timezone`,
  `_chat_tz_name` и существующих attach/log consumers. Не менять формат хранения
  UTC и независимую source publication date.
- Для нового candidate rollback — **code-only** к текущему deployed
  `9923cc41c1b5dc6508400ead94d4fbdec85640a9` (release delivery record также
  проверяет rollback target `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac`); DDL,
  настройки и пользовательские данные не затрагиваются. Исторический
  pre-clock rollback `6123a1469` из arch decision применим только к возврату
  всего старого clock slice, не должен использоваться как повод для нового
  migration.

## Targeted Builder tests and acceptance

Сначала зафиксировать baseline exact `9923cc41`, затем запустить:

```text
pytest -q tests/test_ur_c_clock.py \
  tests/test_ur26_other_routes_payloads.py \
  tests/test_ur26_summary_payloads.py \
  tests/test_p0_hc_coverage.py
```

Обязательные дискриминирующие проверки:

- `Pacific/Auckland`: local today/yesterday/tomorrow не берутся из UTC-date;
  `Europe/Berlin` gap/fold и `Asia/Kathmandu` +05:45 дают ожидаемый instant;
- `_local_epoch` и `local_wall_to_utc` совпадают, включая gap/fold; per-chat
  legacy одинаково резолвится ChatClock/meme/worker_budget;
- search/page/YouTube (включая local transcript и multimodal) имеют ровно один
  `<Chat_Time_Context phase="answer">` с правильными `chat_id`/IANA/as_of_utc;
  rerank/diagnostic имеют отсутствие блока и честный skip reason;
- dedicated/supervised summary ON/OFF логируют утверждённые поля без текста
  payload; window UTC/local сохраняет DST offsets и не переписывает source date;
- regression: `py_compile` и `git diff --check` без ошибок. Не ослаблять
  baseline-known failures и не менять `tests/test_p0_hc_coverage.py` ради зелёного
  результата.

Stop/report обязателен при появлении второго resolver/блока, изменении
`_local_epoch` semantics, необходимости нового файла вне scope, DDL/config/UI,
выбрасывании clock block ради capacity или попытке писать поверх параллельного
UR-C-SCHED/UR-SRC-DATE owner. `summary_generator.py` остаётся сериализованным с
UR-C-SCHED; source-date ownership не смешивается с clock ownership.

## Artifact identity

Artifact: `plans/features/unified-reply/evidence/ur-c-clock/preflight-2026-11-29.md`

Commit: не создавался (product/planning commits не трогались). SHA256 фиксируется
после записи файла отдельно; verdict: **ARCHITECT_NOT_NEEDED**, reuse approved
UR-C-CLOCK contract, Builder-ready scope выше.
