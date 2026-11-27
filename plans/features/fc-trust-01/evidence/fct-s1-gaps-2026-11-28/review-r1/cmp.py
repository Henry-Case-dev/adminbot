import json
base=json.load(open(r'C:\Users\main\AppData\Local\Temp\opencode\rev-fct-s1\parity-base.json',encoding='utf-8'))
cand=json.load(open(r'C:\Users\main\AppData\Local\Temp\opencode\rev-fct-s1\parity-candidate.json',encoding='utf-8'))
for name in base:
    b,c=base[name],cand[name]
    if b is None or c is None:
        print(name,'None',b is None,c is None); continue
    if b['queries']!=c['queries']: print(name,'QUERIES DIFF'); print(' base',b['queries']); print(' cand',c['queries'])
    if b['claims']!=c['claims']: print(name,'CLAIMS DIFF'); print(' base',b['claims']); print(' cand',c['claims'])
    if len(b['anchors'])!=len(c['anchors']): print(name,'ANCHOR COUNT',len(b['anchors']),len(c['anchors']))
    for rb,rc in zip(b['anchors'],c['anchors']):
        rb2={k:v for k,v in rb.items() if k!='anchor_chat_id'}
        rc2={k:v for k,v in rc.items() if k!='anchor_chat_id'}
        if rb2!=rc2: print(name,'ANCHOR DIFF'); print('  base',rb); print('  cand',rc)
print('done')