"""LP-11-B TOPIC-CONSOLIDATION — инкрементальная разметка эпизодов по темам.

Проверяется наблюдаемый контракт (план §3 LP-11-B), а не внутренняя
реализация:

* нормализация меток (`casefold`/`ё`, trim/пунктуация) и устойчивый
  `topic_key` — одинаковая метка не создаёт вторую тему;
* дубль метки/new-episode присоединяются к СУЩЕСТВУЮЩЕЙ теме реестра;
* multi-topic эпизод получает несколько ссылок, повтор метки в одном ответе
  не плодит ссылки;
* повторный прогон — no-op без дублей строк/ссылок и без повторных
  LLM-вызовов; прерывание после применённой пачки продолжает с курсора, а не
  перезапускает разметку;
* provider failure/timeout → честный `partial` + причина, остальные пачки не
  блокируются, эпизоды остаются неразмеченными для следующего прогона;
* ровно один LLM-вызов на техническую пачку, ноль вызовов на сообщение,
  ноль эмбеддингов; service-роль;
* coverage пишется существующим `merge_coverage` с сохранением
  `extractor_version`; `nodes(topic)` — только словарь подсказок;
* job зарегистрирован в существующем обслуживании и не блокирует event loop;
* гейт `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED` OFF → ноль SQL/LLM.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import time

import pytest

from services import mca_gates
from services import memory_maintenance as mm
from services import memory_topic_jobs as mtj
from services.database import DatabaseService

CHAT = -1008811001
CHAT2 = -1008811002
NOW = 1_791_000_000


def _ts(year: int, month: int, day: int, hour: int = 12) -> int:
    return int(datetime.datetime(
        year, month, day, hour, tzinfo=datetime.timezone.utc).timestamp())


async def _new_db(path=":memory:") -> DatabaseService:
    db = DatabaseService(str(path))
    await db.initialize()
    return db


@pytest.fixture(autouse=True)
def _clear_retry_state():
    mtj._retry_after.clear()
    yield
    mtj._retry_after.clear()


async def _message(db, chat_id: int, timestamp: int, user_id: int = 1,
                   text: str = "сообщение") -> int:
    cursor = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, timestamp, "
        "author_name) VALUES (?,?,?,?,?)",
        (int(user_id), int(chat_id), text, int(timestamp), f"u{user_id}"))
    await db.db.commit()
    return int(cursor.lastrowid)


async def _episode(db, chat_id: int, episode_id: str, summary: str,
                   start_ts: int, *, title: str = "",
                   message_ids=()) -> None:
    keys = [f"{int(chat_id)}:db:{int(mid)}" for mid in message_ids]
    await db.db.execute(
        "INSERT INTO mca_episodes (episode_id, chat_id, title, summary, "
        "participants_json, event_start_ts, event_end_ts, discovered_at, "
        "updated_at, claims_json, outcome, open_questions, message_keys_json, "
        "segment_key, extraction_version) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (episode_id, int(chat_id), title, summary, "[]", int(start_ts),
         int(start_ts), int(start_ts), int(start_ts), "[]", "", "",
         json.dumps(keys), episode_id, "test"))
    await db.db.commit()


async def _topic(db, chat_id: int, topic_key: str, name: str) -> int:
    cursor = await db.db.execute(
        "INSERT INTO mca_topics (chat_id, topic_key, name, description, "
        "state, revision, created_at, updated_at) "
        "VALUES (?,?,?,?, 'active', 1, ?, ?)",
        (int(chat_id), topic_key, name, "", NOW, NOW))
    await db.db.commit()
    return int(cursor.lastrowid)


async def _node(db, chat_id: int, name: str) -> None:
    await db.db.execute(
        "INSERT OR IGNORE INTO nodes (chat_id, entity_name, entity_type) "
        "VALUES (?,?, 'topic')", (int(chat_id), name))
    await db.db.commit()


async def _topics(db, chat_id: int = CHAT) -> list[dict]:
    cursor = await db.db.execute(
        "SELECT * FROM mca_topics WHERE chat_id = ? ORDER BY topic_id",
        (int(chat_id),))
    return [dict(row) for row in await cursor.fetchall()]


async def _links(db, chat_id: int = CHAT) -> list[dict]:
    cursor = await db.db.execute(
        "SELECT l.*, t.topic_key, t.name FROM mca_topic_links l "
        "JOIN mca_topics t ON t.topic_id = l.topic_id "
        "WHERE l.chat_id = ? ORDER BY l.link_id", (int(chat_id),))
    return [dict(row) for row in await cursor.fetchall()]


async def _job(db, job_id: str) -> dict:
    cursor = await db.db.execute(
        "SELECT * FROM task_jobs WHERE job_id = ?", (job_id,))
    return dict(await cursor.fetchone())


def _user_text(messages) -> str:
    return next(str(item["content"]) for item in messages
                if item["role"] == "user")


def _batch_ids(messages) -> list[str]:
    ids: list[str] = []
    for line in _user_text(messages).splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ids.append(str(json.loads(line)["episode_id"]))
        except (TypeError, ValueError, KeyError):
            continue
    return ids


class FakeLLM:
    """Управляемый LLM: ответ по номеру вызова и входной пачке."""

    def __init__(self, responder) -> None:
        self._responder = responder
        self.calls: list[dict] = []

    async def generate(self, messages, **kwargs):
        self.calls.append({"messages": messages, "kwargs": dict(kwargs),
                           "episode_ids": _batch_ids(messages)})
        result = self._responder(len(self.calls), self.calls[-1])
        if isinstance(result, BaseException):
            raise result
        if callable(result):
            return await result()
        return result


def _assignments(*items) -> str:
    return json.dumps({"assignments": [
        {"episode_id": episode_id, "topics": list(topics)}
        for episode_id, topics in items]}, ensure_ascii=False)


async def _run_tick(db, llm, *, now=NOW) -> dict:
    return await mtj.tick(db, llm=llm, now=now)


# ═══ нормализация/identity ══════════════════════════════════════════════════

def test_normalize_label_casefold_yo_and_punctuation():
    assert mtj.normalize_label("  Игры!  ") == ("Игры", "игры")
    assert mtj.normalize_label("«Ёлка»") == ("Ёлка", "елка")
    assert mtj.normalize_label("  Учёба,  ") == ("Учёба", "учеба")
    assert mtj.normalize_label("   ") is None
    assert mtj.normalize_label(".,;!!") is None
    assert mtj.normalize_label("a  b") == ("a b", "a b")


def test_topic_key_is_deterministic_per_normalized_label():
    key = mtj.topic_key_for_label("игры")
    assert key == mtj.topic_key_for_label("игры")
    assert key != mtj.topic_key_for_label("музыка")
    assert key.startswith(mtj.TOPIC_KEY_PREFIX)
    assert len(key) <= 200


def test_batch_input_hash_stable_and_order_independent():
    first = {"episode_id": "e1", "title": "t", "summary": "s"}
    second = {"episode_id": "e2", "title": "", "summary": "s2"}
    assert mtj.batch_input_hash([first, second]) == \
        mtj.batch_input_hash([second, first])
    changed = dict(second, summary="другой текст")
    assert mtj.batch_input_hash([first, second]) != \
        mtj.batch_input_hash([first, changed])


def test_parse_assignments_fenced_json_and_unknown_fields():
    raw = ("Вот результат:\n```json\n" + _assignments(
        ("e1", ["игры", " "]), ("e2", [])) + "\n```")
    parsed = mtj.parse_assignments(raw)
    assert parsed == [
        {"episode_id": "e1", "topics": ["игры"]},
        {"episode_id": "e2", "topics": []},
    ]
    assert mtj.parse_assignments("не json") is None
    assert mtj.parse_assignments('{"answer":"да"}') is None


def test_resolve_filters_unknown_episode_and_dedupes_labels():
    index = mtj.TopicIndex([])
    resolved, new_topics = mtj.resolve_assignments(
        [{"episode_id": "e1", "topics": ["Игры", "игры", "игры!"]},
         {"episode_id": "ghost", "topics": ["игры"]}],
        {"e1"}, index)
    assert list(resolved) == ["e1"]
    assert len(resolved["e1"]) == 1
    label_key = "игры"
    topic_key, display = resolved["e1"][label_key]
    assert display == "Игры"
    assert new_topics == {topic_key: "Игры"}


# ═══ базовая разметка ═══════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_first_run_creates_topics_links_and_service_role_call():
    db = await _new_db()
    try:
        m1 = await _message(db, CHAT, _ts(2024, 5, 1))
        m2 = await _message(db, CHAT, _ts(2024, 5, 2))
        await _episode(db, CHAT, "e1", "обсуждали новую игру", _ts(2024, 5, 1),
                       title="Игры", message_ids=[m1])
        await _episode(db, CHAT, "e2", "слушали альбом", _ts(2024, 5, 2),
                       title="Музыка", message_ids=[m2])
        llm = FakeLLM(lambda n, call: _assignments(
            ("e1", ["игры"]), ("e2", ["музыка"])))

        summary = await _run_tick(db, llm)

        assert summary["status"] == "ok"
        assert len(llm.calls) == 1, "один LLM-вызов на пачку, не на эпизод"
        assert llm.calls[0]["kwargs"].get("role") == "service"
        assert sorted(llm.calls[0]["episode_ids"]) == ["e1", "e2"]
        topics = await _topics(db)
        assert sorted(topic["name"] for topic in topics) == ["игры", "музыка"]
        links = await _links(db)
        assert {(link["episode_id"], link["name"]) for link in links} == {
            ("e1", "игры"), ("e2", "музыка")}
        jobs = [item for item in summary["jobs"]]
        assert len(jobs) == 1
        job = await _job(db, jobs[0]["job_id"])
        assert job["status"] == "completed"
        payload = json.loads(job["payload"])
        assert payload["counters"]["episodes"] == 2
        assert payload["counters"]["topics_created"] == 2
        assert payload["counters"]["links"] == 2
        assert payload["last_batch_hash"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_duplicate_labels_join_existing_topic_without_second_row():
    db = await _new_db()
    try:
        existing_id = await _topic(db, CHAT, "manual-games", "Игры")
        m1 = await _message(db, CHAT, _ts(2024, 5, 1))
        m2 = await _message(db, CHAT, _ts(2024, 5, 3))
        await _episode(db, CHAT, "e1", "про игру", _ts(2024, 5, 1),
                       message_ids=[m1])
        await _episode(db, CHAT, "e2", "снова про игру", _ts(2024, 5, 3),
                       message_ids=[m2])
        llm = FakeLLM(lambda n, call: _assignments(
            ("e1", ["игры"]), ("e2", ["ИГРЫ!"])))

        await _run_tick(db, llm)

        topics = await _topics(db)
        assert len(topics) == 1, "дубль метки не создаёт вторую тему"
        assert topics[0]["topic_id"] == existing_id
        assert topics[0]["name"] == "Игры", "имя существующей темы не переписано"
        links = await _links(db)
        assert len(links) == 2
        assert {link["topic_id"] for link in links} == {existing_id}
        assert {link["episode_id"] for link in links} == {"e1", "e2"}
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_label_matching_merged_topic_links_to_canonical_id():
    """После merge старое имя ведёт к канонической теме, а не к новой строке."""
    from services import memory_topics
    db = await _new_db()
    try:
        await _topic(db, CHAT, "games", "Игры")
        await _topic(db, CHAT, "gaming", "Гейминг")
        merged = await memory_topics.merge_topics(db, CHAT, "games", "gaming")
        assert merged is not None
        target_id = merged["topic_id"]
        mid = await _message(db, CHAT, _ts(2024, 5, 9))
        await _episode(db, CHAT, "e1", "снова игры", _ts(2024, 5, 9),
                       message_ids=[mid])
        llm = FakeLLM(lambda n, call: _assignments(("e1", ["Игры"])))

        await _run_tick(db, llm)

        active = [row for row in await _topics(db)
                  if row["state"] == "active"]
        assert len(active) == 1
        assert active[0]["topic_id"] == target_id
        links = await _links(db)
        assert len(links) == 1
        assert links[0]["topic_id"] == target_id
        assert links[0]["name"] == "Гейминг"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_multi_topic_episode_links_several_topics_once_each():
    db = await _new_db()
    try:
        m1 = await _message(db, CHAT, _ts(2024, 6, 1))
        await _episode(db, CHAT, "e1", "игры и музыка", _ts(2024, 6, 1),
                       message_ids=[m1])
        llm = FakeLLM(lambda n, call: _assignments(
            ("e1", ["игры", "музыка", "Игры"])))

        await _run_tick(db, llm)

        assert len(await _topics(db)) == 2
        links = await _links(db)
        assert len(links) == 2, "повтор метки в одном ответе не плодит ссылки"
        assert {link["episode_id"] for link in links} == {"e1"}
        assert {link["name"] for link in links} == {"игры", "музыка"}
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_new_episode_joins_existing_topic_on_second_run():
    db = await _new_db()
    try:
        m1 = await _message(db, CHAT, _ts(2024, 7, 1))
        await _episode(db, CHAT, "e1", "про игры", _ts(2024, 7, 1),
                       message_ids=[m1])
        llm = FakeLLM(lambda n, call: _assignments(
            (call["episode_ids"][0], ["Игры"])))
        await _run_tick(db, llm)
        topic_id = (await _topics(db))[0]["topic_id"]

        m2 = await _message(db, CHAT, _ts(2024, 7, 5))
        await _episode(db, CHAT, "e2", "ещё про игры", _ts(2024, 7, 5),
                       message_ids=[m2])
        await _run_tick(db, llm)

        assert len(llm.calls) == 2
        assert llm.calls[1]["episode_ids"] == ["e2"], \
            "второй прогон не переразмечает уже связанный эпизод"
        topics = await _topics(db)
        assert len(topics) == 1
        assert topics[0]["topic_id"] == topic_id
        links = await _links(db)
        assert {(link["episode_id"], link["topic_id"]) for link in links} == {
            ("e1", topic_id), ("e2", topic_id)}
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_rerun_is_noop_without_duplicate_rows_or_calls():
    db = await _new_db()
    try:
        m1 = await _message(db, CHAT, _ts(2024, 8, 1))
        await _episode(db, CHAT, "e1", "тема", _ts(2024, 8, 1),
                       message_ids=[m1])
        llm = FakeLLM(lambda n, call: _assignments(("e1", ["тема"])))
        await _run_tick(db, llm)
        topics_after_first = await _topics(db)
        links_after_first = await _links(db)
        assert len(llm.calls) == 1

        # Повторный тик: работы нет → новая задача не создаётся, LLM не зовётся.
        summary = await _run_tick(db, llm)
        assert summary["jobs"] == []
        assert len(llm.calls) == 1
        assert await _topics(db) == topics_after_first
        assert await _links(db) == links_after_first

        # Принудительный новый job того же чата: тот же вход → no-op.
        job_id = await mtj.ensure_job(db, CHAT)
        status = await mtj.TopicConsolidationRunner(db, llm).run(job_id)
        assert status == "completed"
        assert len(llm.calls) == 1
        assert await _topics(db) == topics_after_first
        assert len(await _links(db)) == len(links_after_first)
    finally:
        await db.close()


# ═══ failure/resume/idempotency ═════════════════════════════════════════════

@pytest.mark.asyncio
async def test_provider_failure_leaves_partial_but_other_batches_continue(
        monkeypatch):
    db = await _new_db()
    try:
        monkeypatch.setattr(mtj, "BATCH_MAX_EPISODES", 1)
        for index, episode_id in enumerate(("e1", "e2", "e3")):
            mid = await _message(db, CHAT, _ts(2024, 9, index + 1))
            await _episode(db, CHAT, episode_id, f"эпизод {episode_id}",
                           _ts(2024, 9, index + 1), message_ids=[mid])

        def responder(call_no, call):
            if call_no == 1:
                return TimeoutError("provider timeout")
            return _assignments((call["episode_ids"][0], ["тема"]))

        llm = FakeLLM(responder)
        summary = await _run_tick(db, llm)

        assert summary["status"] == "partial"
        assert len(llm.calls) == 3, "после сбоя остальные пачки не блокируются"
        job = await _job(db, summary["jobs"][0]["job_id"])
        assert job["status"] == "paused"
        assert job["reason_code"] == "topic_consolidation_partial"
        result = json.loads(job["result_ref"])
        assert result["status"] == "partial"
        assert result["reason"] == "topic_consolidation_partial"
        assert result["counters"]["errors"] == 1
        payload = json.loads(job["payload"])
        assert payload["last_reason"] == "model_unavailable"
        linked = {link["episode_id"] for link in await _links(db)}
        assert linked == {"e2", "e3"}, "сбойная пачка осталась для повтора"

        # Следующий прогон (после backoff) добирает только неразмеченный e1.
        mtj._retry_after.clear()
        llm2 = FakeLLM(lambda n, call: _assignments(
            (call["episode_ids"][0], ["тема"])))
        summary2 = await _run_tick(db, llm2)
        assert summary2["status"] == "ok"
        assert llm2.calls[0]["episode_ids"] == ["e1"]
        assert {link["episode_id"] for link in await _links(db)} == {
            "e1", "e2", "e3"}
        assert len(await _topics(db)) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_interruption_after_links_before_checkpoint_resumes(
        monkeypatch):
    db = await _new_db()
    try:
        monkeypatch.setattr(mtj, "BATCH_MAX_EPISODES", 1)
        for index, episode_id in enumerate(("e1", "e2")):
            mid = await _message(db, CHAT, _ts(2024, 10, index + 1))
            await _episode(db, CHAT, episode_id, f"эпизод {episode_id}",
                           _ts(2024, 10, index + 1), message_ids=[mid])
        llm = FakeLLM(lambda n, call: _assignments(
            (call["episode_ids"][0], ["тема"])))
        job_id = await mtj.ensure_job(db, CHAT)
        runner = mtj.TopicConsolidationRunner(db, llm)
        real_checkpoint = runner._checkpoint
        calls = {"n": 0}

        async def flaky_checkpoint(job_id_, payload_):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("simulated crash after batch apply")
            await real_checkpoint(job_id_, payload_)

        monkeypatch.setattr(runner, "_checkpoint", flaky_checkpoint)
        with pytest.raises(RuntimeError):
            await runner.run(job_id)
        # Пачка применена, но курсор не сохранён: одно прерывание.
        assert {link["episode_id"] for link in await _links(db)} == {"e1"}
        assert len(llm.calls) == 1

        # Никакого «перезапуска с нуля»: продолжаем с durable-курсора.
        await mtj.TaskJobStore(db).requeue(job_id, reason_code="worker_lost")
        runner2 = mtj.TopicConsolidationRunner(db, llm)
        status = await runner2.run(job_id)
        assert status == "completed"
        assert {link["episode_id"] for link in await _links(db)} == {"e1", "e2"}
        assert len(llm.calls) == 2
        assert llm.calls[1]["episode_ids"] == ["e2"]
        assert len(await _links(db)) == 2, "нет дублей ссылок после resume"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_retry_backoff_defers_next_tick_after_partial(monkeypatch):
    db = await _new_db()
    try:
        monkeypatch.setattr(mtj, "RETRY_BACKOFF_SECONDS", 3600)
        mid = await _message(db, CHAT, _ts(2024, 11, 1))
        await _episode(db, CHAT, "e1", "эпизод", _ts(2024, 11, 1),
                       message_ids=[mid])
        llm = FakeLLM(lambda n, call: TimeoutError("timeout"))
        first = await _run_tick(db, llm, now=NOW)
        assert first["status"] == "partial"
        assert len(llm.calls) == 1

        second = await _run_tick(db, llm, now=NOW + 60)
        assert second["deferred"] == 1
        assert second["jobs"] == []
        assert len(llm.calls) == 1, "backoff не зовёт провайдера повторно"

        third = await _run_tick(db, llm, now=NOW + 3601)
        assert third["jobs"], "после backoff работа снова разрешена"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_unresolved_only_answer_backs_off_instead_of_hot_loop(
        monkeypatch):
    """Валидный ответ без меток не приводит к LLM-вызову каждые 15 минут."""
    db = await _new_db()
    try:
        monkeypatch.setattr(mtj, "RETRY_BACKOFF_SECONDS", 3600)
        mid = await _message(db, CHAT, _ts(2024, 1, 9))
        await _episode(db, CHAT, "e1", "ни о чём", _ts(2024, 1, 9),
                       message_ids=[mid])
        llm = FakeLLM(lambda n, call: _assignments(("e1", [])))
        first = await _run_tick(db, llm, now=NOW)
        assert first["status"] == "partial"
        assert len(llm.calls) == 1
        job = await _job(db, first["jobs"][0]["job_id"])
        assert job["status"] == "completed"
        counters = json.loads(job["payload"])["counters"]
        assert counters["unresolved"] == 1
        assert counters["errors"] == 0

        second = await _run_tick(db, llm, now=NOW + 60)
        assert second["deferred"] == 1
        assert len(llm.calls) == 1
    finally:
        await db.close()


# ═══ coverage / nodes / границы ═════════════════════════════════════════════

@pytest.mark.asyncio
async def test_coverage_written_through_merge_coverage_preserving_version(
        monkeypatch):
    db = await _new_db()
    try:
        m1 = await _message(db, CHAT, _ts(2024, 3, 2))
        await _episode(db, CHAT, "e1", "тема", _ts(2024, 3, 2),
                       message_ids=[m1])
        await db.db.execute(
            "INSERT INTO mca_archive_coverage (chat_id, period, msgs_total, "
            "verified_unique, episodes, last_explored_at, extractor_version, "
            "updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (CHAT, "2024-03", 10, 8, 4, NOW, "mca05-v1", NOW))
        await db.db.commit()

        from services import mca_exploration
        calls: list[dict] = []
        real = mca_exploration.merge_coverage

        async def spy(db_, chat_id, period, **kwargs):
            calls.append({"chat_id": chat_id, "period": period, **kwargs})
            return await real(db_, chat_id, period, **kwargs)

        monkeypatch.setattr(mca_exploration, "merge_coverage", spy)
        llm = FakeLLM(lambda n, call: _assignments(("e1", ["тема"])))
        await _run_tick(db, llm)

        assert calls, "coverage пишется только через merge_coverage"
        assert calls[0]["period"] == "2024-03"
        assert calls[0]["preserve_extractor_version"] is True
        cursor = await db.db.execute(
            "SELECT * FROM mca_archive_coverage WHERE chat_id = ? "
            "AND period = '2024-03'", (CHAT,))
        row = dict(await cursor.fetchone())
        assert row["extractor_version"] == "mca05-v1", \
            "версия архивного экстрактора не подменяется"
        assert row["msgs_total"] == 10, "записанный total не понижается"
        assert row["verified_unique"] == 8
        assert row["episodes"] == 4
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_nodes_topic_names_are_prompt_hints_not_identity():
    db = await _new_db()
    try:
        await _node(db, CHAT, "Кино")
        mid = await _message(db, CHAT, _ts(2024, 12, 1))
        await _episode(db, CHAT, "e1", "про музыку", _ts(2024, 12, 1),
                       message_ids=[mid])
        llm = FakeLLM(lambda n, call: _assignments(("e1", ["музыка"])))
        await _run_tick(db, llm)

        assert "- Кино" in _user_text(llm.calls[0]["messages"])
        topics = await _topics(db)
        assert [topic["name"] for topic in topics] == ["музыка"], \
            "узел графа — подсказка, идентичность темы живёт в mca_topics"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_episode_without_text_is_not_sent_to_llm():
    db = await _new_db()
    try:
        await _episode(db, CHAT, "empty", "   ", _ts(2024, 4, 1))
        mid = await _message(db, CHAT, _ts(2024, 4, 2))
        await _episode(db, CHAT, "e1", "текст", _ts(2024, 4, 2),
                       message_ids=[mid])
        llm = FakeLLM(lambda n, call: _assignments(("e1", ["тема"])))
        await _run_tick(db, llm)
        assert llm.calls[0]["episode_ids"] == ["e1"]
    finally:
        await db.close()


# ═══ гейт/регистрация/event loop ════════════════════════════════════════════

@pytest.mark.asyncio
async def test_gate_off_tick_makes_no_sql_and_no_llm(monkeypatch, tmp_path):
    monkeypatch.setenv("MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED", "off")
    assert mca_gates.topic_consolidation_enabled() is False
    db = await _new_db(tmp_path / "gate_off.db")
    llm = FakeLLM(lambda n, call: _assignments(("e1", ["тема"])))
    try:
        async def fail_scan(_db):
            raise AssertionError("OFF-тик не должен читать кандидатов")

        monkeypatch.setattr(mtj, "_chat_ids_with_work", fail_scan)
        summary = await mtj.tick(db, llm=llm)
        assert summary == {"status": "disabled", "chats": 0, "jobs": []}
        assert llm.calls == []

        svc = mm.MemoryMaintenanceService(db, memory=None, llm=llm, bot=None)
        try:
            await svc._tick_topic_consolidation()
            assert llm.calls == []
        finally:
            await svc.shutdown()
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_memory_maintenance_registers_topic_job_always(tmp_path):
    db = await _new_db(tmp_path / "registration.db")
    svc = mm.MemoryMaintenanceService(db, memory=None, llm=None, bot=None)
    try:
        svc.start()
        job = svc._scheduler.get_job(
            mm.MemoryMaintenanceService.JOB_TOPIC_CONSOLIDATION_ID)
        assert job is not None
        assert job.id == "memory_topic_consolidation_tick"
        assert job.max_instances == 1
        assert job.coalesce is True
        assert job.trigger.interval.total_seconds() == \
            mm._TOPIC_CONSOLIDATION_TICK_SECONDS
        # Не в горячем пути/Direct/UI: единственный вызов — тик обслуживания.
        assert svc.JOB_TOPIC_CONSOLIDATION_ID == \
            "memory_topic_consolidation_tick"
    finally:
        await svc.shutdown()
        await db.close()


@pytest.mark.asyncio
async def test_job_keeps_event_loop_responsive_while_llm_waits():
    db = await _new_db()
    try:
        mid = await _message(db, CHAT, _ts(2024, 2, 1))
        await _episode(db, CHAT, "e1", "тема", _ts(2024, 2, 1),
                       message_ids=[mid])

        async def slow_answer():
            await asyncio.sleep(0.15)
            return _assignments(("e1", ["тема"]))

        llm = FakeLLM(lambda n, call: slow_answer)
        loop = asyncio.get_running_loop()
        ticks = 0
        task = asyncio.create_task(_run_tick(db, llm))
        end = loop.time() + 0.1
        while loop.time() < end:
            await asyncio.sleep(0.005)
            ticks += 1
        summary = await task
        assert summary["status"] == "ok"
        assert ticks >= 5, f"event loop заблокирован тиком: ticks={ticks}"
    finally:
        await db.close()


# ═══ структурные границы ═══════════════════════════════════════════════════

def test_module_has_no_embedding_per_message_or_telegram_paths():
    from pathlib import Path
    source = Path(mtj.__file__).read_text(encoding="utf-8")
    for forbidden in ("_embed(", "embed_texts", "send_message",
                      "telegram", "tool_router", "web/app.js"):
        assert forbidden not in source, \
            f"LP-11-B не должен тянуть {forbidden}"
    assert "mca_exploration.merge_coverage" in source
    assert "task_call_kwargs" in source
    assert 'task_call_kwargs("mca.exploration")' in source


def test_no_second_topic_registry_ddl_in_job_module():
    from pathlib import Path
    source = Path(mtj.__file__).read_text(encoding="utf-8")
    assert "CREATE TABLE" not in source
    assert "mca_topics" in source  # чтение реестра LP-11-A
    assert "MCA_TOPICS_TABLE" in source
