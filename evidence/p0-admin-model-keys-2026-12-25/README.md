# P0-ADMIN-MODEL-KEYS-2026-12-25 (P0-1) — evidence

- Ветка: `p0-admin-model-keys-2026-12-25`
- Продуктовый/тестовый commit: `915f5d29a378f540cf2ba4b6ac5f4102e52dc05c`
- Родитель: `9b5755e05` (merge производственного релиза 2.58.391 / boot `018e960c1` в ветку моделей `87ffba54e`)
- База ветки: `69676d2b2` (production 2.58.390)
- Предыдущий кандидат ревью r3: `87ffba54e`; предыдущий evidence tip: `bf46aeb73`
- Production не затрагивался, SSH/deploy не выполнялись; P0-2 / P0-3 вне области задачи.
- Эквивалентная проверка реальных провайдеров симулирована локальными fake-серверами; все ключи синтетические.

## Что вошло в кандидат

- Единое маскированное поле API-ключа внутри input (`••••••••last4`), глаз только для нового ввода; убраны отдельная плашка, «Заменить», «Удалить» и дубли; отзыв ключа — отдельное подтверждаемое действие вне поля.
- Атомарное согласованное сохранение провайдера/URL/модели/ключа/роли/области через `/api/config`; серверная защита от передачи сохранённого ключа другому хосту; классификация ошибок провайдера, человеческие сообщения, безопасные техдетали без секретов.
- «Проверить» проверяет видимый черновик без изменения рабочего конфига; без изменений — сохранённую конфигурацию; `/api/llm/models` строит список по видимому черновику.
- Статусы и инвалидация по отпечатку конфигурации/черновика: «Есть изменения», «Данные устарели», «Доступна», «Работает резерв»; согласованное отображение в заголовках, карточках и строках подключений.
- Адаптивная вёрстка desktop/mobile/Mini App (320px+, одна колонка, touch-цели ~44px, без горизонтального скролла).
- Интеграция 2.58.391: `web/static/boot-watchdog.js`, `web/api/access.py`, `services/chat_links.py`, `config/settings.py` соответствуют `018e960c1`; merge сохранил boot-логику в `web/app.js`/`web/index.html` и модельные правки в `web/api/routes.py`/`web/app.js`/`web/index.html`.

### Раунд 4 — закрытие R3-блокеров и сопутствующих путей

- **R3-1 (embeddings fallback probe/runtime parity).** В `services/provider_routing.py` вынесен общий резолвер `embedding_fallback_targets`: fallback1 = собственные `models.embedding_fallback1_*` или legacy `models.embedding_fallback_*`; fallback2 = собственные `models.embedding_fallback2_*` или effective fallback1. `llm_probe` для сохранённой проверки (draft и non-draft) использует именно сохранённую effective-цель, а ключ берёт только если хост сохранённого endpoint совпадает с целевым; черновик различает пропущенное поле и явное пустое через `model_fields_set` (`draft_fields`). `LLMClient._embed_fallback_profiles`, `status_service` и `embedding_control_plane.resolve_embedding_profiles` используют тот же резолвер; `embed` читает актуальные primary model/base и снимок fallback-профилей до первого await. Регрессии: saved-only fb1, saved fb2 inheritance, non-draft/draft, new/legacy host без ключа, runtime-профили LLMClient, явный отзыв ключа не реактивируется env-значением (`resolve_key_slot`).
- **R3-2 (наследование второго резерва при смене адреса первого).** `legacy_host_change_conflicts` сравнивает effective-цели fallback1/fallback2 до/после атомарного batch: изменение legacy-адреса или адреса fallback1, меняющее хост fallback2 с сохранённым `keys.embedding_fallback_api_key_2`, блокируется `422` с явным сообщением «Запасная модель 2 унаследует другой сервер…»; новый ключ или отзыв в том же batch разрешает сохранение; fallback2 со своим endpoint не затронут; очистка единственного адреса не даёт ложного конфликта. Тесты на guard и реальный `/api/config`.
- **R3-3 (`modelTask` stale check).** `modelTaskFingerprint`/`modelTaskRequest` инвалидируют `modelTaskCheck` при любом изменении фактически проверяемого черновика, включая возврат к сохранённым значениям (own primary→connection→назад, legacy m1→m2→m1); поздний ответ прежней проверки игнорируется токеном запроса; маска/новый секрет не оставляют сырой ключ в отпечатке. Покрыто Node-контрактами.
- **R3-4 (человеческая сетевая ошибка BYOK).** `saveOwnKey`/`deleteOwnKey` используют общий `humanActionErrorText` → «Не удалось связаться с админкой…» вместо сырого `network`, черновик сохраняется.
- **Сопутствующее.** История `chat_keys` пишет в аудит только маску `***` вместо прежнего raw `old_value`; `/api/llm/models` уважает `payload.draft`; сообщение о наследуемом конфликте подсказывает ввести новый ключ или отозвать сохранённый; Тестовые контракты обновлены без ослабления проверок.

Ранее закрытые D1–D9 и исправления раунда 2 сохранены (см. `logs/` и секции ниже/историю); ключевые проверки перепрогнаны на итоговом SHA.

### Фактические проверки на `915f5d29a378f540cf2ba4b6ac5f4102e52dc05c`

| Проверка | Результат | Артефакт |
|---|---|---|
| Pytest целевой набор (12 файлов: runtime/status/connections/tasks/routing-ui/p0-ui/p0c-recovery/llm-probe-routing/circuit-breaker/provider-compat/embed-slots/llm-client) | **344 passed**, 2 warnings | `logs/pytest.txt` |
| Pytest дополнительно (TestLlmProbeService, chat keys mask/raw, p0 runtime) | **50 passed**, 2 warnings | `logs/extra-targeted-pytest.txt` |
| Pytest boot-resilience (merge 2.58.391) | **12 passed**, 1 warning | `logs/boot-pytest.txt` |
| Node-контракты (8 файлов, вкл. p0 model keys и boot resilience) | `P0-UI-OK`, `R05-UX-SCREENS-OK`, `IMAGE-KEY-OK`, `F9-SECRET-OK`, `EVOL-W12-INTERNALS-OK`, `P0V-UI-OK`, `P0-ADMIN-BOOT-RESILIENCE-OK`, `EVOL-GLASS-SEAM-OK` | `logs/node.txt` |
| Backend/API harness против реального FastAPI + fake provider | **59 checks, 0 failures** | `backend-checks.json`, `logs/backend-checks.txt` |
| Backend extra harness (D1/D8/D9/ACL/no-secret) | **67 checks, 0 failures** | `backend-extra.json`, `logs/backend-extra.txt` |
| Browser/Playwright harness (desktop 1440/1280, mobile 390/320; mask/errors/host-change/reserve/no-secret) | **77 checks, 0 failures**, 13 observations | `ui-browser-checks.json`, `logs/browser-checks.txt` |
| Независимый targeted R3 backend script на текущем коде | **72 checks, 0 failures** | `logs/targeted-r3-backend.txt` |
| Независимый targeted R3 UI Node script на текущем коде | **31 checks, 0 failures** | `logs/targeted-r3-ui-node.txt` |
| `python -m py_compile` изменённых Python, `node --check web/app.js`, `git diff --check` | успешно | — |

Свежие скриншоты текущего кандидата: `screenshots/final-desktop-1440-initial.png`, `screenshots/final-desktop-1440-error-auth.png`, `screenshots/final-mobile-320-initial.png`; остальные PNG — предыдущие визуальные артефакты r3 (визуальная компоновка не менялась).

### Ограничения

- Production deploy / SSH не выполнялись; независимое ревью и продуктовая приёмка — за Reviewer/Orchestrator; этот каталог фиксирует инженерные проверки Builder.
- Реальные платные/внешние провайдеры не вызывались: проверки используют локальную симуляцию и fake OpenAI-совместимые серверы на loopback с синтетическими ключами.
- P0-2 и P0-3 вне области задачи.
- Несвязанные pre-existing baseline-падения (`test_round106` счётчики/срезы `handlers/youtube.py` и `web/app.js`, `test_chat_keys::test_parallel_generate_usage_attributed_per_chat`, `test_webapp_f9_round1025`, `test_global_config_optimistic_round1025`, `test_p0_delta_routing`) не входили в целевой набор и не исправлялись; `test_round106::TestLlmProbeService` проходит.
- `modelTaskDraftChanged`/`testModelTask` browser-состояния покрыты Node-контрактами и targeted UI Node script; отдельный новый браузерный сценарий для них не добавлялся.
- Старый файл `ui-real-backend.json` сохранён как описание предыдущего локального стенда; актуальные проверки на итоговом SHA перечислены в таблице выше.
