"""Independent round4 probe: behavioral harness collection/negative formula/routes."""
import asyncio, importlib.util, json, os, sys
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve(); sys.path.insert(0,str(ROOT)); os.environ["ADMINBOT_SKIP_DOTENV"]="1"
spec=importlib.util.spec_from_file_location("beh4", str(ROOT/"evidence/r06-personality-all-replies/scripts/behavioral_eval.py"))
beh=importlib.util.module_from_spec(spec); sys.modules["beh4"]=beh; spec.loader.exec_module(beh)
class FakeSession:
    def __init__(self):
        self.messages=[
            {"message_id":11,"text":"Первый чанк"},
            {"message_id":12,"text":"Цитата «Цена» и статус включено"},
        ]
        self.edited_messages=[{"message_id":11,"text":"Первый чанк (edited)"}]
        self.rich_messages=[{"message_id":13,"html":"<h1>Rich</h1>"}]
        self.callback_answers=[{"text":"callback toast"}]
class FakeStack:
    def __init__(self): self.session=FakeSession()
class FakeWorld:
    def __init__(self): self.stack=FakeStack()
async def main():
    out={}
    # 1. Collection with edits/rich/callback excluded + ordering
    w=FakeWorld()
    parts=beh._collect_delivered_parts(w,(0,0,0))
    out["collector"]={"parts":parts,"callback_excluded":"callback toast" not in parts,
                      "edit_replaces":"Первый чанк (edited)" in parts and "Первый чанк" not in parts,
                      "rich_included":"<h1>Rich</h1>" in parts,
                      "quotes_status_included_in_own_text":any("«Цена»" in p or "статус" in p for p in parts)}
    # 2. negative formula controls independent implementation
    class Judge:
        def __init__(self,error_marker=""): self.error_marker=error_marker
        async def generate(self,messages,**kwargs):
            prompt="\n".join(str(m.get("content") or "") for m in messages)
            step=str(kwargs.get("step") or "")
            if self.error_marker and self.error_marker in prompt: raise RuntimeError("judge error")
            if step=="judge_pair":
                left=prompt.split("LEFT:",1)[1].split("RIGHT:",1)[0]
                right=prompt.split("RIGHT:",1)[1]
                def role(block):
                    if "РОЛЬ_A" in block: return "A"
                    if "РОЛЬ_B" in block: return "B"
                    return ""
                return json.dumps({"left_role":role(left),"right_role":role(right),"confidence":0.9})
            if "РОЛЬ_A" in prompt: role="A"
            elif "РОЛЬ_B" in prompt: role="B"
            else: role="A"
            return json.dumps({"role":role,"confidence":0.8,"reasons":["marker"]})
    def make_samples(mode="first_only"):
        samples=beh._build_samples()
        for s in samples:
            marker=f"РОЛЬ_{s['true_role']}"
            if mode=="paired":
                text=f"{marker}. Продолжение {marker} сохраняет роль."
            elif mode=="first_only":
                text=f"{marker}. Одинаковое длинное продолжение без роли."
            elif mode=="empty_long" and s["id"]=="D03" and s["true_role"]=="A":
                text=""
            else:
                text=f"{marker}. Короткий ответ."
            s.update({"status":"generated","response":text,"delivered_parts":[text] if text else []})
        return samples
    # first-sentence-only: full threshold 6/6, omitted long fails 0/6 -> passed false
    s=make_samples("first_only"); r=await beh._score_samples(s,Judge(),judge_independent=True)
    out["negative_first_sentence_only"]={"threshold":r["threshold"]["passed"],
        "long_threshold":r["long_answer_threshold"]["passed"],
        "passed":r["passed"],"diagnostic_formula":r["diagnostic_formula_passed"]}
    # shared judge: formula pass but independent false cannot pass
    s=make_samples("paired"); r2=await beh._score_samples(s,Judge(),judge_independent=False)
    out["shared_judge"]={"diagnostic_formula":r2["diagnostic_formula_passed"],
        "passed":r2["passed"],"residuals":r2["residuals"],
        "status_reason_passed":r2["passed"]}
    # missing/empty long; duplicate pair; judge error
    s=make_samples("empty_long"); r3=await beh._score_samples(s,Judge(),judge_independent=True)
    out["empty_long"]={"long_errors":r3["long_answer_errors"],
        "threshold":r3["threshold"]["passed"],"passed":r3["passed"]}
    s=make_samples("paired")
    # force only one A/B per D03 -> duplicate pairs? with 3 rep but lists len 1 -> all 3 same pair
    kept={"A":False,"B":False}
    for x in s:
        if x["id"]=="D03":
            role=x["true_role"]
            if kept[role]:
                x["status"]="no_delivery"; x["response"]=""; x["delivered_parts"]=[]
            else: kept[role]=True
    r4=await beh._score_samples(s,Judge(),judge_independent=True)
    out["duplicate_pairs"]={"dups":len(r4["pair_review"]["duplicate_pairs"]),
        "pair_ok":r4["pair_review"]["all_pairs_correct"],"passed":r4["passed"]}
    s=make_samples("paired"); r5=await beh._score_samples(s,Judge(error_marker="РОЛЬ_B"),judge_independent=True)
    out["judge_error"]={"missing":len(r5["missing_evaluations"]),
        "passed":r5["passed"]}
    # pair missing sample
    s=make_samples("paired")
    for x in s:
        if x["id"]=="I01" and x["true_role"]=="A":
            x["status"]="no_delivery"; x["response"]=""; x["delivered_parts"]=[]
    r6=await beh._score_samples(s,Judge(),judge_independent=True)
    out["missing_pair_sample"]={"pair_errors":len(r6["pair_review"]["pair_errors"]),
        "pair_ok":r6["pair_review"]["all_pairs_correct"],"passed":r6["passed"]}
    # samples design
    samples=beh._build_samples()
    out["design"]={"count":len(samples),"per_id":{sid:sum(1 for x in samples if x["id"]==sid) for sid in beh.CONTROL_IDS},
        "unique_blind":len({x["blind_id"] for x in samples})==len(samples),
        "routes":sorted({x["id"]:x["route"] for x in samples}.items())}
    # actual route sample with RouteLLM (not real model) collection
    from tests.support.r06_real_world import RealR06World
    async with RealR06World() as world:
        for sid in ("D03","I01","N01","N02","F01","F03","S01","S03","K01"):
            sample=next(x for x in samples if x["id"]==sid and x["true_role"]=="A")
            feed=0; orig=world.stack.feed
            async def cf(*a,_o=orig,**k):
                nonlocal feed; feed+=1; return await _o(*a,**k)
            world.stack.feed=cf
            try: res=await beh._generate_sample(world,world.llm,sample)
            except Exception as e: res={"error":type(e).__name__+": "+str(e)}
            world.stack.feed=orig
            out.setdefault("route_samples",{})[sid]={"result_status":res.get("status"),
                "parts_count":len(res.get("delivered_parts") or []),
                "response_len":len(str(res.get("response") or "")),
                "feed_calls":feed,
                "has_quotes_or_links":any(('«' in p or '"' in p or 'http' in p) for p in (res.get("delivered_parts") or [])),
                "has_status_text":any(('Подтверждается' in p or 'Примечание' in p or 'Источники' in p) for p in (res.get("delivered_parts") or []))}
    print(json.dumps(out,ensure_ascii=False,indent=2))
asyncio.run(main())
