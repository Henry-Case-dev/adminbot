# Delta review record — 2.58.211 (MOD-ACL-UX-01 M4A W2a)

Запись PM о переданном вердикте, 17.11.2026. Это **не** текст ревьюера и не замена ревью: в
репозитории нет отдельного файла независимого ревьюера по 2.58.211. Источник вердикта — передача
Оркестратора и запись `plans/workflow_state.md` (строки Review/Deployment: «The W2a review **Approved**
`db7c16b5` for 2.58.211 release preparation with no blocking defects…», «The 2.58.211 delta review
**Approved for deploy** exact `9de44231` (content `1e41afd5`)…»). Запись сохраняет происхождение и не
приписывает себе авторство проверки.

## 1. Вердикты

- Release: `9de44231cd773951fb53670bf94cb626ffd7c1bb` (content `1e41afd5`), 2.58.211, ветка
  `release/mod-acl-w2a-2.58.211`; база/откат `4f8d7007efc4e6546f390f5fef147e8fbd2e8f86` (2.58.210).
- W2a candidate `db7c16b5` (base `4f8d7007`, 7 файлов, +1379/−27) — **Approved** независимым
  Reviewer'ом: defaults, scoped tab memory, keyboard и freshness проходят в реальном Chromium;
  свежесть карточки равна свежести страницы; `observed_at` нигде не выводится как активность;
  backend/ACL/M2.1 файлы не менялись.
- Точный `9de44231` — **Independent delta review Approved for deploy**: W2a-блобы не менялись после
  approval, test-gap `f5168def` дискриминирующий, bump/инварианты/manifest/rollback корректны.

## 2. Что вердикт не содержит

- Ревьюер **не записывал** `approved_postrelease_wait`; отсрочка live-наблюдений этим вердиктом не
  одобрена.
- Вердикт не является приёмкой живого Telegram Mini App: Browser Use (CDP и in-app) был недоступен,
  локальный Chromium получал `ECONNRESET` на `/web/*` при успешном curl — живой TMA не проверялся.
- Вердикт не закрывает живые permissions (`MAC-S2-84`, W3/`MAC-S10-16`) и не повышает строки, которых
  не было в W2a.

## 3. Non-blocking notes из вердикта

- F1: W2a RED/verification/screenshots были untracked — закрыто коммитом `6754abe3` (planning line).
- F2: формулировка количества тестов. F3: скроллбар полосы табов на 390 — pre-existing.
- F4: исторический `deploy_v2.9.2.py` по-прежнему целится в декомиссованный хост; не использовать.
