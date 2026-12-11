# R3-07 staging patch: Native GUI pause/resume (`gui-experimental.cjs`)

Staging only. `@opencode/plugin/gui` is provided by the Desktop runtime, not by
the container CLI, so this file is not executed here. The installed
`/etc/opencode/plugins/continuation-guard/gui-experimental.cjs` is the working
reference for the panel, `MenuItem`, `Command`, `ctx.client.rpc` and
`ctx.sessions.current`.

## 1. Add the control RPC contract at the top

```js
const Control=Rpc.define({id:'workflow.continuation-guard.control',methods:{
  status:{input:{type:'object',properties:{sessionID:{type:'string'}},required:['sessionID'],additionalProperties:false},output:{type:'object',properties:{text:{type:'string'},paused:{type:'boolean'},pauseID:{type:'string'},pausedAt:{type:'number'},reason:{type:'string'},changed:{type:'boolean'},prompted:{type:'boolean'},stop:{type:'string'},active:{type:'string'}},required:['text','paused'],additionalProperties:false}},
  pause:{input:{type:'object',properties:{sessionID:{type:'string'},reason:{type:'string'}},required:['sessionID'],additionalProperties:false},output:{type:'object',properties:{text:{type:'string'},paused:{type:'boolean'},pauseID:{type:'string'},pausedAt:{type:'number'},reason:{type:'string'},changed:{type:'boolean'},prompted:{type:'boolean'},stop:{type:'string'},active:{type:'string'}},required:['text','paused'],additionalProperties:false}},
  resume:{input:{type:'object',properties:{sessionID:{type:'string'}},required:['sessionID'],additionalProperties:false},output:{type:'object',properties:{text:{type:'string'},paused:{type:'boolean'},pauseID:{type:'string'},pausedAt:{type:'number'},reason:{type:'string'},changed:{type:'boolean'},prompted:{type:'boolean'},stop:{type:'string'},active:{type:'string'}},required:['text','paused'],additionalProperties:false}}
},events:{changed:{schema:{type:'object',additionalProperties:false}}}});
```

## 2. Add buttons to the existing header row in `view()`

Find:

```js
const row=el('div',...);const refresh=el('button','Обновить',...);refresh.type='button';const status=small('Чтение…'),body=...;row.append(refresh,status);
```

Replace the append with:

```js
const pauseBtn=el('button','Пауза','padding:5px 10px;border:'+border+';border-radius:5px;cursor:pointer;font:inherit');
const resumeBtn=el('button','Продолжить','padding:5px 10px;border:'+border+';border-radius:5px;cursor:pointer;font:inherit');
pauseBtn.type='button';resumeBtn.type='button';
row.append(refresh,pauseBtn,resumeBtn,status);
```

Add the handlers after `refresh.addEventListener('click',...)`:

```js
async function stopBackground(client,route){
  try{
    const listed=await client.experimental.job.list({sessionID:route.sessionID,descendants:true});
    for(const job of listed?.data??[]){
      if(String(job.status??'').toLowerCase()!=='running')continue;
      if(job.kind==='subagent')await client.session.interrupt({sessionID:job.childSessionID??job.id}).catch(()=>{});
      else if(job.kind==='shell')await client.shell.remove({id:job.shellID??job.id,location:{directory:route.directory}}).catch(()=>{});
      else await client.experimental.job.cancel({id:job.id}).catch(()=>{});
    }
  }catch{}
}
async function control(method,reason){
  const session=props.session;if(!validSession(session))return;
  const route=activeRoute??routeFor(session);
  const client=session.server?.client??ctx.client;
  pauseBtn.disabled=true;resumeBtn.disabled=true;
  try{
    const args={sessionID:route.sessionID,...(method==='pause'?{reason:reason??'Остановка из Native GUI'}:{})};
    const r=await client.rpc(Control)[method](args,{location:{directory:route.directory}});
    status.textContent=r?.text??'Готово';
    if(method==='pause')await stopBackground(client,route);
    if(method==='resume')await load(true);
  }catch(err){status.textContent=String(err?.message??err??'Ошибка').slice(0,300);}
  finally{pauseBtn.disabled=false;resumeBtn.disabled=false;}
}
pauseBtn.addEventListener('click',()=>void control('pause'));
resumeBtn.addEventListener('click',()=>void control('resume'));
```

The order is intentional: the server writes the persistent marker and blocks
Guard first; then the Desktop client cancels background jobs/shells with the
same operations the TUI uses. If the GUI closes after the marker write, the
workflow is still paused; a shell may finish on its own but cannot trigger a
Guard resume.

## 3. Show the marker in the dashboard

In `renderDashboard`, after the title line:

```js
if(d.paused?.paused)top.append(chips(chip('Пауза','warn'),chip(d.paused.reason??'Остановлено владельцем')));
```

## 4. Add native commands (works without opening the panel)

At the bottom of `setup`, next to the existing `ctx.add(Command,{id:'open-workflow',...})`:

```js
const controlFromCommand=async(method)=>{
  const session=ctx.sessions.current();if(!session)return;
  const directory=session.location?.directory??session.directory;
  const client=session.server?.client??ctx.client;
  try{
    await client.rpc(Control)[method]({
      sessionID:session.id,
      ...(method==='pause'?{reason:'Остановка из Native GUI'}:{}),
    },{location:{directory}});
    ctx.layout.open(`${ctx.id}:main`,session,{tab:'select'});
  }catch{}
};
ctx.add(Command,{id:'pause-workflow',title:'Пауза разработки',run:()=>void controlFromCommand('pause')});
ctx.add(Command,{id:'resume-workflow',title:'Продолжить разработку',run:()=>void controlFromCommand('resume')});
```

## 5. No Desktop change

- Panel: existing `Panel` in `region:'side'`.
- Action: existing authenticated plugin RPC over `ctx.client.rpc`.
- No new port, no new Desktop API, no host bridge, no `ownerctl.py`.
- If the Desktop panel plugin is not loaded on the owner machine, the same
  control RPC is still callable through `opencode api rpc.call` (see REPORT.md).
