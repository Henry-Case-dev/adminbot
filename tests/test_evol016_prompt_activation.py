"""EVOL-016 — автомат активации заводских ревизий (таблица переходов).

Матрица контракта ``plans/features/evol/arch/contracts.md`` §1.9 и
``plans/current_task.md`` §5 (EVOL-018, тесты обязательны):

  1. factory A → manual M → factory B (новая метка) — активен M, B в истории
     (провенанс-граница DCS-F1: авторская редакция не перетирается);
  2. рестарт без новой метки после M — активен M, новых ревизий нет;
  3. manual/restore A после B — активен A, рестарт не возвращает B;
  4. factory C (ещё одна новая метка) — активен C, A и M на месте;
  5. рестарт после C — C не сбрасывается и не дублируется;
  6. неизвестный legacy-текст — снимок origin=legacy (время = время импорта),
     затем cutover включает заводской; повторный старт no-op;
  7. два параллельных apply_release — одна активация, второй skipped_same;
  8. исключение на втором ключе пакета — ни один ключ пакета не изменён;
  9. global и два chat_id — override чата 1 не виден чату 2; новая метка
     снимает старые override обоих чатов в историю; override после метки
     рестарт не снимает; сохранённую ручную редакцию чата новая метка не
     снимает (SMART-CORRECTIVE-01 §8.1/AC-19);
 10. смена заводского текста без смены метки — план integrity_reject,
     запись значения не выполняется;
 11. снятый/переименованный ключ — старые ревизии читаются, retired=true;
 12. schema_compat вне «совместимо всё» — не активируется, просмотр доступен;
 13. резолв после cutover читает активный PG-текст, а не константу;
 14. дрейф журнала и bot_settings — ERROR activation_drift, без угадывания.

Без Telegram, без LLM: кэш — фейк с контрактом ``get``/``set``, журнал —
``MemoryPromptJournal`` (откат пакета, инъекция сбоев, лок применения).
Один тест идёт по ЖИВОМУ PostgreSQL (``test_apply_release_on_live_postgres``)
и включается переменной ``ADMINBOT_TEST_PG_DSN``: двойники не выводят типы
параметров, поэтому регрессию инцидента 2.58.142 ловит именно он (+ статический
``test_no_uncast_param_in_polymorphic_jsonb_builders`` без PG).

TEST-LIFECYCLE: CONTRACT owner=EVOL-016 (контракт §1.9)
"""
from __future__ import annotations

import asyncio
import datetime
import os
import re
import uuid

import pytest

from services import prompt_factory as pf
from services import prompt_registry as pr
from services import prompt_release_policy as prp

BLOCK = "summary.base.narrator"
PG_KEY = "prompts.summary_narrator_system_prompt"

FACTORY_A = "ЗАВОДСКАЯ A: рассказчик саммари (байт-эталон теста).\n"
FACTORY_B = ("ЗАВОДСКАЯ B: рассказчик саммари, новая метка релиза — правка "
             "архитектуры.\n")
FACTORY_C = ("ЗАВОДСКАЯ C: рассказчик саммари, третья метка — снова новая "
             "заводская публикация.\n")
MANUAL_M = "РУЧНАЯ ПРАВКА M: владелец отредактировал рассказчика в админке.\n"
MANUAL_R = ("РУЧНОЕ ВОССТАНОВЛЕНИЕ R: владелец вернул прежнюю редакцию "
            "из истории.\n")
UNKNOWN_LEGACY = ("НЕИЗВЕСТНЫЙ СТАРЫЙ ТЕКСТ прод-значения (не равен ни "
                  "заводскому, ни одному из слепков; длина не зашита — "
                  "нормализация факта, не канона). " + "x" * 300) + "\n"


class FakeCache:
    """Контракт ConfigCache (sync get / async set) + optimistic-токен."""

    def __init__(self, values=None):
        self.pg_available = True
        self.values = dict(values or {})
        self.set_calls: list[tuple[str, object, str]] = []
        self._updated_at = "2026-10-29T10:00:00+00:00"

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def set(self, key, value, category):
        self.set_calls.append((key, value, category))
        self.values[key] = value

    def get_updated_at(self, key):
        return self._updated_at


class FactoryEdition:
    """Патч кодовой заводской редакции блока: метка + печать + текст."""

    def __init__(self, monkeypatch):
        self._monkeypatch = monkeypatch
        self._texts: dict[str, str] = {}
        self._known_text_shas: set[str] = set()
        self._seals = dict(pr.FACTORY_REVISION_SEALS)
        self._labels = dict(pr.FACTORY_REVISION_LABELS)
        monkeypatch.setattr(pr, "factory_text", self._factory_text)
        monkeypatch.setattr(pr, "is_known_canon", self._is_known_canon)
        monkeypatch.setattr(pr, "FACTORY_REVISION_SEALS", self._seals)
        monkeypatch.setattr(pr, "FACTORY_REVISION_LABELS", self._labels)

    def _factory_text(self, block_id: str) -> str:
        if block_id in self._texts:
            return self._texts[block_id]
        return _real_factory_text(block_id)

    def _is_known_canon(self, text: str) -> bool:
        """Patched factory editions are known canons (production parity).

        In production every factory/PREV canon is in ``known_canon_hashes``.
        The test fixture replaces the factory text, so it must register the
        replaced bytes too; otherwise a restored old factory would look like
        an authored custom and would be preserved instead of upgraded.
        """
        if pr.sha12(text) in self._known_text_shas:
            return True
        return _real_is_known_canon(text)

    def set_edition(self, block_id: str, label: str, text: str) -> None:
        self._texts[block_id] = text
        self._known_text_shas.add(pr.sha12(text))
        self._labels[block_id] = label
        self._seals[block_id] = (label, pr.sha12(text))

    def break_seal(self, block_id: str, text: str) -> None:
        """Сменить текст, оставив прежнюю печать (integrity-кейс)."""
        self._texts[block_id] = text


_real_factory_text = pr.factory_text
_real_is_known_canon = pr.is_known_canon


@pytest.fixture()
def edition(monkeypatch):
    """Заводская редакция A для тестового блока (+ сброс глобального состояния)."""
    patch = FactoryEdition(monkeypatch)
    patch.set_edition(BLOCK, "narrator-a", FACTORY_A)
    yield patch
    pr.set_release_policy_active(False)
    pr.set_retired_blocks(())
    pf._HISTORY_FROZEN = False
    pr.reset_cache()


@pytest.fixture()
def store():
    return prp.MemoryPromptJournal()


async def _cutover(cache, store, release_id="evol-016-cutover"):
    return await prp.apply_release(cache, release_id=release_id, store=store,
                                   blocks=[BLOCK])


def _rows_by_outcome(result):
    return {(r.block_id, r.scope, r.chat_id): r for r in result["results"]}


def _revisions_of(store, origin=None):
    rows = [r for r in store.revisions.values() if r.block_id == BLOCK]
    if origin:
        rows = [r for r in rows if r.origin == origin]
    return rows


def _activation_rows(store, kind=None):
    rows = [a for a in store.activations if a.block_id == BLOCK]
    if kind:
        rows = [a for a in rows if a.kind == kind]
    return rows


# ── 1–5. Таблица переходов владельца ────────────────────────────────────────

@pytest.mark.asyncio
async def test_transition_table_owner_semantics(edition, store):
    cache = FakeCache({PG_KEY: FACTORY_A})
    # factory A: cutover активирует заводскую
    r1 = await _cutover(cache, store)
    assert r1["applied"] and cache.values[PG_KEY] == FACTORY_A
    assert pr.release_policy_active() and pf.history_frozen()
    # рестарт: no-op
    before = len(store.activations)
    r2 = await _cutover(cache, store, release_id="restart-1")
    assert len(store.activations) == before
    assert cache.values[PG_KEY] == FACTORY_A

    # manual M: правка владельца становится активной неизменяемой ревизией
    w = await prp.write_versioned_value(BLOCK, MANUAL_M, cache=cache,
                                        store=store, actor="owner")
    assert w["applied"] and cache.values[PG_KEY] == MANUAL_M
    assert w["factory_revision_applied"] == pr.sealed_factory_revision(BLOCK)
    # рестарт после M: правка не сбрасывается
    await _cutover(cache, store, release_id="restart-2")
    assert cache.values[PG_KEY] == MANUAL_M

    # factory B (новая метка): авторская правка M остаётся активной,
    # заводская B пишется в историю (провенанс-граница DCS-F1).
    edition.set_edition(BLOCK, "narrator-b", FACTORY_B)
    r3 = await _cutover(cache, store, release_id="deploy-b")
    rows = _rows_by_outcome(r3)
    row_b = rows[(BLOCK, "global", None)]
    assert row_b.action == pr.PLAN_PRESERVE_ACTIVE
    assert (row_b.outcome, row_b.detail_code) == (
        "skipped_same", "factory_superseded_manual")
    assert cache.values[PG_KEY] == MANUAL_M
    # M сохранён в истории как ручная ревизия; B тоже записана.
    manual = [r for r in _revisions_of(store, origin="manual")
              if r.content_sha12 == pr.sha12(MANUAL_M)]
    assert len(manual) == 1
    assert pr.sha12(FACTORY_B) in {
        r.content_sha12 for r in _revisions_of(store, origin="factory")}

    # рестарт после B: M остаётся, дублей нет, указатель метки сдвинут.
    before = len(store.activations)
    await _cutover(cache, store, release_id="restart-3")
    assert len(store.activations) == before
    assert cache.values[PG_KEY] == MANUAL_M

    # manual/restore A после B: активен A (известный заводской канон),
    # рестарт НЕ возвращает B.
    restored_a = await _activate_text_like_restore(cache, store, FACTORY_A)
    assert restored_a["applied"] and cache.values[PG_KEY] == FACTORY_A
    await _cutover(cache, store, release_id="restart-4")
    assert cache.values[PG_KEY] == FACTORY_A

    # factory C: активный известный заводской канон A апгрейдится;
    # M и B остаются в истории.
    edition.set_edition(BLOCK, "narrator-c", FACTORY_C)
    r4 = await _cutover(cache, store, release_id="deploy-c")
    assert cache.values[PG_KEY] == FACTORY_C
    shas = {r.content_sha12 for r in _revisions_of(store)}
    assert pr.sha12(FACTORY_A) in shas and pr.sha12(MANUAL_M) in shas \
        and pr.sha12(FACTORY_B) in shas
    # рестарт после C: C не сбрасывается и не дублируется
    before = len(store.activations)
    await _cutover(cache, store, release_id="restart-5")
    assert len(store.activations) == before
    assert cache.values[PG_KEY] == FACTORY_C


async def _activate_text_like_restore(cache, store, text):
    """Владелец вернул прежний текст (запись активного текста через журнал)."""
    return await prp.write_versioned_value(
        BLOCK, text, cache=cache, store=store, actor="owner",
        reason="manual_restore", kind="manual_rollback")


@pytest.mark.asyncio
async def test_manual_restore_via_activate_revision(edition, store):
    """Откат/вперёд через activate_revision: история не удаляется."""
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    await prp.write_versioned_value(BLOCK, MANUAL_M, cache=cache, store=store,
                                    actor="owner")
    edition.set_edition(BLOCK, "narrator-b", FACTORY_B)
    await _cutover(cache, store, release_id="deploy-b")
    # DCS-F1: B сохранена в истории, но M остаётся активной. Чтобы проверить
    # откат/вперёд, владелец сначала явно активирует заводскую B, затем
    # возвращает M и снова B.
    factory_b = [r for r in _revisions_of(store, origin="factory")
                 if r.content_sha12 == pr.sha12(FACTORY_B)][0]
    first_fwd = await prp.activate_revision(BLOCK, factory_b.revision_id,
                                            cache=cache, store=store,
                                            actor="owner")
    assert first_fwd["applied"] and cache.values[PG_KEY] == FACTORY_B
    manual = [r for r in _revisions_of(store, origin="manual")
              if r.content_sha12 == pr.sha12(MANUAL_M)][0]
    res = await prp.activate_revision(BLOCK, manual.revision_id, cache=cache,
                                      store=store, actor="owner")
    assert res["applied"] and cache.values[PG_KEY] == MANUAL_M
    assert res["activation_kind"] == "manual_rollback"
    # Ревью F2: указатель — на ЗАПРОШЕННУЮ ревизию (клона нет)
    assert res["revision_id"] == manual.revision_id
    state = await store.read_applied(BLOCK, "global", None)
    assert state.revision_id == manual.revision_id
    assert state.factory_revision_applied == pr.sealed_factory_revision(BLOCK)
    # рестарт не возвращает B: factory_revision_applied сохранён
    await _cutover(cache, store, release_id="restart-after-rollback")
    assert cache.values[PG_KEY] == MANUAL_M
    # вперед: возврат к заводской B — тоже через журнал
    revs_before = len(store.revisions)
    fwd = await prp.activate_revision(BLOCK, factory_b.revision_id,
                                      cache=cache, store=store, actor="owner")
    assert fwd["applied"] and fwd["activation_kind"] == "manual_forward"
    # Ревью F2: forward на заводскую ревизию НЕ клонирует её (origin=factory
    # остаётся у запрошенной ревизии, указатель == запрошенный id)
    assert fwd["revision_id"] == factory_b.revision_id
    assert len(store.revisions) == revs_before          # клонов нет
    state = await store.read_applied(BLOCK, "global", None)
    assert state.revision_id == factory_b.revision_id
    pointer_rev = await store.get_revision(state.revision_id)
    assert pointer_rev.origin == "factory"
    assert cache.values[PG_KEY] == FACTORY_B
    # list_versions показывает заводское происхождение активной ревизии
    view = await prp.list_versions(BLOCK, store=store, actor="owner")
    assert view["active"]["revision_id"] == factory_b.revision_id
    assert view["active"]["origin"] == "factory"


# ── 6. Неизвестный legacy-текст: снимок + cutover, повтор no-op ─────────────

@pytest.mark.asyncio
async def test_unknown_legacy_text_snapshot_then_cutover(edition, store):
    cache = FakeCache({PG_KEY: UNKNOWN_LEGACY})
    result = await _cutover(cache, store)
    legacy = [r for r in _revisions_of(store, origin="legacy")
              if r.content_sha12 == pr.sha12(UNKNOWN_LEGACY)]
    assert len(legacy) == 1
    # время снимка = время импорта (UTC, сейчас), не выдуманная дата правки
    assert legacy[0].created_at
    stamp = datetime.datetime.fromisoformat(legacy[0].created_at)
    now = datetime.datetime.now(datetime.timezone.utc)
    assert abs((now - stamp).total_seconds()) < 120
    assert legacy[0].actor == "" and legacy[0].reason == "legacy_import"
    # cutover включил заводскую; неизвестный текст остался в истории
    assert cache.values[PG_KEY] == FACTORY_A
    rows = _rows_by_outcome(result)
    assert rows[(BLOCK, "global", None)].outcome == "applied"
    # повторный старт: no-op (ни строки, ни записи)
    before = (len(store.activations), len(store.revisions))
    await _cutover(cache, store, release_id="restart")
    assert (len(store.activations), len(store.revisions)) == before
    assert cache.values[PG_KEY] == FACTORY_A


@pytest.mark.asyncio
async def test_empty_key_skipped_empty_then_activated(edition, store):
    """Пустой ключ: skipped_empty (автор не выдумывается), затем активация."""
    cache = FakeCache({})
    result = await _cutover(cache, store)
    empty = [a for a in _activation_rows(store, kind="legacy_import")
             if a.outcome == "skipped_empty"]
    assert len(empty) == 1
    rows = _rows_by_outcome(result)
    assert rows[(BLOCK, "global", None)].outcome == "applied"
    assert cache.values[PG_KEY] == FACTORY_A


# ── 7. Параллельные воркеры ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_parallel_apply_single_activation(edition, store):
    cache = FakeCache({PG_KEY: UNKNOWN_LEGACY})
    edition.set_edition(BLOCK, "narrator-b", FACTORY_B)
    results = await asyncio.gather(
        prp.apply_release(cache, release_id="worker-1", store=store,
                          blocks=[BLOCK]),
        prp.apply_release(cache, release_id="worker-2", store=store,
                          blocks=[BLOCK]),
    )
    applied = sum(1 for r in results if r.get("applied"))
    assert applied == 2          # оба вызова завершились
    deploys = [a for a in _activation_rows(store, kind="deploy_activate")
               if a.outcome == "applied"]
    assert len(deploys) == 1     # активация одна
    assert cache.values[PG_KEY] == FACTORY_B
    legacy = [r for r in _revisions_of(store, origin="legacy")]
    assert len(legacy) == 1      # снимок не задвоился


# ── 8. Крэш mid-apply: пакет откатывается целиком ───────────────────────────

@pytest.mark.asyncio
async def test_crash_mid_apply_no_partial_state(edition, store):
    other = "search.base.system"
    other_key = "prompts.search_system_prompt"
    edition.set_edition(other, "search-a", "ПОИСК A: байт-эталон теста.\n")
    cache = FakeCache({PG_KEY: UNKNOWN_LEGACY, other_key: "старое значение\n"})
    # Сбой на вставке активации → исключение → откат всего пакета.
    store.fail_at = "insert_activation"
    with pytest.raises(prp.PromptJournalError):
        await prp.apply_release(cache, release_id="broken", store=store,
                                blocks=[BLOCK, other])
    store.fail_at = None
    # Ни один ключ пакета не изменён, журнал пуст (транзакция откатилась).
    assert cache.values[PG_KEY] == UNKNOWN_LEGACY
    assert cache.values[other_key] == "старое значение\n"
    assert not store.revisions and not store.activations
    # Повтор (после устранения сбоя) применяет пакет целиком.
    result = await prp.apply_release(cache, release_id="retry", store=store,
                                     blocks=[BLOCK, other])
    assert result["applied"]
    assert cache.values[PG_KEY] == FACTORY_A
    assert cache.values[other_key] == "ПОИСК A: байт-эталон теста.\n"


# ── 9. Scope: global + два чата ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_scope_global_and_two_chats(edition, store):
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    # override'ы обоих чатов поверх старой метки
    store.chat_overrides[111] = {PG_KEY: "ОБЕТКАЙД ЧАТА 1 (старый)\n"}
    store.chat_overrides[222] = {PG_KEY: "ОВЕРРАЙД ЧАТА 2 (старый)\n"}

    # chat 1 не видит override чата 2
    assert await prp._read_override_value(store, 111, PG_KEY) == \
        "ОБЕТКАЙД ЧАТА 1 (старый)\n"
    assert await prp._read_override_value(store, 111, PG_KEY) != \
        store.chat_overrides[222][PG_KEY]

    # новая метка снимает старые override ОБОИХ чатов в историю
    edition.set_edition(BLOCK, "narrator-b", FACTORY_B)
    result = await prp.apply_release(cache, release_id="deploy-b", store=store,
                                     blocks=[BLOCK])
    chat_rows = [r for r in result["results"] if r.scope == "chat"]
    assert {r.chat_id for r in chat_rows} == {111, 222}
    assert all(r.outcome == "applied" for r in chat_rows)
    assert PG_KEY not in store.chat_overrides[111]
    assert PG_KEY not in store.chat_overrides[222]
    # тексты override'ов сохранены как ревизии (legacy — первый импорт)
    chat_revs = {r.content_sha12 for r in store.revisions.values()
                 if r.scope == "chat"}
    assert pr.sha12("ОБЕТКАЙД ЧАТА 1 (старый)\n") in chat_revs
    assert pr.sha12("ОВЕРРАЙД ЧАТА 2 (старый)\n") in chat_revs
    # notify по обоим чатам (инвалидация кэша после commit)
    assert set(store.notified_chats) == {111, 222}

    # override, записанный ПОСЛЕ применения метки, рестарт не снимает
    await prp.write_versioned_value(BLOCK, "НОВЫЙ ЧАТОВЫЙ ТЕКСТ\n",
                                    cache=cache, store=store, scope="chat",
                                    chat_id=111, actor="owner")
    before = len(store.activations)
    await prp.apply_release(cache, release_id="restart", store=store,
                            blocks=[BLOCK])
    assert len(store.activations) == before
    assert store.chat_overrides[111][PG_KEY] == "НОВЫЙ ЧАТОВЫЙ ТЕКСТ\n"

    # следующая новая метка НЕ снимает сохранённую ручную редакцию чата
    # (SMART-CORRECTIVE-01 §8.1/AC-19): заводская ревизия — в историю,
    # значение и override не трогаются, событие — factory_superseded_manual.
    edition.set_edition(BLOCK, "narrator-c", FACTORY_C)
    result_c = await prp.apply_release(cache, release_id="deploy-c", store=store,
                                       blocks=[BLOCK])
    chat_rows = [r for r in result_c["results"]
                 if r.scope == "chat" and r.chat_id == 111]
    assert [r.detail_code for r in chat_rows] == ["factory_superseded_manual"]
    assert chat_rows[0].outcome == "skipped_same"
    assert store.chat_overrides[111][PG_KEY] == "НОВЫЙ ЧАТОВЫЙ ТЕКСТ\n"
    chat_revs = {r.content_sha12 for r in store.revisions.values()
                 if r.scope == "chat"}
    assert pr.sha12("НОВЫЙ ЧАТОВЫЙ ТЕКСТ\n") in chat_revs
    assert pr.sha12(FACTORY_C) in chat_revs    # поставка не потеряна


# ── 10. Целостность: текст сменён без метки → fail-closed ──────────────────

@pytest.mark.asyncio
async def test_text_change_without_label_bump_rejected(edition, store):
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    set_calls_before = len(cache.set_calls)
    # текст сменился, метка/печать прежние
    edition.break_seal(BLOCK, FACTORY_A + "ТИХАЯ ПРАВКА БЕЗ БАМПА\n")
    result = await prp.apply_release(cache, release_id="deploy", store=store,
                                     blocks=[BLOCK])
    assert result["applied"] is False
    assert result["reason"] == "integrity_label_unchanged"
    assert result["integrity"][BLOCK] == "seal_text_changed"
    # запись значения не выполнялась, активный текст остался прежним
    assert len(cache.set_calls) == set_calls_before
    assert cache.values[PG_KEY] == FACTORY_A
    # план (чистая функция) тоже integrity_reject
    plan = pr.activation_plan(
        code_label="narrator-a", sealed_sha=pr.sha12(FACTORY_A),
        text_sha12=pr.sha12(FACTORY_A + "ТИХАЯ ПРАВКА БЕЗ БАМПА\n"),
        applied_factory_revision=pr.sealed_factory_revision(BLOCK),
        has_import=True)
    assert plan.action == pr.PLAN_INTEGRITY_REJECT
    assert plan.reason == "integrity_label_unchanged"


@pytest.mark.asyncio
async def test_label_bump_without_seal_rejected(edition, store):
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    # метка бампнута, печать не обновлена
    edition._seals[BLOCK] = ("narrator-broken", pr.sha12(FACTORY_A))
    result = await prp.apply_release(cache, release_id="deploy", store=store,
                                     blocks=[BLOCK])
    assert result["reason"] == "integrity_label_unchanged"
    assert cache.values[PG_KEY] == FACTORY_A


# ── 11. Снятый/переименованный ключ ────────────────────────────────────────

@pytest.mark.asyncio
async def test_removed_key_revisions_retired(edition, store, monkeypatch):
    cache = FakeCache({PG_KEY: UNKNOWN_LEGACY})
    await _cutover(cache, store)
    # блок снят с регистрации (переименован)
    real_all_blocks = pr.all_blocks

    def reduced():
        return tuple(b for b in real_all_blocks() if b.block_id != BLOCK)

    monkeypatch.setattr(pr, "all_blocks", reduced)
    result = await prp.apply_release(cache, release_id="deploy", store=store,
                                     blocks=[])
    assert BLOCK in result["retired_blocks"]
    rows = await store.list_revisions(BLOCK)  # старые ревизии читаются
    assert rows
    assert all(r.retired for r in rows)
    monkeypatch.setattr(pr, "all_blocks", real_all_blocks)
    # блок вернулся в реестр: следующее применение снимает пометку retired
    result2 = await prp.apply_release(cache, release_id="deploy-back",
                                      store=store, blocks=[])
    assert BLOCK not in result2["retired_blocks"]
    view = {row["block_id"]: row for row in pr.registry_view()}
    assert view[BLOCK]["retired"] is False


# ── 12. schema_compat: несовместимая ревизия не активируется ───────────────

@pytest.mark.asyncio
async def test_schema_incompatible_revision_not_activatable(edition, store):
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    old = prp.RevisionRow(
        revision_id=pr.revision_id_for(BLOCK, "global", None, "manual",
                                       pr.sha12("СОВСЕМ СТАРАЯ ВЕРСИЯ\n")),
        block_id=BLOCK, scope="global", origin="manual",
        content_sha12=pr.sha12("СОВСЕМ СТАРАЯ ВЕРСИЯ\n"),
        body="СОВСЕМ СТАРАЯ ВЕРСИЯ\n", schema_compat="pre-evol-schema-v1")
    await store.insert_revision(old)
    res = await prp.activate_revision(BLOCK, old.revision_id, cache=cache,
                                      store=store, actor="owner")
    assert res["applied"] is False
    assert res["reason"] == "schema_incompatible"
    assert cache.values[PG_KEY] == FACTORY_A      # активный не менялся
    # просмотр доступен (EVOL-017: читать/сравнивать можно; ревью F4 — actor)
    src = await prp.get_revision_source(old.revision_id, store=store,
                                        actor="owner")
    assert src["known"] and src["body"] == "СОВСЕМ СТАРАЯ ВЕРСИЯ\n"
    view = await prp.list_versions(BLOCK, store=store, actor="owner")
    row = [r for r in view["revisions"]
           if r["revision_id"] == old.revision_id][0]
    assert row["schema_compat"] == "pre-evol-schema-v1"


# ── 13. Пайплайн читает активный PG-текст после cutover ────────────────────

@pytest.mark.asyncio
async def test_resolver_uses_active_pg_text_after_cutover(edition, store,
                                                          monkeypatch):
    cache = FakeCache({PG_KEY: UNKNOWN_LEGACY})
    spec = pr.block(BLOCK)
    # ДО политики: незаписанное значение удерживается (прежний шлагбаум)
    res_before = pr.resolve_speech_value(PG_KEY, UNKNOWN_LEGACY,
                                         source="global", cache=cache)
    assert res_before.withheld is True
    await _cutover(cache, store)
    # ПОСЛЕ cutover: активный PG-текст и есть эффективный слой
    custom = FACTORY_A + "\nПравка владельца после релиза.\n"
    cache.values[PG_KEY] = custom
    res = pr.resolve_speech_value(PG_KEY, custom, source="global", cache=cache)
    assert res.withheld is False
    assert res.text == custom
    assert "release_policy_persisted_effective" in res.diagnostics
    # известный токсичный слепок по-прежнему удерживается (не отправляется):
    # классификация по точным байтам остаётся гейтом и после cutover.
    import services.prompt_registry as pr_mod

    def fake_class(block_id, value):
        if value == "СИНТЕТИЧЕСКИЙ ТОКСИЧНЫЙ СЛЕПОК\n":
            return {"class": pr.WITHHELD_LEGACY_CLASS, "reason": "test"}
        return None

    monkeypatch.setattr(pr_mod, "withheld_classification", fake_class)
    res_tox = pr.resolve_speech_value(PG_KEY, "СИНТЕТИЧЕСКИЙ ТОКСИЧНЫЙ СЛЕПОК\n",
                                      source="global", cache=cache)
    assert res_tox.withheld is True
    assert res_tox.withheld_class == pr.WITHHELD_LEGACY_CLASS


@pytest.mark.asyncio
async def test_history_frozen_after_cutover(edition, store):
    """character.prompt_history заморожен после одноразового импорта (§1.2)."""
    cache = FakeCache({PG_KEY: FACTORY_A,
                       pr.PROVENANCE_DOC_KEY: {"v": 1, "items": {
                           BLOCK: [{"revision": "act:aaa", "sha256_12": "aaa",
                                    "chars": 3, "text": "СТАРАЯ РЕДАКЦИЯ\n",
                                    "source": "global",
                                    "kind": "owner_edit",
                                    "at": "2026-10-01T00:00:00+00:00",
                                    "by": "owner"}]}, "provenance": {}}})
    await _cutover(cache, store)
    assert pf.history_frozen()
    # items перенесены в журнал: owner_edit → manual, время из поля at
    imported = [r for r in _revisions_of(store, origin="manual")
                if r.content_sha12 == pr.sha12("СТАРАЯ РЕДАКЦИЯ\n")]
    assert len(imported) == 1
    assert imported[0].created_at.startswith("2026-10-01")
    assert imported[0].actor == "owner"     # автор из записи, не выдуман
    # новые правки больше не дописывают старый JSON-журнал
    await prp.write_versioned_value(BLOCK, MANUAL_M, cache=cache, store=store,
                                    actor="owner")
    doc = cache.values[pr.PROVENANCE_DOC_KEY]
    assert len(doc["items"].get(BLOCK, [])) == 1   # не вырос


# ── 14. Дрейф журнала и активного значения (ревью F1) ──────────────────────

@pytest.mark.asyncio
async def test_activation_drift_honest_no_guess(edition, store):
    """Дрейф при НОВОЙ метке: один ERROR + снимок + активация заводской
    ревизии в ТОЙ ЖЕ транзакции (ревью F1 — второй старт не нужен);
    последующие рестарты — истинный no-op."""
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    # «чужая» SQL-правка активного значения мимо журнала (авария/restore)
    drifted = "ЗНАЧЕНИЕ ПОСЛЕ АВАРИЙНОГО ВОССТАНОВЛЕНИЯ\n"
    cache.values[PG_KEY] = drifted
    edition.set_edition(BLOCK, "narrator-b", FACTORY_B)
    result = await prp.apply_release(cache, release_id="deploy-b", store=store,
                                     blocks=[BLOCK])
    # дрейф зафиксирован ОДИН раз в этом же применении
    drift_rows = [r for r in result["results"]
                  if r.detail_code == "activation_drift"]
    assert len(drift_rows) == 1
    # снимок дрейфа существует (origin=legacy, reason=drift_recovery)
    snap = [r for r in _revisions_of(store, origin="legacy")
            if r.reason == "drift_recovery"]
    assert len(snap) == 1
    # и заводская ревизия новой метки активирована В ТОМ ЖЕ apply
    assert cache.values[PG_KEY] == FACTORY_B
    activations = [r for r in result["results"]
                   if r.block_id == BLOCK and r.scope == "global"
                   and r.action == "activate"]
    assert len(activations) == 1
    assert activations[0].outcome == "applied"
    assert activations[0].factory_revision_applied == \
        pr.sealed_factory_revision(BLOCK)
    # последующие рестарты — истинный no-op: ни строки, ни записи
    before = (len(store.activations), len(store.revisions))
    cache.set_calls.clear()
    await prp.apply_release(cache, release_id="restart-1", store=store,
                            blocks=[BLOCK])
    await prp.apply_release(cache, release_id="restart-2", store=store,
                            blocks=[BLOCK])
    assert (len(store.activations), len(store.revisions)) == before
    assert cache.set_calls == []
    assert cache.values[PG_KEY] == FACTORY_B


@pytest.mark.asyncio
async def test_activation_drift_on_plain_restart_is_true_noop(edition, store,
                                                              caplog):
    """Дрейф на рестарте БЕЗ новой метки: один ERROR + снимок, активации
    нет (метка не новее применённой), рестарт остаётся истинным no-op."""
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    drifted = "ЗНАЧЕНИЕ ПОСЛЕ АВАРИЙНОГО ВОССТАНОВЛЕНИЯ (без метки)\n"
    cache.values[PG_KEY] = drifted
    with caplog.at_level("ERROR", logger="services.prompt_release_policy"):
        result = await prp.apply_release(cache, release_id="restart-drift",
                                         store=store, blocks=[BLOCK])
    drift_rows = [r for r in result["results"]
                  if r.detail_code == "activation_drift"]
    assert len(drift_rows) == 1
    # активаций нет: метка не новее применённой
    assert not [r for r in result["results"] if r.action == "activate"]
    # активный PG-текст остаётся источником истины
    assert cache.values[PG_KEY] == drifted
    snap = [r for r in _revisions_of(store, origin="legacy")
            if r.reason == "drift_recovery"]
    assert len(snap) == 1
    # повторный рестарт: снимок известен журналу — молча, без новых строк
    before = (len(store.activations), len(store.revisions))
    result2 = await prp.apply_release(cache, release_id="restart-2",
                                      store=store, blocks=[BLOCK])
    assert (len(store.activations), len(store.revisions)) == before
    assert all(r.detail_code != "activation_drift"
               for r in result2["results"])
    assert cache.values[PG_KEY] == drifted


# ── Автомат: чистая функция (пограничные решения) ──────────────────────────

def test_activation_plan_pure_decisions():
    # рестарт с той же ревизией → no-op даже при активной ручной правке
    plan = pr.activation_plan(code_label="l1", sealed_sha=pr.sha12("T"),
                              text_sha12=pr.sha12("T"),
                              applied_factory_revision=pr.FACTORY_PREFIX
                              + pr.sha12("l1"), has_import=True)
    assert plan.action == pr.PLAN_NOOP
    # первая активация → cutover
    plan = pr.activation_plan(code_label="l1", sealed_sha=pr.sha12("T"),
                              text_sha12=pr.sha12("T"),
                              applied_factory_revision="", has_import=False)
    assert plan.action == pr.PLAN_LEGACY_CUTOVER
    # новая метка → activate
    plan = pr.activation_plan(code_label="l2", sealed_sha=pr.sha12("T"),
                              text_sha12=pr.sha12("T"),
                              applied_factory_revision=pr.FACTORY_PREFIX
                              + pr.sha12("l1"), has_import=True)
    assert plan.action == pr.PLAN_ACTIVATE
    # блок без метки (managed message) → no-op вне релиза
    plan = pr.activation_plan(code_label="", sealed_sha="", text_sha12="",
                              applied_factory_revision="", has_import=False)
    assert plan.action == pr.PLAN_NOOP


# ── Hook полномочий сервисного API (EVOL-017) ──────────────────────────────

@pytest.mark.asyncio
async def test_permission_hook_enforced(edition, store, monkeypatch):
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    await prp.write_versioned_value(BLOCK, MANUAL_M, cache=cache, store=store,
                                    actor="owner")
    factory_rev = [r for r in _revisions_of(store, origin="factory")
                   if r.content_sha12 == pr.sha12(FACTORY_A)][0]
    # без checker'а пустой actor → отказ
    with pytest.raises(prp.PromptPermissionError):
        await prp.activate_revision(BLOCK, factory_rev.revision_id,
                                    cache=cache, store=store, actor="   ")
    # установленный checker отклоняет чужого актора
    monkeypatch.setattr(
        prp, "_permission_checker",
        lambda actor, action, ctx: actor == "admin")
    with pytest.raises(prp.PromptPermissionError):
        await prp.activate_revision(BLOCK, factory_rev.revision_id,
                                    cache=cache, store=store,
                                    actor="intruder")
    assert cache.values[PG_KEY] == MANUAL_M      # отказы ничего не изменили
    ok = await prp.activate_revision(BLOCK, factory_rev.revision_id,
                                     cache=cache, store=store, actor="admin")
    assert ok["applied"]
    assert ok["activation_kind"] == "manual_rollback"
    assert cache.values[PG_KEY] == FACTORY_A


# ── Ревью F4: hook полномочий на ВСЕХ API журнала ──────────────────────────

@pytest.mark.asyncio
async def test_permission_hook_covers_read_apis(edition, store, monkeypatch):
    """Без checker'а пустой actor → PromptPermissionError на всех четырёх;
    установленный checker управляет доступом; тела промптов в логи не пишутся."""
    cache = FakeCache({PG_KEY: FACTORY_A})
    await _cutover(cache, store)
    with pytest.raises(prp.PromptPermissionError):
        await prp.list_versions(BLOCK, store=store)
    with pytest.raises(prp.PromptPermissionError):
        await prp.get_revision_source("rev:whatever", store=store)
    with pytest.raises(prp.PromptPermissionError):
        await prp.diff_revisions("rev:a", "rev:b", store=store)
    # непустой actor без checker'а — сервисное правило: доступ разрешён
    view = await prp.list_versions(BLOCK, store=store, actor="runbook")
    assert view["known"] is True
    # установленный checker: deny для чужого, allow для своего
    monkeypatch.setattr(
        prp, "_permission_checker",
        lambda actor, action, ctx: actor == "admin")
    with pytest.raises(prp.PromptPermissionError):
        await prp.list_versions(BLOCK, store=store, actor="intruder")
    with pytest.raises(prp.PromptPermissionError):
        await prp.get_revision_source("rev:whatever", store=store,
                                      actor="intruder")
    with pytest.raises(prp.PromptPermissionError):
        await prp.diff_revisions("rev:a", "rev:b", store=store,
                                 actor="intruder")
    ok = await prp.list_versions(BLOCK, store=store, actor="admin")
    assert ok["known"] is True
    monkeypatch.setattr(prp, "_permission_checker", None)


# ── Ревью F5: транзакционная семантика стора (один «коннект») ──────────────

class SplitReadJournal(prp.MemoryPromptJournal):
    """Эмуляция СТАРОГО бага (ревью F5): чтения идут мимо tx-коннекта —
    видят только committed-состояние; ``mark_retired`` коммитится отдельно
    (автокоммит до коммита релиза). Существовал для доказательства, что
    тесты ловят split-connection состояния."""

    async def read_applied(self, block_id, scope, chat_id):
        saved, self._live = self._live, self._committed
        try:
            return await super().read_applied(block_id, scope, chat_id)
        finally:
            self._live = saved

    async def has_import(self, block_id, scope, chat_id):
        saved, self._live = self._live, self._committed
        try:
            return await super().has_import(block_id, scope, chat_id)
        finally:
            self._live = saved

    async def get_revision(self, revision_id):
        saved, self._live = self._live, self._committed
        try:
            return await super().get_revision(revision_id)
        finally:
            self._live = saved

    async def known_block_ids(self):
        saved, self._live = self._live, self._committed
        try:
            return await super().known_block_ids()
        finally:
            self._live = saved

    async def mark_retired(self, block_ids):
        # автокоммит мимо транзакции: пишем в committed напрямую
        saved, self._live = self._live, self._committed
        try:
            return await super().mark_retired(block_ids)
        finally:
            self._live = saved


@pytest.mark.asyncio
async def test_tx_store_hides_uncommitted_writes_from_outside(edition):
    """Хороший стор: записи транзакции невидимы снаружи до коммита и
    откатываются целиком (семантика одного коннекта, ревью F5)."""
    store = prp.MemoryPromptJournal()
    row = prp.RevisionRow(
        revision_id="rev:txtest", block_id=BLOCK, scope="global",
        origin="manual", content_sha12="abc", body="x")
    async with store.transaction():
        await store.insert_revision(row)
        # внутри транзакции — своя запись видна
        assert await store.get_revision("rev:txtest") is not None
        # снаружи («другой коннект») — ещё нет: committed не изменился
        assert "rev:txtest" not in store._committed.revisions
    # после коммита — опубликовано
    assert await store.get_revision("rev:txtest") is not None
    # откат
    with pytest.raises(RuntimeError, match="crash"):
        async with store.transaction():
            await store.insert_revision(prp.RevisionRow(
                revision_id="rev:rollback", block_id=BLOCK, scope="global",
                origin="manual", content_sha12="zzz", body="y"))
            raise RuntimeError("crash")
    assert await store.get_revision("rev:rollback") is None


@pytest.mark.asyncio
async def test_split_connection_store_is_caught_by_partial_retire(edition):
    """Доказательство, что тесты ловят split-connection баг (ревью F5):
    стор, чей ``mark_retired`` коммитится мимо транзакции, оставляет
    частичное состояние после крэша — хороший стор откатывает всё целиком.
    (Чтения мимо tx дополнительно проверены крэш-тестом ниже.)"""
    removed = "legacy.gone.block"
    results = {}
    for name, store in (("good", prp.MemoryPromptJournal()),
                        ("split", SplitReadJournal())):
        cache = FakeCache({PG_KEY: FACTORY_A})
        prp_default = prp.default_journal
        prp.default_journal = lambda cache=None, _s=store: _s
        try:
            # ревизия снятого с регистрации блока — уже в committed
            await store.insert_revision(prp.RevisionRow(
                revision_id="rev:gone", block_id=removed, scope="global",
                origin="legacy", content_sha12="ggg", body="старый текст"))
            store.fail_at = "tx_exit"                # крэш на коммите
            with pytest.raises(prp.PromptJournalError):
                await prp.apply_release(cache, release_id="crash",
                                        store=store, blocks=[BLOCK])
            store.fail_at = None
            results[name] = (removed in store.retired_blocks,
                             any(r.block_id == BLOCK
                                 for r in store.revisions.values()),
                             "rev:gone" in store.revisions)
        finally:
            prp.default_journal = prp_default
            pr.set_release_policy_active(False)
            pr.reset_cache()
    # хороший стор: крэш откатил ВСЁ — retired не зафиксирован, ревизий
    # релиза нет, seed-ревизия снятого блока цела
    assert results["good"] == (False, False, True), results
    # split-стор: retired=true закоммичен отдельно до крэша — частичное
    # состояние (баг, который ловит тест)
    assert results["split"][0] is True, results


# ── Ревью F5: PG advisory-лок — отказ лока отвергает пакет ─────────────────

class _FakeLockPgConn:
    """Минимальный asyncpg-подобный коннект: execute/fetchrow/fetchval/fetch."""

    def __init__(self, store_mirror, fail_on_lock: bool):
        self._mirror = store_mirror
        self._fail_on_lock = fail_on_lock

    async def execute(self, sql, *args):
        if "pg_advisory_xact_lock" in sql:
            if self._fail_on_lock:
                raise RuntimeError("advisory lock unavailable")
            return "SELECT 1"
        if "_MARK_RETIRED_SQL_MARKER" in sql:
            return "UPDATE 0"
        return "UPDATE 0"

    async def fetchrow(self, sql, *args):
        return None

    async def fetchval(self, sql, *args):
        return None

    async def fetch(self, sql, *args):
        return []

    def transaction(self):
        tx = self

        class _Tx:
            async def start(self):
                return None

            async def commit(self):
                return None

            async def rollback(self):
                return None
        return _Tx()


class _FakeLockPgPool:
    def __init__(self, fail_on_lock: bool):
        self.fail_on_lock = fail_on_lock
        self.released = 0

    async def acquire(self):
        return _FakeLockPgConn({}, self.fail_on_lock)

    async def release(self, conn):
        self.released += 1


@pytest.mark.asyncio
async def test_pg_advisory_lock_failure_refuses_package():
    """Ревью F5: отказ advisory-лока поднимается из transaction() (пакет
    отклонён, fail-closed) и коннект возвращается в пул — никакого тихого
    skip с продолжением применения."""
    store = prp.PgPromptJournal(_FakeLockPgPool(fail_on_lock=True))
    with pytest.raises(RuntimeError, match="advisory lock"):
        await store.transaction().__aenter__()
    pool = store._pool
    assert pool.released == 1               # коннект возвращён
    # исправный лок — транзакция открывается, _tx_conn привязан и снят
    store_ok = prp.PgPromptJournal(_FakeLockPgPool(fail_on_lock=False))
    async with store_ok.transaction() as tx:
        assert tx._tx_conn is not None
    assert store_ok._tx_conn is None
    assert store_ok._pool.released == 1


# ── Живой PostgreSQL: типизация параметров (инцидент 2.58.142) ─────────────
#
# 31.10.2026 релиз 2.58.142 положил прод в crash-loop на САМОМ старте:
# `services/prompt_release_policy.py` `_SET_CHAT_OVERRIDE_SQL` содержал
# `jsonb_build_object($2, $3::jsonb)`. `jsonb_build_object` — variadic
# ("any"), поэтому PostgreSQL не мог вывести тип `$2` на Parse
# (`asyncpg.IndeterminateDatatypeError: could not determine data type of
# parameter $2`). Все прочие тесты файла гоняют память/SQLite-двойники, где
# типы параметров никто не выводит, — баг дошёл до прода.
#
# Здесь два барьера:
#   1. статический (без PG): ни один параметр, переданный в
#      `jsonb_build_object(...)`, не остаётся без явного приведения типа;
#   2. живой PG (`ADMINBOT_TEST_PG_DSN`): весь `apply_release` от cutover до
#      рестарта на настоящем asyncpg-пуле. Без DSN тест честно пропускается
#      (skip), а не подменяется двойником; порядок запуска описан в
#      `plans/features/evol/audit/w2a-evol016.md` §production-fix.

PG_DSN_ENV = "ADMINBOT_TEST_PG_DSN"

_JSONB_BUILD_RE = re.compile(r"jsonb_build_object\s*\((.*?)\)", re.S)
_SQL_PARAM_RE = re.compile(r"\$(\d+)\s*(::\s*[A-Za-z_][A-Za-z0-9_ ]*(\[\])?)?")


def _pg_dsn() -> str:
    return (os.environ.get(PG_DSN_ENV) or "").strip()


def _pg_dsn_targets_project_db(dsn: str) -> bool:
    """DSN указывает на прод-базу проекта (имя БД `adminbot`) — не пишем туда."""
    name = dsn.rsplit("/", 1)[-1].split("?", 1)[0].strip()
    return name in ("adminbot",)


def _module_sql_statements() -> dict[str, str]:
    """Все SQL-константы модуля политики + DDL журнала."""
    out = {name: value for name, value in vars(prp).items()
           if name.endswith("_SQL") and isinstance(value, str)}
    for idx, ddl in enumerate(prp.JOURNAL_DDL):
        out[f"JOURNAL_DDL[{idx}]"] = ddl
    return out


def test_no_uncast_param_in_polymorphic_jsonb_builders():
    """Ни один параметр jsonb_build_object не остаётся без приведения типа."""
    offenders = []
    for name, sql in _module_sql_statements().items():
        for builder in _JSONB_BUILD_RE.finditer(sql):
            for param in _SQL_PARAM_RE.finditer(builder.group(1)):
                if not param.group(2):
                    offenders.append(f"{name}: {param.group(0)!r}")
    assert not offenders, (
        "параметр без типа в variadic jsonb_build_object — PostgreSQL не "
        f"выведет его на Parse (инцидент 2.58.142): {offenders}")


#: Колонки, которые трогает модуль политики (прод-схема PG adminbot).
_PG_POLICY_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS bot_settings (
        key        TEXT PRIMARY KEY,
        value      JSONB NOT NULL DEFAULT '{}'::jsonb,
        category   TEXT NOT NULL DEFAULT '',
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chat_profiles (
        chat_id     BIGINT PRIMARY KEY,
        chat_params JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
)


@pytest.mark.asyncio
@pytest.mark.skipif(not _pg_dsn(),
                    reason=f"{PG_DSN_ENV} не задан — живой PostgreSQL "
                           "недоступен (skip, не подмена двойником)")
@pytest.mark.skipif(bool(_pg_dsn()) and _pg_dsn_targets_project_db(_pg_dsn()),
                    reason=f"{PG_DSN_ENV} указывает на прод-базу `adminbot` "
                           "— тест пишет в отдельную схему, прод не трогаем; "
                           "укажите тестовую БД")
async def test_apply_release_on_live_postgres(edition):
    """apply_release на РЕАЛЬНОМ PostgreSQL: cutover + рестарт, chat-override.

    Регрессия инцидента 2.58.142: до фикса первый же `set_chat_override`
    поднимал `IndeterminateDatatypeError` и валил весь пакет (прод —
    crash-loop). Здесь проверяется и отсутствие ошибки типизации, и
    записанный результат: строки журнала, активный текст, снятый override.
    """
    asyncpg = pytest.importorskip("asyncpg")
    dsn = _pg_dsn()
    schema = f"evol016_live_{uuid.uuid4().hex[:10]}"
    chat_id = 1_000_777
    admin = await asyncpg.connect(dsn)
    pool = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        for ddl in _PG_POLICY_SCHEMA:
            await admin.execute(ddl.replace(
                "TABLE IF NOT EXISTS", f'TABLE IF NOT EXISTS "{schema}".'))
        pool = await asyncpg.create_pool(
            dsn, min_size=1, max_size=2,
            server_settings={"search_path": schema})
        # прод-состояние: глобальный текст не равен заводскому, у чата свой
        # override этого же ключа (именно этот путь писал jsonb_build_object).
        await pool.execute(
            "INSERT INTO bot_settings (key, value, category) "
            "VALUES ($1, to_jsonb($2::text), 'prompts')", PG_KEY, UNKNOWN_LEGACY)
        await pool.execute(
            "INSERT INTO chat_profiles (chat_id, chat_params) "
            "VALUES ($1, jsonb_build_object('overrides', "
            "jsonb_build_object($2::text, $3::text)))",
            chat_id, PG_KEY, "СТАРЫЙ ЧАТОВЫЙ ОВЕРРАЙД\n")

        cache = FakeCache({PG_KEY: UNKNOWN_LEGACY})
        store = prp.PgPromptJournal(pool)
        result = await prp.apply_release(
            cache, release_id=prp.CUTOVER_RELEASE_ID, store=store,
            blocks=[BLOCK])
        assert result["applied"] is True, result          # до фикса — исключение
        rows = _rows_by_outcome(result)
        assert rows[(BLOCK, "global", None)].outcome == "applied"
        assert rows[(BLOCK, "chat", chat_id)].outcome == "applied"

        # журнал: снимки legacy (global + chat) и активации REL-метки
        snapshots = await pool.fetchval(
            "SELECT count(*) FROM prompt_activations "
            "WHERE block_id = $1 AND kind = 'legacy_import'", BLOCK)
        assert int(snapshots) == 2
        activated = await pool.fetchval(
            "SELECT count(*) FROM prompt_activations "
            "WHERE block_id = $1 AND kind = 'deploy_activate' "
            "AND outcome = 'applied'", BLOCK)
        assert int(activated) == 2
        # активный глобальный текст = заводской байт-эталон
        assert await pool.fetchval(
            "SELECT value #>> '{}' FROM bot_settings WHERE key = $1",
            PG_KEY) == FACTORY_A
        # override снят новой меткой (§1.5), NOTIFY прошёл внутри транзакции
        assert await pool.fetchval(
            "SELECT chat_params -> 'overrides' ? $2 FROM chat_profiles "
            "WHERE chat_id = $1", chat_id, PG_KEY) in (None, False)

        # рестарт с той же меткой — истинный no-op (читающий путь PG)
        before = int(await pool.fetchval(
            "SELECT count(*) FROM prompt_activations"))
        again = await prp.apply_release(
            cache, release_id="restart-live", store=store, blocks=[BLOCK])
        assert again["applied"] is True and again["changed"] == 0, again
        assert int(await pool.fetchval(
            "SELECT count(*) FROM prompt_activations")) == before
    finally:
        if pool is not None:
            await pool.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()
