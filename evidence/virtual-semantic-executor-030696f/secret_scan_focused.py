import re
from pathlib import Path

roots = [
    Path('/workspace/adminbot/evidence/virtual-semantic-executor-030696f'),
    Path('/home/node/.local/share/opencode/worktree/76e8b5/virtual-stand/scripts'),
    Path('/home/node/.local/share/opencode/worktree/76e8b5/virtual-stand/tests/support'),
    Path('/home/node/.local/share/opencode/worktree/76e8b5/virtual-stand/tests/test_virtual_semantic_harness.py'),
    Path('/home/node/.local/share/opencode/worktree/76e8b5/virtual-stand/tests/test_virtual_semantic_stand.py'),
    Path('/home/node/.local/share/opencode/worktree/76e8b5/virtual-stand/tests/test_virtual_semantic_live.py'),
    Path('/home/node/.local/share/opencode/worktree/76e8b5/virtual-stand/tools/virtual_sim_viewer'),
]
patterns = {
    'openai_sk': re.compile(r'\bsk-[A-Za-z0-9_-]{20,}'),
    'telegram_bot_token': re.compile(r'\b\d{8,10}:[A-Za-z0-9_-]{30,}'),
    'bearer_value': re.compile(r'\bBearer\s+[A-Za-z0-9._\-]{12,}'),
    'postgres_dsn_password': re.compile(r'postgres(?:ql)?://[^\s/@:]+:[^\s/@]+@'),
    'private_key_block': re.compile(r'BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY'),
    'google_api_key': re.compile(r'\bAIza[0-9A-Za-z_-]{30,}'),
    'aws_access_key': re.compile(r'\bAKIA[0-9A-Z]{16}\b'),
}
scanned = 0
hits = {k: [] for k in patterns}
env = []
for root in roots:
    if not root.exists():
        continue
    for p in root.rglob('*'):
        if not p.is_file():
            continue
        if p.name == '.env' or p.name.startswith('.env.'):
            env.append(str(p))
            continue
        try:
            data = p.read_bytes()
        except OSError:
            continue
        if len(data) > 2_000_000 or b'\x00' in data[:4096]:
            continue
        text = data.decode('utf-8', 'ignore')
        scanned += 1
        for name, pat in patterns.items():
            c = len(pat.findall(text))
            if c:
                hits[name].append((str(p), c))
print('scanned', scanned, 'env_files', len(env))
for name, items in hits.items():
    print(name, 'files', len(items), 'matches', sum(c for _, c in items))
    for path, c in items[:5]:
        print(' ', path, c)
