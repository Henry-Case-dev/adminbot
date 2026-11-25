# 2.58.248 — delta-ревью релизного кандидата перед выкатом (r1)

Независимое ревью delta-среза четырёх одобренных P0-срезов (trigger/force + L1,
media F1, media F2, пустой embed-вход) перед первым production-деплоем.
Production не затрагивался: ни deploy, ни merge/push, ни SSH, ни restart.
Запись ревьюера — только этот файл; продуктовый код и тесты не редактировались.

| | |
|---|---|
| Reviewer session | `ses_decadc194ffeznQhVPf68gyAJi` |
| Release branch / tip | `release/p0-2.58.248` / `b01138b556572e55802755960cf4437eb3ff3b06` |
| Tip tree | `3b857f29eb4d0353ee3cb61da0d1292daf9c1656` |
| Code candidate | `c3887d0cbcb9648638a7db1dae41309676d64aef` (tree `96b4ff4ea4d7b0b5bc3d01e5b30431b58c9b5b56`) |
| Base (production 2.58.247) | `f2cb38c8412506261504b4000f7a7a53be143851` |
| Checkout | registered worktree `.../release-p0-2-58-248-0901ccbafd5b-b3a7ac2d` |
| Assembly evidence | `plans/features/unified-reply/evidence/release-2.58.248/assembly.md` |

## Verdict (machine block)

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "release": "2.58.248",
  "deployed_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
  "deployed_tree": "3b857f29eb4d0353ee3cb61da0d1292daf9c1656",
  "code_candidate": "c3887d0cbcb9648638a7db1dae41309676d64aef",
  "base": "f2cb38c8412506261504b4000f7a7a53be143851",
  "base_version": "2.58.247",
  "branch": "release/p0-2.58.248",
  "commits_above_base": 12,
  "merge_commits": 0,
  "cherry_pick_patch_ids_identical": "10/10",
  "files_changed_tip": 68,
  "insertions_tip": 2745,
  "deletions_tip": 274,
  "files_changed_code_candidate": 67,
  "insertions_code_candidate": 2450,
  "deletions_code_candidate": 274,
  "slice": {
    "files": 35,
    "single_slice_files": 34,
    "shared_file": "services/direct_chat_service.py",
    "byte_identical_to_slice_tips": "35/35",
    "method": "git rev-parse HEAD:<path> == git rev-parse <slice-tip>:<path> (blob, not text)"
  },
  "shared_file_proof": {
    "merge_file_rc": 0,
    "base_commit": "4e5374536",
    "ours": "f6d7f4fc1",
    "theirs": "170f70e3f",
    "merged_sha256": "5a82c95022e0bea9cd696a3da41fc2e2b85fe8ff0c58cccec1ad529f66991dd8",
    "head_sha256": "5a82c95022e0bea9cd696a3da41fc2e2b85fe8ff0c58cccec1ad529f66991dd8",
    "assembled_equals_merge": true,
    "head_blob": "dc1583af10bc837543d696565ff0e73fd8f60044",
    "conflict_markers": false,
    "markers_head": {
      "trigger_type": 67,
      "TRIGGER_FORCE_KEYWORD": 0,
      "FORCE_LINE": 0,
      "force_reply_required": 1,
      "extract_image_assets": 3
    },
    "markers_base_f2cb38c84": {
      "trigger_type": 44,
      "extract_image_assets": 0
    }
  },
  "bump": {
    "files": 32,
    "changed_lines": 35,
    "version_token_occurrences": 36,
    "version_only": true,
    "reverse_identity": true,
    "bom_eol_preserved": true,
    "js_escaped_pins": 4,
    "intentionally_unbumped": {
      "file": "tests/test_p0_embed_empty_input.py",
      "reason": "docstring 'Прод-сигнал 2.58.247' is historical provenance, not a version pin; no assertion reads it"
    }
  },
  "manifest": {
    "dry_run_tip": {
      "deployed_sha": "b01138b556572e55802755960cf4437eb3ff3b06",
      "version": "2.58.248",
      "release_branch": "release/p0-2.58.248",
      "effect": "deploy",
      "dirty_tracked": false,
      "schema": 1,
      "previous_sha": null,
      "previous_version": null
    },
    "with_production_previous_seed": {
      "previous_sha": "f2cb38c8412506261504b4000f7a7a53be143851",
      "previous_version": "2.58.247"
    },
    "rollback_effect_accepted": true,
    "ddl": 0,
    "migrations": 0,
    "new_flags": 0,
    "rollback_target": "f2cb38c8412506261504b4000f7a7a53be143851",
    "worktree_clean_after": true
  },
  "tests": {
    "slice_plus_retargeted_6_files": "66 passed",
    "handler_direct_l1_23_files": "778 passed, 7 failed (same 7 as base)",
    "media_vision_23_files": "569 passed, 38 skipped (excl. p0_vision_ui_e2e module fixtures)",
    "memory_embedding_28_files": "785 passed",
    "canon_and_version_pins_37_files": "1167 passed, 6 failed (same 6 as base)",
    "js_node_check": "5/5 rc=0 (4 pins + web/app.js)",
    "js_pin_tests": "4/4 OK",
    "py_compile_changed_py": "49/49 ok",
    "git_diff_check": "rc=0",
    "llm_react_asap31": "21 passed",
    "new_failures": 0
  },
  "pre_existing_proof": {
    "candidate_unique_failures": 13,
    "reproduced_on_base_f2cb38c84": "13/13 identical IDs and assertions",
    "method": "same .venv (Python 3.12.0, pytest 9.1.1), tests run in base worktree release/p0-2.58.247",
    "vision_ui_e2e": "7 module-setup errors + 5 case failures on BOTH candidate and base (ui_vision_ui_e2e.py); pre-existing, unrelated to the app.js 3-line label diff"
  },
  "probes": {
    "a_forwarded_track_ad_caption": "handler UNHANDLED, own_message_text='', full _message_user_text/_effective_text keep caption, no pending intent (0 rows), readiness=None",
    "b_keyword_and_silent_l1": "handler passes trigger_type='keyword'; L1 silent -> react_moai('🗿') once, _send_direct_answer not awaited, 0 l2_writer calls",
    "c_one_photo_two_intents": "2 intents; link call #1 binds trigger 7301, call #2 returns None; exactly 1 linked intent; foreign author does not bind",
    "d_blank_embed": "[''], ['  \\n\\t '], ['', '  '] -> 0 provider calls; _search_graph_facts('') -> 0 calls; ['кофе'] -> exactly 1 call; mixed ['', 'чай'] forwards ['', 'чай'] (known backlog F1)",
    "e_shipping_js_label": "executed the actual TURN_CODE_DICTS/turnLabelOf/turnCodeWord fragment from HEAD web/app.js under node: keyword->'обращение ключевым словом', force_keyword kept, unknown->'код: <value>'"
  },
  "blocking_findings": [],
  "nonblocking_findings": ["N1", "N2", "N3", "N4", "N5"],
  "required_postdeploy": [
    "health: GET /healthz local and public -> 200 {\"status\":\"ok\",\"version\":\"2.58.248\"}; repeat after first traffic",
    "identity: .deploy/release.json deployed_sha == git HEAD == b01138b55..., version 2.58.248, previous f2cb38c84/2.58.247, effect=deploy, dirty_tracked=false; /api/status version consistent",
    "service: systemctl is-active admin_bot; NRestarts unchanged (0); main PID alive; no tracebacks in journal for the first observation window",
    "schema/DDL: user_version=48, schema_migrations=37, ddl_sha16 unchanged vs predeploy (0 DDL, 0 migrations)",
    "flags: no new Settings fields/flags; flags count unchanged (477); only APP_VERSION changed in config/settings.py",
    "prompt canon: prompt effective-state app_version 2.58.248 with unchanged prompt registry/hashes and unchanged owner-custom-prompt state vs 2.58.247 (no prompt files in release)",
    "served code presence: git grep on deployed checkout for TRIGGER_KEYWORD/own_message_text (services/command_prefix.py), trigger_type= handoff (handlers/direct_chat.py), extract_image_assets predicate (services/direct_chat_service.py), author/dedup binding (services/media_readiness.py), empty-input guard (services/summary_memory.py); web/app.js served == disk",
    "embedding: llm_client/embedding_control_plane unchanged; embedding identity fingerprint unchanged; existing vectors untouched; send a real media message without text and confirm no 'LLM HTTP 400' and no 'cooldown_s=60' for embeddings",
    "media/trigger live: forwarded track with advertising caption -> no direct reply/description, no new vision pending intent; own text containing 'бот' -> DIRECT_TRIGGER trigger_type=keyword without force_reply_required; injected/silent L1 -> 🗿 reaction and no text",
    "disk: python manage.py disk audit + disk cleanup --apply (deploy keep=2); free space healthy; no leftover agent temp artifacts",
    "secrets: no secret values in manifest, journal or evidence; .env untouched",
    "rollback readiness: code-only rollback to f2cb38c84 (2.58.247) confirmed by dry-run; no DDL/migration/data restore required"
  ],
  "proof_limitations": [
    "No production access: effective-state, live Telegram behavior and real provider calls are postdeploy checks",
    "No live model quality assessment (BOUNDED ACCEPTANCE; not an engineering acceptance criterion)",
    "Visual gate: change is one additive JS dictionary label (no DOM/CSS/route/layout change); proof is node execution of the shipping lookup plus node --check, not a browser render; the vision UI e2e already fails identically on base and is unrelated",
    "The 13 pre-existing failures are reproduced 13/13 on base; their root causes are known base debt and are not re-triaged here"
  ],
  "reviewer_session": "ses_decadc194ffeznQhVPf68gyAJi"
}
```

## 1. Линия и состав

- `git rev-list --count f2cb38c84..HEAD` = **12**; у каждого коммита ровно один родитель, merge-коммитов **0**; `f2cb38c84` — предок HEAD.
- 10 интеграционных коммитов — реальные cherry-pick: `git patch-id --stable` совпал с источником **10/10** (`d44f6d80e`↔`4e5374536`, `c105ba655`↔`a40880161`, `7e645bdca`↔`c7a8931a8`, `963cd1629`↔`bbc051fe9`, `8de6cb2b4`↔`f6d7f4fc1`, `00f9e075c`↔`e07fd5c32`, `d6d400889`↔`170f70e3f`, `05aa545eb`↔`6b8795d26`, `aa185309c`↔`7686d6fcd`, `d2bc214b2`↔`8298c79ba`). 11-й — version wave `c3887d0cb`, 12-й — plans-only `b01138b55` (assembly).
- Продуктовая поверхность релиза: `handlers/direct_chat.py`, `services/{agentic_events,command_prefix,direct_chat_service,direct_context_composer,direct_l1,mca_retrieval_context,mca_vision,media_readiness,summary_memory}.py`, `web/app.js`, `config/settings.py` (только версия), `tools/ui_mod_acl_m4b2_status_e2e.py` + `tools/ui_mod_acl_m4b3_status_e2e.py` (только пины). Ничего вне четырёх срезов, version wave и evidence.
- **Нет** изменений в `prompts/`, `models/`, `migrations/`, `services/database.py`, prompt registry/migrations/chat_prompts. Схема и DDL не меняются.
- Секретов нет: 2745 добавленных строк прогнаны по шаблонам (`sk-…`, `AIza…`, `xox…`, `ghp_…`, Telegram bot token, PEM private key, AWS, Bearer) — 0 совпадений; закодированные UTF-16LE evidence-файлы декодированы и просканированы — 0.
- Бинарных продуктовых артефактов нет. 8 evidence-`.txt` (`p0-embed-empty-input-2026-11-26/raw-*.txt`) git считает бинарными, потому что это UTF-16LE (PowerShell redirect, BOM `FF FE`); содержимое — синтетические pytest-логи, читается после декодирования, без пользовательских данных. Это гигиена evidence, не код (N3).
- Delta на tip: 68 файлов, +2745/−274; на code candidate `c3887d0cb`: 67 файлов, +2450/−274.

## 2. Побайтовая идентичность срезов

35 файлов = 34 уникальных + `services/direct_chat_service.py` (S1+S2). Для каждого файла blob HEAD сверен с blob'ом tip'а своего среза (`f6d7f4fc1` S1, `170f70e3f` S2, `6b8795d26` S3, `8298c79ba` S4): **35/35 идентичны**, расхождений 0. Все 35 файлов отсутствуют в version wave — «замаскированных» пинов внутри срезов нет.

Общий файл проверен самостоятельно, не по отчёту Builder:

```
git merge-file -p ours base theirs
ours   = f6d7f4fc1:services/direct_chat_service.py  (== 4e5374536 для этого файла, true)
base   = 4e5374536:services/direct_chat_service.py
theirs = 170f70e3f:services/direct_chat_service.py
rc=0; merged sha256 == HEAD sha256 == 5a82c95022e0...91dd8; blob dc1583af10bc...
```

Маркеры на HEAD: `trigger_type` 67 (base 2.58.247 — 44), `TRIGGER_FORCE_KEYWORD` 0, `FORCE_LINE` 0, `force_reply_required` 1 (только комментарий-пояснение), `extract_image_assets` 3 (base 0). Conflict-маркеров нет. То есть S1-поведение (provenance, keyword) и S2-предикат (визуальный актив) сосуществуют; ни одна сторона не «победила», принудительный reply не вернулся, предикат не потерян.

## 3. Два re-targeted теста и `web/app.js`

`tests/test_direct_llm_decision_asap32.py`:
- `test_force_keyword_reply_hard_gate` заменён на `test_keyword_does_not_hard_gate_reply`: «бот, ахахах» + MSG_LAUGHTER → вооружается Decision Task (`<Decision_Task>` в payload), исполняется REACT 💀, текста нет. Это ровно owner-контракт «ключевое слово запускает контур, не форсирует текст».
- Добавлен положительный контроль `test_explicit_request_still_gets_text_reply`: «бот, объясни, почему небо голубое» → текст, без реакции. Дискриминация сохранена: старый тест проверял force-гейт, новый проверяет и отсутствие гейта, и сохранение правила «явный запрос — текстовый ответ».

`tests/test_rlr_observability.py`: ожидание `ctx["trigger"]` изменено `force_keyword` → `keyword`; это следствие переименования кода адресации, а не ослабление — остальные проверки трассы (clock, chat_id, source_message_id, flow) не тронуты.

`web/app.js`: **+3 строки, 0 удалений** — в `TURN_CODE_DICTS.trigger` добавлен `keyword: 'обращение ключевым словом'`; `force_keyword` оставлен как подпись исторических трасс. Добавление аддитивное, layout/CSS/маршруты/состояния не меняются; неизвестный код по-прежнему рендерится как «код: <значение>». Реальный фрагмент словаря и `turnLabelOf/turnCodeWord` из HEAD исполнен под node: `keyword`→«обращение ключевым словом», `force_keyword`→та же подпись, `mention`→«упоминание в тексте», неизвестный→«код: something_new». `node --check web/app.js` rc=0.

## 4. Version wave

32 файла / 35 изменённых строк. Проверка не «на глаз», а байтовая: для каждого файла `old.replace('2.58.247','2.58.248') == new` (для 4 JS — с экранированным `2\.58\.247`), обратная замена даёт исходник байт-в-байт, BOM и счётчики CRLF/LF не изменились, иных отличий нет. Токенов версии 36 при 35 строках: в `config/settings.py` одна строка несёт и `APP_VERSION`, и релизную заметку этого выпуска. Исторические `2.58.246/245/…` в шапке `settings.py` — летопись, не пины. 4 JS-пина запущены: 4/4 OK.

`tests/test_p0_embed_empty_input.py` сознательно не забумпен: единственное `2.58.247` — фраза «Прод-сигнал 2.58.247» в docstring (историческое происхождение сигнала), её никто не ассертит. Обоснование принимаю; это не stale pin.

## 5. Manifest и откат

`python tools/release_manifest.py --dry-run` на точном tip'е `b01138b55`:

- `deployed_sha=b01138b55...`, `version=2.58.248`, `release_branch=release/p0-2.58.248`, `effect=deploy`, `dirty_tracked=false`, `schema=1`;
- с временным production-seed `previous_sha=f2cb38c84...`, `previous_version=2.58.247` (seed удалён, `git status` пуст);
- `--effect rollback` принимается (`effect=rollback`), откат — только код на `f2cb38c84`, DDL 0 / миграций 0 / новых флагов 0 / новых store нет.

## 6. Тесты и pre-existing

| набор | результат |
|---|---|
| 4 срезовых + 2 re-targeted файла | **66 passed** |
| handler/direct/L1 (23 файла) | **778 passed, 7 failed** |
| media/vision (23 файла) | **569 passed, 38 skipped** |
| memory/embedding (28 файлов) | **785 passed** |
| canon/pins/version (37 файлов) | **1167 passed, 6 failed** |
| `node --check` 5 файлов / 4 JS-пина | 5/5 rc=0 / 4/4 OK |
| `py_compile` 49 изменённых `.py` | 49/49 ok |
| `git diff --check f2cb38c84..HEAD` | rc=0 |
| `tests/test_llm_react_asap31.py` | 21 passed |

13 уникальных падений: 7 в handler-наборе + 6 в canon/pins. Все 13 **воспроизведены на базе `f2cb38c84`** в отдельном worktree тем же интерпретатором — те же ID и те же ассерты; новых падений 0. Отдельно: `tests/test_p0_vision_ui_e2e.py` даёт 7 module-setup errors (внутри — 5 кейсов: отсутствует `[data-vision-facts]` на 4 мобильных вьюпортах и таймаут клика по vision-карточке) — **идентично на базе**, к диффу `app.js` отношения не имеет; в релизный набор не входит.

## 7. Независимые контрпримеры (свои, не тесты Builder)

Временный probe-файл в release worktree (удалён после прогона, `git status` пуст), temp DB, без сети/LLM:

1. **Пересланный трек с рекламной подписью** «Нажми чтобы найти песню. Скидочный бот»: handler → `UNHANDLED`, `command_prefix.own_message_text == ""`; при этом `_message_user_text`/`_effective_text` сохраняют подпись (контекст не теряет текст); `_prepare_turn_media_evidence` → `None`, pending intents в БД — 0. Фантомного «жду изображение» нет.
2. **Свой текст с ключевым словом** «ну бот, опять ты»: handler передаёт `trigger_type="keyword"`; при L1-плане `silent` (confidence 0.98) — ровно одна реакция `🗿`, `_send_direct_answer` не вызван, `l2_writer` не вызывался. (Если матрица класса сообщения не допускает SILENT, честное молчание без 🗿 — существующее правило, не регрессия.)
3. **Одно фото + два pending intent**: первый вызов привязки связывает intent 7301, второй вызов для того же `tg_message_id` → `None`; связан ровно один intent; фото чужого автора не связывается.
4. **Пустой embed-вход**: `_embed([""])`, `_embed(["  \n\t "])`, `_embed(["", "  "])` → 0 вызовов провайдера; `_search_graph_facts("")` → 0 вызовов и `[]`; `_embed(["кофе"])` → ровно один вызов. Смешанный батч `["", "чай"]` по-прежнему уходит как `["", "чай"]` — известный F1 из `p0-embed-empty-input-review-r1.md` (BACKLOG_ONLY), не новый дефект; все текущие вызовы памяти одноэлементные либо отфильтрованы, пустые `graph_facts.fact` валидируемые писатели не создают.

## 8. Находки

**Блокирующих нет.** Контракт срезов выполнен, потерянных/изменённых hunk'ов нет, ослабленных дискриминаторов нет, принудительный reply не вернулся, неожиданного продуктового кода/секретов/DDL нет, пины и manifest сходятся.

| ID | Severity | Суть | Доказательство | Disposition |
|---|---|---|---|---|
| N1 | non-blocking (doc) | `assembly.md` JSON: `commits_above_base: 11`, delta `67/2450/274` — это состояние до финального plans-only коммита; на tip фактически 12 коммитов и 68/+2745/−274 | `rev-list --count`, `diff --shortstat f2cb38c84..b01138b55` | не блокирует; поправить формулировку/поля при следующем обновлении evidence |
| N2 | non-blocking (doc) | assembly §9 называет `web/app.js` «удалённые forced-text consumer-пути»; фактически +3 строки словаря, удалений нет | `git diff --numstat c3887d0cb^..c3887d0cb -- web/app.js` = `3 0` | не блокирует; уточнить текст |
| N3 | non-blocking (hygiene) | 8 raw evidence `.txt` — UTF-16LE, git помечает их бинарными | BOM `FF FE`, numstat `- -`; декодированы, содержимое синтетическое, секретов нет | не блокирует; в следующий раз писать UTF-8 |
| N4 | BACKLOG_ONLY (known) | `_embed` отсекает только полностью пустой батч; смешанный батч с пустым элементом всё ещё уходит провайдеру | probe 4: `["", "чай"]` → `["", "чай"]`; совпадает с F1 ревью среза | уже в бэклоге `p0-embed-empty-input-review-r1.md` (F1); не блокер, доступность пустых строк не доказана |
| N5 | non-blocking (cosmetic) | `services/turn_types.py:150` сохраняет комментарий «прямое обращение: ответ обязателен», хотя поле теперь только трасса и никогда не True | `git grep force_reply` HEAD | не блокирует; убрать при следующем касании файла |

Ранее известный BACKLOG_ONLY по имени `test_force_keyword_text_reply_even_laughter` (`tests/test_llm_react_asap31.py`) подтверждён: файл 21/21 passed; переименование теста — долг, не дефект.

## 9. Выкладываемость и обязательные postdeploy-проверки

`b01138b55` **выкладываем**: tip отличается от code candidate `c3887d0cb` только `plans/` (assembly.md), дерево кода идентично, manifest dry-run на tip корректен, worktree чист. Деплой — штатный `git pull --ff-only` + `systemctl restart admin_bot`, manifest пишется на сервере (deployed_sha = HEAD).

Обязательные postdeploy-проверки (DevOps, с фактическими значениями в evidence):

1. `/healthz` локально и публично → 200, `{"status":"ok","version":"2.58.248"}`; повтор после первого трафика.
2. Identity: `.deploy/release.json` `deployed_sha == git HEAD == b01138b55…`, version 2.58.248, previous f2cb38c84/2.58.247, effect=deploy, dirty=false; `/api/status` согласован.
3. Сервис: `is-active`, `NRestarts=0`, живой PID, без traceback в journal за окно наблюдения.
4. Схема: `user_version=48`, `schema_migrations=37`, `ddl_sha16` не изменился (DDL 0, миграций 0).
5. Флаги: новых нет, число полей Settings не изменилось (477); в `config/settings.py` изменена только версия.
6. Prompt canon: effective-state `app_version=2.58.248`, хэши/реестр промптов и состояние owner-custom-prompt те же, что в 2.58.247 (prompt-файлы релизом не тронуты).
7. Наличие кода на сервере: `TRIGGER_KEYWORD`/`own_message_text`, передача `trigger_type`, `extract_image_assets`-предикат, author/dedup в `media_readiness`, empty-input guard в `summary_memory`; `web/app.js` served == disk.
8. Embeddings: `llm_client`/`embedding_control_plane` не изменены, identity fingerprint прежний, старые векторы не тронуты; реальное медиа без текста не даёт `LLM HTTP 400` и `cooldown_s=60`.
9. Живой сценарий: пересланный трек с рекламной подписью → нет ответа-описания и нет нового vision-намерения; свой «бот…» → `DIRECT_TRIGGER trigger_type=keyword` без force-полей; silent L1 → 🗿 без текста.
10. Диск: `python manage.py disk audit` + `disk cleanup --apply` (deploy keep=2), свободное место в норме, временных артефактов агентов нет.
11. Секреты: в manifest/journal/evidence значений нет; `.env` не изменялся.
12. Откат: code-only на `f2cb38c84` (2.58.247) подтверждён dry-run; DDL/миграции/восстановление данных не требуются.

## 10. Ограничения доказательств

- Production не затрагивался: effective-state, живые Telegram-сценарии и реальные вызовы провайдера — только postdeploy.
- Качество формулировок моделей не оценивалось (BOUNDED ACCEPTANCE; не инженерный критерий).
- Визуальный слой: изменение — одна аддитивная подпись в JS-словаре, без DOM/CSS/маршрутов; доказательство — исполнение реального фрагмента словаря/функций под node + `node --check`, не браузерный рендер. Существующий vision UI e2e падает идентично на базе и к диффу не относится.
- 13 pre-existing падений воспроизведены на базе 13/13; их причины — известный долг базы, заново не триажились.

## 11. Гигиена

Временный probe-файл `tests/test__delta_probe_258248.py` удалён, temp-каталог сравнений/merge/сканов очищен, в release worktree `git status --porcelain` пуст. Ни deploy, ни merge, ни push, ни restart не выполнялись. Единственная запись — этот файл.