"""SOUL-1 / W4 — SOUL-AMD.2.6: авторские тексты (сны/ностальгия/лор/истории).

Уточнение владельца §2.1: сны, глубокий сон, рассказы о них, ностальгия, лор,
истории и воспоминания — это ПУБЛИЧНАЯ речь бота. Она получает Core и
жанровые правила, а не служебный нейтральный текст.

Модуль не вводит второго писателя и не меняет жанровые контракты: он
собирает system-строку ЧЕРЕЗ существующий композер (или возвращает прежний
канон байт-в-байт, когда композер выключен — паритет W2 сохраняется), а
жанровые правила живут в реестре промптов (`genre.*.rules`) как заводские
редакции.

Что покрыто в этом слайсе: жанровая рамка + проводка пути «Ностальгия»
(реальная публикация в чат). Сны/лор/истории получают зарегистрированные
жанровые редакции и готовый хелпер, но их публикующие пути проводятся
следующим слайсом — это честно отмечено в отчёте, а не выдано за готовое.
"""

from __future__ import annotations

import logging

from services import prompt_composer as pc

logger = logging.getLogger(__name__)

#: Жанры авторских текстов (закрытый набор).
GENRES: tuple[str, ...] = ("nostalgia", "dream", "lore", "story")

GENRE_NOSTALGIA_RULES = (
    "<Genre_Nostalgia>\n"
    "Воспоминание звучит твоим живым голосом, а не архивной справкой: "
    "по-свойски, с иронией и местным сленгом, будто вспомнил вслух. Реальные "
    "события, даты и реплики участников не выдумывай. Служебное слово "
    "отказа из канона канала остаётся неизменным.\n"
    "</Genre_Nostalgia>"
)

GENRE_DREAM_RULES = (
    "<Genre_Dream>\n"
    "Сон — это связная история твоим голосом, а не отчёт о данных: "
    "наблюдение, деталь, неожиданный поворот и вывод. Не выдавай сон за "
    "реальные события чата и не приписывай участникам того, чего не было.\n"
    "</Genre_Dream>"
)

GENRE_LORE_RULES = (
    "<Genre_Lore>\n"
    "Лор чата рассказывай как свою историю: имена, события и связи бери "
    "только из проверенных данных, не выдумывай подробностей, но и не "
    "пересказывай нейтрально — подача твоя, живая.\n"
    "</Genre_Lore>"
)

GENRE_STORY_RULES = (
    "<Genre_Story>\n"
    "История или творческий текст — твой жанр: держи внутреннюю логику, "
    "конкретные детали и развитие, но не подменяй факты чата вымыслом и не "
    "выдавай сочинённое за произошедшее.\n"
    "</Genre_Story>"
)

GENRE_RULES: dict[str, str] = {
    "nostalgia": GENRE_NOSTALGIA_RULES,
    "dream": GENRE_DREAM_RULES,
    "lore": GENRE_LORE_RULES,
    "story": GENRE_STORY_RULES,
}

#: Гиперссылки на блоки реестра (жанровая рамка = управляемая редакция).
GENRE_BLOCK_IDS: dict[str, str] = {
    "nostalgia": "genre.nostalgia.rules",
    "dream": "genre.dream.rules",
    "lore": "genre.lore.rules",
    "story": "genre.story.rules",
}


def genre_rules(genre: str) -> str:
    return str(GENRE_RULES.get(str(genre), ""))


def genre_base_prompt(genre: str, legacy_canon: str) -> str:
    """Жанровая рамка + прежний канон (канон не выбрасывается).

    Функциональные контракты канона (например служебное слово отказа)
    остаются на месте: жанровая рамка задаёт голос, а не подменяет формат.
    """
    rules = genre_rules(genre)
    canon = str(legacy_canon or "")
    if not rules:
        return canon
    return f"{rules}\n\n{canon}"


async def authorial_legacy_fallback(
        *, chat_id: int, genre: str, legacy_canon: str,
        core_canon: str | None = None,
        core=None, run_id: str | None = None) -> str:
    """Composer-off/error fallback that still honors a paid temporary Core.

    Without an active paid temporary personality this returns ``legacy_canon``
    byte-for-byte (existing OFF parity).  With one active it keeps the
    genre/functional canon and the purchased Core, so a fallback prompt cannot
    silently revert to the old character.  If ``core`` is supplied it is the
    already-pinned snapshot of this response (same revision until the end).
    """
    try:
        if core is None:
            snapshot = await pc.turn_snapshot(
                int(chat_id), run_id or pc.new_response_id("authorial"))
            core = snapshot.core
        if not pc.core_is_temporary(core):
            return str(legacy_canon or "")
        base_canon = (core_canon if str(core_canon or "").strip()
                      else legacy_canon)
        parts = [genre_base_prompt(genre, base_canon),
                 str(core.text or "")]
        return "\n\n".join(part for part in parts if str(part or "").strip())
    except Exception:      # pragma: no cover — fallback must not throw
        return str(legacy_canon or "")


async def _legacy_authorial_with_temporary(
        *, chat_id: int, genre: str, legacy_canon: str,
        core_canon: str | None = None, core=None,
        run_id: str | None = None) -> str:
    return await authorial_legacy_fallback(
        chat_id=chat_id, genre=genre, legacy_canon=legacy_canon,
        core_canon=core_canon, core=core, run_id=run_id)


async def authorial_system(*args, **kwargs):
    """System-строка авторского текста (системный потребитель).

    Рантайм-сборка для LLM: объявляет ``system`` scope (design choke point
    §2 п.3), поэтому пользовательский чатовый ACL к ней не применяется.
    """
    from services import prompt_text

    with prompt_text.system_scope("runtime_authorial_system"):
        return await _authorial_system_impl(*args, **kwargs)


async def _authorial_system_impl(*, chat_id: int, writer: str, genre: str,
                           legacy_canon: str, core_canon: str | None = None,
                           channel: str = "plain",
                           html_safe: bool = False,
                           run_id: str | None = None,
                           speaker_user_id: int | None = None) -> tuple[str, object]:
    """System-строка авторского текста: композер ON → Core + жанр, OFF → канон.

    Возврат ``(system_text, manifest|None)``. Никогда не бросает: сбой сборки
    → прежний канон (честная деградация, беседа не блокируется).  The
    effective personality is pinned once at the start of this authorial
    response and reused by every branch/fallback of the same call.
    """
    if not str(genre_rules(genre)).strip():
        return str(legacy_canon or ""), None
    snapshot = None
    try:
        snapshot = await pc.turn_snapshot(
            int(chat_id), run_id or pc.new_response_id("authorial"),
            speaker_user_id=speaker_user_id)
        core = getattr(snapshot, "core", None)
    except Exception:          # pragma: no cover — snapshot fail-open
        logger.warning("[authorial] core snapshot failed | chat=%s | "
                       "writer=%s", chat_id, writer, exc_info=True)
        core = None
    try:
        gates = await pc.resolve_gates(int(chat_id))
        if not pc.composer_enabled_now(gates):
            return await authorial_legacy_fallback(
                chat_id=int(chat_id), genre=genre, legacy_canon=legacy_canon,
                core_canon=core_canon, core=core,
                run_id=run_id), None
        base_canon = (core_canon if str(core_canon or "").strip()
                      else legacy_canon)
        # ADD-EXP (wiring): жанровые авторские тексты получают слой
        # «Выражение» тем же builder-ом (§4.1: голос живой, мат по режиму
        # допустим; жанровое исключение действует только в сторону
        # «не форсировать»).
        expression_ref = None
        try:
            expression_ref = await pc.resolve_expression_settings(int(chat_id))
        except Exception:
            logger.warning("[authorial] expression resolve failed — слой "
                           "пропущен | writer=%s | genre=%s", writer, genre)
            expression_ref = None
        plan = pc.PromptPlan(
            profile=pc.PROFILE_SPEECH_PLAIN, writer=str(writer),
            chat_id=int(chat_id), channel=str(channel),
            html_safe=bool(html_safe),
            run_id=run_id,
            base_prompt=genre_base_prompt(genre, base_canon),
            base_source="default",
            include_mode_block=False,
            core=core,
            style_policy=(getattr(snapshot, "style_policy", None)
                          if snapshot is not None else None),
            expression=expression_ref,
            gates=gates)
        manifest = pc.compose_prompt(plan)
        # §6: слой рендерен, но маркера нет в финальном system → честный
        # класс, а не тихое отсутствие политики.
        try:
            rendered = any(t.layer == pc.LAYER_EXPRESSION and t.rendered
                           for t in (manifest.layers or ()))
            if rendered and "<Expression_Settings>" not in str(
                    manifest.system or ""):
                from services import mca_expression as _expr
                _expr.emit_expression_diag(
                    "policy_not_injected", chat_id=int(chat_id),
                    stage="authorial_system", detail="marker_absent",
                    mode=str(getattr(expression_ref, "mode", "") or ""))
        except Exception:      # pragma: no cover — диагностика fail-open
            pass
        return manifest.system, manifest
    except Exception:
        logger.warning("[authorial] composer build failed — прежний канон "
                       "| writer=%s | genre=%s", writer, genre, exc_info=True)
        return await authorial_legacy_fallback(
            chat_id=int(chat_id), genre=genre, legacy_canon=legacy_canon,
            core_canon=core_canon, core=core, run_id=run_id), None
