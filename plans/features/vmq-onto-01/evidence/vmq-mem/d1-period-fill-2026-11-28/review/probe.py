import asyncio, json, sys, calendar, os
root = sys.argv[1]
sys.path.insert(0, root)
os.chdir(root)
from services.direct_chat_service import DirectChatService

CHAT, UID = -100, 7
def ts(y): return calendar.timegm((y, 6, 1, 12, 0, 0, 0, 0, 0))

def fact(i, origin, year=2026, subj=False, authored=False):
    r = {"id": i, "fact": f"f{i}", "rag_ts": ts(year), "message_timestamp": ts(year),
         "created_at": ts(year), "origin": origin, "status": "confirmed",
         "chat_id": CHAT, "target_user": "Вася", "tg_message_id": i}
    if subj: r["subject_role"] = "subject"
    if authored: r["authored_by_subject"] = True
    return r

def base(n, start=9100):
    return [{"id": start + k, "fact": f"cur{k}", "origin": "chat_history",
             "status": "confirmed", "rag_ts": ts(2026), "message_timestamp": ts(2026),
             "chat_id": CHAT} for k in range(n)]

class Stub:
    def __init__(self, about, subject):
        self.a, self.s = about, subject
    async def get_user_context_facts(self, *a, **k): return None if self.a is None else list(self.a)
    async def get_subject_profile_facts(self, *a, **k):
        return None if self.s is None else list(self.s)

QUERY = "расскажи, что за человек Вася, по его сообщениям"

async def run(name, rows, about, subject, allow_replace=True, limit=10, subj_name="Вася"):
    svc = DirectChatService(memory=object(), db=None, llm=None, aliases=None)
    out = await svc._rag_append_profile_rows(
        Stub(about, subject), rows, CHAT, QUERY, subj_name, UID, limit,
        allow_replace=allow_replace)
    return {"case": name, "ids": [r.get("id") for r in out],
            "period_kept": [r.get("id") for r in out if r.get("period_fill")],
            "base_prefix_ok": [r.get("id") for r in out[:len(rows)]] == [r.get("id") for r in rows]}

async def main():
    res = []
    old = lambda i, y: {"id": i, "fact": f"old{i}", "rag_ts": ts(y),
                        "message_timestamp": ts(y), "origin": "history_import",
                        "period_fill": True, "status": "confirmed", "chat_id": CHAT}
    bot = lambda i, y=2026: fact(i, "bot_direct_reply", y, subj=True)
    neutral = lambda i, y=2026: fact(i, "chat_history", y, subj=True)
    # (a) bound profile, all bot-origin, no older row in rows
    res.append(await run("a_bot_only_no_old", base(10), [], [bot(5001)]))
    # (a2) bound profile, all bot-origin, older row present -> D1 seam
    res.append(await run("a_bot_only_with_old", base(8) + [old(5567, 2025)], [], [bot(5001)]))
    # (a3) mix: subject rows bot-only but about rows also bot
    res.append(await run("a3_bot_only_two_profiles", base(8) + [old(5567, 2025)],
                         [bot(5002)], [bot(5001)]))
    # (b) admissible profile + older row
    res.append(await run("b_admissible_with_old", base(8) + [old(5567, 2025)], [], [neutral(5001)]))
    # (c) allow_replace=False (free slots)
    res.append(await run("c_no_replace_with_old", base(8) + [old(5567, 2025)], [],
                         [neutral(5001)], allow_replace=False))
    # (c2) allow_replace=False, profile bot-only
    res.append(await run("c2_no_replace_bot_only", base(8) + [old(5567, 2025)], [],
                         [bot(5001)], allow_replace=False))
    # (d) two older periods, one slot (limit=5 -> budget 1)
    res.append(await run("d_two_old_one_slot",
                         base(3) + [old(5567, 2025), old(5568, 2024)], [],
                         [neutral(5001), neutral(5002)], limit=5))
    # (e) empty/None profile
    res.append(await run("e_empty_profile", base(8) + [old(5567, 2025)], [], []))
    res.append(await run("e2_none_profile", base(8) + [old(5567, 2025)], None, None))
    res.append(await run("e3_no_subject_name", base(8) + [old(5567, 2025)], [],
                         [neutral(5001)], subj_name=""))
    # (f) free-slot path full rows (early return)
    res.append(await run("f_full_no_replace", base(10), [], [neutral(5001)], allow_replace=False))
    # (g) authored_by_subject generic profile (bound without subject_role)
    res.append(await run("g_authored_bound", base(8) + [old(5567, 2025)],
                         [fact(5003, "bot_direct_reply", 2026, authored=True)], []))
    print(json.dumps(res, ensure_ascii=False, indent=1))

asyncio.run(main())
