# Settings/prompts сохранность — read-only proof (2026-12-02)

Feature: `unified-reply` (evidence-only residual closure). Base: `24d7c2439` (production 2.58.290).
Owner: UNIFIED-REPLY evidence lane. Тип: read-only proof, без product code, prompts и settings.

## Что доказывается

Evidence-слайсы, на которые опирается это закрытие, не меняют настройки владельца и промпты:
доставленные `UR-C-SCHED` / `UR-C-CLOCK` артефакты — docs-only, а весь этот residual-прогон
трогает только `plans/features/unified-reply/**`.

## Команды и фактический результат

### 1. Evidence-коммиты — docs-only

```text
git show --stat --oneline c451e0f93 46ed79a10
```

```text
c451e0f93 docs: record UR-C-SCHED builder evidence
 .../evidence/ur-c-sched/builder-2026-11-29.md      | 36 ++++++++++++++++++++++
 1 file changed, 36 insertions(+)
46ed79a10 docs: record UR-C-CLOCK residual baseline evidence
 .../evidence/ur-c-clock/builder-2026-11-29.md      | 47 ++++++++++++++++++++++
 1 file changed, 47 insertions(+)
```

### 2. Диф настроек/промптов base → HEAD — пустой

```text
git diff --name-only 24d7c2439 HEAD -- config services/chat_params.py services/param_catalog.py services/chat_prompts.py services/prompt_registry.py services/prompt_composer.py services/prompt_factory.py
```

Результат: пустой вывод (0 файлов).

### 3. Blob-хеши 8 файлов настроек/промптов совпадают с base

```text
for f in config/settings.py config/chat_settings_seed.json services/chat_params.py services/param_catalog.py services/chat_prompts.py services/prompt_registry.py services/prompt_composer.py services/prompt_factory.py; do
  echo "$f base=$(git rev-parse 24d7c2439:$f) work=$(git hash-object $f)"
done
```

```text
config/settings.py             base=c89be4dbeef29ab82c945d2c0daedaeb6b310692 work=c89be4dbeef29ab82c945d2c0daedaeb6b310692 SAME
config/chat_settings_seed.json base=e20268db7af897bae0d04367004edf1b006c675c work=e20268db7af897bae0d04367004edf1b006c675c SAME
services/chat_params.py        base=9405cefe8af0f5097015dc698c7858ed44ab61b8 work=9405cefe8af0f5097015dc698c7858ed44ab61b8 SAME
services/param_catalog.py      base=36c3a47c9a4011ef03d1dbfbd4f1a2430b95a9ce work=36c3a47c9a4011ef03d1dbfbd4f1a2430b95a9ce SAME
services/chat_prompts.py       base=787187f34eb30f48bf542f656e9877a6e4723c88 work=787187f34eb30f48bf542f656e9877a6e4723c88 SAME
services/prompt_registry.py    base=fb027d5771486e8299d3366d34d413f140af7429 work=fb027d5771486e8299d3366d34d413f140af7429 SAME
services/prompt_composer.py    base=fb73d1455e3ead20c6d5e75e8989f3794c8cfd32 work=fb73d1455e3ead20c6d5e75e8989f3794c8cfd32 SAME
services/prompt_factory.py     base=2db4e47a5b73d20ae58f768ec6b96df3460a1d1b work=2db4e47a5b73d20ae58f768ec6b96df3460a1d1b SAME
```

### 4. Рабочее дерево этого прогона — только plans

```text
git status --porcelain
```

До коммита: изменён/добавлен только `plans/features/unified-reply/**`; после коммита рабочее
дерево чистое. Product/test/schema/media файлы не менялись.

## Границы

- Это не полное доказательство `UR-SAVETY` / `UR-30.1` для всего эпика: строки остаются
  `PENDING`, здесь зафиксирован только read-only факт «эти evidence-слайсы не трогают
  настройки и промпты».
- Production не деплоился и не перезапускался; identity production не проверялась.
