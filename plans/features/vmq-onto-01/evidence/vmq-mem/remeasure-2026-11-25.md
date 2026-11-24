# VMQ-MEM RC1–RC7 — повторный замер на актуальном окружении (2026-11-25)

Роль: measurement-only. Продуктовый код, deploy, settings, LLM-сообщения, Telegram и запись в production не выполнялись. Все чтения БД — `mode=ro&immutable=1` + `PRAGMA query_only=ON`; на production создавалась только временная read-only копия БД, удалённая после переноса (см. §7). Статусы строк не связывались.

- **Production:** 2.58.241 @ `3f42cfdd1f7ed26393ba7b793e86efe7b6f73a4c`; `/healthz` → 200 `{"status":"ok","version":"2.58.241"}` (recon `2026-11-24T12:29:16Z`), SQLite `user_version=48`, 130 tables, live DB 5 883 670 528 B. Локальный HEAD мастера на момент замера (`ec33c1e45`) — docs-only.
- **Snapshot:** `snapshot-2.58.241.db` 5 883 715 584 B, sha256 `40dd549b53180c72f860c38f6c68cce478d74c713e3d4901b680cae160bc0c0e`, `quick_check=ok`, schema 48, 130 tables; создан на prod из `file:/var/www/admin_bot/local_database.db?mode=ro` через `sqlite3.Connection.backup(pages=4096)` (VACUUM INTO на read-only отвергнут: `attempt to write a readonly database`; runbook допускает `.backup`). Перенос `scp -C`; после перезапуска сессии остаток дописан одним SSH-стримом `tail -c +N`, полный локальный SHA равен удалённому, размер совпал.
- **Данные snapshot:** `mca_stories=265`, `mca_story_episode_links=265`, `mca_story_legacy_links=0`, `lore_stories=16`, `graph_facts=39 286`, `graph_facts_vec=39 399` (`vec_length=3072`), `smart_messages=2 110 509`; активная генерация `graph_facts_vec` gen1, `gemini-embedding-001`, dims 3072, `active`.
- **Embedding-окружение:** NanoGPT primary + 2 Google fallback, `gemini-embedding-001`, 3072 (hot). Current-SHA postdeploy proof (`embed-identity-compat/evidence/release-2.58.241/deploy-2.58.241.md`): все три ноги HTTP 200, `credentials_used=['primary']`, write `fact_id=40077` (3072), semantic KNN rank 1, cosine **0.819402**; VMQ-ENV (`vmq-env/verify-2026-11-24.md`) — rank 1, cosine 0.798792. Новых embedding-вызовов не делалось: RC-приёмка идёт по FTS/DB-путям, запись запрещена; активная генерация и 39 399 vec-строк подтверждены read-only, поэтому `compat_not_proven`/`vector_rows=0`/apinet больше не применимы.

## 1. Метод
- Для каждого RC взят **его bound candidate**; `git rev-parse HEAD` = заявленный SHA, worktree чистый (`dirty=0`).
- Прогонялись **существующие committed probes** (`rc1/snapshot_probe.py`, `rc2_probe.py`, `rc3_probe.py`, `rc4_probe.py`, `rc5a_probe.py`, `rc6a_probe.py`, `rc7_probe.py`) с заменой только констант SNAP/OUT/WT; логика не менялась. Плюс bounded driver для RFL-4: реальный `DirectChatService._build_old_episodes` на snapshot (без текста в выводе).
- «Текущая среда» проверена дважды: (1) каждый bound candidate на текущих данных; (2) **measurement-only merge** `3f42cfdd1 + 7ded3e68a + a5fee8c7d` = `51f60a3c6` (detached, без ветки/релиза) — код RC поверх 2.58.241.
- Команды (redacted): `ssh -i <key> root@192.255.209.205` → read-only backup; `scp -C … snapshot-2.58.241.db`; `python <probe>.py` из worktree на SHA; `python -m pytest <7 RC test files> -q`.
- Прогоны: 16/16 `rc=0`, `dirty=0`; per-RC и combined совпали по позициям/годам/counts (RC2 p50 128.9 vs 123.9 ms — разброс). Focused: **31 passed** на combined (`8.08 s`).

## 2. Per-RC verdicts
| RC | Приёмка (контракт §3–5) | Свежий замер (snapshot 2.58.241) | Вердикт |
|---|---|---|---|
| **RC1** | все active legacy 5–16 в top-200; rejected 3/4 нет; before теряет 5–8 | before: 200/194 new/legacy **11–16** (5–8 потеряны); after: 200/188 new/legacy **5–16**; 3/4 нет; pass 4/4 | **PROVEN** |
| **RC2** | 60823 (2025-04) в top8/16; декабрь не вытесняет; 2024/2026 вне окна; latency ≤+400 ms | old `order=time`: 2674.5 ms, target **отсутствует**, декабрьские 620877…; new rank 128.7/128.9/130.5 ms, target **позиция 2**, top8/16, years {2025}; service `_build_old_episodes` 1624.1 ms, `<Old_Episode>` содержит target, 2 span 2025, order=`rank` | **PROVEN** (RFL-4 закрыт) |
| **RC3** | 0 фактов вне 2025; target/anchor; «2025:2 + 2026:10» не воспроизводится; capacity не quota | explicit 12 rows **{2025:12}**, out-of-year dropped **11/11**, fallback=0, `breadth_cap=11`, `period_message_candidates=12` (`fact_only_consumer`); current 12 rows **{2026:12}**; 1835.0 ms | **PROVEN** |
| **RC4** | «шизах» находит 103, не 2; 2023–2025 достижимы; 2026 не подменяет старую; год-токены вне FTS | «шизах» **2 → 156** (103 был snapshot-specific); shared≥2 **1→5** (pool 32), **1→8** (pool 64); принят старый факт **2024:1** (id 3775) + 2026:4; `2025`/`году` удалены; explicit 32/32 = 2025 | **PROVEN** |
| **RC5a** | producer-only: новые персональные subject_ref-факты не world; существующие 598/6810 — **RC5b** | unit 3/3 passed (сегодня); existing confirmed 36 423, subject_ref 9 179, world **9 079**, Леха 649/**636** world; non-world = **13** (как и было), роста нет — фикс не задеплоен; `no_rewrite_path=true` | **PROVEN (unit)**; C-data = **GENUINELY-MISSING (RC5b)** |
| **RC6a** | C2: `facts_meta`/years/source_ref в envelope, alias-canon links ≥1; E2 alias-проба; E1 исключён | exact facts 7/meta 7, order=true, years {2026:7}, refs 7, tg 6, links 0 (нет exact-node — measurement-consistent); alias `леха вдовин`: **links 20**; pass 4/5 (false — только exact-node) | **PROVEN (C2/E2)**; E (Диана 2023–2025) = **GENUINELY-MISSING (E1 deferred)** |
| **RC7** | narrowed: new-story bridge по links/keys → canonical anchors; legacy 5–16 — RFL-7 | 16 sampled → **6 stories with anchors, 8 anchors** (msg 8, tg 0), per-story ≤2, absent пусто, legacy_links 0, canonical; 263 stories/263 links/263 keys в целевом чате (265 всего); sha до/после равны | **PROVEN (narrowed B2)**; legacy 14-lore anchors = **GENUINELY-MISSING (RFL-7)** |

Combined 2.58.241+RC1..RC7: RC1 200/194/11–16 → 200/188/5–16; RC2 p50 123.9 ms, позиция 2, 6 сообщений; service 1688.1 ms, target/2 spans; RC3 12×2025, dropped 11/11, cap 11, current 12×2026; RC4 2→156, shared 1→5/1→8, 2024:1; RC5a 36423/9179/9079/649/636; RC6a 7/7/2026/7refs/20 alias links; RC7 6/8 anchors, 263/263/0. Значимых отличий от per-RC нет (RC2 latency — разброс; остальное идентично).

## 3. Классификация прежнего evidence
- **(a) уже валидно:** focused unit-доказательства (сегодня 10+2+2+6+3+3+5 = 31 passed) и сами harness'ы — контрольный прогон на 2.58.225 воспроизвёл committed числа (RC1 200/192/9–16→200/188/5–16; RC2 pos 2; RC4 103; RC6a 7/20; RC7 212/8).
- **(b) инвалидировано только старым snapshot/провайдером:** все snapshot-level before/after RC1–RC7; перезамер выполнен на 2.58.241. RC-пути FTS/DB-only — сбой apinet их не затрагивал; `compat_not_proven` снят активной генерацией.
- **(c) реально отсутствует:** RC5a C-data (RC5b read-path/backfill); RC7 legacy 5–16 anchors (нужен mapping/DDL/решение по данным); RC6 E1/Диана (deferred); production Writer/Telegram и p95 Writer-блока; полный VMQ-MEM-07 whole-row re-measure с KNN (не RC1–RC7, отдельный прогон).

## 4. Что требует изменения кода (не реализовано)
- Для приёмки RC1–RC7 **изменения кода не требуются**: все механизмы прошли и на bound candidates, и на merge поверх 2.58.241.
- Для релиза (release-prep): собрать **combined release branch** от `3f42cfdd1` (RC1 + RC2..RC7). `git merge-tree` и фактический merge чистые, 31 focused test зелёные; нужны независимый delta review, dependency closure VMQ-M2/O-04 и deploy-gate. После сборки ветки приёмку прогнать на ней (ожидаемы те же числа).
- PM/map-гигиена (docs-only): имена тестов в карте (`rc5_subject_provenance`, `rc6_persona_card`, `rc7_episode_bridge`) ≠ фактические (`rc5a_fact_durability`, `rc6a_persona_card`, `rc7_story_bridge`); в acceptance RC5a включена C-data (RC5b), в RC6a — E (E1 исключён); литералы 103/10/12/598/6810 snapshot-specific и не должны быть pass-порогом.

## 5. Ограничения
- RC-приёмка не использует KNN; семантика окружения подтверждена current-SHA postdeploy evidence, а не новым embedding-вызовом (запись запрещена).
- Нет LLM/Telegram/Writer; latency локальная (p50 129 ms), не production p95; cap +400 ms выполнен.
- Bound candidates основаны на 2.58.238; в 2.58.239–241 те же файлы менялись (unified-reply/EMBED-SIMPLIFY). Measurement-merge чистый, но релизный код должен быть собран и отревьюен отдельно.
- Точные counts data-dependent; hardcoded pass-литералы старых probes не использовались как критерий — оценивались существенные условия.

## 6. Воспроизведение
```text
ssh -i <key> root@192.255.209.205   # read-only backup -> /tmp/vmq-rc-20261125/
scp -C -i <key> root@<host>:/tmp/vmq-rc-20261125/snapshot-2.58.241.db <WorkspaceData>/accept/vmq-rc-remeasure-2026-11-25/
python <probe>.py                  # worktree на SHA RC; SNAP/OUT/WT заменены, логика committed
python -m pytest tests/test_vmq_mem_rc{1,2,3,4,5a,6a,7}_*.py -q
```

## 7. Гигиена
- Production: snapshot удалён, `ABSENT`, каталог `/tmp/vmq-rc-20261125` удалён, `df /tmp` = 51G avail; размер/хеш перед удалением совпали с локальными (`5 883 715 584` / `40dd549b…`).
- Локально: snapshot (5.9 GB) удалён, `absent=true`, свободно 152 GB; temp-probes/скрипты удалены; measurement worktree удалён; run/unit закрыты (`cleanup_complete=true`).
- SSH: один bounded window `12:29–13:05Z`, 6 одиночных логинов (включая восстановление после перезапуска сессии), auth-фейлов 0, ретраев нет.
- Секретов, текстов сообщений/фактов и персональных данных в артефакте нет.

