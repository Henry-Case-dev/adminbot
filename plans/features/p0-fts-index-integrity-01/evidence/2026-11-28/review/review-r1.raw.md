# RAW-лог независимого ревью P0-FTS-INDEX-INTEGRITY-01 (2026-11-28)

## git (worktree fix-fts-index-integrity)
791d2eba9 docs(fts): builder evidence ...
d48c4f4de fix(fts): sync graph_facts external-content FTS on replace/delete + idempotent check/repair
1defb4e05 chore(release): 2.58.259 combined assembly evidence - FCT-S3 + VMQ P-OLDROW
--- после уточнения объекта ---
afaac3e58 docs(fts): full mutation-path audit, portrait-insert RED/GREEN, runs and DevOps addendum
954a9734e fix(fts): index newly inserted dossier portraits in graph_facts_fts
791d2eba9 docs(fts): builder evidence ...
d48c4f4de fix(fts): sync graph_facts external-content FTS on replace/delete + idempotent check/repair
1defb4e05 (base)
HEAD=afaac3e5845c3c6f96c9d7b10a03e0e81da147ee; git status --porcelain -> (пусто)
git cat-file -p afaac3e58 -> tree 9e2bcc1287fac15286f5bfd06ee3c8f6d42a5754; parent 954a9734e...
git cat-file -p 954a9734e -> tree 0051765cedd007e280fd670ebc85b796c8887a6e; parent 791d2eba9...
merge-base --is-ancestor d48c4f4de afaac3e58 -> True

## diff 1defb4e05..afaac3e58 (name-status)
M manage.py
A plans/features/p0-fts-index-integrity-01/evidence/2026-11-28/audit-followup.md
A plans/features/p0-fts-index-integrity-01/evidence/builder-2026-11-28.md
M services/database.py
M services/dossier_rebuild_jobs.py
M services/memory_rebuild.py
A tests/test_fts_index_integrity_floor.py

## DDL в диффе (grep CREATE/ALTER/DROP TABLE/CREATE INDEX/user_version) -> (нет строк)

## evidence sha256
BCF933D10D74B2FE09D0CF114C21BE296D1B885CDC82D2BF665B9AF443D0A63A  audit-followup.md
232952886021216CA2AC17F4AAB907714335FEE147A8006B571FDF907152DA35  builder-2026-11-28.md

## GREEN финал (afaac3e58), python .venv 3.12.0 / sqlite 3.42.0
pytest tests/test_fts_index_integrity_floor.py -q
7 passed in 9.30s

## RED база (1defb4e05, тесты кандидата)
pytest tests/test_fts_index_integrity_floor.py -q
assert 2 == 1                                   (docsize == facts)
assert [1] == []                                (stale MATCH)
assert 1 == 0                                   (portrait: facts == docsize == 1)
ImportError: cannot import name 'inspect_graph_facts_fts' from 'services.memory_rebuild'
ImportError: cannot import name 'inspect_graph_facts_fts' from 'services.memory_rebuild'
argparse.ArgumentError: argument <подкоманда>: invalid choice: 'fts-check'
6 failed, 1 passed in 6.07s

## Регрессия: 25 файлов, одинаковый набор
BASE  1defb4e05 : 6 failed, 1169 passed in 159.68s
CAND   afaac3e58: 1175 passed in 170.58s
BASE: 6 failed = ровно tests/test_fts_index_integrity_floor.py (RED выше)

## Профиль Builder'а (6 файлов)
301 passed, 1 warning in 53.12s

## dossier/cleanup/rebuild/commands (5 файлов)
210 passed, 1 warning in 35.27s

## 4 файла вместе (timeout-claim)
pytest tests/test_graphrag_database.py tests/test_graph_facts_origin_v9.py tests/test_history_graph_worker.py tests/test_graphrag_memory.py -q
306 passed in 47.85s      (pytest-timeout НЕ воспроизведён; pytest.ini: timeout=60, timeout_method=thread)

## Два предсуществующих red (одинаково база/кандидат)
tests/test_asap5_graphrag_recovery.py::test_warning_coalesced_not_repeated -> assert 2 == 1
tests/test_graphrag_rebuild_asap32.py::test_not_serviceable_warning_coalesced -> assert 2 == 1 / len(warnings) == 1
2 failed in 5.74s (cand2), 2 failed (base, те же assert)

## probes_r3.py (финал afaac3e58) — реальный вывод
[PASS] P1_repeat_restore_idempotent | returned=2,2,2 counts=(2, 2, 0, 0),(2, 2, 0, 0),(2, 2, 0, 0) match_beta=[800001],[800001],[800001]
[PASS] P2_delete_after_repair | rebuilt=True pre=[1] post=[] counts=(0, 0, 0, 0)
[PASS] P3_repair_noop_healthy_db | rebuilt=False before_ok=True hash_equal=True
[PASS] P4_unique_conflict_no_orphan | restored=1 counts=(2, 2, 0, 0) zeta=[700007] eta=[2]
[PASS] P5_atomicity_content_failure | raised=IntegrityError counts=(1, 1, 0, 0)
[PASS] P6_atomicity_fts_failure | raised=RuntimeError counts=(1, 1, 0, 0) old_match=[1] new_match=[]
[FAIL] P7_readonly_skips_write_reports_honestly | ... side_files=['p7.db-shm','p7.db-wal']   <- артефакт моей проверки (WAL создан писателем до), перепроверено в P7b
[PASS] P8_readonly_healthy_ok | ok=True facts=1 docsize=1 db_integrity=ok
[PASS] P9_missing_db_no_create | rc=1 created=False
[PASS] P10_portrait_insert_indexed | applied=1 counts=(1, 1, 0, 0) match_morning=[1] inspect_ok=True
[PASS] P13_repeat_activation_no_fts_duplicate | applied=0 counts=(1, 1, 0, 0)
[PASS] P14_portrait_replace_no_stale_tokens | applied=1 counts=(1, 1, 0, 0) coffee=[] evening=[1]
[PASS] P15_delete_generated_facts_consistent | deleted=1 counts=(0, 0, 0, 0) match=[]
[FAIL] P16_purge_expired_consistent | purged=0 counts=(2, 2, 0, 0)   <- премиса probe неверна (last_confirmed_at=now -> защита), перепроверено в P16b
[FAIL] P17_inspect_without_fts_tables | raised OperationalError: no such table: graph_facts_fts
[PASS] P11_token_divergence_matching_counts_UNDETECTED_declared_limitation | inspect_ok=True fts_integrity=ok pragma='ok' rebuilt=False match_omega=[] match_tampered=[1]
[PASS] P12_prod_shape_before | facts=500 docsize=520 orphan=20 missing=0 fts_integrity=ok db_integrity='ok'
[PASS] P12_prod_shape_after_repair | ok=True facts=500 docsize=500 orphan=0 missing=0 db_integrity=ok
[PASS] P12_prod_shape_facts_untouched_and_idempotent | count/maxid/sumlen 500/500/13890 -> 500/500/13890 second_rebuilt=False
SUMMARY: 16 pass / 19 probes   (2 FAIL — дефекты моих проверок, перепроверены в r4; 1 FAIL — P17)

## probes_r4.py (финал)
[PASS] P7b_readonly_check_leaves_files_untouched | files_equal=True names=['p7b.db'] fts_integrity=skipped_readonly orphan=1
[PASS] P16b_purge_expired_consistent | purged=1 counts=(1, 1, 0, 0) sigma=[] tau=[2]
[PASS] P18_clear_direct_dialogue_consistent | cleared=1 counts=(0, 0, 0, 0) match=[]
[PASS] P19_forget_direct_facts_consistent | forgotten=1 counts=(0, 0, 0, 0) match=[]
[PASS] P20_forget_memory_facts_consistent | forgotten=1 counts=(0, 0, 0, 0) match=[]
[FAIL] P21_purge_unconfirmed_consistent | purged=0 counts=(1, 1, 0, 0)  <- премиса probe неверна (now_ts в прошлом), перепроверено отдельно: PASS purged=1 facts=0 docsize=0 match=[]
SUMMARY: 5 pass / 6 probes

## probes_r5.py / r6.py (финал)
[PASS] P22_chained_unique_churn | returned=2 counts=(2,2,0,0) match_unique=[2] match_fresh=[1] rows=[(1, 'fresh Y text'), (2, 'unique X text')]
[PASS] P23_duplicate_ids_last_wins | returned=2 facts=1 docsize=1 match_first=[] match_second=[5]
PASS | upsert_generated_dossier text-update | id=1->1 counts1=(1,1) match_radios=[1] counts2=(1,1) old=[] new=[1]

## Первый проход (d48c4f4de) — отличия
- GREEN на чистом экспорте d48c4f4de: 6 passed (Builder: 6 passed — совпало).
- P10 (portrait) на d48c4f4de: FAIL — facts=1, docsize=0, missing=1, match_morning=[], inspect_ok=False.
  => на промежуточном коммите оставался второй путь утечки.
- Остальные probes (P1-P9, P11-P12) — те же результаты, что на финале.

## Observer / ограничения
- Всё на временных БД; production не изменялся.
- Рабочее дерево на финале чистое (afaac3e58), правок ревьюером не вносилось.
