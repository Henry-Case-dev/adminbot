# COMMANDS — воспроизведение MODERATION-REVERSE-RENDER-EXEC-01

Окружение: VPS `192.255.209.205` (`vps159032-gqg`), product root `/var/www/admin_bot` — read-only; рабочий продукт только в `/tmp/opencode/reverse-render-347`. Пароль SSH брался из существующего `deploy-credentials.txt` и подавался в `sshpass -e` без вывода значения; `.env` загружался только внутрь процесса runner и не печатался.

## A. Идентичность и материализация на VPS

```bash
cd /var/www/admin_bot
git rev-parse HEAD          # aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a
git rev-parse 'HEAD^{tree}' # 3c1c32238f2a9aa9236cb82422c66f37996cbc26
git status --porcelain --untracked-files=no | wc -l  # 0

git clone --shared --no-checkout /var/www/admin_bot /tmp/opencode/reverse-render-347
git -C /tmp/opencode/reverse-render-347 checkout --detach aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a
git -C /tmp/opencode/reverse-render-347 rev-parse HEAD
git -C /tmp/opencode/reverse-render-347 rev-parse 'HEAD^{tree}'
git -C /tmp/opencode/reverse-render-347 status --porcelain --untracked-files=no | wc -l  # 0
sha256sum /var/www/admin_bot/services/shop_moderation_intake.py \
          /var/www/admin_bot/handlers/shop_panel.py \
          /var/www/admin_bot/services/shop_moderation_intent.py
```

Production после прогонов осталась на `aa245e0ca…`, tree `3c1c3223…`, tracked dirty 0, `admin_bot` active; deploy/restart/запись не выполнялись.

## B. Runner на VPS

```bash
# локальный sha256 runner/run_reverse_347.py = 8f64a4035d53fdcc8bbdc352eb0ae7a136792dbc4bbb1030d04aabc5315e241f
# скрипт передан на VPS в /tmp/opencode/run_reverse_347.py; sha256sum там совпал

mkdir -p /tmp/opencode/rr347-final2-reports /tmp/opencode/rr347-final2-runlogs

for sc in render_action_editor stale_callback action_editor_reply_refusal \
          dispatcher_reply_to_card_safe natural_target_editor \
          natural_action_editor siblings wrong_target foreign_callback restart; do
  ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
  PYTHONPATH=/tmp/opencode/reverse-render-347 \
  /var/www/admin_bot/venv/bin/python /tmp/opencode/run_reverse_347.py \
    --scenario "$sc" \
    --out "/tmp/opencode/rr347-final2-reports/$sc.json" \
    --run-root /tmp/opencode/rr347-final2-runlogs \
    --seed 11
done
```

Каждый сценарий создаёт изолированный временный каталог данных под `/tmp/opencode/reverse-render-347-work`, использует виртуальный Telegram-симулятор и реальный продуктовый L1/`parse_edit_intent` с настроенной моделью; отчёты содержат `commit=aa245e0ca…`, `tree=3c1c3223…`, `dirty=false`, `product_root=/tmp/opencode/reverse-render-347`.

## C. Сбор и рендер evidence

```bash
# копирование финальных отчётов и runlogs в этот пакет
# raw/reports/ <- /tmp/opencode/rr347-final2-reports/*
# raw/runlogs/ <- /tmp/opencode/rr347-final2-runlogs/*
# промежуточные harness/model-adaptation отчёты сохранены в raw/retained-attempts/

# локальный рендер 360/1024 (Playwright + Chromium, без сети и продуктового кода)
cd evidence/moderation-reverse-render-347
/home/node/.venvs/adminbot/bin/python render_evidence.py

# проверка целостности пакета
sha256sum -c SHA256SUMS
```

## D. Проверка отсутствия секретов

`raw/secret-scan.txt` формируется in-process сравнением значений deploy-паролей со всеми текстовыми файлами пакета; значения не печатаются и не сохраняются. Результат: 80 файлов, 3 значения проверены, `matches=[]`, PASS.
