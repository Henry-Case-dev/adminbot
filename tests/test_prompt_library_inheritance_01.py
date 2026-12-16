"""PROMPT-LIBRARY-INHERITANCE-CHECKUP-01 — наследование версий промптов.

Поведенческий контракт библиотеки промптов:

* у чата с локальным переопределением действует собственная версия, а
  «Наследовать глобальную версию» сохраняет её в существующей истории,
  снимает override журнальным путём (chat_inherit_reset) и переключает чат
  на настоящее наследование global (не копию текста);
* история хранит собственную версию, факт перехода к наследованию и
  восстановление версии; восстановленная локальная версия становится
  действующим override чата и не меняет global;
* последующие изменения global автоматически видны наследующему чату;
  разные чаты независимы; состояние сохраняется после переоткрытия/рестарта;
* конкурентное редактирование даёт 409 без частичной записи;
* механизм общий для всех поддерживаемых чатовых промптов, не только чекапа.

TEST-LIFECYCLE: CONTRACT owner=2026-12-15-prompt-library-inheritance-checkup
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services import chat_params
from services import hot_config
from services import param_catalog as pc
from services import prompt_factory as pf
from services import prompt_readback
from services import prompt_registry as pr
from services import prompt_release_policy as prp
from services.config_cache import ConfigCache
from tests.test_evol016_prompt_activation import FactoryEdition
from tests.test_webapp_api import ADMIN_ID, _FakeConn, _FakePg, _hdr
from web.api import routes as routes_mod
from web.app import create_app

BLOCK = "summary.base.narrator"
KEY = "prompts.summary_narrator_system_prompt"
CHAT_A = -1009101
CHAT_B = -1009102

FACTORY_A = "ЗАВОДСКАЯ A: рассказчик саммари (наследование).\n"
GLOBAL_1 = "ГЛОБАЛЬНАЯ 1: рассказчик для всех чатов.\n"
GLOBAL_2 = "ГЛОБАЛЬНАЯ 2: обновлённая глобальная версия.\n"
LOCAL_A = "ЛОКАЛЬНАЯ A: собственная версия чата A.\n"
LOCAL_A_2 = "ЛОКАЛЬНАЯ A2: вторая версия чата A.\n"
LOCAL_B = "ЛОКАЛЬНАЯ B: собственная версия чата B.\n"


class _ChatPgConn(_FakeConn):
    """PG-двойник с профилями нескольких чатов и живым optimistic-токеном."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.profiles: dict[int, dict] = {}
        self._ts = 0
        self._settings = {}
        for row in list(self._settings_rows):
            self._settings[row["key"]] = dict(row)

    def ensure_profile(self, chat_id: int) -> dict:
        if int(chat_id) not in self.profiles:
            self.profiles[int(chat_id)] = {
                "overrides": {}, "meta": {}, "gates": {}, "keys": {},
                "perm_overrides": {}, "v": 1,
                "updated_at": "2026-12-15T00:00:00+00:00",
            }
        return self.profiles[int(chat_id)]

    def _bump(self, profile: dict) -> str:
        self._ts += 1
        profile["updated_at"] = f"2026-12-15T00:00:{self._ts:02d}+00:00"
        return profile["updated_at"]

    def _profile_row(self, chat_id: int):
        profile = self.profiles.get(int(chat_id))
        if profile is None:
            return None
        chat_params_json = {k: v for k, v in profile.items()
                            if k != "updated_at"}
        return {"chat_id": int(chat_id), "updated_at": profile["updated_at"],
                "chat_params": json.dumps(chat_params_json),
                "gates_opt_in": False}

    async def execute(self, sql, *args):
        self.queries.append((sql, tuple(args)))
        low = " ".join(sql.lower().split())
        if "insert into bot_settings" in low:
            key, value, category = args[0], json.loads(args[1]), args[2]
            row = self._settings.get(key)
            if row is None:
                row = {"key": key, "value": value, "category": category,
                       "updated_at": "2026-12-15T00:00:00+00:00"}
                self._settings[key] = row
                self._settings_rows.append(row)
            else:
                row["value"] = value
                row["category"] = category
            return "INSERT 0 1"
        return await super().execute(sql, *args)

    async def fetchrow(self, sql, *args):
        self.queries.append((sql, tuple(args)))
        low = " ".join(sql.lower().split())
        if "from chat_profiles" in low and low.startswith("select"):
            row = self._profile_row(int(args[0]))
            if row is None:
                return None
            if "for update" in low:
                row = dict(row)
            return row
        if low.startswith("update chat_profiles") and "chat_params" in low:
            chat_id = int(args[0])
            profile = self.ensure_profile(chat_id)
            if "updated_at = $" in low:
                expected = str(args[2])
                if str(profile["updated_at"]) != expected:
                    return None
                patch = json.loads(args[1])
            else:
                patch = json.loads(args[1])
            for key, value in patch.items():
                if key == "updated_at":
                    continue
                if key in ("overrides", "gates", "keys", "perm_overrides",
                           "meta"):
                    profile[key] = dict(value or {})
            profile["v"] = patch.get("v", 1)
            self.conn._bump(profile)
            return self._profile_row(chat_id)
        return await super().fetchrow(sql, *args)

    async def fetch(self, sql, *args):
        low = " ".join(sql.lower().split())
        if "from bot_settings" in low:
            return list(self._settings.values())
        return await super().fetch(sql, *args)


class _PgChatJournal(prp.MemoryPromptJournal):
    """Журнал с тем же пер-чатовым слоем, что читает API/резолверы (PG fake)."""

    def __init__(self, conn: _ChatPgConn, cache):
        super().__init__()
        self.conn = conn
        self.cache = cache

    async def read_chat_state(self, chat_id: int, *, pg=None):
        row = self.conn._profile_row(int(chat_id))
        if row is None:
            return None
        root = json.loads(row["chat_params"])
        return {"overrides": dict(root.get("overrides") or {}),
                "meta": dict(root.get("meta") or {}),
                "updated_at": row["updated_at"]}

    async def write_chat_state(self, chat_id: int, overrides: dict, meta: dict,
                               *, expected_updated_at=None, changed_by=None,
                               pg=None):
        profile = self.conn.ensure_profile(int(chat_id))
        if (expected_updated_at is not None
                and str(profile["updated_at"]) != str(expected_updated_at)):
            raise chat_params.ChatParamsConflict(
                int(chat_id), profile["updated_at"])
        profile["overrides"] = dict(overrides)
        profile["meta"] = dict(meta or {})
        return self.conn._bump(profile)

    async def iter_chat_overrides(self, pg_key: str):
        out = []
        for chat_id, profile in sorted(self.conn.profiles.items()):
            if pg_key in (profile.get("overrides") or {}):
                out.append((int(chat_id), str(profile["overrides"][pg_key])))
        return out

    async def remove_chat_override(self, chat_id: int, pg_key: str) -> bool:
        profile = self.conn.ensure_profile(int(chat_id))
        overrides = profile.setdefault("overrides", {})
        if pg_key not in overrides:
            return False
        overrides.pop(pg_key, None)
        self.conn._bump(profile)
        return True

    async def set_chat_override(self, chat_id: int, pg_key: str,
                                value) -> bool:
        profile = self.conn.ensure_profile(int(chat_id))
        profile.setdefault("overrides", {})[pg_key] = value
        self.conn._bump(profile)
        return True

    async def notify_chat(self, chat_id: int) -> None:
        return None


@pytest.fixture()
def edition(monkeypatch):
    patch = FactoryEdition(monkeypatch)
    patch.set_edition(BLOCK, "narrator-a", FACTORY_A)
    yield patch
    pr.set_release_policy_active(False)
    pr.set_retired_blocks(())
    pf._HISTORY_FROZEN = False
    pr.reset_cache()


@pytest.fixture()
def env(monkeypatch, edition):
    monkeypatch.setattr(
        "web.api.deps.settings",
        SimpleNamespace(API_TOKEN="123456:TEST_TOKEN_FOR_API_TESTS"))
    monkeypatch.setattr(routes_mod, "get_cache", routes_mod.get_cache)
    conn = _ChatPgConn(
        role_rows=[
            {"role_name": "admin", "permissions": {"wildcard": True},
             "is_custom": False},
            {"role_name": "user", "permissions": {},
             "is_custom": False},
        ],
        admin_rows=[
            {"telegram_id": ADMIN_ID, "role_name": "admin",
             "added_by": None, "created_at": "2026-12-15T00:00:00+00:00"},
        ],
    )
    conn.ensure_profile(CHAT_A)
    conn.ensure_profile(CHAT_B)
    cache = ConfigCache(pg=_FakePg(conn), retry_attempts=1, retry_delay=0)
    journal = _PgChatJournal(conn, cache)
    monkeypatch.setattr(routes_mod, "_prompt_journal", lambda cache_: journal)
    monkeypatch.setattr(prp, "default_journal", lambda cache_: journal)
    chat_cache = chat_params.ChatParamsCache(cache.pg)
    chat_params.set_chat_params_cache(chat_cache)
    hot_config.set_config_cache(cache)
    with TestClient(create_app(cache)) as client:
        asyncio.run(prp.apply_release(
            cache, release_id="evol-016-cutover", store=journal,
            blocks=[BLOCK]))
        yield SimpleNamespace(
            client=client, conn=conn, cache=cache, journal=journal,
            chat_cache=chat_cache)
    chat_params.set_chat_params_cache(None)
    hot_config.set_config_cache(None)
    pr.set_release_policy_active(False)
    pr.set_retired_blocks(())
    pf._HISTORY_FROZEN = False
    pr.reset_cache()
    routes_mod._PROMPT_OP_RESULTS.clear()


def _hdr_chat(chat_id: int, user_id: int = ADMIN_ID):
    return {**_hdr(user_id), "X-Chat-Id": str(chat_id)}


def _save_global(env, key: str, text: str):
    resp = env.client.post("/api/config",
                           json={"items": [{"key": key, "value": text}]},
                           headers=_hdr(ADMIN_ID))
    assert resp.status_code == 200, resp.text
    return resp


def _save_chat(env, key: str, text: str, chat_id: int):
    resp = env.client.post(
        "/api/config",
        json={"items": [{"key": key, "value": text}],
              "updated_at": env.conn.profiles[int(chat_id)]["updated_at"]},
        headers=_hdr_chat(chat_id))
    assert resp.status_code == 200, resp.text
    return resp


def _versions(env, key: str, chat_id: int | None = None):
    headers = _hdr_chat(chat_id) if chat_id is not None else _hdr(ADMIN_ID)
    resp = env.client.get(f"/api/prompts/{key}/versions", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _token(env, chat_id: int):
    return env.conn.profiles[int(chat_id)]["updated_at"]


def _override(env, chat_id: int, key: str = KEY):
    return (env.conn.profiles[int(chat_id)].get("overrides") or {}).get(key)


def _chat_events(env, block_id: str, chat_id: int):
    return [a for a in env.journal.activations
            if a.block_id == block_id and a.scope == "chat"
            and a.chat_id == chat_id]


# ═══ 1. Наследование: история + снятие override + истинное наследование ═════

def test_inherit_saves_history_removes_override_and_follows_global(env):
    _save_global(env, KEY, GLOBAL_1)
    _save_chat(env, KEY, LOCAL_A, CHAT_A)
    assert _override(env, CHAT_A) == LOCAL_A
    view = _versions(env, KEY, CHAT_A)
    assert view["effective_origin"] == "chat_override"
    assert view["effective_status"] == "matched"
    assert view["effective_content_hash"] == pr.sha12(LOCAL_A)
    local_rev = view["effective_revision_id"]

    resp = env.client.delete(
        f"/api/config/chat/{KEY}",
        params={"expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["reset"] == KEY
    assert body["journal"] == "chat_inherit_reset"
    assert body["inherits_global"] is True
    assert body["prompt_snapshot"]["revision_id"] == local_rev

    # Override снят; global не скопирован и не изменён.
    assert _override(env, CHAT_A) is None
    assert env.cache.get(KEY) == GLOBAL_1
    # Собственная версия осталась в истории; событие перехода читаемо.
    assert local_rev in env.journal.revisions
    assert env.journal.revisions[local_rev].body == LOCAL_A
    event = _chat_events(env, BLOCK, CHAT_A)[-1]
    assert (event.kind, event.outcome) == ("chat_inherit_reset", "recorded")
    assert event.revision_id == local_rev

    inherited = _versions(env, KEY, CHAT_A)
    assert inherited["effective_origin"] == "global"
    assert inherited["effective_status"] == "matched"
    assert inherited["effective_content_hash"] == pr.sha12(GLOBAL_1)
    assert inherited["effective_revision_id"] != local_rev
    assert local_rev in {r["revision_id"]
                         for r in inherited["revisions"]}
    event_row = next(
        e for e in inherited["activations"]
        if e["kind"] == "chat_inherit_reset")
    assert event_row["source_label"] == "переход к наследованию"
    assert "наследованию глобальной версии" in event_row["reason_text"]

    # Последующее изменение global автоматически применяется чату.
    _save_global(env, KEY, GLOBAL_2)
    after = _versions(env, KEY, CHAT_A)
    assert after["effective_origin"] == "global"
    assert after["effective_content_hash"] == pr.sha12(GLOBAL_2)
    assert _override(env, CHAT_A) is None
    artifact = asyncio.run(prompt_readback.load_artifact(
        BLOCK, CHAT_A, cache=env.cache))
    assert artifact is not None
    assert artifact.text == GLOBAL_2
    assert artifact.source == prompt_readback.SOURCE_GLOBAL_INHERITED


# ═══ 2. Восстановление локальной версии из истории ═════════════════════════

def test_restore_local_version_from_history_is_local_override_only(env):
    _save_global(env, KEY, GLOBAL_1)
    _save_chat(env, KEY, LOCAL_A, CHAT_A)
    local_rev = _versions(env, KEY, CHAT_A)["effective_revision_id"]
    assert env.client.delete(
        f"/api/config/chat/{KEY}",
        params={"expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A)).status_code == 200

    # Restore is activated through the existing history endpoint; global
    # bytes are not touched.
    resp = env.client.post(
        f"/api/prompts/{KEY}/activate",
        json={"revision_id": local_rev,
              "expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A))
    assert resp.status_code == 200, resp.text
    assert resp.json()["applied"] is True
    assert _override(env, CHAT_A) == LOCAL_A
    assert env.cache.get(KEY) == GLOBAL_1
    view = _versions(env, KEY, CHAT_A)
    assert view["effective_origin"] == "chat_override"
    assert view["effective_status"] == "matched"
    assert view["effective_content_hash"] == pr.sha12(LOCAL_A)
    restored_event = next(
        e for e in view["activations"]
        if e["kind"] == "manual_rollback"
        and e["revision_id"] == local_rev)
    assert restored_event["source_label"] == "восстановлена сохранённая версия"
    artifact = asyncio.run(prompt_readback.load_artifact(
        BLOCK, CHAT_A, cache=env.cache))
    assert artifact is not None and artifact.text == LOCAL_A
    assert artifact.source == prompt_readback.SOURCE_CHAT_OVERRIDE

    # Later global change does not overwrite the restored local override.
    _save_global(env, KEY, GLOBAL_2)
    assert _override(env, CHAT_A) == LOCAL_A
    assert _versions(env, KEY, CHAT_A)["effective_content_hash"] == \
        pr.sha12(LOCAL_A)

    # Inherit again: the already-known local revision is reused (provenance
    # preserved), no duplicate revision is created.
    revisions_before = set(env.journal.revisions)
    again = env.client.delete(
        f"/api/config/chat/{KEY}",
        params={"expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A))
    assert again.status_code == 200, again.text
    assert again.json()["prompt_snapshot"]["revision_id"] == local_rev
    assert set(env.journal.revisions) == revisions_before
    # User can create a new own chat version again via the existing editor.
    _save_chat(env, KEY, LOCAL_A_2, CHAT_A)
    assert _override(env, CHAT_A) == LOCAL_A_2
    created = _versions(env, KEY, CHAT_A)
    assert created["effective_origin"] == "chat_override"
    assert created["effective_content_hash"] == pr.sha12(LOCAL_A_2)
    assert env.cache.get(KEY) == GLOBAL_2


# ═══ 3. Независимость чатов ═══════════════════════════════════════════════

def test_chat_isolation_inherit_restore_and_global_unchanged(env):
    _save_global(env, KEY, GLOBAL_1)
    _save_chat(env, KEY, LOCAL_A, CHAT_A)
    _save_chat(env, KEY, LOCAL_B, CHAT_B)
    local_a = _versions(env, KEY, CHAT_A)["effective_revision_id"]
    local_b = _versions(env, KEY, CHAT_B)["effective_revision_id"]

    # A inherits; B keeps its own version.
    assert env.client.delete(
        f"/api/config/chat/{KEY}",
        params={"expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A)).status_code == 200
    assert _override(env, CHAT_A) is None
    assert _override(env, CHAT_B) == LOCAL_B
    assert _versions(env, KEY, CHAT_A)["effective_origin"] == "global"
    assert _versions(env, KEY, CHAT_B)["effective_origin"] == "chat_override"
    assert local_b not in {r["revision_id"]
                           for r in _versions(env, KEY, CHAT_A)["revisions"]}
    assert local_a not in {r["revision_id"]
                           for r in _versions(env, KEY, CHAT_B)["revisions"]}

    # Restoring A's local version still does not touch B/global.
    assert env.client.post(
        f"/api/prompts/{KEY}/activate",
        json={"revision_id": local_a},
        headers=_hdr_chat(CHAT_A)).status_code == 200
    assert _override(env, CHAT_A) == LOCAL_A
    assert _override(env, CHAT_B) == LOCAL_B
    assert env.cache.get(KEY) == GLOBAL_1


# ═══ 4. Конкурентное редактирование (409 без частичной записи) ════════════

def test_save_after_reload_conflict_same_op_and_applies_with_new_op(env):
    """F-01 (LP-COMBINED-F01-FIX-01): сохранение чатового промпта после
    reload. Прежний operation_id с изменённым V2 не отдаёт молча старый
    успех (409, значение/ревизия/токен чата прежние), точный повтор V1
    идемпотентен, а новый operation_id применяет V2 и создаёт новую
    ревизию; V1 остаётся в истории."""
    v1 = "ЛОКАЛЬНАЯ V1: первая правка в редакторе.\n"
    v2 = "ЛОКАЛЬНАЯ V2: повторная правка после reload.\n"
    _save_global(env, KEY, GLOBAL_1)
    tok0 = _token(env, CHAT_A)
    body1 = {"items": [{"key": KEY, "value": v1}],
             "updated_at": tok0, "operation_id": "op-1"}
    first = env.client.post("/api/config", json=body1,
                            headers=_hdr_chat(CHAT_A))
    assert first.status_code == 200, first.text
    assert _override(env, CHAT_A) == v1
    tok1 = _token(env, CHAT_A)
    view1 = _versions(env, KEY, CHAT_A)
    rev1 = view1["effective_revision_id"]
    revs_before = set(env.journal.revisions)
    events_before = len(_chat_events(env, BLOCK, CHAT_A))

    # Точный retry того же действия — тот же ответ, без новой ревизии/события.
    retry = env.client.post("/api/config", json=body1,
                            headers=_hdr_chat(CHAT_A))
    assert retry.status_code == 200, retry.text
    assert retry.json() == first.json()
    assert set(env.journal.revisions) == revs_before
    assert len(_chat_events(env, BLOCK, CHAT_A)) == events_before

    # Симуляция F-01: после reload «op-1» снова с V2 и свежим токеном.
    conflict_body = {"items": [{"key": KEY, "value": v2}],
                     "updated_at": tok1, "operation_id": "op-1"}
    conflict = env.client.post("/api/config", json=conflict_body,
                               headers=_hdr_chat(CHAT_A))
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["detail"]["code"] == "operation_id_conflict"
    assert _override(env, CHAT_A) == v1
    assert _token(env, CHAT_A) == tok1
    assert set(env.journal.revisions) == revs_before
    assert len(_chat_events(env, BLOCK, CHAT_A)) == events_before
    view_still = _versions(env, KEY, CHAT_A)
    assert view_still["effective_revision_id"] == rev1
    assert view_still["effective_content_hash"] == pr.sha12(v1)

    # Новая страница (уникальный operation_id) применяет V2 и новую ревизию.
    body2 = {"items": [{"key": KEY, "value": v2}],
             "updated_at": tok1, "operation_id": "op-page2-1"}
    second = env.client.post("/api/config", json=body2,
                             headers=_hdr_chat(CHAT_A))
    assert second.status_code == 200, second.text
    assert _override(env, CHAT_A) == v2
    assert _token(env, CHAT_A) != tok1
    view2 = _versions(env, KEY, CHAT_A)
    rev2 = view2["effective_revision_id"]
    assert rev2 != rev1
    assert view2["effective_origin"] == "chat_override"
    assert view2["effective_status"] == "matched"
    assert view2["effective_content_hash"] == pr.sha12(v2)
    assert env.cache.get(KEY) == GLOBAL_1
    assert rev1 in env.journal.revisions
    assert env.journal.revisions[rev1].body == v1
    assert env.journal.revisions[rev2].body == v2


def test_concurrent_edit_conflicts_on_inherit_and_restore(env):
    _save_global(env, KEY, GLOBAL_1)
    _save_chat(env, KEY, LOCAL_A, CHAT_A)
    local_rev = _versions(env, KEY, CHAT_A)["effective_revision_id"]
    stale = _token(env, CHAT_A)
    # Another editor updates the chat override after our page loaded.
    _save_chat(env, KEY, LOCAL_A_2, CHAT_A)
    before_events = len(_chat_events(env, BLOCK, CHAT_A))

    conflict = env.client.delete(
        f"/api/config/chat/{KEY}",
        params={"expected_updated_at": stale},
        headers=_hdr_chat(CHAT_A))
    assert conflict.status_code == 409, conflict.text
    assert _override(env, CHAT_A) == LOCAL_A_2
    assert len(_chat_events(env, BLOCK, CHAT_A)) == before_events

    # Fresh token succeeds; then stale token cannot restore over a newer edit.
    assert env.client.delete(
        f"/api/config/chat/{KEY}",
        params={"expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A)).status_code == 200
    assert _override(env, CHAT_A) is None
    conflict_restore = env.client.post(
        f"/api/prompts/{KEY}/activate",
        json={"revision_id": local_rev,
              "expected_updated_at": stale},
        headers=_hdr_chat(CHAT_A))
    assert conflict_restore.status_code == 409, conflict_restore.text
    assert _override(env, CHAT_A) is None
    assert env.cache.get(KEY) == GLOBAL_1
    ok = env.client.post(
        f"/api/prompts/{KEY}/activate",
        json={"revision_id": local_rev,
              "expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A))
    assert ok.status_code == 200, ok.text
    assert _override(env, CHAT_A) == LOCAL_A


# ═══ 5. Все поддерживаемые чатовые промпты ═════════════════════════════════

def _visible_chat_prompt_keys():
    keys = []
    for key in sorted(k for k in pc.REGISTRY if k.startswith("prompts.")):
        spec = pc.REGISTRY[key]
        if not spec.per_chat or spec.hidden:
            continue
        block = pr.by_pg_key(key)
        if block is None or not block.pg_key:
            continue
        keys.append(key)
    return keys


def test_all_supported_chat_prompt_keys_share_inherit_mechanism(env):
    keys = _visible_chat_prompt_keys()
    assert len(keys) >= 20, f"ожидался общий набор промпт-ключей: {len(keys)}"
    # Значения различаются по типу ключа (select-режим — валидная опция).
    global_values, local_values = {}, {}
    for key in keys:
        spec = pc.REGISTRY[key]
        if spec.widget == "select":
            opts = list(spec.select_options or ())
            assert len(opts) >= 2, key
            global_values[key], local_values[key] = opts[0], opts[1]
        else:
            global_values[key] = f"ГЛОБАЛЬНО {key}."
            local_values[key] = f"ЧАТ A {key}."
    resp = env.client.post(
        "/api/config",
        json={"items": [{"key": key, "value": global_values[key]}
                        for key in keys]},
        headers=_hdr(ADMIN_ID))
    assert resp.status_code == 200, resp.text
    resp = env.client.post(
        "/api/config",
        json={"items": [{"key": key, "value": local_values[key]}
                        for key in keys],
              "updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A))
    assert resp.status_code == 200, resp.text
    profile = env.conn.profiles[CHAT_A]["overrides"]
    assert all(profile[key] == local_values[key] for key in keys)

    for key in keys:
        view = _versions(env, key, CHAT_A)
        assert view["effective_origin"] == "chat_override", key
        assert view["effective_status"] == "matched", key
        done = env.client.delete(
            f"/api/config/chat/{key}",
            params={"expected_updated_at": _token(env, CHAT_A)},
            headers=_hdr_chat(CHAT_A))
        assert done.status_code == 200, (key, done.text)
        assert _override(env, CHAT_A, key) is None, key
        assert env.cache.get(key) == global_values[key], key
        inherited = _versions(env, key, CHAT_A)
        assert inherited["effective_origin"] == "global", key
        assert inherited["effective_status"] == "matched", key
        assert inherited["effective_content_hash"] == \
            pr.sha12(str(global_values[key])), key
    assert all(_override(env, CHAT_A, key) is None for key in keys)


# ═══ 6. Переоткрытие и рестарт: состояние и история не теряются ════════════

def test_reopen_and_restart_persist_inheritance_and_history(env, monkeypatch):
    _save_global(env, KEY, GLOBAL_1)
    _save_chat(env, KEY, LOCAL_A, CHAT_A)
    local_rev = _versions(env, KEY, CHAT_A)["effective_revision_id"]
    assert env.client.delete(
        f"/api/config/chat/{KEY}",
        params={"expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A)).status_code == 200
    _save_global(env, KEY, GLOBAL_2)

    # Reopen/restart: fresh app, config cache and chat cache over the same
    # durable stores (journal object represents the PostgreSQL journal).
    cache2 = ConfigCache(pg=_FakePg(env.conn), retry_attempts=1, retry_delay=0)
    journal2 = env.journal
    monkeypatch.setattr(routes_mod, "_prompt_journal", lambda cache_: journal2)
    monkeypatch.setattr(prp, "default_journal", lambda cache_: journal2)
    chat_cache2 = chat_params.ChatParamsCache(cache2.pg)
    chat_params.set_chat_params_cache(chat_cache2)
    hot_config.set_config_cache(cache2)
    with TestClient(create_app(cache2)) as client2:
        open_view = client2.get(f"/api/prompts/{KEY}/versions",
                                headers=_hdr_chat(CHAT_A))
        assert open_view.status_code == 200, open_view.text
        view = open_view.json()
        assert view["effective_origin"] == "global"
        assert view["effective_status"] == "matched"
        assert view["effective_content_hash"] == pr.sha12(GLOBAL_2)
        assert local_rev in {r["revision_id"] for r in view["revisions"]}
        # Restart release check must not recreate an override or drop history.
        events_before = len(_chat_events(env, BLOCK, CHAT_A))
        asyncio.run(prp.apply_release(
            cache2, release_id="restart-check", store=journal2,
            blocks=[BLOCK]))
        assert _override(env, CHAT_A) is None
        assert local_rev in journal2.revisions
        assert len(_chat_events(env, BLOCK, CHAT_A)) == events_before
        # History still offers restoring the previous local version.
        restored = client2.post(
            f"/api/prompts/{KEY}/activate",
            json={"revision_id": local_rev,
                  "expected_updated_at": _token(env, CHAT_A)},
            headers=_hdr_chat(CHAT_A))
        assert restored.status_code == 200, restored.text
        assert _override(env, CHAT_A) == LOCAL_A
        assert cache2.get(KEY) == GLOBAL_2


# ═══ 7. Чекап: сохранённый промпт → разрешение → контекст → ответ ══════════

CHECKUP_BLOCK = "checkup.base.system"
CHECKUP_KEY = "prompts.checkup_system_prompt"
CHECKUP_GLOBAL = (
    "ТЕСТОВЫЙ ГЛОБАЛЬНЫЙ ПРОМПТ ЧЕКАПА:\n"
    "Опиши состояние своими словами в выбранном стиле.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов.")
CHECKUP_GLOBAL_2 = (
    "ТЕСТОВЫЙ ГЛОБАЛЬНЫЙ ПРОМПТ ЧЕКАПА 2:\n"
    "Новая редакция после наследования.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов.")
CHECKUP_CHAT = (
    "ТЕСТОВЫЙ ЧАТОВЫЙ ПРОМПТ ЧЕКАПА:\n"
    "Пиши по-своему для этого чата.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов.")


class _CheckupLLM:
    def __init__(self, answer="Ответ по сохранённому промпту."):
        self.answer = answer
        self.messages = []
        self.tool_schemas = None

    async def generate(self, messages, **kwargs):
        self.messages.append(copy.deepcopy(messages))
        return self.answer


class _ToolLoopLLM:
    """Провайдер-двойник: один tool-вызов, затем авторский финальный текст."""

    def __init__(self, answers):
        self._answers = list(answers)
        self.messages = []
        self.tool_schemas = []

    async def generate_chat(self, messages, *, tools=None, **kwargs):
        self.messages = copy.deepcopy(messages)
        self.tool_schemas.append(copy.deepcopy(tools))
        return self._answers.pop(0)

    async def generate(self, messages, **kwargs):
        self.messages = copy.deepcopy(messages)
        return self._answers.pop(0)


class _RecordingRouter:
    def __init__(self, output="{\"status\": \"ok\", \"diagnostic\": \"facts\"}"):
        self.output = output
        self.calls = []

    async def dispatch(self, name, arguments, ctx):
        self.calls.append((name, dict(arguments or {})))
        return self.output


def _checkup_llm_messages(env, monkeypatch, chat_id, *, llm=None,
                          tool_runtime=None):
    from services import checkup_service as svc_mod

    async def _owner_block(_chat_id):
        return ""

    async def _passthrough(text, chat_id):
        return text

    monkeypatch.setattr(svc_mod, "speech_owner_block", _owner_block)
    monkeypatch.setattr(svc_mod.CheckupService, "_apply_outbound_style",
                        staticmethod(_passthrough))
    llm = llm or _CheckupLLM()
    telemetry: dict = {}
    service = svc_mod.CheckupService(llm, db=None, memory=None,
                                     metrics_enabled=False)
    result = asyncio.run(service.checkup(
        "логи для проверки", False, chat_id=chat_id, telemetry=telemetry,
        tool_runtime=tool_runtime))
    first = llm.messages[0]
    system = first[0]["content"] if isinstance(first, list) else first["content"]
    return system, result, telemetry


def test_checkup_saved_prompt_resolution_inherit_and_cache_invalidation(
        env, monkeypatch):
    _save_global(env, CHECKUP_KEY, CHECKUP_GLOBAL)
    _save_chat(env, CHECKUP_KEY, CHECKUP_CHAT, CHAT_A)

    max_symbols = str(hot_config.get("limits.checkup_max_symbols", 3000))
    # Chat A: exact saved chat prompt, no default substitution/coercion.
    system_a, answer_a, telemetry_a = _checkup_llm_messages(
        env, monkeypatch, CHAT_A)
    assert system_a.startswith(CHECKUP_CHAT.replace("{max_symbols}",
                                                    max_symbols))
    assert "ТЕСТОВЫЙ ГЛОБАЛЬНЫЙ" not in system_a
    assert telemetry_a["prompt_source"] == "chat"
    assert telemetry_a["prompt_layer"] == "chat"
    assert telemetry_a["prompt_base_hash"] == hashlib.sha256(
        CHECKUP_CHAT.encode('utf-8')).hexdigest()[:16]
    assert answer_a == "Ответ по сохранённому промпту."
    # Chat B inherits global.
    system_b, _, telemetry_b = _checkup_llm_messages(env, monkeypatch, CHAT_B)
    assert system_b.startswith(CHECKUP_GLOBAL.replace("{max_symbols}",
                                                     max_symbols))
    assert telemetry_b["prompt_source"] == "global"
    assert telemetry_b["prompt_layer"] == "global"

    local_rev = _versions(env, CHECKUP_KEY, CHAT_A)["effective_revision_id"]
    assert env.client.delete(
        f"/api/config/chat/{CHECKUP_KEY}",
        params={"expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A)).status_code == 200
    # Same chat now truly inherits global; no stale cached chat override.
    system_inherited, _, telemetry_inherited = _checkup_llm_messages(
        env, monkeypatch, CHAT_A)
    assert system_inherited.startswith(CHECKUP_GLOBAL.replace(
        "{max_symbols}", max_symbols))
    assert "ТЕСТОВЫЙ ЧАТОВЫЙ" not in system_inherited
    assert telemetry_inherited["prompt_source"] == "global"
    # Global edit reaches the inheriting chat without refresh/restart.
    _save_global(env, CHECKUP_KEY, CHECKUP_GLOBAL_2)
    system_after_global, _, telemetry_after_global = _checkup_llm_messages(
        env, monkeypatch, CHAT_A)
    assert system_after_global.startswith(CHECKUP_GLOBAL_2.replace(
        "{max_symbols}", max_symbols))
    assert telemetry_after_global["prompt_base_hash"] == hashlib.sha256(
            CHECKUP_GLOBAL_2.encode('utf-8')).hexdigest()[:16]
    # Restore the saved local version from history: chat override returns,
    # global stays at the new revision.
    restored = env.client.post(
        f"/api/prompts/{CHECKUP_KEY}/activate",
        json={"revision_id": local_rev,
              "expected_updated_at": _token(env, CHAT_A)},
        headers=_hdr_chat(CHAT_A))
    assert restored.status_code == 200, restored.text
    system_restored, _, telemetry_restored = _checkup_llm_messages(
        env, monkeypatch, CHAT_A)
    assert system_restored.startswith(CHECKUP_CHAT.replace(
        "{max_symbols}", max_symbols))
    assert telemetry_restored["prompt_source"] == "chat"
    assert env.cache.get(CHECKUP_KEY) == CHECKUP_GLOBAL_2
    # Saved owner prompt bytes are untouched in both layers.
    assert (env.conn.profiles[CHAT_A]["overrides"][CHECKUP_KEY]
            == CHECKUP_CHAT)
    assert env.cache.get(CHECKUP_KEY) == CHECKUP_GLOBAL_2


def test_checkup_tool_path_keeps_tools_and_authorial_final_text(
        env, monkeypatch):
    _save_global(env, CHECKUP_KEY, CHECKUP_GLOBAL)
    from services.checkup_prompts import CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM
    from services.llm_client import LLMChatResult, LLMToolCall
    max_symbols = str(hot_config.get("limits.checkup_max_symbols", 3000))

    router = _RecordingRouter('{"status":"ok","raw_field":"DO_NOT_DUMP"}')
    schemas = [
        {"type": "function", "function": {"name": "inspect_runtime"}},
        {"type": "function", "function": {"name": "read_source_code"}},
    ]
    runtime = {
        "router": router,
        "ctx": SimpleNamespace(chat_id=CHAT_A, user_id=ADMIN_ID),
        "schemas": schemas,
        "correlation_id": "checkup:test",
    }
    tool_call = LLMToolCall(
        id="c1", name="inspect_runtime",
        arguments=json.dumps({"probe": "logs.window"}))
    final_text = "Коротко по-своему: Timezone drift виден, причина названа."
    llm = _ToolLoopLLM([
        LLMChatResult(content=None, tool_calls=[tool_call],
                      finish_reason="tool_calls"),
        LLMChatResult(content=final_text, tool_calls=None,
                      finish_reason="stop"),
    ])
    system, result, telemetry = _checkup_llm_messages(
        env, monkeypatch, CHAT_A, llm=llm, tool_runtime=runtime)
    # Saved prompt is applied verbatim at the top of system.
    assert system.startswith(CHECKUP_GLOBAL.replace("{max_symbols}",
                                                    max_symbols))
    # Diagnostics addendum is present but does NOT impose a report format;
    # it defers final form to the active user prompt and keeps tools alive.
    assert CHECKUP_DIAGNOSTIC_TOOLS_ADDENDUM in system
    assert "Окончательное сообщение пиши по действующему системному промпту" \
        in system
    assert "Форма отчёта:" not in system
    assert "Таблицы и HTML запрещены" not in system
    # Model could call existing diagnostic tool and saw schemas.
    assert router.calls == [("inspect_runtime", {"probe": "logs.window"})]
    assert llm.tool_schemas and len(llm.tool_schemas[0]) == 2
    # Final answer is the model's text: structured tool payload not dumped,
    # no term dictionary/forbidden-anglicism replacement, no hardcoded joke.
    assert result == final_text
    assert "DO_NOT_DUMP" not in result
    assert "raw_field" not in result
    assert telemetry["research_calls"] == 1
    assert telemetry["research_status"] == "complete"
