# MODERATION-RELEASE-INTEGRATION-01 · 13 декабря 2026, 20:07 UTC

База `40467460dac9e6b9814ec5bbf569d2e23ba4591b`, дерево `6943458bb411700f607880dd4660d99dc1597e92`. Проверенный продукт `40d5f7c9456d8e88bb89ddf7873d52eb9d772ba9`, дерево `90e7e47d43762acce89665de7af801ee876ecebc`. Отчёт добавлен отдельно.

В `tests/test_virtual_semantic_p3_target_fallback.py` проверены реальные `describe`, сохранение сессии и `confirm` в изоляции. При «Замуть Марка на час за оскорбления @u6003» ожидался и получен ID 800001 в карточке и условиях заказа. Проверены имя, ссылка списка, username, reply и пропуск цели при наличии имени в L1. Для P3 с ошибочным p20 сохранён ID 6003 и предварительная цена 75 XTR на пути через панель. При конфликте имён и ID старое подтверждение не создаёт заказ или счёт. Изменение часа на два оставляет вопрос об участнике открытым, ответ @u800001 возвращает карточку на 7200 секунд. Отдельно проверены разные ссылки L1 и разбора, неразрешённая цель против L1 и совпадающие username.

## Воспроизведение из корня рабочего дерева

```bash
git diff --check 40467460d 40d5f7c94
/home/node/.venvs/adminbot/bin/python -m compileall -q services/shop_moderation_intent.py services/shop_moderation_intake.py tests/test_virtual_semantic_p3_target_fallback.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD /home/node/.venvs/adminbot/bin/python -m pytest -p no:cacheprovider -q --tb=short tests/test_virtual_semantic_p3_target_fallback.py tests/test_moderation_natural_target_resolution.py tests/test_shop_moderation_intake.py tests/test_shop_moderation_intent.py tests/test_moderation_target_edit_stage_panel.py tests/test_shop_target_provenance_2026_12_12.py tests/test_moderation_admin_rights_01.py tests/test_commercial_confirm_law13_01.py tests/test_shop_owner_free_privilege_01.py tests/test_shop_vote_periodic_obligation.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD /home/node/.venvs/adminbot/bin/python -m pytest -p no:cacheprovider -q --tb=short tests/test_shop_web.py tests/test_commercial_path_law13_e2e.py tests/test_commercial_path_parity_01.py tests/test_shop_acceptance_virtual_e2e.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD /home/node/.venvs/adminbot/bin/python -m pytest -p no:cacheprovider -q --tb=short tests/test_addressee_resolution.py tests/test_moderation_media_allow_filter_01.py tests/test_moderation_media_condition_01.py tests/test_moderation_reverse_independent_01.py tests/test_moderation_reverse_edit_bypass_01.py tests/test_moderation_open_checkout_context_01.py tests/test_shop_pending_input_plain_2026_12_12.py
```

Python 3.12.16. Компиляция и проверка diff успешны. Три запуска завершились с кодом 0. Прошли 308 (18,47 с), 167 (37,40 с), 170 (12,47 с). Пропусков нет. Предупреждения касались pytest-asyncio, Starlette, PySocks и utcfromtimestamp.

## Сбои при разработке

На исходном продукте с первой версией новых тестов первая команда pytest только с `tests/test_virtual_semantic_p3_target_fallback.py` дала 7 failed, 7 passed. В шести вариантах получен ID 6003 вместо 800001, при конфликте получена карточка вместо вопроса. Промежуточный вариант первой команды pytest до `tests/test_shop_target_provenance_2026_12_12.py` включительно дал 226 passed, 1 failed. `test_invented_unresolvable_ref_falls_back_to_the_l1_named_target` выявил преждевременное уточнение без username. Восстановлен переход к L1, тест прошёл в итоговом наборе. Команда компиляции с системным `python` 3.11.2 завершилась с SyntaxError на исходной многострочной f-строке в `shop_moderation_intent.py:650`. Использован интерпретатор проекта. Пять известных падений широких наборов из исходного интеграционного отчёта здесь не перепроверялись.

## Границы

Регрессии используют заданные ответы моделей и виртуальный Telegram. Для обычного покупателя проверены оформление и условия заказа. Новые сценарии через настоящий Update, Dispatcher и живой L1 до реального эффекта обычного участника не пройдены. Тексты, кнопки и web-код не изменялись. Отрисовка Telegram, Mini App и web в браузерах, реальные Stars, независимая приёмка и деплой не выполнялись. Остаточный риск касается качества семантических полей, особенно если модель одновременно теряет имя, причину и выбирает неверную ссылку.
