import {DatabaseSync} from 'node:sqlite';
import assert from 'node:assert/strict';
import {inbox, privateRoute, runQueue} from './board.mjs';
import test from 'node:test';
import {createHash} from 'node:crypto';
const digest=text=>createHash('sha256').update(text).digest('base64');

test('Pending and draft privacy, sign-in, revisions, publication, withdrawal and logout', async () => {
  const db=new DatabaseSync(':memory:');
  const sql={exec:(s,...args)=>({toArray:()=>db.prepare(s).all(...args)})};
  let alarm;
  const storage={sql,getAlarm:async()=>alarm,setAlarm:async n=>{alarm=n},deleteAlarm:async()=>{alarm=null}};
  const invoke=(op,data={})=>inbox(sql,new Request('https://internal/board',{method:'POST',body:JSON.stringify({op,data})}),storage);
  const input={module:'ml-foundations/module-01',question:'How do we compare models?'};
  await invoke('register',input);await invoke('register',input);
  assert.equal((await (await invoke('public',input)).json()).pending,1);
  assert.equal((await invoke('list')).status,401);
  assert.ok(alarm);
  assert.equal((await (await invoke('delivery')).json()).messages.length,0);
  const suggested={status:"ready",text:"AI suggestion",claims:[{text:"AI suggestion",references:[{title:"Slide",url:"courses/ml-foundations/module-01/slides.html#1",quote:"a checked excerpt"}]}]};
  let calls=0;
  await runQueue(storage,async job=>{calls++;assert.equal(job.question,input.question);return suggested});
  assert.equal(calls,1);
  assert.equal(alarm,null);
  assert.equal((await (await invoke("public",input)).json()).items.length,0);
  const c=await invoke('code'),id=await digest(c.headers.get('Set-Cookie').split(';')[0].split('=')[1]);
  const {messages}=await (await invoke('delivery')).json();
  assert.equal(messages.length,2);
  assert.match(messages[1].body,/AI suggestion/);
  assert.ok(messages[1].body.includes("/instructor#"+messages[1].id));
  const code=messages[0].body.match(/\d{8}/)[0];
  assert.equal((await invoke('login',{id,code:"000"})).status,401);
  const logged=await invoke('login',{id,code});assert.equal(logged.status,200);
  assert.equal((await invoke('login',{id,code})).status,401);
  const sid=await digest(logged.headers.get('Set-Cookie').split(';')[0].split('=')[1]);
  const x=(await (await invoke('list',{sid})).json()).items[0];
  assert.equal(x.answer,"");
  assert.equal(x.proposal.text,suggested.text);
  assert.equal((await invoke('publish',{approved:true,ticket:"invalid"})).status,401);
  assert.equal((await invoke('update',{...x,sid,status:"published",answer:suggested.text})).status,400);
  const data={...x,sid,status:'open',question:'What are metrics?',answer:'Private draft'};
  assert.equal((await invoke('update',data)).status,200);
  assert.equal((await invoke('update',data)).status,409);
  const feed=await (await invoke('public',input)).text();
  assert(!feed.includes(suggested.text));
  assert(!feed.includes('Private draft')&&!feed.includes(input.question)&&feed.includes(data.question));
  assert.equal((await invoke('voice',{...data,revision:2})).status,404);
  const saved={...data,revision:2};
  await invoke('regenerate',{...saved,instructions:"Make it shorter",prior:"Unsaved edit"});
  await runQueue(storage,async job=>{
    assert.equal(job.prior,"Unsaved edit");
    assert.equal(job.instructions,"Make it shorter");
    return {...suggested,text:"Another suggestion"};
  });
  const updated=(await (await invoke('list',{sid})).json()).items[0];
  assert.equal(updated.answer,"Private draft");
  assert.equal(updated.workingAnswer,"Unsaved edit");
  assert.equal(updated.proposal.text,"Another suggestion");
  assert.equal(await (await invoke("public",input)).text(),feed);
  const old=(await (await invoke('preview',saved)).json()).ticket;
  assert.equal((await invoke("publish",{sid,ticket:old})).status,400);
  const {ticket}=await (await invoke('preview',saved)).json();
  assert.equal((await invoke("publish",{sid,ticket:old,approved:true})).status,409);
  assert.equal((await invoke("publish",{sid,ticket,approved:true,answer:"substitute"})).status,400);
  assert.equal((await invoke("publish",{sid,ticket,approved:false})).status,400);
  assert.equal((await invoke("voice",{...saved})).status,404);
  assert.equal((await invoke("publish",{sid,ticket,approved:true})).status,200);
  assert.equal((await invoke("publish",{sid,ticket,approved:true})).status,409);
  const posted=(await (await invoke("public",input)).json()).items[0];
  assert.equal(posted.answer,"Private draft");
  assert.equal(posted.status,"published");
  assert.equal((await invoke("regenerate",{...saved,revision:3})).status,409);
  assert.equal((await invoke('voice',{...data,revision:3})).status,200);
  const another=(await (await invoke("preview",{...saved,revision:3})).json()).ticket;
  await invoke('update',{...data,status:'archived',revision:3});
  assert.equal((await invoke("publish",{sid,ticket:another,approved:true})).status,409);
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

import {createTutor} from './service.mjs';
test('Drafts in every course require verified evidence and never create narration tickets',async()=>{
  for(const course of ['ml-foundations','neurosymbolic-ai','research-mentoring']){
    const module=course+'/module-01',quote="Use the question and the evidence together.";
    let calls=0,allow=true;
    const source={title:"Slide 1",module,text:quote,url:"courses/"+module+"/slides.html#1"};
    const env={OPENAI_API_KEY:"test",BUDGET:{idFromName:n=>n,get:n=>{
      assert.equal(n,"global");return {fetch:async()=>new Response(null,{status:204})};
    }}};
    const tutor=createTutor([source],{evidence:[0,20]},async(url,request)=>{
      calls++;
      const payload=JSON.parse(request.body);
      assert.equal(payload.store,false);
      const data=JSON.parse(payload.messages[1].content);
      assert.equal(data.module,module);
      const first=!!data.excerpts;
      if(first){
        assert.equal(data.instructions,"Keep it simple");
        assert.equal(data.excerpts.length,2);
        assert.match(data.excerpts[1].quote,/Instructor-approved material/);
      }
      const value=first?{claims:[{text:quote,ids:["S1"]}]}:{grounded:true,relevant:allow};
      return Response.json({choices:[{finish_reason:"stop",message:{content:JSON.stringify(value)}}]});
    });
    const job={module,question:"How do I use evidence?",instructions:"Keep it simple",published:[{module,question:"What counts as evidence?",answer:"Instructor-approved material"}]};
    const ready=await tutor.draft(env,job);
    assert.equal(ready.status,"ready");
    assert.equal(ready.claims[0].references[0].url,source.url);
    allow=false;
    assert.equal((await tutor.draft(env,job)).status,"uncovered");
    assert.equal((await tutor.draft(env,{...job,question:"Please email me at student@example.org"})).status,"sensitive");
    assert.equal(calls,6);
    const recovered=createTutor([source],{evidence:[0,20]},async(url,request)=>{
      const p=JSON.parse(request.body);
      const repair=p.messages[0].content.includes("first attempt");
      const value=p.response_format.json_schema.name==="private_check"?{grounded:true,relevant:true}:
        {claims:repair?[{text:quote,ids:["S1"]}]:[]};
      return Response.json({choices:[{finish_reason:"stop",message:{content:JSON.stringify(value)}}]});
    });
    assert.equal((await recovered.draft(env,job)).status,"ready");
  }
});
