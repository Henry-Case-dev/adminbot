# R3-07 staging patch: register the pause control RPC (`index.js`)

Staging only. The existing Dashboard RPC is already registered; this adds one
independent RPC and disposes it correctly.

```js
import { Plugin } from '@opencode/plugin';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { startGuard } from './runtime.mjs';
const pluginDir=path.dirname(fileURLToPath(import.meta.url));
export default Plugin.define({
  id:'workflow.continuation-guard',
  async setup(ctx){
    let registration, controlRegistration;
    const guard=await startGuard(ctx,{pluginDir});
    const dispose=await guard.init();
    if(typeof ctx.rpc?.register==='function')try{
      const {Dashboard}=await import('./rpc.js');
      registration=await ctx.rpc.register(Dashboard,{snapshot:({sessionID,known,detailed})=>guard.dashboard(sessionID,{known,detailed})});
      // R3-07: pause/resume/status. Same authenticated local RPC transport as Dashboard.
      const {Control}=await import('./rpc-control.js');
      controlRegistration=await ctx.rpc.register(Control,{
        status:({sessionID})=>guard.pauseStatus(sessionID),
        pause:({sessionID,reason})=>guard.pause(sessionID,{reason}),
        resume:({sessionID})=>guard.resume(sessionID),
      });
    }catch(e){console.warn('Workflow control RPC unavailable:',String(e?.message??e));}
    return async()=>{await Promise.allSettled([
      Promise.resolve().then(()=>dispose?.()),
      Promise.resolve().then(()=>registration?.dispose?.()),
      Promise.resolve().then(()=>controlRegistration?.dispose?.()),
    ]);};
  },
});
```

If the second registration fails, the error is logged and the existing Dashboard
continues to work; the pause feature is then unavailable from the GUI (honest
degradation, not a fake status).

Verified transport (read-only proof on 2026-12-11):

```
opencode api rpc.call \
  --param rpcID=workflow.continuation-guard.dashboard \
  --param method=snapshot \
  --param 'location[directory]=/workspace/adminbot' \
  --data '{"input":{"sessionID":"ses_d9e28ed91ffenkcWxnme1NCxQE"}}'
```

returned `{"output":{"text":"...","dashboard":"{...}"}}`. The control RPC uses
the same `POST /api/rpc/:rpcID/:method` route with body `{"input":{...}}`.
