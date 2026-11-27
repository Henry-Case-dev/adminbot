import asyncio, json, os, sys
os.environ["ADMINBOT_SKIP_DOTENV"]="1"
for k in ("DIRECT_ORCHESTRATOR_MAX_STEPS","DIRECT_ORCHESTRATOR_MAX_TOTAL_TOKENS","DIRECT_ORCHESTRATOR_MAX_METERED_CALLS","MCA_TOOL_MAX_TOTAL_CALLS","MCA_TOOL_MAX_METERED_CALLS","DIRECT_ORCHESTRATOR_MAX_TIME_SECONDS"):
    os.environ.pop(k,None)
sys.path.insert(0,os.getcwd())
import services.direct_execution as dx

SAFETY=120
class LLM:
    def __init__(self): self.calls=0
    async def generate(self, messages, **kw):
        self.calls+=1
        if self.calls>SAFETY: raise AssertionError("UNBOUNDED>%d"%SAFETY)
        return json.dumps({"action":"call_tool","tool":"execute_web_search",
                           "arguments":{"query":"q-%d"%self.calls},"reason":"new"})
class Router:
    def __init__(self): self.dispatched=[]
    async def dispatch(self, name, arguments, ctx):
        self.dispatched.append(name)
        return "data %d\nhttps://example.com/%d"%(len(self.dispatched),len(self.dispatched))
class Limits:
    def __init__(self, on): self.budgets_enabled=on

def plan(): return type("P",(),{"execution_mode":"adaptive_tool_chain"})()

async def run(on, env=None, window=None):
    for k in ("DIRECT_ORCHESTRATOR_MAX_STEPS","DIRECT_ORCHESTRATOR_MAX_TOTAL_TOKENS"):
        os.environ.pop(k,None)
    if env: os.environ["DIRECT_ORCHESTRATOR_MAX_STEPS"]=str(env)
    orig_limits=dx.resolve_chain_limits_for
    async def _lim(chat_id): return Limits(on)
    dx.resolve_chain_limits_for=_lim
    injected=None
    if window is not None:
        injected=window
        orig_res=dx.resolve_orchestrator_budget
        async def _res(*, llm):
            b=dx.orchestrator_budget_for_window(window)
            return b
        dx.resolve_orchestrator_budget=_res
    llm=LLM(); router=Router()
    try:
        r=await dx.run_adaptive_chain(llm=llm,router=router,ctx=None,plan=plan(),
            query="research",tool_schemas=[{"function":{"name":"execute_web_search","description":"d"}}],
            chat_id=1,correlation_id="probe")
        out={"calls":llm.calls,"dispatched":len(router.dispatched),
             "reason":r.chain_meta.get("reason"),"degraded":bool(r.degraded),
             "meta_max_steps":r.chain_meta.get("max_steps"),
             "window":r.chain_meta.get("window_tokens"),
             "window_source":r.chain_meta.get("window_source"),
             "limits_enforced":r.chain_meta.get("limits",{}).get("limits_enforced"),
             "evidence":len(r.evidence_sources),
             "ctx_facts":r.tool_context.count("data ")}
    except AssertionError as e:
        out={"calls":llm.calls,"dispatched":len(router.dispatched),"reason":str(e),
             "degraded":None,"meta_max_steps":None,"evidence":None,"ctx_facts":None}
    finally:
        dx.resolve_chain_limits_for=orig_limits
        if injected is not None: dx.resolve_orchestrator_budget=orig_res
    return out

async def main():
    rows=[]
    rows.append(("budgetsON/env-unset/window131072", await run(True, None, 131072)))
    rows.append(("budgetsON/env25/window131072", await run(True, 25, 131072)))
    rows.append(("budgetsON/env3/window131072", await run(True, 3, 131072)))
    rows.append(("budgetsOFF/env3/window131072", await run(False, 3, 131072)))
    rows.append(("budgetsOFF/env25/window131072", await run(False, 25, 131072)))
    rows.append(("budgetsOFF/env-unset/window0(resolver-down)", await run(False, None, 0)))
    for name,o in rows:
        print(name,"->",json.dumps(o,ensure_ascii=False))
asyncio.run(main())
