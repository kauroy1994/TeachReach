// Run with node --test tutor-worker/read-along.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { parts } from "./voice.mjs";
import { transcript, align } from "../assets/tutor/read-along.mjs";

function check(texts) {
  const model=transcript(texts);
  assert.deepEqual(model.groups.map(group=>group.map(r=>r.text).join("")),texts);
  assert.deepEqual(model.parts.map(p=>p.text),parts(texts.join(" ")));
  assert.deepEqual([...new Set(model.parts.flatMap(p=>p.words.map(w=>w.word.index)))],
    model.words.map(w=>w.index));
  for (const w of model.words) assert.equal(texts.join(" ").slice(w.start,w.start+w.raw.length),w.raw);
  return model;
}

test("saved text maps to the same speech segments as the worker",()=>{
  const root=new URL("../assets/tutor/answers/",import.meta.url);
  let count=0;
  for (const course of readdirSync(root,{withFileTypes:true}).filter(e=>e.isDirectory())) {
    const dir=new URL(course.name+"/",root);
    for (const file of readdirSync(dir).filter(name=>name.endsWith(".json"))) {
      for (const row of JSON.parse(readFileSync(new URL(file,dir),"utf8"))) {
        check([row.answer]);
        count++;
      }
    }
  }
  assert.ok(count>0);
});

test("multiple claims, decimals and spoken operators retain their display positions",()=>{
  const model=check(["Ava scored 4.5. Is x≤5?", "Yes. A @ B → C."]);
  assert.equal(model.words.filter(w=>w.raw==="4.5").length,1);
  assert.equal(model.groups[0].length,2);
  assert.ok(model.parts[0].text.includes("less than or equal to"));
  check(["x ≥ 5. ".repeat(250),"End."]);
});

test("start after leading silence, follow the pause, keep time monotone",()=>{
  const model=check(["First word. Next word."]);
  const audio=new Float32Array(250).fill(0);
  audio.fill(.5,12,90);
  audio.fill(.4,140,230);
  const marks=align({sampleRate:100,getChannelData:()=>audio},model.parts[0].words);
  assert.equal(marks[0].time,.12);
  assert.equal(marks[2].time,1.4);
  assert.ok(marks.every((m,i)=>!i || m.time>marks[i-1].time));
});
