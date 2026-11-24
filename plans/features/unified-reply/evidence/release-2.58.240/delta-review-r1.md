# 2.58.240 UR-C-CLOCK — delta-ревью релизного кандидата (r1)

Роль: **Reviewer** (независимое delta-ревью). Продукт/тесты/леджер не изменялись —
создан только этот файл. SSH/deploy/LLM-вызовы не выполнялись.
Ревью выполнено в отдельном detached worktree на фактическом content tip; рабочее
дерево после всех мутаций чистое.

## JSON-вердикт

```json
{
  "decision": "APPROVED_FOR_DEPLOY",
  "candidate_content_tip": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
  "branch_tip": "6782710c37be3cf4ff64c7c39b7adf86f3e718f7",
  "approved_content": "a200b8c9a361487a2601fc6f9e4c2b09cd6c901e",
  "base_rollback": "6123a1469bbfe1019d0a1ecdb65c383988444655",
  "branch": "release/unified-reply-ur-c-clock-2.58.240",
  "lineage": {
    "chain": "6123a1469 -> 3a1ec2192 -> 94466c16b -> 0eba142e2 -> 05bd0d958 -> 46e059e6c -> a200b8c9a -> f7e20e15d -> 6782710c3",
    "merges_in_range": 0,
    "base_is_ancestor": true,
    "approved_is_ancestor": true,
    "content_tip_is_ancestor_of_branch_tip": true,
    "local_equals_remote": true,
    "unpushed_commits": 0
  },
  "slice_review_artifact": {
    "path": "plans/features/unified-reply/evidence/ur-c-clock/review-2026-11-25.md",
    "blob": "17e00bb0ab8d536046142a58b08eeb4bc7b44997",
    "r2_sha256": "b5f997a60ccd73c8f6f70f0230e4d01254deeb7e78694bc03996e6662834fa3f",
    "r2_decision": "APPROVED_FOR_RELEASE_PREPARATION",
    "r1_blob": "55ac8d9539e990872b62a7552f885df4f2e547e3",
    "r1_sha256": "82a86322c32c235c9d4fad8dec51e56f9fd4ad501f70c8dff44ca7ee7f437ee6",
    "r1_is_exact_byte_prefix_of_r2": true,
    "blob_identical_at": ["a200b8c9a", "f7e20e15d", "6782710c3"]
  },
  "product_equality": {
    "services_handlers_config_globals_only_slice_plus_pins": true,
    "web_diff_empty": true,
    "migrations_diff_empty": true,
    "core_db_api_diff_empty": true,
    "p0_hc_coverage_blob": "34d3d36fe71f3518b647274b1d85bc9b10ba905a",
    "p0_hc_unchanged_base_tip_branchtip": true,
    "branch_tip_adds_only_docs": true
  },
  "bump": {
    "files": 32, "insertions": 35, "deletions": 35,
    "non_version_lines": 0,
    "mode_changes": 0,
    "bom_crlf_churn": 0,
    "stale_239_pins_remaining": 0,
    "manifest_dry_run": {
      "version": "2.58.240",
      "deployed_sha": "f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9",
      "dirty_tracked": false,
      "previous_sha": null,
      "previous_version": null,
      "note": "previous_* выводятся из .deploy/release.json (gitignored, отсутствует в чистом checkout); резолвер намеренно не угадывает"
    }
  },
  "tests": {
    "focused_slice": "135 passed",
    "embed_worker_budget": "128 passed",
    "version_pin_4_nodeids_tip": "4 failed",
    "version_pin_4_nodeids_base": "4 failed",
    "version_pin_failures_pre_existing": true,
    "root_cause": "git diff --name-only pre-round1026-a1 отдаёт 9760 файлов уже на базе (9763 на tip)"
  },
  "counterexamples": {
    "independent_probe": "6/6 PASS (конфигурации не из отчёта)",
    "M1_delegation_revert": "KILLED",
    "M2_sealed_block_clip": "KILLED",
    "M3_search_route_no_block": "KILLED",
    "all_restored_byte_identical": true,
    "tree_clean_after": true
  },
  "n2_chat_id_byok_budget": "POST_DEPLOY_WATCH_NOT_BLOCKER",
  "blocking_findings": [],
  "non_blocking_findings": ["URC240-DR1", "URC240-DR2", "URC-CLOCK-N2", "URC240-DR4"],
  "deploy_condition": "Деплоить ровно f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9; при деплое с branch tip 6782710c3 подтвердить, что git diff f7e20e15d..HEAD трогает только plans/. Перед деплоем зафиксировать хостовый .deploy/release.json; после — identity/schema 48/disk/health и effective config по N2."
}
```

## 1. Что ревьюировано

| Поле | Значение |
|---|---|
| Branch | `release/unified-reply-ur-c-clock-2.58.240` |
| Content tip (деплой) | `f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9` |
| Branch tip (только docs) | `6782710c37be3cf4ff64c7c39b7adf86f3e718f7` |
| Approved content | `a200b8c9a361487a2601fc6f9e4c2b09cd6c901e` |
| Base/rollback (2.58.239) | `6123a1469bbfe1019d0a1ecdb65c383988444655` |

Все четыре SHA существуют и разрешаются в commit. Локальная и remote-ветка
совпадают (`git ls-remote` = `6782710c3`), незапушенных коммитов 0.

## 2. Проверки

### 2.1. Lineage — PASS

Цепочка линейная, `git log --reverse --format="%P"` даёт ровно одного родителя у
каждого коммита; `git rev-list --merges 6123a1469..6782710c3` = **0**.
Ancestry: base→approved, approved→tip, base→tip, content→branch tip — все true.

Reviewer-артефакт: r1 (`55ac8d95`, sha256 `82a86322…`) является **точным байтовым
префиксом** r2 (`17e00bb0`, sha256 `b5f997a6…`) — r1 сохранён байт-в-байт, как и
заявлено в r2 §«r2 targeted re-review». Blob r2 идентичен на `a200b8c9a`,
`f7e20e15d`, `6782710c3` (не переписан после одобрения).

### 2.2. Product equality — PASS

`git diff 6123a1469..f7e20e15d --name-status` (git сравнивает blob'ы, не имена):

- `services/`: ровно 11 файлов среза (`chat_clock`, `meme_initiative`,
  `search_service`, `summary_generator`, `summary_l1_clusterizer`,
  `summary_l2_writer`, `summary_llm_supervisor`, `tool_router`,
  `web_summarizer_service`, `worker_budget`, `youtube_summarizer_service`);
- `handlers/`: только `youtube.py`;
- `config/`: только `settings.py` (version);
- `web/`, `migrations/`, `core/`, `db/`, `api/`: **пусто**;
- тесты: `test_ur_c_clock.py`, `test_ur26_other_routes_payloads.py` (новый),
  `test_p0im_s6_fresh.py` (oracle, см. §2.4), + 24 version-pin файла;
- `tools/ui_mod_acl_m4b2|m4b3_status_e2e.py`, `plans/docs/param-registry-…meta.md`.
- `f7e20e15d..6782710c3` — только 2 evidence-документа (`assembly.md`,
  `deploy-checklist-2.58.240.md`).

`tests/test_p0_hc_coverage.py` — blob `34d3d36fe71f3518b647274b1d85bc9b10ba905a`
идентичен на базе, content tip и branch tip.

### 2.3. Bump — PASS (с оговоркой к тексту assembly)

- 32 файла, **35/35** строк; каждая изменённая строка — чистая подстановка
  `2.58.239 → 2.58.240` (settings — с сохранённым историческим суффиксом
  `Prior 2.58.239 - …`).
- `git diff --summary` — только 3 `create mode`, изменений режима нет;
  `numstat config/settings.py` = `1 1`, т.е. перезаписи файла/BOM нет.
- CRLF сохранён: обе версии строки `APP_VERSION` заканчиваются на `\r`.
- `git grep 2\.58\.239 f7e20e15d` — 2 вхождения, оба исторические
  (`settings.py` в тексте «Prior», `impl-2026-11-25.md`); живых пинов не осталось.
- `tools/release_manifest.py --dry-run` на `f7e20e15d`: `version = 2.58.240`,
  `deployed_sha = f7e20e15d…`, `dirty_tracked = false` — совпадает с заданием.
- **Оговорка:** `previous_sha`/`previous_version` = `null`, а не `6123a1469`.
  Это **по замыслу**: `previous_release()` читает `.deploy/release.json`
  (gitignored, в чистом checkout отсутствует) и «битый/отсутствующий манифест не
  подменяет догадкой». Утверждение handoff «previous 6123a1469» из чистого
  checkout невоспроизводимо — см. `URC240-DR2`.

### 2.4. Тесты — PASS

Интерпретатор `C:\Code\Python\adminbot\.venv\Scripts\python.exe` (3.12.0,
pytest 9.1.1), cwd = worktree; `services.chat_clock.__file__` указывает внутрь
worktree (импорт не подменяется основным репо).

| Набор | Мой результат | Заявлено |
|---|---|---|
| `test_ur_c_clock` + `test_ur26_other_routes_payloads` + `test_p0_hc_coverage` | **135 passed** | 135 passed |
| `test_image_daily_limit_round1026` + `cfg02a` + `cfg02b` + `cfg02c` + `mod_acl_ux_m2_runtime_edges` + `test_feature_gates` | **128 passed** | 128 passed |

4 version-pin падения — **действительно pre-existing**:
на content tip `4 failed`, на базе `6123a1469` (чистое дерево, ни одного
bump-байта) те же 4 node-id дают `4 failed`. Причина подтверждена численно:
`git diff --name-only pre-round1026-a1` = **9760** файлов уже на базе (9763 на
tip). Это дрейф репозитория от тега, к срезу отношения не имеет.

Oracle `test_p0im_s6_fresh.py` (`0eba142e2`) прочитан построчно: изменение
**усиливает** проверку (named zone из `settings.SUMMARY_TIMEZONE`,
`source == "global_legacy"`, `!= utc_fallback`, offset пересчитан по зоне и
`!= 0`) и не является ослаблением/тавтологией.

### 2.5. Независимые контрпримеры — PASS

**Probe (6 конфигураций, значения не из отчёта r2), `ALL_PASS`:**

| Конфигурация | ChatClock | `worker_budget` |
|---|---|---|
| legacy-only `America/Sao_Paulo`, global canonical `Asia/Seoul` | `America/Sao_Paulo`/`chat_legacy` | `America/Sao_Paulo` |
| нет overrides, global canonical `Europe/Lisbon` | `Europe/Lisbon`/`global` | `Europe/Lisbon` |
| canonical `Pacific/Chatham` + legacy `Europe/Berlin` | `Pacific/Chatham`/`chat` | `Pacific/Chatham` |
| GOODMORNING только (`Africa/Cairo`), global пусты | `Africa/Cairo`/`legacy_goodmorning` | `Africa/Cairo` |
| **legacy невалиден `Not/AZone`**, global `Asia/Tokyo` | `Asia/Tokyo`/`global` | `Asia/Tokyo` |
| ничего не задано | factory `Asia/Yekaterinburg` | `Asia/Yekaterinburg` |

Мутации (каждая откатана байт-в-байт, sha256 сверен):

| ID | Мутация | Цель | Результат |
|---|---|---|---|
| M1 | `worker_budget._chat_tz_name` возвращён к локальному резолву (без per-chat legacy) | `TestWorkerBudgetSingleResolver` | **KILLED**: `assert 'Europe/Berlin' == 'Asia/Almaty'` |
| M2 | sealed-блок часов обрезается вместо «целиком/выкинуть» | `TestFallbackAdapterClock::test_tight_budget_drops_block_whole_with_capacity` | **KILLED**: `open_count=1` при `close=0` |
| M3 | search-маршрут не прикрепляет блок | `TestUserFacingRoutes::test_search_digest_has_single_answer_block` | **KILLED**: `count == 0` вместо 1 |

Восстановление: `worker_budget.py` → `9c4d7996…da6a`, `direct_execution.py` →
`7e12b98c…0c08`, `search_service.py` → `1f02956f…6c80` (равны исходным).
После всех мутаций `git status --porcelain` и `git diff` пусты.

### 2.6. Deploy-time risk и checklist

`URC-CLOCK-N2` — **post-deploy watch, не блокер** (обоснование в §3).
Deploy checklist честен по identity/schema/disk/rollback:

- identity: `.deploy/release.json` с `deployed_sha/version/previous_sha/
  previous_version/dirty_tracked` — поля существуют в `release_manifest.py`;
- schema: `PRAGMA user_version = 48`, PG DDL 0 — соответствует «миграций нет»
  (`migrations/` пуст, DDL в diff отсутствует);
- disk: `disk audit` + `disk cleanup --apply` keep=2 — совпадает с правилом проекта;
- rollback: checkout `6123a1469` + `--effect rollback`; флаги CLI
  (`--effect`, `--deployer`, `--dry-run`) реально существуют, команды исполняемы;
- owner-QA как гейт явно запрещён (§6) — соответствует правилу «owner не QA».

## 3. Findings

| ID | Severity | Disposition | О чём |
|---|---|---|---|
| `URC240-DR1` | low | BACKLOG_ONLY | `assembly.md` §4 утверждает «`git diff --check` — exit 0». Фактически exit **2**: CR в `config/settings.py:3607`. Дефекта продукта нет — CRLF был и у базовой строки (обе заканчиваются `\r`), нового whitespace не добавлено; неверна формулировка доказательства |
| `URC240-DR2` | low | BACKLOG_ONLY / условие деплоя | Handoff называет `previous 6123a1469`, но dry-run даёт `null`: `previous_release()` читает `.deploy/release.json` (gitignored, в чистом checkout отсутствует) и не угадывает. Нужно зафиксировать хостовый манифест до деплоя, иначе postdeploy-критерий identity невыполним |
| `URC-CLOCK-N2` | medium | POST_DEPLOY_WATCH | `chat_id` в `llm.generate` включает per-chat BYOK/budget резолв (`_resolve_api_key_and_source`) и учёт usage (`_record_global_usage`, только при `source=="global"`). В дефолте (`allow_global=True`, `budgets_enabled` OFF, лимитов нет) поведение прежнее; при включённых бюджетах/лимитах возможен `NoApiKeyForChat` и расход бюджета на search/web/YouTube/сводке |
| `URC240-DR4` | low | BACKLOG_ONLY | Кумулятивный артефакт r2 сохраняет в первом JSON-блоке `"decision": "NEEDS_FIXES"` и `candidate_tip 0eba142e2`; r2-секция явно supersedes, но автоматическое чтение первого блока может дать ложный NEEDS_FIXES |

### Про N2 подробно

Почему **не блокер**: `NoApiKeyForChat` — подкласс `LLMError`, т.е. деградация
graceful, а не падение: `search_service._rerank_results` ловит `Exception` и
возвращает исходные результаты; `handlers/youtube.py:1053,1653` ловит `LLMError`;
`tool_loop` классифицирует `NoApiKeyForChat` как `FAILURE_NO_KEY` (technical),
`classify_llm_failure` даёт код, а не текст. `budget_snapshot` fail-open
(`exceeded=False`) при недоступных лимитах, а `flags.budgets_enabled=OFF`
выключает enforcement целиком. Никаких security/data-loss/DDL-последствий.

Почему **watch**: меняется user-visible поведение для чатов с включёнными
бюджетами/BYOK/`allow_global=False`, и вызовы search/web/YouTube/сводки теперь
тратят per-chat бюджет. Проверить effective config и один реальный прогон.

## 4. Условие деплоя

1. Деплоить **ровно** `f7e20e15d66de5d4d2f4ab787f26c0ac7b7141c9`.
2. Если деплой идёт с branch tip `6782710c3` — предварительно подтвердить, что
   `git diff f7e20e15d..HEAD --name-only` содержит только `plans/`.
3. До деплоя зафиксировать хостовый `.deploy/release.json` (текущие
   `deployed_sha`/`version`); при его отсутствии — записать предыдущее состояние
   вручную, чтобы identity-критерий был честным (`URC240-DR2`).
4. После деплоя: health, `/api/status` = 2.58.240, identity, schema 48, disk,
   и отдельно effective config по N2 (`budgets_enabled`, лимиты, BYOK,
   `allow_global`) + один реальный прогон search/web/YouTube.

## 5. Честные ограничения

- Живой production, effective config, SSH, реальный провайдер и реальные чаты не
  проверялись; N2 наблюдаемо только на проде.
- Полный 24-файловый version-pin wave (856/4) я **не** перепрогонял: проверены
  4 node-id на tip и на базе. Наборы 202 (direct/history/p0im) не перепрогонял —
  продуктовые байты идентичны одобренным, дельта r1 — только version-пины.
- Probe выполнен на in-memory слоях (`read_override_sync`/`hot.get`), не на живой PG.
- Visual gate неприменим: UI 0, `web/` diff пуст, изменение — только текст
  payload'ов промптов (`<Chat_Time_Context>`), не рендеринг интерфейса.
- Артефакт записан в рабочий checkout и **не закоммичен** (по заданию).
