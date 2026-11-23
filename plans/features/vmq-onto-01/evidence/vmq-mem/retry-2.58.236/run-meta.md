# Run meta — VMQ-MEM-07 retry (2.58.236 snapshot)

- **Роль:** DevOps, read-only. Один SSH-коннект, без параллельных циклов и повторов.
- **Окно (UTC):** 2026-11-23T05:56:10Z → 06:01:55Z.
- **Production:** `b81ec52aa` / 2.58.238, `/var/www/admin_bot`; health/identity не менялись.
- **Code anchor:** clone `e0cc93246` (2.58.236) — как в предыдущем retry; current 2.58.238 отличается
  только M5A/M5B (`services/experience_diagnostics.py`, `services/mca_experience_jobs.py`), retrieval не менялся.

## Команды (сокращённо)

```bash
# verify snapshot (без изменений, без нового snapshot)
stat -c %s /tmp/vmq236/snapshot-2.58.236.db
sha256sum /tmp/vmq236/snapshot-2.58.236.db
# quick_check / user_version / tables / chat count — sqlite3 mode=ro + query_only

# work copy (удалена trap-ом) + code clone 2.58.236
cp snapshot work-retry.db
git clone --shared --no-checkout /var/www/admin_bot repo-retry
git -C repo-retry checkout e0cc93246

# entities/cfg + probe
VMQ_CLONE=repo-retry VMQ_DB=work-retry.db VMQ_ENT=entities-retry.json venv/bin/python harness/entities.py
VMQ_CFG=cfg-retry.json venv/bin/python harness/cfg_probe.py
VMQ_VARIANT=deployed-2.58.236-retry VMQ_CLONE=repo-retry VMQ_DB=work-retry.db \
  VMQ_ENT=entities-retry.json VMQ_CFG=cfg-retry.json VMQ_OUT=out-retry.json \
  venv/bin/python harness/probe.py
```

Harness: `evidence/vmq-mem/harness-2026-11-15/{probe.py,entities.py,cfg_probe.py}` (локальные sha:
`probe.py c574f37c…`, `entities.py 95bb81c9…`, `cfg_probe.py 73f56bc9…`), доставлены tar.gz+base64
через stdin одного SSH-сеанса (в release-ветке отсутствуют).

## Результаты

- Snapshot: 5 230 022 656 B, sha256 `2b4b24a8…`, schema 48, 130 таблиц, чат 2 091 081, `quick_check=ok`.
- Probe rc=0; **26** `EMBED_API_FAILED` (`LLMTransportError`, `provider_unavailable`).
- `vector_leg=error`, `vector_rows=0`, `knn_ms=5156.26`, `fts_ms=1.958`, admission compatible/proven.
- Классы A1/A1P/A2/B/C/D/E/T2/T3 — без дельты к предыдущему retry.
- Никаких записей в БД/настройки; новых snapshot/LLM/Telegram/Writer не было.

## Гигиена

- `work-retry.db`, clone, entities/cfg, harness-каталог удалены trap-ом; snapshot сохранён.
- Snapshot retention: до Reviewer binding / следующего VMQ-релиза; путь/размер/sha зафиксированы.
- `progress_scope.json` / `workflow_state.md` не изменялись; VERIFIED не заявляется.
