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
    if(["/instructor/list","/instructor/update","/instructor/logout"].includes(path))
      return send(path.split("/").pop(),{...data,sid:await digest(cookie(req,"instructor"))});
    return fail(404);
  } catch {return fail(400);}
}

// Only reachable via the private Durable Object binding. All state transitions
// below are synchronous after inputs and digests are prepared.
export async function inbox(sql,req) {
  const {op,data:d}=await req.json();
  const exec=(s,...args)=>sql.exec(s,...args).toArray();
  const ok=(body={},set)=>Response.json(body,set?{headers:{"Set-Cookie":set}}:{});
  const fail=status=>Response.json({error:"Request denied"},{status});
  exec("CREATE TABLE IF NOT EXISTS questions (id TEXT PRIMARY KEY,module TEXT,original TEXT,question TEXT,answer TEXT,status TEXT,created INTEGER,revision INTEGER,notified INTEGER)");
  exec("CREATE INDEX IF NOT EXISTS byModule ON questions(module, status)");
  exec("CREATE TABLE IF NOT EXISTS attempts (id TEXT PRIMARY KEY,proof TEXT,created INTEGER,tries INTEGER,consumed INTEGER)");
  exec("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY,expires INTEGER)");
  exec("CREATE TABLE IF NOT EXISTS mail (id TEXT PRIMARY KEY,subject TEXT,body TEXT,expiry INTEGER,priority INTEGER)");
  const now=Date.now();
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
    if(exec("SELECT count(*) AS n FROM questions WHERE created>?",now-1440*minute)[0].n>=80) return fail(429);
    const id=crypto.randomUUID();
    exec("INSERT INTO questions VALUES(?,?,?,?,?,'review',?,1,0)",id,d.module,q,q,"",now);
    const [course,mod]=d.module.split("/");
    const label=courses[course]+" · Module "+mod.slice(-2);
    exec("INSERT INTO mail VALUES(?,?,?,?,0)",id,"TeachReach · New question · "+label,
      label+"\n"+new Date(now).toISOString()+"\n\nStudent submission (unreviewed)\n"+q+"\n\nReview the wording before sharing it with students.",0);
    return ok({accepted:true});
  }
  if(op==="delivery"){
    exec("DELETE FROM mail WHERE expiry>0 AND expiry<=?",now);
    exec("DELETE FROM attempts WHERE created<?",now-1440*minute);
    exec("DELETE FROM sessions WHERE expires<=?",now);
    if(typeof d.ack==="string"){
      exec("DELETE FROM mail WHERE id=?",d.ack);
      exec("UPDATE questions SET notified=1 WHERE id=?",d.ack);
      return ok();
    }
    return ok({messages:exec("SELECT id,subject,body FROM mail ORDER BY priority DESC,rowid LIMIT 12")});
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
  if(op==="list") return ok({items:exec("SELECT * FROM questions ORDER BY created DESC")});
  if(op==="update"){
    const q=clean(d.question),a=clean(d.answer);
    if(!["review","open","published","archived"].includes(d.status) || !q || q.length>500 || a.length>1200 ||
      (d.status==="published" && !a)) return fail(400);
    const changed=exec("UPDATE questions SET question=?, answer=?, status=?, revision=revision+1 WHERE id=? AND revision=? RETURNING id",q,a,d.status,d.id,d.revision);
    return changed.length?ok():fail(409);
  }
  return fail(404);
}
