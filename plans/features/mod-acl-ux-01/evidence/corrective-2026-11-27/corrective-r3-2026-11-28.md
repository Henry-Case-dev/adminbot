# MOD-ACL-UX-01 — корректив r3 (карточка 132–164 + возврат порогов), 2026-11-28

- **Ветка:** `fix/mod-acl-corrective-2.58.258` (та же), родитель `9c327dab2`, база — выложенный `9516c9125` (2.58.257).
- **Кандидат:** `d51b1afc588a389bfb0812c5fe745cb0339a1957`, tree `2800c90b68108551a126c44a1024b7ba3d1cebf6` (`origin` = тот же SHA, push без force).
- **Заменяет** блокирующий вывод r3: карточка возвращена в контракт **132–164**, приёмочные пороги возвращены к контракту, `tools/ui_mod_acl_m4_catalog_e2e.py` — байт-в-байт как на выложенной базе.
- **Diff:** 3 файла — `web/static/app.css` (перекомпоновка вертикали), `tests/test_mod_acl_ux_m5c_corrective_e2e.py` (пороги 131–164), `tools/ui_mod_acl_m4_catalog_e2e.py` (полный возврат к базе). Никаких `services/**`, конфигов, флагов, таблиц, эндпоинтов, версии.

## 1. Пороги возвращены к контракту (не расширены)

| Где | Было (r2, ошибочно) | Стало (r3) | Доказательство |
|---|---|---|---|
| `tools/ui_mod_acl_m4_catalog_e2e.py`, матрица карточек | `lo, hi = (131, 200) if w <= 767 else (131, 165)` + требование `mod_experience >= 178` | исходная проверка `131 <= h <= 165` для всех ширин | `git diff 9516c9125 -- tools/ui_mod_acl_m4_catalog_e2e.py` → **0 строк** (файл идентичен базе) |
| там же, R1 badge | `maxCard/maxRow <= 200` | `<= 165` | тот же diff = 0 |
| там же, D2 conflict | `maxCard/maxRow <= 200` | `<= 164` | тот же diff = 0 |
| там же, W2a | `minCard >= 131, maxCard <= 200` | `minCard >= 131, maxCard <= 165` | тот же diff = 0 |
| `tests/test_mod_acl_ux_m5c_corrective_e2e.py` | `CARD_MIN_H = 170`, `CARD_MAX_H = 215` | `CARD_MIN_H = 131`, `CARD_MAX_H = 164` (комментарий: контракт design-m3 D7 / Visual Preservation Map) | см. §3 (RED на 9c327dab2) |

Ни один другой гейт не ослаблен: hit-area ±20, «Открыть», POST-контроль и scope-сценарий остались как в r2.

## 2. Карточка снова в 132–164 — как освобождены 20 px

44-px контрол и отсутствие перекрытия текста сохранены. Внутри того же media-блока `(pointer: coarse), (max-width: 767px)` (desktop не тронут) изменена только вертикаль:

| Параметр | До (182.1) | После (161) | Δ |
|---|---|---|---|
| `.module-card` padding (верт.) | 10 + 10 | 6 + 6 | −8 |
| `.module-card` gap | 2 | 0 | −2 |
| `.module-card-body` gap (×2) | 4 | 2 | −4 |
| `.module-state` line-height | 16 | 14 | −2 |
| `.module-card-phrase` line-height | 1.333 (16) | 1.25 (15) | −2 |
| `.module-card-footer` padding-top | 2 | 0 | −2 |
| три-стейт кнопка | 44 | **44** | 0 |

Кегли не тронуты: подпись 11 px, состояние/фраза 12 px, заголовок 14 px. Контент не удалён, текст не перекрывается (подпись и строка состояния вне бокса кнопки).

**Замеры высоты карточки `article.module-card`:**

| Ширина | До (r3, кандидат 9c327dab2) | После (d51b1afc5, живой backend) | После (стенд, детерминированно) |
|---|---|---|---|
| 390×844 | **182.1** (замер Reviewer) | **161.0** | **162** |
| 320×568 | **182.1** (замер Reviewer) | **161.0** | **162** |
| 1440×900 | 162.1 | **160.8** | 161 (не менялся по правилам) |

Обе ширины и desktop — в контракте 132–164.

## 3. RED → GREEN

**RED (пороги контрактные, код `9c327dab2`):**
- `pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q` → `390px: высота карточки 182 вне 131–164`, `320px: … 182 вне 131–164` → **2 failed** (`raw/r3-red-9c327dab2-e2e.txt`).
- `tools/ui_mod_acl_m4_catalog_e2e.py` с контрактными порогами на `9c327dab2` давал бы те же высотные падения (проверено в r3 Reviewer'ом: 182.1).

**GREEN (кандидат):**
- unit `54 checks OK`;
- e2e **5 passed** (hit-area ±20, «Открыть», POST-контроль: пилюля → ≥1 POST, подпись/состояние → 0 POST, scope chat→global→chat);
- M4A tool с контрактными порогами: высотных падений нет; остаются только предсуществующие W2b-расхождения копирайта (`«уроков: 4 / implemented»` → `«на странице: 4 …»` после принятого раунда F1) и счётчик истории `3→3` — тот же набор, что на базе `5be35bcf5`.

## 4. Живые проверки (реальный backend, read-only; исправленная статика через route-перехват)

| Проверка | 1440 | 390 | 320 |
|---|---|---|---|
| высота карточки | 160.8 | **161** | **161** |
| высота кнопки tri-state | 22 (desktop, как в базе) | **44** | **44** |
| `elementFromPoint` −20/−14/0/+14/+20 | desktop — вне контракта F2 | та же кнопка `on` | та же кнопка `on` |
| центр подписи | — | **не кнопка** (`SPAN`) | **не кнопка** |
| центр строки состояния | — | **не кнопка** (`SPAN`) | **не кнопка** |
| центр «Открыть» | `OPEN` | `OPEN` | `OPEN` |
| горизонтальный скролл / console errors | 0 / 0 | 0 / 0 | 0 / 0 |
| reduced motion `.spinner` | `animationName=none`, `0s` | — | — |

**F1 scope (кратко, живой):** чат → `на странице: 100` (total ещё в полёте) → «Весь бот» → `на странице: 0 · всего в журнале: 5014` → снова чат → `на странице: 100 · всего в журнале: 559`. Чужой total (5014) в чате не появляется; 559 в global не появляется.

**0 POST при тапе по тексту** проверено на стенде (реальные клики, перехват POST): подпись → 0, строка состояния → 0, положительный контроль пилюли → 1 POST (390 и 320). На проде кликов не делали (это запись).

Скриншоты: `shots/r3-card-1440.png`, `shots/r3-card-390.png`, `shots/r3-card-320.png`.

## 5. Прогоны (кандидат)

| Набор | Результат |
|---|---|
| `tests/js/mod_acl_ux_m5c_corrective_test.js` | 54 checks OK |
| `tests/test_mod_acl_ux_m5c_corrective_e2e.py` | 5 passed |
| `tests/js/mod_acl_ux_m4_catalog_test.js` | 207 проверок OK |
| `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | 142 проверки OK |
| `tests/js/round1025_f4_module_store_test.js` | MODULE-STORE-OK |
| `pytest …m5b_shared_review.py …asap8_f5_module_truth.py` | 30 passed |
| `pytest …m4_catalog.py …m3_module_routes.py …m4_module_params.py` | 18 passed, 1 предсуществующий fail |
| `pytest test_webapp_js_unit.py` | 41 passed, 7 предсуществующих fail |

**Предсуществующие (те же node id на базе):** `mod_acl_ux_m4a_w2b_history_test.js` → `B3 не-админ: ни одного запроса к oversight API`; `m4_module_params::test_js_fixture_matches_live_contract`; `routing_and_scope_guard`, `round1024_image_key`, `hotfix7/8/9/10`, `f7_permsoc_local`.

## 6. Ограничения

1. Деплоя не было; живые проверки — исправленная статика + production API через route-перехват.
2. По проду не кликали; безопасность «тап по тексту не пишет» доказана на стенде.
3. 1440-кнопка tri-state осталась 22 px (desktop, как в базе) — F2 касался coarse/mobile; контракт карточки на desktop соблюдён (160.8).
4. Значения total на проде дрейфуют (559/5014 в этом прогоне) — метрика живая; в e2e используются стаб-значения 544/4899 как детерминированные.

## 7. Воспроизведение

```bash
git checkout fix/mod-acl-corrective-2.58.258
node tests/js/mod_acl_ux_m5c_corrective_test.js           # 54 checks OK
pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q     # 5 passed
git diff 9516c9125 -- tools/ui_mod_acl_m4_catalog_e2e.py  # пусто (пороги = база)
# RED: git checkout 9c327dab2 -- web/static/app.css && pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q
```

Манифест sha256 — `sha256.txt`.
