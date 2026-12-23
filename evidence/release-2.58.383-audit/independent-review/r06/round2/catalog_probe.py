import importlib.util, json, sys
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e')
p=ROOT/'evidence/r06-personality-all-replies/scripts/behavioral_eval.py'
spec=importlib.util.spec_from_file_location('beh_cat',p); m=importlib.util.module_from_spec(spec); sys.modules['beh_cat']=m; spec.loader.exec_module(m)
class C:
    def __init__(self, model): self._chat_model=model; self._base_url='https://api.example/v1'
names=['meta-llama/llama-3.1-70b-instruct','llama-3.3-70b-versatile','llama3-70b','qwen-max','qwen-plus','qwq-32b','amazon.nova-pro-v1','amazon.nova-lite-v1','gpt-4o','claude-3-5-sonnet-20241022','mistral-large-latest','deepseek-chat','grok-2-latest','mystery-alpha']
out={'canonical':{n:m._canonical_model_name(n) for n in names}}
for g,j in [('gpt-4o','meta-llama/llama-3.1-70b-instruct'),('gpt-4o','amazon.nova-pro-v1'),('gpt-4o','qwen-max'),('meta-llama/llama-3.1-70b-instruct','claude-3-5-sonnet')]:
    out[f'{g} vs {j}']=m._judge_independence(C(g),C(j))
print(json.dumps(out,ensure_ascii=False,indent=2))
