import {DatabaseSync} from 'node:sqlite';
import assert from 'node:assert/strict';
import {inbox, privateRoute} from './board.mjs';
import test from 'node:test';
import {createHash} from 'node:crypto';
const digest=text=>createHash('sha256').update(text).digest('base64');

test('Pending and draft privacy, sign-in, revisions, publication, withdrawal and logout', async () => {
  const db=new DatabaseSync(':memory:');
  const sql={exec:(s,...args)=>({toArray:()=>db.prepare(s).all(...args)})};
  const invoke=(op,data={})=>inbox(sql,new Request('https://internal/board',{method:'POST',body:JSON.stringify({op,data})}));
  const input={module:'ml-foundations/module-01',question:'How do we compare models?'};
  await invoke('register',input);await invoke('register',input);
  assert.equal((await (await invoke('public',input)).json()).pending,1);
  assert.equal((await invoke('list')).status,401);
  const c=await invoke('code'),id=await digest(c.headers.get('Set-Cookie').split(';')[0].split('=')[1]);
  const {messages}=await (await invoke('delivery')).json();
  assert.equal(messages.length,2);
  const code=messages[0].body.match(/\d{8}/)[0];
  assert.equal((await invoke('login',{id,code:"000"})).status,401);
  const logged=await invoke('login',{id,code});assert.equal(logged.status,200);
  assert.equal((await invoke('login',{id,code})).status,401);
  const sid=await digest(logged.headers.get('Set-Cookie').split(';')[0].split('=')[1]);
  const x=(await (await invoke('list',{sid})).json()).items[0];
  const data={...x,sid,status:'open',question:'What are metrics?',answer:'Private draft'};
  assert.equal((await invoke('update',data)).status,200);
  assert.equal((await invoke('update',data)).status,409);
  const feed=await (await invoke('public',input)).text();
  assert(!feed.includes('Private draft')&&!feed.includes(input.question)&&feed.includes(data.question));
  assert.equal((await invoke('voice',{...data,revision:2})).status,404);
  await invoke('update',{...data,status:'published',revision:2});
  assert.equal((await invoke('voice',{...data,revision:3})).status,200);
  await invoke('update',{...data,status:'archived',revision:3});
  assert.equal((await invoke('voice',{...data,revision:3})).status,404);
  assert.equal((await (await invoke('public',input)).json()).items.length,0);
  await invoke('logout',{sid});
  assert.equal((await invoke('list',{sid})).status,401);
  db.close();
});

test('The private API rejects foreign origins, missing delivery authorization and invalid hosts',async()=>{
  const host='https://teachreach-office-hours.kauroy1994.workers.dev';
  for(const [url,path] of [[host,'/instructor/update'],[host,'/delivery'],['https://example.org','/instructor']]){
    const req=new Request(url+path,{method:'POST',headers:{'Origin':'https://example.org','Content-Type':'application/json'},body:'{}'});
    assert.equal((await privateRoute(req,{},path,r=>r.json())).status,403);
  }
});
