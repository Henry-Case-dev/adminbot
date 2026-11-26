# Run meta — S12 wave на 2.58.254

- **Роль:** DevOps, evidence-only. Продукт/тесты/миграции/настройки/карты не
  менялись; `progress_scope.json` и `workflow_state.md` не трогались.
- **Production:** `10f389d74` = 2.58.254, `HEAD` detached, manifest 2.58.254,
  `/healthz` 200 (local+public), `NRestarts=0`, 1 процесс, dirty tracked 0.
- **SSH-этикет:** 6 коротких сеансов, все с одним ключом, `BatchMode`,
  `ConnectTimeout=15`, разнос ≥ 1 мин, без параллельных сессий, без неуспешных
  auth и без повторов после отказа; fail2ban не срабатывал. Каждый сеанс
  тратил один коннект: recon+probe, основной прогон, целевой прогон I1
  (промежуточная ревизия harness), FC-прогон, три journal-скана и финальная
  сверка состояния; временные каталоги удалялись в тех же сеансах.

## Harness-версии и sha256

| Прогон | Файл | Версия | sha256 | Self-test |
|---|---|---|---|---|
| A | `smart_live_canary.py` | 1.5.0 | `19ac9d06ddccef087eb7bb877d1725278e8d93c940d4d81930528610b0fc42bd` | `failures=0` локально на deployed-байтах (`git worktree` на `10f389d74`) и на сервере |
| B | `fc_live_canary.py` | 1.4.0 (не менялся) | `afcd6ee00ffe332cf64503e7ec05e9845483f73e7745627fe910763a7776e3f1` | `self_test_passed=true` на deployed-байтах |

Доставка harness: gzip → base64 → stdin одного SSH-сеанса; sha256 сверялся на
сервере **до** запуска; JSON возвращался gzip+base64 и декодировался локально,
sha256 JSON сверен с серверным (`JSON_SHA`).

## Изменения harness (только evidence-инструменты)

`plans/features/smart-execution-reliability-01/evidence/postdeploy/live/harness/smart_live_canary.py`
→ v1.5.0:

1. `local_source_mismatch` — новый provider-free check (L4): реальный чужой
   git-checkout в `/tmp`, production `resolve_local_source`/`build_local_provider`.
2. `l8_i3_i6` — новый provider-free check (L8): I3 (lesson accept/reject),
   I4 (канонические reason codes, skip≠failure), I5 (инциденты),
   I6 (KNN scope + correction frame без обрезки до 800).
3. `exp_dod_b` — новый provider-free check (EXP-E DoD-B): `task_jobs`
   payload/counters/cursors, backlog, truncation, окно до/после рестарта.
4. Совместимость с 2.58.254: пул фраз-заглушек из `services.smartmodule_phrases`
   вместо удалённой `tool_loop.TOOL_LOOP_FALLBACK_PHRASE`; принятый набор
   `finalize_mode` приведён к deployed-контракту
   (`llm|partial_text|delivered_artifact|no_generative_path`).
5. `i1_spool`: `journal_window_readable` принимает `ok | info_only`
   (оба — прочитанный журнал; `info_only` = в окне нет ERROR/WARNING);
   `empty`/`unreadable` по-прежнему провал.

Ни одна проверка не создаёт второй резолвер бюджетов, второй источник кода,
второй санитайзер/egress, второй предикат привилегий, второй реестр reason
codes, второй L8-свод или квоту инструкций.

## Безопасность прогонов

- SQLite — `DatabaseService.initialize_readonly()` (`mode=ro`), только `SELECT`.
- PG — `PgDatabase` pool + `transaction(readonly=True)`, только `SELECT`.
- Telegram — не создавался; отправок 0.
- Provider — 0 вызовов в канореечных прогонах; 1 bounded probe отдельно
  (`provider-probe.md`).
- Временные файлы: `/tmp/s12w258254`, `/tmp/s12wi1`, `/tmp/s12wfc`,
  `/tmp/s12wfacts2` — удалены в тех же сеансах (`CLEANED=0`);
  в начале следующего сеанса `TMP_PRE` пуст. Копий БД нет.
- Диск: `DISK_ROOT_AVAIL=49 574 031 360` B до и после (крупных записей не было).

## Ограничения

1. ~~Генеративные под-проверки не выполнялись: провайдер отдаёт 401~~ —
   **исправлено follow-up'ом**: 401 был артефактом probe-окружения; четыре
   под-проверки выполнены (см. §«Provider follow-up» ниже и
   `provider-followup-2026-11-27.md`).
2. `harness_identity.tracked=null`: harness исполнялся из `/tmp`, вне Git;
   привязка — по sha256 + `repo.head`.
3. FC-прогон B — `evidence_class=plumbing` по дизайну harness'а (контролируемый
   вход), при этом effective-состояние читалось из реального PG.
4. `finalize_mode` и «недобор своего чата» — наблюдения, не вердикты по
   строкам L6/I2 других эпиков.

## Provider follow-up (2026-11-27) — дополнительные сеансы

- **SSH:** 4 соединения (1 recon + 3 прогона), `BatchMode`, `ConnectTimeout=15`,
  разнос ≥ 60 c между прогонами, без неуспешных auth; fail2ban не срабатывал.
- **Harness:** `smart_live_canary.py` **v1.6.0**
  sha256 `b0ffbb6e34ca7604e84f6b5ff7262ed3a4577b14d4da429558cfef76c20fb38e`;
  `fc_live_canary.py` **v1.5.0**
  sha256 `bc35bbb548fc3303046ce23fc43f38f792e2d8515f54ec1fc8d4b812153960e4`.
  Доставка: gzip-не требовался — base64 → heredoc → один `bash -s` на прогон;
  sha256 сверялся на сервере **до** запуска.
- **Провайдер:** 71 HTTP-вызов (5 loop + 2 Writer + 26 первая FC-попытка по капу
  + 37 финальный FC), 0 × 401/402. Точные числа — в
  `provider-followup-2026-11-27.md`.
- **Гигиена:** временные файлы (`/tmp/s12b_*`, temp-БД FC) удалены в тех же
  сеансах; `TMP=0`, диск 47 G свободно до/после, `/healthz` 200,
  `NRestarts=0`, HEAD не менялся.
- **Запись данных:** LLM-синки usage/analytics отключены (`_provider_client`),
  `chat_id=None`; FC — temp SQLite + PG read-only (`config_persisted=false`,
  `in_memory_overrides_restored=true`). В production-БД записи не было.

## Консолидация после review r1 (2026-11-27)

- **SSH:** 2 сеанса, только `SELECT`/`journalctl` (23:38:12Z и 23:39:02Z),
  `BatchMode`, `ConnectTimeout=15`, без записи и без provider-вызовов.
- **Зачем:** подтвердить/пересчитать числа, на которые указало ревью
  (`S12W-R1-F03/F07`), и назвать unresolved инциденты (F02).
- **Артефакт:** `recheck-2026-11-27.md` (команда + сырой вывод).
- **Состояние прода:** HEAD `10f389d74`, 2.58.254, `NRestarts=0`.
- **Что не менялось:** `review-r1.md`, `provider-followup-2026-11-27.md`,
  `provider-triage-2026-11-27.md`, JSON follow-up'а, продуктовый код,
  настройки, карты.
