# Raw evidence — D1 re-review (tip b34cd21d1)

Все команды выполнялись Reviewer-сессией 2026-11-28. Рабочие деревья:
* `W_BASE` = `WorkspaceData/worktrees/c742e4de9e92c489/rev-d1-base-5a258b7707f9-c28f1c84` (detached `1defb4e05`)
* `W_TIP`  = `WorkspaceData/worktrees/c742e4de9e92c489/rev-d1-cand-1e7a0842de5a-7dc154ac` (detached `b34cd21d1`)

## 1. Идентичность и изоляция

```
$ git rev-parse HEAD
b34cd21d184f28a0442eee21904eb9f8d4f69c11
$ git rev-parse b34cd21d1^{tree}
f54b02240231e071c0ad2b609c1963590cb3df92
$ git status --porcelain
(пусто)

$ git diff --stat c92307c2e..b34cd21d1 -- services tests
(пусто)

$ git log --oneline 1defb4e05..b34cd21d1
b34cd21d1 docs(vmq): D1 evidence - cause, RED/GREEN on base 1defb4e05, 3 mutations, regression sweep
68b1a9802 docs(vmq): D1 builder verification - RED/GREEN, 3 mutations, base comparison
c92307c2e fix(vmq): keep accepted period-fill row when profile is bot-origin only (D1)

$ git diff --numstat 1defb4e05..tip
12      2       services/direct_chat_service.py
67      0       tests/test_vmq_mem_slice_d.py
124     0       plans/features/vmq-onto-01/evidence/vmq-mem/d1-period-fill-2026-11-28/builder-verification.md
(+ evidence-файлы коммита b34cd21d1)

$ git diff --name-only 1defb4e05..tip
plans/features/vmq-onto-01/evidence/vmq-mem/d1-period-fill-2026-11-28/*  (15 файлов)
services/direct_chat_service.py
tests/test_vmq_mem_slice_d.py

$ git diff 1defb4e05..HEAD --stat -- services/mca_retrieval_context.py
(пусто)

$ git grep -n "MUTATION" b34cd21d1 -- services
(пусто)

$ Get-FileHash services\direct_chat_service.py
389AAE2DE05F7721C7086A436AE1F9EC72A1667E24172BE4C3B40933F0CEFCA8
$ Get-FileHash tests\test_vmq_mem_slice_d.py
B42048BB560C12EC47CCCF9E27D0EC8113CA5690CFC9015FD162EBCA4F173440
$ Get-FileHash services\mca_retrieval_context.py
CAECBBA941DE2FB06862D6E281281A50CACAD61D08C7B4F51E64962A9CE917F4   (== base)
$ Get-FileHash services\direct_chat_service.py  (W_BASE, 1defb4e05)
C1D2480259234A5D6E54CCAC5361CD072429A4BB9E556BE73FB1F063CD4E7D5F
```

## 2. Diff продукта (единственное изменение)

```
@@ -18225,10 +18225,20 @@ def _rag_append_profile_rows
         bound = any(row.get("subject_role") or row.get("authored_by_subject")
                     for row in profile_rows)
-        if allow_replace and bound:
+        # D1 (VMQ-MEM-07 five-class 2026-11-28): origin-отбор идёт ПЕРВЫМ. ...
+        admissible = [row for row in profile_rows
+                      if not _prov.is_self_referential_origin(
+                          row.get("origin"))]
+        if allow_replace and bound and admissible:
             rows = [row for row in rows
                     if not (isinstance(row, dict) and row.get("period_fill"))]
-        return self._rag_append_period_rows(rows, profile_rows, limit)
+        return self._rag_append_period_rows(rows, admissible, limit)
```

## 3. RED / GREEN

```
[W_BASE, 1defb4e05, тест-файл кандидата скопирован]
$ python -m pytest tests/test_vmq_mem_slice_d.py -k "bot_origin_profile or admissible_profile or subject_material_replaces_generic" -q
>       assert old in out, "принятая строка старшего периода потеряна"
E       AssertionError: принятая строка старшего периода потеряна
tests\test_vmq_mem_slice_d.py:1046: AssertionError
FAILED tests/test_vmq_mem_slice_d.py::TestSubjectHalf::test_bot_origin_profile_keeps_accepted_old_period_row
1 failed, 2 passed, 40 deselected in 9.51s

[W_TIP, b34cd21d1]
$ python -m pytest tests/test_vmq_mem_slice_d.py -k "bot_origin_profile or admissible_profile or subject_material_replaces_generic" -q
3 passed, 40 deselected in 5.97s
```

## 4. Мутации на tip

```
=== mutation a (прежний порядок: `if allow_replace and bound:` + profile_rows)
FAILED tests/test_vmq_mem_slice_d.py::TestSubjectHalf::test_bot_origin_profile_keeps_accepted_old_period_row
tests\test_vmq_mem_slice_d.py:1046: AssertionError
1 failed, 2 passed, 40 deselected in 6.81s

=== mutation b (снят guard allow_replace: `if bound and admissible:`)
FAILED tests/test_vmq_mem_slice_d.py::TestSubjectHalf::test_subject_material_replaces_generic_period_row
tests\test_vmq_mem_slice_d.py:1000: AssertionError  (assert generic in out2)
1 failed, 2 passed, 40 deselected in 7.24s

=== restore
$ git status --porcelain
(пусто)
$ Get-FileHash services\direct_chat_service.py
389AAE2DE05F7721C7086A436AE1F9EC72A1667E24172BE4C3B40933F0CEFCA8
```

## 5. Регрессионный прогон (29 модулей, 654 теста)

```
[W_TIP, b34cd21d1]
FAILED tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year
E       AssertionError: assert 4 <= 2
1 failed, 653 passed in 84.80s (0:01:24)

[W_TIP, 68b1a9802 — тот же код]
1 failed, 653 passed in 145.33s (0:02:25)

[W_BASE, 1defb4e05 + тест-файл кандидата]
FAILED tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year
FAILED tests/test_vmq_mem_slice_d.py::TestSubjectHalf::test_bot_origin_profile_keeps_accepted_old_period_row
2 failed, 652 passed in 148.32s (0:02:28)

[дополнительно: tests/test_mem_time_profile.py]
tip  : 13 passed in 6.58s
base : 13 passed in 6.65s
```

## 6. Probe (мой собственный, stub-БД) — base vs tip

```
SAME  a_bot_only_no_old
DIFF  a_bot_only_with_old
   base: [9100..9107]
   cand: [9100..9107, 5567]
DIFF  a3_bot_only_two_profiles
   base: [9100..9107]
   cand: [9100..9107, 5567]
SAME  b_admissible_with_old        (base [9100..9107, 5001])
SAME  c_no_replace_with_old        (base [9100..9107, 5567, 5001])
SAME  c2_no_replace_bot_only
SAME  d_two_old_one_slot           (base [9100,9101,9102,5001])
SAME  e_empty_profile
SAME  e2_none_profile
SAME  e3_no_subject_name
SAME  f_full_no_replace
SAME  g_authored_bound
```

Остаточный случай F2 (probe h, tip):
```
{"case": "h_duplicate_admissible", "ids": [9100..9107], "old_kept": false, "period_fill": []}
```

## 7. Evidence-каталог Builder-а

```
index.md                                       4fcd87d18fe675a98324c975c9985a8f290a15f85cd0caace2f43af67f45e853  (заявлен 4fcd87d1…)
builder-verification.md                        742f76272be551fc31bae7c038db0174d503d1e0748061192359af6e042ab65a
red-base-1defb4e05.txt   -> FAILED test_bot_origin_profile_keeps_accepted_old_period_row; 1 failed, 42 deselected
green-fix-c92307c2e.txt  -> 2 passed, 41 deselected
run-vmq.txt              -> 1 failed, 317 passed
run-unified.txt          -> 3 failed, 737 passed
probe-fix-c92307c2e.txt  -> bot_direct_reply: lost=[], len=10 | chat_history: lost=[5567,30709], added=[11,12]
sha256.txt: 13/13 строк воспроизведены Get-FileHash, расхождений нет
```

## 8. Погрешности/несоответствия в evidence (не блокирующие)

* `index.md` §0: `direct_chat_service.py` (+11/−2); фактически **+12/−2**.
* `index.md` §0 указывает tip `68b1a9802`; финальный tip — `b34cd21d1` (код тот же, diff `c92307c2e..b34cd21d1 -- services tests` пуст).
