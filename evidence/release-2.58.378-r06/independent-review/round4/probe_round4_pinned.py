"""Independent round4 probe: pinned snapshot truth, settings whole-read timeout, compound holders."""
import asyncio, copy, json, os, sys, time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve(); sys.path.insert(0,str(ROOT)); os.environ["ADMINBOT_SKIP_DOTENV"]="1"
class Hot:
 def __init__(self,v): self.vals=dict(v)
 def get(self,k,d=None): return self.vals.get(k,d)
class Cache:
 def __init__(self): self.storage={}; self.checked_delay=0.0; self.fresh_delay=0.0; self.checked_ok=True; self.calls=[]
 def ensure(self,c): return self.storage.setdefault(int(c),{"overrides":{}})
 async def get_chat_params(self,c): self.calls.append("read"); return copy.deepcopy(self.ensure(c))
 async def get_chat_params_checked(self,c):
  self.calls.append("checked")
  if self.checked_delay: await asyncio.sleep(self.checked_delay)
  if not self.checked_ok: return copy.deepcopy(self.ensure(c)), False
  return copy.deepcopy(self.ensure(c)), True
 async def get_chat_params_fresh(self,c):
  self.calls.append("fresh")
  if self.fresh_delay: await asyncio.sleep(self.fresh_delay)
  return copy.deepcopy(self.ensure(c)), "ts", True
 async def invalidate_chat(self,c): pass
class LLM:
 def __init__(self): self.calls=[]; self.responder=None
 def _sys(self,msgs): return "\n".join(str(m.get("content") or "") for m in msgs if m.get("role")=="system")
 def _usr(self,msgs):
  us=[str(m.get("content") or "") for m in msgs if m.get("role")=="user"]
  return us[-1] if us else ""
 async def generate(self,messages,**kw):
  call={"messages":[dict(m) for m in messages],"kwargs":dict(kw),"system":self._sys(messages),"user":self._usr(messages)}
  self.calls.append(call)
  if self.responder: return await self.responder(messages,kw,call)
  import re
  toks=list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}",call["user"])))
  return "В роли: " + " ".join(toks)
 async def generate_background(self,messages,**kw): return await self.generate(messages,**kw)
async def main():
 from services import prompt_composer as pc, chat_params, hot_config as hot
 from services import shop_personality_session as sps
 from services.shop_personality_session import PERSONALITY_OVERRIDE_KEY, build_override
 from services.llm_client import set_default_chat_llm, get_default_chat_llm
 chat=-100777555; roleA="РОЛЬ_PIN_A"; roleB="РОЛЬ_PIN_B"
 cache=Cache()
 hot.set_config_cache(Hot({"character.core":{"enabled":True,"detail_level":"full","full_text":"BASE_O","compact_text":"BASE_O"},
  "character.expression":{"enabled":True,"profanity":"off","wit":"none","sharpness":"soft","verbosity":"normal"},
  "flags.unified_composer_enabled":True,"flags.character_core_enabled":True,
  "flags.speech_style_policy_enabled":True,"flags.persona_enabled":True,
  "flags.character_layers_enabled":True,"flags.humor_library_enabled":False,
  "flags.humor_craft_enabled":False,"flags.expression_examples_enabled":False,
  "flags.smart_verbalizer_modes_enabled":False,"flags.response_plan_enabled":True}))
 chat_params.set_chat_params_cache(cache)
 old_default=get_default_chat_llm(); llm=LLM(); set_default_chat_llm(llm)
 clock=[1_800_000_000.0]; old_now=sps._now; sps._now=lambda: clock[0]; pc.reset_state()
 out={}
 def set_doc(text,order="oA"):
  cache.ensure(chat)["overrides"][PERSONALITY_OVERRIDE_KEY]=build_override(
   order_id=order,directive_id="d-"+order,core_text=text,expires_at=clock[0]+3600,
   revision=1,chat_id=chat)
 def clear_doc(): cache.ensure(chat)["overrides"].pop(PERSONALITY_OVERRIDE_KEY,None)
 try:
  # pin O then buy A
  refs_o=await pc.turn_snapshot(chat,"pin-o")
  o_before=await pc.temporary_personality_active(chat,run_id="pin-o")
  set_doc(roleA,"oA")
  o_pinned=await pc.temporary_personality_active(chat,run_id="pin-o")
  new_a=await pc.temporary_personality_active(chat,run_id="pin-new-a")
  # pinned authorial should fallback exact with zero model call
  llm.responder=None; llm.calls.clear()
  voiced_pinned=await pc.authorial_template(chat_id=chat,llm=llm,template="Точный текст.",
      instruction="x",situation="Точный текст.",run_id="pin-o")
  pinned_calls=len(llm.calls)
  llm.calls.clear()
  voiced_new=await pc.authorial_template(chat_id=chat,llm=llm,template="Точный текст.",
      instruction="x",situation="Точный текст.",run_id="pin-new-a")
  new_calls=len(llm.calls)
  # pin A then cancel
  refs_a=await pc.turn_snapshot(chat,"pin-a")
  clear_doc()
  a_after_cancel=await pc.temporary_personality_active(chat,run_id="pin-a")
  new_after_cancel=await pc.temporary_personality_active(chat,run_id="pin-after-cancel")
  # A pin then replace A->B
  set_doc(roleA,"oA2"); await pc.turn_snapshot(chat,"pin-a2")
  set_doc(roleB,"oB")
  a2_after_replace=await pc.temporary_personality_active(chat,run_id="pin-a2")
  refs_a2=await pc.turn_snapshot(chat,"pin-a2")
  refs_b=await pc.turn_snapshot(chat,"pin-b")
  new_b=await pc.temporary_personality_active(chat,run_id="pin-b")
  # expiry between parts: pin A active, advance past expiry
  clock[0]+=3601
  a_expired_pinned=await pc.temporary_personality_active(chat,run_id="pin-a2")
  new_expired=await pc.temporary_personality_active(chat,run_id="pin-expired")
  # compose on pinned expired A still uses A exactly once; new uses O
  sys_pinned,man_pinned=await pc.compose_speech_system(chat_id=chat,writer="l2_writer",run_id="pin-a2",
   base_prompt="БАЗА",base_source="code",profile=pc.PROFILE_SPEECH_PLAIN,channel="plain",
   html_safe=False,include_mode_block=False,include_speech_base=True,identity_text="")
  sys_new,man_new=await pc.compose_speech_system(chat_id=chat,writer="l2_writer",run_id="pin-expired",
   base_prompt="БАЗА",base_source="code",profile=pc.PROFILE_SPEECH_PLAIN,channel="plain",
   html_safe=False,include_mode_block=False,include_speech_base=True,identity_text="")
  out["pinned"]={
   "O_before_false":o_before is False,
   "O_pinned_after_buy_false":o_pinned is False,
   "new_after_buy_true":new_a is True,
   "pinned_authorial_exact_fallback":(voiced_pinned=="Точный текст." and pinned_calls==0),
   "new_authorial_role_voiced":("В роли:" in voiced_new and new_calls==1),
   "A_pinned_true_after_cancel":a_after_cancel is True,
   "new_after_cancel_false":new_after_cancel is False,
   "A2_pinned_true_after_B_replace":a2_after_replace is True,
   "A2_snapshot_core_is_A":str(getattr(getattr(refs_a2,"core",None),"text",""))==roleA,
   "B_snapshot_core_is_B":str(getattr(getattr(refs_b,"core",None),"text",""))==roleB,
   "new_after_replace_true":new_b is True,
   "expired_pinned_A_true":a_expired_pinned is True,
   "new_expired_false":new_expired is False,
   "expired_pinned_compose_roleA_once":sys_pinned.count(roleA)==1 and sys_pinned.count(roleB)==0,
   "expired_pinned_manifest_core":man_pinned.core_lineage if hasattr(man_pinned,"core_lineage") else None,
   "new_expired_compose_no_role":(roleA not in sys_new and roleB not in sys_new),
  }
  # settings read timeout whole read + absent vs unavailable + pinned no reread
  pc.reset_state(); clear_doc(); cache.calls.clear()
  cache.checked_delay=0.4; cache.checked_ok=True
  old_timeout=pc._PERSONALITY_READ_TIMEOUT; pc._PERSONALITY_READ_TIMEOUT=0.05
  try:
   t0=time.monotonic(); ref_timeout=await pc.resolve_core_ref(chat); elapsed=round(time.monotonic()-t0,3)
   cache.checked_delay=0.0; cache.checked_ok=False
   ref_unavail=await pc.resolve_core_ref(chat)
   cache.checked_ok=True
   ref_absent=await pc.resolve_core_ref(chat)
  finally:
   pc._PERSONALITY_READ_TIMEOUT=old_timeout; cache.checked_delay=0.0; cache.checked_ok=True
  # pinned settings call must not reread cache at all
  pc.reset_state(); set_doc(roleA,"oS"); await pc.turn_snapshot(chat,"pin-s"); cache.calls.clear()
  pinned_active=await pc.temporary_personality_active(chat,run_id="pin-s")
  out["settings"]={
   "timeout_elapsed":elapsed,
   "timeout_state":ref_timeout.resolution_state,"timeout_degraded":bool(ref_timeout.degraded),
   "timeout_degradation":getattr(ref_timeout,"degradation",""),
   "unavail_state":ref_unavail.resolution_state,"unavail_degraded":bool(ref_unavail.degraded),
   "unavail_degradation":getattr(ref_unavail,"degradation",""),
   "absent_state":ref_absent.resolution_state,"absent_degraded":bool(ref_absent.degraded),
   "pinned_active":pinned_active,"pinned_cache_calls":list(cache.calls),
  }
  # compound holders compose/preserve valid parallel
  from services.shop_personality_session import overlay_holders, personality_state, active_personality, compose_overlay, remove_overlay_holder
  raw={"status":"active","enabled":True,"source":"temporary","holders":[
   {"order_id":"nan","core_text":roleA,"expires_at":float("nan")},
   {"order_id":"inf","core_text":roleA,"expires_at":float("inf")},
   {"order_id":"good","core_text":roleB,"expires_at":1000}]}
  comp=compose_overlay([{"order_id":"bad","core_text":roleA,"expires_at":float("nan")},
                        {"order_id":"good","core_text":roleB,"expires_at":1000}],now=500,chat_id=chat)
  comp_bad=compose_overlay([{"order_id":"bad","core_text":roleA,"expires_at":float("nan")}],now=500,chat_id=chat)
  out["compound"]={
   "live_ids":[h["order_id"] for h in overlay_holders(raw,now=500)],
   "active_text":(active_personality(raw,now=500) or {}).get("core_text"),
   "state":personality_state(raw,now=500),
   "compose_keeps_good":bool(comp and (active_personality(comp,now=500) or {}).get("core_text")==roleB
      and [h["order_id"] for h in overlay_holders(comp,now=500)]==["good"]),
   "compose_bad_none":comp_bad is None,
  }
 finally:
  sps._now=old_now; set_default_chat_llm(old_default); pc.reset_state()
 print(json.dumps(out,ensure_ascii=False,indent=2,default=str))
asyncio.run(main())
