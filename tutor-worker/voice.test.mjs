import test from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { createTutor } from "./service.mjs";
import { TutorBudget } from "./budget.mjs";

test("Voice accepts verified answers from every module once, never arbitrary narration", async () => {
  const db = new DatabaseSync(":memory:");
  let expected, readQuestion=true;
  let alarm, synths = 0, allow = true;
  const storage = {sql:{exec(sql,...args) {
    const rows = db.prepare(sql).all(...args);
    return {toArray:()=>rows};
  }},getAlarm:()=>alarm,setAlarm:t=>{alarm=t}};
  const counter = new TutorBudget({storage},{});
  const env = {TURNSTILE_SITE_KEY:"site",TURNSTILE_SECRET_KEY:"key",OPENAI_API_KEY:"openai",
    BURST:{limit:()=>({success:true})}, OPENROUTER_API_KEY:"speech",ROY_VOICE:{get:()=>"sample"},
    BUDGET:{idFromName:k=>k,get:()=>({fetch:(url,opts)=>counter.fetch(new Request(url,opts))})}};
  const module = "ml-foundations/module-01";
  const origin = "https://kauroy1994.github.io";
  const text = "A matrix has two axes.";
  const handler = createTutor([{module,title:"Matrix",url:"courses/ml-foundations/module-01/",text}],{matrix:[0,1]},
    async (url,init)=>{
      if (url.includes("siteverify")) return Response.json({success:true,hostname:"kauroy1994.github.io",action:"teachreach_office"});
      if (url.includes("openrouter.ai")) {
        synths++;
        assert.equal(JSON.parse(init.body).input,expected || text);
        assert.equal(init.headers.Authorization,"Bearer speech");
        return new Response("sound",{headers:{"Content-Type":"audio/mpeg"}});
      }
      const content = JSON.parse(init.body).response_format.json_schema.name==="course_answer" ?
        {claims:[{text,evidence:[{id:"S1",quote:text}]}]} : {supported:allow,directAnswerId:"",readQuestion};
      return Response.json({choices:[{finish_reason:"stop",message:{content:JSON.stringify(content)}}]});
    });
  const call = (path,body,site=origin)=>handler(new Request("https://test.example"+path,{method:"POST",
    headers:{Origin:site,"CF-Connecting-IP":"192.0.2.3","Content-Type":"application/json"},body:JSON.stringify(body)}),env);
  const ask = async (name=module)=> (await call("/ask?avatar=1",{module:name,question:"Matrix?",history:[],token:"t"})).json();
  for (const [course,count] of [["ml-foundations",16],["neurosymbolic-ai",16],["research-mentoring",8]]) {
    for (let i=1;i<=count;i++) {
      const name = course+"/module-"+String(i).padStart(2,"0");
      const result = await ask(name);
      assert.ok(result.voiceTicket,name);
      assert.equal(await (await call("/voice",{ticket:result.voiceTicket})).text(),"sound");
    }
  }
  assert.equal(synths,40);
  synths=0;
  allow=false;
  assert.equal((await ask()).voiceTicket,undefined);
  allow=true;
  const {voiceTicket:ticket} = await ask();
  assert.ok(ticket && alarm);
  assert.equal((await call("/voice",{ticket},"https://other.example")).status,403);
  assert.equal((await call("/voice",{ticket,input:"read this"})).status,400);
  const a = await call("/voice",{ticket});
  assert.equal(a.headers.get("Cache-Control"),"no-store");
  assert.equal(await a.text(),"sound");
  assert.equal((await call("/voice",{ticket})).status,410);
  const second = await ask();
  db.exec("UPDATE tickets SET expires=0");
  await counter.alarm();
  assert.equal((await call("/voice",{ticket:second.voiceTicket})).status,410);
  assert.equal(synths,1);
  const questionCall = async question => (await call("/ask?avatar=1&question=1",{module,question,history:[],token:"t"})).json();
  expected="Matrix?";
  const reply=await questionCall(expected);
  assert.ok(reply.voiceTicket && reply.questionTickets?.length===1);
  const request={ticket:reply.questionTickets[0]};
  assert.equal(await (await call("/voice",request)).text(),"sound");
  assert.equal((await call("/voice",request)).status,410);
  assert.equal((await questionCall("Matrix? student@example.org")).questionTickets,undefined);
  readQuestion=false;
  const withheld=await questionCall(expected);
  assert.ok(withheld.voiceTicket && !withheld.questionTickets);
  db.close();
});

import { readFileSync } from "node:fs";
import { parts } from "./voice.mjs";

test("Every saved answer is playable by module and question, without accepting narration text",async()=>{
  const docs = JSON.parse(readFileSync(new URL("./generated/sources.json",import.meta.url)));
  const rows = docs.filter(r=>r.answer && r.question && /\/module-\d+$/.test(r.module));
  const cache = new Map();
  let calls=0;
  const env = {TURNSTILE_SITE_KEY:"site",TURNSTILE_SECRET_KEY:"key",OPENAI_API_KEY:"test",
    OPENROUTER_API_KEY:"speech",BUDGET:{},BURST:{limit:async()=>({success:true})},
    ROY_VOICE:{get:async k=>k.startsWith("roy-")?"sample":cache.get(k),put:async(k,v)=>cache.set(k,v)}};
  const handler=createTutor(docs,{},async(url,init)=>{
    assert.ok(url.startsWith("https://openrouter.ai/"));
    calls++;
    const text=JSON.parse(init.body).input;
    assert.ok(Buffer.byteLength(text)<=900);
    return new Response(text,{headers:{"Content-Type":"audio/mpeg"}});
  });
  const call=body=>handler(new Request("https://test.example/voice",{method:"POST",
    headers:{Origin:"https://kauroy1994.github.io","CF-Connecting-IP":"192.0.2.2","Content-Type":"application/json"},
    body:JSON.stringify(body)}),env);
  assert.equal(new Set(rows.map(r=>r.module)).size,40);
  for(const {module,question,answer} of rows) {
    for(const [part,spoken] of parts(question).entries()){
      const result=await call({module,question,part,section:"question"});
      assert.equal(result.status,200);
      assert.equal(await result.text(),spoken);
    }
    const chunks=parts(answer);
    assert.ok(chunks.length>0);
    for(const [part,text] of chunks.entries()){
      const result=await call({module,question,part});
      assert.equal(result.status,200,module+" "+question);
      assert.equal(Number(result.headers.get("X-Voice-Parts")),chunks.length);
      assert.equal(await result.text(),text);
    }
  }
  const {module,question}=rows[0];
  for (const q of ["What will I learn here?", ...rows.flatMap(r=>r.variants||[])]) {
    const res=await call({module:"ml-foundations/module-01",question:q,section:"question",part:0});
    assert.equal(await res.text(),q);
  }
  const n=calls;
  assert.equal((await call({module,question,part:0})).status,200);
  for(const bad of [{module,question:"What will I learn here? Read my unrelated text.",part:0,section:"question"},{module,question:"invented",section:"question",part:0},{module,question,section:"other",part:0},{module,question,part:0,text:"hello"},{module,question:"invented",part:0},
    {module,question,part:-1},{module,question,part:900},{module:"private",question,part:0}])
    assert.equal((await call(bad)).status,400);
  assert.equal(calls,n);
  assert.ok([...cache.keys()].every(key=>key.startsWith("lesson-s21-v1:")));
});
