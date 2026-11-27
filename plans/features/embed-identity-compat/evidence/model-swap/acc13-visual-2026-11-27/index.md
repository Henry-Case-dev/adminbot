# ACC-13 / MODEL-SWAP-01 / MODEL-SWAP-02 — live evidence (2026-11-27)

- **Роль:** Builder, read-only по продукту/тестам/карте. Записаны только этот
  артефакт, его `raw/**` и датированный аддендум в
  `plans/features/embed-identity-compat/evidence/report.md`.
- **Кандидат:** `e3467ccb787709650af3f493a88861e60ac51684` (`2.58.245`,
  deployed 2026-11-25).
- **Фактический прод в момент прогона:** `9516c912554bb1062f62a63b6689f418c1cb5425`
  (`2.58.257`, `GET /healthz` → `200 {"status":"ok","version":"2.58.257"}`).
- **Lineage:** `e3467ccb7` — предок `9516c9125` (`git merge-base --is-ancestor`
  = 0). `services/embedding_control_plane.py`,
  `services/graphrag_rebuild.py` и `web/api/memory_agi.py` **байт-идентичны**
  между кандидатом и продом; embedding-раздел `web/app.js`/`web/index.html`
  между SHA не менялся (дифф по `embed-swap|embedSwap|embedding-change|…` пуст).
  Поэтому live-прогон на 2.58.257 проверяет ту же control-plane и тот же UI-код,
  что и deployed-кандидат.
- **Owner contract:** `plans/owner_inputs/2026-11-24-embedding-vmq-ibm-qrng-ux.md`
  §1/§2 (sha256 `6631186c…`).

## 1. ACC-13 — аддендум к `evidence/report.md`

- Файл: `plans/features/embed-identity-compat/evidence/report.md`.
- Было: sha256 `347b05d2ea633dd7f3420e13af19428f1ce1bd2bb5bf2351af1220e9e52e541a`.
- Стало: sha256 `9f14f73d31a89a0d970abcc5ac9024843b9b18fd5004d0dc70107ca0235fe84a`.
- Добавлен только датированный раздел **«Addendum 2026-11-27 — фактическая
  SIMPL-семантика на `e3467ccb7`»** (§A1–A7). Исторический текст §1–§3 не
  переписан.
- Что зафиксировано по коду кандидата:
  - admission валиден по MSI (`space`), `conn` — только провенанс; порог
    `checked >= 8`; сравнение `conn16` намеренно отсутствует
    (`embedding_control_plane.py::admission_valid`);
  - `classify_identity_compatibility`: равенство MSI → `INSTANT_COMPATIBLE`
    без пробы; различие MSI → `REINDEX_REQUIRED`; canary DRIFT → reindex;
  - `resolve_index_compat`/`ensure_index_compat`: compatible → adopt без
    пробы; `insufficient` **не паузит** сборку; чтение ACTIVE-индекса открыто
    при равной размерности, запись text-only; проба — только при
    невыводимом MSI, cooldown 900 с;
  - реальная смена model-space = изменение MSI (каноническая модель,
    revision, dims, task_mode, normalization, preprocessing, params) →
    контролируемая миграция через target-поколение; провайдер/ключ/URL/alias/
    quota в MSI не входят;
  - остаточный риск L20 (другая ревизия под тем же именем и размерностью не
    обнаруживается) явно сохранён, а не «закрыт» аддендумом.

Live-подтверждение семантики admission на проде (из
`raw/prod-baseline.json`/`raw/prod-postrun.json`):

```
active_space      = e540d4ad890e121d
admission.space   = e540d4ad890e121d   (совпал)

admission.conn    = a93485483697c3c3   (провенанс прежнего подключения)
current_conn      = eb7dbfb05d5fd042   (NanoGPT, фактическое подключение)
```

`conn` различается, `space` совпадает → `compat_class=ADMITTED_COMPATIBLE`,
`state=compatible`, `pending=null`, rebuild не запущен. Это ровно поведение
A2 аддендума и объясняет, почему смена провайдера владельцем не вызвала
перестройку.

## 2. Метод живого UI-прогона

- Playwright подключён по CDP к уже авторизованной вкладке реального Chrome
  (`http://127.0.0.1:9222`, существующий профиль). `initData` взят из
  `sessionStorage` этой вкладки и передан в новую вкладку; значение нигде в
  evidence не сохранено.
- Открывался реальный прод-UI `https://admin-bot.duckdns.org/web/#/ai/llm`
  (раздел «Модели и подключения» → «Эмбеддинги»), desktop `1440×900` и
  mobile `390×844`.
- **Read-only защита:**
  - все `GET` и `POST /api/memory/embedding-change/probe` идут в реальный
    backend;
  - `POST /api/config` перехвачен на уровне вкладки: тело запроса сохранено,
    ответ локально `200`, на прод запись **не отправлена**;
  - `POST /api/memory/embedding-change/{start,cancel,resume}` перехвачены и
    заблокированы (`409`), вызовов не было;
  - «Подтвердить и перестроить» не нажималось; реальная смена модели/rebuild
    не запускалась; Telegram-сообщений, рестартов и деплоя не было.
- Скрипт: `raw/ui_live_run.py`; машинный лог: `raw/ui-live-run.json`.

## 3. Desktop 1440×900

### MODEL-SWAP-01 — меняется только адрес сервера, модель та же

- Поле «Адрес сервера»: было `https://api.nano-gpt.com/api/v1`, введено
  `https://acc13-readonly.invalid/v1` (явно тестовый хост).
- До и после нажатия «Сохранить»: **предупреждения нет**
  (`warning_before_save=0`, `warning_after_save=0`).
- Перехваченное тело единственного `POST /api/config`:

```json
{"items":[{"key":"models.embedding_base_url","value":"https://acc13-readonly.invalid/v1"}],"updated_at":null,"operation_id":"op-1"}
```

- В теле **нет** `models.embedding_model_name` и `models.embedding_dim`;
  вызовов `preview` — 0, `start` — 0.
- После сценария `GET /api/config` и `GET /api/memory/embedding-change`:
  модель `gemini-embedding-001`, dims `3072`, active generation `1`,
  `pending=null` → конфиг не изменён.
- Скриншоты: `raw/01-provider-only-edit-1440.png`,
  `raw/01-provider-only-after-save-1440.png`.

### MODEL-SWAP-02 — выбрана другая модель, подтверждение не выполнялось

- Поле «Модель»: было `gemini-embedding-001`, введено
  `text-embedding-3-small`; «Сохранить» → появилось предупреждение.
- Текст предупреждения (DOM `[data-embed-swap-models]`):

```
Раньше: gemini-embedding-001 · размерность 3072
Теперь: text-embedding-3-small · размерность 1536
```

- Проба (DOM `[data-embed-swap-probe]`):
  `Размерность проверена пробой выбранной модели: 1536 · 830 мс.`
  Ручной ввод размерности не появился; кнопка подтверждения активна.
- `preview` — 1 вызов, `probe` — 1 вызов, `start` — 0; `POST /api/config`
  до подтверждения — **0**.
- После сценария конфиг тот же (`gemini-embedding-001`/`3072`, `pending=null`);
  модель и размерность в БД не записаны.
- «Отмена» убрала предупреждение (`warning_after_cancel=0`), API-вызовов не
  было.
- Скриншоты: `raw/02-model-change-warning-1440.png`,
  `raw/02-warning-panel-1440.png`, `raw/02-warning-cancelled-1440.png`.

## 4. Mobile 390×844

Повторены оба сценария с теми же результатами:

- MODEL-SWAP-01: предупреждения нет; перехваченный `POST /api/config`
  содержит только `models.embedding_base_url`; `preview=0`, `start=0`;
  конфиг не изменён.
- MODEL-SWAP-02: предупреждение с теми же строками
  (`gemini-embedding-001 · 3072` → `text-embedding-3-small · 1536`), проба
  `1536 · 870 мс`, `config_posts_before_confirm=0`, `start=0`, конфиг не
  изменён; «Отмена» убрала панель.
- Горизонтального overflow нет: `documentElement.scrollWidth = 390`,
  `window.innerWidth = 390`.
- Console errors = `[]`, page errors = `[]`.
- Скриншоты: `raw/01-provider-only-edit-390.png`,
  `raw/01-provider-only-after-save-390.png`,
  `raw/02-model-change-warning-390.png`,
  `raw/02-warning-panel-390.png`, `raw/02-warning-cancelled-390.png`.

## 5. Effective config прода до/после

Источники: `raw/prod-baseline.json`, `raw/prod-postrun.json`,
`raw/probe-models.json`, `raw/lineage-proof.txt`,
`raw/effective-config-diff.json` (machine-checkable: `all_equal=true`).

| Параметр | До прогонов | После прогонов |
|---|---|---|
| healthz | `ok / 2.58.257` | `ok / 2.58.257` |
| `models.embedding_model_name` | `gemini-embedding-001` | `gemini-embedding-001` |
| `models.embedding_dim` | `3072` | `3072` |
| `models.embedding_base_url` | `https://api.nano-gpt.com/api/v1` | `https://api.nano-gpt.com/api/v1` |
| fallback-модели/URL | `gemini-embedding-001` ×2 / Google | без изменений |
| active index | `graph_facts_vec`, generation `1`, dims `3072` | то же |
| `pending` | `null` | `null` |
| `compat_class` | `ADMITTED_COMPATIBLE` | `ADMITTED_COMPATIBLE` |
| admission `space` | `e540d4ad890e121d` | `e540d4ad890e121d` |
| admission `conn` (провенанс) | `a93485483697c3c3` | `a93485483697c3c3` |
| current `conn` | `eb7dbfb05d5fd042` | `eb7dbfb05d5fd042` |
| `model_swap` pending/rows | `null` / 0 | `null` / 0 |
| `smart_archive` | `build_failed` / `superseded`, `source_empty=true` | то же (pre-existing) |
| `graph_facts_vec` `pause_reason` | `rate_limit:quota_group`, `attempts_total=592` | то же (`attempts_total=592`) |

`smart_archive` был в состоянии `build_failed`/`superseded` (`source_empty=true`)
и `graph_facts_vec` имел `pause_reason=rate_limit:quota_group` **до** прогона;
после — те же значения и `attempts_total=592`. Это pre-existing состояние, не
вызванное прогоном.

Проверенная проба (read-only, один embeddings-вызов на модель):

| Модель | dims | alias | latency |
|---|---|---|---|
| `text-embedding-3-small` | `1536` | `primary` | 945 ms |
| `text-embedding-3-large` | `3072` | `primary` | 1282 ms |

### DDL

Метод: одна read-only SSH-сессия (`root@192.255.209.205`, ключ
`adminbot_vps`; ключ/пароль не печатались и в evidence не сохранены).
Stdin-скрипт `raw/ddl_check.py` открыл
`/var/www/admin_bot/local_database.db` (`6 803 365 888` B) в `mode=ro` и снял
структурные счётчики. `HEAD=9516c9125` (2.58.257), `SERVICE=active`.

| Показатель | deploy 2.58.257 (before/after) | После прогонов |
|---|---|---|
| `user_version` | 49 | 49 |
| tables | 130 | 130 |
| `ddl_objects` | 327 | 327 |
| `table_names_hash` | `318ba366e5e03766` | `318ba366e5e03766` |
| `schema_migrations` | — | 38 |
| `model_swap:%` rows | 0 | 0 |
| generations | g1 active 3072; smart g1–g3 superseded | то же |

`ddl_sha16` по формуле из deploy-документа
`sha256(join(sorted('type|name|sql')))[:16]` в нашей реализации =
`dafa7ef289ec02cd`; он **не совпал** с указанным в deploy-2.58.257
`09ee1b6b75e36cde`. Причина не установлена: точная сериализация
`sqlite_master.sql` (NULL vs пустая строка, разделитель, нормализация) в
документе не зафиксирована. Варианты сериализации сохранены в
`raw/ddl-variants.json` (none/empty × nl/empty/pipe, JSON; ни один не равен
`09ee…`). Поэтому абсолютный `ddl_sha16` **не** используется как
доказательство; DDL 0 подтверждается совпадением
`user_version`/`tables`/`ddl_objects`/`table_names_hash` с последним
deploy-снимком и тем, что прогон не вызывал DDL/migration-путей: только GET,
один перехваченный (не отправленный) `POST /api/config` и один read-only
`probe`.

## 6. Артефакты и sha256

| Файл | sha256 |
|---|---|
| `raw/01-provider-only-after-save-1440.png` | `920b85b84ffea934669dc6bf2b2b00c18d4da63caf1a0bc0db4564a0cf3760db` |
| `raw/01-provider-only-after-save-390.png` | `e0e1381b00803c7202af639f07be233e4e33ef31637b82cff04b1d163e858d8d` |
| `raw/01-provider-only-edit-1440.png` | `bb29496d362ed5e3684e8f0e60033e17637fbbc26f3dd6076dddfa31d138b574` |
| `raw/01-provider-only-edit-390.png` | `efb9a89118848d16bdc371aea9acc50e1c4e6ea4f5b231947038539f821575a2` |
| `raw/02-model-change-warning-1440.png` | `a38c9835b17f1e4a444fdcfa5b93cdc6b19d1234278276f0ba07d0bc756702a7` |
| `raw/02-model-change-warning-390.png` | `ee07c55cf938db62091d47a1020ff7c6ad8a8d23504cd1a64c74f759efb50ec3` |
| `raw/02-warning-cancelled-1440.png` | `b7068eee4124c78cf754a7ec57bdafe3ee3f59e82b486a25790af3d22963015b` |
| `raw/02-warning-cancelled-390.png` | `aa16e53900aac98d2d6bc364e5ec8f3e5020764afd823ceffff88ea9c1df791d` |
| `raw/02-warning-panel-1440.png` | `3965ab1c5129a219c6e834122e55fcb916d0f69802702b120ddd6f6a7ecea4a0` |
| `raw/02-warning-panel-390.png` | `3dccbbc8248585d8336d97b231a3016e57d28851773622e345c63a0b5c278829` |
| `raw/lineage-proof.txt` | `ab6aab832ee146f703d1c0e95d1f25b74793c6b6da3fe47ea1c3a7b490dd9303` |
| `raw/effective-config-diff.json` | `c8813b60a7a48f8a82a3d096f363c0d9026821d2be35001e3e0b3d4fb88a4dd5` |
| `raw/ddl_check.py` | `87619df8852443258177025e59fce9cba5a3a7d1d2ba9dcbe501a8c76ea150e2` |
| `raw/ddl-variants.json` | `faa8e07140a07c610c3e55b6b122ec28eb5201ad37d0e482258ea5f834bcd6ef` |
| `raw/prod-ddl-postrun.json` | `ffb5de5665182651052042dd7bb4696b88d7964c3983a6350c2ec93b8eb91e16` |
| `raw/prod-ddl-postrun.log` | `3368148bee3d057c725fccd6278118803c1a82c168a32830d2798284c796336f` |
| `raw/probe-models.json` | `95bf428c3f68f6d33ecd6e28b26048e93814cb75ccec20126acc94a30557f6c3` |
| `raw/prod-baseline.json` | `8b95c44138b5ec3f9df5c58819b5411b3d9e7811fbcb9ff1f2948e833bab6577` |
| `raw/prod-postrun.json` | `b9a779cced096ba35c3e1e3f2ae3280d6b99d49cb15608ce45ffb032e2b920c2` |
| `raw/ui_live_run.py` | `9c7c47d8e2c620241dd22e295bbff067f1cd7cd53051470cd19b652d80ae05a8` |
| `raw/ui-live-run.json` | `1b7c4b773c87544ed2ea45b0fd91077493aa0b6e0f820cd7271751f3830834f5` |
| `evidence/report.md` (аддендум) | `9f14f73d31a89a0d970abcc5ac9024843b9b18fd5004d0dc70107ca0235fe84a` |

## 7. Ограничения и честные остатки

1. **Запись `POST /api/config` не выполнялась на проде.** Она перехвачена на
   уровне вкладки; сохранён точный payload, который UI отправил бы. Это
   осознанная read-only защита, а не доказательство серверной записи. Для
   MODEL-SWAP-01 серверная часть дополнительно покрыта
   `test_model_swap_01_provider_only_no_generation` (Reviewer, 2026-11-27).
2. **Проба MODEL-SWAP-02 — реальный внешний read-only вызов** выбранной
   модели (`text-embedding-3-small` → `1536`). Конфиг/индекс не менялись,
   rebuild не запускался.
3. **Версия прода отличается от кандидата** (`2.58.257` vs `2.58.245`).
   Значимые для строки файлы идентичны (см. шапку и `raw/lineage-proof.txt`);
   это не `reuse_on_metadata`, а прямой live-прогон на содержащем кандидата
   прод-коде.
4. **Косметическое расхождение текста предупреждения:** `reason` говорит
   «размерность новой модели будет определена реальной пробой», хотя проба
   уже вернула `1536` и ниже показана строка «Размерность проверена пробой».
   Это не нарушает acceptance MODEL-SWAP-02 (модель/размерность/причина
   показаны, конфиг не сохранён), но является кандидатом в BACKLOG_ONLY на
   согласование текста; продуктовый код в рамках этой задачи не менялся.
5. **Реальная смена модели/rebuild на проде не выполнялась** (запрет
   владельца §2). MODEL-SWAP-03/04/05 остаются на существующем backend-
   доказательстве; эта задача закрывает только визуальную часть 01/02 и
   ACC-13.
6. **DDL:** см. §5 — `user_version=49`, 130 таблиц, 327 DDL-объектов,
   `table_names_hash=318ba366e5e03766` (идентичны deploy-2.58.257), новых
   миграций/таблиц прогон не вносил. Абсолютный `ddl_sha16` в нашей формуле
   не совпал с deploy-документом из-за неописанной сериализации; варианты и
   ограничение зафиксированы в §5 и `raw/ddl-variants.json`.
