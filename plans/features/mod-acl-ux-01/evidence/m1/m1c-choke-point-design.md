# MOD-ACL-UX-01 · M1-C — проект единой точки принуждения для ТЕКСТА промпта (choke point)

**Роль:** Architect (проектное решение, product-код не менялся).
**Дата:** 2026-11-26.
**Кандидат (read-only):** `55948c275` (`feat/mod-acl-m1c`), база `ffdc6eadf` (2.58.251).
**Вход:** `m1c-review-r3.md` (sha256 `a9c49019…`), `m1c-review-r2.md`, `m1c-review-r1.md`, `m1b-review-r1.md`, `acl-audit-2.58.180.md`.
**Строка приёмки:** `MAC-S10-13` (текст промпта виден/редактируется строго по resource ACL в чате).
**Сессия:** `ses_dea03ff13ffegaHKRNUJLmFzql`.

Три раунда закрывали **разные эндпоинты одного и того же ресурса**: r1 — `/api/prompts/*`, r2 — `/api/speech/blocks|block`, r3 — `/speech/try`, `/speech/block/{id}/reset|rollback`, `POST /api/initiative/meme-settings`. Причина не в неполноте списка эндпоинтов, а в том, что **у текста промпта нет владельца доступа**: его материализуют `services/prompt_registry`, `services/prompt_composer`, `services/prompt_release_policy` и `services/prompt_factory` без какого-либо решения, а решение принимается (или забывается) в каждом HTTP-обработчике отдельно.

---

## 1. Где физически рождается текст промпта

Проверено по кандидату `55948c275` (номера строк — кандидата).

| # | Точка материализации текста | Что отдаёт | Кто вызывает | Выводим ли chat scope в этой точке |
|---|---|---|---|---|
| 1 | `prompt_registry.factory_text(block_id)` :2419 | код-канон блока (`code_source`/`code_index`/`code_members`) | `speech._spec_meta` (длина), `_preview_manifest` (база, fallback :2374), `_core_payload` :1214, `_block_detail`, `pr.factory_revision/factory_texts/seal_integrity`, `prompt_readback`, `prompt_migrations`, `prompt_factory`, `prompt_release_policy` | да: `block_id → spec.pg_key`, chat — из окружения запроса |
| 2 | `prompt_registry.effective_prompt(...)` :3177 | эффективный `text` (chat→global→factory), документные поля Core | `speech._blocks_rows` :671, `_block_detail` :1109, `_core_payload` :1216, `_preview_manifest` :2371, `_effective_after_write` :2957, `services.capability_registry._template_text` :1039, `prompt_release_policy._effective_winning_value` :852 | да: `spec.pg_key` + ambient chat |
| 3 | `prompt_registry.core_selection/core_selection_view` :2154/:2252 | тексты редакций Core (`full_text`/`compact_text`) | `_preview_manifest` через `_core_ref_from_doc` :2485, `prompt_composer.resolve_core_ref` :804 (рантайм), `core_selection_view` | да: фиксированный ключ `character.core` |
| 4 | `prompt_registry.style_policy_view(...)` :3310 | правила формы, `hint` (текст инструкции) | `speech._style_payload` :1540, `_preview_manifest` :2401 (через `style_policy`) | да: `style.policy` |
| 5 | `prompt_composer.compose_prompt(plan)` :2243 → `manifest.system`, `LayerTrace.text` | **скомпонованный** system-prompt | `_preview_manifest` :2447, `_inspector_payload` (через preview), `_style_preview`, `post_humor_technique_test` :3792, `compose_speech_system` :989 (рантайм), `mca_authorial_speech` :142 | да: `PromptPlan.chat_id` + `LayerTrace.block_id` каждого слоя |
| 6 | `prompt_composer.render_layer_texts(manifest)` :2430 | поштучные тексты слоёв | `_preview_manifest` :2454, `_inspector_payload` :2251 | да: то же |
| 7 | `prompt_release_policy.get_revision_source` :4224, `diff_revisions` :4266 | `prompt_revisions.body` (журнал, PG) | `/api/prompts/revisions/{id}/source`, `/revisions/diff` | да: ревизия → `block_id` + `(scope, chat_id)` ревизии |
| 8 | `prompt_factory.history_for(block_id)` :337 | `character.prompt_history` — строки со `text` | `post_block_rollback` :3069 (для записи), `_legacy_history_rows` (текст вырезается) | да: `block_id` |
| 9 | `ConfigCache.get/get_all` :567/:577, `chat_params.get_all_chat_params/get_chat_param` | сырые значения `bot_settings` / `chat_profiles.overrides` | `/api/config` :701, `_blocks_rows` :666, `_preview_manifest` :2367, `_core_payload` :1205, вся рантайм-сборка через `hot_config` | **нет** (используется и для метаданных/хешей/сравнений, и для `/api/config`) |
| 10 | `prompt_registry.resolve_chat_speech_ex/_ex` :3981, `resolve_hot_prompt` :3945 | база канала для **сборки ответа бота** | `direct_chat_service` :6338/:11756, `checkup_service`, `prompt_style_blocks` | да (`chat_id` параметром), но это рантайм-API, не отображение |
| 11 | `prompt_registry.withheld_values` :3873 | провенанс без текста (R17-safe), но **читает** значение и сравнивает с `factory_text` | `_stale_values_count` → `/speech/blocks` | нет (метаданные) |

Выводы по инвентарю:

1. **Текст материализуется в сервисах, а не в маршрутах.** HTTP-слой только выбирает, что из полученного отдать. Значит решение, размещённое в маршрутах, всегда будет отставать от новых сборок.
2. **chat scope выводим почти везде**: у блока есть `pg_key`, у манифеста — `LayerTrace.block_id`, у ревизии — `(block_id, scope, chat_id)`, у документа — фиксированный ключ.
3. **Есть естественная граница «сборка → LLM» vs «сборка → UI»**: рантайм бота идёт через `resolve_chat_speech_ex` и `compose_speech_system` (:989), ни один веб-модуль их не импортирует; UI-превью идёт через `effective_prompt`/`factory_text`/`core_selection`/`style_policy_view`/`compose_prompt`.
4. `_preview_manifest` содержит **компенсирующий fallback** (`if not base_raw: base_raw = factory_text(...)` :2374) — то есть простая «редакция в пустую строку» не работает: код восстановит текст из другого слоя. Отказ должен быть исключением, а не пустым значением.
5. В коде **уже есть проверенный механизм этого класса**: `journal_write_scope(...)` + `journal_write_granted(...)` + `PromptJournalBypass`, который бросают низкоуровневые писатели (`services/config_cache.py:202`, `services/chat_params.py:713`), а не маршруты. Обход записи невозможен без осознанного сырого писателя. Это точный прецедент для чтения.

---

## 2. Решение

**Стратегия (a′): scope-объект запроса + страж внутри владельцев текста, fail-closed; симметрично существующему journal-стражу записи.**

Три части, и только они:

1. **`TextScope`** — неизменяемый снимок решения по чату: `kind ∈ {system, global, chat}`, `chat_id`, `view_keys`, `edit_keys`, `degraded`. Хранится в `ContextVar` и **устанавливается один раз на запрос** в существующей зависимости аутентификации `web/api/deps.py::get_tma_user` после успешной проверки initData; сбрасывается middleware (`try/finally`). Вне HTTP (бот, CLI, миграции, тесты) действует `system`.
2. **Стражи в точках материализации** (`prompt_registry`, `prompt_composer`, `prompt_release_policy`, `prompt_factory`): перед возвратом текста — `prompt_text.guard_view(pg_key)`; перед записью значения чата — `guard_edit(pg_key)`. Нарушение → `PromptTextDenied` (наследник `PermissionError`), единый обработчик → 403.
3. **Рантайм-сборка для LLM** объявляет `system_scope()` в своих входных функциях (`compose_speech_system`, `direct_chat_service._l2_write_answer`, `mca_authorial_speech`, `compose_machine_system`). Это и есть точное различение «системный потребитель» vs «пользовательское чтение»: не по вызывающему, а по **входной функции сборки ответа**. Пять точек, все в `services/`, ни одна в `web/`.

Почему это закрывает именно класс дефекта, а не три эндпоинта:

- Новый эндпоинт, который переиспользует `effective_prompt`/`factory_text`/`core_selection`/`style_policy_view`/`compose_prompt`/`get_revision_source`/`history_for` (то есть **любой** существующий способ получить текст), получает отказ **автоматически**, без единой строки ACL-кода в маршруте. Забыть нечего.
- `compose_prompt` гейтится **по провенансу манифеста** (`LayerTrace.block_id → pg_key` включённых слоёв), а не по списку ключей. Новый слой композера проверяется сам.
- Единственный способ обойти — прочитать сырое значение (`ConfigCache.get`, `chat_params`) и собрать текст вручную, минуя реестр/композер. Такого кода в веб-слое нет; появление ловится инвариантом §6 с отравленными маркерами.

### 2.1. Почему не (b) — обязательный центральный вызов в каждом маршруте

Это текущий подход; он дал три раунда. Он **требует полноты перечисления** маршрутов, а полнота недоказуема: r3 показал, что «симулятор текста» (`/speech/try`) и «сброс переопределения» (`reset/rollback`) не выглядят как промпт-эндпоинты. Плюс он не защищает от новых маршрутов и от новых сборок внутри существующих. Отвергнут.

### 2.2. Почему не (a) в чистом виде — обязательный токен-параметр в каждой сигнатуре

Токен, который «надо предъявить», в Python компилируется и без предъявления: `f(text_scope=...)` можно не передать, и функция не узнает, что её вызвали из HTTP. Это то же «забывание», но с более длинным путём. Обязательность даёт только (i) приватность сырых материализаторов и (ii) неявный scope, который всегда есть в запросе. Поэтому взят гибрид: **неявный scope (его нельзя забыть) + приватные сырые варианты (их видно в диффе) + инвариант, который ловит обход**.

### 2.3. Почему не (c) — сканирование ответа на тексты

Требует знания всех текстов в рантайме (дорого), даёт ложные срабатывания на пользовательский текст и не объясняет отказ. Отвергнут.

### 2.4. Почему не «редактировать в пустоту / вырезать слой» вместо 403

Проверено на кандидате: `_preview_manifest` при пустой базе берёт `factory_text` (:2374), а `render_layer_texts` не различает «слой пуст» и «слой скрыт». Пустая редакция = утечка через fallback + нечестный UI. Отказ исключением — единственный fail-closed вариант, совпадающий с ожиданием ревью («403 или отсутствие»).

---

## 3. Точные швы и сигнатуры

### 3.1. Новый модуль `services/prompt_text.py`

```python
class PromptTextDenied(PermissionError):
    """Текст промпта запрошен в чате, где действующая матрица его не разрешает."""
    http_status = 403
    def __init__(self, pg_key: str | None, *, chat_id: int | None = None,
                 detail: str = "") -> None: ...

@dataclasses.dataclass(frozen=True)
class TextScope:
    kind: str                                  # "system" | "global" | "chat"
    chat_id: int | None = None
    view_keys: frozenset[str] = frozenset()    # pg_key, разрешённые к чтению
    edit_keys: frozenset[str] = frozenset()    # pg_key, разрешённые к записи
    degraded: str = ""                         # причина fail-closed деградации

SYSTEM: TextScope          # kind="system": разрешает всё (бот, CLI, миграции, тесты)
GLOBAL: TextScope          # kind="global": поведение /api/config без X-Chat-Id не меняется

def current() -> TextScope
def set_scope(scope: TextScope) -> contextvars.Token
def reset_scope(token: contextvars.Token) -> None
@contextlib.contextmanager
def use_scope(scope: TextScope) -> Iterator[TextScope]
@contextlib.contextmanager
def system_scope(reason: str) -> Iterator[None]   # логирует причину; для jobs/CLI

def guarded_key(pg_key: str | None) -> bool
    # True для категорий prompts/character/style/expression (текст инструкций),
    # False для keys.*/limits.*/flags.*/message.*/content.* (не тот ресурс).

def guard_view(pg_key: str | None) -> None        # no-op для system/global/не-guarded
def guard_edit(pg_key: str | None) -> None
def guard_manifest(manifest) -> None              # по LayerTrace.block_id включённых слоёв

async def build_scope(cache, user_id: int, *, chat_id: int | None,
                      ctx=None) -> TextScope
    # chat_id is None            -> GLOBAL
    # иначе                      -> chat_resources(..., strict=True) →
    #                               {pg_key: visible/editable} для всех guarded-блоков
    # ошибка чтения chat_params/param_permissions -> TextScope(chat, view_keys=∅,
    #                               edit_keys=∅, degraded="storage_unavailable")
```

`build_scope` переиспользует **существующий канонический** `web.api.prompt_access.chat_resources` (там уже `chat_param_matrix` + `can_view_param/can_edit_param`, т.е. `services.access` — единственный источник правила), а не вычисляет правило второй раз. В `chat_resources` добавляется `strict: bool = False`; `strict=True` не делает fail-open на ошибке чтения.

### 3.2. `services/prompt_registry.py`

```python
def _factory_text_raw(block_id: str) -> str        # текущее тело factory_text (кэш)
def factory_text(block_id: str) -> str             # guard_view(spec.pg_key); return raw
def factory_chars(block_id: str) -> int            # len(raw) — для метаданных, без стража

def _effective_prompt_raw(pg_key_or_id: str, *, pg_value=None, chat_value=None)
                                                   # текущее тело
def effective_prompt(pg_key_or_id: str, *, pg_value=None, chat_value=None)
                                                   # guard_view(spec.pg_key); return raw

def core_selection(doc=None, *, source="default")   # + guard_view(CORE_DOC_KEY)
def style_policy_view(...)                          # + guard_view("style.policy")
```

Внутренние потребители, которым текст **не нужен наружу** (сравнение/хеш/длина), переводятся на `_factory_text_raw`/`factory_chars`, чтобы метаданные не получали 403:
`factory_revision`, `factory_texts`, `factory_set_fingerprint`, `seal_integrity`, `withheld_values` :3910, `resolve_speech_value` :3794/:3829, `_spec_current_text`/`_apply_scope_release`/`_effective_winning_value` (release policy), `prompt_migrations`, `prompt_readback`, `prompt_factory.factory_default`.

`registry_view()` :3292 — `factory_chars` вместо `len(factory_text(...))` (иначе `/speech/overview` и `/speech/blocks` начинали бы 403 на метаданных).

`resolve_chat_speech(_ex)` и `resolve_hot_prompt(_ex)` **не гейтятся**: это рантайм-разрешение базы для ответа бота (потребители — `direct_chat_service`, `checkup_service`, `prompt_style_blocks`). Их импорт из `web/` запрещён статическим тестом (§6.2).

### 3.3. `services/prompt_composer.py`

```python
def compose_prompt(plan: PromptPlan) -> PromptManifest:
    manifest = _compose_or_fallback(plan)     # существующая логика
    prompt_text.guard_manifest(manifest)      # по LayerTrace.block_id включённых слоёв
    return manifest

def render_layer_texts(manifest) -> dict:
    prompt_text.guard_manifest(manifest)      # защита в глубину
    ...

async def compose_speech_system(...):         # РАНТАЙМ
    with prompt_text.system_scope("runtime_compose"):
        ...                                    # существующая логика целиком
```

`guard_manifest` смотрит только слои с `rendered=True` и `block_id`, для которых `pr.block(...)` даёт `pg_key` из guarded-набора. Слои без `pg_key` (identity, plan, lessons, humor-техники) не гейтятся — это код-канон без per-chat состояния (вне ресурса MAC-S10-13, см. §8).

### 3.4. `services/prompt_release_policy.py`

```python
def _guard_revision(revision) -> None
    # block_id -> spec.pg_key; при scope="chat" ревизии — ambient chat == chat_id,
    # иначе guard_view отказывает (чужая чат-ревизия)

async def get_revision_source(...)   # _guard_revision(row) до отдачи body
async def diff_revisions(...)        # _guard_revision обеих ревизий
async def read_baseline(...)         # текст не отдаёт; стража не требует

async def write_prompt_values(items, *, scope="global", chat_id=None, ...):
    for item in items:
        spec = pr.block(item.block_id) or pr.by_pg_key(item.block_id)
        ...
        if scope == "chat":
            prompt_text.guard_edit(spec.pg_key)      # fail-closed; 403 через handler

async def remove_prompt_override(block_id, *, chat_id, ...):
    ...
    prompt_text.guard_edit(spec.pg_key)

async def activate_revision(block_id, revision_id, *, scope="global", chat_id=None, ...):
    if scope == "chat":
        prompt_text.guard_edit(spec.pg_key)
```

Записи в `scope="global"` **не добавляют нового гейта**: их и сейчас решает `can_edit_param`/`_prompt_require_edit` в маршруте, и менять семантику `/api/config` без owner-решения нельзя (§8).

### 3.5. `services/chat_params.py`

Рядом с существующим `_policy.assert_prompt_write_allowed(...)` (:713) — `prompt_text.guard_edit(pg_key)` для prompt-ключей. Это тот же низкоуровневый писатель, что уже держит journal-страж; симметрия делает невозможным «сырой» чатовый писатель в обход ACL.

### 3.6. `services/prompt_factory.py`

```python
async def history_for(block_id, *, cache=None) -> list[dict]:
    spec = pr.block(block_id)
    prompt_text.guard_view(spec.pg_key if spec else None)
    ...
```
(rollback читает текст истории — после стража: `view_roles ∪ edit_roles`, поэтому редактор не отсекается; право записи проверяет `guard_edit` в §3.4.)

### 3.7. `web/api/deps.py` — установка scope

```python
async def get_tma_user(request, x_telegram_init_data=None) -> WebAppUser:
    ...                                  # существующая HMAC-проверка, без изменений
    chat_id = _chat_scope_id(request)    # X-Chat-Id → query chat_id → None
    scope = await prompt_text.build_scope(
        request.app.state.cache, parsed.user.id, chat_id=chat_id)
    request.state.prompt_text_scope = scope
    request.state.prompt_text_token = prompt_text.set_scope(scope)
    return parsed.user
```

Почему здесь: `get_tma_user` — единственная зависимость, через которую проходят **все** маршруты, отдающие текст (включая `_persona_access`-маршруты речи: они принимают уже разрешённого `user`). Отдельного перечисления роутеров не требуется.

### 3.8. `web/app.py` — сброс scope и 403

```python
class PromptTextScopeMiddleware:                 # pure ASGI, до/после любого запроса
    async def __call__(self, scope, receive, send):
        token = prompt_text.set_scope(prompt_text.SYSTEM)
        try:
            await self.app(scope, receive, send)
        finally:
            prompt_text.reset_scope(token)

app.add_middleware(PromptTextScopeMiddleware)    # последним → самым внешним

@app.exception_handler(prompt_text.PromptTextDenied)
async def _prompt_text_denied(request, exc):
    logger.info("[webapp] prompt text denied | path=%s | key=%s | chat=%s",
                request.url.path, exc.pg_key, exc.chat_id)
    return JSONResponse(status_code=403, content={"detail": exc.detail or "нет права"})
```

### 3.9. `web/api/speech.py` и `web/api/routes.py` — только проводка

- `_spec_meta`: `pr.factory_chars(spec.block_id)` вместо `len(pr.factory_text(...))`.
- `_inspector_payload`: в трёх `except Exception` вокруг `_preview_manifest` (:2183) и `_core_payload` (:2192) и в `_legacy_history_rows`/`_prompt_history_view` добавить `except prompt_text.PromptTextDenied: raise` **до** общего обработчика. Иначе отказ проглатывается и inspector отдаёт `system_masked` из снимка хода.
- `post_try`, `post_block_reset`, `post_block_rollback`, `post_meme_settings`: **ACL-код не добавляется**. Отказ приходит из `compose_prompt`/`effective_prompt`/`write_prompt_values`/`remove_prompt_override`. Существующие `_resource_allowed`-проверки остаются (ранний понятный 403).
- `_write_prompt_items` не меняется: неизвестные исключения он пробрасывает (:6323) → глобальный handler.

---

## 4. Как передаётся chat scope, и что с поверхностями без него

| Ситуация | `TextScope` | Поведение |
|---|---|---|
| HTTP-запрос с `X-Chat-Id` (или `?chat_id=`) | `chat`, снимок матриц | чтение/запись только разрешённых ключей, иначе `PromptTextDenied` → 403 |
| HTTP-запрос без chat-скоупа (`/api/prompts/*` без заголовка, `/api/config` глобально, статус) | `global` | текст как сейчас (задокументированная граница §8) |
| Ошибка чтения `chat_params`/`param_permissions` в `build_scope` | `chat`, `view_keys=∅`, `degraded=storage_unavailable` | fail-closed: текст скрыт (закрывает остаточный R3-F06 для текстового ресурса) |
| Бот (`direct_chat_service`, `factcheck_*`, `meme_initiative`, `checkup_service`) | `system` (нет запроса) | без изменений |
| Рантайм-сборка, вызванная из HTTP (`/speech/expression/live-check`) | `system` внутри `compose_speech_system`/`_l2_write_answer` | без изменений: это сборка для LLM, а не отображение |
| CLI/миграции/readback/тесты | `system` | без изменений |
| Фоновые задачи, созданные из запроса | наследуют scope | входные точки задач оборачиваются `system_scope(...)`; список точек — в §7 |

`edit_persona` / `_can_edit_inspector`: **capability сохраняется** (кто видит раздел — решает она), но текст теперь решает матрица. Это **закрывает** условие, на котором r3 принял `/speech/inspector` как границу: даже роль с `edit_persona`, чья матрица запрещает входящие в payload ключи, получит 403 на inspector (через `guard_manifest` в превью и `guard_view` в `_core_payload`). Остаточного обхода «выдали capability — получили текст» больше нет.

---

## 5. Покрытие потребителей

**Сейчас падают (r3) — закрываются механизмом, без отдельного ACL-кода в маршруте:**

| Поверхность | Чем закрывается |
|---|---|
| `POST /api/speech/try` (`current.layer_texts[*].text`, `current.system_masked`) | `effective_prompt` (база) + `core_selection` (характер) + `style_policy_view` (стиль) + `guard_manifest` в `compose_prompt` (собранный payload) |
| `POST /speech/block/{id}/reset` | `guard_edit` в `apply_factory_reset` → `write_prompt_values` и в `reset_chat_override` → `remove_prompt_override`/`chat_params.set_chat_params` |
| `POST /speech/block/{id}/rollback` | `guard_edit` в `write_speech_value` → `write_prompt_values`; чтение истории — `history_for` |
| `POST /api/initiative/meme-settings` (`prompts.meme_joke|image`) | `guard_edit` в `write_prompt_values`/`remove_prompt_override` (маршрут уже идёт через `_write_prompt_items`) |

**Уже закрыты и не должны регрессировать:** `/api/prompts/{key}/versions`, `/prompts/revisions/{id}/source`, `/prompts/revisions/diff`, `/prompts/{key}/baseline` (GET/POST/DELETE/restore), `/prompts/{key}/activate`, `/prompts/{key}/factory/restore`, `/prompts/revisions/{id}/copy-to-global`, `/api/prompts/catalog` (метаданные), `/api/speech/blocks`, `/speech/block/{id}`, `/speech/core`, `/speech/style`, `/speech/expression`, `GET /api/initiative/meme-settings`, `/api/config` (chat-скоуп).

**Проверяются проектом (текст не отдают — стража не срабатывает, метаданные не ломаются):** `/api/speech/overview`, `/speech/capabilities`, `/speech/humor`, `/speech/learning`, `/speech/core/meta`, `/speech/style/preview` (композитор → `guard_manifest`), `/speech/humor/technique/test` (слои без `pg_key`), `/summary/test/*`, `/api/status/*`, `/api/direct/*-diagnostics`, `/api/analytics/*`.

**Осознанно вне текстового ресурса (см. §8):** `/api/config` глобально, `/api/debug/config`, `/api/persona*` (legacy-персона), `/speech/examples*` (библиотека примеров), cover/story-промпты, `message.*`/`content.info`.

---

## 6. Инвариант: почему четвёртая поверхность обнаруживается

### 6.1. Поведенческий инвариант (главный): «отравленная матрица» по всем ключам

Тест `test_no_response_returns_denied_prompt_text` (новый файл, тот же стенд, что у замка: `TestClient(create_app(cache))`, фейковый PG/роли):

1. **Отравление.** Для тестового чата в `chat_params.overrides` кладётся маркер `M1C-DENY-MARK-<uuid>` во **все** guarded-ключи: скалярные `prompts.*` — строкой; документы `character.core`/`character.expression` — корректной структурой с маркером в полях; `style.policy` — документом с правилом и hint-маркером. Туда же — маркер в global-слой (`bot_settings`) для половины ключей и ревизию в журнал с маркером. Ключи без текста (`prompts.summary_cover_style_id`) пропускаются.
2. **Матрица.** `param_permissions` для всех `prompts.*` — `{"view_roles": [], "edit_roles": []}`; для `character.*`/`style.*` — то же. Актор — `local_admin` чата с `section.content`.
3. **Прогон A (deny).** Для каждого маршрута из `app.routes` (без ручного списка) выполняется best-effort запрос: метод из `route.methods`, путь с подстановкой параметров из инвентаря (`block_id` — реальный блок, `prompt_key` — реальный `pg_key`, `revision_id` — засеянная ревизия, `sample_id`/`test_id` — 1, `{...}` — разумные значения). Chat передаётся **всеми** возможными способами сразу (`X-Chat-Id`, `?chat_id=`, тело `{chat_id}`), чтобы не зависеть от того, откуда маршрут берёт чат. Утверждение: **ни в одном теле ответа нет маркера**; статусы `403/200/404/409/422` допустимы. `5xx` допустим только если тот же маршрут даёт `5xx` и в прогоне B (пре-существующий дефект), иначе тест падает.
4. **Прогон B (allow, невакуумность).** Та же матрица по умолчанию (без `param_permissions`): маркер **обязан** присутствовать на перечне §5 (try, blocks, block detail, core, style, expression, inspector, meme GET, config, prompts source/versions). Если маркер пропал — тест падает: значит прогон A ничего не доказывал (маршрут не доходил до текста).
5. **Мутации** (обязательны в приёмке): убрать `guard_manifest` из `compose_prompt` → прогон A падает на `/speech/try`; убрать `guard_view` из `effective_prompt` → падает на try/blocks/detail; убрать `guard_edit` из `write_prompt_values` → прогон A падает на `meme-settings`/`reset`/`rollback` (маркер появляется в теле или запись проходит).

Почему это «без перечисления эндпоинтов»: перечисление — это `app.routes`, то есть сам таблица маршрутов FastAPI. Новый маршрут попадает в прогон A автоматически. Новый ключ текста попадает в «отравление» автоматически (`pr.all_blocks()` фильтр по категории). Тест не знает, «какой маршрут текстовый» — он проверяет отсутствие маркера везде.

Честные границы инварианта (обязательно записать в тест как `pytest.mark.xfail`-подобный комментарий, не как skip): маркер не попадёт в ответ, если маршрут берёт чат из источника, который тест не подставляет (например, из пути или из нестандартного поля тела) — тогда прогон A даст `2xx` без маркера и тест пройдёт ложно. Поэтому в инвентарь подстановок входит любое поле с именем `chat_id` в query/body/header; появление нового способа адресации чата — предмет ревью (и это же зафиксировано в §7 как риск).

### 6.2. Структурный инвариант (дешёвый, до запуска): «сырой материализатор только у владельца»

Тест `test_prompt_text_raw_materializers_are_private` (AST, без БД):

- модули под `web/**` не импортируют `prompt_text.system_scope`, `pr._factory_text_raw`, `pr._effective_prompt_raw`, `prp.journal_write_scope`, `legacy_migration_write`;
- `prompt_composer.compose_speech_system`, `direct_chat_service._l2_write_answer`, `mca_authorial_speech`, `compose_machine_system` содержат вызов `system_scope(`;
- в телах `factory_text`, `effective_prompt`, `core_selection`, `style_policy_view`, `compose_prompt`, `get_revision_source`, `diff_revisions`, `write_prompt_values`, `remove_prompt_override`, `history_for` присутствует вызов соответствующего стража (регрессия «страж тихо удалили»).

Это ловит новую поверхность **до** выполнения, если она пытается обойти слой, и объясняет ревьюеру, почему обход виден в диффе.

---

## 7. План приёмки (bounded, без новых гейтов и классификаторов)

RED на `55948c275`, GREEN после корректива (расширение существующего замка `tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py`):

| # | Кейс | Ожидание |
|---|---|---|
| 1 | `POST /api/speech/try`, `view_roles=["moderator"]`, маркер в чатовом override базы | 403, маркера нет в теле |
| 2 | То же, маркер **только в global** (`bot_settings`) при пустом chat-override | 403 (не «просто вырезали override») |
| 3 | То же, запрещены `character.core` / `style.policy` / `character.expression` (3 кейса) | 403 |
| 4 | `POST /speech/block/{id}/reset` (mode=chat), `edit_roles=[]`, реальный override | 403; override на месте |
| 5 | `POST /speech/block/{id}/rollback`, `edit_roles=[]` | 403 (не 404) |
| 6 | `POST /api/initiative/meme-settings` с `prompt_joke`/`prompt_image`, `edit_roles=[]` | 403; хранилище не изменено (не 409) |
| 7 | `GET /speech/inspector` ролью с `edit_persona`, но матрица запрещает базу | 403 (закрытие условия r3) |
| 8 | Контроль: default `local_admin` — try/inspector/reset/rollback/meme POST/блоки/core/style/expression | 200, маркер присутствует (невакуумность) |
| 9 | Контроль: global admin при запрещающей матрице | 200 везде |
| 10 | Контроль: `/api/config` chat-скоуп | ключ скрыт при запрете, виден при разрешении (поведение не изменилось) |
| 11 | Рантайм-потребитель: `resolve_chat_speech_ex` + `compose_speech_system` при запрещающей матрице | текст возвращается (system scope), `manifest.system` не пуст |
| 12 | Юнит-таблица `TextScope`: system/global/chat × guarded/не-guarded × degrade | стражи ведут себя как специфицировано; `PromptTextDenied.http_status == 403` |
| 13 | Инвариант 6.1 (прогоны A/B) | нет маркера в A; маркер в B на перечне §5 |
| 14 | Структурный инвариант 6.2 | зелёный |
| 15 | Мутации §6.1 (3 шт.) | каждая убивает свой подтест; откат побайтово |

Обязательные проверки, без которых приёмка не закрывается: существующий 30-тестовый замок (30 passed) и 20-файловый регрессионный набор r3 (те же 9 пре-существующих падений, без новых). Живой Telegram-клиент и прод — как обычно, вне инженерного acceptance (project rule: owner is not QA).

**Оценка объёма:** ~1 новый модуль (180–220 строк), ~10 файлов правок, ~25 механических переходов на raw-варианты для метаданных, ~40 новых/изменённых тестов. DDL 0, флагов 0, конфигурации 0, новых таблиц 0.

---

## 8. Вне scope и почему

1. **`GET /api/config` в глобальном скоупе.** Значения промптов там отдаются любой TMA-роли (кроме секретов); r3 принял это как задокументированную by-design границу («значения промптов не секреты»). Проект **не меняет** эту семантику: это продуктовое решение уровня owner (и оно уже зафиксировано ревью), а не техническая дырка в ACL чата. Следствие, которое надо назвать прямо: чатовый зритель, опустив `X-Chat-Id`, видит **глобальные** значения промптов через `/api/config`; закрытие этого — отдельная строка, а не этот corrective.
2. **`/api/debug/config`** — дамп RAM-кэша под отдельной capability `action.debug.config`; не чатовый ответ, не тот ресурс (r3: accepted).
3. **`/api/persona*`** — legacy-документ персоны со своим `edit_persona`-гейтом; не блоки реестра и не документы core/style/expression. Если owner захочет подвести его под матрицу — отдельная строка (и тогда его ключ добавляется в guarded-набор и в «отравление»).
4. **`message.*` / `content.info`** — исходящий текст бота, а не инструкции; гейт по матрице сломал бы доставку отказов. Не guarded.
5. **`/speech/examples*` (библиотека примеров), cover/story-промпты (`cover_prompt_assembly`, `prompt_factory`, `/summary/test/*`)** — другие ресурсы со своими путями записи и своими правами (`edit_humor_library`, global admin). Тот же класс проблемы возможен, но это не `MAC-S10-13`; инвариант §6.1 их не «отравляет», поэтому честно: не покрыты.
6. **`PromptJournalBypass`** — уже существующий страж целостности записи; не трогаем.
7. **R3-F04/F05** (расширить замок; убрать inline `effective_matrix` в `/api/config`). F04 закрывается этим планом (тесты 1–9); F05 остаётся backlog — values совпадают, propagation-риск не входит в контракт.

---

## 9. Риски, совместимость, откат

| Риск | Оценка | Мера |
|---|---|---|
| **`except Exception` проглатывает отказ** и поверхность отдаёт текст из другого источника (inspector `system_masked`, legacy history) | высокий (проверено: :2183, :2192, :1085, :1025) | явный `except PromptTextDenied: raise` в этих 4 местах; инвариант A это ловит (маркер в теле) |
| **Потеря контекста в потоке/executor** (`run_in_executor`, сторонний thread) → `system` → текст | средний | middleware сбрасывает scope; `asyncio.create_task`/`to_thread` контекст наследуют; для задач, переживающих запрос (`_execute` в `/summary/test/run`, любые `create_task` в web) — `system_scope("job:<name>")` на входе; тест 11 + статический тест 6.2 |
| **Чат из нестандартного источника** (path/нестандартное поле тела) → scope `global` → текст | средний | инвариант A подставляет chat во все известные способы; новый способ адресации — предмет ревью; явно записано |
| **Ложные 403 на метаданных** (`/speech/overview`, `/speech/blocks`, `/api/prompts/catalog`) | средний | `factory_chars` + `_factory_text_raw`/`_effective_prompt_raw` у всех «сравнение/длина/хеш»-потребителей; тест 8/10 |
| **403 на live-check / humor-test для роли без view** | средний | live-check идёт через рантайм-сборку → `system_scope`; humor-слой без `pg_key` не гейтится; тесты 8/11 |
| **Fail-closed на сбое PG** (было fail-open) — краткие 403 при недоступности `chat_params` | низкий/средний | осознанно (R3-F06): лучше скрыть текст, чем применить дефолтную матрицу; `degraded` в scope для диагностики (без текста в логах) |
| **Стоимость**: +1 чтение `chat_params` на чатовый запрос | низкий | `db_override_map` уже TTL-кэширован; `get_all_chat_params` — одна индексированная строка; при желании — переиспользовать снимок через `request.state` (опционально, не требование) |
| **Совместимость** | — | DDL/флагов/конфигурации нет; API-контракты не меняются, кроме появления 403 там, где по ACL и должно быть 403; `TextScope` и стражи не влияют на глобальный скоуп и на рантайм |
| **Откат** | — | реверт коммита(ов); состояние данных не затрагивается (стражи только читают решение, ничего не пишут) |
| **Что может сломаться в проде** | — | (1) роль с кастомной матрицей, у которой раньше «случайно» работал try/inspector, начнёт получать 403 — это цель, а не регрессия; (2) фоновые задачи, стартующие из web без `system_scope`, упадут видимо (fail-closed), а не тихо утекут — обнаруживается тестом/логом, список точек перечислен |

---

## 10. Гигиена

Product-код не менялся; изменений в Git нет (артефакт — untracked, как и предыдущие evidence-файлы серии). Читался worktree кандидата `…/mod-acl-ux-01-1e46be007668-75a10b81` (read-only). Временных файлов не создавалось.

## 11. Что не проверено

- Полный прогон инварианта A на реальном дереве не выполнялся (это работа Builder/Reviewer после корректива): тест спроектирован, но его «невакуумность» нужно доказать на кандидате и на дереве с мутацией.
- Полный список маршрутов, которые берут чат из тела/пути, не инвентаризирован до конца (проверены header/query; `summary_test`, `chat_lore` частично). Это ровно тот остаточный риск, который закрывается прогоном A, и он назван честно.
- `int`-акторы и сервисные вызовы `prompt_release_policy` вне HTTP (CLI) не упражнялись; по конструкции они попадают в `system`.
