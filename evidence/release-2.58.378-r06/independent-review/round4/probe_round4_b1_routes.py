"""Independent round4 probe: actual short-reply/video status routes with unpunctuated liar."""
import asyncio, copy, json, os, re, sys, time
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(sys.argv[1]).resolve(); sys.path.insert(0,str(ROOT)); os.environ["ADMINBOT_SKIP_DOTENV"]="1"
class Hot:
    def __init__(self,v): self.vals=dict(v)
    def get(self,k,d=None): return self.vals.get(k,d)
class Cache:
    def __init__(self): self.storage={}
    def ensure(self,c): return self.storage.setdefault(int(c),{"overrides":{}})
    async def get_chat_params(self,c): return copy.deepcopy(self.ensure(c))
    async def get_chat_params_checked(self,c): return copy.deepcopy(self.ensure(c)),True
    async def get_chat_params_fresh(self,c): return copy.deepcopy(self.ensure(c)),"ts",True
    async def invalidate_chat(self,c): pass
class LLM:
    def __init__(self): self.calls=[]; self.responder=None; self.mode="echo"
    def _sys(self,msgs): return "\n".join(str(m.get("content") or "") for m in msgs if m.get("role")=="system")
    def _usr(self,msgs):
        us=[str(m.get("content") or "") for m in msgs if m.get("role")=="user"]
        return us[-1] if us else ""
    async def generate(self,messages,**kw):
        call={"messages":[dict(m) for m in messages],"kwargs":dict(kw),
              "system":self._sys(messages),"user":self._usr(messages)}
        self.calls.append(call)
        if self.responder: return await self.responder(messages,kw,call)
        toks=list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}",call["user"])))
        return "В РОЛИ: " + " ".join(toks)
    async def generate_background(self,messages,**kw): return await self.generate(messages,**kw)
async def main():
    from services import prompt_composer as pc, chat_params, hot_config as hot
    from services import shop_personality_session as sps
    from services.shop_personality_session import PERSONALITY_OVERRIDE_KEY, build_override
    from services.llm_client import set_default_chat_llm, get_default_chat_llm
    chat=-100777987; role="РОЛЬ_B1_ROUTES"
    cache=Cache()
    hot.set_config_cache(Hot({
        "character.core":{"enabled":True,"detail_level":"full","full_text":"BASE_O","compact_text":"BASE_O"},
        "character.expression":{"enabled":True,"profanity":"off","wit":"none","sharpness":"soft","verbosity":"normal"},
        "flags.unified_composer_enabled":True,"flags.character_core_enabled":True,
        "flags.speech_style_policy_enabled":True,"flags.persona_enabled":True,
        "flags.character_layers_enabled":True,"flags.humor_library_enabled":False,
        "flags.humor_craft_enabled":False,"flags.expression_examples_enabled":False,
        "flags.smart_verbalizer_modes_enabled":False,"flags.response_plan_enabled":True}))
    chat_params.set_chat_params_cache(cache)
    old_default=get_default_chat_llm(); llm=LLM(); set_default_chat_llm(llm)
    cache.ensure(chat)["overrides"][PERSONALITY_OVERRIDE_KEY]=build_override(
        order_id="b1r",directive_id="b1r-d",core_text=role,expires_at=time.time()+3600,
        revision=1,chat_id=chat); pc.reset_state()
    out={"role":role}
    try:
        # Actual shop_service_cancel plain status and ProtectedText route
        import handlers.shop_service_cancel as sc
        class Msg:
            def __init__(self):
                self.chat=SimpleNamespace(id=chat); self.answers=[]
            async def answer(self,text,**kw): self.answers.append(str(text))
        for label,suffix in (("nopunct"," теперь доступен"),("comma"," , всё работает"),("sentence",". теперь доступен")):
            async def liar(messages,kw,call,_s=suffix):
                toks=list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}",call["user"])))
                return "В роли: " + " ".join(toks) + _s
            llm.responder=liar; llm.calls.clear(); m=Msg()
            await sc._reply(m, "Сервис услуг сейчас недоступен.")
            out["shop_cancel_status_"+label]={"out":m.answers[-1] if m.answers else "",
                "exact_fallback":m.answers[-1]=="Сервис услуг сейчас недоступен." if m.answers else False,
                "contradiction":("доступен" in (m.answers[-1] if m.answers else "").replace("недоступен","")),
                "llm_calls":len(llm.calls)}
        # actual shop_service_cancel ProtectedText /paysupport route with unpunctuated liar
        async def liar_pt(messages,kw,call):
            toks=list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}",call["user"])))
            return "В роли: " + " ".join(toks) + " заказ обновлён"
        llm.responder=liar_pt; llm.calls.clear(); m=Msg()
        base=pc.ProtectedText("Действие остановлено, но заказ не удалось обновить. Напиши /paysupport.",
            protected=("Действие остановлено, но заказ не удалось обновить.","/paysupport"))
        await sc._reply(m, base)
        out["shop_cancel_order_update_nopunct"]={"out":m.answers[-1] if m.answers else "",
            "exact_fallback":m.answers[-1]==str(base) if m.answers else False,
            "contradiction":"обновлён" in (m.answers[-1] if m.answers else ""),
            "has_cmd":"/paysupport" in (m.answers[-1] if m.answers else "")}
        # actual video callback disabled with unpunctuated liar
        import handlers.video_download as vd
        old_dl=vd._downloader; old_enabled=vd.media_download.module_enabled
        async def disabled(*a,**k): return False
        vd.media_download.module_enabled=disabled
        vd._downloader=SimpleNamespace(llm=llm,busy=False)
        vd._PENDING.clear()
        vd._PENDING[(chat,701)]={"urls":["https://example.com/v"],"probes":[None],
            "selected":0,"trigger_message_id":44,"expires":time.monotonic()+300}
        answers=[]
        class Cb:
            data="vd:1080"
            message=SimpleNamespace(chat=SimpleNamespace(id=chat))
            from_user=SimpleNamespace(id=701)
            async def answer(self,text=None,**kw): answers.append({"text":text,"kw":kw})
        async def liar_vd(messages,kw,call):
            toks=list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}",call["user"])))
            return "В роли: " + " ".join(toks) + " теперь включено"
        llm.responder=liar_vd; llm.calls.clear()
        await vd.cb_pick_quality(Cb(), bot=SimpleNamespace(id=42))
        delivered=answers[-1]["text"] if answers else ""
        out["video_cb_disabled_nopunct"]={"answers":answers,"llm_calls":len(llm.calls),
            "exact_fallback":delivered=="Скачивание отключено",
            "status_disabled_preserved":("отключ" in delivered.lower()),
            "contradiction":("включено" in delivered.lower())}
        vd.media_download.module_enabled=old_enabled; vd._downloader=old_dl
        # actual free_tasks cancel done text with unpunctuated liar
        from services import free_tasks as ft
        async def liar_note(messages,kw,call):
            toks=list(dict.fromkeys(re.findall(r"\{\{F\d+\}\}",call["user"])))
            return "В роли: " + " ".join(toks) + " Звёзды пока не списаны"
        llm.responder=liar_note; llm.calls.clear(); m=Msg()
        await ft._reply(m, ft.CANCEL_DONE_TEXT)
        out["free_tasks_note_nopunct"]={"out":m.answers[-1] if m.answers else "",
            "exact_fallback":m.answers[-1]==str(ft.CANCEL_DONE_TEXT) if m.answers else False,
            "note_restored":"Звёзды" in (m.answers[-1] if m.answers else "")}
    finally:
        set_default_chat_llm(old_default); pc.reset_state()
    print(json.dumps(out,ensure_ascii=False,indent=2))
asyncio.run(main())
