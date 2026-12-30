export const dashboard = `<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Instructor dashboard · TeachReach</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f7f6f3;color:#1c3040;font:16px/1.55 system-ui,sans-serif;border-top:5px solid #941932}main{max-width:930px;margin:auto;padding:clamp(14px,4vw,36px)}header,.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}header{justify-content:space-between}small{font-weight:750;color:#901832;letter-spacing:.05em}
h1{font:700 clamp(27px,5vw,39px) Georgia,serif;margin:8px 0}p{margin:10px 0}button,input,textarea,select{font:inherit;padding:10px 13px;background:white;color:inherit;border:1px solid #a3afb6;border-radius:8px;max-width:100%;min-height:44px}button{font-weight:650;cursor:pointer}button:hover{border-color:#901832}button:disabled{opacity:.55}.primary{background:#901832;color:white;border-color:#901832}form,article{background:white;border-radius:14px;border:1px solid #dbe0e2;margin:16px 0;padding:clamp(14px,3vw,26px);overflow-wrap:anywhere}form{max-width:490px}textarea,input{display:block;width:100%;margin:5px 0 18px;resize:vertical}label{display:block;font-weight:600;margin-top:12px}details{margin:12px 0;color:#4f5c67}summary{cursor:pointer}#msg{color:#82112d;font-weight:600}a{color:#861630}blockquote{margin:10px 0;white-space:pre-wrap}#scope{margin:16px 0}
</style>
<main><header><div><small>TEACHREACH &nbsp; / &nbsp; OFFICE HOURS</small><h1>Instructor dashboard</h1></div><button id="exit" hidden>Sign out</button></header>
<p id="msg" role="status"></p>
<form id="login" hidden>
<p>Sign in with the instructor email address. We’ll send a one-time code to that inbox.</p>
<label for="email">Instructor email</label><input type="email" required autocomplete="email" id="email">
<div id="second" hidden><label for="otp">Eight-digit code</label><input id="otp" inputmode="numeric" pattern="[0-9]{8}" maxlength="8" autocomplete="one-time-code"></div>
<div class="row"><button class="primary" id="go">Send code</button><button type="button" id="again" hidden>Start over</button></div></form>
<section id="panel" hidden>
<p>Review student questions here. Remove personal details before sharing. Only the approved wording and published answer will be visible to students.</p>
<div class="row" id="scope"><select id="course" aria-label="Course"><option value="">All courses</option><option value="ml-foundations">CS 483/583</option><option value="neurosymbolic-ai">CS 691</option><option value="research-mentoring">CS 696</option></select>
<select id="filter" aria-label="Status"><option value="active">Awaiting answers</option><option value="">All questions</option><option value="review">Needs review</option><option value="open">Open</option><option value="published">Published</option><option value="archived">Archived</option></select><button id="refresh">Refresh</button></div>
<strong id="stats"></strong><div id="list"></div></section></main>
<script>
const el=id=>document.getElementById(id),msg=t=>el('msg').textContent=t;
let items=[],busy=false,dirty=false;const drafts=new Map();
function node(tag,text){const e=document.createElement(tag);e.textContent=text;return e}
async function call(path,data={}){
 const res=await fetch('/instructor/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 if(!res.ok) throw Error(res.status);
 return res.json();
}
function signIn(){items=[];el('stats').textContent='';drafts.clear();dirty=false;el('filter').value='active';el('course').value='';el('list').replaceChildren();el('panel').hidden=el('exit').hidden=true;el('login').hidden=false;el('second').hidden=el('again').hidden=true;el('otp').required=false;el('email').readOnly=false;el('login').reset();el('go').textContent='Send code'}
async function act(fn){
 if(busy)return;busy=true;msg('Working…');
 try{await fn() }catch(e){if(e.message==='401'&&el('login').hidden)signIn();msg(e.message==='429'?'Please wait a minute before trying again.':e.message==='409'?'This question changed. Copy your edits, then refresh.':e.message==='401'?'Code or session expired. Sign in again.':e.message==='403'?'Check the instructor email address and try again.':'Could not complete the request. Please try again.')}
 finally{busy=false}
}
el('again').onclick=()=>{signIn();msg('')};
el('login').onsubmit=e=>{e.preventDefault();act(async()=>{
 if(el('second').hidden){
  await call('code',{email:el('email').value});el('email').readOnly=true;el('second').hidden=el('again').hidden=false;el('otp').required=true;el('go').textContent='Sign in';el('otp').focus();msg('Check your email in about a minute. The code expires in 10 minutes.');
 }else{await call('login',{code:el('otp').value});await refresh()}
})};
el('exit').onclick=()=>act(async()=>{await call('logout');drafts.clear();dirty=false;signIn();msg('Signed out.')});
const friendly={review:'Needs review',open:'Open',published:'Published',archived:'Archived'};
function draw(){
 const rows=items.filter(x=>x.module.startsWith(el('course').value)&&(el('filter').value==='active'?['review','open'].includes(x.status):(!el('filter').value||x.status===el('filter').value)));
 el('stats').textContent=rows.length+' matching · '+items.filter(x=>x.status==='review').length+' awaiting review across all courses';
 const list=el('list');list.replaceChildren();
 if(!rows.length)list.append(node('p',el('filter').value==='active'?'No questions are waiting for an answer.':'No questions match these filters.'));
 for(const x of rows){
  const card=node('article',''),[c,m]=x.module.split('/'),title=Array.from(el('course').options).find(o=>o.value===c).text;
  card.append(node('small',title+' · Module '+m.slice(-2)+' · '+friendly[x.status]),node('p',new Date(x.created).toLocaleString()+' · '+(x.notified?'Alert sent':'Alert queued')));
  const original=node('details','');original.append(node('summary','Original submission · private'),node('blockquote',x.original));card.append(original);
  function field(text,value,limit,lines){const lab=node('label',text),box=node('textarea','');box.value=value;box.maxLength=limit;box.rows=lines;box.oninput=()=>{dirty=true;drafts.set(x.id,{q:q.value,a:a.value,rev:x.revision})};lab.append(box);card.append(lab);return box}
  const q=field('Question for students',x.question,500,3),a=field('Instructor answer',x.answer,1200,5);
  const draft=drafts.get(x.id);
  if(draft){q.value=draft.q;a.value=draft.a;if(draft.rev!==x.revision)card.append(node('p','This item changed on another device. Check your draft before saving.'))}
  const actions=node('div','');actions.className='row';card.append(actions);
  function button(label,status,primary=false){
   const btn=node('button',label);if(primary)btn.className='primary';actions.append(btn);
   btn.onclick=()=>{if(!q.value.trim()||(status==='published'&&!a.value.trim())){msg('Enter the question and an answer before publishing.');(!q.value.trim()?q:a).focus();return}
    if(status==='published'&&!confirm('Publish this question and answer in the module’s Office Hours?'))return;
    if(status==='open'&&!confirm('Share this question in Open Questions? The answer stays private.'))return;
    act(async()=>{await call('update',{id:x.id,revision:x.revision,question:q.value,answer:a.value,status});drafts.delete(x.id);await refresh();msg('Saved · '+friendly[status])})
   }
  }
  button(x.status==='published'?'Update answer':'Publish answer','published',true);
  button(x.status==='open'?'Update open question':'Approve for Open Questions','open');
  button(x.status==='review'?'Save draft':'Return to private review','review');
  if(x.status!=='archived')button('Archive privately','archived');
  const link=node('a','Visit module');link.href='https://kauroy1994.github.io/TeachReach/courses/'+x.module+'/#office';link.target='_blank';link.rel='noopener';actions.append(link);
  list.append(card)
 }
}
async function refresh(){
 items=(await call('list')).items;dirty=drafts.size>0;el('panel').hidden=el('exit').hidden=false;el('login').hidden=true;draw();msg('')
}
el('refresh').onclick=()=>act(refresh);
for(const id of ['course','filter'])el(id).onchange=draw;
addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true}});
refresh().catch(()=>signIn());
setInterval(async()=>{
 if(document.hidden||busy||dirty||!el('login').hidden||document.activeElement?.closest('article'))return;
 const last=items;
 try{
  const state=await call('list');
  if(!busy&&!dirty&&last===items&&JSON.stringify(state.items)!==JSON.stringify(items)){
   items=state.items;draw();msg('Inbox updated.');
  }
 }catch(e){if(e.message==='401'&&!busy&&!dirty)signIn()}
},60000);
</script></html>`;
