# Run meta — VMQ-MEM-07 re-measure (2.58.236)

- **Роль:** DevOps, read-only. Положительных записей в live DB/настройки/ACL нет; unit не перезапускался.
- **SSH:** 2 последовательных коннекта (recon 17:02:21Z; основной 17:03:55–17:10:16Z); без параллельных
  сессий и неуспешных auth, fail2ban не срабатывал.
- **Preflight:** HEAD `e0cc93246…`, 2.58.236, `/healthz` 200, `NRestarts=0`, 1 `bot.py`,
  `local_database.db` 5 229 985 792 B (WAL 12 726 712 B), `/tmp` avail 62 094 168 064 B,
  venv: `sqlite_vec=True`, `aiosqlite=True`.

## 1. Snapshot

```bash
# backup API, read-only source
sqlite3.connect("file:/var/www/admin_bot/local_database.db?mode=ro", uri=True)
PRAGMA query_only=ON
src.backup(dst)  # dst=/tmp/vmq236/snapshot-2.58.236.db, 14.3 s
```

- **Путь:** `/tmp/vmq236/snapshot-2.58.236.db` (production)
- **Размер:** 5 230 022 656 B · **sha256** `2b4b24a8f837365e82e451898e67585b525d9c072e24eabdf1b121a45c2f7336`
- `quick_check=ok`, `user_version=48`, 130 таблиц, `smart_messages` 2 104 878 (чат 2 091 081),
  vec0-таблицы: `smart_archive`, `graph_facts_vec`, `graph_facts_vec_g1`, `smart_archive_g1`.
- Snapshot не мутировался прогоном: harness работал на копии `work.db` (удалена trap-ом).

**Retention:** snapshot сохраняется до независимого Reviewer binding. Удалить при следующем VMQ-релизе
или после binding (событие: «Reviewer bound / next VMQ release»); путь и sha записаны здесь. `/tmp`
эфемерен — при потере snapshot воспроизводим тем же backup API (source 2.58.236, sha сверяется).

## 2. Harness и код

| Компонент | Значение |
|---|---|
| Harness | `plans/features/vmq-onto-01/evidence/vmq-mem/harness-2026-11-15/probe.py` |
| sha256 | `c574f37c6423ca59b4e849fbcbf727add14f96990d18ffc24e63ed1f726257a7` |
| `entities.py` | `95bb81c97d2a242ef1b12b1ec36827e2ad9d1e4e804fdcfe34c5b24609133aab` |
| `cfg_probe.py` | `73f56bc9694b73253ad5e3ec8bf0f264adef6269fdf5bbca7f78bb89bffe7312` |
| Доставка | harness отсутствует в release-ветке → tar.gz (14 352 B) + base64 через stdin одного SSH-сеанса |
| Code anchor | clone `/var/www/admin_bot` @ **`e0cc93246`** (`git clone --shared`, checkout exact SHA) |
| Python | 3.12.3, production venv |

## 3. Точные команды

```bash
# entities (P1/E1, server-side only)
VMQ_CLONE=/tmp/vmq236/repo VMQ_DB=/tmp/vmq236/work.db VMQ_ENT=/tmp/vmq236/entities.json \
  venv/bin/python /tmp/vmq236/harness/entities.py
# effective config (PG SELECT only)
VMQ_CFG=/tmp/vmq236/cfg.json venv/bin/python /tmp/vmq236/harness/cfg_probe.py
# probe (9 классов + profile + dig + relations)
VMQ_VARIANT=deployed-2.58.236 VMQ_CLONE=/tmp/vmq236/repo VMQ_DB=/tmp/vmq236/work.db \
  VMQ_ENT=/tmp/vmq236/entities.json VMQ_CFG=/tmp/vmq236/cfg.json VMQ_OUT=/tmp/vmq236/out.json \
  venv/bin/python /tmp/vmq236/harness/probe.py
```

Exit: entities rc=0, cfg rc=0, **probe rc=0**, out.json 198 044 B.

## 4. Effective config (cfg_probe, PG read-only)

`flags.graph_rag_enabled=true`, `flags.chat_rag_rerank_enabled=true`, `limits.graph_rag_facts_limit=10`,
`limits.graph_rag_context_max_chars=2000`, `limits.chat_episode_max_count=2`,
`limits.chat_episode_max_messages=40`, `limits.chat_episode_gap_seconds=300`,
`limits.dig_max_snippets=15`, `limits.dig_max_symbols=5000`, `limits.chat_rag_dedup_overlap_ratio=0.8`.

## 5. Vector leg: факты и причина

- `vec={"ok":true,"available":true,"dim":3072}`.
- `period_fill.vector_admission={"state":"compatible","class":"ADMITTED_COMPATIBLE","admitted":true,"proven":true}`.
- `period_fill.vector_leg="error"`, `vector_rows=0`, `knn_ms=4647.31`, `fts_ms=6.012`,
  `vector_unavailable=1`, `vector_unavailable_reason="error"`.
- В журнале прогона: 5× `EMBED_API_FAILED | component=embeddings | stage=embed_api |
  error_json={"type":"LLMTransportError"} | reason_code=provider_unavailable`.
- Вывод: совместимость vec0 подтверждена; KNN не дал строк из-за недоступности embedding-провайдера.

## 6. Ограничения и гигиена

1. Embedding-провайдер недоступен в окне (`provider_unavailable`) — KNN `error`, rows 0; это внешнее
   состояние, не подмена FTS-фолбэком (FTS-нога `fts_ms` и её счётчики записаны отдельно).
2. L1/Writer/Telegram не запускались: LLM-путь намеренно не задействован.
3. `entities.json`/`cfg.json`/clone/`work.db` удалены trap-ом; `out.json` перенесён в evidence (raw).
4. Персональные данные: harness сам анонимизирует участника в `P1`, событие в `E1`; `raw.json` проверен
   на `@`-handles/секреты (0). Chat id — целевой публичный идентификатор чата, не персональные данные.
5. `progress_scope.json` / `workflow_state.md` не изменялись; VERIFIED не заявляется.
