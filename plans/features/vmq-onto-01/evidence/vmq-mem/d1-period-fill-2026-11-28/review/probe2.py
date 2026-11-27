import asyncio, json, sys, calendar, os
root = sys.argv[1]; sys.path.insert(0, root); os.chdir(root)
from services.direct_chat_service import DirectChatService
CHAT, UID = -100, 7
def ts(y): return calendar.timegm((y, 6, 1, 12, 0, 0, 0, 0, 0))
def base(n, start=9100):
    return [{"id": start+k, "fact": f"cur{k}", "origin": "chat_history",
             "status": "confirmed", "rag_ts": ts(2026), "message_timestamp": ts(2026),
             "chat_id": CHAT} for k in range(n)]
old = {"id": 5567, "fact": "old", "rag_ts": ts(2025), "message_timestamp": ts(2025),
       "origin": "history_import", "period_fill": True, "status": "confirmed", "chat_id": CHAT}
class Stub:
    def __init__(self, about, subject): self.a, self.s = about, subject
    async def get_user_context_facts(self, *a, **k): return list(self.a)
    async def get_subject_profile_facts(self, *a, **k): return list(self.s)
async def main():
    svc = DirectChatService(memory=object(), db=None, llm=None, aliases=None)
    # (h) admissible profile row is a duplicate of a row already present in base
    dup = {"id": 9103, "fact": "dup", "origin": "chat_history", "status": "confirmed",
           "rag_ts": ts(2026), "message_timestamp": ts(2026), "chat_id": CHAT,
           "subject_role": "subject"}
    rows = base(8) + [old]
    out = await svc._rag_append_profile_rows(Stub([], [dup]), rows, CHAT,
        "расскажи, что за человек Вася, по его сообщениям", "Вася", UID, 10, allow_replace=True)
    print(json.dumps({"case": "h_duplicate_admissible", "ids": [r.get("id") for r in out],
                      "old_kept": any(r.get("id") == 5567 for r in out),
                      "period_fill": [r.get("id") for r in out if r.get("period_fill")]}, ensure_ascii=False))
asyncio.run(main())
