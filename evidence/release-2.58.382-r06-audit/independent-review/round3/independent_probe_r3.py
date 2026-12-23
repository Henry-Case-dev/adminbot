import importlib.util, json, os, sys
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e')
p=ROOT/'evidence/r06-personality-all-replies/scripts/behavioral_eval.py'
spec=importlib.util.spec_from_file_location('beh_r3',p); m=importlib.util.module_from_spec(spec); sys.modules['beh_r3']=m; spec.loader.exec_module(m)
class C:
    def __init__(self, model='', base='https://api.example/v1', fb='', fbb=''):
        self._chat_model=model; self._base_url=base
        if fb: self._fallback_model=fb; self._fallback_base_url=fbb or base
known={
 'meta-llama/llama-3.1-70b-instruct':'llama-3-1-70b-instruct',
 'llama-3.3-70b-versatile':'llama-3-3-70b-versatile',
 'Meta-Llama/Llama_3.1_70B_Instruct':'llama-3-1-70b-instruct',
 'qwen-max':'qwen-max','qwen-plus':'qwen-plus','Qwen/Qwen2.5-72B-Instruct':'qwen2-5-72b-instruct',
 'qwq-32b':'qwq-32b','amazon.nova-pro-v1':'amazon-nova-pro-v1','amazon.nova-lite-v1':'amazon-nova-lite-v1',
 'amazon/nova-pro':'amazon-nova-pro','aws/nova-pro-v1':'amazon-nova-pro-v1',
 'gpt-4o':'gpt-4o','openai/gpt-4o-2024-08-06':'gpt-4o','chatgpt-4o-latest':'chatgpt-4o',
 'o1-preview':'o1-preview','o3-mini':'o3-mini','claude-3-5-sonnet-20241022':'claude-3-5-sonnet',
 'anthropic/claude-opus-4-20250514':'claude-opus-4','google/gemini-1.5-pro-latest':'gemini-1-5-pro',
 'gemini-2.5-pro':'gemini-2-5-pro','deepseek-ai/DeepSeek-V3':'deepseek-v3','deepseek-chat':'deepseek-chat',
 'mistral-large-latest':'mistral-large','mistralai/Mistral-7B-Instruct':'mistral-7b-instruct',
 'mixtral-8x22b-instruct':'mixtral-8x22b-instruct','codestral-latest':'codestral',
 'command-r-plus':'command-r-plus','grok-2-latest':'grok-2','xai/grok-2':'grok-2','sonar-pro':'sonar-pro',
 'phi-3-medium':'phi-3-medium','yi-large':'yi-large','zhipu/glm-4':'glm-4','kimi-k2':'kimi-k2',
 'moonshot-v1-128k':'moonshot-v1-128k','minimax-text-01':'minimax-text-01','aya-expanse-32b':'aya-expanse-32b',
 'ernie-4.0-8k':'ernie-4-0-8k','hunyuan-large':'hunyuan-large','granite-3.1-8b-instruct':'granite-3-1-8b-instruct',
 'jamba-1.5-large':'jamba-1-5-large','mercury-coder':'mercury-coder',
}
unknown=['mystery-alpha','some-future-model-9','customproxy/gpt-4o','custom:gpt-4o','myorg/llama-3.1',
 'gptx-4o','llamax','novax','o2-mini','totallynew-1','unknown/unknown','models/customproxy/gpt-4o',
 'vertexevil/llama-3.1-70b-instruct','vertexevil/gpt-4o','vertex-malicious/claude-3-5-sonnet',
 'openrouter/customproxy/gpt-4o']
out={'known':{},'unknown':{}}
for n,exp in known.items(): out['known'][n]={'got':m._canonical_model_name(n),'expected':exp,'ok':m._canonical_model_name(n)==exp}
for n in unknown: out['unknown'][n]=m._canonical_model_name(n)
# independence matrix
cases={
 'same_provider_alias':(C('meta-llama/llama-3.1-70b-instruct'),C('llama-3.1-70b-instruct')),
 'same_amazon_alias':(C('amazon.nova-pro-v1'),C('amazon/nova-pro-v1')),
 'same_qwen_alias':(C('qwen-max'),C('qwen/qwen-max')),
 'same_claude_alias':(C('anthropic/claude-3-5-sonnet-20241022'),C('claude-3-5-sonnet-latest')),
 'same_diff_host':(C('gpt-4o','https://a.example/v1'),C('gpt-4o','https://b.example/v1')),
 'matching_known_fallback':(C('gpt-4o',fb='deepseek-chat'),C('claude-3-5-sonnet',fb='deepseek-chat')),
 'matching_unknown_fallback':(C('gpt-4o',fb='mystery-reserve'),C('claude-3-5-sonnet')),
 'distinct_gpt_llama':(C('gpt-4o'),C('meta-llama/llama-3.1-70b-instruct')),
 'distinct_gpt_nova':(C('gpt-4o'),C('amazon.nova-pro-v1')),
 'distinct_gpt_qwen':(C('gpt-4o'),C('qwen-max')),
 'distinct_llama_claude':(C('meta-llama/llama-3.1-70b-instruct'),C('claude-3-5-sonnet')),
 'distinct_llama_qwq':(C('llama-3.3-70b-versatile'),C('qwq-32b')),
 'distinct_mistral_command':(C('mistral-large-latest'),C('command-r-plus')),
 'unknown_names':(C('mystery-alpha'),C('mystery-beta')),
 'unknown_prefix':(C('customproxy/gpt-4o'),C('gpt-4o')),
 'unknown_prefix_vertexevil_distinct':(C('vertexevil/llama-3.1-70b-instruct'),C('gpt-4o')),
 'unknown_prefix_vertexevil_same':(C('vertexevil/gpt-4o'),C('gpt-4o')),
 'unknown_future':(C('some-future-model-9'),C('claude-3-5-sonnet')),
}
res={}
for k,(g,j) in cases.items():
    r=m._judge_independence(g,j)
    res[k]={'independent':r.get('independent'),'reason':r.get('reason'),'matching':r.get('matching_models')}
out['independence_matrix']=res
# no secrets in identity output
sample=m._judge_independence(C('gpt-4o','https://secret.example/v1'),C('claude-3-5-sonnet','https://judge.example/v1'))
out['no_secret_identity']=('api_key' not in json.dumps(sample).lower() and 'https://' not in json.dumps(sample))
print(json.dumps(out,ensure_ascii=False,indent=2))
