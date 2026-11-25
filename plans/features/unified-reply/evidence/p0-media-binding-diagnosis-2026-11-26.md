# P0 — MEDIA/REPLY-TARGET BINDING: diagnosis (read-only)

Date: 2026-11-26. Lane: read-only diagnosis (owner input `plans/owner_inputs/2026-11-26-p0-direct-trigger-l1-media.md`, sha256 `528eac7f…2275b2`, §4).
Base: deployed `f2cb38c8412506261504b4000f7a7a53be143851` (2.58.247). Worktree: `WorkspaceData/worktrees/…/p0-media-binding-a02fe4e2ac9d-c4ab215b` (detached at base, registered).
No product/test/map/queue changes. No production access (no trace, no prod DB) — every claim below is from base source or a local reproduction.

## 1. Verdict

Vision transcript ownership is **not** the defect: assets and analyses are keyed by `(chat_id, tg_message_id, file_unique_id)` (`mca_vision.make_asset_id`, `services/mca_vision.py:2128`) and every consumer renders the block per row (`chat_context.collect_media_analysis_blocks`, `:453-505`; media evidence `media_readiness.MediaReadiness.evidence_block`, `:266-334`). Direct renders its history window from `smart_messages.text` (`direct_chat_service.py:19123-19195`; a media-only row becomes a `[медиа: …]` marker, never a description) and its per-message media markers only inside `<Current_Question>`; image descriptions are therefore never part of Direct's history — an image description can reach the Direct writer only through the per-turn media-evidence block or a tool result.

The defect is **target selection before that block is built**: Direct declares *any* other media (audio, voice, non-image document) to be "own image media", which creates a durable "waiting for an image" intent for a message that never asked about an image. Later, the first image in the chat is bound to that intent(s) and the worker sweep answers the **original audio track** with the image description. One photo can be bound to two intents because the ingest path calls the linking function twice.

Reproduced locally: 3 forwarded tracks → 3 phantom intents → 1 photo → **2** intents linked to it → 2 deliveries `reply_to=track` describing the same photo; the third intent is claimed by the photo's own turn, whose query becomes the track's ad caption.

## 2. What is already correct (must not be "fixed")

| Mechanism | Location | State |
|---|---|---|
| Media asset identity `(chat, tg msg, file_unique_id, variant)` | `services/mca_vision.py:2128-2146` | correct, one row per message/media |
| Per-row media block in history | `services/chat_context.py:453-505`, `:523-529` | keyed by `tg_message_id`; no cross-row reuse |
| `[медиа: …]` markers for own/reply media | `services/direct_chat_service.py:15172-15212` (`_current_question_source`), `media_marker.py:106-139` | transport-fact, per message |
| History window text | `direct_chat_service.py:19123-19195` (`_context_row_line`) | renders `smart_messages.text` (+ `[медиа: …]` marker for media-only rows); never an image description, no cross-message substitution |
| Media evidence block delivery | `direct_chat_service.py:15524-15607` | one block per turn, before `<Current_Question>` |
| Earlier-image reference (explicit "that photo" request) | `direct_chat_service.py:15261-15335` | requires: text turn, no own/reply media, vision-intent wording, **exactly one** image in window; otherwise no target |
| Live-turn reply anchor | `direct_chat_service.py:8018-8019` → `_send_direct_answer(..., message.message_id, …)` | anchored to the triggering event, not to "last message of window" |
| Update idempotence | `direct_chat_service.py:5823-5848` (`check_update_seen`, 24 h) | same update cannot produce a second turn |

There is no "last available media" cache and no chat-only cache of transcripts.

## 3. Confirmed causes

### C1 (primary) — non-image media is declared to be "own image media", creating a phantom image request

`DirectChatService._prepare_turn_media_evidence` classifies the turn with the transport media token, not with the presence of a *visual* asset:

- `direct_chat_service.py:15406` — `own_media = message_media_type(message) is not None`
- `direct_chat_service.py:15407` — `reply_media = message_media_type(reply) is not None`
- `direct_chat_service.py:15415-15418` — `is_media_dependent(query=…, own_media=own_media, reply_media=reply_media, …)`
- `media_readiness.py:864-894` — `is_media_dependent` returns `True` whenever `own_media` is true (the parameter means "own **image**", see its docstring and `media_readiness.py:1133-1138`, where the default is derived from `_assets_for_message`, an image-asset query)
- `media_marker.py:162-163` — audio/voice are media tokens, so the flag is `True`
- `mca_vision.py:1944-2028` — `extract_image_assets` yields nothing for audio/voice/non-image documents (cover art of `audio` is not an asset; only video/video_note previews are)

Consequences at `direct_chat_service.py:15491-15506`: because `resolve_target_media` finds no asset for the audio message, `association_status == ASSOC_MISSING`, and the turn unconditionally executes `media_readiness.register_pending_intent(..., question=<audio caption>, user_id=…)`. The intent is durable with a 30-min TTL (`media_readiness.py:98, 137-139, 899-933`).

Nobody validates that the turn asked about an image: for media-owning turns the word check (`mca_vision.vision_intent`) is bypassed entirely.

Observed (probe step 1): three forwarded tracks with caption `Нажми чтобы найти песню / Скидочный бот` →

```
tg=9001 transport='audio' image_assets=[]   readiness=('missing', True)
tg=9002 transport='audio' image_assets=[]   readiness=('missing', True)
tg=9003 transport='audio' image_assets=[]   readiness=('missing', True)
pending intents = 3   trigger=9001/9002/9003  question='Нажми чтобы найти песню…' linked=False
```

Same applies to voice messages and non-image documents; a reply to a track also counts as "reply media", so a reply to a track with no text (or with an image-word phrase) creates the same phantom intent.

### C2 (primary) — the pending intent is bound to *any* later image, and one image is bound to *two* intents

`media_readiness.link_pending_intent_for_message` (`:980-1049`):

- binds the newest unlinked intent of the **chat**; no message identity, no authorship, no relation to the request (`:992-1048`; only guard is "media must be newer than the request", `:1004-1005`);
- is called from **two** seams for the same incoming photo: `mca_vision.register_intake_assets` (`mca_vision.py:2151-2161`) and `mca_vision.enqueue_intake_jobs` (`:3510-3522`), both driven by `handlers/summary.py:613-617` (register then enqueue);
- each call links exactly one intent and `break`s, so one photo message links **two** different intents;
- `payload["user_id"]` (author of the request) is stored but never compared with the author of the incoming media.

Observed (probe steps 2-3, one photo `tg=9500`):

```
intake assets=['49e5…']  (link call #1)
enqueue_intake_jobs done  (link call #2)
linked intents after ONE photo: 2
  trigger=9001 same image tg=9500
  trigger=9002 same image tg=9500
sweep summary={'resumed': 2, ...}
SEND reply_to=9001 (image tg=9500)  question='Нажми чтобы найти песню…'
SEND reply_to=9002 (image tg=9500)  question='Нажми чтобы найти песню…'
   evidence: изображение msg:9500 — визуальное описание …: фото: человек с грилзами, VHS-эффекты
```

Plus the live variant (probe step 4): the photo's own turn claims the third intent (`claim_resume_for_turn`, `media_readiness.py:2032-2057` via `_claim_resume_intent`, `direct_chat_service.py:15341-15370`) and its query becomes the track's ad caption (`direct_chat_service.py:5776-5782`).

Probe step 6: a photo by a **different** author (`user_id=777`) still links a pending intent created by `user_id=4242` — contradicting the existing product rule "чужое фото не приписывается запросу" (`media_readiness.py:615-620`, `tests/test_evol_vision_sync_core.py::test_f2_foreign_photo_is_ambiguous_not_attributed`).

### C3 (mechanism, expected behaviour once C1/C2 are fixed) — the deferred answer is delivered as a reply to the request message

`direct_chat_service.py:15714-15776`, delivery at `:15766-15767` (`reply_to_message_id=trigger_id`). This anchor is the *correct* semantic for a genuine deferred request; it only looks wrong because C1 created a request out of a forwarded track. **Do not change this seam.**

## 4. Unconfirmed / residual

| Item | Status | What would confirm it |
|---|---|---|
| The exact production sequence (which photo, how many tracks, which chat config) | UNCONFIRMED — no prod trace/DB access in this lane | production logs `[media_readiness] pending intent linked \| chat=… \| trigger=… \| tg=…` and `[direct] deferred request resumed and delivered` around 26.11 |
| `VISION_ENABLED`/`flags.vision_enabled` were ON in that chat (prerequisite for the whole path; defaults are `MCA_VISION_ENABLED=true`, `VISION_ENABLED=false`) | UNCONFIRMED locally | prod effective state / hot config |
| A forwarded *text* whose caption literally contains a vision-intent phrase (`посмотри картинку`, `что на фото`) still registers an intent through the other branch (`direct_chat_service.py:15426-15446`) | UNCONFIRMED as an incident cause (observed ad captions contain no such phrase) | reproduction with such a caption; if in scope, the same provenance rule as §2 of the owner input can gate this branch |
| Duplicate/parallel processing of the same update | Ruled out as the repeat cause: update dedup exists (`:5823-5848`); the sweep is one worker loop (`mca_vision.py:4674-4690`) and consumes after delivery (`media_readiness.py:2211-2224`). A theoretical double-delivery exists if two sweeps run concurrently (claim happens after send), not observed and not needed to explain the repeats | two concurrent `resume_deferred_requests` runs in a test |
| `_resolve_earlier_image_markers` reusing the same image for successive *explicit* image requests inside 30 min (`:15261-15335`, window 1800 s) | By design for explicit requests ("что на фото?" with exactly one image); not a misbinding. Would matter only for turns that explicitly ask about an image | — |
| Audio message sharing `media_group_id` with photos (album) so `resolve_target_media` step 3.3 (`media_readiness.py:580-583`) attaches album images to the audio | UNCONFIRMED, no evidence mixed media groups reach this path | synthetic album test |

## 5. Minimal fixes (exact seams)

**F1 — classify "own/reply media" as visual media, not as any media** (fixes C1; single root cause, no new module/classifier):

`services/direct_chat_service.py:15405-15407` — replace the transport-token check with the canonical visual-asset helper already used by intake:

```python
from services import mca_vision as _mv            # lazy, as at :15292
reply = getattr(message, "reply_to_message", None)
own_media = bool(_mv.extract_image_assets(message))
reply_media = bool(_mv.extract_image_assets(reply)) if reply is not None else False
```

and pass the same booleans into `media_readiness.prepare_media_evidence(...)` (`:15463-15481`). Rationale: `extract_image_assets` is the exact predicate the registry uses (`mca_vision.py:1944-2028`), so "own image" means the same thing everywhere; it is transport-based (no registry race with the summary handler) and keeps photo/sticker/image-document/animation/video-preview behaviour byte-identical. Audio, voice and non-image documents stop being "media-dependent", so no intent is created, `_prepare_turn_media_evidence` returns `None` (all consumers already handle `None`: `:5962`, `:6914`).

Keep the intended "request, then photo" feature: for text turns it lives in the other branch (`:15426-15446`, `vision_intent(query)` + `register_pending_intent`) and is unaffected.

**F2 — bind an intent to one media message and to its author** (fixes C2; makes the existing "foreign photo is not attributed" rule hold for deferred requests too):

`services/media_readiness.py:980-1049`:
- idempotence per media message: before linking, skip if any active intent already has `linked.tg_message_id == tg_message_id` (one photo can serve one request, not two);
- authorship: accept `author_user_id` and skip intents whose payload `user_id` differs (same rule as `_same_author`/`foreign photo → no attribution`). Unknown author on either side → keep current structural behaviour (do not invent a block).

Both call sites pass the message author: `mca_vision.py:2157-2159` and `:3517-3520` (`author_user_id=int(getattr(getattr(message, "from_user", None), "id", 0) or 0) or None`).

Side benefit (same rule, no new code): the bot's own generated image, registered through `handlers/summary.py:451-453`, can no longer satisfy a participant's "сейчас скину" intent.

No changes to `resume_deferred_requests`, `resume_deferred_evidence`, reply anchoring, TTLs, retries or thresholds.

## 6. What must NOT change

- Initiative/Observer and natural comments on others' messages; forwarded material stays in context and memory (`_render_current_question` markers, history rows, `media_analysis` for turns that really carry an image, voice transcripts).
- `_resolve_earlier_image_markers` explicit-reference behaviour; `is_media_dependent` semantics; the "request → photo later" resume path for text requests; `reply_to = triggering message` for live turns and for genuine resumed requests.
- No new media store, parallel Vision contour, LLM check/judge, blacklist of ad phrases, TTL/cooldown/rate limit, or postprocessor.

## 7. Fix verification (bounded, deterministic)

1. Audio/voice/document-pdf turn → `_prepare_turn_media_evidence` returns `None`, `media_readiness._load_intents` stays empty (new regression test; today's `test_f1_direct_registers_intent_when_no_target` covers the text branch and must stay green).
2. Photo turn → unchanged: `association_status='resolved'`, evidence block present (photo/sticker/image-document/video-preview).
3. One photo + two pending intents → at most one intent linked per `tg_message_id`; a second `link_pending_intent_for_message` for the same message is a no-op.
4. Foreign-author photo does not link my pending intent; same-author photo still does.
5. Sweep with a genuine intent delivers exactly one reply to the request message (existing `test_sc24_restart_during_wait_resumes_once`, `test_f1_request_then_photo_resumes_once_via_worker_sweep` must stay green).
6. Optional end-to-end: 3 tracks + 1 photo → 0 deferred replies to tracks.

## 8. Reproduction (self-contained, throwaway)

Run from a base-SHA worktree with the project venv (`PYTHONPATH=<worktree>`, `PYTHONIOENCODING=utf-8`); writes a temp DB only.

```python
import asyncio, datetime as dt, os, tempfile
from aiogram.types import Chat, Message, PhotoSize, Audio, User

CHAT, USER, FOREIGN = -1007777770001, 4242, 777
CAP = "Нажми чтобы найти песню\nСкидочный бот"

def msg(tg, uid=USER, **kw):
    return Message(message_id=tg, chat=Chat(id=CHAT, type="supergroup"),
                   date=dt.datetime(2026, 11, 26, 12, 0, tzinfo=dt.timezone.utc),
                   from_user=User(id=uid, is_bot=False, first_name="S"), **kw)

def track(tg, uid=USER):
    return msg(tg, uid, audio=Audio(file_id=f"a{tg}", file_unique_id=f"u{tg}",
                                    duration=180, title="t", performer="p",
                                    file_size=1), caption=CAP)

def photo(tg, serial, uid=USER):
    return msg(tg, uid, photo=[PhotoSize(file_id=f"f{serial}",
                                         file_unique_id=f"q{serial}",
                                         width=800, height=600, file_size=1)])

async def main():
    from config.settings import settings
    object.__setattr__(settings, "VISION_ENABLED", True)   # prod effective state
    from services.database import DatabaseService
    from services import mca_vision, media_readiness as mr
    from services.direct_chat_service import DirectChatService, _message_user_text
    db = DatabaseService(os.path.join(tempfile.mkdtemp(), "d.db"))
    await db.initialize(); mca_vision.bind_runtime(db)
    svc = DirectChatService(memory=None, db=db, llm=object(), aliases=None)

    for tg in (9001, 9002, 9003):                       # 1) three tracks
        m = track(tg)
        r = await svc._prepare_turn_media_evidence(
            CHAT, m, query=_message_user_text(m), correlation_id=f"p{tg}")
        print(tg, "readiness:", r and (r.association_status, r.media_dependent))
    print("intents:", len(await mr._load_intents(db, CHAT)))   # -> 3

    p = photo(9500, 1)                                  # 2) one photo
    assets = await mca_vision.register_intake_assets(db, p)    # link #1
    await mca_vision.enqueue_intake_jobs(db, p, list(assets))  # link #2
    print("linked:", [(mr._intent_payload(j)["trigger_message_id"],
                       (mr._intent_payload(j).get("linked") or {}).get("tg_message_id"))
                      for j in await mr._load_intents(db, CHAT)])  # -> 2 linked

    for a in assets:                                    # 3) analysis ready
        aid = await db.record_media_analysis({
            "asset_id": a, "access_scope": mca_vision.access_scope_for(CHAT),
            "analysis_schema_version": mca_vision.ANALYSIS_SCHEMA_VERSION,
            "analyzer_provider": "dedicated", "analyzer_model": "test",
            "analyzer_config_revision": "c", "prompt_version": mca_vision.PROMPT_VERSION,
            "quality_profile": mca_vision.QUALITY_PROFILE_DEFAULT,
            "status": "running", "config_revision": "c", "revision": 1})
        await db.finish_media_analysis(aid, expected_revision=1, status="ready",
                                       ocr_blocks=[{"text": "грилзы", "channel": "untrusted_data"}],
                                       visual_description="фото: грилзы, VHS")
    sent = []
    async def resume(intent, states):
        sent.append((intent["trigger_message_id"], intent["tg_message_id"])); return True
    print(await mr.resume_deferred_requests(db, chat_id=CHAT, resume=resume))
    print("deliveries:", sent)                          # -> [(9001,9500),(9002,9500)]
    await db.close(); os._exit(0)

asyncio.run(main())
```

Exact output of the script above on base `f2cb38c84` (run from the diagnosis worktree; console encoding is irrelevant, values are ASCII/ids):

```
9001 readiness: ('missing', True)
9002 readiness: ('missing', True)
9003 readiness: ('missing', True)
intents: 3
linked: [(9001, 9500), (9002, 9500), (9003, None)]
{'resumed': 2, 'terminal': 0, 'waiting': 0, 'failed': 0}
deliveries: [(9001, 9500), (9002, 9500)]
```

The fuller run of the same scenario (tracks → photo → sweep → live-turn claim → negative control → foreign author) produced:

```
== 1) three forwarded tracks through the real Direct turn seam
  tg=9001 transport='audio' image_assets=[]  query='Нажми чтобы найти песню\nСкидочный бот'
    readiness=('missing', True)
  … same for 9002, 9003
  pending intents = 3
== 2) one unrelated PHOTO (same author) arrives
  intake assets=['49e5222db05b7e33d4d27a25a8140c04']  (link call #1)
  enqueue_intake_jobs done  (link call #2)
  linked intents after ONE photo: 2   trigger=9001 image=9500 / trigger=9002 image=9500
== 3) analysis ready, real worker sweep
  sweep summary={'resumed': 2, 'terminal': 0, 'waiting': 0, 'failed': 0}
  SEND reply_to=9001 (image tg=9500) … изображение msg:9500 — визуальное описание … VHS-эффекты
  SEND reply_to=9002 (image tg=9500) … тот же блок
== 4) live photo turn claims the remaining track intent
  claim -> trigger=9003   photo-turn query becomes: 'Нажми чтобы найти песню\nСкидочный бот'
== 5) negative control
  is_media_dependent(audio caption, own_media=False) = False
  is_media_dependent(photo caption, own_media=True) = True
== 6) foreign author photo links a user's pending intent
  intent(trigger=9801, user_id=4242) linked to foreign photo: True -> tg=9802
```

## 9. Limitations and cleanup

- No production trace, log or DB was read (lane rule). The incident's exact message ids, photo count and per-chat flags remain unverified; the mechanism above reproduces the reported observable exactly (same image described in replies to several different tracks).
- Console output of the probe is cp866-mangled in Windows PowerShell; the UTF-8 log was verified via `unicode_escape` (Cyrillic intact). The probe run directory was closed with `workflow_housekeeping.py run-close --apply`, the experiment worktree was removed with `git worktree remove` and `unit-close --apply` (`cleanup_complete: true`); the script above is the durable copy.
