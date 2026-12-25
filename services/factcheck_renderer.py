"""CFG-06 W5 — детерминированный Telegram-renderer фактчека (06E, бриф §W5).

``FactcheckPresentation`` (+ ``CheckedVerdict`` для enum-вердикта) →
безопасный Telegram-HTML: bold-вердикт по enum CheckedVerdict (человеческая
фраза, без маркеров/emoji), тело вербализатора проходит как есть
(P0-FACTCHECK-CORRECTIVE §7.4: обязательная композиция/принудительный
список сняты — структура определяется фактическим содержанием), ссылки
ТОЛЬКО из EvidenceMap текущего прогона (``presentation.links``;
scheme-whitelist http/https), честная формулировка ограничения при
отсутствии ссылок (CFG-06.B). Техническое ограничение выводится один раз
(P0-FACTCHECK-CORRECTIVE §7.3: заголовок исключает дублирующую концовку).

Контракты:

* LLM HTML не генерирует — всю разметку строит этот модуль; любой
  пользовательский текст экранируется (html.escape), инъекция тегов из
  вердикта/URL невозможна;
* ``render_factcheck`` не меняет факты/числа/ссылки вербализатора —
  только структуру и экранирование (все предложения сохраняются);
* FC-RENDER (owner 21.10.2026 §3.6): ссылки привязываются к утверждениям
  (части вердикта с evidence_refs), у каждого источника объясняется роль
  (первоисточник/исследование/энциклопедия/пересказ/чат), непроцитированные
  хосты не выводятся списком «на всякий случай»; url=None строки в
  источниках не участвуют; рендеринг не искажает вердикт аналитика;
* доставка — через СУЩЕСТВУЮЩИЙ ``send_chunked_reply(parse_mode=...)``
  (общая функция в smartmodule_utils НЕ меняется): pre-split на
  entity-safe чанки (теги не рвутся, каждая часть ≤ лимита), reply только
  у первой части, TelegramBadRequest парсинга → деградация ЧАНКА в plain;
* OFF-паритет: renderer вызывается только внутри v2-оркестратора
  (``FACTCHECK_PIPELINE_V2_ENABLED``); прод-путь 2.58.98 его не импортирует.

Схемы — фриз W3 (w3-schemas.md §1): поля FactcheckPresentation/
CheckedVerdict не меняются; renderer — потребитель.
"""
from __future__ import annotations

import dataclasses
import html
import logging
import re
from urllib.parse import urlsplit

from aiogram.exceptions import TelegramBadRequest

from services.factcheck_orchestrator import (
    EXECUTION_PARTIAL,
    EXECUTION_TECHNICAL_UNVERIFIED,
    CheckedVerdict,
    FactcheckPresentation,
)
from services.factcheck_prompts import (
    CRITIQUE_POLICY_FORBIDDEN,
    critique_policy_for_verdict,
)
from services.smartmodule_utils import _CHUNK_LIMIT, send_chunked_reply

logger = logging.getLogger(__name__)

FACTCHECK_PARSE_MODE = "HTML"

#: Structural heading of the deterministic source/link block produced by the
#: renderer (never authorial prose).
SOURCES_HEADING = "Источники:"

#: Человеческие фразы вердикта по enum FACTUAL_VERDICTS (temporal_factcheck).
#: Без маркеров/emoji/тех-скобок; неизвестный enum → заголовка НЕТ
#: (renderer не выдумывает вердикт, которого нет в CheckedVerdict).
_VERDICT_HEADLINE = {
    "supported": "Подтверждается",
    "refuted": "Не подтверждается",
    "mixed": "Подтверждается частично",
}

#: Внутренние коды заголовков (диагностика §11.3). R05-FC: общий
#: пользовательский штамп «Недостаточно данных для проверки» больше НЕ
#: выводится автоматически — конкретный пробел называется в разборе/оговорке,
#: а полный технический сбой — отдельным явным заголовком. Код остаётся для
#: трассы прогона.
_INTERNAL_VERDICT_LABELS = {
    **_VERDICT_HEADLINE,
    "insufficient_evidence": "Недостаточно данных для проверки",
}

#: P0-FACTCHECK (§3.6, owner 24.10.2026): технический исход НЕ прячется за
#: универсальным «Недостаточно данных» — отдельный заголовок по reason-коду
#: прогона (существующие коды реестра; новых не выдумываем).
_TECHNICAL_HEADLINE = {
    "deadline_exceeded": "Проверка не завершена: истёк лимит времени",
    "provider_unavailable": "Проверка не завершена: поиск недоступен",
    "source_missing": "Проверка не завершена: материалы не удалось разобрать",
}

#: Пояснение к техническому исходу (когда вербализатор не сказал этого сам).
_TECHNICAL_NOTICE = {
    "deadline_exceeded": ("Поиск был прерван по лимиту времени — это "
                          "ограничение проверки, а не опровержение."),
    "provider_unavailable": ("Поисковые сервисы не ответили — это "
                             "технический сбой, а не отсутствие фактов."),
    "source_missing": ("Первоисточники открыть не удалось — вывод сделан "
                       "по выдержкам без проверяемых ссылок."),
}

#: Честное ограничение при evidence без URL (CFG-06.B: «подтверждает
#: реальными источниками или честно сообщает ограничение»).
_NO_LINKS_NOTICE = (
    "Первоисточники в этот раз открыть не удалось — вывод сделан по "
    "выдержкам без проверяемых ссылок.")

#: FC-RENDER (owner §3.6): роль каждого источника объясняется — списка
#: доменов без объяснения больше нет. source_kind → человеческая роль
#: (доступность источника, не истинность утверждений).
_SOURCE_KIND_LABELS = {
    "primary": "первоисточник",
    "research": "исследование",
    "reference": "энциклопедия",
    "secondary": "пересказ",
    "chat": "сообщение чата",
}

#: FCT-023 (S4 U3): форма публикации — отдельная ось от source_kind.
#: Русские подписи владельца (§3.7 контракта S4): научная статья, препринт,
#: пресс-релиз, пересказ, авторская интерпретация. Неизвестное — без подписи
#: (renderer не выдумывает тип публикации).
_PUBLICATION_KIND_LABELS = {
    "preprint": "препринт",
    "journal_article": "научная статья",
    "press_release": "пресс-релиз",
    "secondary_report": "пересказ",
    "interpretation": "авторская интерпретация",
}

#: FCT-023 (S4 U3, D2): пресс-релиз и авторская интерпретация не выглядят
#: «доказательством напрямую» — рядом с подписью честная пометка. Роль/сила
#: уже понижены evidence-слоем (U1); здесь только публичная формулировка.
_NON_DIRECT_PUBLICATION_KINDS = frozenset({"press_release", "interpretation"})
_NON_DIRECT_PUBLICATION_NOTE = "не прямое доказательство"

#: FC-PERCLAIM/FC-RENDER: короткие подписи вердикта части при разборе.
_PART_LABELS = {
    "supported": "подтверждается",
    "refuted": "не подтверждается",
    "mixed": "подтверждается частично",
    "insufficient_evidence": "данных недостаточно",
}

#: Model-owned semantic roles that are not fact-checkable by meaning.
#: Structured role comes from the scope analysis, not lexical guessing.
_NON_FACTUAL_ROLE_LABELS = {
    "opinion": "мнение (не проверяется как факт)",
    "forecast": "прогноз (не проверяется как факт)",
}

#: Reviewer F3: технический исход части НЕ называется «данных недостаточно» —
#: иначе сбой поиска читается как отсутствие фактов (§ 4 задания).
_TECHNICAL_PART_LABELS = {
    "provider_error": "поиск не завершён: технический сбой",
    "provider_timeout": "поиск не завершён: таймаут",
    "rate_limit": "поиск не завершён: лимит запросов",
    "deadline_exceeded": "поиск не завершён: лимит времени",
    "resource_limit": "поиск не завершён: лимит ресурсов",
    "source_unreadable": "источник недоступен",
    "source_extract_failed": "источник не удалось открыть",
    "search_not_started": "пункт не проверялся",
    "claim_unidentified": "пункт не опознан",
    "cancelled": "проверка отменена",
}

#: Технический заголовок по преобладающему техническому исходу частей.
_TECHNICAL_STATUS_HEADLINE = {
    "provider_error": "Проверка не завершена: поиск недоступен",
    "deadline_exceeded": "Проверка не завершена: истёк лимит времени",
    "source_extract_failed":
        "Проверка не завершена: материалы не удалось разобрать",
}

#: FCT-602/603/193 (S4 U3): `execution_status=technical_unverified` — отдельная
#: ось вердикта, её реальная причина (`execution_cause`) называется по-русски.
#: Никаких внутренних ID/кодов/имён провайдеров: только человеческая причина.
_EXECUTION_TECHNICAL_HEADLINE = {
    "provider_error": "Проверка не завершена: поиск недоступен",
    "provider_timeout": "Проверка не завершена: поиск не ответил вовремя",
    "rate_limit": "Проверка не завершена: превышен лимит запросов",
    "deadline_exceeded": "Проверка не завершена: истёк лимит времени",
    "resource_limit": "Проверка не завершена: исчерпан лимит проверки",
    "source_unreadable": "Проверка не завершена: источники не удалось прочитать",
    "source_extract_failed":
        "Проверка не завершена: материалы не удалось разобрать",
    "cancelled": "Проверка не завершена: проверка отменена",
    "claim_unidentified": "Проверка не завершена: тезис не удалось выделить",
}
_EXECUTION_TECHNICAL_FALLBACK = "Проверка не завершена: техническая ошибка"

#: FCT-602 (S4 U3): `execution_status=partial` — подтверждённые части остаются,
#: но рядом короткая человеческая оговорка о неполноте (причина — без ID).
_PARTIAL_CAUSE_NOTICE = {
    "provider_error": "поисковые сервисы не ответили",
    "provider_timeout": "поиск не ответил вовремя",
    "rate_limit": "поисковый сервис ограничил частоту запросов",
    "deadline_exceeded": "истёк лимит времени проверки",
    "resource_limit": "исчерпан лимит проверки",
    "source_unreadable": "часть источников не удалось прочитать",
    "source_extract_failed": "часть материалов не удалось разобрать",
    "cancelled": "проверка была остановлена",
    "claim_unidentified": "часть тезисов не удалось выделить",
}
_PARTIAL_NOTICE = "Проверено частично: часть пунктов осталась без проверки"
_PARTIAL_NOTICE_SUFFIX = " — это не опровержение."

#: FCT-702 (S4 U3): оговорка непроверенного изображения — только у затронутой
#: части (caption/OCR), а не у всей публикации.
_MEDIA_PART_NOTE = ("изображение не проверено — оговорка относится только "
                    "к этому пункту")

#: §3.1/§4 (ASAP-FC-EVIDENCE-STYLE-02): показываются ВСЕ проверенные части
#: составной новости. ASAP-FC-VOICE-01 / A (§5 контракта): предел числа
#: частей снят — список частей стал fallback-публикацией проверенных данных
#: (тело Writer'а пустое), и молчаливая потеря тезисов там недопустима.
_PART_TEXT_MAX_CHARS = 120

_TAG_RE = re.compile(r"<[^>]+>")
_URL_SAFE_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)

#: EVOL §5 (W5): Writer начинает отдельный раздел этой строкой. Заголовок
#: ищется в любом месте текста (после перевода строки/конца предложения или
#: в начале) — egress-guard может схлопнуть переводы строк, и тогда раздел
#: всё равно должен остаться отдельным блоком, а не раствориться в абзаце.
_CRITIQUE_HEADING_RE = re.compile(
    r"(?P<prefix>^|[\n]|[.!?…]\s+)[ \t*_#>\"«]*"
    r"критическ\w*[ \t]+разнос\w*[ \t]*[:\-—–]?[ \t]*",
    re.IGNORECASE | re.MULTILINE)


# ── Безопасные атомы ─────────────────────────────────────────────────────────

def visible_text(markup: str) -> str:
    """Видимый текст без тегов (контракт-тесты: URL не в видимом тексте)."""
    return html.unescape(_TAG_RE.sub("", str(markup or ""))).strip()


def _esc(text: str) -> str:
    return html.escape(str(text or ""), quote=False)


def _esc_attr(text: str) -> str:
    return html.escape(str(text or ""), quote=True)


def _safe_host(url: str) -> str:
    try:
        host = urlsplit(str(url or "")).netloc.lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _safe_links(links) -> tuple[str, ...]:
    """Whitelist: только http/https без пробелов, без дублей, порядок."""
    out: list[str] = []
    for url in links or ():
        u = str(url or "").strip()
        if _URL_SAFE_RE.match(u) and u not in out:
            out.append(u)
    return tuple(out)


def strip_critique_block(text: str) -> tuple[str, bool]:
    """Strip a critique section from one publication text/block.

    Returns ``(text_without_section, had_critique)``.  A block consisting only
    of the critique section yields ``("", True)`` so callers can drop it when
    the setting is OFF; a heading without body is not treated as a section
    (same as ``split_critique_section``).
    """
    body = str(text or "")
    match = _CRITIQUE_HEADING_RE.search(body)
    if match is None:
        return body, False
    prefix = match.group("prefix") or ""
    head = (body[:match.start()] + prefix).strip()
    tail = body[match.end():].strip()
    if not tail:
        return body, False
    return head, True


def split_critique_section(text: str) -> tuple[str, str]:
    """Разделить публичный текст Writer'а на ``(основной разбор, разнос)``.

    EVOL §5 (W5): раздел «Критический разнос» генерируется в ТОЙ ЖЕ
    Writer-фазе, но публикуется отдельным блоком renderer'а (не сливается с
    источниками, переживает HTML/чанкинг). Заголовок распознаётся как
    отдельная строка (или после конца предложения — egress-guard может
    схлопнуть переводы строк). Заголовка нет/раздел пуст → ``(text, "")``:
    renderer не выдумывает раздел, которого Writer не написал.
    """
    body = str(text or "")
    match = _CRITIQUE_HEADING_RE.search(body)
    if match is None:
        return body, ""
    prefix = match.group("prefix") or ""
    head = body[:match.start()] + prefix
    tail = body[match.end():].strip()
    if not tail:
        return body, ""
    head = head.strip()
    if not head:
        # Раздел оказался единственным содержанием: оставляем как тело,
        # чтобы не отправить пустое сообщение с одним заголовком.
        return body, ""
    return head, tail


def critique_publishable(verdict: CheckedVerdict | None, *,
                         allow_critique: bool = True) -> bool:
    """Детерминированный gate жанровой директивы критики (промпт, не текст).

    SEMANTIC GUARD §5.1/§5.2 (сервер, не пожелание модели): директива
    критики попадает в промпт только когда прогон УЖЕ установил ошибку/
    подмену, есть доказательства и настройка «Критический разнос» включена.

    ASAP-FC-VOICE-01 / A (§5 контракта): этот предикат больше не управляет
    ФОРМОЙ публикации (renderer не создает и не режет раздел) — он остался
    серверной проверкой «есть ли установленная ошибка», пригодной для
    диагностики и для будущих швов. Рабочий гейт промпта — политика
    ``factcheck_prompts.critique_policy_for_*``.
    """
    if not allow_critique or verdict is None:
        return False
    policy = critique_policy_for_verdict(
        factual_verdict=verdict.factual_verdict,
        parts=tuple(verdict.parts or ()),
        reason_code=verdict.reason_code,
        fallback_used=bool(verdict.fallback_used),
        has_evidence=bool(verdict.evidence is not None
                          and verdict.evidence.refs))
    return policy != CRITIQUE_POLICY_FORBIDDEN


def headline_code(verdict: CheckedVerdict | None) -> str:
    """§11.3: КОД финального заголовка (не текст) — для трассы прогона.

    Порядок тот же, что в ``_content``: техническая причина прогона →
    технические статусы частей → вердикт. Расхождение с ``_content``
    невозможно по построению (одни и те же предикаты)."""
    if verdict is None:
        return ""
    execution_status = str(getattr(verdict, "execution_status", "") or "")
    execution_cause = str(getattr(verdict, "execution_cause", "") or "")
    if execution_status == EXECUTION_TECHNICAL_UNVERIFIED:
        reason = str(verdict.reason_code or "")
        if reason in _TECHNICAL_HEADLINE:
            return f"technical:{reason}"
        return f"technical:execution:{execution_cause or 'unknown'}"
    if execution_status == EXECUTION_PARTIAL:
        # partial: содержательный заголовок + оговорка (см. `_content`).
        factual = str(verdict.factual_verdict or "")
        return (f"verdict:{factual}"
                if factual in _INTERNAL_VERDICT_LABELS else "")
    reason = str(verdict.reason_code or "")
    if reason in _TECHNICAL_HEADLINE:
        return f"technical:{reason}"
    from_parts = _technical_headline_from_parts(verdict)
    if from_parts:
        statuses = _technical_statuses(verdict)
        return f"parts:{statuses[0]}" if statuses else "parts:technical"
    factual = str(verdict.factual_verdict or "")
    if factual in _INTERNAL_VERDICT_LABELS:
        return f"verdict:{factual}"
    return ""


def _content(presentation: FactcheckPresentation,
             verdict: CheckedVerdict | None):
    """Единая контент-модель для HTML- и plain-сериализации.

    P0-FACTCHECK-CORRECTIVE (§7.3): техническое ограничение выводится
    ОДИН раз — заголовок по reason-коду исключает второй перенос того же
    ограничения отдельной концовкой. P0-FACTCHECK-CORRECTIVE (§7.4):
    обязательная композиция тела (принудительный список 2–4 пунктов)
    снята — тело вербализатора проходит как есть."""
    technical = None
    execution_status = (str(getattr(verdict, "execution_status", "") or "")
                        if verdict is not None else "")
    execution_cause = (str(getattr(verdict, "execution_cause", "") or "")
                       if verdict is not None else "")
    if execution_status == EXECUTION_TECHNICAL_UNVERIFIED:
        # FCT-603 (S4 U3): структурный технический статус сильнее прочих
        # источников заголовка — технический сбой никогда не подаётся как
        # содержательное «Недостаточно данных для проверки». Точный
        # существующий reason-код (реестр) сохраняет приоритет; иначе —
        # человеческая причина исполнения (`execution_cause`).
        technical = (_TECHNICAL_HEADLINE.get(str(verdict.reason_code or ""))
                     or _EXECUTION_TECHNICAL_HEADLINE.get(execution_cause)
                     or _EXECUTION_TECHNICAL_FALLBACK)
    elif execution_status != EXECUTION_PARTIAL:
        # FCT-602 (S4 U3): при `partial` подтверждённые части не прячутся за
        # техническим заголовком — он остаётся содержательным, а неполнота
        # называется короткой оговоркой ниже.
        technical = (_TECHNICAL_HEADLINE.get(str(verdict.reason_code or ""))
                     if verdict is not None else None)
        if technical is None and verdict is not None:
            # Reviewer F3: технический сбой не называется «недостатком данных»
            # и когда reason-код прогона пуст (часть упала, часть ответила).
            technical = _technical_headline_from_parts(verdict)
    # R05-FC: для `insufficient_evidence` без технического сбоя шапка не
    # ставится автоматически; конкретика остаётся в разборе/оговорке.
    # Renderer formats the single accepted verdict; semantic aggregation and
    # per-claim resolution happen upstream in merge_claim_coverage.
    headline_factual = (str(getattr(verdict, "factual_verdict", "") or "")
                        if verdict is not None else "")
    headline = technical or (_VERDICT_HEADLINE.get(headline_factual)
                             if verdict is not None else None)
    links = _safe_links(presentation.links)
    if verdict is not None and verdict.evidence is not None \
            and verdict.evidence.refs:
        # §3.3: показывать можно ТОЛЬКО ссылки EvidenceMap этого прогона —
        # подмена/устаревшая ссылка в presentation не становится «источником».
        run_urls = {ref.url for ref in verdict.evidence.refs if ref.url}
        links = tuple(u for u in links if u in run_urls)
    if verdict is not None:
        # FC-RENDER (§3.6): есть цитаты аналитика → показываем ТОЛЬКО
        # процитированные URL (непроцитированные хосты не «мусорный
        # список»); без цитат — прежний список всех ссылок прогона.
        cited = {str(r) for r in (verdict.evidence_refs or ())}
        if cited:
            refs = _refs_by_id(verdict)
            cited_urls = {refs[r].url for r in cited if r in refs}
            if cited_urls:
                links = tuple(u for u in links if u in cited_urls)
    notice = str(presentation.notice or "").strip()
    # S16-FC-FINALIZE / SFC-10-06 (owner §10.6): граница пользовательской речи.
    # Служебные enum/ID/сырые контейнеры (OCR-контекст), попавшие в тело от
    # любого Writer'а, не публикуются вместо нормального ответа. Обычный текст
    # и факты не меняются (чистка идемпотентна).
    # §7.3: технический сбой объясняется явно, но ОДИН раз: при техническом
    # заголовке отдельная концовка с тем же ограничением не добавляется
    # (заголовок + абзац + концовка = три одинаковых сообщения — снято).
    technical_notice = _TECHNICAL_NOTICE.get(str(
        verdict.reason_code or "")) if verdict is not None else None
    if technical_notice and technical_notice not in notice and not technical \
            and execution_status != EXECUTION_PARTIAL:
        notice = f"{notice} {technical_notice}".strip() if notice \
            else technical_notice
    if execution_status == EXECUTION_PARTIAL:
        # FCT-602 (S4 U3): короткая и конкретная оговорка о неполноте;
        # причина — человеческая, без внутренних ID/кодов.
        cause_phrase = _PARTIAL_CAUSE_NOTICE.get(execution_cause, "")
        partial_notice = (_PARTIAL_NOTICE
                          + (f" ({cause_phrase})" if cause_phrase else "")
                          + _PARTIAL_NOTICE_SUFFIX)
        if partial_notice not in notice:
            notice = f"{notice} {partial_notice}".strip() if notice \
                else partial_notice
    if not links and not notice and verdict is not None \
            and verdict.evidence.refs \
            and not any(getattr(ref, "url", None)
                        for ref in verdict.evidence.refs):
        notice = _NO_LINKS_NOTICE
    from services.factcheck_service import strip_service_tokens
    body = strip_service_tokens(str(presentation.text or ""))
    notice = strip_service_tokens(notice)
    # R05-FC: тот же причина-текст не повторяется в теле и отдельной сноске.
    if notice and notice.casefold() in " ".join(body.casefold().split()):
        notice = ""
    return headline, body, links, notice


def _trim(text: str, limit: int = _PART_TEXT_MAX_CHARS) -> str:
    """Схлопнуть пробелы и обрезать по лимиту (ТОЛЬКО служебные пометки).

    ASAP-FC-VOICE-01 / A (§5 контракта): обрезка осталась только для
    ``gap_note`` (служебная причина пробела, 120 символов). Авторские
    формулировки тезисов больше не режутся: ``_trim`` вызывается для частей
    с явным лимитом ``None``.
    """
    cleaned = " ".join(str(text or "").split())
    if limit is None or len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit - 1].rstrip() + "…"


def _part_is_substantive(part) -> bool:
    return str((part or {}).get("factual_verdict") or "") in (
        "supported", "refuted", "mixed")


def _technical_statuses(verdict: CheckedVerdict | None) -> list[str]:
    """Технические статусы частей в порядке появления (без повторов)."""
    out: list[str] = []
    for part in ((verdict.parts or ()) if verdict is not None else ()):
        if not isinstance(part, dict):
            continue
        status = str(part.get("status_detail") or "")
        if status in _TECHNICAL_PART_LABELS and status not in out:
            out.append(status)
    return out


def _technical_headline_from_parts(verdict: CheckedVerdict | None) -> str | None:
    """Заголовок «Проверка не завершена: …», если содержательного разбора нет,
    а части упали технически (Reviewer F3).

    FC-04.6/FC-05.1 (corrective 05.11.2026): части, пониженные validator'ом
    (``validator_suppressed``), — не технический отказ: проверка завершилась
    содержательно, и заголовок незавершённой проверки ей не ставится."""
    if verdict is None:
        return None
    if str(verdict.factual_verdict or "") in (
            "supported", "refuted", "mixed"):
        return None
    parts = [p for p in (verdict.parts or ()) if isinstance(p, dict)]
    if any(p.get("validator_suppressed") for p in parts):
        return None
    if any(_part_is_substantive(p) for p in parts):
        return None
    statuses = _technical_statuses(verdict)
    if not statuses:
        return None
    return _TECHNICAL_STATUS_HEADLINE.get(statuses[0])


def _refs_by_id(verdict: CheckedVerdict | None) -> dict:
    if verdict is None or verdict.evidence is None:
        return {}
    return {ref.evidence_id: ref for ref in verdict.evidence.refs if ref.url}


def _publication_kind_by_url(verdict: CheckedVerdict | None) -> dict:
    """FCT-023 (S4 U3): URL → publication_kind из coverage текущего прогона.

    Источник — только уже установленные ClaimEvidence (ось U1); новых
    запросов/классификаций здесь нет. EvidenceRef этой оси не несёт, поэтому
    подпись берётся у claim-покрытия, а не угадывается по тексту.
    """
    out: dict = {}
    if verdict is None:
        return out
    for cov in (getattr(verdict, "claims", ()) or ()):
        for ev in (getattr(cov, "evidence", ()) or ()):
            url = str(getattr(ev, "url", "") or "")
            kind = str(getattr(ev, "publication_kind", "") or "")
            if url and kind in _PUBLICATION_KIND_LABELS \
                    and url not in out:
                out[url] = kind
    return out


def _source_suffix(source_kind: str, publication_kind: str = "") -> str:
    """« — пересказ, пресс-релиз — не прямое доказательство» (S4 U3).

    Подписи не выдумывают ссылок и не меняют роль evidence: публичная
    формулировка формы публикации. Для пресс-релиза/интерпретации рядом
    честная пометка — они не выглядят прямым доказательством.
    """
    source_kind_s = str(source_kind or "")
    publication_kind_s = str(publication_kind or "")
    is_primary = source_kind_s == "primary"
    source_label = _SOURCE_KIND_LABELS.get(source_kind_s, "")
    publication_label = _PUBLICATION_KIND_LABELS.get(
        publication_kind_s, "")
    if publication_label and publication_label == source_label:
        publication_label = ""
    if is_primary and publication_kind_s == "secondary_report":
        # An official primary source cannot be a secondary retelling.
        publication_label = ""
    publication_text = ""
    if publication_label:
        if publication_kind_s in _NON_DIRECT_PUBLICATION_KINDS \
                and not is_primary:
            publication_text = (f"{publication_label} — "
                                f"{_NON_DIRECT_PUBLICATION_NOTE}")
        else:
            # A primary official source is direct evidence even when its
            # publication form is a press release or attributed interpretation;
            # keep the form label but never append a contradictory
            # "not direct proof" note.
            publication_text = publication_label
    if source_label and publication_text:
        if publication_kind_s in _NON_DIRECT_PUBLICATION_KINDS:
            # Parentheses keep a non-direct form note attached to the same
            # source instead of looking like a dangling unlinked source.
            return f" — {source_label} ({publication_text})"
        return f" — {source_label}, {publication_text}"
    if source_label:
        return f" — {source_label}"
    if publication_text:
        return f" — {publication_text}"
    return ""


def _part_bindings(verdict: CheckedVerdict | None) -> list:
    """FC-RENDER (§3.6): (текст части, вердикт части, [EvidenceRef], gap) —
    разбор ключевых утверждений с цитатами, привязанными к каждому.
    Только URL из EvidenceMap текущего прогона (allowlist уже проверен
    сервером в verdict_from_payload).

    P0-FACTCHECK (§3.5): часть без привязки к источнику НЕ выпадает из
    разбора — иначе «неподтверждённая часть» исчезала и общий вердикт
    выглядел полным. Такая часть показывается без ссылок.

    ASAP-FC-EVIDENCE-STYLE-02 §4: ``gap`` — КОНКРЕТНАЯ причина пробела из
    retrieval-слоя (техсбой/нет источников/недоказанное число), чтобы
    публичная фраза отличала их друг от друга.

    ASAP-FC-VOICE-01 / A (§5): предела числа частей больше нет — список
    публикуется только как fallback проверенных данных, когда тела Writer'а
    фактически нет, и терять в нём тезисы нельзя.
    """
    if verdict is None:
        return []
    refs = _refs_by_id(verdict)
    out = []
    seen_texts: set[str] = set()
    text_index: dict[str, int] = {}
    for part in (verdict.parts or ()):
        if not isinstance(part, dict):
            continue
        text = str(part.get("text") or "").strip()
        if not text:
            continue
        part_id = str(part.get("part_id") or "").strip()
        # R05-FC: устойчивый ID части; при его отсутствии — полный
        # нормализованный текст (не первые 100 символов), чтобы два тезиса с
        # одинаковым началом и разными числами не склеивались.
        key = ("id:" + part_id) if part_id else (
            "txt:" + " ".join(text.lower().split()))
        text_key = " ".join(text.casefold().split())
        if key in seen_texts:
            continue
        part_refs = []
        seen_ref_keys: set[str] = set()
        for r in (part.get("evidence_refs") or ()):
            if not (isinstance(r, str) and str(r) in refs):
                continue
            ref = refs[str(r)]
            ref_key = str(getattr(ref, "url", "") or ref.evidence_id)
            if ref_key in seen_ref_keys:
                continue
            seen_ref_keys.add(ref_key)
            part_refs.append(ref)
        seen_texts.add(key)
        if text_key in text_index:
            # same claim text produced under another part id -> deduplicate;
            # enrich the kept row with any newly linked references.
            if part_refs:
                idx = text_index[text_key]
                prev = out[idx]
                merged_refs = list(prev[2])
                for r in part_refs:
                    if all(r.evidence_id != x.evidence_id for x in merged_refs):
                        merged_refs.append(r)
                out[idx] = (prev[0], prev[1], merged_refs, prev[3], prev[4],
                            prev[5], prev[6], prev[7])
            continue
        text_index[text_key] = len(out)
        role = str(part.get("semantic_role") or "").strip().lower()
        if not role and str(part.get("claim_type") or "").strip().lower() == (
                "forecast"):
            role = "forecast"
        out.append((text, str(part.get("factual_verdict") or ""), part_refs,
                    str(part.get("gap_note") or ""),
                    str(part.get("status_detail") or ""),
                    bool(part.get("unverified_media")),
                    str(part.get("media_note") or ""),
                    role))
    return out


def _sources_rows(verdict: CheckedVerdict | None, links, *,
                  bound_urls: set, esc, esc_attr, html_mode: bool,
                  pub_by_url: dict | None = None
                  ) -> list[str]:
    """Строки «Источники:» с ролью каждого источника (FC-RENDER §3.6:
    никаких доменов без объяснения); ссылки, уже привязанные к частям,
    во втором списке не повторяются. FCT-023 (S4 U3): к роли добавляется
    подпись формы публикации из уже установленного evidence."""
    kind_by_url: dict = {}
    if verdict is not None and verdict.evidence is not None:
        for ref in verdict.evidence.refs:
            if ref.url and ref.url not in kind_by_url:
                kind_by_url[ref.url] = str(ref.source_kind or "")
    rows: list[str] = []
    for url in links:
        if url in bound_urls:
            continue
        publication_kind = (pub_by_url or {}).get(url, "")
        label = _safe_host(url) or "источник"
        suffix = _source_suffix(kind_by_url.get(url, ""), publication_kind)
        if html_mode:
            rows.append(f"{len(rows) + 1}. <a href=\"{esc_attr(url)}\">"
                        f"{esc(label)}</a>{esc(suffix)}")
        else:
            rows.append(f"{len(rows) + 1}. {url}{suffix}")
    return rows


def _format_binding_cites(part_refs, pub_by_url, *, esc, esc_attr,
                          html_mode: bool) -> str:
    cites = []
    seen_urls: set[str] = set()
    for ref in part_refs:
        url = str(getattr(ref, "url", "") or "")
        if url in seen_urls:
            continue
        seen_urls.add(url)
        host = _safe_host(url) or "источник"
        suffix = _source_suffix(ref.source_kind,
                                (pub_by_url or {}).get(url, ""))
        if html_mode:
            cites.append(f"<a href=\"{esc_attr(url)}\">{esc(host)}</a>"
                         f"{esc(suffix)}")
        else:
            cites.append(f"{url}{suffix}")
    return ", ".join(cites)


def _binding_line(binding, pub_by_url, *, esc, esc_attr, html_mode: bool,
                  seen_media_notes: set[str], body_flat: str,
                  suppress_urls: set[str] | None = None
                  ) -> tuple[str, set]:
    """Одна строка разбора/вывода с конкретной причиной, медиа-оговоркой и
    ссылкой рядом с утверждением."""
    (text, part_verdict, part_refs, gap_note, status_detail,
     media_unverified, media_note, semantic_role) = binding
    role_label = _NON_FACTUAL_ROLE_LABELS.get(
        str(semantic_role or "").strip().lower())
    technical_label = _TECHNICAL_PART_LABELS.get(status_detail)
    if role_label and not technical_label:
        label = role_label
    else:
        label = technical_label or _PART_LABELS.get(part_verdict)
    shown_refs = [
        ref for ref in part_refs
        if not (getattr(ref, "url", None)
                and getattr(ref, "url", "") in (suppress_urls or set()))]
    suppressed_all = bool(part_refs) and not shown_refs
    cites_text = _format_binding_cites(
        shown_refs, pub_by_url, esc=esc, esc_attr=esc_attr,
        html_mode=html_mode)
    trimmed = _trim(text, None)
    label_part = f" — {esc(label)}" if (label and html_mode) else \
        (f" — {label}" if label else "")
    gap = " ".join(str(gap_note or "").split())
    if (status_detail in _TECHNICAL_PART_LABELS and gap) or role_label:
        gap = ""
    gap_part = (f" ({esc(gap)})" if html_mode else f" ({gap})") \
        if gap else ""
    media_text = media_note or _MEDIA_PART_NOTE
    media_key = " ".join(media_text.lower().split())
    show_media = (bool(media_unverified)
                  and media_key not in seen_media_notes
                  and media_key not in body_flat)
    if show_media:
        seen_media_notes.add(media_key)
    media_part = (f" ({esc(media_text)})" if html_mode
                  else f" ({media_text})") if show_media else ""
    body_line = esc(trimmed) if html_mode else trimmed
    if cites_text:
        line = (f"{body_line}{label_part}{gap_part}{media_part}: "
                f"{cites_text}")
    elif suppressed_all or role_label:
        line = f"{body_line}{label_part}{gap_part}{media_part}"
    else:
        line = (f"{body_line}{label_part}{gap_part}{media_part} "
                f"(проверяемой ссылки нет)")
    urls = {ref.url for ref in part_refs if getattr(ref, "url", None)}
    return "• " + line, urls


def _serialize(presentation: FactcheckPresentation,
               verdict: CheckedVerdict | None, *, html_mode: bool,
               allow_critique: bool = True) -> str:
    """Format ONLY server-verified content by stable IDs.

    No semantic classification, word deletion, negation rewriting or
    lexical sentence->URL binding lives here.  When verified parts/blocks
    exist, the raw Writer draft is not used as a source of facts: HTML and
    plain formats are built from the same accepted content/blocks.
    """
    headline, body, links, notice = _content(presentation, verdict)
    esc = _esc if html_mode else (lambda s: s)
    esc_attr = _esc_attr if html_mode else (lambda s: s)
    blocks: list[str] = []
    block_kinds: list[str] = []

    def _add_block(kind: str, text: str) -> None:
        blocks.append(text)
        block_kinds.append(kind)

    if headline:
        headline = str(headline)
        _add_block("verdict",
                   f"<b>{esc(headline)}</b>" if html_mode else headline)
    body_text = str(body or "").strip()
    if not allow_critique:
        body_text, _had_critique = strip_critique_block(body_text)
        body_text = body_text.strip()
    bindings_all = _part_bindings(verdict)
    pub_by_url = _publication_kind_by_url(verdict)
    refs_by_id = _refs_by_id(verdict or CheckedVerdict(verdict_text="", route=""))
    bound_urls: set[str] = set()
    attached_urls: set[str] = set()
    covered: set[int] = set()
    verified = tuple(
        (getattr(verdict, "verified_blocks", ()) or ())
        or ((verdict.uncertainty or {}).get("verified_blocks")
            if verdict is not None and isinstance(verdict.uncertainty, dict)
            else ()) or ()) if verdict is not None else ()
    if not allow_critique and verified:
        stripped_blocks = []
        for block in verified:
            if not isinstance(block, dict):
                stripped_blocks.append(block)
                continue
            block_body, block_had = strip_critique_block(
                str(block.get("text") or ""))
            if not block_had:
                stripped_blocks.append(block)
                continue
            if not block_body.strip():
                continue
            stripped_blocks.append({**block, "text": block_body.strip()})
        verified = tuple(stripped_blocks)
    part_rows = [p for p in (verdict.parts or ()) if isinstance(p, dict)] \
        if verdict is not None else []
    # Build citations purely from IDs: evidence_id -> EvidenceRef current run.
    def _cites_for_ids(eids, *, sentence=""):
        refs = []
        for eid in eids or ():
            ref = refs_by_id.get(str(eid))
            if ref is not None and ref.url and ref.url not in attached_urls \
                    and ref.url not in sentence:
                refs.append(ref)
        if not refs:
            return "", []
        cites = _format_binding_cites(refs, pub_by_url, esc=esc,
                                      esc_attr=esc_attr, html_mode=html_mode)
        return cites, [r.url for r in refs if r.url]

    # Claim<->evidence allowlist from current-run coverage/parts; renderer
    # never attaches a URL by an unlinked evidence_id or an unbound segment.
    claim_ev_allowed: dict[str, set[str]] = {}
    for part in part_rows:
        pid = str(part.get("claim_id") or part.get("part_id") or "")
        if pid:
            claim_ev_allowed.setdefault(pid, set()).update(
                str(x) for x in (part.get("evidence_refs") or ())
                if isinstance(x, str) and str(x))
    for cov in ((getattr(verdict, "claims", ()) or ())
                if verdict is not None else ()):
        cl = getattr(cov, "claim", None)
        cid = str(getattr(cl, "claim_id", "") or "")
        if cid:
            claim_ev_allowed.setdefault(cid, set()).update(
                str(getattr(e, "evidence_id", "") or "")
                for e in (getattr(cov, "evidence", ()) or ())
                if str(getattr(e, "evidence_id", "") or "")
                and str(getattr(e, "role", "")) in (
                    "supports", "contradicts", "qualifies"))
    if verdict is not None and verified:
        rendered_segments: list[str] = []
        _verified_texts = [
            str((block or {}).get("text") or "") if isinstance(block, dict)
            else str(block or "") for block in verified]
        _restored_texts = None
        if body_text:
            try:
                from services.factcheck_semantics import (
                    restore_segment_whitespace,
                )
                _restored_texts = restore_segment_whitespace(
                    body_text, _verified_texts)
            except Exception:
                _restored_texts = None
        for _bidx, block in enumerate(verified):
            seg_text = (_restored_texts[_bidx] if _restored_texts is not None
                        and _bidx < len(_restored_texts)
                        else str((block or {}).get("text") or ""))
            if not seg_text:
                continue
            cids = [str(x) for x in ((block or {}).get("claim_ids") or ())
                    if str(x) in claim_ev_allowed]
            non_factual = (block or {}).get("non_factual") is True
            raw_claimed_cids = [str(x) for x in
                                ((block or {}).get("claim_ids") or ())]
            if raw_claimed_cids and not cids:
                # foreign/unknown claim ids -> unverified block, omit
                continue
            if not cids and not non_factual:
                # unbound factual block is never published
                continue
            eids = [str(x) for x in ((block or {}).get("evidence_ids") or ())
                    if isinstance(x, str)]
            allowed_ev = set()
            for cid in cids:
                allowed_ev |= claim_ev_allowed.get(cid, set())
            if not cids:
                eids = []
            else:
                eids = [e for e in eids if e in allowed_ev]
            for idx, part in enumerate(part_rows):
                pid = str(part.get("claim_id") or part.get("part_id") or "")
                if pid and pid in cids:
                    covered.add(idx)
            # Block URLs inside verified segment text must be in current-run
            # EvidenceMap registry; foreign URL blocks publication.
            run_urls = {str(r.url) for r in
                        (verdict.evidence.refs if verdict.evidence else ())
                        if getattr(r, "url", None)}
            stripped_urls = [u.rstrip(".,;:!?)]}") for u in
                             re.findall(r"https?://[^\s<>'\"]+", seg_text)]
            if any(u not in run_urls for u in stripped_urls):
                continue
            raw_rendered = esc(seg_text) if html_mode else seg_text
            cites, fresh_urls = _cites_for_ids(eids, sentence=raw_rendered)
            if cites:
                import re as _re
                m_ws = _re.search(r"\s*$", raw_rendered)
                ws = m_ws.group(0) if m_ws else ""
                core = raw_rendered[:len(raw_rendered) - len(ws)] if ws else raw_rendered
                tail = ""
                if core and core[-1] in ".!?…":
                    tail = core[-1]
                    core = core[:-1]
                rendered = f"{core} — {cites}{tail}{ws}"
                attached_urls.update(fresh_urls)
                bound_urls.update(fresh_urls)
            else:
                rendered = raw_rendered
            rendered_segments.append(rendered)
        if rendered_segments:
            _add_block("authorial", "".join(rendered_segments).strip())
        missing: list[str] = []
        media_notes: list[str] = []
        seen_media_notes: set[str] = set()
        body_flat = " ".join(body_text.lower().split())
        blocks_flat = " ".join(" ".join(blocks).lower().split())
        for idx, binding in enumerate(bindings_all):
            part_verdict = str(binding[1] or "")
            must_disclose = (
                part_verdict in ("insufficient_evidence", "mixed")
                or str(binding[4] or "") in ("partial", "source_extract_failed",
                                             "source_unreadable",
                                             "search_not_started"))
            # A verified Writer block already covers this part: do not append
            # a duplicate/contradictory residual bullet for the same claim.
            if idx in covered:
                if binding[5]:
                    media_text = (binding[6] or _MEDIA_PART_NOTE).strip()
                    media_key = " ".join(media_text.lower().split())
                    if (media_key and media_key not in seen_media_notes
                            and media_key not in body_flat
                            and media_key not in blocks_flat
                            and all(media_key not in x.lower()
                                    for x in media_notes)):
                        media_notes.append(media_text)
                        seen_media_notes.add(media_key)
                continue
            line, urls = _binding_line(
                binding, pub_by_url, esc=esc, esc_attr=esc_attr,
                html_mode=html_mode, seen_media_notes=seen_media_notes,
                body_flat=body_flat, suppress_urls=attached_urls)
            if idx not in covered or must_disclose:
                if line not in missing:
                    missing.append(line)
                    bound_urls |= urls
                    attached_urls |= urls
        if media_notes:
            _add_block("deterministic_notice", "\n".join(
                esc(x) if html_mode else x for x in media_notes))
        if missing:
            _add_block("deterministic_status", "\n".join(missing))
    elif verdict is not None and bindings_all:
        # No Writer binding segments: render the server-verified claim parts
        # themselves (never the raw draft text).
        lines: list[str] = []
        seen_media_notes: set[str] = set()
        body_flat = " ".join(body_text.lower().split())
        for binding in bindings_all:
            line, urls = _binding_line(
                binding, pub_by_url, esc=esc, esc_attr=esc_attr,
                html_mode=html_mode, seen_media_notes=seen_media_notes,
                body_flat=body_flat, suppress_urls=attached_urls)
            lines.append(line)
            bound_urls |= urls
            attached_urls |= urls
        if lines:
            _add_block("deterministic_status", "\n".join(lines))
    elif body_text:
        # No structured parts (technical/legacy accepted answer) — pass the
        # already accepted body as plain formatting.
        _add_block("authorial", esc(body_text))
    rows = _sources_rows(verdict, links, bound_urls=bound_urls,
                         esc=esc, esc_attr=esc_attr, html_mode=html_mode,
                         pub_by_url=pub_by_url)
    if rows:
        _add_block("source", SOURCES_HEADING + "\n" + "\n".join(rows))
    if verdict is not None and isinstance(verdict.uncertainty, dict) \
            and verdict.uncertainty.get("writer_verification_rejected"):
        limit_line = str(verdict.uncertainty["writer_verification_rejected"])
        if limit_line.casefold() not in body_text.casefold() and \
                all(limit_line not in b for b in blocks):
            _add_block("deterministic_notice",
                       f"<i>{esc(limit_line)}</i>" if html_mode
                       else limit_line)
    if notice:
        _add_block("deterministic_notice",
                   f"<i>{esc(notice)}</i>" if html_mode else notice)
    if not blocks:
        return ""
    segments = []
    offset = 0
    for kind, block in zip(block_kinds, blocks):
        if segments:
            offset += 2
        segments.append({
            "kind": kind,
            "start": offset,
            "end": offset + len(block),
        })
        offset += len(block)
    full = "\n\n".join(blocks)
    from services.telegram_send import DeliveryText
    return DeliveryText(full, delivery_meta={"segments": segments})


# ── Публичный API ────────────────────────────────────────────────────────────

def render_factcheck(presentation: FactcheckPresentation,
                     verdict: CheckedVerdict | None = None, *,
                     allow_critique: bool = True,
                     ) -> FactcheckPresentation:
    """Детерминированный рендер → НОВАЯ FactcheckPresentation (frozen) с
    ``parse_mode="HTML"``. Структура добавляется, факты не меняются.

    ``allow_critique`` — настройка «Критический разнос» этого чата: она
    больше НЕ форматирует раздел (ASAP-FC-VOICE-01 / A §5); при ``False``
    прежний формат узнаётся и вычищается, чтобы выключенная настройка не
    оставляла в публикации лишний раздел.

    Любой сбой → та же презентация без parse_mode (plain-паритет)."""
    try:
        text = _serialize(presentation, verdict, html_mode=True,
                          allow_critique=allow_critique)
        return dataclasses.replace(presentation, text=text,
                                   parse_mode=FACTCHECK_PARSE_MODE)
    except Exception:
        logger.warning("[factcheck_v2] renderer html failed — same content plain",
                       exc_info=True)
        try:
            plain_text = _serialize(presentation, verdict, html_mode=False,
                                    allow_critique=allow_critique)
            return dataclasses.replace(presentation, text=plain_text,
                                       parse_mode=None)
        except Exception:
            logger.warning("[factcheck_v2] renderer plain failed", exc_info=True)
            # Both HTML and plain construction of the SAME accepted content
            # failed: honest technical failure; never a partial/raw draft.
            raise RuntimeError(
                "factcheck renderer failed for accepted content")


def render_plain(presentation: FactcheckPresentation,
                 verdict: CheckedVerdict | None = None, *,
                 allow_critique: bool = True,
                 ) -> FactcheckPresentation:
    """Plain-деградация (06E.6): та же контент-модель без разметки."""
    return dataclasses.replace(
        presentation,
        text=_serialize(presentation, verdict, html_mode=False,
                        allow_critique=allow_critique),
        parse_mode=None)


# ── Entity-safe нарезка ──────────────────────────────────────────────────────

def _split_long_line(line: str, limit: int) -> list[str]:
    """Строка длиннее лимита → куски без разрыва HTML-тегов/ссылок.

    Ссылка ``<a ...>...</a>`` и прочие теги рассматриваются как неделимые
    токены: длинная строка Writer'а с inline-ссылкой не ломает разметку
    между чанками.
    """
    tokens = re.findall(r"<a\b[^>]*>.*?</a>|<[^>]+>|\S+|\s+", line)
    out: list[str] = []
    cur = ""
    for token in tokens:
        if token.isspace():
            if cur:
                cur += " "
            continue
        cand = cur + token if cur else token
        if len(cand) > limit and cur:
            out.append(cur.rstrip())
            cur = token
        else:
            cur = cand
    if cur.rstrip():
        out.append(cur.rstrip())
    return out or [line[:limit]]


def split_entity_safe(text: str, limit: int = _CHUNK_LIMIT) -> list[str]:
    """Нарезка готовой разметки на части ≤ limit по СТРОКАМ: теги renderer'а
    никогда не пересекают границу строки, поэтому каждая часть — валидный
    HTML сама по себе (entities/Unicode не рвутся). Пустые строки на
    границах частей срезаются."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current: list[str] = []
    size = 0

    def _flush() -> None:
        nonlocal current, size
        while current and not current[0]:
            current.pop(0)
        while current and not current[-1]:
            current.pop()
        if current:
            chunks.append("\n".join(current))
        current, size = [], 0

    for line in str(text).split("\n"):
        pieces = [line] if len(line) <= limit else _split_long_line(line,
                                                                    limit)
        for piece in pieces:
            add = len(piece) + (1 if current else 0)
            if size + add > limit and current:
                _flush()
                add = len(piece)
            current.append(piece)
            size += add
    _flush()
    return chunks or [text[:limit]]


# ── Доставка (через СУЩЕСТВУЮЩИЙ send_chunked_reply) ────────────────────────

def _plain_fallback_payload(chunk: str, chunk_meta: dict | None):
    """Visible-text fallback payload with delivery segments re-projected from
    the HTML chunk metadata onto the exact visible text offsets."""
    from services.telegram_send import DeliveryText
    text = visible_text(chunk)
    if not chunk_meta:
        return text
    segments = chunk_meta.get("segments")
    out_meta = {k: v for k, v in dict(chunk_meta).items()
                if k != "segments"}
    if not isinstance(segments, (list, tuple)):
        return DeliveryText(text, delivery_meta=out_meta)
    markup = str(chunk or "")
    raw_visible = html.unescape(_TAG_RE.sub("", markup))
    stripped = raw_visible.strip()
    left_trim = len(raw_visible) - len(raw_visible.lstrip())

    def _map_pos(pos: int) -> int:
        try:
            clipped = max(0, min(int(pos), len(markup)))
        except (TypeError, ValueError):
            return 0
        prefix_visible = html.unescape(
            _TAG_RE.sub("", markup[:clipped]))
        return max(0, min(len(stripped),
                          len(prefix_visible) - left_trim))

    projected = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        start = _map_pos(seg.get("start", 0))
        end = _map_pos(seg.get("end", 0))
        if end > start:
            projected.append({
                "kind": str(seg.get("kind") or "authorial"),
                "start": start,
                "end": end,
            })
    out_meta["segments"] = projected
    return DeliveryText(text, delivery_meta=out_meta)


async def deliver_factcheck(bot, chat_id: int,
                            presentation: FactcheckPresentation, *,
                            reply_to_message_id: int | None = None
                            ) -> int | None:
    """Доставка презентации: СУЩЕСТВУЮЩИЙ ``send_chunked_reply`` (общая
    функция НЕ меняется). С HTML — pre-split entity-safe чанков, reply
    только у первой части; TelegramBadRequest парсинга → деградирует
    ТОЛЬКО сломанный чанк (в plain), остальные идут как есть.

    UR-23.4: возвращает message_id ПЕРВОЙ фактически доставленной части
    (или None — не доставлено ничего) — для durable ledger по реальному id.
    Сама доставка байт-в-байт прежняя."""
    from services.telegram_send import (
        DeliveryText, delivery_meta_of, slice_delivery_meta,
    )
    full_text = str(presentation.text or "")
    full_meta = delivery_meta_of(presentation.text)
    if not presentation.parse_mode:
        return await send_chunked_reply(bot, chat_id, presentation.text,
                                        reply_to_message_id)
    rid = reply_to_message_id
    first_id: int | None = None
    search_pos = 0
    for chunk in split_entity_safe(presentation.text, _CHUNK_LIMIT):
        if full_meta:
            found = full_text.find(chunk, search_pos)
            if found < 0:
                found = search_pos
            chunk_meta = slice_delivery_meta(
                full_meta, found, found + len(chunk))
            search_pos = found + len(chunk)
            payload = DeliveryText(chunk, delivery_meta=chunk_meta)
        else:
            payload = chunk
        try:
            part_id = await send_chunked_reply(bot, chat_id, payload, rid,
                                               parse_mode=presentation.parse_mode)
        except TelegramBadRequest:
            logger.warning("[factcheck_v2] HTML chunk failed — plain "
                           "degradation | chat=%s", chat_id, exc_info=True)
            fallback_payload = _plain_fallback_payload(
                chunk, chunk_meta if full_meta else None)
            part_id = await send_chunked_reply(
                bot, chat_id, fallback_payload, rid)
        if first_id is None:
            first_id = part_id
        rid = None
    return first_id
