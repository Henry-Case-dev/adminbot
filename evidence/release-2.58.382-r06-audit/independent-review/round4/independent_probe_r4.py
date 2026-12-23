import importlib.util, json, sys
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e')
p=ROOT/'evidence/r06-personality-all-replies/scripts/behavioral_eval.py'
spec=importlib.util.spec_from_file_location('beh_r4',p); m=importlib.util.module_from_spec(spec); sys.modules['beh_r4']=m; spec.loader.exec_module(m)
class C:
    def __init__(self, model='', base='https://api.example/v1', fb='', fbb=''):
        self._chat_model=model; self._base_url=base
        if fb: self._fallback_model=fb; self._fallback_base_url=fbb or base
# exact recognized provider aliases
exact = {
 'vertex/gpt-4o':'gpt-4o','vertex-ai/gpt-4o':'gpt-4o','vertex_ai/llama-3.1-70b-instruct':'llama-3-1-70b-instruct',
 'Vertex-AI/Claude-3-5-Sonnet-20241022':'claude-3-5-sonnet','vertex-ai/openai/gpt-4o':'gpt-4o',
 'openai/gpt-4o':'gpt-4o','meta-llama/llama-3.1-70b-instruct':'llama-3-1-70b-instruct',
 'google/gemini-1.5-pro-latest':'gemini-1-5-pro','anthropic/claude-3-5-sonnet-20241022':'claude-3-5-sonnet',
 'amazon/nova-pro':'amazon-nova-pro','aws/nova-pro-v1':'amazon-nova-pro-v1',
 'qwen/qwen-max':'qwen-max','openrouter/anthropic/claude-3-5-sonnet':'claude-3-5-sonnet',
}
bad_prefixes = [
 'vertexevil/llama-3.1-70b-instruct','vertexevil/gpt-4o','vertex-malicious/claude-3-5-sonnet',
 'vertex_proxy/gpt-4o','vertex2/gpt-4o','myvertex/gpt-4o','vertex-ai-custom/gpt-4o','customproxy/gpt-4o',
 'vertexai/gpt-4o','vertexevil:gpt-4o','vertex-ai-evil/gpt-4o','vErTeXeViL/gpt-4o','vertex_evil/gpt-4o',
 'proxy-vertex/gpt-4o','openrouter/customproxy/gpt-4o','models/customproxy/gpt-4o',
]
unknown_names=['mystery-alpha','mystery-beta','some-future-model-9','totallynew-1','gptx-4o','llamax','o2-mini']
known_broad = {
 'meta-llama/llama-3.1-70b-instruct':'llama-3-1-70b-instruct','llama-3.3-70b-versatile':'llama-3-3-70b-versatile',
 'qwen-max':'qwen-max','qwen-plus':'qwen-plus','Qwen/Qwen2.5-72B-Instruct':'qwen2-5-72b-instruct','qwq-32b':'qwq-32b',
 'amazon.nova-pro-v1':'amazon-nova-pro-v1','amazon.nova-lite-v1':'amazon-nova-lite-v1','gpt-4o':'gpt-4o',
 'chatgpt-4o-latest':'chatgpt-4o','o1-preview':'o1-preview','o3-mini':'o3-mini','claude-3-5-sonnet-20241022':'claude-3-5-sonnet',
 'gemini-2.5-pro':'gemini-2-5-pro','deepseek-chat':'deepseek-chat','deepseek-ai/DeepSeek-V3':'deepseek-v3',
 'mistral-large-latest':'mistral-large','command-r-plus':'command-r-plus','grok-2-latest':'grok-2','sonar-pro':'sonar-pro',
}
out={
 'exact':{k:{'got':m._canonical_model_name(k),'expected':v,'ok':m._canonical_model_name(k)==v} for k,v in exact.items()},
 'bad_prefixes':{k:m._canonical_model_name(k) for k in bad_prefixes},
 'unknown_names':{k:m._canonical_model_name(k) for k in unknown_names},
 'known_broad':{k:{'got':m._canonical_model_name(k),'expected':v,'ok':m._canonical_model_name(k)==v} for k,v in known_broad.items()},
}
# independence matrix
cases={
 'exact_vertex_same':(C('vertex/gpt-4o'),C('gpt-4o')),
 'exact_vertex_ai_same':(C('vertex-ai/llama-3.1-70b-instruct'),C('llama-3.1-70b-instruct')),
 'exact_vertex_underscore_same':(C('vertex_ai/gpt-4o'),C('gpt-4o')),
 'vertexevil_distinct':(C('vertexevil/llama-3.1-70b-instruct'),C('gpt-4o')),
 'vertexevil_same':(C('vertexevil/gpt-4o'),C('gpt-4o')),
 'vertex_malicious':(C('vertex-malicious/claude-3-5-sonnet'),C('gpt-4o')),
 'vertex_proxy':(C('vertex_proxy/gpt-4o'),C('claude-3-5-sonnet')),
 'vertex2':(C('vertex2/gpt-4o'),C('gpt-4o')),
 'myvertex':(C('myvertex/gpt-4o'),C('claude-3-5-sonnet')),
 'vertex_ai_custom':(C('vertex-ai-custom/gpt-4o'),C('gpt-4o')),
 'customproxy':(C('customproxy/gpt-4o'),C('gpt-4o')),
 'distinct_gpt_llama':(C('gpt-4o'),C('meta-llama/llama-3.1-70b-instruct')),
 'distinct_gpt_nova':(C('gpt-4o'),C('amazon.nova-pro-v1')),
 'distinct_gpt_qwen':(C('gpt-4o'),C('qwen-max')),
 'distinct_llama_claude':(C('meta-llama/llama-3.1-70b-instruct'),C('claude-3-5-sonnet')),
 'same_known_fallback':(C('gpt-4o',fb='deepseek-chat'),C('claude-3-5-sonnet',fb='deepseek-chat')),
 'unknown_fallback':(C('gpt-4o',fb='mystery-reserve'),C('claude-3-5-sonnet')),
 'unknown_names':(C('mystery-alpha'),C('mystery-beta')),
}
res={}
for k,(g,j) in cases.items():
    r=m._judge_independence(g,j)
    res[k]={'independent':r.get('independent'),'reason':r.get('reason'),'matching':r.get('matching_models')}
out['independence']=res
out['no_secret_identity']=('api_key' not in json.dumps(m._judge_independence(C('gpt-4o','https://secret.example/v1'),C('claude-3-5-sonnet','https://judge.example/v1'))).lower() and 'https://' not in json.dumps(m._judge_independence(C('gpt-4o','https://secret.example/v1'),C('claude-3-5-sonnet','https://judge.example/v1'))))
print(json.dumps(out,ensure_ascii=False,indent=2))
