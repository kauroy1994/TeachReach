import { dashboard } from "./dashboard.mjs";

const verifier = "iM0W0WEsvChchcY6M70Q3HOXIr394Qu37g4oUOxvy3g=";
const domain = "https://teachreach-office-hours.kauroy1994.workers.dev";
const courses = {"ml-foundations":"CS 483/583", "neurosymbolic-ai":"CS 691", "research-mentoring":"CS 696"};
const minute = 60000;
const token = () => crypto.randomUUID() + crypto.randomUUID();
async function digest(value) {
  return btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(value)))));
}
function cookie(req,name) {
  return (req.headers.get("Cookie")||"").split(/; */).find(c=>c.startsWith("__Host-"+name+"="))?.split("=")[1] || "";
}
const session = (name,value,ttl) => "__Host-"+name+"="+value+"; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age="+ttl;
export function board(env,op,data={}) {
  const db=env.BUDGET.get(env.BUDGET.idFromName("teachreach-office-inbox-v1"));
  return db.fetch("https://internal/board",{method:"POST",body:JSON.stringify({op,data})});
}

export async function privateRoute(req,env,path,readInput) {
  const headers={"Cache-Control":"no-store","X-Frame-Options":"DENY","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
    "Content-Security-Policy":"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"};
  const fail=(status=403)=>Response.json({error:"Access unavailable"},{status,headers});
  if (new URL(req.url).origin!==domain) return fail();
  if (path==="/instructor" && req.method==="GET") {
    return new Response(dashboard,{headers:{...headers,"Content-Type":"text/html; charset=utf-8"}});
  }
  if (req.method!=="POST" || !req.headers.get("Content-Type")?.startsWith("application/json")) return fail();
  const send=async(op,data)=>{
    const res=await board(env,op,data);
    const h=new Headers(headers);
    h.set("Content-Type","application/json");
    if(res.headers.has("Set-Cookie")) h.set("Set-Cookie",res.headers.get("Set-Cookie"));
    return new Response(res.body,{status:res.status,headers:h});
  };
  try {
    if (path==="/delivery") {
      const auth=req.headers.get("Authorization");
      if (!auth?.startsWith("Bearer ") || await digest(auth.slice(7))!==verifier) return fail();
      const {ack}=await readInput(req);
      return send("delivery",{ack});
    }
    if (req.headers.get("Origin")!==domain) return fail();
    const ip=req.headers.get("CF-Connecting-IP");
    if(!ip || !(await env.BURST.limit({key:"office-admin:"+ip})).success) return fail(429);
    const data=await readInput(req);
    if (path==="/instructor/code") {
      if (typeof data.email!=="string" || await digest(data.email.trim().toLowerCase())!=="jWbP8UPYJuD0P546sKLZNIWr4BF30/8MQOgnpjV5b6k=") return fail();
      return send("code",{});
    }
    if(path==="/instructor/login") return send("login",{id:await digest(cookie(req,"attempt")),code:data.code});
    if(["/instructor/list","/instructor/update","/instructor/regenerate","/instructor/preview","/instructor/publish","/instructor/logout"].includes(path))
      return send(path.split("/").pop(),{...data,sid:await digest(cookie(req,"instructor"))});
    return fail(404);
  } catch {return fail(400);}
}

// Only reachable via the private Durable Object binding. All state transitions
// below are synchronous after inputs and digests are prepared.
export async function inbox(sql,req,storage) {
  const {op,data:d}=await req.json();
  const exec=(s,...args)=>sql.exec(s,...args).toArray();
  const ok=(body={},set)=>Response.json(body,set?{headers:{"Set-Cookie":set}}:{});
  const fail=status=>Response.json({error:"Request denied"},{status});
  exec("CREATE TABLE IF NOT EXISTS questions (id TEXT PRIMARY KEY,module TEXT,original TEXT,question TEXT,answer TEXT,status TEXT,created INTEGER,revision INTEGER,notified INTEGER)");
  exec("CREATE INDEX IF NOT EXISTS byModule ON questions(module, status)");
  exec("CREATE INDEX IF NOT EXISTS byCreated ON questions(created)");
  exec("CREATE TABLE IF NOT EXISTS attempts (id TEXT PRIMARY KEY,proof TEXT,created INTEGER,tries INTEGER,consumed INTEGER)");
  exec("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY,expires INTEGER)");
  exec("CREATE TABLE IF NOT EXISTS mail (id TEXT PRIMARY KEY,subject TEXT,body TEXT,expiry INTEGER,priority INTEGER)");
  const now=Date.now();
  setup(exec);
  async function wake(){
    if(storage && (await storage.getAlarm()??Infinity)>Date.now()+500)await storage.setAlarm(Date.now()+100);
  }
  const clean=s=>typeof s==="string"?s.replace(/[\x00-\x09\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]/g," ").trim():"";
  if(op==="public"){
    const items=exec("SELECT id,question,status,revision,CASE WHEN status='published' THEN answer ELSE '' END AS answer FROM questions WHERE module=? AND status IN ('open','published') ORDER BY created DESC",d.module);
    const pending=exec("SELECT count(*) AS n FROM questions WHERE module=? AND status='review'",d.module)[0].n;
    return ok({items,pending});
  }
  if(op==="voice"){
    const row=exec("SELECT question,answer FROM questions WHERE module=? AND id=? AND revision=? AND status='published'",d.module,d.id,d.revision)[0];
    return row?ok(row):fail(404);
  }
  if(op==="register"){
    const q=clean(d.question);
    if(q.length<5 || q.length>500) return fail(400);
    if(exec("SELECT id FROM questions WHERE module=? AND original=? AND created>?",d.module,q,now-10*minute).length) return ok({accepted:true});
    const id=crypto.randomUUID();
    exec("INSERT INTO questions VALUES(?,?,?,?,?,'review',?,1,0)",id,d.module,q,q,"",now);
    const [course,mod]=d.module.split("/");
    const label=courses[course]+" · Module "+mod.slice(-2);
    exec("INSERT INTO mail VALUES(?,?,?,?,0)",id,"TeachReach · New question · "+label,
      label+"\n"+new Date(now).toISOString()+"\n\nStudent submission (unreviewed)\n"+q+"\n\nReview the wording before sharing it with students.",0);
    queue(exec,id,q);
    await wake();
    return ok({accepted:true});
  }
  if(op==="delivery"){
    exec("DELETE FROM previews WHERE expires<=?",now);
    exec("DELETE FROM mail WHERE expiry>0 AND expiry<=?",now);
    exec("DELETE FROM attempts WHERE created<?",now-1440*minute);
    exec("DELETE FROM sessions WHERE expires<=?",now);
    if(typeof d.ack==="string"){
      exec("DELETE FROM mail WHERE id=?",d.ack);
      exec("UPDATE questions SET notified=1 WHERE id=?",d.ack);
      return ok();
    }
    const messages=exec("SELECT m.id,m.subject,m.body,m.priority,p.state FROM mail m LEFT JOIN proposals p ON m.id=p.id LEFT JOIN questions q ON q.id=m.id WHERE p.due IS NULL OR q.created<=? ORDER BY m.priority DESC,m.rowid LIMIT 12",now-150000);
    for(const m of messages)if(!m.priority){
      if(m.state==="working"||m.state==="queued")m.body+="\n\nThe draft is still being prepared. Check the dashboard.";
      m.body+="\n\nReview this submission\n"+domain+"/instructor#"+m.id;
    }
    return ok({messages});
  }
  if(op==="code"){
    const secret=token(), id=await digest(secret);
    const code=String(crypto.getRandomValues(new Uint32Array(1))[0]%100000000).padStart(8,"0");
    const proof=await digest(id+code);
    if(exec("SELECT count(*) AS n FROM attempts WHERE created>?",now-1440*minute)[0].n>=15 ||
       exec("SELECT id FROM attempts WHERE created>?",now-minute).length) return fail(429);
    exec("INSERT INTO attempts VALUES(?,?,?,0,0)",id,proof,now);
    exec("INSERT INTO mail VALUES(?,?,?,?,1)",id,"TeachReach · Instructor sign-in",
      "Your single-use TeachReach sign-in code is "+code+". It expires in 10 minutes. Enter it only in the browser that requested it. Ignore this message if you did not request a code.",now+10*minute);
    return ok({},session("attempt",secret,600));
  }
  if(op==="login"){
    const proof=await digest(d.id+String(d.code)), secret=token(), sid=await digest(secret);
    const row=exec("UPDATE attempts SET tries=tries+1 WHERE id=? AND tries<5 AND consumed=0 AND created>? RETURNING proof",d.id,now-10*minute)[0];
    if(!row || proof!==row.proof) return fail(401);
    exec("UPDATE attempts SET consumed=1 WHERE id=?",d.id);
    exec("DELETE FROM mail WHERE id=?",d.id);
    exec("INSERT INTO sessions VALUES(?,?)",sid,now+12*60*minute);
    return ok({},session("instructor",secret,43200));
  }
  if(!d.sid || !exec("SELECT id FROM sessions WHERE id=? AND expires>?",d.sid,now).length) return fail(401);
  if(op==="logout"){
    exec("DELETE FROM sessions WHERE id=?",d.sid);
    return ok({},session("instructor","",0));
  }
  if(op==="list"){
    const rows=exec("SELECT q.*,p.state AS draftState,p.result,w.question AS workingQuestion,w.answer AS workingAnswer FROM questions q LEFT JOIN proposals p USING(id) LEFT JOIN working w ON w.id=q.id AND w.revision=q.revision ORDER BY q.created DESC");
    return ok({items:rows.map(({result,...q})=>({...q,proposal:result?JSON.parse(result):null,reason:flags[q.draftState]||""}))});
  }
  if(op==="regenerate"){
    const q=clean(d.question),instructions=clean(d.instructions),prior=clean(d.prior);
    if(!q||q.length>500||instructions.length>500||prior.length>1200)return fail(400);
    const row=exec("SELECT status FROM questions WHERE id=? AND revision=?",d.id,d.revision)[0];
    if(!row||!["review","open"].includes(row.status))return fail(409);
    if(exec("SELECT id FROM proposals WHERE id=? AND due IS NOT NULL",d.id).length)return fail(409);
    // Keep the working copy private even when the question is already open.
    exec("INSERT INTO working VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET question=excluded.question,answer=excluded.answer,revision=excluded.revision",d.id,q,prior,d.revision);
    queue(exec,d.id,q,instructions,prior);
    await wake();
    return ok({queued:true});
  }
  // Only an authenticated, separately confirmed preview can publish. Its text
  // is immutable, session-bound, short-lived and consumed exactly once.
  if(op==="preview"){
    const q=clean(d.question),a=clean(d.answer);
    if(!q||!a||q.length>500||a.length>1200)return fail(400);
    if(!exec("SELECT id FROM questions WHERE id=? AND revision=? AND status!='archived'",d.id,d.revision).length)return fail(409);
    const ticket=crypto.randomUUID();
    exec("DELETE FROM previews WHERE sid=? AND id=?",d.sid,d.id);
    exec("INSERT INTO previews VALUES(?,?,?,?,?,?,?)",ticket,d.sid,d.id,d.revision,q,a,now+5*minute);
    return ok({ticket,question:q,answer:a});
  }
  if(op==="publish"){
    if(d.approved!==true || typeof d.ticket!=="string" || Object.keys(d).some(k=>!["sid","ticket","approved"].includes(k)))return fail(400);
    const item=exec("DELETE FROM previews WHERE ticket=? AND sid=? AND expires>? RETURNING *",d.ticket,d.sid,now)[0];
    if(!item)return fail(409);
    const updated=exec("UPDATE questions SET question=?,answer=?,status='published',revision=revision+1 WHERE id=? AND revision=? AND status!='archived' RETURNING revision",item.question,item.answer,item.id,item.revision)[0];
    if(!updated)return fail(409);
    exec("INSERT INTO approvals VALUES(?,?,?)",item.id,updated.revision,now);
    cancel(exec,item.id);
    return ok();
  }
  if(op==="update"){
    const q=clean(d.question),a=clean(d.answer);
    if(!["review","open","archived"].includes(d.status) || !q || q.length>500 || a.length>1200) return fail(400);
    const changed=exec("UPDATE questions SET question=?, answer=?, status=?, revision=revision+1 WHERE id=? AND revision=? RETURNING id",q,a,d.status,d.id,d.revision);
    if(changed.length)exec("DELETE FROM working WHERE id=?",d.id);
    if(changed.length && d.status==="archived")cancel(exec,d.id);
    return changed.length?ok():fail(409);
  }
  return fail(404);
}

function cancel(exec,id){
  exec("DELETE FROM working WHERE id=?",id);
  exec("UPDATE proposals SET state='cancelled',due=NULL,prior='',instructions='' WHERE id=? AND due IS NOT NULL",id);
  exec("DELETE FROM previews WHERE id=?",id);
}
// Jobs run inside the private inbox object. No job writes an answer, a
// publication ticket or a question status. Mail uses the initial result only.
export const flags={
  uncovered:"Course evidence is insufficient. Please answer manually or revise the question.",
  sensitive:"Possible personal information. Remove identifying details before requesting a draft.",
  limited:"The daily AI allowance has been reached. Retry later or write your own answer.",
  failed:"Drafting was interrupted. Retry or write your own answer."
};

function setup(exec){
  exec("CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, state TEXT, job TEXT, question TEXT, instructions TEXT, prior TEXT, result TEXT, attempts INTEGER, due INTEGER)");
  exec("CREATE INDEX IF NOT EXISTS proposalDue ON proposals(due)");
  exec("CREATE TABLE IF NOT EXISTS working (id TEXT PRIMARY KEY,question TEXT,answer TEXT,revision INTEGER)");
  exec("CREATE TABLE IF NOT EXISTS previews (ticket TEXT PRIMARY KEY,sid TEXT,id TEXT,revision INTEGER,question TEXT,answer TEXT,expires INTEGER)");
  exec("CREATE TABLE IF NOT EXISTS approvals (id TEXT,revision INTEGER,approvedAt INTEGER,PRIMARY KEY(id,revision))");
}
function queue(exec,id,question,instructions="",prior=""){
  exec("INSERT INTO proposals VALUES(?, 'queued', ?, ?, ?, ?, NULL, 0, ?) ON CONFLICT(id) DO UPDATE SET state='queued',job=excluded.job,question=excluded.question,instructions=excluded.instructions,prior=excluded.prior,attempts=0,due=excluded.due",
    id,crypto.randomUUID(),question,instructions,prior,Date.now());
}
function finish(exec,job,result){
  const ready=result.status==="ready" && result.text && result.claims?.length;
  const state=ready?"ready":Object.hasOwn(flags,result.status)?result.status:"failed";
  const changed=exec("UPDATE proposals SET state=?,result=COALESCE(?,result),due=NULL,prior='',instructions='' WHERE id=? AND job=? AND state='working' RETURNING id",
    state,ready?JSON.stringify({...result,question:job.question}):null,job.id,job.job);
  if(!changed.length)return;
  const copy=ready?"Private AI draft · awaiting instructor approval\n"+result.text+"\n\nSupporting material\n"+
    [...new Set(result.claims.flatMap(c=>c.references.map(r=>r.title+"\nhttps://kauroy1994.github.io/TeachReach/"+r.url)))].join("\n")
    :"Instructor review needed\n"+flags[state];
  const q=exec("SELECT module,created,original FROM questions WHERE id=?",job.id)[0];
  const [course,mod]=q.module.split("/");
  const intro=courses[course]+" · Module "+mod.slice(-2)+"\n"+new Date(q.created).toISOString()+
    "\n\nStudent submission (unreviewed)\n"+q.original+"\n\nReview the wording before sharing it with students.";
  exec("UPDATE mail SET body=? WHERE id=?",intro+"\n\n"+copy,job.id);
}

export async function runQueue(storage,generate){
  const exec=(s,...args)=>storage.sql.exec(s,...args).toArray();
  setup(exec);
  const now=Date.now();
  const jobs=exec("SELECT p.*,q.module FROM proposals p JOIN questions q USING(id) WHERE due<=? AND q.status IN ('review','open') ORDER BY due LIMIT 3",now);
  if(jobs.length){
    // A lease allows recovery after termination or a transient provider error.
    for(const j of jobs)exec("UPDATE proposals SET state='working',due=?,attempts=attempts+1 WHERE job=?",now+120000,j.job);
    await storage.setAlarm(now+75000);
    await Promise.all(jobs.map(async job=>{
      if(job.attempts>=2){finish(exec,job,{status:"failed"});return}
      const course=job.module.split("/")[0]+"/%";
      const published=exec("SELECT module,question,answer FROM questions WHERE status='published' AND module LIKE ? ORDER BY created DESC LIMIT 200",course);
      try{finish(exec,job,await generate({...job,published}))}
      catch{
        if(job.attempts<1)exec("UPDATE proposals SET state='queued',due=? WHERE job=? AND state='working'",Date.now()+5000,job.job);
        else finish(exec,job,{status:"failed"});
      }
    }));
  }
  const next=exec("SELECT min(due) AS time FROM proposals")[0].time;
  if(next!=null)await storage.setAlarm(Math.max(Date.now()+100,next));
  else await storage.deleteAlarm();
}
