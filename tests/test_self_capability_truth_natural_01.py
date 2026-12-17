"""SELF-CAPABILITY-TRUTH-NATURAL-01 — unified natural self-capability truth.

The block is a read-only projection of the existing canonical registries
(shop product metadata + effective catalog, moderation action registry,
canonical addressee support, capabilities registry and the current_state vote
summary).  No parallel hand-written capability table is introduced and no
authorial prompt/Personality Core/tone is changed.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from services import addressee_resolution as addressees
from services import direct_capabilities as dc
from services import self_capability_truth as sct
from services import shop_moderation_intent as moderation
from services.shop_catalog import ProductKey
from services.shop_vote_integrity import VOTE_OPTIONS
from tests.support.shop_catalog_factory import test_catalog


def _catalog_values():
    return {
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.enabled": True,
        "shop.products.personality.price_xtr": 40,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.enabled": True,
        "shop.products.task.price_xtr": 0,
        "shop.products.moderation.enabled": True,
        "shop.moderation.actions.mute.pricing_mode": "free",
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": 75,
        "shop.moderation.actions.temp_ban.pricing_mode": "free",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "free",
        "shop.moderation.actions.media_restrict.pricing_mode": "free",
        "shop.moderation.actions.unmute.pricing_mode": "fixed",
        "shop.moderation.actions.unmute.price_xtr": 10,
        "shop.moderation.actions.unban.pricing_mode": "fixed",
        "shop.moderation.actions.unban.price_xtr": 10,
        "shop.moderation.actions.delete_message.pricing_mode": "fixed",
        "shop.moderation.actions.delete_message.price_xtr": 10,
        "shop.moderation.actions.media_allow.pricing_mode": "fixed",
        "shop.moderation.actions.media_allow.price_xtr": 10,
        "shop.products.avatar.pricing_mode": "fixed",
        "shop.products.avatar.enabled": False,
        "shop.products.avatar.price_xtr": 80,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.enabled": True,
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.price_xtr": 20,
        "shop.products.image_generation.pack_size": 3,
    }


def _catalog(values=None):
    return test_catalog(values if values is not None else _catalog_values(),
                        chat_id=-1001234567890, migration_state="applied")


def _block(**kwargs):
    kwargs.setdefault("active_tool_names", (
        "execute_web_search", "get_current_state", "shop_service_request",
        "fact_check", "generate_image",
    ))
    kwargs.setdefault("active_votes", ())
    kwargs.setdefault("votes_source", "ok")
    kwargs.setdefault("catalog", _catalog())
    return sct.render_block(**kwargs)


def test_block_is_canonical_natural_invocation_not_menu_or_admin_path():
    text = _block()
    assert sct.TAG_OPEN in text and sct.TAG_CLOSE in text
    assert "Обычное сообщение прямо в этот чат" in text
    assert "/shop — лишь необязательная дополнительная витрина магазина" in text
    assert "отдельные меню, команды и обращение к администратору не нужны" in text
    assert "не выдумывай меню, команды, права, цены, сроки или способы" in text
    # Moderation explanation comes from canonical product metadata.
    assert "бот, кикни @username" in text
    assert "предложу запустить голосование" in text
    # Canonical identity support: username preferred, reply/name/alias valid.
    assert addressees.NATURAL_TARGET_HELP in text
    assert "указать @username" in text
    assert "ответ на его сообщение" in text
    assert "известный алиас" in text


def test_moderation_actions_are_one_shot_aware_with_live_prices():
    text = _block()
    assert "Кик — разово, без срока — 75 ★." in text
    # Other actions derive their price/availability from the same catalog.
    assert "Мут — нужен срок/бессрочно — Бесплатно." in text
    assert ("Удалить одно сообщение — разово, без срока — нужен ответ на "
            "сообщение или ссылка t.me — 10 ★.") in text


def test_moderation_disabled_and_missing_actions_are_honest():
    values = _catalog_values()
    values["shop.moderation.actions.kick.enabled"] = False
    values.pop("shop.moderation.actions.unmute.pricing_mode")
    values.pop("shop.moderation.actions.unmute.price_xtr")
    text = _block(catalog=_catalog(values))
    assert "Недоступно сейчас:" in text
    unavailable = text.split("Недоступно сейчас:", 1)[1]
    assert "Кик" in unavailable
    assert "Снять мут" in unavailable


def test_other_products_use_actual_prices_scope_and_availability():
    text = _block()
    assert "Переписать личность:" in text and "доступно: 40 ★" in text
    assert "Дать поручение:" in text and "доступно бесплатно" in text
    assert "Личность через голосование:" in text and "доступно: 150 ★" in text
    assert "Сменить аватар:" in text and "сейчас недоступно" in text
    assert "Область: во всех чатах" in text
    assert ("Сгенерировать изображение:" in text
            and "Сгенерировать картинку можно обычным сообщением" in text
            and "пакет 3 генераций — 20 ★" in text)
    # Active and unavailable chat capabilities are both visible and honest.
    assert "Обычным сообщением доступно:" in text
    assert "поиск в интернете" in text
    assert "остальные возможности сейчас недоступны" in text


def test_generation_module_gate_marks_package_unavailable():
    text = sct.render_block(
        active_tool_names=("shop_service_request",),
        active_votes=(), votes_source="ok", catalog=_catalog(),
        module_gates={"image_generation": False})
    generation = next(line for line in text.splitlines()
                      if line.startswith("Сгенерировать изображение:"))
    assert "сейчас недоступно" in generation
    assert "пакет 3 генераций" not in generation


def test_active_vote_vs_new_vote_uses_actual_state():
    vote = SimpleNamespace(vote_id="v1", kind="moderation", state="open",
                           question="Кикнуть @leha?", closes_at=10_000)
    existing = _block(active_votes=(vote,), votes_source="ok")
    assert "уже идут голосования: «Кикнуть @leha?»" in existing
    assert "прямо в его опросе (варианты " in existing
    assert " / ".join(f"«{option}»" for option in VOTE_OPTIONS) in existing
    assert "Новое голосование" in existing

    none = _block(active_votes=(), votes_source="ok")
    assert "Активных голосований сейчас нет." in none
    assert "Новое голосование" in none
    assert "уже идут голосования" not in none

    unknown = _block(active_votes=None, votes_source="unavailable")
    assert "наличие активных голосований сейчас недоступно" in unknown
    assert "не утверждай, что голосований нет" in unknown


def test_truth_is_projection_of_existing_registries(monkeypatch):
    original = moderation.MODERATION_CAPABILITIES[moderation.CAP_KICK]
    changed = moderation.ModerationCapability(
        key=original.key, title="Проверочный кик",
        description="Проверочное описание действия.",
        needs_target_user=original.needs_target_user,
        needs_duration=original.needs_duration,
        needs_reply_message=original.needs_reply_message,
    )
    monkeypatch.setitem(moderation.MODERATION_CAPABILITIES,
                        moderation.CAP_KICK, changed)
    monkeypatch.setitem(dc.CAPABILITY_LABELS, "web_search",
                        "проверочный поиск")
    monkeypatch.setattr(addressees, "NATURAL_TARGET_HELP",
                        "Проверочная подсказка об участнике.")
    text = _block()
    assert "Проверочный кик — разово, без срока — 75 ★." in text
    assert "проверочный поиск" in text
    assert "Проверочная подсказка об участнике." in text


def test_product_status_follows_canonical_catalog_mutations():
    values = _catalog_values()
    values["shop.products.personality.payment_mode"] = "free"
    values["shop.products.task.enabled"] = False
    text = _block(catalog=_catalog(values))
    personality = next(line for line in text.splitlines()
                       if line.startswith("Переписать личность:"))
    task = next(line for line in text.splitlines()
                if line.startswith("Дать поручение:"))
    assert "доступно бесплатно" in personality
    assert "сейчас недоступно" in task
    # The canonical catalog remains the single price source.
    cat = _catalog(values)
    assert cat.effective(ProductKey.PERSONALITY).price_xtr == 0
    assert cat.effective(ProductKey.TASK).enabled is False


@pytest.mark.asyncio
async def test_context_block_resolves_existing_panel_service_catalog(monkeypatch):
    cat = _catalog()

    class _Service:
        async def catalog_for(self, chat_id):
            return cat

    monkeypatch.setattr("handlers.shop_panel.get_shop_panel_service",
                        lambda: _Service())
    text = await sct.context_block(
        chat_id=-1001234567890,
        active_tool_names=("shop_service_request",),
        active_votes=(),
        votes_source="ok")
    assert sct.TAG_OPEN in text
    assert "Кик — разово, без срока — 75 ★." in text
    assert "доступно: 40 ★" in text


@pytest.mark.asyncio
async def test_direct_turn_gives_l1_and_writer_same_truth_and_active_vote(
        monkeypatch, tmp_path):
    from services import shop_votes
    from services.database import DatabaseService
    from tests.test_asap7_direct_l1 import _FakeLLM, _drive, _plan_json
    from tests.test_direct_chat import CHAT_ID

    db = DatabaseService(str(tmp_path / "capability-truth.db"))
    await db.initialize()
    await db.db.execute(shop_votes.SHOP_VOTES_DDL)
    now = int(time.time())
    await db.db.execute(
        "INSERT INTO shop_votes (vote_id, kind, order_id, grant_id, chat_id, "
        "scope_key, buyer_user_id, revision, state, intent_json, question, "
        "closes_at, created_at, updated_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("v-open-truth", "moderation", "o-truth", "g-truth", CHAT_ID,
         "chat:%d" % CHAT_ID, 7, 1, shop_votes.VOTE_OPEN, "{}",
         "Кикнуть @leha?", now + 600, now - 10, now - 10))
    await db.db.commit()

    try:
        llm = _FakeLLM(l1=_plan_json(), l2="ответ")
        svc, react, bot, msg, user = _drive(
            monkeypatch, "Бот, как проголосовать за кик Лехи?", llm=llm)
        svc.db = db
        await svc.handle(bot, msg, user)

        l1_text = "".join(str(m.get("content"))
                          for m in llm.last_messages("l1_planner"))
        assert "«Кикнуть @leha?»" in l1_text
        # The full truth block is Writer context data, not a duplicate large
        # L1-context instruction: the planner keeps its real window budget.
        assert sct.TAG_OPEN not in l1_text

        writer_messages = llm.last_messages("l2_writer")
        writer_system = "\n".join(
            str(m.get("content")) for m in writer_messages
            if m.get("role") == "system")
        writer_all = "\n".join(str(m.get("content"))
                               for m in writer_messages)
        assert sct.TAG_OPEN in writer_system
        assert "бот, кикни @username" in writer_system
        assert "<Current_State>" in writer_system
        assert "«Кикнуть @leha?»" in writer_all
    finally:
        await db.close()
