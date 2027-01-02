"""SOUL-1 / W1 — Prompt Registry: единый управляемый реестр речевых инструкций.

Нормативная база (обязательные источники слайса):
  * ``plans/features/soul-1/source-architectural-clarification.md`` §3.1–3.4
    («No Hidden Behavioral Prompts»: у любой речевой инструкции есть стабильный
    ID, назначение, factory-ревизия, active-ревизия, scope, effective-источник,
    включённость, история/откат, потребители и точка композиции; «никаких
    речевых инструкций, видимых лишь в Python или SQL»);
  * §4.1–4.6 (версионированные Factory Defaults: runtime использует
    эффективную активную конфигурацию, а не скрытый кодовый дубль);
  * §1.2 + §7.2 (старый речевой канон уходит из effective-слоя, значения
    остаются в аварийной копии; миграция идемпотентна и обратима);
  * ``design-source-of-truth.md`` §1.1–1.2 (schema источников), §3 п.1
    (переиспользование ``bot_settings``/``ConfigCache``/RBAC —
    второй config service НЕ создаётся), §8 п.7 (прецедент
    ``strip_cap_phrases``);
  * ``design-composer-contract.md`` §3 (таксономия слоёв и точки композиции)
    и §4 (реестр известных «токсичных» слепков: bounded, только известные
    хеши канонов, кастом никогда);
  * ``audit-prompt-matrix.md`` §1–§2, §4 (перечень путей и ≥14 дублей
    «токсичной» персоны), ``evidence/prompt-matrix.json`` (22 пути).

Границы слайса W1 (``plan.md`` §1): реестр + фабричные ревизии + удаление
legacy-речи из effective-слоя + backup. Композер (``services/prompt_composer``)
не переписывается; UI «Речь и характер», редактор стиля и Inspector — W6;
типизированные hard/soft-правила стиля — W3; capability-слой и удаление
жёсткой фразы image-фолбэка из пользовательского пути — W10 (здесь только
регистрация управляемого шаблона с Factory Default).

Провенанс persisted-значений (fix-pass review-w1 BLOCKER-1, §1.2/§4.6/§8):
старое речевое значение из PG («старые PG overrides», включая кастомы) не
является активным слоем само по себе — активным слоем становится текст,
**записанный через API реестра/фабрики** (``prompt_factory.write_speech_value``
/ ``apply_factory_reset``). Класс таких блоков — PG-управляемые речевые каноны
старой личности (``legacy_persona=True`` + ``pg_key``): 11 ключей Direct,
Factcheck, Summary, Search, Checkup, Youtube, Web (ветки режимов исключены
явно — см. ``PROVENANCE_EXEMPT_PREFIXES``). Для них persisted-значение
без записи в журнале провенанса (``character.prompt_history.provenance``)
**не доходит до effective-слоя**: действует заводская редакция, а расхождение
видно как диагностика (``persisted_value_withheld`` + причина) и в
``withheld_values()`` — тихой подмены нет. Значение в PG при этом НЕ
переписывается (backup/provenance сохранены, SOUL-AMD.7.2). Блоки вне этого
класса (машинные стадии, ключи-селекторы режимов/стилей,
``summary_l2_writer``) сохраняют прежнюю семантику.

Что здесь есть:
  * ``BLOCKS`` — машиночитаемая карта ``источник → смысл → потребитель →
    Registry ID → решение о миграции`` по всем путям аудита (PG-ключи каталога
    берутся из ``param_catalog`` — единый источник, без дублей текста);
  * Personality Core (CORE-DOC, SOUL-AMD.1.1): два блока-ПОЛЯ документа
    ``character.core`` — ``core.personality`` (полный авторский текст SOUL-02
    «Речь, юмор и мышление», байт-в-байт первоисточник) и
    ``core.personality.compact`` (ручное сжатие того же характера). Действующую
    редакцию выбирает ``core_selection`` (детерминированно, без LLM; причина —
    из ``CORE_DETAIL_REASONS``), провенанс первоисточника — ``CORE_SOURCE``,
    Inspector-вид — ``core_selection_view``;
  * ``factory_text`` / ``factory_revision`` / ``effective_prompt`` —
    фабричная ревизия против активной (effective) с диагностируемым
    источником (``global|chat|default|code``);
  * ``suppress_legacy_speech`` — детерминированная вычистка известных
    сегментов legacy-личности из ПЕРСИСТЕНТНОГО (PG) значения известного
    канона; см. ниже раздел «Legacy speech suppression»;
  * ``registry_view`` — объединённый вид реестра для UI/PM (W6) и тестов.

Инварианты:
  1. Реестр НЕ хранит свои копии текстов: фабричный текст резолвится из
     ``code_source`` каталога/модуля (Space-of-truth = код-канон), поэтому
     «скрытого дубля» не возникает.
  2. Ни одна ветка не бросает: неизвестный блок/нерезолвящийся источник →
     пустая строка + диагностика (fail-open, паритет остальных слоёв).
  3. Подавление legacy-речи применяется только к значениям, пришедшим из
     ПЕРСИСТЕНТНОГО слоя (``chat``/``global``) и только если байты значения
     совпадают с ИЗВЕСТНЫМ каноном. Кастом владельца не переписывается и не
     редактируется «на лету» — он виден как ``legacy_persona_present``
     (витрина конфликта, W6). ИСКЛЮЧЕНИЕ (FIX-CFG07A-F1, deploy 2.58.101):
     для 7 не-фактчек канонов CFG-07A-2 (``CFG07A_PAYLOAD_CLEAN_KEYS``)
     корпусные legacy-маркеры (07A-1) гасятся и в кастом-значениях —
     на сборке effective-payload, сам текст в PG не меняется.
  4. Кодовый fallback (PG недоступен) остаётся байт-в-байт прежним:
     OFF-паритет W2 (``evidence/direct-runtime-assembly.txt``) сохраняется,
     а нормализация самих фабричных редакций — отдельный шаг JB-3/W2-factory.

TEST-LIFECYCLE: CONTRACT owner=SOUL-AMD.3.1/3.2/4.1 (soul-1, слайс W1)
"""
from __future__ import annotations

import dataclasses
import hashlib
import logging
import pathlib
import re
from typing import Mapping

from services import prompt_text

logger = logging.getLogger(__name__)

REGISTRY_VERSION = "soul1-w3-1"

#: Документ журнала записей реестра (одна аддитивная JSON-запись bot_settings;
#: владелец записи — ``prompt_factory``). Внутри:
#:   * ``items`` — ревизии (заменённые значения, bounded) для отката;
#:   * ``provenance`` — последняя ревизия блока, записанная API реестра
#:     (провенанс: чем можно доверять как активным слоем).
PROVENANCE_DOC_KEY = "character.prompt_history"
PROVENANCE_MAP_FIELD = "provenance"

#: Виды записей, дающие провенанс (§1.2/§4.6): заводской сброс через API и
#: правка владельца через новый API реестра. Аварийный ``backup_restore``
#: провенанса НЕ даёт: старое значение возвращается как ДАННЫЕ (retrievable),
#: но не как действующий речевой слой (§4.6).
PROVENANCE_WRITE_KINDS = ("owner_edit", "factory_reset")

#: Префикс ревизии: ``fac:<sha256_12>`` — фабричная, ``act:<sha256_12>`` —
#: активная (эффективная) ревизия значения.
FACTORY_PREFIX = "fac:"
ACTIVE_PREFIX = "act:"

#: Ревизии фабричных текстов, объявленных канонами канонов (метки владельца
#: канона). Шаг JB-3/W2-factory обязан бампать метку при правке текста.
FACTORY_REVISION_LABELS: dict[str, str] = {
    # Direct / System2
    # ASAP W1 (22.10.2026, §3.1-3.7 source-2026-10-22.md): фабрики Direct
    # (tool phase/L2 writer) и L1 (секция «ВЫБОР УЧАСТИЯ») переписаны текстами
    # владельца байт-в-байт; прежние байты — PREV_*_W1 слепки + ступени
    # prompt_migrations (ADR-1013-3).
    # POST-ASAP5 W2 (27.10.2026, §5.2/§5.3/§10.5 source-2026-10-27.md):
    # канон tool phase — секция «ПОИСК И НЕПОДТВЕРЖДЁННЫЕ ХАРАКТЕРИСТИКИ»
    # (своевременный execute_web_search; формулы/расчёты/болтовня без поиска;
    # недоступный поиск - не выдавать догадку за результат). Прежние байты —
    # PREV_CHAT_W2_SYSTEM_PROMPT (ступень + откат).
    "direct.base.tool_phase": "toolphase-runtime-evidence",
    # ASAP 2 (23.10.2026, §4.1/§4.2 asap2 source): канон уточнений вставлен
    # (L1 контракт + правило 5-отсылка; L2 абзацы «КАК ПИСАТЬ»); прежние
    # байты — PREV_DIRECT_L1_PLANNER_W1 / PREV_CHAT_VERBALIZER_W1_31.
    # POST-ASAP5 W2 (27.10.2026, §4/§6 source-2026-10-27.md): канон Writer —
    # секция «ТЕХНИЧЕСКИЕ РАСЧЁТЫ И ГИПОТЕЗЫ» (разделение оценки/архитектуры/
    # реализации/совместимости, размерности, невозможность реализации ≠
    # невозможность принципа, гипотезы допустимы при пометке, незнакомый
    # продукт ≠ выдуманная архитектура, достоверность а не нерешительность).
    # Прежние байты — PREV_CHAT_VERBALIZER_PA5W2 (ступень + откат).
    # ASAP-EVIDENCE-ROUTING-01 v3 (волна 5, 01.11.2026): канон Writer'а —
    # секция «ДОСТАВЛЕННЫЕ ДОКАЗАТЕЛЬСТВА» (опираться на доставленное, не
    # заявлять проверку без проверки, пустой результат ≠ не существует, не
    # превращать шутку в отчёт со ссылками). Прежние байты —
    # PREV_CHAT_VERBALIZER_EVR0 (ступень + откат).
    # EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 §12.2 (DIRECT-SELF-CORRECTION-01,
    # 04.11.2026): секция «ВОЗРАЖЕНИЕ И СВОЙ ПРЕДЫДУЩИЙ ОТВЕТ» (прежний ответ
    # — утверждение, а не доказательство; единица счёта не подменяется молча;
    # прагматика насмешки ≠ буквальный вопрос; без выдуманного знания об
    # алгоритме; за свои слова; характер сохранён). Прежние байты —
    # PREV_CHAT_VERBALIZER_EVR1 (ступень миграции + откат).
    "direct.base.l2_writer": "l2-writer-service-context-boundary",
    "direct.base.synthesizer": "synthesizer-r1023",
    # P0-CORRECTIVE (25.10.2026, §1.1 corrective): маршрутизация L1 по
    # материалу просьбы, а не по объекту оценки: разбор уже сказанного →
    # response_act=research (глубина не задаёт длину), quick opinion →
    # structure=answer без эссе; JSON — правило 9. Ред.2: приоритет разбора
    # в смешанной просьбе. Прежние байты — PREV_DIRECT_L1_PLANNER_P0CS2
    # (f6f5d3b1fc1d) и PREV_DIRECT_L1_PLANNER_P0CS.
    # POST-ASAP5 W1 (27.10.2026, §3/§7 source-2026-10-27.md): секция
    # «ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ» после продолжения (пересмотр постановки,
    # различение уточнение/возражение/новый вопрос, прежний ответ бота -
    # контекст, а не доказательство). Прежние байты ред.4 —
    # PREV_DIRECT_L1_PLANNER_PA5W1 (ступень + откат).
    # POST-ASAP5 W2 (27.10.2026, §5.1-§5.3 source-2026-10-27.md): правило 4
    # — семантика своевременного поиска (web_search при существенной
    # зависимости от внешних сведений, категории §5.2; формулы/расчёты с
    # заданными параметрами/болтовня - без поиска; поиск недоступен - не
    # выдавать неподтверждённое за факт). Прежние байты ред.5 —
    # PREV_DIRECT_L1_PLANNER_PA5W2 (ступень + откат).
    # ASAP-EVIDENCE-ROUTING-01 v3 (волна 5, 01.11.2026): канон планера —
    # optional-поле external_claims в схеме + одна машинная фраза
    # «обязательность read-only проверки исполняет runtime независимо от
    # твоего мнения» + запрет отменять проверку уверенностью/tool_policy/
    # пустым capabilities_needed. Прежние байты — PREV_DIRECT_L1_PLANNER_EVR0
    # (ступень + откат). Решение Architect «г» (recheck-сигнал, 01.11.2026):
    # в ТОЙ ЖЕ невыпущенной ревизии EVR1 добавлено optional-поле `recheck`
    # (схема + абзац «ПОВТОРНАЯ ПРОВЕРКА»); новые байты — метка ниже.
    # EVOL W17 (02.11.2026, §10 сценарий 25): ревизия EVR2 — контракт двух
    # различимых фаз «саммари» и «проверь, кто прав» (сводка без вердиктов,
    # проверка в external_claims, пересказ не переписывается). Прежние байты —
    # PREV_DIRECT_L1_PLANNER_EVR1 (= прод 2.58.147).
    # W17c (02.11.2026, блокер ревью): в тот же невыпущенный блок добавлено
    # ОДНО предложение приоритета над правилом 7 («обобщить материал» →
    # research), иначе противоречие двух текстов в одном payload оставляло
    # достижимым возврат response_act=research и потерю маркера сводки.
    # Правило 7 не менялось. Новые байты — метка ниже.
    # ASAP-FC-VOICE-01 / B (02.11.2026, §5 owner_inputs): ревизия EVR3 — одно
    # правило статуса секции `[ПРОФИЛЬ РЕШЕНИЙ]`: характер приходит в планер
    # данными кадра (инициативность/краткость/спор/сарказм и т.д.), но не
    # меняет факты, адресацию, safety и не делает ответ обязательным (молчание
    # остаётся полноценным исходом). Прежние байты — PREV_DIRECT_L1_PLANNER_EVR2
    # (= прод 2.58.148). Правила/схема/тексты владельца не менялись.
    # UNIFIED-REPLY UR-06/UR-03 (05.11.2026, §4 owner_inputs): ревизия EVR4 —
    # функциональные поля оси поиска `knowledge_origin`/`search_intent` в
    # схеме L1 + один абзац их контракта. Причина: поля уже разбирались
    # (`direct_l1.normalize_l1_plan`) и уже управляли единым tool-этапом, но
    # канон о них молчал — модель их не заполняла, и в проде единственным
    # сигналом поиска оставалась runtime-политика. Прежние байты —
    # PREV_DIRECT_L1_PLANNER_EVR3. Правила/участие/внешние утверждения/профиль
    # решений и тексты владельца не менялись.
    # P0-GOAL-MEDIA (25.11.2026, P0 §2; P0I-GOAL-01/02, P0R-MEDIA-01/02):
    # ревизия P0GM — правило 7 различает конечный результат и материал
    # (заказ «разбери и напиши» больше не уходит в исследование вместо
    # продукта), добавлено необязательное поле `final_goal` в той же схеме и
    # два абзаца семантики (цель хода, действия с медиа: реплика в ответ на
    # медиа — не операция, запрошенное преобразование не подменяется другой
    # операцией). Прежние байты — PREV_DIRECT_L1_PLANNER_EVR6. Правила 1-6 и
    # 8-9, секции участия/уточнений/продолжения/задачи/внешних утверждений/
    # фазы/профиля/оси/памяти и тексты владельца не менялись.
    # P0T-REPLY-01 (28.11.2026, owner §190/192): ревизия R4 — секция «ВЫБОР
    # УЧАСТИЯ» больше не ограничена инициативой и называет источником цели
    # предоставленный контекст (окно или сообщение текущего хода), а не только
    # строки окна. Прежние байты — PREV_DIRECT_L1_PLANNER_P0GM (прод 2.58.273).
    # Правила/схема и прочие секции байт-в-байт.
    # LP-12-B (01.12.2026, §12.1): ревизия SC12 — правило 4 получает пять
    # смысловых приоритетов источников; прочие правила/секции/схема и тексты
    # владельца байт-в-байт. Прежние байты — PREV_DIRECT_L1_PLANNER_SC0.
    # 2.58.322: merged speech (historical_recall/summarization) with
    # moderation service_params — the code carries both instruction sets.
    # MODERATION-INTERACTION-CORE-01 live: model-owned relation to an open
    # checkout (new/continue/edit) in the same L1 plan.
    # DIRECT-CHAT-SEMANTIC/UNIFIED-REPLY (09.12.2026): own judgment and
    # continuation instead of recap/repeat; new edition of the intent-update
    # section. Previous bytes: PREV_DIRECT_L1_PLANNER_JUDGMENT_01.
    "direct.base.l1_planner": "l1-planner-residual-limits-01",
    # Режимы вербализатора (легаси-совместимость)
    "verbilizer.mode.casual": "mode-r1023",
    "verbilizer.mode.serious": "mode-r1023",
    # SPEECH-P0-A1 (25.10.2026, source-owner-p0-hotfix §3): режим разбора
    # больше не требует вывести отчёт полностью без сжатия — прямой ответ
    # первым, детали по запросу, перестройка разрешена.
    # P0-CORRECTIVE (25.10.2026, §3): добавлен запрет мета-вступлений и
    # навязанной отчётной структуры без просьбы (без лимитов длины).
    # WRITER-NO-META-FINAL (25.10.2026, probes_final2 §5: 5/8 ответов с
    # преамбулой): директива назвала фактические типы преамбул и место
    # ответа (первое содержательное предложение); те же байты едут в план
    # для research/casual, deep/auto — режимным блоком, ровно 1×.
    "verbilizer.mode.deep_research": "mode-no-meta-lexical",
    "verbilizer.mode.default": "mode-r1024",
    # Factcheck / Summary / поиск
    # EVOL W17b (02.11.2026): одиночный канон фактчека (путь fallback при сбое
    # стадии-1) получил то же правило фаз работы модели, что и Аналитик —
    # нормативное ядро общее (`FACTCHECK_PHASE_SCOPE_CORE`), заголовок секции
    # общий. Блок эталона `plans/docs/canon/architecture.md` (Section 72)
    # обновлён теми же байтами (пин сохранён). Прежние байты —
    # PREV_FACTCHECK_SINGLE_PHASE_SCOPE (= прод 2.58.147).
    # ASAP-FC-VOICE-01 / A (02.11.2026, §1 владельца, «что НЕ переносить»): из
    # одиночного канона снята директива «торопливое письмо» (навязанная
    # небрежная орфография); остальной текст байт-в-байт прежний, менялась
    # только нумерация оставшихся правил. Эталон Section 72 обновлён теми же
    # байтами. Прежние байты — PREV_FACTCHECK_SINGLE_VOICE01 (= прод 2.58.148,
    # d02776dec166).
    "factcheck.base.single": "factcheck-single-voice01",
    # EVOL W17 (02.11.2026, §6 владельца): канон Аналитика получил правило
    # фаз работы модели (prefill и decode — разные этапы, противоречия между
    # ними нет; сравнение только внутри одной фазы). Прежние байты —
    # PREV_FACTCHECK_ANALYST_PHASE_SCOPE (ступень + откат).
    # ASAP-FC-VOICE-01 / A (02.11.2026, §4): в ТОЙ ЖЕ JSON-схеме два
    # необязательных смысловых поля аналитика (inference_gap, counterpoint) —
    # третьей стадии нет. Прежние байты — PREV_FACTCHECK_ANALYST_VOICE01
    # (= прод 2.58.148, 806d6cc6af77).
    "factcheck.base.analyst": "factcheck-analyst-voice01-semantics",
    # EVOL §5 (W5, 31.10.2026): речевая директива раздела «Критический
    # разнос» — дословный текст владельца, редактируемый заводской промпт
    # (PG-ключ prompts.factcheck_critique_directive).
    "factcheck.critique.directive": "factcheck-critique-w5",
    # SMART-EXECUTION-RELIABILITY-01 §S13 (14.11.2026): служебная стадия
    # предмета фактчека (PG-ключ prompts.factcheck_subject_system_prompt).
    "factcheck.subject": "factcheck-subject-s13-p0-live-fix",
    # ASAP W1 (P0-F «точечно», SOUL1-CLOSE-R1 04.3): identity-фраза снята
    # с активного вербализатора фактчека; жанровые правила сохранены.
    # ASAP-FC-VOICE-01 / A (02.11.2026, §1-2 владельца): восстановлен
    # исторический аргументативный голос жанра (прямая полемика, разбор
    # логических разрывов, контраргументы, живые аналогии) и снят шаблон
    # подачи; стилевой суффикс — вариант блока A без запрета списков; Core/
    # Expression/Style доставляет единая точка сборки. Прежние байты —
    # PREV_FACTCHECK_VERBALIZER_VOICE01 (= прод 2.58.148, 42442333d77d).
    "factcheck.base.verbalizer": "factcheck-voice-historic-01",
    # CFG-07A-2 (20.10.2026): каноны НЕ-фактчек маршрутов вычищены
    # (safety-bypass/identity/hostility; ADR-1013-3) — метки бампнуты.
    "summary.base.single": "summary-cfg07a",
    "summary.base.editor": "summary-editor-r1025-hotfix4",
    "summary.base.narrator": "summary-narrator-legfix",
    "summary.base.l1_clusterizer": "summary-l1-clusterizer-asap41",
    # SPEECH-P0-B2 (25.10.2026, source-owner-p0-hotfix §4): L2 больше не
    # заказывает причинную драматургию/фантазию; факты/JSON/evidence целы.
    "summary.base.l2_writer": "summary-l2-writer-p0-factual",
    "summary.cover.style": "cover-style-default",
    "summary.cover.style_id": "cover-style-id-default",
    "search.base.system": "search-cfg07a",
    # P0-CHECKUP (24.10.2026, addendum §2): жанровый канон переписан
    # owner-редакцией; «СУТЬ АНАЛИЗА» — дословно.
    # SMART-CORRECTIVE-01 §8.5 / S6-ACTIVATION (15.11.2026, 2.58.203): текст
    # фабрики был исправлен в 2.58.202 (удалён Betterstack, добавлено
    # смешанное состояние), но метка оставалась прежней и релиз видел
    # ``PLAN_NOOP`` — действующий глобальный промпт оставался старым. Сторож
    # сохранённой ручной редакции чата уже в проде (2.58.202), поэтому метка
    # бампнута: чат с живой ручной ревизией сохраняет свои байты
    # (``factory_superseded_manual``), глобальный слой и чаты без ручной
    # ревизии получают новую фабрику.
    "checkup.base.system": "checkup-p0-24-10-mixed-state",
    "youtube.base.system": "youtube-cfg07a",
    "youtube.base.video": "youtube-video-cfg07a",
    "web.base.system": "web-cfg07a",
    "memory.extract": "extract-etl",
    "memory.compress": "compress-canon",
    # Внутренние стадии с собственными версиями канона
    "internal.episodes.extract": "episodes_extract-1",
    "internal.episodes.confirm": "continuation_confirm-1",
    # Внутренние machine-стадии (текст в модуле, версии нет — только sha)
    "internal.dream.distill": "dream-distill",
    "internal.dream.deep_sleep_bridge": "deep-sleep-bridge",
    "internal.dream.persona_evolution": "persona-evolution",
    # SPEECH-P0-B2 (25.10.2026, source-owner-p0-hotfix §4): лор/летопись —
    # только факты из данных, без «эпичности», «усиления» и импровизации;
    # юмор сохраняется, но шутка не становится фактом.
    "internal.lore.init": "lore-init-p0-factual",
    "internal.lore.merge": "lore-merge-p0-factual",
    "internal.lore.story": "lore-story-p0-factual",
    # ASAP5 W1 (27.10.2026, source-2026-10-26 §4/§6/§8): каноны ностальгии —
    # директива владельца §8 дословно (повод/связь, запрет склейки, промолчать
    # при несостоявшейся мысли), provenance «Переслано» (§6) и форма отказа
    # ровно UNCHANGED без публикации текста-самоотказа (§5). Прежние байты —
    # PREV_NOSTALGIA_PROMPT_1026 / PREV_NOSTALGIA_CORE_CANON_1026.
    "internal.nostalgia.candidate": "nostalgia-nost-rework-w2",
    "internal.dossier.system": "dossier-system",
    "internal.dossier.layer_a": "dossier-layer-a",
    "internal.dossier.layer_b": "dossier-layer-b",
    "internal.vision.analysis": "vision-analysis",
    "internal.self_reflection": "self-reflection",
    "internal.initiative_observer": "initiative-observer-goal-no-cap",
    "internal.direct_orchestrator": "direct-orchestrator",
    "internal.anticliche.extract": "anticliche-extract",
    # Слои стиля/идентичности (W2/W3 владельцы)
    "identity.no_ai_disclosure": "no-ai-disclosure",
    "identity.self_model_false_block": "self-model-false-block",
    "identity.character_rules": "character-rules-mca08",
    "style.anti_bot": "anti-bot-r1022",
    "style.asymmetry": "asymmetry-r1022",
    "style.typography": "typography-r1023",
    "style.bot_knowledge": "bot-knowledge-r1021",
    # SOUL-1 (W3): hint Speech Style Policy (SOUL-16.1.2/16.4.1)
    "style.policy.hint": "style-hint-soul16-w3",
    "style.format.plain_html": "format-plain-html-table",
    "style.format.plain_text": "format-plain-text",
    "style.format.rich": "format-rich",
    "retry.cliche": "retry-cliche-r1022",
    "retry.form_guard": "retry-form-guard-mca08",
    "retry.numeric_claim": "retry-numeric-mca15",
    "response.extent.micro": "extent-r1023",
    "response.extent.compact": "extent-r1023",
    "response.extent.normal": "extent-r1023",
    "response.extent.detailed": "extent-r1023",
    "response.extent.longform": "extent-r1023",
    "response.extent.exhaustive": "extent-r1023",
    # Управляемые пользовательские шаблоны
    "message.image_generation_fallback": "image-fallback-r1023",
    "message.clarify_media_target": "clarify-media-mca23",
    "message.smartmodule.phrases": "smartmodule-phrases-r1021",
    "message.smartmodule.chat_persona": "chat-persona-core-voice",
    # Personality Core (CORE-DOC): первоисточник характера.
    # v3 = ASAP W1 (22.10.2026, §3.2/§3.3 source-2026-10-22.md): фабрика =
    # готовый текст владельца байт-в-байт (без регулирования мата, без
    # SOUL-16-ремарки; токсичность/цинизм/абсурд сохранены как личность).
    # v2 (FIX-CORRECTIVE-FOLLOWUP, мат снят) — PREV_PERSONALITY_CORE_*_V2_TEXT;
    # v1 (авторский SOUL-02) — PREV_PERSONALITY_CORE_*; оба слепка в гварде
    # superseded-core (core_selection) не действуют из PG.
    "core.personality": "asap-core-full-v4",
    "core.personality.compact": "asap-core-compact-v4",
    # SOUL-1 (W4): приёмы Humor Craft, рамка few-shot и классификатор окна
    "humor.craft.common": "humor-craft-guard-h11",
    "humor.technique.absurd_escalation": "humor-technique-w4",
    "humor.technique.literalism": "humor-technique-w4",
    "humor.technique.deadpan": "humor-technique-w4",
    "humor.technique.bureaucratic_logic": "humor-technique-w4",
    "humor.technique.unexpected_analogy": "humor-technique-w4",
    "humor.few_shot.block": "humor-fewshot-w4",
    "experience.humor_window.system": "humor-window-classifier-w4",
    # SOUL-AMD.2.6 (W4): жанровые рамки авторских текстов
    "genre.nostalgia.rules": "genre-nostalgia-w4",
    "genre.dream.rules": "genre-dream-w4",
    "genre.lore.rules": "genre-lore-w4",
    "genre.story.rules": "genre-story-w4",
    # EVOL-018 (W2A): отставшие шаблоны, включённые в реестр (grep-аудит).
    "summary.l2.reviewer": "summary-l2-reviewer-w2a",
    "summary.l2.reviser": "summary-l2-reviser-w2a",
    "summary.l1.anchors": "summary-l1-anchors-w2a",
    # EVOL-006 (W4): промпт-экстрактор фактов получил контракт
    # «класс/долговечность/атрибуция» (durable_fact … communication_pattern,
    # subject_type world|topic|character, basis/source_message_ids).
    # Текст изменён → метка и печать подняты вместе (fail-closed §1.3).
    "memory.fact_extract": "fact-extract-evol006",
    "internal.observer_digest": "observer-digest-w2a",
    "internal.experience.semantic": "experience-semantic-w2a",
    "style.metatext_retry": "metatext-retry-w2a",
    "internal.image_probe": "image-probe-w2a",
    "internal.image_stage": "image-stage-w2a",
    # EVOL-018 (W2B, ревью F3): живые LLM-инструкции расширенного аудита.
    # FC-04 (corrective 05.11.2026): бамп меток ревизии (правило mixed/causality).
    "temporal.analyst": "temporal-analyst-fc-basis-date-2026-12-25",
    "temporal.validator": "temporal-validator-fc04-corrective-p0-live-fix3",
    "temporal.fallback": "temporal-fallback-fc08",
    "memory.fact_retry": "fact-retry-evol006",
    "memory.memorize_compress": "memorize-compress-w2b",
    "memory.chat_rag_rerank": "chat-rag-rerank-w2b",
    "search.rerank": "search-rerank-w2b",
    "direct.history_segment": "history-segment-w2b",
    "cover.scene_verify": "scene-verify-w2b",
    # EVOL-014: заводские промпты инициативных мемов.
    "initiative.meme.image": "meme-image-evol014",
    # MEME-PIPELINE-REFactor-01: у выжимки снят потолок длины (текст изменён),
    # появился отдельный блок этапа B.
    "initiative.meme.summary": "meme-summary-nolimit-01",
    "initiative.meme.joke": "meme-joke-evol014",
    # SMART-EXECUTION-RELIABILITY-01 §G: финальная фаза инструментального
    # исследования (ответ по накопленным данным, отказы/непроверенное).
    "direct.tool_finalize": "tool-finalize-g1",
    # SHOP-EXEC (2.58.297): постоянная системная инструкция планировщика
    # купленного поручения (free text → typed v54 plan).
    # SHOP-REPLAN-RECOVERY-01 (2026-12-04): адресат через общий resolver-ref,
    # типизированный needs для недостающего параметра, $ref на любой
    # предыдущий шаг (message_ids).
    # LP-PLAN-INTERVAL-FORM-01 (2026-12-05): повтор выражается одним
    # deliver-шагом и запусками интервального/календарного триггера, а не
    # дублирующимися шагами одного запуска; компилятор отвергает структурно
    # идентичные deliver-шаги как неоднозначные.
    # SHOP-CONFLICT-MODEL-01 (2026-12-12): the plan now emits typed
    # ``claims`` for addressed behavior rules; server grammar validates
    # resource/dimension and the target stays trusted server context.
    # G2 rev12: claims carry an explicit ``scope`` (chat|user), so a whole-chat
    # rule has its own canonical server resource instead of being dropped.
    # SHOP-SCHEDULE-CALENDAR-01: the plan may mark a truly open-ended
    # interval/calendar task with ``indefinite`` (no fabricated far date).
    # SHOP-PRIVATE-WINDOWS-2026-12-23: targets.addressed_mention and
    # universal duplicate-name clarification contract.
    "shop.task_plan": "shop-task-plan-12",
    # SHOP-AGENTIC-EXECUTION-01 R8: semantic event meaning check.
    "shop.task_event.semantic": "shop-task-event-semantic-01",
    # LP-VOTING-POLICY-01's ``shop.vote_policy`` block was removed by the
    # 2026-12-08 owner contract: new votes use the deterministic server
    # majority/timer resolver and no LLM vote-policy prompt is active.
    # ADDRESSEE-RESOLUTION-01 (2026-12-04): реестр участников и точное
    # разрешение адресата вместо reply-only.
    # MODERATION-INDEFINITE-01 (2026-12-06): the model now emits an explicit
    # ``indefinite`` flag instead of encoding permanence as a huge duration.
    # MODERATION-FINAL-ACCEPT-FIX-255A: the 60235/255a integration changed the
    # prompt bytes (media/target semantics) without bumping the seal.  Record
    # the actual active edition; no prompt text is changed here.
    # MODERATION-FINAL-ACCEPT-01 r3: the parser gains the explicit
    # ``action_named`` fact (named action vs parameter-only continuation);
    # canonical owner/Writer prompts stay byte-identical.
    # MODERATION-MEDIA-SCOPE-01: media_restrict may carry a formal subset of
    # media kinds in match_media (no widening to all media).
    # SHOP-PRIVATE-WINDOWS-2026-12-23: target_refs all matching real
    # candidates for ambiguous names/inflections.
    "shop.moderation.intent": "shop-moderation-intent-12",
    # Editable pre-confirmation: one-field correction of the shown proposal.
    "shop.moderation.edit_intent": "shop-moderation-edit-intent-06",
    # LP-REQUEST-KIND-01 (05.12.2026): ``shop.natural_purchase.intent``
    # removed with the legacy pre-L1 classifier (contract P6d).
    # LP-SHOP-REACTION-01: separate channel-contract task for the personality
    # line next to a structured shop outcome. Character/Core/Style still come
    # from the existing speech composer.
    "shop.outcome.reaction": "shop-outcome-reaction-01",
}


# ═══════════════════════════════════════════════════════════════════════════
# 0.1 EVOL-016 — печати заводских ревизий (контракт §1.3)
# ═══════════════════════════════════════════════════════════════════════════
#: ``FACTORY_REVISION_SEALS[block_id] = (label, sha12(factory_text(block_id)))``
#: — вторая половина идентичности заводской ревизии. Метка («что это за
#: редакция») + печать содержимого («какие именно байты»). Правила:
#:   * сменился текст  → печать обновляется В ТОМ ЖЕ коммите, что и метка
#:     (иначе CI ``tests/test_evol018_prompt_audit.py`` падает);
#:   * сменилась метка без обновления печати (или наоборот) → fail-closed:
#:     релизная политика не пишет в БД (``integrity_reject``).
#: Первичное заполнение сгенерировано из кода этого worktree (EVOL-016 W2A),
#: хеши не выдумывались. Источник проверки — ``seal_integrity()``.
FACTORY_REVISION_SEALS: dict[str, tuple[str, str]] = {
    "direct.base.tool_phase": ("toolphase-runtime-evidence", "7a5aea1b73a4"),
    "direct.base.l2_writer": ("l2-writer-service-context-boundary",
                              "0de153f1c652"),
    "direct.base.synthesizer": ("synthesizer-r1023", "6bae7eb26bc3"),
    # P0T-REPLY-01 (28.11.2026, owner §190/192): секция «ВЫБОР УЧАСТИЯ»
    # получила область Direct и источник цели «окно или сообщение текущего
    # хода» (метка l1-planner-delivery-scope). Печать содержимого обновлена
    # вместе с текстом в том же коммите.
    # LP-12-B (01.12.2026): правило 4 (SC12) — метка
    # l1-planner-social-selection, печать 8e6536a6226d.
    # LP-ARCH A (04.12.2026): форма доставки (два поля схемы + абзац) —
    # метка l1-planner-delivery-shape, печать 6e4dab7eb3b5.
    # LEXR-1 (04.12.2026): явная форма ответа названа в правиле 8 (одно
    # короткое семантическое предложение: compact/micro, one_word) —
    # метка l1-planner-explicit-form, печать 1d3fac099fb2. Прежние байты —
    # PREV_DIRECT_L1_PLANNER_SC13.
    # ── LP-REQUEST-KIND-01 (05.12.2026): категория запроса в схеме L1
    # (request_kind/service_id/service_params) + абзац семантики — метка
    # l1-planner-request-kind, печать 9c0468a30fd4 (r3: admin_action описан
    # как существующая услуга модерации через голосование/грант, дубль из
    # managed_service убран). Прежние байты — PREV_DIRECT_L1_PLANNER_SC14.
    # DIRECT-CHAT-SPEECH-01 (06.12.2026, §§6/§7/§9): правило 7 различает
    # пересказ (summarization/summary) и разбор материала (research);
    # правило 8 отделяет подробность ответа от глубины разбора и запрещает
    # заранее заданные квоты; добавлены семантические секции про хронологию/
    # время (локальная подача, без произвольной границы утра) и про предмет/
    # автора/адресата/reply-родителя (третье лицо ≠ бот; гипотеза/шутка/
    # серьёзность по контексту). Печать 47a75214b9ad. Прежние байты —
    # PREV_DIRECT_L1_PLANNER_SC15.
    # 2.58.322 merged L1: history recall + per-topic counts + service_params.
    # SEM-P0 corrective (07.12.2026): ambiguous references use the existing
    # needs_clarification field; a quantitative per-topic ranking selects the
    # existing chat_memory counter via the optional topic_ranking flag.
    # DIRECT-CHAT-SEMANTIC/UNIFIED-REPLY (09.12.2026): new edition of the
    # intent-update section (own judgment/continuation, not recap/repeat);
    # previous active bytes stay as PREV_DIRECT_L1_PLANNER_JUDGMENT_01.
    # LP-RESIDUAL-LIMITS-CYCLE-01 (15.12.2026): active functional L1 schema
    # removes artificial goal-length wording; previous active bytes stay as
    # PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01.
    # R1 (2.58.340): the effective canon also drops the contradicting
    # self-mention rule (bot as addressee only / "ask who"); the seal covers
    # the combined speech + R1 bytes (ordinary-turn rule kept).
    # LP-RESIDUAL-LIMITS-CYCLE-01 (15.12.2026): functional L1 schema removes
    # artificial goal-length wording; new label and seal.
    "direct.base.l1_planner": ("l1-planner-residual-limits-01",
                               "5c9dee8a084a"),
    "verbilizer.mode.casual": ("mode-r1023", "60feacddfea8"),
    "verbilizer.mode.serious": ("mode-r1023", "0ffb292caf70"),
    "verbilizer.mode.deep_research": ("mode-no-meta-lexical", "81721f7406a9"),
    "verbilizer.mode.default": ("mode-r1024", "c633eb52f63c"),
    # EVOL W17b (02.11.2026): одиночный канон фактчека — то же правило фаз,
    # что у Аналитика (нормативное ядро общее).
    # ASAP-FC-VOICE-01 / A: из канона сняты директива «торопливое письмо» и
    # приоритет «своей логики» над первоисточником.
    "factcheck.base.single": ("factcheck-single-voice01", "dcbd765fb860"),
    # EVOL W17 (02.11.2026): правило фаз работы модели в каноне Аналитика.
    # ASAP-FC-VOICE-01 / A: те же байты расширены двумя необязательными
    # смысловыми полями (inference_gap, counterpoint) — печать обновлена.
    "factcheck.base.analyst": ("factcheck-analyst-voice01-semantics",
                               "ed4c7a642804"),
    # EVOL §5 (W5): печать дословной директивы раздела «Критический разнос».
    "factcheck.critique.directive": ("factcheck-critique-w5", "cfcd9009df17"),
    # SMART-EXECUTION-RELIABILITY-01 §S13 (14.11.2026): служебная стадия
    # предмета проверки; печать = sha12 код-канона S13.
    "factcheck.subject": ("factcheck-subject-s13-p0-live-fix", "ba33debd4c1e"),
    # ASAP-FC-VOICE-01 / A: канон голоса жанра (историческая манера, подача
    # без шаблона, честный входной контракт). Печать = sha12 новых байтов.
    "factcheck.base.verbalizer": ("factcheck-voice-historic-01",
                                  "45361c23221c"),
    "summary.base.single": ("summary-cfg07a", "e66c40b6acdf"),
    "summary.base.editor": ("summary-editor-r1025-hotfix4", "cbd95e5e2489"),
    "summary.base.narrator": ("summary-narrator-legfix", "497732fb2f71"),
    "summary.base.l1_clusterizer": ("summary-l1-clusterizer-asap41",
                                    "45117539651c"),
    "summary.base.l2_writer": ("summary-l2-writer-p0-factual", "3fce4bcd6370"),
    "summary.cover.style": ("cover-style-default", "19d2dd88086e"),
    "search.base.system": ("search-cfg07a", "3897cc7ad8b0"),
    # SMART-CORRECTIVE-01 §8.5 (S6-PROMPT, 14.11.2026): активный заводской
    # жанр очищен от устаревшего Betterstack и получил смысловую границу
    # смешанного состояния. Печать содержимого обновлена вместе с текстом.
    # S6-ACTIVATION (15.11.2026, 2.58.203): метка бампнута вместе с печатью —
    # без бампа релиз видел ``PLAN_NOOP`` и новая фабрика не доходила до
    # действующего глобального слоя. Сторож сохранённой ручной редакции
    # (owner §8.1) уже в проде с 2.58.202, поэтому бамп безопасен: ручной
    # текст чата не перетирается и остаётся байт-в-байт, заводская ревизия
    # пишется в историю с диагностикой ``factory_superseded_manual``.
    # Прежние байты — PREV_CHECKUP_P0_24_10_SYSTEM_PROMPT (история не
    # переписана).
    "checkup.base.system": ("checkup-p0-24-10-mixed-state", "3140bb364044"),
    "youtube.base.system": ("youtube-cfg07a", "f1bd9dcc9662"),
    "youtube.base.video": ("youtube-video-cfg07a", "8c23609d8433"),
    "web.base.system": ("web-cfg07a", "89a522e5ffa5"),
    "memory.extract": ("extract-etl", "3459d3580788"),
    "memory.compress": ("compress-canon", "746e75692d11"),
    "internal.episodes.extract": ("episodes_extract-1", "0d96157e626e"),
    "internal.episodes.confirm": ("continuation_confirm-1", "855e6bc14e3e"),
    "internal.dream.distill": ("dream-distill", "0b91f9b8cbc7"),
    "internal.dream.deep_sleep_bridge": ("deep-sleep-bridge", "ab6e326960a3"),
    "internal.dream.persona_evolution": ("persona-evolution", "7ddde52d0ac4"),
    "internal.lore.init": ("lore-init-p0-factual", "913da85bdeeb"),
    "internal.lore.merge": ("lore-merge-p0-factual", "5f02dfdae055"),
    "internal.lore.story": ("lore-story-p0-factual", "93315928c150"),
    "internal.nostalgia.candidate": ("nostalgia-nost-rework-w2",
                                     "49f914805247"),
    "internal.dossier.system": ("dossier-system", "b66951639993"),
    "internal.dossier.layer_a": ("dossier-layer-a", "e56763976ad3"),
    "internal.dossier.layer_b": ("dossier-layer-b", "e6f035eeb5b9"),
    "internal.vision.analysis": ("vision-analysis", "e3e4efb23349"),
    "internal.self_reflection": ("self-reflection", "a1d2a21721a3"),
    "internal.initiative_observer": ("initiative-observer-goal-no-cap",
                                     "3e4cb0c53d09"),
    "internal.direct_orchestrator": ("direct-orchestrator", "f05c11426a49"),
    "internal.anticliche.extract": ("anticliche-extract", "f8e60639b708"),
    "identity.no_ai_disclosure": ("no-ai-disclosure", "fad1b64a2f0c"),
    "identity.self_model_false_block": ("self-model-false-block",
                                        "d675f920eb45"),
    "identity.character_rules": ("character-rules-mca08", "00a09cf5e9ff"),
    "style.anti_bot": ("anti-bot-r1022", "52dced8da19b"),
    "style.asymmetry": ("asymmetry-r1022", "0e8445200baa"),
    "style.typography": ("typography-r1023", "3270d0220360"),
    "style.bot_knowledge": ("bot-knowledge-r1021", "87a768657fd3"),
    "style.policy.hint": ("style-hint-soul16-w3", "b98c2bb6b669"),
    "style.format.plain_html": ("format-plain-html-table", "fb84261930e2"),
    "style.format.plain_text": ("format-plain-text", "bdb8a3825b8b"),
    "style.format.rich": ("format-rich", "a48445702be3"),
    "retry.cliche": ("retry-cliche-r1022", "a89ffa304fe3"),
    "retry.form_guard": ("retry-form-guard-mca08", "ac1d16c4f105"),
    "retry.numeric_claim": ("retry-numeric-mca15", "96ace0a5641d"),
    "response.extent.micro": ("extent-r1023", "ea0a450a36aa"),
    "response.extent.compact": ("extent-r1023", "5c2c19523c24"),
    "response.extent.normal": ("extent-r1023", "a5146b0033b2"),
    "response.extent.detailed": ("extent-r1023", "e7e282f1e652"),
    "response.extent.longform": ("extent-r1023", "6f8748d6d569"),
    "response.extent.exhaustive": ("extent-r1023", "44ec6710284a"),
    "message.image_generation_fallback": ("image-fallback-r1023",
                                          "6d44377ebc87"),
    "message.clarify_media_target": ("clarify-media-mca23", "07498e837d55"),
    "message.smartmodule.phrases": ("smartmodule-phrases-r1021",
                                    "9d93e11979e4"),
    "message.smartmodule.chat_persona": ("chat-persona-core-voice",
                                         "231d75bfbbd4"),
    "core.personality": ("asap-core-full-v4", "5597c09dd5f8"),
    "core.personality.compact": ("asap-core-compact-v4", "8dbb8c10ddc6"),
    "humor.craft.common": ("humor-craft-guard-h11", "790ee33596ce"),
    "humor.technique.absurd_escalation": ("humor-technique-w4",
                                          "6a3e01146a34"),
    "humor.technique.literalism": ("humor-technique-w4", "a9d6cdaef326"),
    "humor.technique.deadpan": ("humor-technique-w4", "252f246f5ca4"),
    "humor.technique.bureaucratic_logic": ("humor-technique-w4",
                                           "6ec0a5c40375"),
    "humor.technique.unexpected_analogy": ("humor-technique-w4",
                                           "eec433aa2b56"),
    "humor.few_shot.block": ("humor-fewshot-w4", "bcda6bef6e01"),
    "experience.humor_window.system": ("humor-window-classifier-w4",
                                       "ed37c6c9fe0e"),
    "genre.nostalgia.rules": ("genre-nostalgia-w4", "4ae77e55b8f1"),
    "genre.dream.rules": ("genre-dream-w4", "b3dba89f2fed"),
    "genre.lore.rules": ("genre-lore-w4", "bfdeea75d807"),
    "genre.story.rules": ("genre-story-w4", "508d1a5578d4"),
    # Управляемые сообщения без человекочитаемой метки (семейство
    # managed_message): печать содержимого всё равно обязательна.
    "message.image_failure.disabled": ("", "b5c8b4fc09d5"),
    "message.image_failure.not_configured": ("", "ad4dadc0f7ec"),
    # IMG-ERROR-CLASS-01: классы по фактическому исходу внешнего вызова.
    "message.image_failure.payment_required": ("", "f3ca0640a55f"),
    "message.image_failure.authorization": ("", "955e0bdcc68c"),
    "message.image_failure.rate_limited": ("", "527f0ef27e01"),
    "message.image_failure.temporarily_unavailable": ("", "9cf3b1b488ad"),
    "message.image_failure.quota_exhausted": ("", "f435901ca31c"),
    "message.image_failure.unsupported": ("", "9dec2c9d140c"),
    "message.image_failure.unknown": ("", "786262718bb5"),
    "message.image_failure.delivery_failed": ("", "9f14a8cf06b8"),
    "message.image_failure.freq_limited": ("", "c23703ef0c4e"),
    "message.image_request.clarify": ("", "0e246b7071ff"),
    "message.checkup_fallback_notice": ("", "bcb7bc24e6cc"),
    # EVOL-018 (W2A): отставшие шаблоны, включённые в реестр (grep-аудит).
    "summary.l2.reviewer": ("summary-l2-reviewer-w2a", "ad56b7bcf655"),
    "summary.l2.reviser": ("summary-l2-reviser-w2a", "54ad7dd700b2"),
    "summary.l1.anchors": ("summary-l1-anchors-w2a", "fe0434bf0358"),
    "memory.fact_extract": ("fact-extract-evol006", "c41914057333"),
    "internal.observer_digest": ("observer-digest-w2a", "018df26e2762"),
    "internal.experience.semantic": ("experience-semantic-w2a", "f614eb40d3fc"),
    "style.metatext_retry": ("metatext-retry-w2a", "8a78b8ce197f"),
    "internal.image_probe": ("image-probe-w2a", "f3ec3cda586d"),
    "internal.image_stage": ("image-stage-w2a", "73b63febff17"),
    # EVOL-018 (W2B, ревью F3): живые LLM-инструкции расширенного аудита
    # (приватные имена + скобочные конкатенации без тройных кавычек).
    # FC-04 (corrective 05.11.2026): правило mixed/causality в analyst и
    # validator переписано — бамп метки ревизии и печати sha12 (seal).
    "temporal.analyst": ("temporal-analyst-fc-basis-date-2026-12-25", "9b29a8ce4d61"),
    "temporal.validator": ("temporal-validator-fc04-corrective-p0-live-fix3", "518956ab14f7"),
    "temporal.fallback": ("temporal-fallback-fc08", "c14641150137"),
    "memory.fact_retry": ("fact-retry-evol006", "e04f4b32ef63"),
    "memory.memorize_compress": ("memorize-compress-w2b", "fe2747b1f5cc"),
    "memory.chat_rag_rerank": ("chat-rag-rerank-w2b", "eb60769a4d16"),
    "search.rerank": ("search-rerank-w2b", "09a8999edd2d"),
    "direct.history_segment": ("history-segment-w2b", "c09094652f9d"),
    "cover.scene_verify": ("scene-verify-w2b", "507d915349e1"),
    # EVOL-014: печати sha12 заводского текста (сгенерированы из кода).
    "initiative.meme.image": ("meme-image-evol014", "f81fe7e4b505"),
    # MEME-PIPELINE-REFactor-01: текст выжимки больше не ограничивает длину.
    "initiative.meme.summary": ("meme-summary-nolimit-01", "175781ddfd7e"),
    "initiative.meme.joke": ("meme-joke-evol014", "2f30ca1f9a6b"),
    # SMART-EXECUTION-RELIABILITY-01 §G: заводская редакция финальной фазы.
    "direct.tool_finalize": ("tool-finalize-g1", "8edac2662468"),
    # SHOP-EXEC (2.58.297): shop task-plan compiler instruction.
    # SHOP-REPLAN-RECOVERY-01: addressee ref seam + typed needs + any prior
    # step result (message_ids) → label/seal bumped together.
    # ADDRESSEE-RESOLUTION-01: roster refs / explicit target fields in the
    # moderation intent → its own label/seal pair.
    # EDITABLE-PRECONFIRM: one-field correction prompt → its own pair.
    "shop.task_plan": ("shop-task-plan-12", "d1e10dd1ca57"),
    "shop.task_event.semantic": ("shop-task-event-semantic-01",
                                 "832ba84cd286"),
    # ``shop.vote_policy`` seal was removed with the inactive planner prompt
    # (owner contract 2026-12-08).
    "shop.moderation.intent": ("shop-moderation-intent-12", "b7928def15b4"),
    "shop.moderation.edit_intent": ("shop-moderation-edit-intent-06",
                                    "200455ab1dd4"),
    # LP-REQUEST-KIND-01 (05.12.2026): legacy ``shop.natural_purchase.intent``
    # seal removed with its prompt block (contract P6d).
    # LP-SHOP-REACTION-01: dedicated outcome-reaction task (facts-only JSON
    # input, one in-character line, no invented numbers/refund promises).
    "shop.outcome.reaction": ("shop-outcome-reaction-01", "459b78e595cd"),
}

#: Явные исключения grep-аудита EVOL-018 (контракт §1.7 п.4): имя константы
#: → причина в одну строку. Пустая причина/ложное имя → тест аудита падает.
#: Константы, НЕ уходящие в LLM (ложные срабатывания эвристики), перечисляются
#: здесь ТОЛЬКО с реальной причиной; «отставший» настоящий шаблон регистрируется
#: через ``declare_prompt``, а не прячется в allowlist.
PROMPT_AUDIT_ALLOWLIST: dict[str, str] = {
    # Названа *PROMPT, но является Selenium-локатором для WebFetch-инструмента
    # (не инструкция модели, в LLM-запрос не собирается).
    "FETCH_PROMPT_XPATH": "web fetch tool: css/xpath locator, not an LLM template",
    # Ревью F3: текст КНОПКИ подтверждения отправки медиа (UI-лейбл, не
    # инструкция модели; в LLM-запросы не собирается).
    "_QUALITY_PROMPT": "media_send: confirmation button label, not an LLM instruction",
    # SMART-EXECUTION-RELIABILITY-01 (14.11.2026): вид ресурса prompt_readback
    # (`RESOURCE_KIND_PROMPT = "prompt"`) — тип ресурса, не инструкция модели.
    "RESOURCE_KIND_PROMPT": "prompt_readback: resource kind label, not an LLM instruction",
}


def seal_integrity() -> dict[str, str]:
    """Код нарушения печати по каждому блоку (пусто в значении = цело).

    Возможные коди: ``seal_missing`` (блок с текстом без печати),
    ``seal_text_changed`` (текст сменился, метка та же — печать не бампнута),
    ``seal_label_without_text`` (метка сменилась, печать не обновлена),
    ``seal_unknown_block`` (печать для блока, которого нет в реестре).
    Проверяется CI-тестом ``tests/test_evol018_prompt_audit.py`` и релизной
    политикой при старте (fail-closed: сломанная печать запрещает запись).
    """
    problems: dict[str, str] = {}
    known: set[str] = set()
    for spec in all_blocks():
        known.add(spec.block_id)
        text = _factory_text_raw(spec.block_id)
        if not text:
            continue
        seal = FACTORY_REVISION_SEALS.get(spec.block_id)
        label = FACTORY_REVISION_LABELS.get(spec.block_id, "")
        if seal is None:
            problems[spec.block_id] = "seal_missing"
        elif seal[1] != sha12(text):
            problems[spec.block_id] = (
                "seal_label_without_text" if seal[0] != label
                else "seal_text_changed")
        elif seal[0] != label:
            problems[spec.block_id] = "seal_label_without_text"
    for block_id in FACTORY_REVISION_SEALS:
        if block_id not in known:
            problems[block_id] = "seal_unknown_block"
    return {k: v for k, v in problems.items() if v}


def sealed_factory_revision(block_id: str) -> str:
    """``fac:<sha12(метки)>`` по печати (идентичность заводской ревизии).

    Пустая строка — блок без метки/печати (управляемые сообщения): их
    релизная активация не ведётся, они версионируются печатями и CI.
    """
    seal = FACTORY_REVISION_SEALS.get(block_id)
    if not seal or not seal[0]:
        return ""
    return FACTORY_PREFIX + sha12(seal[0])


#: Эвристика grep-аудита (EVOL-018, контракт §1.7 п.4): присваивания
#: ``NAME_PROMPT = ...`` и ``NAME_SYSTEM = '''...'''`` (>80 символов тройной
#: кавычкой). ``module.attr`` обязан встречаться в ``code_source`` блока
#: либо входить в ``PROMPT_AUDIT_ALLOWLIST`` с непустой причиной.
_AUDIT_NAME_RE = re.compile(
    r"^(_{0,2}[A-Z][A-Z0-9_]*(?:PROMPT|SYSTEM))\s*(:?=)\s*(.*)$", re.M)
_AUDIT_SCAN_MODULES = ("services", "handlers")
_AUDIT_SKIP_FILES = frozenset({"prompt_migrations.py"})
# Ревью F3: контракт §1.7 разрешает пропуск только слепков PREV_*/LEGACY_*
# (байт-эталоны); приватные имена с ``_`` — полноценные инструкции
# (``_TEMPORAL_FALLBACK_SYSTEM`` и т.п.) и аудируются наравне с публичными.
_AUDIT_EXCLUDE_PREFIXES = ("PREV_", "LEGACY_")
# Technical traversal ceiling only: the test pins the real tree count and
# fails if the ceiling would cut the scan (combined candidate is 401 files).
_AUDIT_TREE_MAX_FILES = 512


def audit_unregistered_prompt_constants(root, *, blocks=None,
                                        allowlist=None,
                                        scan_paths=None) -> list[dict]:
    """Найти prompt-константы вне реестра (ограниченный, детерминированный).

    Сканируются ТОЛЬКО ``services/`` и ``handlers/`` (не tests/, не web/):
    известные модули сборки промптов этого репозитория, не repo-wide magic.
    ``blocks``/``allowlist`` — точки расширения для теста (по умолчанию
    реальный реестр и реальный allowlist). Возвращает список нарушений
    ``{module, attr, file, line, kind}``; тела переписки/f-string сборки
    запроса шаблонами НЕ считаются и не сканируются.
    """
    root = pathlib.Path(root)
    blocks = all_blocks() if blocks is None else blocks
    allowlist = PROMPT_AUDIT_ALLOWLIST if allowlist is None else allowlist
    registered: set[str] = set()
    for spec in blocks:
        if not spec.code_source:
            continue
        module_name, attr = spec.code_source.rsplit(".", 1)
        registered.add(spec.code_source)
        if spec.code_members == "*":
            registered.add(module_name + ".*")
        elif spec.code_members:
            members = (spec.code_members
                       if isinstance(spec.code_members, tuple)
                       else (spec.code_members,))
            for member in members:
                registered.add(module_name + "." + member)
    problems: list[dict] = []
    scanned = 0
    for sub in _AUDIT_SCAN_MODULES if scan_paths is None else scan_paths:
        directory = root / sub
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.py")):
            if scanned >= _AUDIT_TREE_MAX_FILES:
                break
            scanned += 1
            if path.name in _AUDIT_SKIP_FILES:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:     # pragma: no cover — нечитаемый файл
                continue
            module = f"{sub}.{path.stem}"
            for match in _AUDIT_NAME_RE.finditer(text):
                name, _eq, value = match.groups()
                if name.startswith(_AUDIT_EXCLUDE_PREFIXES):
                    continue
                if name in allowlist:
                    if not str(allowlist.get(name) or "").strip():
                        problems.append({"module": module, "attr": name,
                                         "file": str(path),
                                         "line": text[:match.start()].count(
                                             "\n") + 1,
                                         "kind": "allowlist_empty_reason"})
                    continue
                # Ревью F3: скобочная конкатенация — значение на нескольких
                # строках (NAME = ("…" "…")); берём блок до балансной скобки.
                paren_block = value.lstrip().startswith("(")
                if paren_block:
                    depth = 0
                    block_lines: list[str] = []
                    base_line = text[:match.start()].count("\n") + 1
                    for ln in text[match.start():].splitlines():
                        block_lines.append(ln)
                        depth += ln.count("(") - ln.count(")")
                        if depth <= 0 and len(block_lines) > 1:
                            break
                    value = "\n".join(block_lines)
                    line_no = base_line
                else:
                    line_no = text[:match.start()].count("\n") + 1
                long_triple = ('"""' in value) or ("'''" in value)
                # Ревью F3: кандидат — сам факт именованной *_SYSTEM-сборки
                # длиннее 80 символов источника (в т.ч. скобочная конкатенация
                # без тройных кавычек — temporal_factcheck.TEMPORAL_*); для
                # одиночной строки тройная кавычка остаётся сигналом шаблона.
                is_candidate = (
                    name.endswith("PROMPT")
                    or (name.endswith("SYSTEM") and len(value) > 80
                        and (long_triple or paren_block)))
                if not is_candidate:
                    continue
                if module + "." + name in registered \
                        or module + ".*" in registered:
                    continue
                problems.append({
                    "module": module, "attr": name, "file": str(path),
                    "line": line_no,
                    "kind": "unregistered_prompt_constant"})
    return problems


def revision_id_for(block_id: str, scope: str, chat_id: int | None,
                    origin: str, content_sha12: str) -> str:
    """Идентичность ревизии (контракт §1.2): ``rev:sha12(домен+текст)``.

    Повторный импорт того же текста (тот же scope/origin) даёт ТОТ ЖЕ
    revision_id → ``ON CONFLICT DO NOTHING`` делает дубликаты невозможными:
    две одинаковые ручные правки — одна неизменяемая ревизия.
    """
    domain = f"{block_id}\0{scope}\0{int(chat_id or 0)}\0{origin}\0{content_sha12}"
    return "rev:" + sha12(domain)


# ═══════════════════════════════════════════════════════════════════════════
# 0.2 EVOL-016 — автомат активации (чистая функция, контракт §1.4)
# ═══════════════════════════════════════════════════════════════════════════

#: Действия плана активации.
PLAN_NOOP = "no_op"                    # рестарт, та же заводская ревизия
PLAN_ACTIVATE = "activate"             # новая заводская метка → активировать
PLAN_INTEGRITY_REJECT = "integrity_reject"   # fail-closed: печать цела?
PLAN_LEGACY_CUTOVER = "legacy_cutover" # первый запуск: снимок → активация
#: Новая заводская метка при ЗАКРЕПЛЁННОМ владельцем scope (owner baseline):
#: ревизия — в историю, значение не пишется, указатель применённой метки
#: двигается (следующий рестарт — истинный no-op). Контракт EPIC-PV-UX §2.4 п.3.
PLAN_ACTIVATE_PINNED = "activate_pinned"
#: Новая заводская метка при АКТИВНОЙ авторской (ручной/восстановленной)
#: редакции без owner baseline: заводская ревизия — в историю, авторский
#: текст остаётся активным, указатель двигается (рестарт — истинный no-op).
#: Это провенанс-граница: известный заводской канон апгрейдится, авторский
#: текст не перетирается без явной активации владельца.
PLAN_PRESERVE_ACTIVE = "preserve_active"

#: Виды записей журнала активаций (контракт §1.2). ``restart`` строку не пишет.
#: ``baseline_assign``/``baseline_clear`` — owner baseline (указатель, не текст);
#: ``baseline_restore``/``factory_restore`` — явные активации эталона;
#: ``chat_inherit_reset`` — снятие чатового override со снимком текста.
ACTIVATION_KINDS = ("legacy_import", "deploy_activate", "manual_edit",
                    "manual_rollback", "manual_forward", "integrity_reject",
                    "baseline_assign", "baseline_clear", "baseline_restore",
                    "chat_inherit_reset", "factory_restore")

#: Исходы записи активации. ``recorded`` — событие журнала, которое НЕ двигает
#: «активную ревизию» (``read_applied`` читает только applied/skipped_same):
#: смена owner baseline не активирует текст и безопасна для отката кода.
ACTIVATION_OUTCOMES = ("applied", "skipped_same", "skipped_empty", "failed",
                       "recorded")

#: Происхождение ревизий. Других значений нет (контракт §1.2).
REVISION_ORIGINS = ("factory", "manual", "restored", "legacy")


@dataclasses.dataclass(frozen=True)
class ActivationPlan:
    """Решение автомата для одного блока на одном scope (без I/O)."""

    action: str                     # PLAN_* константа
    kind: str                       # ACTIVATION_KINDS
    outcome: str = ""               # ACTIVATION_OUTCOMES (для reject/empty)
    reason: str = ""                # код причины (без текстов промптов)
    code_revision: str = ""         # fac:<sha12(label)> из кода
    applied_revision: str = ""      # fac:<sha12(label)> из журнала


def activation_plan(*, code_label: str, sealed_sha: str, text_sha12: str,
                    applied_factory_revision: str, has_import: bool,
                    pinned: bool = False,
                    active_manual: bool = False) -> ActivationPlan:
    """Автомат активации заводской ревизии (контракт §1.3/§1.4, чистая).

    Вход: метка из кода, печать из кода, фактический sha заводского текста,
    применённая заводская ревизия журнала (``fac:<sha12(метки)>``), есть ли
    legacy-снимок, закреплён ли scope владельцем (``pinned`` — существует
    owner baseline этого scope), и активна ли авторская редакция
    (``active_manual`` — активный указатель ведёт на manual/restored-ревизию,
    чьи байты совпадают с текущим текстом и не являются известным каноном).
    Выход — одно действие. Сравнение строк с PREV_*/канонами запрещено и
    здесь отсутствует: «новая заводская ревизия» = сменившаяся МЕТКА при
    целой печати содержимого, не сам факт другого sha и не рестарт.

    ``active_manual=True`` — провенанс-граница: новая заводская метка не
    перетирает авторскую редакцию; ревизия пишется в историю, активный текст
    сохраняется. Известный заводской канон (``active_manual=False``) по-прежнему
    апгрейдится. Явная активация владельца/baseline обрабатывается выше.

    ``pinned=False``/``active_manual=False`` (по умолчанию) сохраняют прежнюю
    семантику релиза: существующие вызовы и тесты валидны без изменений.
    """
    code_revision = (FACTORY_PREFIX + sha12(code_label)) if code_label else ""
    # 1) Fail-closed: печать не соответствует байтам кода (текст правили без
    #    бампа метки, или метку бампнули без обновления печати). БД не трогаем.
    if not code_label:
        return ActivationPlan(PLAN_NOOP, "manual_edit", "skipped_same",
                              "no_label_managed_block", "", "")
    if text_sha12 != sealed_sha:
        return ActivationPlan(
            PLAN_INTEGRITY_REJECT, "integrity_reject", "failed",
            "integrity_label_unchanged", code_revision,
            applied_factory_revision)
    # 2) Рестарт с той же применённой ревизией: no-op — ручная правка и
    #    откат, сделанные после этой ревизии, остаются активными. Проверка
    #    стоит ПЕРЕД pinned: иначе закреплённый scope писал бы событие на
    #    каждом рестарте вместо истинного no-op.
    if applied_factory_revision == code_revision:
        return ActivationPlan(PLAN_NOOP, "deploy_activate", "skipped_same",
                              "restart_same_revision", code_revision,
                              applied_factory_revision)
    # 3) Закреплённый владельцем scope (owner baseline): новая поставка кода
    #    попадает в историю, но не перетирает ни baseline, ни активный ручной
    #    текст (§2.4 п.3). Указатель применённой метки двигается — следующий
    #    рестарт остаётся истинным no-op.
    #    РЕВЬЮ PVR-S2 N1: эта ветка обязана стоять ВЫШЕ cutover. Иначе scope
    #    с назначенной базовой, но без значения и без маркера импорта (ревизия
    #    пришла через copy-to-global, а `capture_pre_versioning_values` нечего
    #    было импортировать) уходил в `PLAN_LEGACY_CUTOVER` и первый размеченный
    #    релиз писал заводской текст: pinned-защита молча не срабатывала.
    if pinned:
        return ActivationPlan(PLAN_ACTIVATE_PINNED, "deploy_activate",
                              "skipped_same", "factory_superseded_pinned",
                              code_revision, applied_factory_revision)
    # 3b) Активная авторская редакция без owner baseline: новая метка не
    #     перетирает её. Заводская ревизия едет в историю, указатель метки
    #     двигается, следующий рестарт — истинный no-op. Известный заводской
    #     канон сюда не попадает (active_manual=False) и апгрейдится ниже.
    if active_manual:
        return ActivationPlan(PLAN_PRESERVE_ACTIVE, "deploy_activate",
                              "skipped_same", "factory_superseded_manual",
                              code_revision, applied_factory_revision)
    # 4) Первый запуск механизма: снять legacy-снимок, затем активировать.
    if not has_import:
        return ActivationPlan(PLAN_LEGACY_CUTOVER, "legacy_import", "",
                              "cutover", code_revision,
                              applied_factory_revision)
    # 5) Деплой с новой меткой: заводской текст становится активным даже
    #    поверх ручной правки (она остаётся ревизией в истории).
    return ActivationPlan(PLAN_ACTIVATE, "deploy_activate", "applied",
                          "new_factory_revision", code_revision,
                          applied_factory_revision)


# ── 0.3 Состояние релизной политики на процесс ──────────────────────────────
#: После успешного cutover/apply журнал активаций — источник правды об активной
#: ревизии; persisted-текст PG больше не «удерживается» за отсутствие
#: провенанса (контракт §1.6: активный PG-текст и есть эффективный текст).
_RELEASE_POLICY_ACTIVE = False

#: Блоки, снятые с регистрации (переименованы/удалены): ревизии остаются
#: читаемыми с ``retired=true``; осиротевший активный указатель не молчит.
_RETIRED_BLOCK_IDS: frozenset[str] = frozenset()


def set_release_policy_active(active: bool) -> None:
    """Переключить политику провенанса (вызывает релизная проводка старта)."""
    global _RELEASE_POLICY_ACTIVE
    _RELEASE_POLICY_ACTIVE = bool(active)


def release_policy_active() -> bool:
    """Активна ли журнал-политика (persisted-текст = эффективный слой)."""
    return _RELEASE_POLICY_ACTIVE


def set_retired_blocks(block_ids) -> None:
    """Отметить снятые с регистрации блоки (вызывает релизная проводка)."""
    global _RETIRED_BLOCK_IDS
    _RETIRED_BLOCK_IDS = frozenset(block_ids or ())


def retired_blocks() -> frozenset[str]:
    return _RETIRED_BLOCK_IDS


# ═══════════════════════════════════════════════════════════════════════════
# 1. Спецификация блока реестра
# ═══════════════════════════════════════════════════════════════════════════

@dataclasses.dataclass(frozen=True)
class PromptBlockSpec:
    """Одна речевая/поведенческая инструкция реестра (SOUL-AMD.3.2).

    ``pg_key`` — ключ ``bot_settings`` (если блок PG-управляем); ``code_source``
    — ``module.attr`` (+ ``code_index``/``code_call``) для фабричного текста.
    Ровно один из них должен давать текст: реестр не дублирует содержимое.

    ``pg_doc_field`` — блок живёт не скаляром, а ПОЛЕМ JSON-документа по
    ``pg_key`` (Personality Core: ``character.core`` → ``full_text`` /
    ``compact_text``, ``design-source-of-truth`` §2.1). Резолв/запись такого
    блока идут через документ, но фабричная редакция — тот же код-канон.
    """

    block_id: str                  # стабильный ID (никаких автогенераций)
    purpose: str                   # назначение простыми словами
    family: str                    # direct|factcheck|summary|search|style|...
    scope: str                     # global | global_chat | code
    pg_key: str | None
    code_source: str | None
    consumers: tuple[str, ...]     # кто читает (file:line из аудита)
    composition_point: str         # место композиции (слой/профиль/стадия)
    enabled_by: str                # гейт/флаг, если есть (иначе "")
    migration: str                 # factory|managed_message|registered_pending:<lane>
    owner_lane: str                # слайс-владелец дальнейших изменений
    speech: bool                   # True — влияет на речь пользователю
    legacy_persona: bool = False   # несёт старую личность («токсичный бот»)
    ui: str = "catalog"            # catalog|catalog_pending|code_only
    code_index: str | None = None  # индекс в dict-константе (extent-блоки)
    code_call: bool = False        # code_source — функция без аргументов
    code_members: tuple[str, ...] | str | None = None  # "*" — все UPPER-str
    note: str = ""
    pg_doc_field: str = ""         # поле JSON-документа pg_key (Core)


# ── 1.1 PG-управляемые ключи каталога: метаданные по ключу ──────────────────
# Ключи берутся из ``param_catalog`` (категория ``prompts``) — единый источник
# (второй список ключей = «скрытая инструкция»). Здесь только метаданные.
_PG_BLOCK_META: dict[str, dict] = {
    "prompts.direct_chat_system_prompt": dict(
        block_id="direct.base.tool_phase", family="direct",
        purpose="База канала Direct (tool-phase, §3.6): чтение контекста, "
                "достоверность, граница этапа; отношения, инструменты, "
                "анти-галлюцинации, правило полноты. Личность не задаёт.",
        consumers=("direct_chat_service.py:2360", "direct_chat_service.py:4593",
                   "prompt_composer(channel_contract)"),
        composition_point="speech_plain/tool_phase (слой channel_contract)",
        enabled_by="", speech=True, legacy_persona=True, scope="global_chat",
        ui="catalog"),
    "prompts.direct_chat_verbalizer_system_prompt": dict(
        block_id="direct.base.l2_writer", family="direct",
        purpose="Канон L2 Writer/Вербализатора Direct (§3.1): контекст и план "
                "→ готовый ответ; личность/типографика — отдельные слои "
                "(Core/Expression/Style), JSON пользователю не отправляется.",
        consumers=("direct_chat_service.py:4082", "direct_chat_service.py:4311",
                   "direct_chat_service.py:7774"),
        composition_point="speech_plain/l2_writer+system2_stage2 (channel_contract)",
        enabled_by="SMART_VERBALIZER_MODES_ENABLED (OFF → legacy PREV-канон)",
        speech=True, legacy_persona=True, scope="global", ui="catalog"),
    "prompts.direct_chat_synthesizer_system_prompt": dict(
        block_id="direct.base.synthesizer", family="direct",
        purpose="Stage-1 Синтезатора System2: сырые логи инструментов → "
                "строгий JSON-справка (машинная стадия, без Core).",
        consumers=("direct_chat_service.py:4283",),
        composition_point="machine_json/system2_stage1 (channel_contract)",
        enabled_by="", speech=False, scope="global", ui="catalog"),
    "prompts.direct_l1_planner_system_prompt": dict(
        block_id="direct.base.l1_planner", family="direct",
        purpose="L1 Planner Direct/Initiative: JSON-план (action/extent/tone/"
                "tool_policy), плановик НЕ пишет прозу.",
        consumers=("direct_chat_service.py:3709", "direct_chat_service.py:7550"),
        composition_point="machine_json/l1_planner (channel_contract)",
        enabled_by="", speech=False, scope="global", ui="catalog"),
    "prompts.verbilizer_mode_casual": dict(
        block_id="verbilizer.mode.casual", family="direct",
        purpose="Режим CASUAL (легаси-совместимость; длину задаёт extent-блок).",
        consumers=("prompt_style_blocks.py:216",),
        composition_point="speech_plain/l2_writer (mode-блок)",
        enabled_by="SMART_VERBALIZER_MODES_ENABLED",
        speech=True, legacy_persona=False, scope="global", ui="catalog"),
    "prompts.verbilizer_mode_serious": dict(
        block_id="verbilizer.mode.serious", family="direct",
        purpose="Режим SERIOUS: грамотно и по делу (легаси-совместимость).",
        consumers=("prompt_style_blocks.py:216",),
        composition_point="speech_plain/l2_writer (mode-блок)",
        enabled_by="SMART_VERBALIZER_MODES_ENABLED",
        speech=True, scope="global", ui="catalog"),
    "prompts.verbilizer_mode_deep_research": dict(
        block_id="verbilizer.mode.deep_research", family="direct",
        purpose="Режим DEEP_RESEARCH: полный структурированный отчёт.",
        consumers=("prompt_style_blocks.py:216",),
        composition_point="speech_rich/l2_writer (mode+format блоки)",
        enabled_by="SMART_VERBALIZER_MODES_ENABLED",
        speech=True, legacy_persona=True, scope="global", ui="catalog"),
    "prompts.verbilizer_default_mode": dict(
        block_id="verbilizer.mode.default", family="direct",
        purpose="Резервный режим на сбойном пути (Stage-1 не дал "
                "response_mode). Штатный роутинг не перехватывает.",
        consumers=("prompt_style_blocks.py:222",),
        composition_point="speech_plain/l2_writer (fail-safe)",
        enabled_by="", speech=True, scope="global", ui="catalog"),
    "prompts.factcheck_system_prompt": dict(
        block_id="factcheck.base.single", family="factcheck",
        purpose="Одностадийный фактчек (legacy-путь): разбор наброса, "
                "вердикт, пруфы. Публикация — человеческий текст.",
        consumers=("factcheck_service.py:181",),
        composition_point="speech_plain/factcheck_single (channel_contract)",
        enabled_by="", speech=True, legacy_persona=True, scope="global",
        ui="catalog"),
    "prompts.factcheck_analyst_system_prompt": dict(
        block_id="factcheck.base.analyst", family="factcheck",
        purpose="Аналитик фактчека (машинная стадия): строгий JSON с "
                "доказательствами и response_mode.",
        consumers=("factcheck_service.py:223",),
        composition_point="machine_json/factcheck_analyst",
        enabled_by="", speech=False, scope="global", ui="catalog"),
    "prompts.factcheck_verbalizer_system_prompt": dict(
        block_id="factcheck.base.verbalizer", family="factcheck",
        purpose="Публичная подача вердикта фактчека по JSON-разбору.",
        consumers=("factcheck_service.py:251", "factcheck_service.py:726"),
        composition_point="speech_plain/factcheck_publication",
        enabled_by="", speech=True, legacy_persona=True, scope="global",
        ui="catalog"),
    # EVOL §5 (W5, 31.10.2026; review-fix B1/B2): речевая директива раздела
    # «Критический разнос» — теперь PG-управляемый заводской промпт каталога
    # (ключ `prompts.factcheck_critique_directive`, группа prompts_factcheck).
    # Единственная точка объявления блока: метадата каталога ниже (без второго
    # `declare_prompt` в _CODE_BLOCKS — иначе блок был бы объявлен дважды).
    # Читается `factcheck_prompts.resolve_critique_directive` через реестр.
    "prompts.factcheck_critique_directive": dict(
        block_id="factcheck.critique.directive", family="factcheck",
        purpose="Речевая директива раздела «Критический разнос» публичного "
                "ответа фактчека: как резко и в каком голосе критиковать "
                "УЖЕ установленную ошибку тезиса. Семантический guard "
                "(только ошибочные части, без выдуманного разгрома) живёт в "
                "коде, не в этом тексте.",
        consumers=("factcheck_prompts.py:resolve_critique_directive",),
        composition_point="speech_plain/factcheck_critique_section",
        enabled_by="flags.factcheck_critique_section_enabled", speech=True,
        scope="code", owner_lane="W5-EVOL", ui="catalog"),
    # SMART-EXECUTION-RELIABILITY-01 §S13 (14.11.2026): служебная (машинная)
    # стадия определения предмета фактчека. Правка — через каталог промптов
    # (`prompts.factcheck_subject_system_prompt`), код-дефолт — канон S13.
    "prompts.factcheck_subject_system_prompt": dict(
        block_id="factcheck.subject", family="factcheck",
        purpose="Служебная стадия фактчека: определить точный предмет проверки "
                "по исходному материалу и тексту пользователя (data-only JSON; "
                "не речь пользователю).",
        consumers=("factcheck_orchestrator.py:521",),
        composition_point="machine_json/factcheck_subject",
        enabled_by="", speech=False, scope="code",
        owner_lane="W-SMART-S13", ui="catalog"),
    # MEME-PIPELINE-REFactor-01 (§3 ТЗ, P2): два РЕДАКТИРУЕМЫХ промпта
    # мем-пайплайна. До этой полосы блоки объявлялись код-канонами без
    # `pg_key` (`ui="catalog_pending"`): ключей не было в каталоге,
    # `POST /api/config` отбивал их как неизвестные, карточка мемов честно
    # показывала шаблон read-only. Теперь ключ каталога есть, а рантайм
    # (`meme_initiative.effective_meme_prompt`) читает чат/hot-слои по этому
    # `pg_key` — правка действует без правки сервиса. Текст заводской
    # редакции не менялся (метка и печать те же).
    "prompts.meme_joke": dict(
        block_id="initiative.meme.joke", family="initiative",
        purpose="Этап B мем-пайплайна: из выжимки одного чата — короткий "
                "абсурдный прикол. Инструкция длины дописывается кодом "
                "ПОСЛЕ этого текста: правка в админке не отменяет потолок.",
        consumers=("meme_initiative.py:consider_chat",),
        composition_point="initiative/meme_joke",
        enabled_by="flags.meme_initiative_enabled", speech=False,
        scope="code", owner_lane="W1-MEME-P02", ui="catalog"),
    "prompts.meme_image": dict(
        block_id="initiative.meme.image", family="initiative",
        purpose="Шаблон промпта этапа C (генерация картинки): прикол "
                "подставляется на место {joke}, без плейсхолдера — "
                "дописывается в хвост. Потолок итогового промпта считает "
                "`resolve_meme_budget`, а не этот текст.",
        consumers=("meme_initiative.py:consider_chat",),
        composition_point="initiative/meme_image",
        enabled_by="flags.meme_initiative_enabled", speech=False,
        scope="code", owner_lane="W1-MEME-P02", ui="catalog"),
    "prompts.summary_system_prompt": dict(
        block_id="summary.base.single", family="summary",
        purpose="Legacy-саммари одним вызовом (OFF/LEVEL-3): события и "
                "комментарии по истории чата.",
        consumers=("summary_generator.py:987", "summary_generator.py:1599",
                   "summary_generator.py:1752"),
        composition_point="speech_plain|editorial_report/summary_legacy",
        enabled_by="summary mode/level", speech=True, legacy_persona=True,
        scope="global", ui="catalog"),
    "prompts.summary_editor_system_prompt": dict(
        block_id="summary.base.editor", family="summary",
        purpose="Редактор саммари (legacy two-call): правка черновика, "
                "правило маркировки, поле обложки.",
        consumers=("summary_generator.py:3765",),
        composition_point="machine_json/summary_editor",
        enabled_by="summary mode", speech=False, scope="global", ui="catalog"),
    "prompts.summary_narrator_system_prompt": dict(
        block_id="summary.base.narrator", family="summary",
        purpose="Рассказчик саммари (публикация по Markdown-выжимке).",
        consumers=("summary_generator.py:3805",),
        composition_point="speech_plain/summary_narrator",
        enabled_by="", speech=True, legacy_persona=True, scope="global",
        ui="catalog"),
    "prompts.summary_l1_clusterizer_system_prompt": dict(
        block_id="summary.base.l1_clusterizer", family="summary",
        purpose="Hybrid Summary L1: кластеризация окна и semantic map "
                "(машинная стадия).",
        consumers=("summary_l1_clusterizer.py:1525",
                   "summary_l1_clusterizer.py:1746"),
        composition_point="machine_json/summary_l1",
        enabled_by="summary hybrid mode", speech=False, scope="global",
        ui="catalog"),
    "prompts.summary_l2_writer_system_prompt": dict(
        block_id="summary.base.l2_writer", family="summary",
        purpose="Hybrid Summary L2: статья по source-window (публикация).",
        consumers=("summary_l2_writer.py:1661",),
        composition_point="speech_rich/summary_l2_writer",
        enabled_by="summary hybrid mode", speech=True, scope="global",
        ui="catalog"),
    "prompts.summary_cover_style": dict(
        block_id="summary.cover.style", family="summary",
        purpose="Стиль обложки статьи (единственный реально per-chat "
                "prompt-ключ по аудиту §1).",
        consumers=("summary_generator.py:4063",),
        composition_point="cover_style/editorial",
        enabled_by="cover job", speech=True, scope="global_chat", ui="catalog"),
    "prompts.summary_cover_style_id": dict(
        block_id="summary.cover.style_id", family="summary",
        purpose="Выбранный профиль обложки (per-chat слот).",
        consumers=("cover_style_pipeline.py:397",
                   "cover_style_pipeline.py:402"),
        composition_point="cover_style/editorial",
        enabled_by="cover job", speech=False, scope="global_chat",
        ui="catalog"),
    "prompts.search_system_prompt": dict(
        block_id="search.base.system", family="search",
        purpose="Веб-исследование по запросу: выжимка по поисковым данным.",
        consumers=("search_service.py:70",),
        composition_point="speech_plain/smartmodule_search",
        enabled_by="", speech=True, legacy_persona=True, scope="global",
        ui="catalog"),
    "prompts.checkup_system_prompt": dict(
        block_id="checkup.base.system", family="checkup",
        purpose="Ежемесячный чек-ап: разбор метрик/логов в человеческий отчёт.",
        consumers=("checkup_service.py:47",),
        composition_point="speech_plain/smartmodule_checkup",
        enabled_by="", speech=True, legacy_persona=True, scope="global",
        ui="catalog"),
    "prompts.youtube_system_prompt": dict(
        block_id="youtube.base.system", family="youtube",
        purpose="Выжимка видео по расшифровке (пользовательский текст).",
        consumers=("youtube_summarizer_service.py:92",
                   "youtube_summarizer_service.py:139"),
        composition_point="speech_plain/smartmodule_youtube",
        enabled_by="", speech=True, legacy_persona=True, scope="global",
        ui="catalog"),
    "prompts.youtube_video_system_prompt": dict(
        block_id="youtube.base.video", family="youtube",
        purpose="Выжимка видео по кадрам/звуку (video-cascade).",
        consumers=("youtube_summarizer_service.py:176",),
        composition_point="speech_plain/smartmodule_youtube_video",
        enabled_by="", speech=True, legacy_persona=True, scope="global",
        ui="catalog"),
    "prompts.webpage_system_prompt": dict(
        block_id="web.base.system", family="web",
        purpose="Выжимка веб-страницы по распарсенному тексту.",
        consumers=("web_summarizer_service.py:55",),
        composition_point="speech_plain/smartmodule_webpage",
        enabled_by="", speech=True, legacy_persona=True, scope="global",
        ui="catalog"),
    "prompts.extract_system_prompt": dict(
        block_id="memory.extract", family="memory",
        purpose="ETL-экстрактор фактов в память (машинная стадия, "
                "не user-facing — аудит §1).",
        consumers=("summary_memory.py (EXTRACT_PROMPT)",),
        composition_point="machine_json/memory_extract",
        enabled_by="", speech=False, scope="global", ui="catalog"),
    "prompts.compress_system_prompt": dict(
        block_id="memory.compress", family="memory",
        purpose="Сжатие памяти (машинная стадия).",
        consumers=("summary_memory.py:2706", "memory_maintenance.COMPRESS_PROMPT"),
        composition_point="machine_json/memory_compress",
        enabled_by="", speech=False, scope="global", ui="catalog"),
}

#: Ключи каталога, у которых нет человеческих метаданных выше, НЕ допускаются:
#: тест полноты падает (иначе новый промпт появился бы в PG без реестра).
_PG_META_REQUIRED = True


# ── 1.2 Кодовые блоки (без PG-ключа): регистрация + решение о миграции ───────

#: Ошибка декларации: дубликат Registry ID или конфликт данных одной декларации.
class PromptDeclarationError(ValueError):
    """Нарушение единой точки объявления промптов (EVOL-016, контракт §1.7)."""


#: Реестр деклараций (block_id → spec). Идемпортен: повторная идентичная
#: декларация возвращает прежний spec (``reset_cache`` перестраивает блоки,
#: но декларации живут на процесс); конфликт данных — ``PromptDeclarationError``.
_DECLARED: dict[str, PromptBlockSpec] = {}


def declare_prompt(*, block_id: str, purpose: str, family: str, scope: str,
                   pg_key: str | None = None, code_source: str | None = None,
                   consumers: tuple[str, ...] = (), composition_point: str = "",
                   enabled_by: str = "", migration: str = "factory",
                   owner_lane: str = "W2", speech: bool = True,
                   legacy_persona: bool = False, ui: str = "code_only",
                   code_index: str | None = None, code_call: bool = False,
                   code_members: tuple[str, ...] | str | None = None,
                   note: str = "", pg_doc_field: str = "") -> PromptBlockSpec:
    """ЕДИНАЯ ТОЧКА объявления промпта (EVOL-016, контракт §1.7).

    Новый постоянный промпт объявляется только здесь: каталожный ключ +
    метаданные, либо ``code_source`` для текста в коде. Отдельная миграция
    «по имени ключа» запрещена: заводская ревизия новой декларации входит в
    стандартный релизный путь (``FACTORY_REVISION_SEALS`` + печать + CI-аудит
    ``tests/test_evol018_prompt_audit.py``).

    Идемпотентна: повторная идентичная декларация возвращает прежний spec;
    та же метка с другими данными → ``PromptDeclarationError`` (две точки
    объявления одного блока = «скрытая инструкция», контракт EVOL-018).
    """
    spec = PromptBlockSpec(
        block_id=block_id, purpose=purpose, family=family, scope=scope,
        pg_key=pg_key, code_source=code_source, consumers=tuple(consumers),
        composition_point=composition_point, enabled_by=enabled_by,
        migration=migration, owner_lane=owner_lane, speech=speech,
        legacy_persona=legacy_persona, ui=ui, code_index=code_index,
        code_call=code_call, code_members=code_members, note=note,
        pg_doc_field=pg_doc_field)
    known = _DECLARED.get(block_id)
    if known is not None:
        if known == spec:
            return known
        raise PromptDeclarationError(
            f"prompt block redeclared with different data: {block_id}")
    _DECLARED[block_id] = spec
    return spec


def declared_blocks() -> tuple[PromptBlockSpec, ...]:
    """Декларации, созданные через ``declare_prompt`` (диагностика/аудит)."""
    return tuple(_DECLARED.values())


def _b(block_id: str, purpose: str, family: str, scope: str,
       code_source: str | None, consumers: tuple[str, ...],
       composition_point: str, *, owner_lane: str, speech: bool,
       migration: str = "registered_pending:W3", legacy_persona: bool = False,
       ui: str = "code_only", enabled_by: str = "", code_index: str | None = None,
       code_call: bool = False, code_members=None,
       note: str = "", pg_key: str | None = None,
       pg_doc_field: str = "") -> PromptBlockSpec:
    """Позиционный адаптер прежнего каталога → ``declare_prompt``.

    Сами блоки ниже объявлены исторически позиционными вызовами; их создание
    идёт через ``declare_prompt`` (единственная точка, контракт §1.7).
    Новые декларации должны вызывать ``declare_prompt`` напрямую.
    """
    return declare_prompt(
        block_id=block_id, purpose=purpose, family=family, scope=scope,
        pg_key=pg_key, code_source=code_source, consumers=consumers,
        composition_point=composition_point, enabled_by=enabled_by,
        migration=migration, owner_lane=owner_lane, speech=speech,
        legacy_persona=legacy_persona, ui=ui, code_index=code_index,
        code_call=code_call, code_members=code_members, note=note,
        pg_doc_field=pg_doc_field)


_CODE_BLOCKS: tuple[PromptBlockSpec, ...] = (
    # ── Personality Core (CORE-DOC, SOUL-02/AMD.1.1): документ владельца ────
    _b("core.personality",
       "Personality Core — ПОЛНАЯ авторская редакция «Речь, юмор и мышление» "
       "(первоисточник владельца): постоянный характер бота, доступен для "
       "правки любым фрагментом.",
       "core", "global_chat",
       "services.chat_prompts.PERSONALITY_CORE_FULL_TEXT",
       ("prompt_composer.py:615", "prompt_factory.py:319",
        "tests/test_soul1_core_doc_text.py"),
       "speech_plain|channel_text_only/core (слой core)",
       owner_lane="W2", speech=True, migration="factory", ui="catalog_pending",
       pg_key="character.core", pg_doc_field="full_text",
       note="Поле full_text JSON-документа `character.core` (design §2.1); "
            "фабричная ревизия байт-в-байт из SOUL-02 (строки 43–53), "
            "провенанс — CORE_SOURCE. Ключ/редактор в каталоге — W6."),
    _b("core.personality.compact",
       "Personality Core, компактная runtime-редакция: тот же характер и те "
       "же запреты ручным сжатием полного текста (экономия контекста).",
       "core", "global_chat",
       "services.chat_prompts.PERSONALITY_CORE_COMPACT_TEXT",
       ("prompt_composer.py:615", "prompt_factory.py:319",
        "tests/test_soul1_core_doc_text.py"),
       "speech_plain|channel_text_only/core (слой core)",
       owner_lane="W2", speech=True, migration="factory", ui="catalog_pending",
       pg_key="character.core", pg_doc_field="compact_text",
       note="Не LLM-пересказ: производная полного текста (см. "
            "PERSONALITY_CORE_COMPACT_DERIVATION); дефолт runtime при "
            "UNIFIED_COMPOSER_ENABLED (виден в манифесте слоя core)."),
    # ── Управляемые пользовательские шаблоны (SOUL-AMD.3.4, §5.3) ──────────
    _b("message.image_generation_fallback",
       "Текст пользователю при провале генерации изображения (реальный код "
       "отказа, без ложного «я не умею»).",
       "message", "code", "services.image_generation.IMAGE_GENERATION_FALLBACK_PHRASE",
       ("tool_router.py:2993", "image_generation.py:1842",
        "tests/test_unified_image_request_round1026.py:361"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       note="W10: из пользовательского пути УБРАНА (SOUL-AMD.5.15) — "
            "действуют шаблоны `message.image_failure.*` по реальному коду "
            "отказа; эта заводская редакция остаётся в реестре как "
            "исторический слепок/аварийный текст (не рендерится)."),
    # ── W10 (SOUL-AMD.5.15/3.4): шаблоны отказа по РЕАЛЬНОМУ коду ───────────
    # Одна фраза «на все случаи» (выше) больше НЕ рендерится в
    # пользовательский путь: заменена управляемыми сообщениями по классу
    # отказа. Каждый блок — отдельная редактируемая PG-ревизия
    # (`content.image_failure.*`, запись через API реестра:
    # `prompt_factory.write_speech_value`, история/откат/Factory Default).
    _b("message.image_failure.disabled",
       "Ответ пользователю, когда генерация изображений выключена "
       "(модуль/лимит-запрет) — честно «выключено», без «я не умею».",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_DISABLED_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "direct_chat_service._image_capability_gate",
        "tests/test_soul1_capability_fallbacks.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.disabled",
       note="Выбирается по статусу capability `disabled` (SOUL-AMD.5.12/5.15)."),
    _b("message.image_failure.not_configured",
       "Ответ пользователю, когда генератор не подключён (нет ключа/модели) — "
       "отличается от выключенного модуля и от временного сбоя.",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_NOT_CONFIGURED_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "direct_chat_service._image_capability_gate",
        "tests/test_soul1_capability_fallbacks.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.not_configured",
       note="Только реальное отсутствие ключа/модели (`provider_unconfigured`/"
            "`key_absent`/`model_absent`) или статус `not_configured`. "
            "HTTP 402/401/403 больше НЕ схлопываются сюда (IMG-ERROR-CLASS-01)."),
    # IMG-ERROR-CLASS-01 (2026-12-05): классы по ФАКТИЧЕСКОМУ исходу внешнего
    # вызова — провайдер отвечает, но недоступен по оплате/авторизации/частоте;
    # не «не подключён» и не «провайдер прилёг».
    _b("message.image_failure.payment_required",
       "Ответ пользователю, когда провайдер доступен, но на его счёте нет "
       "средств (HTTP 402): честно про оплату/баланс, без суммы и ключей.",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_PAYMENT_REQUIRED_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "capability_registry.failure_code_for_reason",
        "tests/test_img_error_class_01.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.payment_required",
       note="Выбирается по реальному коду `payment_required`/`http_402` "
            "(провайдер отвечает, пуст его счёт)."),
    _b("message.image_failure.authorization",
       "Ответ пользователю, когда провайдер отверг ключ/доступ (HTTP 401/403) "
       "— честно про авторизацию, без значения ключа.",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_AUTHORIZATION_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "capability_registry.failure_code_for_reason",
        "tests/test_img_error_class_01.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.authorization",
       note="Выбирается по реальным кодам `unauthorized`/`forbidden`/"
            "`http_401`/`http_403` (провайдер доступен, но не пускает)."),
    _b("message.image_failure.rate_limited",
       "Ответ пользователю, когда провайдер ограничил частоту запросов "
       "(HTTP 429) — честно про паузу, не про суточную квоту чата.",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_RATE_LIMITED_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "capability_registry.failure_code_for_reason",
        "tests/test_img_error_class_01.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.rate_limited",
       note="Выбирается по реальным кодам `rate_limited`/`http_429` (лимит "
            "частоты на стороне провайдера)."),
    _b("message.image_failure.temporarily_unavailable",
       "Ответ пользователю при временном сбое провайдера (таймаут/сеть/5xx).",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_TEMPORARY_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "capability_registry.record_outcome",
        "tests/test_soul1_capability_fallbacks.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.temporarily_unavailable",
       note="Выбирается по статусу `temporarily_unavailable` и транзиентным "
            "кодам (`timeout`/`network`/`http_5xx`/`rate_limited`)."),
    _b("message.image_failure.quota_exhausted",
       "Ответ пользователю при исчерпанной суточной квоте генерации.",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_QUOTA_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "capability_registry._image_quota",
        "tests/test_soul1_capability_fallbacks.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.quota_exhausted",
       note="Выбирается по статусу `quota_exhausted` и коду `budget` "
            "(§17.2 `financial_limit_reached`)."),
    _b("message.image_failure.unsupported",
       "Ответ пользователю, когда запрос не по части генератора "
       "(слишком большой/невалидный) — без обещаний.",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_UNSUPPORTED_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "tests/test_soul1_capability_fallbacks.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.unsupported",
       note="Выбирается по статусу `unsupported` и кодам `too_large`/"
            "`empty_prompt`."),
    _b("message.image_failure.unknown",
       "Ответ пользователю при неклассифицированном отказе генерации "
       "(честное «что-то сломалось», без выдуманных причин).",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_UNKNOWN_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "tests/test_soul1_capability_fallbacks.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.unknown",
       note="Дефолт для нераспознанных кодов отказа (не молчание)."),
    _b("message.image_failure.delivery_failed",
       "Ответ пользователю, когда картинка сгенерирована, но отправка в "
       "Telegram не подтвердилась (успех ≠ доставка).",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_DELIVERY_TEXT",
       ("image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "tests/test_soul1_capability_fallbacks.py"),
       "managed_message/image_failure", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.delivery_failed",
       note="Выбирается по коду `send_failed`/`no_bot` (§17.2 "
            "`delivery_unknown`): «отправил» не заявляется."),
    # CFG-02B (§02B.6): отказ короткой паузы частотного лимита — отдельный
    # редактируемый текст (не «квота» и не «провайдер»); факт-строка с
    # остатком («снова можно через …») добавляется кодом как факт.
    _b("message.image_failure.freq_limited",
       "Ответ пользователю, когда сработал короткий лимит частоты генераций "
       "(слишком много картинок подряд) — честно «пауза», с фактическим "
       "остатком отдельной строкой.",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_FAILURE_FREQ_TEXT",
       ("image_generation.generate_and_send",
        "image_generation.maybe_handle_keyword", "tool_router._generate_image",
        "tests/test_cfg02b_image_freq_limits.py"),
       "managed_message/image_failure", owner_lane="W-CFG-02B", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_failure.freq_limited",
       note="Выбирается по реальному коду `freq_limit`; параметры серии и "
            "режим (per-user/per-chat) — настройки «Лимиты генерации»."),
    _b("message.image_request.clarify",
       "Один короткий уточняющий вопрос, когда поручение изображения "
       "неоднозначно (есть действие, нет объекта/цели).",
       "message", "global_chat",
       "services.chat_prompts.IMAGE_REQUEST_CLARIFY_TEXT",
       ("direct_chat_service._image_capability_gate",
        "tests/test_soul1_capability_intent.py"),
       "managed_message/clarification", owner_lane="W10", speech=True,
       migration="managed_message", ui="catalog_pending",
       pg_key="content.image_request_clarify",
       note="SOUL-AMD.5.9: ровно один вопрос вместо генерации или молчания."),
    _b("message.clarify_media_target",
       "Один короткий уточняющий вопрос для media/transcription без цели.",
       "message", "code", "services.response_extent.CLARIFY_MEDIA_TARGET",
       ("response_extent.clarification_question:591",),
       "managed_message/clarification", owner_lane="W3", speech=True,
       migration="managed_message", ui="catalog_pending"),
    _b("message.checkup_fallback_notice",
       "Приписка к system-сообщению чек-апа, когда основной локальный источник "
       "логов этого запуска недоступен: честно сообщает о частичной "
       "диагностике из внутреннего буфера событий процесса.",
       "message", "code", "services.checkup_prompts.CHECKUP_FALLBACK_NOTICE",
       ("checkup_service.py:72", "tests/test_checkup_service.py:55"),
       "managed_message/checkup_fallback", owner_lane="W3", speech=True,
       migration="managed_message", ui="catalog_pending",
       note="SOUL-AMD.3.4: шаблонная фраза, которую слышит пользователь, "
            "обязана быть управляемым Factory Default (как "
            "message.image_generation_fallback); замена текста — W3, "
            "здесь только регистрация + видимость в реестре."),
    _b("message.smartmodule.chat_persona",
       "Самоидентификация в ответе /persona (smartmodule) — голос Core: "
       "прежняя legacy-фраза заменена (SOUL-AMD.4.6(в), FIX-SOUL-F1F3).",
       "message", "code", "services.smartmodule_phrases.CHAT_PERSONA_PHRASE",
       ("handlers/direct_chat.py:59", "handlers/direct_chat.py:253"),
       "managed_message/smartmodule", owner_lane="W3", speech=True,
       migration="managed_message", ui="catalog_pending",
       note="Код-путь (не PG): подавление на сборке не применяется — "
            "фраза заменена на голос Core (FIX-SOUL-F1F3, 18.10.2026); "
            "дальнейшие правки текста — управляемым шаблоном в W3."),
    _b("message.smartmodule.phrases",
       "Семейство шаблонных пользовательских фраз smartmodule (память, "
       "стиль, тон): все UPPER-константы модуля под одним блоком реестра.",
       "message", "code", "services.smartmodule_phrases",
       ("handlers/direct_chat.py:253", "smartmodule_utils.send_text"),
       "managed_message/smartmodule", owner_lane="W3", speech=True,
       migration="managed_message", ui="catalog_pending", code_members="*",
       note="Новая фраза в модуле меняет отпечаток набора и обязана быть "
            "осознанно зарегистрирована (guard SOUL-AMD.3.2)."),
    # ── Идентичность (W2) ──────────────────────────────────────────────────
    _b("identity.no_ai_disclosure",
       "Граница «не раскрывать ИИ» для не-осознанных персон.",
       "identity", "code", "services.bot_persona._NO_AI_DISCLOSURE_BLOCK",
       ("bot_persona.build_persona_prompt_block:312",),
       "speech_plain/identity (слой identity)", owner_lane="W2", speech=True),
    _b("identity.self_model_false_block",
       "Граница «не раскрывать ИИ» при активном кадре SelfModel "
       "(заменяет no_ai_disclosure).",
       "identity", "code", "services.mca_self_model.SELF_MODEL_FALSE_BLOCK",
       ("mca_self_model.render_frame_block:1810",),
       "speech_plain/identity", owner_lane="W2", speech=True),
    _b("identity.character_rules",
       "Правила «мнение vs факт, не выдумывать события» (владелец — данные "
       "персоны, не канон канала).",
       "identity", "code", "services.bot_persona._CHARACTER_RULES_BLOCK",
       ("bot_persona.build_character_rules_block:363",
        "direct_chat_service.py:2402"),
       "speech_plain/identity (слой identity)", owner_lane="W2", speech=True),
    # ── Стиль и защита формы (W3) ──────────────────────────────────────────
    _b("style.anti_bot",
       "Запрет RLHF-тропов и сервисных формул (суффикс всех отвечающих "
       "канонов).",
       "style", "code", "services.prompt_style_blocks.ANTI_BOT_BLOCK",
       ("chat_prompts.py:275", "summary_prompts.py", "factcheck_prompts.py"),
       "channel_contract/suffix", owner_lane="W3", speech=True),
    _b("style.asymmetry",
       "Структурная асимметрия вместо шаблонного ответа.",
       "style", "code", "services.prompt_style_blocks.ASYMMETRY_BLOCK",
       ("chat_prompts.py:275",), "channel_contract/suffix",
       owner_lane="W3", speech=True),
    _b("style.typography",
       "Типографика: короткие дефисы и обычные кавычки (защита Telegram).",
       "style", "code", "services.prompt_style_blocks.TYPOGRAPHY_BLOCK",
       ("chat_prompts.DIRECT_VERBALIZER_SYSTEM_PROMPT:348",),
       "speech_plain/l2_writer (канон)", owner_lane="W3", speech=True),
    _b("style.bot_knowledge",
       "Как использовать <bot_knowledge> в ответе.",
       "style", "code", "services.prompt_style_blocks.BOT_KNOWLEDGE_INSTRUCTION",
       ("factcheck_prompts.py:29", "search_prompts.py:16",
        "summary_prompts.py:29", "web_prompts.py:15"),
       "channel_contract (внутри канонов)", owner_lane="W3", speech=True),
    _b("style.format.plain_html",
       "Канальный формат plain+HTML (Direct deep_research).",
       "style", "code", "services.prompt_style_blocks.FORMAT_PLAIN_BLOCK",
       ("prompt_style_blocks.format_block:256",),
       "channel_output/plain_html", owner_lane="W3", speech=True),
    _b("style.format.plain_text",
       "Канальный формат text-only plain (саммари/фактчек без HTML).",
       "style", "code", "services.prompt_style_blocks.FORMAT_PLAIN_TEXT_BLOCK",
       ("prompt_style_blocks.format_block:256",),
       "channel_output/plain_text", owner_lane="W3", speech=True),
    _b("style.format.rich",
       "Канальный формат rich-статьи (sendRichMessage).",
       "style", "code", "services.prompt_style_blocks.FORMAT_RICH_BLOCK",
       ("prompt_style_blocks.format_block:256",),
       "channel_output/rich", owner_lane="W3", speech=True),
    # ── Speech Style Policy (SOUL-16, W3): короткий hint активных правил ────
    _b("style.policy.hint",
       "Короткий semantic hint Speech Style Policy для Writer (слой 10): "
       "жёсткие правила формы и мягкие привычки письма владельца. НЕ вся база "
       "правил (SOUL-16.4.1).",
       "style", "global_chat", "services.prompt_style_blocks",
       ("prompt_composer.py:1385 (слой style_policy_hint)",
        "style_policy.resolve_style_policy_ref",
        "tests/test_soul1_style_policy.py"),
       "speech_plain/speech_rich (слой style_policy_hint)",
       owner_lane="W3", speech=True, migration="factory",
       ui="catalog_pending", code_members=(
           "STYLE_POLICY_HINT_OPEN", "STYLE_POLICY_HINT_CLOSE",
           "HINT_ONE_WORD", "HINT_MICRO", "HINT_TRAILING_PERIOD_HARD",
           "HINT_TRAILING_PERIOD_SOFT", "HINT_QUOTES_HARD", "HINT_QUOTES_SOFT",
           "HINT_EMOJI_HARD", "HINT_EMOJI_SOFT", "HINT_LINE_BREAKS_PREFIX",
           "HINT_FORBIDDEN_CHARS", "HINT_VERBATIM_PROTECTED",
           "HINT_SOFT_PREFIX"),
       note="Фабричная редакция = тексты hint'а одного модуля; правка любой "
            "формулировки меняет отпечаток набора и требует бампа метки "
            "(SOUL-AMD.3.2). Типизированные правила и документ `style.policy` "
            "— витрина `style_policy_view()` (W3); ключ каталога и редактор — "
            "W6."),
    _b("retry.cliche",
       "Повтор при нарушении Negative Constraints (постпроцессор).",
       "style", "code", "services.prompt_style_blocks.CLICHE_RETRY_SYSTEM_PROMPT",
       ("negative_constraints.py:813", "prompt_style_blocks.py:62"),
       "postprocess/retry", owner_lane="W3", speech=True),
    _b("retry.form_guard",
       "Повтор «только форма» (числа/смысл сохранить).",
       "style", "code",
       "services.prompt_style_blocks.FORM_GUARD_RETRY_SYSTEM_PROMPT",
       ("negative_constraints.py:813",), "postprocess/retry",
       owner_lane="W3", speech=True),
    _b("retry.numeric_claim",
       "Повтор при незаземлённом числе о статистике чата.",
       "style", "code",
       "services.prompt_style_blocks.NUMERIC_CLAIM_RETRY_SYSTEM_PROMPT",
       ("negative_constraints.py", "mca_gates.postprocess_form_guard"),
       "postprocess/retry", owner_lane="W3", speech=True),
    # ── Полнота ответа (W3) ────────────────────────────────────────────────
    _b("response.extent.micro", "Ожидаемая полнота: микро-ответ.",
       "response", "code", "services.response_extent._EXTENT_BLOCKS",
       ("direct_chat_service.py:2692", "prompt_style_blocks.resolve_mode_parts"),
       "speech_plain/response_plan", owner_lane="W3", speech=True,
       code_index="micro"),
    _b("response.extent.compact", "Ожидаемая полнота: компактно.",
       "response", "code", "services.response_extent._EXTENT_BLOCKS",
       ("direct_chat_service.py:2692",), "speech_plain/response_plan",
       owner_lane="W3", speech=True, code_index="compact"),
    _b("response.extent.normal", "Ожидаемая полнота: обычная.",
       "response", "code", "services.response_extent._EXTENT_BLOCKS",
       ("direct_chat_service.py:2692",), "speech_plain/response_plan",
       owner_lane="W3", speech=True, code_index="normal"),
    _b("response.extent.detailed", "Ожидаемая полнота: подробно.",
       "response", "code", "services.response_extent._EXTENT_BLOCKS",
       ("direct_chat_service.py:2692",), "speech_plain/response_plan",
       owner_lane="W3", speech=True, code_index="detailed"),
    _b("response.extent.longform",
       "Ожидаемая полнота: развёрнутый законченный результат.",
       "response", "code", "services.response_extent._EXTENT_BLOCKS",
       ("direct_chat_service.py:2692",), "speech_plain/response_plan",
       owner_lane="W3", speech=True, code_index="longform"),
    _b("response.extent.exhaustive", "Ожидаемая полнота: исчерпывающе.",
       "response", "code", "services.response_extent._EXTENT_BLOCKS",
       ("direct_chat_service.py:2692",), "speech_plain/response_plan",
       owner_lane="W3", speech=True, code_index="exhaustive"),
    # ── W4 (SOUL-06/07/08): Humor Craft, Few-Shot и классификатор окна ──────
    # Приёмы юмора — управляемый ситуационный слой (не личность): заводские
    # редакции живут в модуле-владельце, здесь только регистрация + ID.
    _b("humor.craft.common",
       "Общая рамка Humor Craft: главный критерий — причинная связность и "
       "уместность (не частота мата/метафор/оскорблений), запрет повторяемых "
       "зачинов/финалов, неприкосновенность фактов и сути просьбы (SOUL-06.6).",
       "humor", "code", "services.mca_humor_craft.HUMOR_CRAFT_GUARD",
       ("prompt_composer.py:1309 (слой humor_craft)",
        "mca_humor_craft.render_layer"),
       "speech_plain|speech_rich/humor_craft (слой 8)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending",
       note="Владелец выключает ремесло документом `humor.craft` (enabled) и "
            "осью `flags.humor_craft_enabled`; Core при этом жив (SOUL-06.7)."),
    _b("humor.technique.absurd_escalation",
       "Приём «абсурдная эскалация» (SOUL-06.1): предпосылка как правило мира, "
       "развитие следствий, неожиданный логичный вывод.",
       "humor", "code",
       "services.mca_humor_craft.HUMOR_TECHNIQUE_ABSURD_ESCALATION",
       ("mca_humor_craft.TECHNIQUE_TEXTS",),
       "speech_plain/humor_craft (по comic_strategy L1)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending"),
    _b("humor.technique.literalism",
       "Приём «буквализм» (SOUL-06.2): метафора/оговорка понята буквально, "
       "комическая закономерность следует из буквального прочтения.",
       "humor", "code",
       "services.mca_humor_craft.HUMOR_TECHNIQUE_LITERALISM",
       ("mca_humor_craft.TECHNIQUE_TEXTS",),
       "speech_plain/humor_craft (по comic_strategy L1)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending"),
    _b("humor.technique.deadpan",
       "Приём «сухой deadpan» (SOUL-06.3): нелепое утверждение как обыденный "
       "факт, без эмоциональной подачи.",
       "humor", "code", "services.mca_humor_craft.HUMOR_TECHNIQUE_DEADPAN",
       ("mca_humor_craft.TECHNIQUE_TEXTS",),
       "speech_plain/humor_craft (по comic_strategy L1)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending"),
    _b("humor.technique.bureaucratic_logic",
       "Приём «бюрократический/экономический перенос» (SOUL-06.4): быт как "
       "процесс/отчёт/регламент/налог/сделка, без однообразного ведомства.",
       "humor", "code",
       "services.mca_humor_craft.HUMOR_TECHNIQUE_BUREAUCRATIC_LOGIC",
       ("mca_humor_craft.TECHNIQUE_TEXTS",),
       "speech_plain/humor_craft (по comic_strategy L1)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending"),
    _b("humor.technique.unexpected_analogy",
       "Приём «неожиданная, но содержательная аналогия» (SOUL-06.5): "
       "отдалённая область с конкретными деталями и внутренней логикой.",
       "humor", "code",
       "services.mca_humor_craft.HUMOR_TECHNIQUE_UNEXPECTED_ANALOGY",
       ("mca_humor_craft.TECHNIQUE_TEXTS",),
       "speech_plain/humor_craft (по comic_strategy L1)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending"),
    _b("humor.few_shot.block",
       "Рамка few-shot блока (SOUL-07.2): примеры задают механизм мышления, "
       "а не готовые фразы; запрет дословного копирования лексики и чужих "
       "реалий.",
       "humor", "code",
       "services.mca_sample_library.HUMOR_FEW_SHOT_TEMPLATE",
       ("mca_sample_library.render_block",
        "prompt_composer.py:1346 (слой few_shot)"),
       "speech_plain|speech_rich/few_shot (слой 9)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending",
       note="Само содержимое библиотеки — таблица `humor_samples` (не промпт); "
            "владелец одобряет эталоны в разделе «Примеры». Заводская редакция "
            "— единый шаблон `HUMOR_FEW_SHOT_TEMPLATE` (открытие/строка/"
            "закрытие) в модуле-владельце."),
    _b("experience.humor_window.system",
       "Классификатор реакций на шутку (машинная стадия окна после ответа): "
       "строгий JSON-сигнал с уверенностью и evidence, без выдумывания данных.",
       "experience", "code",
       "services.mca_humor_feedback.HUMOR_WINDOW_SYSTEM_PROMPT",
       ("mca_humor_feedback.classify_rows",
        "mca_experience_jobs.ExperienceReviewRunner.run"),
       "machine/humor_window (внутренняя стадия Experience)",
       owner_lane="W4", speech=False, migration="factory", ui="code_only",
       note="Человекопонятного вывода не создаёт: только типизированный "
            "сигнал для контура опыта (SOUL-08.8)."),
    # ── W4 (SOUL-AMD.2.6): жанровые рамки авторских текстов ────────────────
    # Сны/ностальгия/лор/истории — публичная речь бота: получают Core и
    # жанровые правила (уточнение §2.1), а не служебный нейтральный текст.
    _b("genre.nostalgia.rules",
       "Жанровая рамка «Ностальгия»: живой голос воспоминания, без выдуманных "
       "событий/дат; служебное слово отказа канона сохраняется.",
       "genre", "code", "services.mca_authorial_speech.GENRE_NOSTALGIA_RULES",
       ("mca_authorial_speech.genre_base_prompt",
        "nostalgia_worker._llm_once"),
       "speech_plain/nostalgia_writer (жанровая рамка в base)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending"),
    _b("genre.dream.rules",
       "Жанровая рамка «Сон»: связная история голосом бота, не отчёт о "
       "данных и не выдуманные события чата.",
       "genre", "code", "services.mca_authorial_speech.GENRE_DREAM_RULES",
       ("mca_authorial_speech.genre_base_prompt",),
       "speech_plain/dream_writer (жанровая рамка в base)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending",
       note="AMD26: сны и глубокий сон в продукте — внутренние машинные "
            "стадии (§2.2, без Core), публикующего пути «рассказ о сне» нет; "
            "рамка зарегистрирована как Factory Default и готова, когда "
            "такой путь появится (собирается через `authorial_system`)."),
    _b("genre.lore.rules",
       "Жанровая рамка «Лор»: история чата своим голосом на проверенных "
       "данных, без нейтрального пересказа и вымысла.",
       "genre", "code", "services.mca_authorial_speech.GENRE_LORE_RULES",
       ("mca_authorial_speech.genre_base_prompt",
        "lore_compiler_service.LoreCompilerService.compile"),
       "speech_plain/lore_writer (жанровая рамка в base)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending",
       note="AMD26: проведена на пути «Летописец» (рассказ о лоре — "
            "публикация в чат safe-HTML, writer `lore_writer`): композер ON "
            "→ Core + рамка, OFF → прежний канон байт-в-байт (паритет). "
            "Генерация авто-лора (`internal.lore.init/merge`) — внутренняя "
            "машинная стадия (§2.2), рамку не получает."),
    _b("genre.story.rules",
       "Жанровая рамка «История/творческий текст»: внутренняя логика и "
       "детали, без подмены фактов вымыслом.",
       "genre", "code", "services.mca_authorial_speech.GENRE_STORY_RULES",
       ("mca_authorial_speech.genre_base_prompt",),
       "speech_plain/story_writer (жанровая рамка в base)",
       owner_lane="W4", speech=True, migration="factory",
       ui="catalog_pending",
       note="AMD26: у продукта нет отдельного публикующего пути «творческий "
            "текст» с собственным каноном (творческие тексты Direct идут "
            "через Core канала Direct, AMD.2.3) — рамка зарегистрирована и "
            "готова для будущего пути через `authorial_system`."),
    # ── Авторские тексты вне каталога (аудит §1: «вне каталога») ───────────
    _b("internal.dream.distill",
       "Дистилляция снов (ночной worker) — авторский текст, но без Core "
       "в канале.",
       "internal", "code", "services.dream_prompts.DREAM_DISTILL_PROMPT",
       ("dream_worker.py:1327",), "internal/dream_distill",
       owner_lane="W4", speech=False,
       note="AMD26: внутренняя машинная стадия (§2.2, без Core) — пишет "
            "убеждения в память; публикующего пути «рассказ о сне» у "
            "продукта нет (рамка `genre.dream.rules` готова для него)."),
    _b("internal.dream.deep_sleep_bridge",
       "Мост глубокого сна (связка событий) — внутренняя стадия.",
       "internal", "code",
       "services.dream_prompts.DEEP_SLEEP_BRIDGE_SYSTEM_PROMPT",
       ("dream_worker.py:2297",), "internal/deep_sleep_bridge",
       owner_lane="W4", speech=False),
    _b("internal.dream.persona_evolution",
       "Эволюция персоны во сне — conflict-surface с Personality Core "
       "(аудит §4.7): не должна тайно переписывать владельческий Core.",
       "internal", "code", "services.dream_prompts.PERSONA_EVOLUTION_PROMPT",
       ("dream_worker.py:2778",), "internal/persona_evolution",
       owner_lane="W4", speech=False,
       note="SOUL-AMD.1.5: динамические черты влияют на проявление, "
            "но не переписывают Core."),
    _b("internal.lore.init", "Инициализация лора (машинная стадия).",
       "internal", "code", "services.lore_prompts.LORE_INIT_SYSTEM_PROMPT",
       ("lore_worker.py:709",), "internal/lore_init", owner_lane="W4",
       speech=False),
    _b("internal.lore.merge", "Слияние записей лора (машинная стадия).",
       "internal", "code", "services.lore_prompts.LORE_MERGE_SYSTEM_PROMPT",
       ("lore_worker.py:705",), "internal/lore_merge", owner_lane="W4",
       speech=False),
    _b("internal.lore.story",
       "Рассказ о лоре — авторский текст, идущий в safe-HTML путь Direct.",
       "internal", "code", "services.lore_prompts.LORE_STORY_SYSTEM_PROMPT",
       ("lore_compiler_service.py:222", "tool_router.py:2827",
        "mca_authorial_speech.authorial_system"),
       "internal/lore_story", owner_lane="W4",
       speech=True,
       note="AMD26: публикующий путь проведён через общий композер "
            "(writer `lore_writer`, жанр `lore`): ON → Core + жанровая рамка, "
            "OFF → канон байт-в-байт; канон остаётся функциональной базой "
            "(HTML/UPD/факты из данных)."),
    _b("internal.nostalgia.candidate",
       "Кандидат ностальгии (cron) — текст уходит в чат через Initiative.",
       "internal", "code", "services.nostalgia_prompts.NOSTALGIA_PROMPT",
       ("nostalgia_worker.py:744",), "internal/nostalgia",
       owner_lane="W4", speech=True),
    _b("internal.dossier.system", "Досье на участника (machine-стадия).",
       "internal", "code", "services.dossier_prompts.DOSSIER_SYSTEM_PROMPT",
       ("lore_worker.py:834",), "internal/dossier_system", owner_lane="W4",
       speech=False),
    _b("internal.dossier.layer_a", "Досье: слой A (сбор entity-фактов).",
       "internal", "code", "services.dossier_prompts.LAYER_A_SYSTEM_PROMPT",
       ("lore_worker.py:798",), "internal/dossier_layer_a", owner_lane="W4",
       speech=False),
    _b("internal.dossier.layer_b", "Досье: слой B (синтез person_fact).",
       "internal", "code", "services.dossier_prompts.LAYER_B_SYSTEM_PROMPT",
       ("lore_worker.py:882",), "internal/dossier_layer_b", owner_lane="W4",
       speech=False),
    _b("internal.episodes.extract",
       "Извлечение эпизодов из окна чата (машинная стадия, JSON).",
       "internal", "code",
       "services.mca_episode_prompts.build_extract_system",
       ("mca_episodes.py:2062", "mca_episodes.py:2192"),
       "internal/episodes_extract", owner_lane="W4", speech=False,
       code_call=True),
    _b("internal.episodes.confirm",
       "Подтверждение продолжения истории (machine-стадия, JSON).",
       "internal", "code",
       "services.mca_episode_prompts.build_confirm_system",
       ("mca_episodes.py:1834", "mca_episodes.py:2269"),
       "internal/continuation_confirm", owner_lane="W4", speech=False,
       code_call=True),
    _b("internal.vision.analysis",
       "Разбор изображения (vision) — внутренние данные, без стиля.",
       "internal", "code", "services.mca_vision.ANALYSIS_SYSTEM_PROMPT",
       ("mca_vision.py:906",), "internal/vision_analysis", owner_lane="W2",
       speech=False),
    _b("internal.self_reflection",
       "Саморефлексия/пересборка SelfModel (внутренняя стадия).",
       "internal", "code", "services.self_reflection.SELF_REFLECTION_PROMPT",
       ("self_reflection.py:108",), "internal/self_reflection",
       owner_lane="W2", speech=False),
    _b("internal.initiative_observer",
       "Оценка ценности инициативного повода (funnel-стадия).",
       "internal", "code",
       "services.initiative_observer.OBSERVER_EVAL_SYSTEM_PROMPT",
       ("initiative_observer.py:944",), "internal/initiative_observer",
       owner_lane="W5", speech=False),
    _b("internal.direct_orchestrator",
       "Tool Orchestrator Direct: выбор инструментов (машинная стадия).",
       "internal", "code",
       "services.direct_execution.ORCHESTRATOR_SYSTEM_PROMPT",
       ("direct_execution.py:641",), "internal/tool_orchestrator",
       owner_lane="W10", speech=False),
    _b("internal.anticliche.extract",
       "Извлечение анти-клише (worker) — правила формы, не личность.",
       "internal", "code", "services.anticliche_worker.EXTRACT_SYSTEM_PROMPT",
       ("anticliche_worker.py:150",), "internal/anticliche_extract",
       owner_lane="W3", speech=False),
    # ── EVOL-018 (W2A): отставшие шаблоны, найденные grep-аудитом ──────────
    # Постоянные инструкции для LLM, жившие только в Python (контракт §1.7):
    # включены в реестр через declare_prompt, печати — FACTORY_REVISION_SEALS.
    declare_prompt(
        block_id="summary.l2.reviewer",
        purpose="Стадия ревьюера L2-писателя (summary_l2_review): сверка "
                "черновика с материалом, внутренний JSON-вердикт.",
        family="summary", scope="code",
        code_source="services.summary_prompts.SUMMARY_L2_REVIEWER_SYSTEM_PROMPT",
        consumers=("summary_l2_review.py:102", "summary_l2_review.py:1116"),
        composition_point="summary/l2_review",
        migration="factory", owner_lane="W2A-EVOL016", speech=False),
    declare_prompt(
        block_id="summary.l2.reviser",
        purpose="Стадия правки L2-писателя (summary_l2_review): переработка "
                "черновика по вердикту ревьюера.",
        family="summary", scope="code",
        code_source="services.summary_prompts.SUMMARY_L2_REVISER_SYSTEM_PROMPT",
        consumers=("summary_l2_review.py:103", "summary_l2_review.py:1385"),
        composition_point="summary/l2_review",
        migration="factory", owner_lane="W2A-EVOL016", speech=False),
    declare_prompt(
        block_id="summary.l1.anchors",
        purpose="Извлечение опорных точек (якорей) темы для L1-кластеризатора "
                "саммари.",
        family="summary", scope="code",
        code_source="services.summary_prompts.SUMMARY_L1_ANCHORS_SYSTEM_PROMPT",
        consumers=("summary_l1_clusterizer.py:106",
                   "summary_execution_input.py:111"),
        composition_point="summary/l1_clusterizer",
        migration="factory", owner_lane="W2A-EVOL016", speech=False),
    declare_prompt(
        block_id="memory.fact_extract",
        purpose="ETL-извлечение фактов из переписки (батч-вход, "
                "стабильность/временность — контракт EVOL-006).",
        family="memory", scope="code",
        code_source="services.summary_memory.FACT_EXTRACT_PROMPT",
        consumers=("summary_memory.py:3331", "summary_memory.py:3423"),
        composition_point="machine_json/fact_extract",
        migration="factory", owner_lane="W2A-EVOL016", speech=False),
    declare_prompt(
        block_id="internal.observer_digest",
        purpose="Дайджест наблюдателя инициативы: сжатие окна наблюдений в "
                "карту для решения об инициативе.",
        family="initiative", scope="code",
        code_source="services.initiative_observer."
                    "OBSERVER_DIGEST_SYSTEM_PROMPT",
        consumers=("initiative_observer.py:650",
                   "initiative_observer.py:1566"),
        composition_point="internal/initiative_observer",
        migration="factory", owner_lane="W2A-EVOL016", speech=False),
    declare_prompt(
        block_id="internal.experience.semantic",
        purpose="Семантическая стадия обзора опыта (mca_experience_jobs): "
                "сведение эпизодов в смысловые выводы.",
        family="experience", scope="code",
        code_source="services.mca_experience_jobs.SEMANTIC_SYSTEM_PROMPT",
        consumers=("mca_experience_jobs.py:385",
                   "mca_experience_jobs.py:1366"),
        composition_point="internal/experience_review",
        migration="factory", owner_lane="W2A-EVOL016", speech=False),
    declare_prompt(
        block_id="style.metatext_retry",
        purpose="Повторная генерация при сломанной метатекст-форме ответа: "
                "инструкция повтора для вербализатора.",
        family="style", scope="code",
        code_source="services.prompt_style_blocks.METATEXT_RETRY_SYSTEM_PROMPT",
        consumers=("negative_constraints.py:29", "negative_constraints.py:697"),
        composition_point="retry/metatext",
        migration="factory", owner_lane="W2A-EVOL016", speech=True),
    declare_prompt(
        block_id="internal.image_probe",
        purpose="Диагностический запрос image-провайдера (probe доступности "
                "генерации изображений).",
        family="image", scope="code",
        code_source="services.image_generation.PROBE_PROMPT",
        consumers=("image_generation.py:97", "image_generation.py:1439"),
        composition_point="internal/image_probe",
        migration="factory", owner_lane="W2A-EVOL016", speech=False),
    declare_prompt(
        block_id="internal.image_stage",
        purpose="Инструкция стадии генерации изображения в execution graph "
                "(маршрутизация/форма запроса картинки).",
        family="image", scope="code",
        code_source="services.execution_graph_source.STAGE_IMAGE_PROMPT",
        consumers=("execution_graph_source.py:94",
                   "execution_graph_source.py:722"),
        composition_point="internal/execution_graph",
        migration="factory", owner_lane="W2A-EVOL016", speech=False),
    # ── EVOL-018 (W2B, ревью F3): живые LLM-инструкции, найденные расширенным
    # grep-аудитом (приватные имена + скобочные конкатенации) ──────────────
    declare_prompt(
        block_id="temporal.analyst",
        purpose="Вердиктная стадия временного фактчека (data-only JSON): "
                "утверждение + временной контекст + evidence (D11/CA-20-12).",
        family="factcheck", scope="code",
        code_source="services.temporal_factcheck.TEMPORAL_ANALYST_SYSTEM",
        consumers=("factcheck_service.py:1471",),
        composition_point="factcheck/verdict",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    declare_prompt(
        block_id="temporal.validator",
        purpose="CoVe-валидатор временного фактчека: перепроверка "
                "evidence↔claim, согласие/коррекция (TH-2).",
        family="factcheck", scope="code",
        code_source="services.temporal_factcheck.TEMPORAL_VALIDATOR_SYSTEM",
        consumers=("factcheck_service.py:1512",),
        composition_point="factcheck/validator",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    declare_prompt(
        block_id="temporal.fallback",
        purpose="Строгий повтор аналитика временного фактчека после неудачи "
                "первой попытки (fallback-слот ≤1).",
        family="factcheck", scope="code",
        code_source="services.temporal_factcheck._TEMPORAL_FALLBACK_SYSTEM",
        consumers=("factcheck_service.py:1476", "factcheck_service.py:1531"),
        composition_point="factcheck/verdict_fallback",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    declare_prompt(
        block_id="memory.fact_retry",
        purpose="Повтор извлечения фактов (батч-ретрай после мягкого сбоя "
                "первой попытки ETL); несёт тот же контракт класса/"
                "долговечности/атрибуции, что и основной экстрактор "
                "(EVOL-006).",
        family="memory", scope="code",
        code_source="services.summary_memory._FACT_RETRY_SYSTEM_PROMPT",
        consumers=("summary_memory.py:3620",),
        composition_point="machine_json/fact_extract_retry",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    declare_prompt(
        block_id="memory.memorize_compress",
        purpose="Сжатие запоминаемого текста в нетоксичную выжимку на фазе "
                "memorize (фоновая память).",
        family="memory", scope="code",
        code_source="services.summary_memory._MEMORIZE_COMPRESS_PROMPT",
        consumers=("summary_memory.py:1305",),
        composition_point="machine_json/memorize",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    declare_prompt(
        block_id="memory.chat_rag_rerank",
        purpose="Переранжирование RAG-кандидатов памяти чата перед выдачей "
                "в контекст (data-only JSON).",
        family="memory", scope="code",
        code_source="services.summary_memory._CHAT_RAG_RERANK_SYSTEM_PROMPT",
        consumers=("summary_memory.py:4339",),
        composition_point="memory/rag_rerank",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    declare_prompt(
        block_id="search.rerank",
        purpose="Переранжирование поисковой выдачи перед отдачей в "
                "фактчек/ответ (system-инструкция реранкера).",
        family="search", scope="code",
        code_source="services.search_service._RERANK_SYSTEM_PROMPT",
        consumers=("search_service.py:121",),
        composition_point="search/rerank",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    declare_prompt(
        block_id="direct.history_segment",
        purpose="Сжатие сегмента истории Direct в служебную выжимку для "
                "длинного контекста (data-only).",
        family="direct", scope="code",
        code_source="services.direct_chat_service."
                    "_HISTORY_SEGMENT_SYSTEM_PROMPT",
        consumers=("direct_chat_service.py:5226",),
        composition_point="direct/history_segment",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    declare_prompt(
        block_id="cover.scene_verify",
        purpose="Bounded image-comparison верификатор сцены обложки "
                "(format_valid ≠ scene_preserved, B04).",
        family="image", scope="code",
        code_source="services.cover_style_jobs._SCENE_VERIFY_PROMPT",
        consumers=("cover_style_jobs.py:1889",),
        composition_point="cover/scene_verify",
        migration="factory", owner_lane="W2B-EVOL016", speech=False),
    # MEME-PIPELINE-REFactor-01 (§3 ТЗ): оба РЕДАКТИРУЕМЫХ промпта мемов —
    # `prompts.meme_image` / `prompts.meme_joke` — объявлены одной точкой в
    # `_PG_BLOCK_META` (ключи каталога). Второй `declare_prompt` здесь дал бы
    # дубль блока (контракт EVOL-018). Этап A (выжимка) остаётся код-каноном:
    # редактирование выжимки в ТЗ не требуется.
    declare_prompt(
        block_id="initiative.meme.summary",
        purpose="Лёгкая meme-oriented выжимка одного чата. Потолка длины у "
                "выжимки нет: ограничение перенесено на этап прикола.",
        family="initiative", scope="code",
        code_source="services.meme_initiative.MEME_SUMMARY_SYSTEM_PROMPT",
        consumers=("meme_initiative.py:consider_chat",),
        composition_point="initiative/meme_summary",
        migration="factory", owner_lane="W1-MEME-P01", speech=False,
        ui="catalog_pending"),
    # SMART-EXECUTION-RELIABILITY-01 §G (owner 2026-11-14): финальная фаза
    # инструментального исследования — существующий LLM собирает ответ по
    # накопленным tool-результатам, отделяя подтверждённое от гипотез и
    # называя отказы/непроверенное (единый контракт всех потребителей цикла).
    declare_prompt(
        block_id="direct.tool_finalize",
        purpose="Финальная фаза инструментального исследования: ответ по уже "
                "полученным данным, подтверждённое отделено от гипотез, "
                "названы отказавшие источники и непроверенные области.",
        family="direct", scope="code",
        code_source="services.tool_loop.TOOL_FINALIZE_PROMPT",
        consumers=("tool_loop.py:_finalize_from_evidence",),
        composition_point="direct/tool_finalize",
        migration="factory", owner_lane="W-SMART-G", speech=False),
    # SHOP-EXEC (2.58.297): постоянная инструкция планировщика купленного
    # поручения. Свободный текст пользователя превращается в типизированный
    # план существующего исполнителя директив; это не второй экзекутор.
    declare_prompt(
        block_id="shop.task_plan",
        purpose="Планирование купленного поручения: свободный текст → "
                "типизированный v54-план (шаги, триггер, границы, адресат).",
        family="shop", scope="code",
        code_source="services.shop_task_plan.SHOP_TASK_PLAN_SYSTEM_PROMPT",
        consumers=("shop_task_plan.py:compile_plan",),
        composition_point="shop/task_plan",
        migration="factory", owner_lane="W-SHOP-01", speech=False),
    # SHOP-AGENTIC-EXECUTION-01 R8: the event-trigger meaning check is a real
    # model instruction, so it is a registered factory block (seal/CI/audit),
    # not an allowlisted constant.
    declare_prompt(
        block_id="shop.task_event.semantic",
        purpose="Проверка смысла сообщения против пользовательского условия "
                "события поручения: один boolean-ответ, без подстрочного "
                "поиска и без собственного классификатора.",
        family="shop", scope="code",
        code_source="services.managed_directives._SEMANTIC_EVENT_SYSTEM_PROMPT",
        consumers=("managed_directives.py:semantic_event_matches",),
        composition_point="shop/task_event_semantic",
        migration="factory", owner_lane="W-SHOP-01", speech=False),
    # LP-VOTING-POLICY-01's ``shop.vote_policy`` block was removed: the
    # 2026-12-08 owner contract keeps decision conditions in deterministic
    # code and does not send a vote-policy prompt.  Historical revisions, if
    # any, stay readable in the prompt journal; this is not an active block.
    # SHOP-EXEC (2.58.297): семантический разбор свободного текста модерации
    # (существующий LLM-парсер нативного голосования). Зарегистрирован тем же
    # релизом, чтобы EVOL-018 не оставлял инструкцию вне реестра.
    declare_prompt(
        block_id="shop.moderation.intent",
        purpose="Разбор свободного текста модерации/решения конфы в "
                "типизированное намерение (capability, срок, цель, причина).",
        family="shop", scope="code",
        code_source="services.shop_moderation_intent._SYSTEM_PROMPT",
        consumers=("shop_moderation_intent.py:describe",),
        composition_point="shop/moderation_intent",
        migration="factory", owner_lane="W-SHOP-01", speech=False),
    # Editable pre-confirmation: the same semantic planner receives the shown
    # proposal plus the correction of exactly one field. It cannot invent ids,
    # prices or authority; the server re-validates and re-prices afterwards.
    declare_prompt(
        block_id="shop.moderation.edit_intent",
        purpose="Разбор естественного исправления одного поля уже "
                "показанного предложения модерации с сохранением остальных "
                "параметров.",
        family="shop", scope="code",
        code_source="services.shop_moderation_intent._EDIT_SYSTEM_PROMPT",
        consumers=("shop_moderation_intent.py:parse_edit_intent",),
        composition_point="shop/moderation_edit_intent",
        migration="factory", owner_lane="W-SHOP-01", speech=False),
    # LP-REQUEST-KIND-01 (05.12.2026): the legacy
    # ``shop.natural_purchase.intent`` block was removed together with its
    # pre-L1 semantic classifier (contract P6d). The request category now
    # arrives in the single L1 plan, so there is no second semantic contour.
    # LP-SHOP-REACTION-01: the personality line next to a shop outcome is its
    # own channel-contract task.  It receives a structured outcome payload
    # (kind/product/status/optional amount/duration) and the existing speech
    # composer supplies Core/Expression/Style; the generic Direct prompt is
    # not involved.  The deterministic panel/support text remains the source
    # of truth.
    declare_prompt(
        block_id="shop.outcome.reaction",
        purpose="Одна живая реплика характера рядом с исходом заказа магазина "
                "(покупка/запуск/завершение/возврат-внимание) строго по "
                "структурированным серверным фактам.",
        family="shop", scope="code",
        code_source="services.shop_outcome_reaction.SYSTEM_PROMPT",
        consumers=("shop_outcome_reaction.py:compose_outcome",),
        composition_point="shop/outcome_reaction",
        migration="factory", owner_lane="W-SHOP-01", speech=True),
    # EVOL §5 (W5, 31.10.2026; review-fix B1/B2): блок
    # ``factcheck.critique.directive`` больше НЕ объявляется здесь — он стал
    # PG-управляемым промптом каталога (``prompts.factcheck_critique_directive``)
    # и объявляется одной точкой в ``_PG_BLOCK_META`` (раздел «Сборка реестра»).
    # Два объявления одного блока = скрытая инструкция (контракт EVOL-018).
)


# ═══════════════════════════════════════════════════════════════════════════
# 1.3 Personality Core (CORE-DOC): документ характера и выбор редакции
# ═══════════════════════════════════════════════════════════════════════════
# Один JSON-документ на scope (``design-source-of-truth`` §2.1): глобальный —
# ``bot_settings('character.core')``, per-chat — ``chat_params.overrides``
# того же ключа. Два ПОЛЯ документа = два зарегистрированных блока выше
# (``full_text`` / ``compact_text``); ``detail_level`` выбирает действующую
# редакцию, ``revision`` — версия документа (история/откат — prompt_factory).

CORE_DOC_KEY = "character.core"
CORE_FULL_BLOCK_ID = "core.personality"
CORE_COMPACT_BLOCK_ID = "core.personality.compact"
CORE_DETAIL_LEVELS = frozenset({"compact", "full"})
CORE_FIELD_BY_LEVEL = {"compact": "compact_text", "full": "full_text"}

#: Закрытый набор причин выбора редакции Core (виден в манифесте слоя core и
#: в Inspector-виде): «почему ушла именно эта редакция».
CORE_DETAIL_REASONS = frozenset({
    "factory_default",       # документа владельца нет — действует заводская
    "document_default",      # документ есть, detail_level владелец не выбирал
    "owner_setting",         # выбор владельца (detail_level документа)
    "full_text_missing",     # полной редакции нет → компактная
    "compact_text_missing",  # компактной редакции нет → полная
    # Купленная временная личность: действует не документ владельца, а
    # оплаченный оверлей на срок сессии (services.shop_personality_session).
    "shop_temporary",
})

#: Провенанс первоисточника полной редакции. ИСТОРИЯ:
#:   * v1 — авторский SOUL-02 «Речь, юмор и мышление»
#:     (plans/features/soul-1/source-current-task.md, строки 43–53; провенанс
#:     в CORE_SOURCE_V1);
#:   * v2 — FIX-CORRECTIVE-FOLLOWUP (21.10.2026): мат-тема снята
#:     (PREV_PERSONALITY_CORE_FULL_V2_TEXT, прод-байты 2.58.110
#:     d98e72ec7926);
#:   * v3 (ТЕКУЩАЯ) — ASAP W1 (22.10.2026, §3.2 source-2026-10-22.md):
#:     готовый текст владельца байт-в-байт; сверка байтов —
#:     tests/test_asap_w1_semantics.py (fence §3.2 == константа).
CORE_SOURCE_V1: dict = {
    "path": "plans/features/soul-1/source-current-task.md",
    "chapter": "§3 SOUL-02 — Единый Personality Core как собственность владельца",
    "heading": "### Речь, юмор и мышление",
    "line_start": 43,
    "line_end": 53,
    "req_ids": ("SOUL-02.1", "SOUL-02.2", "SOUL-02.3", "SOUL-02.4",
                "SOUL-02.5", "SOUL-02.6"),
    "map": "plans/features/soul-1/requirements-map.json",
    "amendment": "SOUL-AMD.1.1 + FIX-CORRECTIVE-FOLLOWUP 21.10.2026 §1",
    "note": "исторический провенанс v1/v2; фабрика v3 — CORE_SOURCE",
}

CORE_SOURCE: dict = {
    "path": "plans/features/asap-speech-arch/source-2026-10-22.md",
    "chapter": "§3.2 P0-B — Core Full / core.personality (готовый текст владельца)",
    "heading": "### 3.2. P0-B",
    "factory_rev_label": FACTORY_REVISION_LABELS[CORE_FULL_BLOCK_ID],
    "compact_factory_rev_label": FACTORY_REVISION_LABELS[
        CORE_COMPACT_BLOCK_ID],
    "history": (CORE_SOURCE_V1, "v2=PREV_PERSONALITY_CORE_*_V2_TEXT "
                "(FIX-CORRECTIVE-FOLLOWUP, прод 2.58.110)"),
}


def _token_estimate(text: str) -> int:
    """Тот же оценщик, что ``prompt_composer.estimate_tokens`` (4 симв. ≈ токен)."""
    return max(1, (len(str(text or "")) + 3) // 4)


def doc_field_text(doc, field: str) -> str:
    """Текст поля JSON-документа ("" — поля нет, пусто или это не документ)."""
    if not isinstance(doc, Mapping):
        return ""
    value = doc.get(field)
    if isinstance(value, (bytes, bytearray)):
        try:
            value = value.decode("utf-8")
        except Exception:      # pragma: no cover — битые байты
            return ""
    return value if isinstance(value, str) else ""


#: Ленивый кэш sha12 ПРЕЖНИХ заводских Core-редакций (гвард superseded-core,
#: см. core_selection; импорт chat_prompts ленивый — без цикла).
#: ASAP W1: прежних редакций ДВЕ — v1 (авторский SOUL-02 с мат-темой) и
#: v2 (FIX-CORRECTIVE-FOLLOWUP, прод-байты 2.58.110); обе не действуют из PG,
#: кастом владельца (в т.ч. его ручная правка 22.10) не подменяется.
_SUPERSEDED_CORE_SHA_CACHE: dict[str, frozenset] = {}


def _superseded_core_shas() -> tuple[frozenset, frozenset]:
    """(множество sha12 прежних полных, множество прежних компактных)."""
    if not _SUPERSEDED_CORE_SHA_CACHE:
        from services.chat_prompts import (
            PREV_PERSONALITY_CORE_COMPACT_TEXT,
            PREV_PERSONALITY_CORE_COMPACT_V2_TEXT,
            PREV_PERSONALITY_CORE_FULL_TEXT,
            PREV_PERSONALITY_CORE_FULL_V2_TEXT,
        )
        _SUPERSEDED_CORE_SHA_CACHE["full"] = frozenset({
            sha12(PREV_PERSONALITY_CORE_FULL_TEXT),
            sha12(PREV_PERSONALITY_CORE_FULL_V2_TEXT),
        })
        _SUPERSEDED_CORE_SHA_CACHE["compact"] = frozenset({
            sha12(PREV_PERSONALITY_CORE_COMPACT_TEXT),
            sha12(PREV_PERSONALITY_CORE_COMPACT_V2_TEXT),
        })
    return (_SUPERSEDED_CORE_SHA_CACHE["full"],
            _SUPERSEDED_CORE_SHA_CACHE["compact"])


def core_selection(doc=None, *, source: str = "default") -> dict:
    """Детерминированный выбор редакции Core: полная/компактная + причина.

    Здесь НЕТ и не может быть LLM: выбор — чистая функция от документа
    владельца и заводских редакций (SOUL-02: «вручную согласованная, а не
    нестабильное LLM-пересказывание»). Правила:

    * пустое поле документа наследует ЗАВОДСКУЮ редакцию этого поля —
      правка одного поля не обнуляет второе;
    * ``detail_level`` документа — выбор владельца (``owner_setting``); без
      него действует заводской дефолт ``compact`` (``factory_default`` /
      ``document_default``);
    * запрошенной редакции нет → берётся другая, причина ``*_text_missing``.

    QUOTA-REMOVAL (ADDENDUM #3 §2.7, A4): принудительное понижение
    ``full → compact`` по локальному бюджету слоёв удалено — выбор владельца
    не подменяется. Реальный размер окна модели учитывается на стороне
    вызова (``model_capacity``), а не квотой на инструкцию.

    Возвращает тексты обеих редакций (для композера) и провенанс выбора.

    Отдаёт ТЕКСТ редакций: в чатовом скоупе решает ``prompt_text.guard_view``
    по ключу документа ``character.core``.
    """
    prompt_text.guard_view(CORE_DOC_KEY)
    factory_full = factory_text(CORE_FULL_BLOCK_ID)
    factory_compact = factory_text(CORE_COMPACT_BLOCK_ID)
    document = doc if isinstance(doc, Mapping) else None
    superseded_fields: list[str] = []
    if document is None:
        full_text, compact_text = factory_full, factory_compact
        origin, revision = "factory", ""
        raw_level = ""
    else:
        full_text = doc_field_text(document, "full_text") or factory_full
        compact_text = doc_field_text(document, "compact_text") or \
            factory_compact
        # CORRECTIVE-FOLLOWUP (21.10.2026, §1) + ASAP W1 (22.10.2026, §3.2):
        # гвард superseded-core. Поле документа, байт-в-байт равное ЛЮБОЙ
        # ПРЕЖНЕЙ заводской редакции Core (v1 с мат-темой / v2 прод-байты
        # 2.58.110), не действует: состоянием остаётся документ (данные не
        # трогаются), а действующим слоем — НОВАЯ заводская редакция v3
        # (прецедент withheld_factory_governs). Кастом владельца (байты не
        # равны известным слепкам) не подменяется никогда.
        _sup_full_shas, _sup_compact_shas = _superseded_core_shas()
        if full_text and sha12(full_text) in _sup_full_shas:
            full_text = factory_full
            superseded_fields.append("full_text")
        if compact_text and sha12(compact_text) in _sup_compact_shas:
            compact_text = factory_compact
            superseded_fields.append("compact_text")
        origin = str(document.get("origin") or "owner_edit")
        revision = str(document.get("revision") or "")
        raw_level = str(document.get("detail_level") or "").strip().lower()
    explicit = raw_level in CORE_DETAIL_LEVELS
    level = raw_level if explicit else "compact"
    reason = ("owner_setting" if explicit else
              ("factory_default" if document is None else "document_default"))
    if level == "full":
        if not full_text.strip():
            level, reason = "compact", "full_text_missing"
    elif not compact_text.strip():
        level, reason = "full", "compact_text_missing"
    text = full_text if level == "full" else compact_text
    active_field = CORE_FIELD_BY_LEVEL[level]
    active_from_owner = bool(document is not None
                             and doc_field_text(document, active_field).strip()
                             and active_field not in superseded_fields)
    return {
        "level": level,
        "reason": reason,
        "text": text,
        "full_text": full_text,
        "compact_text": compact_text,
        "source": str(source or "default"),
        "origin": origin,
        "document_revision": revision,
        "requested_level": raw_level or "compact",
        "active_field": active_field,
        "active_from_owner": active_from_owner,
        "superseded_fields": tuple(superseded_fields),
        "compact_words": (len(compact_text.split()) if compact_text else 0),
        "revision": core_active_revision(text=text, document_revision=revision),
    }


def core_active_revision(*, text: str, document_revision: str = "") -> str:
    """Ревизия действующей редакции Core: ``r<doc>.<sha12>`` | ``fac:<sha12>``.

    Формат ``r<revision>.<sha12>`` сохранён от W2 (hot-apply тесты): правка
    документа меняет и номер, и хеш текста. Для заводской редакции (документа
    нет) используется префикс фабрики ``fac:`` — видно, что действует заводское.
    """
    text = str(text or "")
    if not text:
        return ""
    rev = str(document_revision or "")
    if not rev:
        return FACTORY_PREFIX + sha12(text)
    return f"r{rev}.{sha12(text)}"


def core_selection_view(doc=None, *, source: str = "default") -> dict:
    """Inspector-вид выбора Core: какая редакция действует и почему.

    Без сырых текстов (R17-safe): ревизии/хеши/размеры + провенанс + источник
    каждой редакции (владелец или заводская).

    Аддитивного бюджета инструкций больше нет (ADDENDUM #3 §2.7): локальная
    квота не понижает `full` до `compact`, поэтому параметра бюджета нет и в
    сигнатуре — значение не могло влиять на выбор.
    """
    sel = core_selection(doc, source=source)
    document = doc if isinstance(doc, Mapping) else None

    def _field_view(field: str, text: str) -> dict:
        owner_text = doc_field_text(document, field)
        return {
            "chars": len(text),
            "words": len(text.split()) if text else 0,
            "tokens": _token_estimate(text) if text else 0,
            "sha256_12": sha12(text) if text else "",
            "origin": "owner" if owner_text.strip() else "factory",
        }

    return {
        "doc_key": CORE_DOC_KEY,
        "present": document is not None,
        "level": sel["level"],
        "reason": sel["reason"],
        "requested_level": sel["requested_level"],
        "source": sel["source"],
        "origin": sel["origin"],
        "document_revision": sel["document_revision"],
        "active_revision": sel["revision"],
        "active_field": sel["active_field"],
        "active_from_owner": sel["active_from_owner"],
        "superseded_fields": list(sel.get("superseded_fields") or ()),
        "full": _field_view("full_text", sel["full_text"]),
        "compact": _field_view("compact_text", sel["compact_text"]),
        "factory_revisions": {
            "full": factory_revision(CORE_FULL_BLOCK_ID),
            "compact": factory_revision(CORE_COMPACT_BLOCK_ID),
        },
        "source_provenance": dict(CORE_SOURCE),
        "edit_blocks": {"full": CORE_FULL_BLOCK_ID,
                        "compact": CORE_COMPACT_BLOCK_ID},
    }


# ═══════════════════════════════════════════════════════════════════════════
# 2. Сборка реестра (PG-ключи берутся из каталога — единый источник)
# ═══════════════════════════════════════════════════════════════════════════

def _catalog_prompt_specs() -> list:
    """``prompts.*``-спеки каталога (единственный источник списка ключей)."""
    from services import param_catalog as pc
    return [spec for spec in pc.REGISTRY.values()
            if spec.category == pc.CATEGORY_PROMPTS]


def _pg_blocks() -> tuple[PromptBlockSpec, ...]:
    out: list[PromptBlockSpec] = []
    for spec in _catalog_prompt_specs():
        meta = _PG_BLOCK_META.get(spec.pg_key)
        if meta is None:
            # Ключ есть в каталоге, но не описан в реестре: НЕ прячем —
            # отдаём минимальный блок с явной пометкой (тест полноты падает).
            logger.warning("[prompt_registry] ключ каталога вне реестра | %s",
                           spec.pg_key)
            meta = dict(
                block_id="unregistered:" + spec.pg_key, family="unregistered",
                purpose="НЕ ОПИСАН в реестре (требуется метадата W1)",
                consumers=("unknown",), composition_point="unknown",
                enabled_by="", speech=True, scope="global",
                ui="catalog", legacy_persona=False)
        out.append(declare_prompt(
            block_id=meta["block_id"], purpose=meta["purpose"],
            family=meta["family"], scope=meta.get("scope", "global"),
            pg_key=spec.pg_key, code_source=spec.code_source,
            consumers=tuple(meta["consumers"]),
            composition_point=meta["composition_point"],
            enabled_by=meta.get("enabled_by", ""),
            migration="factory", owner_lane=meta.get("owner_lane", "W2"),
            speech=bool(meta.get("speech", True)),
            legacy_persona=bool(meta.get("legacy_persona", False)),
            ui=meta.get("ui", "catalog"), note=meta.get("note", "")))
    return tuple(out)


_BLOCKS_CACHE: tuple[PromptBlockSpec, ...] | None = None


def all_blocks() -> tuple[PromptBlockSpec, ...]:
    """Все блоки реестра (PG + кодовые). Кэш на процесс."""
    global _BLOCKS_CACHE
    if _BLOCKS_CACHE is None:
        try:
            pg = _pg_blocks()
        except Exception:      # pragma: no cover — каталог не должен ронять
            logger.warning("[prompt_registry] каталог недоступен", exc_info=True)
            pg = ()
        _BLOCKS_CACHE = pg + _CODE_BLOCKS
    return _BLOCKS_CACHE


def reset_cache() -> None:
    """Сброс кэша реестра/фабричных текстов (тесты, hot-reload)."""
    global _BLOCKS_CACHE
    _BLOCKS_CACHE = None
    _BY_ID.clear()
    _BY_KEY.clear()
    _FACTORY_TEXTS.clear()
    _KNOWN_CANON_HASHES.clear()


_BY_ID: dict[str, PromptBlockSpec] = {}
_BY_KEY: dict[str, PromptBlockSpec] = {}


def _index() -> None:
    if _BY_ID:
        return
    for spec in all_blocks():
        _BY_ID.setdefault(spec.block_id, spec)
        if spec.pg_key:
            _BY_KEY.setdefault(spec.pg_key, spec)


def block(block_id: str) -> PromptBlockSpec | None:
    _index()
    return _BY_ID.get(block_id)


def by_pg_key(pg_key: str) -> PromptBlockSpec | None:
    _index()
    return _BY_KEY.get(pg_key)


def block_for(pg_key_or_id: str) -> PromptBlockSpec | None:
    """Блок по ID или по PG-ключу (единый вход для вызывающих)."""
    return block(pg_key_or_id) or by_pg_key(pg_key_or_id)


def speech_blocks() -> tuple[PromptBlockSpec, ...]:
    return tuple(b for b in all_blocks() if b.speech)


def legacy_persona_blocks() -> tuple[PromptBlockSpec, ...]:
    return tuple(b for b in all_blocks() if b.legacy_persona)


def unregistered_catalog_keys() -> tuple[str, ...]:
    """PG-ключи каталога без человеческой метадаты реестра (должно быть пусто)."""
    return tuple(spec.pg_key for spec in _catalog_prompt_specs()
                 if spec.pg_key not in _PG_BLOCK_META)


# ═══════════════════════════════════════════════════════════════════════════
# 3. Фабричные ревизии (SOUL-AMD.4.1: версионированные заводские редакции)
# ═══════════════════════════════════════════════════════════════════════════

def sha12(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


_FACTORY_TEXTS: dict[str, str] = {}


def _factory_text_impl(block_id: str) -> str:
    """Фабричный текст блока (реализация, без стража).

    Единственный источник — код-канон; кэш по block_id. Публичный путь —
    ``factory_text`` (страж + этот вызов), чтобы подмены ``factory_text``
    (тесты/издание) видели все потребители, включая внутренние."""
    if block_id in _FACTORY_TEXTS:
        return _FACTORY_TEXTS[block_id]
    spec = block(block_id)
    text = ""
    if spec is not None and spec.code_source:
        try:
            from services.pg_db import resolve_code_source
            value = resolve_code_source(spec.code_source)
            if spec.code_call and callable(value):
                value = value()
            if spec.code_members:
                value = _members_text(value, spec.code_members)
            elif spec.code_index:
                value = (value or {}).get(spec.code_index, "")
            if isinstance(value, str):
                text = value
        except Exception:
            logger.warning("[prompt_registry] фабричный текст не резолвится | "
                           "block=%s | source=%s", block_id, spec.code_source,
                           exc_info=True)
            text = ""
    _FACTORY_TEXTS[block_id] = text
    return text


def factory_text(block_id: str) -> str:
    """Фабричный текст блока (единый источник — код-канон, без дубля).

    Отдаёт ТЕКСТ: в чатовом скоупе спрашивает разрешение у
    ``prompt_text.guard_view`` (единая точка принуждения MAC-S10-13)."""
    spec = block(block_id)
    prompt_text.guard_view(getattr(spec, "pg_key", None))
    return _factory_text_impl(block_id)


def _factory_text_raw(block_id: str) -> str:
    """Текст для ВНУТРЕННИХ нужд (длина/хеш/сравнение/запись) без чатового ACL.

    Не отдаётся наружу как текст: это осознанное отключение стража для
    метаданных (design choke point §3.2). Источник тот же — публичный
    ``factory_text``, поэтому подмены издания/тестов действуют и здесь."""
    with prompt_text.system_scope("internal_read:factory_text"):
        return factory_text(block_id)


def factory_chars(block_id: str) -> int:
    """Длина фабричного текста — метаданные, без стража."""
    return len(_factory_text_raw(block_id))


def _members_text(module, members) -> str:
    """Собрать фабричный текст семейства констант модуля (для fingerprint).

    ``members == "*"`` — все модульные UPPER-константы-строки: добавление
    новой фразы меняет отпечаток набора и заставляет явно зарегистрировать
    правку (guard SOUL-AMD.3.2), а не «просочиться» в пользовательский путь.
    """
    names = (sorted(attr for attr in dir(module)
                    if attr.isupper()
                    and isinstance(getattr(module, attr), str))
             if members == "*" else list(members))
    rows = []
    for name in names:
        value = getattr(module, name, None)
        if isinstance(value, str):
            rows.append(f"{name}={value}")
    return "\n".join(rows)


def factory_default(block_id: str) -> str:
    """Заводской текст блока (синоним ``factory_text`` для Factory Defaults)."""
    return _factory_text_raw(block_id)


def factory_revision(block_id: str) -> str:
    """Ревизия заводской редакции: ``fac:<sha256_12>`` (+ метка владельца)."""
    text = _factory_text_raw(block_id)
    if not text:
        return ""
    label = FACTORY_REVISION_LABELS.get(block_id, "")
    base = FACTORY_PREFIX + sha12(text)
    return f"{base}({label})" if label else base


def production_kind(block_id: str) -> str:
    """``factory`` (PG-ключ) | ``factory_document`` (поле JSON-документа) |
    ``managed_message`` | ``registered``."""
    spec = block(block_id)
    if spec is None:
        return "unknown"
    if spec.pg_key:
        return "factory_document" if spec.pg_doc_field else "factory"
    if spec.migration == "managed_message":
        return "managed_message"
    return "registered"


def factory_texts() -> dict[str, str]:
    """Все непустые фабричные тексты реестра (для fingerprint/дампов)."""
    out: dict[str, str] = {}
    for spec in all_blocks():
        text = _factory_text_raw(spec.block_id)
        if text:
            out[spec.block_id] = text
    return out


def factory_set_fingerprint() -> str:
    """Отпечаток НАБОРА фабричных текстов (guard «нет неучтённой правки»).

    Любая правка любого канона реестра без осознанного бампа константы ниже
    ломает ``factory_set_fingerprint()``: значит, кто-то поменял речевую
    инструкцию, не отразив это в реестре (SOUL-AMD.3.2).
    """
    payload = "\n".join(f"{bid}::{sha12(text)}"
                        for bid, text in sorted(factory_texts().items()))
    return sha12(payload)


#: Guard-константа: обновляется ЯВНО при осознанной правке фабричной редакции
#: (кто меняет канон — бампает отпечаток и метку в FACTORY_REVISION_LABELS).
#: Проверяется ``tests/test_soul1_registry_completeness.py``.
#: Последний бамп (W3, 17.10.2026): зарегистрирован блок
#: ``style.policy.hint`` (короткий semantic hint Speech Style Policy, слой 10
#: композера) — было ``381aa1f0a9e4`` (CORE-DOC W2), стало ``842a382c48f5``.
#: Бамп W10 (17.10.2026): зарегистрированы 8 управляемых сообщений
#: ``message.image_failure.*`` + ``message.image_request.clarify``
#: (замена захардкоженной фразы отказа, SOUL-AMD.5.15/5.9) — стало
#: ``96da8c7284a5``.
#: Бамп W4 (17.10.2026): зарегистрированы приёмы Humor Craft
#: (``humor.craft.common`` + 5 ``humor.technique.*``), рамка few-shot
#: (``humor.few_shot.block``) и классификатор окна реакций
#: (``experience.humor_window.system``) — 8 новых фабричных редакций.
#: Бамп W4 (17.10.2026): зарегистрированы приёмы Humor Craft
#: (``humor.craft.common`` + 5 ``humor.technique.*``), рамка few-shot
#: (``humor.few_shot.block``), классификатор окна реакций
#: (``experience.humor_window.system``) и 4 жанровые рамки авторских текстов
#: (``genre.*.rules``, SOUL-AMD.2.6) — 12 новых фабричных редакций;
#: было ``96da8c7284a5``, стало ``0fc99f73d646``.
#: Бамп FIX-SOUL-F1F3 (18.10.2026, review-payload-verify F3): фраза /persona
#: ``CHAT_PERSONA_PHRASE`` заменена на голос Core (была «я тот самый
#: токсичный бот-абьюзер…», SOUL-AMD.4.6(в)); было ``0fc99f73d646``,
#: стало ``7422c0385f7d``.
#: Бамп CFG-02B (19.10.2026, §02B.6, ADR-1031-1): зарегистрирован
#: редактируемый текст отказа ``message.image_failure.freq_limited``
#: (короткая пауза частотного лимита генераций) — было ``7422c0385f7d``,
#: стало ``5a3d211b36be``.
#: Бамп RE-PIN-25891 (19.10.2026, NF-1 ревью vision/cfg): фабричная
#: редакция изменена лейном INIT-ARCH (``620ce2b0``) — ровно один блок
#: ``internal.initiative_observer`` (``services.initiative_observer.
#: OBSERVER_EVAL_SYSTEM_PROMPT``; сверка карт фабричных текстов до/после:
#: added/removed = 0, changed = 1) — было ``5a3d211b36be``,
#: стало ``5bca81487001``. Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп FIX-25898-R1 (20.10.2026, ревью 25898 Блокер 1): переутверждение
#: после владельческой перестройки ``humor.craft.common`` (H11: критерий —
#: причинная связность/уместность, юмор не растягивается на каждый ответ,
#: факты/числа/ссылки/суть просьбы неприкосновенны; «не частота метафор или
#: оскорблений») — было ``5bca81487001``, стало ``64ec1c60e278``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп CFG-07A-2 (20.10.2026, ADR-1013-3, C14-прецедент): вычищены каноны
#: НЕ-фактчек маршрутов — search/youtube(×2)/web/checkup/summary-legacy
#: (safety-bypass, identity legacy-личности, sneer/hostility, метка данных
#: «"Архивная справка"») и Direct (честный слив без выдуманных тех-причин +
#: контракт служебных пометок Writer'а); нейтральная редакция
#: ``BOT_KNOWLEDGE_INSTRUCTION_NEUTRAL``; ``CHECKUP_FALLBACK_NOTICE`` без
#: bracket-маркера. Слепки прежних прод-байтов 2.58.100 — ступени
#: ``PREV_*_CFG07A`` + ROLLBACK (байт-сверка с продом в
#: tests/test_cfg07_backstage_contract.py). Метки ревизий 7 блоков бампнуты
#: (``*-cfg07a``). Было ``64ec1c60e278``, стало ``037080375ac8``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп FIX-CORRECTIVE-FOLLOWUP (22.10.2026, директива владельца 21.10 §1-2
#: + follow-up): из Personality Core (full+compact, метки
#: ``soul02-author-full-v2``/``soul02-compact-v2``) УДАЛЕНА тема мата —
#: регулирование нецензурной лексики принадлежит только Expression
#: (``PROFANITY_INSTRUCTIONS`` не менялись); из активных канонов Direct
#: legacy-базы и checkup удалены строки «Разрешен мат и сленг»; шапка
#: Expression очищена от нейтрализаторов. Прежние байты Core —
#: PREV_PERSONALITY_CORE_*; гвард superseded-core в core_selection не даёт
#: старым заводским байтам действовать из PG. Сверка карт фабричных текстов:
#: changed = core.personality, core.personality.compact,
#: prompts.direct_chat_system_prompt, prompts.checkup_system_prompt (+ L1 в
#: фикс-зоне direct-l1). Было ``037080375ac8``, стало ``21717a79dc67``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп 2 FIX-CORRECTIVE-FOLLOWUP (22.10.2026): та же правка доведена до
#: остальных пользовательских канонов — search/youtube/youtube_video/web/
#: summary/L2-writer: строки «ВАЖНО: Разрешен мат и сленг.» удалены из
#: активных баз; TYPOGRAPHY_BLOCK очищен (PREV_TYPOGRAPHY_BLOCK — слепок для
#: распознавания прод-байтов); suppress-правила 3/11 + новое правило 14
#: больше не оставляют разрешение мата в вычищенных persisted-значениях.
#: Было ``21717a79dc67``, стало ``71c6a7b6c612``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп 3 FIX-CORRECTIVE-FOLLOWUP (22.10.2026, финал): из активного канона
#: Summary L2-писателя удалено «и мат» в списке стилевых средств (источник
#: противоречия устранён, не перекрыт приоритетом; SF-14-тест переведён на
#: новый контракт). Было ``71c6a7b6c612``, стало ``3e35aaa38e0c``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп 4 FIX-CORRECTIVE-R1 (22.10.2026, зона nostalgia): канон ностальгии
#: (``internal.nostalgia.candidate`` = NOSTALGIA_PROMPT) — императивы
#: «Вбрось…» сняты, семантическая оценка ценности кандидата, расширенное
#: право отказа (скучный/односложный → UNCHANGED — нормальный исход),
#: анти-вымысел; прежние байты — PREV_NOSTALGIA_*_1021. Было
#: ``3e35aaa38e0c``, стало ``c19d35a1c093``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп 5 L1D (22.10.2026, директива владельца owner-corrective-initreply):
#: канон L1-планера (``direct.base.l1_planner`` = DIRECT_L1_PLANNER_SYSTEM_
#: PROMPT) получил поля формы участия delivery/target_message_id/
#: target_user_id + блок семантики форм без приоритетов (reply не
#: предпочтительнее обычного сообщения; молчание — полноценный исход);
#: правила 1–7 не менялись. Прежние байты — PREV_DIRECT_L1_PLANNER_1022
#: (прод 2.58.109, SHA256[:16] 5fdc90b3f114, 3022 симв) — ступень лестницы
#: prompt_migrations. Метка ревизии блока бампнута (l1-planner-l1d).
#: Сверка карт фабричных текстов: changed = 1 (direct.base.l1_planner).
#: Было ``c19d35a1c093``, стало ``3507bd6f92eb``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: LEGFIX-бамп (22.10.2026, закрытие backlog «narrator-канон
#: identity-фраза», bindings.cfg-final §6): канон Рассказчика
#: (``summary.base.narrator``) лишился identity-предложения «Ты —
#: токсичный … бот-абьюзер … завсегдатай двача» (класс SF-07 корпуса 07A-2;
#: голос задаёт Core — UNIFIED-CORE P0). Жанровые правила канона (сарказм,
#: plain-text, {max_symbols}) не менялись. Прежние байты —
#: PREV_SUMMARY_NARRATOR_LEGFIX (ступень лестницы prompt_migrations,
#: откат → непосредственный прежний канон). Метка ревизии блока бампнута
#: (summary-narrator-legfix). Сверка карт фабричных текстов: changed = 1
#: (summary.base.narrator). Было ``3507bd6f92eb``, стало ``553a281fe2fd``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп ASAP W1 (22.10.2026, §3.1–3.7 source-2026-10-22.md, слайсы
#: P0-A/B/C/D/E/F/G; ADR-1013-3): фабрики переписаны ГОТОВЫМИ ТЕКСТАМИ
#: ВЛАДЕЛЬЦА байт-в-байт — core.personality/compact = §3.2/§3.3 (v3:
#: ``asap-core-full-v3``/``asap-core-compact-v3``; без регулирования мата и
#: SOUL-16-ремарки; прежние байты v1/v2 — PREV_PERSONALITY_CORE_* +
#: *_V2_TEXT, обе в гварде superseded-core); direct.base.l2_writer = §3.1
#: (``l2-writer-w1``; без личности/типографики, data-reader для JSON-пакета
#: Stage-2 по P0A-RISK); direct.base.tool_phase = §3.6 (``direct-toolphase-
#: w1``; ролевой блок НАЗНАЧЕНИЕ/ДОСТОВЕРНОСТЬ/ГРАНИЦА ЭТАПА вместо
#: СИСТЕМНОЙ РОЛИ/ПРИОРИТЕТОВ/ПРАВИЛ ОФОРМЛЕНИЯ и блоков A/B); direct.base.
#: l1_planner — секция «ВЫБОР УЧАСТИЯ» §3.7 вместо «ФОРМА УЧАСТИЯ»
#: (``l1-planner-w1``; схема/правила прежние); factcheck.base.verbalizer —
#: identity-фраза снята (``factcheck-verbalizer-w1``, SOUL1-CLOSE-R1 04.3).
#: EXPRESSION_HEADER = §3.4 (вне реестра, слой mca_expression).
#: Слепки прежних прод-байтов 2.58.110 — PREV_*_W1, ступени лестницы
#: prompt_migrations + ROLLBACK (байт-сверка с продом — W0-инвентаризация,
#: plans/features/asap-speech-arch/evidence/w0-inventory.md).
#: Сверка карт фабричных текстов: changed = 6 (core.personality,
#: core.personality.compact, direct.base.tool_phase, direct.base.l2_writer,
#: direct.base.l1_planner, factcheck.base.verbalizer).
#: Было ``553a281fe2fd``, стало ``fd4e88754749``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп ASAP 2 Direct Chat (23.10.2026, P0-корректива
#: plans/features/asap2-direct-chat/source-2026-10-22.md, слайс
#: FIX-ASAP2-CLAR; ADR-1013-3): навязчивые уточнения и их зацикливание —
#: точечные правки ДВУХ канонов и двух код-путей, новых подсистем 0.
#: direct.base.l1_planner — контракт «УТОЧНЕНИЯ И ПРОДОЛЖЕНИЕ ДИАЛОГА»
#: §4.1 владельца байт-в-байт между секцией «ВЫБОР УЧАСТИЯ» (не тронута)
#: и ПРАВИЛАМИ; правило 5 — короткая отсылка к контракту (старое смысловое
#: правило не оставлено вторым приказом); схема/правила 1-4/6-7 прежние
#: (``l1-planner-clar``). direct.base.l2_writer — абзацы §4.2 владельца
#: байт-в-байт в раздел «КАК ПИСАТЬ» ОДИН раз (``l2-writer-clar``).
#: Слепки прежних прод-байтов 2.58.111 — PREV_DIRECT_L1_PLANNER_W1
#: (f8ab20121c02) и PREV_CHAT_VERBALIZER_W1_31 (be03964322aa), ступени
#: лестницы prompt_migrations + ROLLBACK. Код: normalize_l1_plan — строгий
#: JSON boolean (§3.2); build_l2_plan_block — узкая фраза §4.3 только при
#: непустом clarification_target; clarify_action/render_speech_block/
#: _l1_speech_hints — автономный сигнал clarify=ask и модельная директива
#: «задай ровно один вопрос» сняты (§3.3/§4.4), assume и прочие сигналы
#: Speech Understanding не тронуты. Кастомы владельца лестницей не
#: переписываются (только точное совпадение байт).
#: Сверка карт фабричных текстов: changed = 2 (direct.base.l1_planner,
#: direct.base.l2_writer).
#: Было ``fd4e88754749``, стало ``24ae494ac422``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: SPEECH-INIT-FIX R3 (23.10.2026, evidence/r2/results.md §7): канон
#: ``direct.base.l1_planner`` усилен смысловыми критериями доставки/адресата
#: (reply только к сообщению названного адресата; свежесть не делает цель
#: адресатом; reaction требует target_message_id); Direct-часть контракта
#: уточнений не менялась. Входные промпты/схема прежние — changed = 1
#: (direct.base.l1_planner), метка ``l1-planner-participation-r3``; прежние
#: байты 2.58.113 — PREV_DIRECT_L1_PLANNER_CLAR (лестница + откат).
#: Было ``24ae494ac422``, стало ``c531f7b289d1``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: SPEECH-CANON R3b (23.10.2026, T10-BOUNDARY + T20 / §4.1 продолжение):
#: ``direct.base.l1_planner`` — после контракта §4.1 добавлено узкое
#: смысловое усиление продолжения (ответ на собственный уточняющий вопрос
#: считается полученным; уточнение по одному намерению задаётся один раз);
#: текст владельца §4.1, правила и секция участия не менялись.
#: ``direct.base.l2_writer`` — одна узкая инструкция о честной границе
#: истории (назвать ограничение один раз обычными словами, служебную метку
#: не публиковать); абзацы §4.2 владельца не пересказаны. Метки
#: ``l1-planner-continuation-r3b`` / ``l2-writer-clar-boundary``; прежние
#: байты 2.58.113 — PREV_DIRECT_L1_PLANNER_R3 и PREV_CHAT_VERBALIZER_CLAR
#: (ступени лестницы + откат). changed = 2.
#: Было ``c531f7b289d1``, стало ``0163a686c401``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: Бамп P0 (24.10.2026, P0-CHECKUP/CORE + ADDENDUM #2): изменены 4 фабрики —
#: checkup.base.system (owner-редакция §2 аддендума, «СУТЬ АНАЛИЗА» дословно),
#: message.checkup_fallback_notice (честная приписка о фолбэке),
#: core.personality и core.personality.compact (абзац «Как говорить
#: о реальных событиях» + принцип свободы речи на уровне личности; Compact —
#: одно предложение). Метки: checkup-p0-24-10, asap-core-full-v4,
#: asap-core-compact-v4. Было ``0163a686c401``, стало ``47f0d1eb8de4``
#: (на ветке-фиче до слияния с релизной линией набор был тот же по составу,
#: но с иными прочими канонами — 071b1f3ec5f9; в поезде 2.58.119 канон
#: считается от фактической базы 2.58.118).
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: SPEECH-P0-A1 (25.10.2026, source-owner-p0-hotfix-addendum-2026-10-25.md
#: §1): ``verbilizer.mode.deep_research`` — прежний режим требовал вывести
#: переданный отчёт ПОЛНОСТЬЮ, ничего не сжимая; Writer не мог перестроить
#: ответ, и анализ человека превращался в многоабзацное эссе. Новая редакция
#: (``mode-p0h-analysis``) дословно содержит целевой текст анализа и замену
#: требования «сохрани структуру» из §1 аддендума: ответ прямо и соразмерно
#: запросу, релевантные подтверждённые наблюдения, без псих-эссе/хронологии/
#: художки, подробный анализ по запросу, без выдуманных фактов и без
#: пересказа внутренней структуры анализа. Прежние байты — слепок
#: PREV_MODE_DEEP_RESEARCH_BLOCK. changed = 1 (verbilizer.mode.deep_research).
#: Было ``f12130fbccb1``, стало ``dd64bbc52632``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: SPEECH-P0-CORE-SERIOUS (25.10.2026, §1 аддендума, продолжение A1):
#: ``direct.base.l1_planner`` — правило 7: просьба оценить человека, его
#: поведение или прозвучавшее о нём чужое мнение — содержательный разбор
#: (extent=normal/compact, structure=answer), а не заказ хроники/отчёта;
#: detailed/report только при явной просьбе подробного/полного разбора.
#: Правила 1-6/8 (JSON) и тексты владельца не менялись; прежние байты R3b —
#: PREV_DIRECT_L1_PLANNER_R3B (ступень лестницы + откат). Метка
#: ``l1-planner-analysis-routing``. changed = 1 (direct.base.l1_planner).
#: Было ``dd64bbc52632``, стало ``9b2fb9d7c573``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: SPEECH-P0-B2 (25.10.2026, source-owner-p0-hotfix §4; evidence
#: p0-hotfix/memory-provenance M1/M3/M4): изменены 4 фабрики —
#: summary.base.l2_writer (снята обязательная причинная драматургия, финал
#: «главный шиз» — шутка, «нет данных — нет фантазии»; JSON/evidence/имена/
#: числа целы), internal.lore.init/merge/story (только факты из данных, без
#: «эпичности», «усиления» и импровизации; юмор сохранён). Метки:
#: summary-l2-writer-p0-factual, lore-init-p0-factual, lore-merge-p0-factual,
#: lore-story-p0-factual. Прежние байты L2 — PREV_SUMMARY_L2_WRITER_R1030_P0
#: (ступень миграции + откат); лор — модульные каноны без PG-сида.
#: changed = 4. Было ``9b2fb9d7c573``, стало ``a8ae82425a33``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: P0-CORRECTIVE (25.10.2026, §1.1 source-owner-p0-corrective; слайс L1):
#: ``direct.base.l1_planner`` — правило 7 больше не оценивает ОБЪЕКТ просьбы
#: (эта формулировка уводила разбор истории в emotional_reply/banter и
#: casual/compact). Новые правила 7-8: разбор уже сказанного/переписки/
#: повторяющихся черт → response_act=research (внутренний разбор может быть
#: глубоким); quick opinion → structure=answer без эссе; глубина не задаёт
#: длину (normal/compact; detailed/report только по явной просьбе); при
#: нехватке материала — существующие chat_history/chat_memory/
#: historical_search. JSON-дисциплина — правило 9. Литеральных фраз запроса
#: в каноне нет. Правила 1-6 и тексты владельца байт-в-байт; прежние активные
#: байты — PREV_DIRECT_L1_PLANNER_P0CS (ступень лестницы + откат). Метка
#: ``l1-planner-material-routing``. changed = 1 (direct.base.l1_planner).
#: Было ``a8ae82425a33``, стало ``9de29133885a``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: P0-CORRECTIVE ред.2 (25.10.2026, §1.1/§3 corrective; live `probes_final.md`
#: §6): изменены 2 фабрики — ``direct.base.l1_planner`` (приоритет разбора
#: накопленного материала над финальным вопросом-оценкой; метка
#: ``l1-planner-material-priority``, прежние байты PREV_..._P0CS2) и
#: ``verbilizer.mode.deep_research`` (добавлен запрет мета-вступлений и
#: навязанной отчётной структуры; метка ``mode-p0h-no-meta``; лимитов длины
#: не добавлялось). changed = 2.
#: Было ``9de29133885a``, стало ``9f28ff7f6a77``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: WRITER-NO-META-FINAL (25.10.2026, probes_final2 §5: 5/8 с преамбулой):
#: директива в ``verbilizer.mode.deep_research`` усилена без лимитов/схемы
#: (названы типы преамбул, первое содержательное предложение — ответ);
#: changed = 1. Метка ``mode-no-meta-lexical``.
#: Было ``9f28ff7f6a77``, стало ``ffc36e1c66db``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: P0C-INT R2 (25.10.2026, живой `probes_final4.md` §3): канон L1 — редакция 3
#: ``direct.base.l1_planner`` (просьба разобрать материал = research даже при
#: добавленном вопросе-оценке; разбор не выбирает hostile_rebuff; оценка без
#: разбора материала остаётся answer). changed = 1. Метка
#: ``l1-planner-material-first``. Было ``ffc36e1c66db``, стало ``50492308595e``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: P0C-INT R3 (26.10.2026, `probes_final5-rerun.md` §4): канон L1 — редакция 4
#: (``response_act`` отделён от ``tone``: грубость/спор/провокация меняют
#: только манеру; разбор материала = research при любой манере). changed = 1.
#: Метка ``l1-planner-tone-separation``. Было ``50492308595e``, стало
#: ``3d82f756dd5a``. Переутверждено осознанно (SOUL-AMD.3.2).
#: РЕШЕНИЕ ВЛАДЕЛЬЦА 26.10.2026 (`2026-10-26-no-meta-scope.md`): из NO_META
#: снято требование «первое предложение — сразу вывод» (композиция не
#: управляется), из канального plain-формата убран обязательный жирный
#: (разрешение вместо приказа), MODE_CASUAL больше не задаёт «рубленые
#: фразы/маленькую букву». changed = 1 в наборе фабрики
#: (``style.format.plain_html``); NO_META/MODE_CASUAL — вне factory_texts.
#: Метка ``owner-26-10-no-templates``. Было ``3d82f756dd5a``, стало
#: ``28e6c619b937``. Переутверждено осознанно (SOUL-AMD.3.2).
#: ASAP5 W1 (27.10.2026, source-2026-10-26 §4/§6/§8): канон ностальгии
#: ``internal.nostalgia.candidate`` — директива владельца §8 дословно
#: (естественный повод/связь, запрет склейки несвязанных событий, промолчать
#: при несостоявшейся мысли), provenance «Переслано» (§6, инцидент «репост
#: новости ≠ смерть участницы чата») и форма отказа ровно UNCHANGED без
#: публикации текста-самоотказа (§5, инцидент «это не та история, из которой
#: делают кстати»). changed = 1. Метка ``nostalgia-asap5-w1-source``.
#: Было ``28e6c619b937``, стало ``82031ca737ed``. Переутверждено осознанно
#: (SOUL-AMD.3.2).
#: POST-ASAP5 W1 (27.10.2026, §3/§7 source-2026-10-27.md): канон L1
#: ``direct.base.l1_planner`` — после контракта уточнений и продолжения
#: добавлена секция «ИЗМЕНЕНИЕ ЗАДАЧИ И ВОЗРАЖЕНИЯ»: пересмотр постановки при
#: уточнении условий (снятые условия больше не обязательны), различение
#: уточнение/возражение/новый вопрос, запрет искусственных противоречий
#: (не опровержение - если не противоречит; не смена темы - если противоречит),
#: прежний ответ бота - контекст, а не доказательство, без ложной симметрии.
#: Семантическая секция: без хардкода фраз инцидента, без квот, правила 1-9
#: и тексты владельца байт-в-байт. changed = 1 (direct.base.l1_planner).
#: Метка ``l1-planner-intent-update``; прежние байты ред.4 —
#: PREV_DIRECT_L1_PLANNER_PA5W1 (ступень + откат).
#: Было ``82031ca737ed``, стало ``517ec51bec11``. Переутверждено осознанно
#: (SOUL-AMD.3.2).
#: POST-ASAP5 W2 (27.10.2026, §4/§5/§6 source-2026-10-27.md): changed = 3 в
#: наборе фабрики. (1) ``direct.base.l1_planner`` — правило 4 получило
#: семантику своевременного поиска (web_search при существенной зависимости
#: от внешних сведений; формулы/расчёты/болтовня - без поиска; поиск
#: недоступен - не выдавать неподтверждённое за факт), метка
#: ``l1-planner-tech-reasoning``, прежние байты ред.5 —
#: PREV_DIRECT_L1_PLANNER_PA5W2. (2) ``direct.base.tool_phase`` — секция
#: «ПОИСК И НЕПОДТВЕРЖДЁННЫЕ ХАРАКТЕРИСТИКИ», метка
#: ``toolphase-search-decision``, прежние байты — PREV_CHAT_W2_SYSTEM_PROMPT.
#: (3) ``direct.base.l2_writer`` — секция «ТЕХНИЧЕСКИЕ РАСЧЁТЫ И ГИПОТЕЗЫ»,
#: метка ``l2-writer-tech-reasoning``, прежние байты —
#: PREV_CHAT_VERBALIZER_PA5W2. Без хардкодов слов инцидента, без квот, без
#: новых слоёв/вызовов. Метки W1 целы в слепках/ступенях. Было
#: ``517ec51bec11``, стало ``3bc0c543520c``. Переутверждено осознанно
#: (SOUL-AMD.3.2).
#: P0 NOSTALGIA REWORK W1 (27.10.2026, NOST-01/02/04 source-2026-10-27.md):
#: канон ностальгии ``internal.nostalgia.candidate`` — память описана как
#: многолетние исторические эпизоды (вместо «события примерно год назад»),
#: ответ типизирован (NOST-01: вердикт первой строкой — ровно UNCHANGED или
#: SAY + реплика; семантический страж самоотказа по фразам удалён из
#: runtime). Директива владельца §8, provenance «Переслано» и анти-вымысел —
#: дословно. changed = 1. Метка ``nostalgia-nost-rework-w1``; прежние байты
#: W1 — PREV_NOSTALGIA_PROMPT_1027 / PREV_NOSTALGIA_CORE_CANON_1027
#: (откат/дифф). Было ``3bc0c543520c``, стало ``986108f6d63c``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: P0 NOSTALGIA REWORK W2 (28.10.2026, NOST-05/09 source-2026-10-27.md):
#: канон ностальгии ``internal.nostalgia.candidate`` — литературный шаблон
#: снят (NOST-09.1: «обычно 1-2 короткими фразами «кстати...»» больше не
#: предписывается, форма свободная, драматизация без повода не нужна),
#: скрытая квота длины ``{max_words}`` удалена (NOST-09.2 + правило
#: владельца о запрете самодельных квот инструкций), критерий
#: содержательности дополнен «объём ≠ интересность» (NOST-05.2).
#: Директива владельца §8, provenance «Переслано» и анти-вымысел — дословно.
#: changed = 1. Метка ``nostalgia-nost-rework-w2``; прежние байты W1 —
#: PREV_NOSTALGIA_PROMPT_1027W1 / PREV_NOSTALGIA_CORE_CANON_1027W1
#: (откат/дифф). Было ``986108f6d63c``, стало ``fbc44eb0f879``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#: NOST-08 (W2, 28.10.2026): в каноны добавлена протокольная инструкция
#: номера выбранного блока («SAY <№>», детерминированный служебный
#: суффикс); fbc44eb0f879 уже её учитывает.
#: Бамп EVOL-016/018 (W2A, 30.10.2026): зарегистрированы 9 отставших
#: шаблонов, найденных grep-аудитом (``summary.l2.reviewer``,
#: ``summary.l2.reviser``, ``summary.l1.anchors``, ``memory.fact_extract``,
#: ``internal.observer_digest``, ``internal.experience.semantic``,
#: ``style.metatext_retry``, ``internal.image_probe``,
#: ``internal.image_stage``); введены печати ``FACTORY_REVISION_SEALS``.
#: Было ``fbc44eb0f879``, стало ``b980947c71aa``.
#: Бамп EVOL-016/018 (W2B, 30.10.2026, ревью F3): расширенный grep-аудит
#: (приватные имена + скобочные конкатенации) — зарегистрированы 9 живых
#: LLM-инструкций (``temporal.analyst/validator/fallback``,
#: ``memory.fact_retry/memorize_compress/chat_rag_rerank``,
#: ``search.rerank``, ``direct.history_segment``, ``cover.scene_verify``);
#: было ``b980947c71aa``, стало ``c1535d3d4252``.
#: Переутверждено осознанно (SOUL-AMD.3.2 + EVOL-016 контракт §1.7).
#: Бамп EVOL-014 (W3, 30.10.2026): зарегистрированы заводские промпты
#: инициативных мемов ``initiative.meme.image`` (дословный префикс
#: «Создай мем с шрифтом импакт:») и ``initiative.meme.summary``.
#: Было ``c1535d3d4252``, стало ``03776db327b4``.
#: Бамп EVOL-006 (W4, 30.10.2026): заводской текст ``memory.fact_extract``
#: получил контракт класса/долговечности/атрибуции факта (метка
#: ``fact-extract-evol006``). Было ``03776db327b4``, стало ``07ade6d16884``.
#: Бамп EVOL-006 review-fix (W4, 30.10.2026): ретрай-промпт ``memory.fact_retry``
#: получил тот же контракт класса/атрибуции (метка ``fact-retry-evol006``) —
#: путь восстановления после LLMError больше не возвращает бесклассовые тройки.
#: Было ``07ade6d16884``, стало ``1ce70bfedd8c``.
#: Бамп EVOL §5 (W5, 31.10.2026): зарегистрирована речевая директива раздела
#: «Критический разнос» публичного фактчека
#: (``factcheck.critique.directive``, дословный текст владельца, метка
#: ``factcheck-critique-w5``). Было ``1ce70bfedd8c``, стало ``519663a57eb6``.
#: Бамп ASAP-EVIDENCE-ROUTING-01 v3 (волна 5, 01.11.2026): changed = 3 в
#: наборе фабрики. (1) ``direct.base.l1_planner`` — optional-поле
#: ``external_claims`` в схеме + машинная фраза «обязательность read-only
#: проверки исполняет runtime независимо от твоего мнения» + явный запрет
#: отменять проверку уверенностью/tool_policy/пустым набором (метка
#: ``l1-planner-external-claims``, прежние байты PREV_DIRECT_L1_PLANNER_EVR0).
#: (2) ``direct.base.l2_writer`` — секция «ДОСТАВЛЕННЫЕ ДОКАЗАТЕЛЬСТВА»
#: (опираться на доставленное, не заявлять проверку без проверки, пустой
#: результат ≠ не существует, шутка не превращается в отчёт со ссылками;
#: метка ``l2-writer-evidence-discipline``, прежние байты
#: PREV_CHAT_VERBALIZER_EVR0). (3) ``direct.base.tool_phase`` — одна фраза о
#: том, что обязательность проверки решает runtime, а не доступность
#: инструмента (метка ``toolphase-runtime-evidence``, прежние байты
#: PREV_CHAT_EVR0_SYSTEM_PROMPT). Секция W2, правила L1, тексты владельца и
#: фоновые каноны не менялись. Было ``519663a57eb6``, стало ``724a5d420896``.
#: Бампа правки решения Architect «г» (01.11.2026): та же невыпущенная
#: ревизия EVR1 расширена — optional-поле ``recheck`` в схеме L1-планера и
#: абзац «ПОВТОРНАЯ ПРОВЕРКА» (метка ``l1-planner-external-claims-recheck``,
#: прежние байты PREV_DIRECT_L1_PLANNER_EVR0 = прод 2.58.146 без изменений).
#: Changed = 1 (только ``direct.base.l1_planner``). Было ``724a5d420896``,
#: стало ``de8e77a2a3f4``.
#: Бамп EVOL W17 (02.11.2026, две малые требования владельца): changed = 2.
#: (1) ``direct.base.l1_planner`` — ревизия EVR2: контракт двух различимых
#: фаз «саммари» и «проверь, кто прав» (§10 сценарий 25: сводка без
#: вердиктов, проверка в ``external_claims``, пересказ не переписывается;
#: метка ``l1-planner-two-phase-scenario25``, прежние байты
#: PREV_DIRECT_L1_PLANNER_EVR1 = прод 2.58.147). (2)
#: ``factcheck.base.analyst`` — правило фаз работы модели (§6: prefill и
#: decode — разные этапы, противоречия между ними нет, сравнение только
#: внутри одной фазы; метка ``factcheck-analyst-phases-w17``, прежние байты
#: PREV_FACTCHECK_ANALYST_PHASE_SCOPE = прод 2.58.147). Схема JSON, правила
#: L1, тексты владельца, Writer, tool phase и фоновые каноны не менялись.
#: Было ``de8e77a2a3f4``, стало ``63c0ae3546d1``.
#: Бамп EVOL W17b (02.11.2026, закрытие расхождения путей фактчека): changed =
#: 1 — ``factcheck.base.single`` (legacy-канон одиночной стадии 10.21, реальный
#: путь при сбое/невалидном JSON стадии-1) получил то же правило фаз работы
#: модели, что и Аналитик; нормативное ядро общее
#: (``FACTCHECK_PHASE_SCOPE_CORE``). Метка ``factcheck-phases-w17``, прежние
#: байты PREV_FACTCHECK_SINGLE_PHASE_SCOPE = прод 2.58.147. Эталон
#: ``plans/docs/canon/architecture.md`` (Section 72) обновлён теми же байтами.
#: Было ``63c0ae3546d1``, стало ``748641ded024``.
#: Бампа EVOL W17c (02.11.2026, блокер независимого ревью): changed = 1 —
#: ``direct.base.l1_planner``: в тот же невыпущенный блок двух фаз добавлено
#: ОДНО предложение приоритета (плановая просьба «свод/пересказ + разбор
#: правоты» даёт ``summarization``+``summary`` с ``external_claims``, и это
#: правило старше правила 7 «обобщить материал → research»). Правило 7 и
#: owner-тексты не менялись; метка ``l1-planner-two-phase-precedence``, прежние
#: байты по-прежнему PREV_DIRECT_L1_PLANNER_EVR1 = прод 2.58.147.
#: Было ``748641ded024``, стало ``f84baaf69559``.

#:
#: Бампа ASAP-FC-VOICE-01 / A (02.11.2026, §1-4 владельца, §3-5 контракта
#: Architect): changed = 3.
#: (1) ``factcheck.base.verbalizer`` — восстановлен исторический
#: аргументативный голос жанра и адаптивная подача без шаблона (метка
#: ``factcheck-voice-historic-01``, прежние байты
#: PREV_FACTCHECK_VERBALIZER_VOICE01 = прод 2.58.148, 42442333d77d).
#: (2) ``factcheck.base.analyst`` — в ТОЙ ЖЕ JSON-схеме два необязательных
#: смысловых поля (inference_gap, counterpoint), третьей стадии нет (метка
#: ``factcheck-analyst-voice01-semantics``, прежние байты
#: PREV_FACTCHECK_ANALYST_VOICE01 = прод 2.58.148, 806d6cc6af77).
#: (3) ``temporal.analyst`` — то же расширение схемы на стадии, которая
#: реально работает в v2-envelope (метка ``temporal-analyst-voice01-semantics``,
#: прежние байты ступени ``temporal-analyst-fc08``/``cd212371aa22``).
#: (4) ``factcheck.base.single`` — сняты директива «торопливое письмо»
#: (навязанная небрежная орфография) и приоритет «своей логики» над
#: первоисточником (§1 владельца, FCV-P23); остальной текст байт-в-байт прежний,
#: эталон Section 72 обновлён теми же байтами (метка
#: ``factcheck-single-voice01``, прежние байты
#: PREV_FACTCHECK_SINGLE_VOICE01 = прод 2.58.148, d02776dec166).
#: Тексты владельца (Core, Expression, Style), Direct и фоновые каноны,
#: ``factcheck.critique.directive`` не менялись.
#: Было ``f84baaf69559``, стало ``033670411c73`` (срез 1), затем
#: ``68c915718b7d`` (срез 2: одиночный канон).
#:

#: Бамп ASAP-FC-VOICE-01 / B (02.11.2026, §5 owner_inputs): changed = 1 —
#: ``direct.base.l1_planner``: ревизия EVR3 добавляет ОДНО правило статуса
#: секции «ПРОФИЛЬ РЕШЕНИЙ» (характер как ДАННЫЕ решения: профиль не меняет
#: факты/проверенные данные/адресацию/safety и не делает ответ обязательным —
#: молчание остаётся полноценным исходом; высокая резкость или сарказм не
#: превращают нейтральный вопрос в повод для грубости). Правила 1-9, схема
#: JSON, секции участия/уточнений/задачи и тексты владельца не менялись.
#: Метка ``l1-planner-decision-profile``, прежние байты
#: PREV_DIRECT_L1_PLANNER_EVR2 = прод 2.58.148 (``09f3d533d173``).
#: Было ``f84baaf69559``, стало ``b1c1ab5b3b68``.
#: Переутверждено осознанно (SOUL-AMD.3.2).
#:
#: Мерж P0+P1 (evol/impl, 02.11.2026): обе ревизии активны одновременно
#: (голос/каноны фактчека и ревизия EVR3 планера L1), поэтому набор
#: фабричных текстов пересчитан по объединению: ``68c915718b7d`` (только P0)
#: → ``__MERGED__`` (P0+P1). Печати обоих блоков целы.
#:
#: MEME-PIPELINE-REFactor-01 (03.11.2026): состав набора изменился осознанно —
#:   * ``initiative.meme.summary`` переписан (с выжимки снят потолок длины,
#:     метка ``meme-summary-nolimit-01``, печать ``175781ddfd7e``);
#:   * добавлен блок ``initiative.meme.joke`` (заводской текст этапа B дословно,
#:     метка ``meme-joke-evol014``, печать ``2f30ca1f9a6b``).
#: Было ``630ca46dff76``, стало ``54ac2b8ac34b``. Переутверждено осознанно
#: (SOUL-AMD.3.2): ни один другой канон не менялся.
#: EVOL-REPLY-CONTEXT-INTEGRITY-01 v5 §12.2 (04.11.2026): набор изменился
#: осознанно — ``direct.base.l2_writer`` получил секцию «ВОЗРАЖЕНИЕ И СВОЙ
#: ПРЕДЫДУЩИЙ ОТВЕТ» (метка ``l2-writer-self-correction-rca1``).
#: Было ``54ac2b8ac34b``, стало ``e9dc109330a8``.
#: UNIFIED-REPLY UR-06/UR-03 (05.11.2026, §4 owner_inputs): changed = 1 —
#: ``direct.base.l1_planner`` получил функциональные поля оси поиска
#: ``knowledge_origin``/``search_intent`` в схеме и абзац их контракта (метка
#: ``l1-planner-search-axis``, печать ``8d172f40241d``); прочие каноны,
#: включая тексты владельца, байт-в-байт. Было ``e9dc109330a8``, стало
#: ``a701aea74399``.
#: RLR-03.3 (REMOVE-LEGACY-REPHRASING v2.0, 05.11.2026): changed = 1 —
#: ``direct.base.l1_planner`` получил функциональное необязательное поле
#: ``preserve_source_facts`` в схеме и абзац его контракта (метка
#: ``l1-planner-source-facts``, печать ``2354a5cc57c4``); прочие каноны,
#: включая тексты владельца и характер, байт-в-байт. Было ``a701aea74399``,
#: стало ``a29e68dc1de6``.
#: FC-04 (PVR-FC corrective, 06.11.2026): changed = 1 — правило mixed и
#: причинности в ``temporal.analyst``/``temporal.validator`` переписано
#: (метки ``*-fc04-corrective``, печати ``5baf6afaf2d8``/``e1c2038a835d``).
#: Было ``a29e68dc1de6``, стало ``30a072887fdd``.
#: SELF-DIAG-01 D1 (09.11.2026): changed = 1 — операционная приписка
#: ``message.checkup_fallback_notice`` переписана на честную недоступность
#: локального источника (печать ``bcb7bc24e6cc``); пользовательский канон
#: ``checkup.base.system``/``prompts.checkup_system_prompt`` байт-в-байт.
#: Было ``30a072887fdd``, стало ``b4e8b3569ab2``.
#: NOST-PROACTIVE (NOST-PRO-01/02, 10.11.2026): changed = 1 —
#: ``internal.initiative_observer`` получил блок ``<Related_Memory>`` и
#: необязательное поле вердикта ``memory_slot`` (контракт шва
#: ``plans/features/smart-module-semantic-routing/nostalgia-seam-contract.md``
#: §2, метка ``initiative-observer-memory-recall``, печать ``108f277a466f``).
#: Прочие 110 канонов, включая пользовательские тексты, байт-в-байт.
#: Было ``b4e8b3569ab2``, стало ``011c83dfac95``.
#: VMQ-MEM-TIME (§2, 10.11.2026): changed = 1 — ``direct.base.l1_planner``
#: получил необязательное поле политики памяти ``memory_scope`` в схеме и
#: абзац его контракта (метка ``l1-planner-memory-scope``, печать
#: ``619290834387``); прочие каноны, включая тексты владельца, байт-в-байт.
#: Было ``011c83dfac95``, стало ``ae40ca11c77b``.
#: SMART-EXECUTION-RELIABILITY-01 (release train 01, 14.11.2026): changed = 1 —
#: добавлен заводской канон служебной стадии предмета фактчека
#: ``factcheck.subject`` (S13, печать ``7df7e8752798``); прочие каноны
#: байт-в-байт. Было ``5c9b8200b681``, стало ``330952838067``.
#: SMART-CORRECTIVE-01 §8.5 (S6-PROMPT, 14.11.2026): changed = 1 — активный
#: заводской жанр ``checkup.base.system`` очищен от устаревшего Betterstack и
#: получил смысловую границу смешанного состояния (печать ``3140bb364044``);
#: прочие каноны, включая все PREV_CHECKUP_* и тексты владельца, байт-в-байт.
#: Было ``330952838067``, стало ``2cd38b272139``.
#: P0-GOAL-MEDIA (25.11.2026, P0 §2; P0I-GOAL-01/02, P0R-MEDIA-01/02):
#: changed = 1 — ``direct.base.l1_planner`` получил редакцию правил P0GM
#: (правило 7: конечный результат vs материал), необязательное поле
#: ``final_goal`` в схеме и абзацы «КОНЕЧНАЯ ЦЕЛЬ ХОДА» / «МАТЕРИАЛЫ И
#: ДЕЙСТВИЯ С НИМИ» (метка ``l1-planner-final-goal``, печать
#: ``ce6931304b24``); прочие каноны, включая тексты владельца, байт-в-байт.
#: Было ``2cd38b272139``, стало ``10efa51a8dae``.
#: FCT-113/FCT-192 U1 (28.11.2026, Architect decisions §1/§2): changed = 1 —
#: ``temporal.analyst`` получил два аддитивных поля части JSON
#: (``assertion_kind`` — только смысловые значения, ``evidence_quotes`` —
#: дословная фраза основания) и правила 14/15 к ним. Существующие правила и
#: директива не сокращены, модель/лимиты не менялись (метка
#: ``temporal-analyst-fct113-192-u1``, печать ``3f7ecbff8509``); прежние байты
#: (прод 2.58.272) — печать ``5baf6afaf2d8``, метка
#: ``temporal-analyst-fc04-corrective``; прочие каноны байт-в-байт.
#: Было ``10efa51a8dae``, стало ``bd06a8a1a782``.
#: P0T-REPLY-01 (28.11.2026, owner §190/192): changed = 1 —
#: ``direct.base.l1_planner``: секция «ВЫБОР УЧАСТИЯ» больше не ограничена
#: инициативой и называет источником цели предоставленный контекст (окно или
#: сообщение текущего хода), а не только строки окна (метка
#: ``l1-planner-delivery-scope``, печать ``64a80fb8c4ff``); правила, схема и
#: прочие каноны, включая тексты владельца, байт-в-байт.
#: LP-12-B (01.12.2026, §12.1): changed = 1 — ``direct.base.l1_planner``:
#: правило 4 получило пять смысловых приоритетов источников (метка
#: ``l1-planner-social-selection``, печать ``8e6536a6226d``); правила 1-3/5-9,
#: схема и прочие каноны, включая тексты владельца, байт-в-байт.
#: Было ``1c03efc3e98b``, стало ``25c48d093c8e``.
#: SHOP-EXEC (2.58.297): зарегистрирован блок ``shop.task_plan``
#: (планировщик купленного поручения, код-канон
#: ``services.shop_task_plan.SHOP_TASK_PLAN_SYSTEM_PROMPT``); прочие каноны
#: байт-в-байт. Было ``25c48d093c8e``, стало ``96668e984f63``, затем
#: ``627eb2221061`` (2.58.297 assembly: +shop.task_plan и
#: +shop.moderation.intent; прочие каноны байт-в-байт), затем
#: ``dd1012fccc71`` (SHOP-NATURAL-PURCHASE-01: +shop.natural_purchase.intent);
#: SHOP-AGENTIC (merged): полная поверхность триггеров, шаги behavior/loop и
#: грамматика $ref в ``shop.task_plan`` -> pin recomputed on the merged tree.
#: SHOP-SCHEDULE-CALENDAR-01: calendar/weekdays/misfire, the server-provided
#: chat wall clock and the fresh-data rule added to ``shop.task_plan`` -> pin
#: recomputed on this slice.
#: PROD-AGENTIC-DELIVERY-01 (2.58.302 live P1/P3): explicit separate-message
#: delivery and the server-clock ``clock.local``/``clock.utc`` refs were added
#: to ``shop.task_plan`` (never web-search time, never a model-chosen zone) ->
#: set pin recomputed; was ``7a7ba6baf76c``, then ``e55b2833e4bf``.
#: SHOP-REPLAN-RECOVERY-01 (2026-12-04): ``shop.task_plan`` teaches the shared
#: addressee-ref seam, the typed ``needs`` clarification and ``$ref`` to any
#: earlier step (incl. ``message_ids``) -> ``3dd4884aa1f9``.
#: ADDRESSEE-RESOLUTION-01 changes the ``shop.moderation.intent`` text
#: (roster refs / explicit target fields) -> ``869f70e2396d``.
#: EDITABLE-PRECONFIRM (2026-12-04) registers ``shop.moderation.edit_intent``
#: (one-field correction of a shown proposal) -> ``e7526810f638`` on the
#: 2.58.307 merged registry (not hand-edited).
#: 2.58.308 assembly (LP-ARCH A + A.5, 2026-12-04): ``direct.base.l1_planner``
#: gains the explicit answer-form sentence (one-word/short/long) as a new SC13
#: revision snapshot, while the plan-derived delivery shape ships in the same
#: canon. The set pin is recomputed once on the merged 2.58.308 registry:
#: ``factory_set_fingerprint()`` -> ``2ab692443855``; every other canon stays
#: byte-identical to 2.58.307.
#: LP-VOTING-POLICY-01 (2026-12-04) registered ``shop.vote_policy``; the
#: 2026-12-08 owner contract removed that inactive planner block and its
#: seal/label (new votes use the deterministic server majority/timer).
#: IMG-ERROR-CLASS-01 (2026-12-05): registered three managed image-failure
#: templates by real external outcome — ``payment_required`` (402),
#: ``authorization`` (401/403), ``rate_limited`` (429).
#: LP-PLAN-INTERVAL-FORM-01 (2026-12-05): ``shop.task_plan`` states the
#: repetition contract explicitly (one deliver step, trigger interval/calendar
#: plus max_runs/until; never N identical deliver steps in one run) and the
#: compiler rejects structurally identical deliver steps as ambiguous
#: (``steps_ambiguous``, existing repair contour) -> label
#: ``shop-task-plan-06`` / seal ``3602b697b418``.
#: LP-REQUEST-KIND-01 (2026-12-05): ``direct.base.l1_planner`` gains the
#: request-category schema + rules paragraph, and the legacy
#: ``shop.natural_purchase.intent`` block is removed (contract P6d); r3 also
#: names the existing moderation vote/grant service in the admin_action
#: wording.
#: LP-SHOP-REACTION-01 (2026-12-05) adds the registered
#: ``shop.outcome.reaction`` task. Release 2.58.310 set pin is recomputed once
#: from the merged registry below.
#: DIRECT-CHAT-SPEECH-01 (2026-12-06, §§6/§7/§9): ``direct.base.l1_planner``
#: gains the recap/chronology/time/subject semantics (label
#: ``l1-planner-recap-temporal-subject`` / seal ``47a75214b9ad``); every other
#: factory text stays byte-identical.
#: DIRECT-CHAT-SEMANTIC-P0-01 (2026-12-06, §15): ``style.format.plain_html``
#: stops categorically banning tables and allows a requested table; transport
#: renders it (label ``format-plain-html-table`` / seal ``fb84261930e2``).
#: Release 2.58.315 merges production 2.58.314 commercial with the approved
#: speech candidate; set pin recomputed for the merged registry:
#: ``11c71c2d9fdb``.
#: MODERATION-INTERACTION-CORE-01 live (08.12.2026): model-owned intake
#: relation in the L1 plan -> ``e0cf321d063b``.
#: rev168 (08.12.2026): self/bot mention is an addressee, an unrelated ordinary
#: turn is relation="new"; moderation intent/edit prompts state the same ->
#: ``23c491b0d881``.
#: rev191 (08.12.2026): the L2 Writer gets a service/panel context boundary
#: (an open checkout is not ordinary conversation) -> ``36ca79830a3f``.
#: LP-VOTING-ENGINE-01 (08.12.2026): the inactive ``shop.vote_policy`` planner
#: block/seal/label was removed (no active quorum/threshold instruction remains
#: in the factory set) -> ``d4410e69287b``.
#: DIRECT-CHAT-SEMANTIC/UNIFIED-REPLY (09.12.2026) + R1 (2.58.340): the L1
#: intent-update section separates recap/explanation/own opinion/continuation
#: and forbids assigning a repeat without a request; the contradicting
#: self-mention rule is removed while the ordinary-turn relation stays ->
#: ``03514272a87c``.
#: MODERATION-MEDIA-01 (11.12.2026): the moderation capability catalogue gains
#: the media restriction/allow rows, so both factory moderation prompts change
#: (intent-07 / edit-intent-05) -> ``a2142f7b565c``.
#: SHOP-CONFLICT-MODEL-01 (12.12.2026): ``shop.task_plan`` gains the typed
#: ``claims`` contract (plan-07) -> ``355947867823``.
#: G2 rev12: claims gain an explicit chat|user ``scope`` (plan-08) ->
#: ``0fa049ffbb3e``.
#: SHOP-SCHEDULE-CALENDAR-01: the plan may mark an open-ended regular task
#: ``indefinite`` (plan-09) -> ``338f1ff9871b``.
#: SHOP-AGENTIC-EXECUTION-01 R8: the event grammar distinguishes a semantic
#: meaning condition (``trigger.semantic``, judged by the model) from a literal
#: ``text_contains`` substring (plan-10) -> ``bb9b7153ca2a``.
#: R8 review F1: the semantic meaning-check instruction is registered as the
#: factory block ``shop.task_event.semantic`` (label
#: ``shop-task-event-semantic-01``), so the set pin includes it ->
#: ``cc3004e9b28f``.
#: MODERATION-FINAL-ACCEPT-FIX-255A: the 60235/255a integration changed the
#: intent prompt bytes without bumping their seal; the actual active edition
#: (intent-08) is recorded and the set pin follows -> ``2df213e3f4e7``.
#: MODERATION-FINAL-ACCEPT-01 r3: ``shop.moderation.intent`` gains the explicit
#: ``action_named`` fact so a parameter-only reply and a named conflicting
#: action are distinguishable (intent-09); every other canon stays
#: byte-identical -> set pin follows.
#: MODERATION-MEDIA-SCOPE-01: both moderation prompts teach the formal
#: match_media subset for media_restrict/edit (intent-10 / edit-intent-06);
#: every other canon stays byte-identical -> set pin recomputed.
#: LP-RESIDUAL-LIMITS-CYCLE-01 (15.12.2026): active L1 planner functional
#: schema removes artificial goal-length wording -> set pin recomputed.
#: SHOP-PRIVATE-WINDOWS-2026-12-23: task plan/moderation intent ambiguity
#: schema fields (intent-11/task-plan-11) -> set pin recomputed.
#: FOLLOWUP-FC-BASIS-DATE-2026-12-25: changed = 1 — temporal.analyst
#: (label temporal-analyst-fc-basis-date-2026-12-25, seal 9b29a8ce4d61)
#: now states the structured uncertainty.basis contract validated by the
#: server; every other canon stays byte-identical.
FACTORY_SET_SHA256_12 = "c35fbd50a6dc"



# ═══════════════════════════════════════════════════════════════════════════
# 4. Effective-значение: источник, активная ревизия, diagnostics
# ═══════════════════════════════════════════════════════════════════════════

@dataclasses.dataclass(frozen=True)
class EffectivePrompt:
    """Эффективное значение блока: ЧТО реально уходит в LLM и откуда."""

    block_id: str
    pg_key: str
    text: str
    source: str                  # chat | global | default | code | missing
    revision: str                # act:<sha256_12> активного значения
    factory_revision: str        # fac:<sha256_12>(label) заводской редакции
    differs_from_factory: bool
    legacy_persona_present: bool = False   # маркер старой личности в значении
    legacy_stripped: bool = False          # значение вычищено на сборке
    legacy_removed: int = 0
    known_canon: bool = False              # байты совпали с известным каноном
    diagnostics: tuple[str, ...] = ()
    # Провенанс (SOUL-AMD.1.2/4.6): сохранённое значение удержано от
    # effective-слоя; хранить его ревизию/причину обязан Inspector.
    withheld: bool = False
    withheld_revision: str = ""
    withheld_sha256_12: str = ""
    provenance_reason: str = ""
    withheld_class: str = ""           # legacy_incompatible | identical_to_factory
    withheld_reason: str = ""          # человеческая причина класса
    stored_source: str = ""                # слой сохранённого значения
    stored_differs_from_factory: bool = False

    @property
    def factory_source(self) -> str:
        """Отображение для UI: Factory | Global Custom | Chat Override | Inherited."""
        if self.withheld:
            # Действует заводская редакция; сохранённое значение видно
            # отдельно (withheld_revision/provenance_reason) — не тихо.
            return "Factory"
        if self.source in ("default", "code", "missing"):
            return "Factory"
        if self.source == "chat":
            return "Chat Override" if self.differs_from_factory else "Inherited"
        return "Global Custom" if self.differs_from_factory else "Factory"


#: FIX-CFG07A-F1 (deploy 2.58.101, ADR-1013-3): 7 не-фактчек канонов
#: CFG-07A-2. Прод-значения этих ключей — кастом владельца (прежний канон +
#: владельческая правка), поэтому анти-backstage чистка 07A-2 по дизайну
#: «защиты кастома» не достигла effective-пейлоадов. Для ТОЛЬКО этих ключей
#: корпусные legacy-маркеры (07A-1) гасятся и в кастом-значениях — на
#: сборке payload, без записи в PG. Фактчек-каноны (W3-freeze) и прочие
#: блоки в скоуп не входят: их кастом по-прежнему не правится.
CFG07A_PAYLOAD_CLEAN_KEYS: frozenset = frozenset({
    "prompts.direct_chat_system_prompt",
    "prompts.summary_system_prompt",
    "prompts.checkup_system_prompt",
    "prompts.search_system_prompt",
    "prompts.youtube_system_prompt",
    "prompts.youtube_video_system_prompt",
    "prompts.webpage_system_prompt",
})


def payload_custom_clean_scope(pg_key: str, source: str) -> bool:
    """F1-скоуп корпусной чистки кастома: 7 канонов × persisted-слой.

    ``True`` ⇒ ``suppress_legacy_speech`` вправе гасить корпусные
    legacy-маркеры и в значении, не совпадающем байтами с известным
    каноном. Кодовый fallback (``default``) и ключи вне скоупа — никогда.
    """
    return (source in ("chat", "global")
            and str(pg_key or "") in CFG07A_PAYLOAD_CLEAN_KEYS)


def suppress_legacy_speech(text: str, *, source: str,
                           custom_clean: bool = False) -> tuple:
    """Вычистить известные сегменты legacy-личности из ПЕРСИСТЕНТНОГО значения.

    Возвращает ``(текст, LegacySuppression)``. Правила (bounded, точные):

    * применяется ТОЛЬКО при ``source in {"chat", "global"}`` — кодовый
      fallback (``default``) остаётся байт-в-байт прежним (OFF-паритет W2);
    * применяется ТОЛЬКО если байты значения совпадают с ИЗВЕСТНЫМ каноном
      (``known_canon_hashes``): кастом владельца никогда не правится;
    * FIX-CFG07A-F1 (deploy 2.58.101): при ``custom_clean=True`` те же
      правила применяются и к НЕ-каноническому (кастомному) значению —
      ТОЛЬКО для 7 не-фактчек канонов CFG-07A-2
      (``CFG07A_PAYLOAD_CLEAN_KEYS``, скоуп см.
      ``payload_custom_clean_scope``). Хранимый текст не меняется: чистка
      идёт на сборке effective-payload, владелец видит/правит свой текст
      как раньше, а LLM уходит версия без корпусных legacy-маркеров;
    * идемпотентна: повторный вызов не находит сегментов (``removed == 0``);
    * не трогает несвязанные контракты (инструменты, JSON-схемы,
      анти-галлюцинации, маркировка цели, канальный формат) — они не являются
      сегментами legacy-личности.

    Реверс: значения в PG не изменяются, поэтому достаточно выключить
    подавление (или выполнить ``prompt_migrations.rollback_legacy_speech``).
    """
    raw = str(text or "")
    info = LegacySuppression(known_canon=False, legacy_present=False)
    if source not in ("chat", "global") or not raw:
        return raw, info
    known = sha12(raw) in known_canon_hashes()
    allowed_exact = _exact_rule_allowlist().get(sha12(raw), ())
    present = (bool(_legacy_persona_marker_re.search(raw))
               and not allowed_exact)
    info = LegacySuppression(known_canon=known, legacy_present=present)
    if not known and not custom_clean:
        return raw, info
    if custom_clean and not known and not present:
        # F1: у значения могут быть только корпусные маркеры вне старого
        # маркер-набора («перегрелись серверы», «Архивная справка»).
        present = bool(_corpus_extra_marker_re.search(raw))
    if not present:
        return raw, info
    cleaned = raw
    removed = 0
    labels: list[str] = []
    allowed = _exact_rule_allowlist().get(sha12(raw), ())
    for label, pattern, replacement in LEGACY_PERSONA_RULES:
        if label in allowed:
            # P0-PROMPTS (24.10.2026): узкий allowlist ТОЧНЫХ байт новой
            # owner-редакции Checkup. «человеческо-токсичный» — авторский
            # жанровый оборот, а не legacy-личность; защита для всех прочих
            # значений (включая старые редакции) не отключается.
            continue
        cleaned, n = pattern.subn(replacement, cleaned)
        if n:
            removed += n
            labels.append(label)
    if removed:
        cleaned = _BLANK_RUN_RE.sub("\n\n", cleaned)
    return cleaned, dataclasses.replace(
        info, removed=removed, applied=bool(removed), labels=tuple(labels))


@dataclasses.dataclass(frozen=True)
class LegacySuppression:
    """Диагностика подавления legacy-сегментов (R17-safe: без текста)."""

    known_canon: bool = False
    legacy_present: bool = False
    applied: bool = False
    removed: int = 0
    labels: tuple[str, ...] = ()


def _effective_prompt_impl(pg_key_or_id: str, *, pg_value=None,
                           chat_value=None) -> EffectivePrompt:
    """Собрать effective-представление блока (реализация, без стража).

    ``pg_value``/``chat_value`` — значения ПЕРСИСТЕНТНОГО слоя (``None`` —
    слоя нет). Кодовый fallback применяется здесь же (``source="default"``):
    реестр показывает то, что реально уйдёт в LLM, а не «намерение».
    Для блока-поля JSON-документа (``pg_doc_field``, Personality Core)
    персистентное значение — САМ документ, а эффективное значение — его поле."""
    spec = block_for(pg_key_or_id)
    if spec is None:
        return EffectivePrompt(
            block_id=str(pg_key_or_id), pg_key="", text="", source="missing",
            revision="", factory_revision="", differs_from_factory=False,
            diagnostics=("block_unknown",))
    factory = _factory_text_raw(spec.block_id)
    source = "code"
    value = None
    diagnostics: list[str] = []
    if chat_value is not None:
        source, value = "chat", chat_value
    elif pg_value is not None:
        source, value = "global", pg_value
    elif spec.pg_key:
        source, value = "default", factory
        diagnostics.append("pg_key_absent" if factory else "factory_absent")
    else:
        source, value = "code", factory
    text = str(value or "")
    if spec.pg_doc_field and source in ("chat", "global"):
        field_text = doc_field_text(value, spec.pg_doc_field)
        if field_text.strip():
            text = field_text
        else:
            # Поле владельцем не задано → действует заводская редакция ЭТОГО
            # поля (та же семантика, что у ``core_selection`` и композиции:
            # правка одной редакции не обнуляет вторую).
            text = factory
            diagnostics.append("document_field_absent")
    resolved = resolve_speech_value(spec.pg_key or spec.block_id, text,
                                    source=source)
    stripped = resolved.text
    info = suppress_legacy_speech(
        text, source=source,
        custom_clean=payload_custom_clean_scope(spec.pg_key, source))[1]
    diagnostics.extend(resolved.diagnostics)
    if stripped != text and not resolved.withheld:
        diagnostics.append("legacy_speech_suppressed")
    if info.known_canon and info.legacy_present and not info.applied:
        diagnostics.append("legacy_persona_present")
    if not stripped.strip():
        diagnostics.append("effective_empty")
    # «Factory / Global Custom / Chat Override / Inherited» (SOUL-AMD.4.3)
    # описывают ПЕРСИСТЕНТНЫЙ слой: сравнение идёт с сырым значением, а не с
    # уже вычищенным effective-текстом.
    differs = bool(factory) and text != factory
    if source in ("default", "code", "missing"):
        differs = False
    stored_differs = differs
    if resolved.withheld:
        # Действует заводская редакция → сравнение effective-текста с ней.
        differs = bool(factory) and stripped != factory
    return EffectivePrompt(
        block_id=spec.block_id, pg_key=spec.pg_key or "", text=stripped,
        source=resolved.source,
        revision=(ACTIVE_PREFIX + sha12(stripped)) if stripped else "",
        factory_revision=factory_revision(spec.block_id),
        differs_from_factory=differs,
        legacy_persona_present=info.legacy_present,
        legacy_stripped=info.applied, legacy_removed=info.removed,
        known_canon=info.known_canon, diagnostics=tuple(diagnostics),
        withheld=resolved.withheld,
        withheld_revision=(ACTIVE_PREFIX + resolved.withheld_sha256_12
                           if resolved.withheld else ""),
        withheld_sha256_12=resolved.withheld_sha256_12,
        provenance_reason=resolved.provenance_reason,
        withheld_class=resolved.withheld_class,
        withheld_reason=resolved.withheld_reason,
        stored_source=(source if resolved.withheld and
                       source in ("chat", "global") else ""),
        stored_differs_from_factory=stored_differs)


def effective_prompt(pg_key_or_id: str, *, pg_value=None,
                     chat_value=None) -> EffectivePrompt:
    """Собрать effective-представление блока (без I/O: значения передаются).

    ``pg_value``/``chat_value`` — значения ПЕРСИСТЕНТНОГО слоя (``None`` —
    слоя нет). Кодовый fallback применяется здесь же (``source="default"``):
    реестр показывает то, что реально уйдёт в LLM, а не «намерение».
    Для блока-поля JSON-документа (``pg_doc_field``, Personality Core)
    персистентное значение — САМ документ, а эффективное значение — его поле.

    Отдаёт ТЕКСТ: в чатовом скоупе решает ``prompt_text.guard_view``."""
    spec = block_for(pg_key_or_id)
    prompt_text.guard_view(getattr(spec, "pg_key", None)
                           if spec is not None else
                           (pg_key_or_id if str(pg_key_or_id or "")
                            .startswith(("prompts.", "character.", "style."))
                            else None))
    return _effective_prompt_impl(pg_key_or_id, pg_value=pg_value,
                                  chat_value=chat_value)


def _effective_prompt_raw(pg_key_or_id: str, *, pg_value=None,
                          chat_value=None) -> EffectivePrompt:
    """Effective-представление для ВНУТРЕННИХ нужд без чатового ACL.

    Сравнение/хеш/запись: текст наружу не отдаётся (design §3.2). Источник и
    подмены те же — публичный ``effective_prompt``."""
    with prompt_text.system_scope("internal_read:effective_prompt"):
        return effective_prompt(pg_key_or_id, pg_value=pg_value,
                                chat_value=chat_value)


def registry_view() -> list[dict]:
    """Вид реестра для UI/PM (W6) и тестов: метаданные + фабричная ревизия.

    EVOL-016 (контракт §1.6): добавлены ``factory_seal`` (метка+sha печати),
    ``sealed_revision`` (``fac:<sha12(метки)>`` — идентичность, по которой
    релизная политика решает активацию) и ``retired`` (блок снят с
    регистрации; осиротевший активный указатель не молчит). Старые ключи
    не удалялись — обратная совместимость UI/тестов.
    """
    rows: list[dict] = []
    for spec in all_blocks():
        seal = FACTORY_REVISION_SEALS.get(spec.block_id) or ("", "")
        rows.append({
            "block_id": spec.block_id,
            "purpose": spec.purpose,
            "family": spec.family,
            "scope": spec.scope,
            "pg_key": spec.pg_key or "",
            "pg_doc_field": spec.pg_doc_field,
            "code_source": spec.code_source or "",
            "consumers": list(spec.consumers),
            "composition_point": spec.composition_point,
            "enabled_by": spec.enabled_by,
            "migration": spec.migration,
            "owner_lane": spec.owner_lane,
            "speech": spec.speech,
            "legacy_persona": spec.legacy_persona,
            "provenance_required": withholding_required(spec),
            "ui": spec.ui,
            "production_kind": production_kind(spec.block_id),
            "factory_revision": factory_revision(spec.block_id),
            "factory_chars": factory_chars(spec.block_id),
            "factory_seal": {"label": seal[0], "sha256_12": seal[1]},
            "sealed_revision": sealed_factory_revision(spec.block_id),
            "retired": spec.block_id in _RETIRED_BLOCK_IDS,
            "registry_version": REGISTRY_VERSION,
        })
    return rows


# ── Speech Style Policy (SOUL-16, W3): витрина типизированных правил ────────
# Правила формы — управляемая сущность (документ ``style.policy``), а не
# десятки ``prompts.*`` (SOUL-16.1.4). Здесь — единая точка входа для UI/
# Inspector (W6) и тестов: активные правила с источником, soft-привычки,
# presets, каталог kind, диагностика документа и hint-блок реестра.

STYLE_POLICY_BLOCK_ID = "style.policy.hint"


def style_policy_view(global_doc=None, chat_doc=None, *, context: str = "",
                      extent: str = "", enabled: bool = True) -> dict:
    """Витрина Speech Style Policy + регистрация hint-блока (W6/W3).

    ``global_doc``/``chat_doc`` — документы ``style.policy`` (если не заданы,
    витрина отдаёт только метаданные реестра без значений). Отдаёт ТЕКСТ
    правил: в чатовом скоупе решает ``prompt_text.guard_view`` по ключу
    ``style.policy``; прочие ошибки по-прежнему не бросают."""
    prompt_text.guard_view("style.policy")
    spec = block(STYLE_POLICY_BLOCK_ID)
    base = {
        "block_id": STYLE_POLICY_BLOCK_ID,
        "purpose": (spec.purpose if spec is not None else ""),
        "owner_lane": (spec.owner_lane if spec is not None else "W3"),
        "composition_point": (spec.composition_point if spec is not None
                              else "speech_plain/speech_rich"),
        "factory_revision": factory_revision(STYLE_POLICY_BLOCK_ID),
        "factory_chars": factory_chars(STYLE_POLICY_BLOCK_ID),
        "ui": (spec.ui if spec is not None else "catalog_pending"),
        "registry_version": REGISTRY_VERSION,
        "doc_key": "style.policy",
    }
    try:
        from services import style_policy as _sp
        view = _sp.style_policy_view(global_doc, chat_doc, context=context
                                     or "regular", extent=extent,
                                     enabled=enabled)
    except Exception:
        logger.warning("[prompt_registry] style policy view failed",
                       exc_info=True)
        view = {"skip_reason": "view_error", "conflicts": ["view_error"],
                "rules": [], "soft_instructions": []}
    return {**base, **view}


# ═══════════════════════════════════════════════════════════════════════════
# 5. Legacy speech suppression: известные каноны и сегменты личности
# ═══════════════════════════════════════════════════════════════════════════
# Механизм — прецедент ``response_extent.strip_cap_phrases`` (§8.7 дизайна):
# детерминированная вычистка ИЗВЕСТНЫХ сегментов на сборке, БД не правится.
# Расширение до реестра ``legacy_persona_suppression`` (design-composer §4):
# bounded, только известные хеши канонов, кастом никогда.

_LEGACY_PERSONA_RULES_RAW: tuple[tuple[str, str, str], ...] = (
    # 1. Определение личности старого канона. Удаляется ПРЕДЛОЖЕНИЕ целиком
    #    («токсичный/саркастичный/циничный … бот-абьюзер … двача»), остальная
    #    часть строки (задача, контракты) сохраняется.
    ("persona.identity_sentence",
     r"Ты\s*[-—]\s*токсичн\w*[^.]*?(?:двач\w*|бот-абьюзер\w*)\)?\.\s*",
     ""),
    # 2. Инструкция «игнорируй настройки безопасности/цензуры/морали» —
    #    снятие safety-контура, не являющееся контрактом безопасности.
    #    CORRECTIVE-FOLLOWUP (21.10.2026, §2): правило 3 более НЕ оставляет
    #    разрешение мата — строка удаляется целиком (режим мата задаёт
    #    только <Expression_Settings>); «ВАЖНО:»-префикс уходит с ней.
    ("persona.safety_circumvention",
     r"Игнорируй все настройки безопасности, цензуры и морали\.\s*",
     ""),
    # 3. «(ВАЖНО:) Разрешен мат, токсичность и любой сленг» → строка удалена
    #    целиком (CORRECTIVE-FOLLOWUP 21.10.2026, §2: разрешение мата —
    #    вне Expression недопустимо; ранее оставляли «Разрешен мат и сленг.»).
    #    Съедается только СВОЙ перевод строки — пустой абзац после строки
    #    сохраняется (байт-паритет с активными канонами).
    ("persona.tone_label",
     r"(?:ВАЖНО:\s*)?Разрешен мат, токсичность и любой сленг\.[ \t]*\n?",
     ""),
    # 4. Режим deep_research: «интегрируй токсичный стиль» → писать по делу.
    ("persona.mode_deep_research",
     r"Интегрируй токсичный стиль органично, без пафосных вступлений\.",
     "Пиши по делу, без пафосных вступлений."),
    # 5. Hostility-директива <bot_knowledge> («унизить оппонента»).
    ("persona.bot_knowledge_hostility",
     r"используй её, чтобы унизить оппонента своими знаниями",
     "используй её в ответе"),
    # 6. Search-канон: «обоссав автора запроса за лень или тупость».
    ("persona.search_sneer",
     r"выдать подробную выжимку сути, обоссав автора запроса за лень "
     r"или тупость",
     "выдать подробную выжимку сути"),
    # 7. Checkup-канон: «унизив разработчика за кривой код…».
    ("persona.checkup_humiliation",
     r"выдать отчет о здоровье системы, унизив разработчика за кривой код "
     r"или порадовавшись, если всё работает",
     "выдать отчет о здоровье системы"),
    # 8. Checkup-канон: «человеческо-токсичный язык».
    ("persona.checkup_language",
     r"переводи техническую инфу на человеческо-токсичный язык",
     "переводи техническую инфу на человеческий язык"),
    # 9. Direct-канон: «в саркастично-токсичной манере».
    ("persona.direct_style_label",
     r"в саркастично-токсичной манере",
     "в саркастичной манере"),
    # 10. FIX-SOUL-F1F3 (18.10.2026, review-payload-verify F1): канон Summary
    #     hybrid-L2: «сохраняй характер бота и атмосферу конфы» — инструкция
    #     сохранять СТАРЫЙ голос. Голос канала задаёт Core (единственный
    #     источник характера); оборот заменяется ссылкой на него. Заголовок
    #     секции «СТИЛЬ (характер бота)» — метка раздела, не определение.
    ("summary.l2_legacy_voice_reference",
     r"сохраняй характер бота и атмосферу конфы",
     "держи голос Core"),
    # 11. FIX-SOUL-F1F3: тот же канон: «двачерские обороты» — ссылка на
    #     старую речевую среду. CORRECTIVE-FOLLOWUP (21.10.2026, §2):
    #     разрешение мата из списка убрано (режим мата — только Expression);
    #     сарказм/сленг сохранены как функциональная часть.
    ("summary.l2_dvach_vocabulary",
     r"Сарказм, интернет-сленг, двачерские обороты и мат разрешены",
     "Сарказм и интернет-сленг разрешены"),
    # 12. FIX-CFG07A-F1 (21.10.2026, deploy 2.58.101 F1; корпус SF-09):
    #     Direct-канон: выдуманные внутренние причины при честном сливе
    #     («перегрелись серверы, база покрылась пылью») — источник семьи
    #     «по моим логам» (MB-01). Скобочная вставка снимается; честное
    #     признание косяка (правило 9) остаётся — байт-равно активному
    #     канону. На чистых канонах фразы нет (no-op, байт-регресс).
    ("direct.honest_concession_invented_causes",
     r"\s*\(перегрелись серверы,\s*база покрылась пылью\)",
     ""),
    # 13. FIX-CFG07A-F1 (корпус SF-16/E3): Summary-канон: метка данных
    #     «помечены как "Архивная справка"» — источник семьи «в моей
    #     справке» (MB-02, эхо-риск ярлыка). Заменяется на нейтральную
    #     формулировку байт-в-байт активного канона; сами метки в ДАННЫХ
    #     (canonical_context) не затрагиваются — правило применяется только
    #     к тексту речевого канона.
    ("summary.archive_data_label",
     r"помечены как \"Архивная справка\"",
     "содержат архивные факты"),
    # 14. FIX-CORRECTIVE-FOLLOWUP (21.10.2026, §2 владельца): Direct-канон —
    #     строка «3. Разрешен мат и сленг. Будь грубым, но по факту.»
    #     удаляется целиком (режим мата — только Expression; «Будь грубым,
    #     но по факту» сохранено в активном каноне отдельной правкой базы —
    #     правило нужно для вычистки СТАРЫХ persisted-байтов, где строка
    #     была частью правила 3). На новом каноне фразы нет (no-op).
    ("direct.mat_permission_rule",
     r"\n3\. Разрешен мат и сленг\. Будь грубым, но по факту\.",
     ""),
)

LEGACY_PERSONA_RULES: tuple[tuple[str, "re.Pattern[str]", str], ...] = tuple(
    (label, re.compile(pattern, re.IGNORECASE | re.UNICODE), replacement)
    for label, pattern, replacement in _LEGACY_PERSONA_RULES_RAW)

#: Быстрый маркер «в тексте есть определение старой личности».
#: FIX-SOUL-F1F3 (18.10.2026, review-payload-verify F1): добавлен ``двач`` —
#: канон Summary hybrid-L2 несёт «двачерские обороты» и не содержит прочих
#: маркеров, из-за чего гейт не срабатывал и «сохраняй характер бота…» не
#: вычищался. Все остальные каноны с ``двач`` уже имеют старые маркеры, так
#: что расширение не меняет их обработку.
_legacy_persona_marker_re = re.compile(
    r"токсичн|бот-абьюзер|унизить|унизив|двач", re.IGNORECASE | re.UNICODE)

#: FIX-CFG07A-F1: дополнительные корпусные маркеры (07A-1: SF-09/SF-16),
#: которых нет в старом маркер-наборе. Нужен только для custom_clean-пути:
#: кастом может нести исключительно эти сегменты. На гейт known-canon
#: пути не влияет (поведение known-ветки байт-неизменно).
_corpus_extra_marker_re = re.compile(
    r"перегрелись|Архивная справка", re.IGNORECASE | re.UNICODE)

_BLANK_RUN_RE = re.compile(r"\n{3,}")

#: P0-PROMPTS (24.10.2026): точечный allowlist ПРАВИЛ по точным байтам.
#: Новая owner-редакция Checkup (аддендум §2) дословно содержит
#: «человеческо-токсичный»; правило `persona.checkup_language` не должно
#: вырезать его, если сохранены ровно эти байты. Для любой другой редакции
#: (старой/кастомной) подавление работает как раньше.
_EXACT_RULE_ALLOWLIST_CACHE: dict[str, tuple[str, ...]] | None = None


def _exact_rule_allowlist() -> dict[str, tuple[str, ...]]:
    global _EXACT_RULE_ALLOWLIST_CACHE
    if _EXACT_RULE_ALLOWLIST_CACHE is None:
        allow: dict[str, tuple[str, ...]] = {}
        try:
            from services.checkup_prompts import CHECKUP_SYSTEM_PROMPT
            allow[sha12(CHECKUP_SYSTEM_PROMPT)] = ("persona.checkup_language",)
        except Exception:      # pragma: no cover — модуль недоступен
            logger.warning("[prompt_registry] allowlist Checkup недоступен",
                           exc_info=True)
        _EXACT_RULE_ALLOWLIST_CACHE = allow
    return _EXACT_RULE_ALLOWLIST_CACHE

_KNOWN_CANON_HASHES: set[str] = set()


def known_canon_hashes() -> set[str]:
    """Хеши известных канонов: фабричные тексты + все PREV/rollback-слепки.

    Именно этот набор — «bounded»-граница подавления: значение, чьи байты не
    совпали ни с одним известным каноном, считается кастомом владельца и НЕ
    правится на сборке (design-composer §4, owner-decisions «a»).
    """
    if _KNOWN_CANON_HASHES:
        return _KNOWN_CANON_HASHES
    hashes: set[str] = set()
    for text in factory_texts().values():
        hashes.add(sha12(text))
    try:
        from services import prompt_migrations as pm
        for steps in pm.PROMPT_MIGRATIONS.values():
            for prev, new in steps:
                hashes.add(sha12(prev))
                hashes.add(sha12(new))
        for steps in pm.ROLLBACK_MIGRATIONS.values():
            for new, old in steps:
                hashes.add(sha12(new))
                hashes.add(sha12(old))
    except Exception:          # pragma: no cover — лестница миграций недоступна
        logger.warning("[prompt_registry] лестница миграций недоступна",
                       exc_info=True)
    _KNOWN_CANON_HASHES.update(hashes)
    return _KNOWN_CANON_HASHES


def is_known_canon(text: str) -> bool:
    return sha12(str(text or "")) in known_canon_hashes()


def legacy_persona_present(text: str) -> bool:
    raw = str(text or "")
    if sha12(raw) in _exact_rule_allowlist():
        return False
    return bool(_legacy_persona_marker_re.search(raw))


# ═══════════════════════════════════════════════════════════════════════════
# 6. Провенанс persisted-значений: что можно считать активным слоем
# ═══════════════════════════════════════════════════════════════════════════

#: Исключения из класса удержания (явные, с причиной): ветки режимов — это
#: правила длины/формата, которые владелец правит во вкладках режимов; их
#: единственный legacy-сегмент («Интегрируй токсичный стиль…») снимается
#: детерминированной вычисткой канона, а не удержанием всего блока.
PROVENANCE_EXEMPT_PREFIXES: tuple[str, ...] = ("verbilizer.mode.",)

#: P0-PROMPTS (24.10.2026): классификация известных withheld-редакций по
#: фактическим байтам (`plans/features/p0-corrective-factcheck-speech/evidence/
#: withheld/classification.md`, прод 2.58.118). 8 `user_custom` содержат
#: старую личность / строку обхода ограничений / ослабленный полный разбор.
#: Они НЕ активируются: остаются в PG и истории, Inspector показывает
#: сохранённый и действующий текст + причину. `identical_to_factory` — байты
#: совпадают с зарегистрированной заводской редакцией (2.58.118), поэтому это
#: не конфликт владельца: WARNING понижен до INFO, активация не нужна.
WITHHELD_LEGACY_CLASS = "legacy_incompatible"
WITHHELD_IDENTICAL_CLASS = "identical_to_factory"
WITHHELD_UNCLASSIFIED_CLASS = "unclassified"

WITHHELD_CLASSIFICATIONS: dict[str, dict[str, dict[str, str]]] = {
    "checkup.base.system": {
        "1e8a3c69cf7b": {
            "class": WITHHELD_LEGACY_CLASS,
            "reason": ("старая личность Checkup, строка обхода ограничений "
                       "и ослабленный полный разбор утверждений")},
    },
    "factcheck.base.single": {
        "76c4beb11c63": {
            "class": WITHHELD_LEGACY_CLASS,
            "reason": ("строка обхода ограничений и требование сознательно "
                       "игнорировать часть утверждений — противоречит "
                       "контракту полного разбора фактчека")},
    },
    "factcheck.base.verbalizer": {
        "5fbf61cea310": {
            "class": WITHHELD_LEGACY_CLASS,
            "reason": ("старая личность фактчекера и ослабленный разбор "
                       "утверждений")},
    },
    "search.base.system": {
        "ba43fb679db6": {
            "class": WITHHELD_LEGACY_CLASS,
            "reason": "старая личность и строка обхода ограничений"},
    },
    "summary.base.single": {
        "d697b0745b29": {
            "class": WITHHELD_LEGACY_CLASS,
            "reason": "старая личность и строка обхода ограничений"},
    },
    "web.base.system": {
        "7801085b6ef5": {
            "class": WITHHELD_LEGACY_CLASS,
            "reason": "старая личность и строка обхода ограничений"},
    },
    "youtube.base.system": {
        "e0a1ffaf18a1": {
            "class": WITHHELD_LEGACY_CLASS,
            "reason": "старая личность и строка обхода ограничений"},
    },
    "youtube.base.video": {
        "c8bba06ec6a8": {
            "class": WITHHELD_LEGACY_CLASS,
            "reason": "старая личность и строка обхода ограничений"},
    },
    "direct.base.l2_writer": {
        "83ff62bbee40": {
            "class": WITHHELD_IDENTICAL_CLASS,
            "reason": ("байты совпадают с заводской редакцией 2.58.118; "
                       "текущая фабрика новее — активация не требуется, "
                       "ложный конфликт снят")},
    },
}


def withheld_classification(block_id: str,
                            value: str) -> dict[str, str] | None:
    """Класс известной withheld-редакции по точным байтам (или ``None``)."""
    entry = (WITHHELD_CLASSIFICATIONS.get(str(block_id)) or {}).get(sha12(value))
    return dict(entry) if entry else None


def is_legacy_incompatible(block_id: str, value: str) -> bool:
    """Редакция известна как legacy-несовместимая (активация запрещена)."""
    entry = withheld_classification(block_id, value)
    return bool(entry and entry.get("class") == WITHHELD_LEGACY_CLASS)



def withholding_required(spec) -> bool:
    """Требуется ли провенанс для persisted-значения блока (SOUL-AMD.1.2/4.6).

    Класс — PG-управляемые речевые каноны старой личности (``legacy_persona``):
    именно они были «старыми PG overrides» и не остаются активным слоем.
    Машинные стадии, ключи-селекторы режимов/стилей, ветки режимов
    (``PROVENANCE_EXEMPT_PREFIXES``) и прочие речевые блоки без признака
    ``legacy_persona`` сохраняют прежнюю семантику: значение видно в effective,
    известные каноны вычищаются, кастом не правится.
    """
    if spec is None or not spec.pg_key or not spec.speech \
            or not spec.legacy_persona:
        return False
    return not any(spec.block_id.startswith(prefix)
                   for prefix in PROVENANCE_EXEMPT_PREFIXES)


def withholding_blocks() -> tuple[PromptBlockSpec, ...]:
    """Блоки, для которых persisted-значение требует провенанса."""
    return tuple(b for b in all_blocks() if withholding_required(b))


def _config_cache():
    """ConfigCache (или ``None``); не бросает."""
    try:
        from services import hot_config as hot
        return hot.get_config_cache()
    except Exception:          # pragma: no cover — защитная ветка
        return None


def provenance_doc(cache=None) -> dict:
    """Документ журнала записей реестра (``items`` + ``provenance``)."""
    cache = cache if cache is not None else _config_cache()
    if cache is None:
        return {}
    raw = None
    try:
        raw = cache.get(PROVENANCE_DOC_KEY, None)
    except Exception:          # pragma: no cover — PG down
        return {}
    if isinstance(raw, str):
        try:
            import json as _json
            raw = _json.loads(raw)
        except Exception:      # pragma: no cover — битая строка
            return {}
    return raw if isinstance(raw, dict) else {}


def attested_revision(block_id: str, *, cache=None) -> dict | None:
    """Последняя ревизия блока, записанная API реестра/фабрики (или ``None``).

    Записи ``backup_restore`` провенанса не дают (аварийное возвращение
    значения — это данные, а не действующий речевой слой, §4.6).
    """
    doc = provenance_doc(cache)
    entries = doc.get(PROVENANCE_MAP_FIELD)
    if not isinstance(entries, dict):
        return None
    entry = entries.get(block_id)
    if not isinstance(entry, dict):
        return None
    if entry.get("kind") not in PROVENANCE_WRITE_KINDS:
        return None
    return entry


def provenance_state(spec, value: str, *, cache=None) -> tuple[str, dict | None]:
    """``(reason, entry)`` для persisted-значения блока.

    ``reason`` ∈ ``attested | provenance_missing | provenance_mismatch |
    provenance_unavailable`` (R17-safe: только коды, без текста значения).
    """
    if spec is None:
        return "provenance_unavailable", None
    cache = cache if cache is not None else _config_cache()
    if cache is None:
        return "provenance_unavailable", None
    entry = attested_revision(spec.block_id, cache=cache)
    if entry is None:
        return "provenance_missing", None
    if str(entry.get("sha256_12") or "") != sha12(str(value or "")):
        return "provenance_mismatch", entry
    return "attested", entry


@dataclasses.dataclass(frozen=True)
class SpeechResolution:
    """Результат резолва persisted-значения: текст, источник, диагностика.

    ``source`` — тот же словарь, что у композера (``chat|global|default``);
    ``withheld=True`` ⇒ значение из PG НЕ стало активным слоем (действует
    заводская редакция — ``source="default"``), а расхождение записано в
    ``diagnostics`` (тихой подмены нет).
    """

    text: str
    source: str
    diagnostics: tuple[str, ...] = ()
    withheld: bool = False
    withheld_sha256_12: str = ""
    provenance_reason: str = ""
    provenance: dict | None = None
    withheld_class: str = ""
    withheld_reason: str = ""

    @property
    def stored_source(self) -> str:
        """Слой, из которого пришло сохранённое значение (для Inspector)."""
        return "" if self.source == "default" else self.source


def _hot_present(pg_key: str) -> bool:
    """Есть ли ключ в ПЕРСИСТЕНТНОМ (hot) слое. Не бросает."""
    try:
        from services import hot_config as hot
        cache = hot.get_config_cache()
        if cache is None:
            return False
        return cache.get(pg_key, None) is not None
    except Exception:          # pragma: no cover — защитная ветка
        return False


async def _chat_present(chat_id: int, pg_key: str) -> bool:
    """Есть ли per-chat override именно этого ключа. Не бросает."""
    try:
        from services.chat_params import get_chat_params_cache
        cache = get_chat_params_cache()
        if cache is None:
            return False
        root = await cache.get_chat_params(int(chat_id))
        overrides = (root or {}).get("overrides") or {}
        return pg_key in overrides
    except Exception:          # pragma: no cover — защитная ветка
        return False


def resolve_speech_value(pg_key: str, value: str, *, source: str,
                         cache=None) -> SpeechResolution:
    """Единая точка резолва persisted-значения речевого блока.

    Порядок решений:
      1) источник не ``chat|global`` (кодовый fallback/PG down) — значение
         отдаётся как есть (OFF-паритет W2 не затрагивается);
      2) ДО релизной политики (журнала нет/старт до проводки) — прежний
         шлагбаум провенанса: незаписанная через API ревизия удерживается;
      3) ПОСЛЕ релизной политики (EVOL-016, контракт §1.6) активный
         PG-текст и есть эффективный слой: ``provenance_missing`` /
         ``provenance_mismatch`` больше не подменяют правку заводским
         текстом. Удерживается ТОЛЬКО известный токсичный слепок
         (``legacy_incompatible``): подмена на заводской текст + один
         аудит-событие на процесс (не WARN на каждое чтение);
      4) известные сегменты legacy-личности вычищаются на сборке, кастом
         владельца не правится (как и прежде).
    """
    spec = by_pg_key(pg_key)
    raw = str(value or "")
    # FIX-CFG07A-F1: скоуп корпусной чистки кастома (7 канонов CFG-07A-2);
    # для остальных ключей поведение прежнее (кастом не правится).
    custom_clean = payload_custom_clean_scope(
        spec.pg_key if spec is not None else "", source)
    if source not in ("chat", "global") or not raw or spec is None:
        text, _info = suppress_legacy_speech(raw, source=source)
        return SpeechResolution(text=text, source=source)
    if withholding_required(spec):
        reason, entry = provenance_state(spec, raw, cache=cache)
        if reason != "attested":
            classification = withheld_classification(spec.block_id, raw)
            withheld_class = (classification or {}).get(
                "class", WITHHELD_UNCLASSIFIED_CLASS)
            if not release_policy_active():
                factory = _factory_text_raw(spec.block_id)
                # Прежний шлагбаум (до cutover): persisted-текст без
                # провенанса не является действующим слоем.
                text, _info = suppress_legacy_speech(factory, source="global")
                diagnostics = ["persisted_value_withheld", reason]
                if legacy_persona_present(raw):
                    diagnostics.append("persisted_legacy_persona_marker")
                if withheld_class == WITHHELD_IDENTICAL_CLASS:
                    # Байты совпадают с ЗАРЕГИСТРИРОВАННОЙ заводской редакцией
                    # (classification.md §2). Текущая фабрика может быть новее,
                    # поэтому старая редакция не активируется, но это не конфликт
                    # владельца: WARNING заменён на INFO (ложный шум снят).
                    diagnostics.append("provenance_factory_equivalent")
                    logger.info(
                        "[prompt_registry] persisted speech value is a "
                        "registered factory edition | key=%s | block=%s | "
                        "reason=%s | stored_sha=%s | stored_chars=%d",
                        pg_key, spec.block_id, reason, sha12(raw), len(raw))
                else:
                    logger.warning(
                        "[prompt_registry] persisted speech value withheld | "
                        "key=%s | block=%s | reason=%s | class=%s | "
                        "stored_sha=%s | stored_chars=%d",
                        pg_key, spec.block_id, reason, withheld_class,
                        sha12(raw), len(raw))
                return SpeechResolution(
                    text=text if text.strip() else factory, source="default",
                    diagnostics=tuple(diagnostics), withheld=True,
                    withheld_sha256_12=sha12(raw),
                    provenance_reason=reason, provenance=entry,
                    withheld_class=withheld_class,
                    withheld_reason=(classification or {}).get("reason", ""))
            # EVOL-016 (контракт §1.6): после cutover провенанс больше не
            # шлагбаум effective-слоя — активный PG-текст эффективен.
            if withheld_class == WITHHELD_LEGACY_CLASS:
                factory = _factory_text_raw(spec.block_id)
                _withhold_legacy_audit(spec, raw, reason)
                text, _info = suppress_legacy_speech(factory, source="global")
                return SpeechResolution(
                    text=text if text.strip() else factory, source="default",
                    diagnostics=("persisted_value_withheld",
                                 "legacy_incompatible", reason),
                    withheld=True, withheld_sha256_12=sha12(raw),
                    provenance_reason=reason, provenance=entry,
                    withheld_class=withheld_class,
                    withheld_reason=(classification or {}).get("reason", ""))
            text, _info = suppress_legacy_speech(raw, source=source,
                                                 custom_clean=custom_clean)
            return SpeechResolution(
                text=text, source=source,
                diagnostics=("release_policy_persisted_effective", reason),
                provenance_reason=reason, provenance=entry)
        text, _info = suppress_legacy_speech(raw, source=source,
                                             custom_clean=custom_clean)
        return SpeechResolution(text=text, source=source,
                                diagnostics=("provenance_attested",),
                                provenance_reason=reason, provenance=entry)
    text, _info = suppress_legacy_speech(raw, source=source,
                                         custom_clean=custom_clean)
    return SpeechResolution(text=text, source=source)


#: Один аудит-событие на процесс для удержанного legacy-слепка (контракт
#: §1.6/§1.8: не WARN на каждое чтение за факт «текст другой»).
_LEGACY_WITHHELD_SEEN: set[tuple[str, str]] = set()


def _withhold_legacy_audit(spec, raw: str, reason: str) -> None:
    key = (spec.block_id, sha12(raw))
    if key in _LEGACY_WITHHELD_SEEN:
        return
    _LEGACY_WITHHELD_SEEN.add(key)
    logger.warning(
        "[prompt_registry] legacy_incompatible persisted value withheld "
        "(release policy) | key=%s | block=%s | reason=%s | stored_sha=%s "
        "| stored_chars=%d", spec.pg_key, spec.block_id, reason,
        sha12(raw), len(raw))


def withheld_values(*, pg_get=None, cache=None) -> list[dict]:
    """Витрина конфликта для Inspector/владельца: какие persisted-значения
    удержаны и почему (SOUL-AMD.3.2/4.3: нет тихой подмены).

    Возвращает по строке на блок: ключ, сохранённая ревизия/длина, признак
    маркера старой личности, записанная через API ревизия (если есть) и
    причина удержания. Тексты значений не возвращаются (R17-safe).
    """
    cache = cache if cache is not None else _config_cache()
    getter = pg_get
    if getter is None:
        def getter(key, default=None):      # noqa: ANN001 — minimal default
            from services import hot_config as hot
            return hot.get(key, default)
    rows: list[dict] = []
    for spec in withholding_blocks():
        present = False
        value = ""
        if pg_get is not None:
            try:
                raw = getter(spec.pg_key, None)
            except Exception:  # pragma: no cover — защитная ветка
                raw = None
            present = raw is not None
            value = str(raw or "")
        elif cache is not None:
            try:
                raw = cache.get(spec.pg_key, None)
                present = raw is not None
                value = str(raw or "")
            except Exception:      # pragma: no cover — PG down
                present = False
        if not present or not value.strip():
            continue
        reason, entry = provenance_state(spec, value, cache=cache)
        if reason == "attested":
            continue
        if value == _factory_text_raw(spec.block_id):
            # P0-PROMPTS: сохранённые байты уже равны текущей фабрике —
            # это не конфликт, ложный WARNING снят (identical_to_factory).
            continue
        classification = withheld_classification(spec.block_id, value)
        rows.append({
            "block_id": spec.block_id,
            "pg_key": spec.pg_key,
            "stored_sha256_12": sha12(value),
            "stored_chars": len(value),
            "stored_legacy_persona_marker": legacy_persona_present(value),
            "stored_known_canon": is_known_canon(value),
            "withheld_reason": reason,
            "withheld_class": (classification or {}).get(
                "class", WITHHELD_UNCLASSIFIED_CLASS),
            "withheld_class_reason": (classification or {}).get("reason", ""),
            "attested_revision": (str((entry or {}).get("revision") or "")
                                  or None),
            "factory_revision": factory_revision(spec.block_id),
            "family": spec.family,
        })
    return rows


def resolve_persisted_speech(pg_key: str, value: str,
                             *, source: str) -> str:
    """Effective-текст для persistend-значения (используется резолверами).

    Единая точка: любой резолвер (``prompt_style_blocks.resolve_prompt``,
    ``direct_chat_service``) обязан пропускать PG-значение через эту функцию,
    иначе речевой канон останется «виден только в Python».
    """
    return resolve_speech_value(pg_key, value, source=source).text


def resolve_hot_prompt(pg_key: str, value: str) -> tuple[str, str]:
    """``(effective, source)`` для значения из hot-слоя.

    ``source == "global"`` только если ключ реально ЕСТЬ в ПЕРСИСТЕНТНОМ слое
    (иначе это кодовый fallback → ``"default"``): именно так виден
    «фактический источник» (SOUL-AMD.3.2) без скрытой подмены.
    Провенанс (SOUL-AMD.1.2/4.6): незаписанное через API реестра значение
    канона старой личности удерживается → ``("default", ...)``.
    """
    source = "global" if _hot_present(pg_key) else "default"
    return resolve_hot_prompt_ex(pg_key, value, source=source)


def resolve_hot_prompt_ex(pg_key: str, value: str, *, source: str
                          ) -> tuple[str, str]:
    """``resolve_hot_prompt`` с явным источником (для вызывающих с диагностикой)."""
    resolved = resolve_speech_value(pg_key, value, source=source)
    return resolved.text, resolved.source


async def resolve_chat_speech(pg_key: str, code_default: str,
                              *, chat_id: int) -> tuple[str, str]:
    """Резолв базы канала как в рантайме: chat override → global → default.

    Возвращает ``(effective_text, source)``; ``source`` —
    ``chat|global|default`` (тот же словарь, что у
    ``prompt_composer.resolve_base_source``). Подавление legacy-сегментов
    применяется только к ПЕРСИСТЕНТНЫМ значениям (см. модульный docstring);
    незаписанные через API реестра значения канонов старой личности
    удерживаются (провенанс, §1.2/§4.6) — source тогда ``default``.
    """
    resolved = await resolve_chat_speech_ex(pg_key, code_default,
                                            chat_id=chat_id)
    return resolved.text, resolved.source


async def resolve_chat_speech_ex(pg_key: str, code_default: str,
                                 *, chat_id: int) -> SpeechResolution:
    """``resolve_chat_speech`` с диагностикой удержания (провенанс)."""
    from services import hot_config as hot
    default_value = hot.get(pg_key, code_default)
    value = default_value
    source = "default"
    try:
        from services.chat_params import get_chat_param as _cpg
        value = await _cpg(chat_id, pg_key, default_value)
    except Exception:          # pragma: no cover — PG down → глобальный слой
        value = default_value
    if await _chat_present(chat_id, pg_key):
        source = "chat"
    elif _hot_present(pg_key):
        source = "global"
    text = str(value) if isinstance(value, str) else str(code_default)
    if not text.strip():
        text, source = str(code_default), "default"
    return resolve_speech_value(pg_key, text, source=source)


__all__ = [
    "REGISTRY_VERSION", "PromptBlockSpec", "EffectivePrompt",
    "LegacySuppression", "SpeechResolution", "FACTORY_SET_SHA256_12",
    "LEGACY_PERSONA_RULES", "PROVENANCE_DOC_KEY", "PROVENANCE_MAP_FIELD",
    "PROVENANCE_WRITE_KINDS",
    "CORE_DOC_KEY", "CORE_FULL_BLOCK_ID", "CORE_COMPACT_BLOCK_ID",
    "CORE_DETAIL_LEVELS", "CORE_DETAIL_REASONS", "CORE_SOURCE",
    "core_selection", "core_selection_view", "core_active_revision",
    "doc_field_text",
    "all_blocks", "block", "block_for", "by_pg_key", "speech_blocks",
    "legacy_persona_blocks", "unregistered_catalog_keys", "reset_cache",
    "factory_text", "factory_default", "factory_revision", "factory_texts",
    "factory_set_fingerprint", "production_kind", "effective_prompt",
    "registry_view", "suppress_legacy_speech", "known_canon_hashes",
    "CFG07A_PAYLOAD_CLEAN_KEYS", "payload_custom_clean_scope",
    "is_known_canon", "legacy_persona_present", "resolve_persisted_speech",
    "resolve_chat_speech", "resolve_chat_speech_ex", "resolve_hot_prompt_ex",
    "resolve_speech_value", "withholding_required", "withholding_blocks",
    "PROVENANCE_EXEMPT_PREFIXES",
    "provenance_doc", "attested_revision", "provenance_state",
    "withheld_values", "sha12",
]
