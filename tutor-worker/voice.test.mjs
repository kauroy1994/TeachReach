import test from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { createTutor } from "./service.mjs";
import { TutorBudget } from "./budget.mjs";

test("Voice pilot accepts one verified Module 1 answer once, never arbitrary narration", async () => {
  const db = new DatabaseSync(":memory:");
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
        assert.equal(JSON.parse(init.body).input,text);
        assert.equal(init.headers.Authorization,"Bearer speech");
        return new Response("sound",{headers:{"Content-Type":"audio/mpeg"}});
      }
      const content = JSON.parse(init.body).response_format.json_schema.name==="course_answer" ?
        {claims:[{text,evidence:[{id:"S1",quote:text}]}]} : {supported:allow,directAnswerId:""};
      return Response.json({choices:[{finish_reason:"stop",message:{content:JSON.stringify(content)}}]});
    });
  const call = (path,body,site=origin)=>handler(new Request("https://test.example"+path,{method:"POST",
    headers:{Origin:site,"CF-Connecting-IP":"192.0.2.3","Content-Type":"application/json"},body:JSON.stringify(body)}),env);
  const ask = async (name=module)=> (await call("/ask?avatar=1",{module:name,question:"Matrix?",history:[],token:"t"})).json();
  assert.equal((await ask("ml-foundations/module-02")).voiceTicket,undefined);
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
  db.close();
});
