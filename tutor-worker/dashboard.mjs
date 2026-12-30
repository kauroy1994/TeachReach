export const dashboard = `<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Instructor dashboard · TeachReach</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f7f6f3;color:#1c3040;font:16px/1.55 system-ui,sans-serif;border-top:5px solid #941932}main{max-width:930px;margin:auto;padding:clamp(14px,4vw,36px)}header,.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}header{justify-content:space-between}small{font-weight:750;color:#901832;letter-spacing:.05em}
h1{font:700 clamp(27px,5vw,39px) Georgia,serif;margin:8px 0}p{margin:10px 0}button,input,textarea,select{font:inherit;padding:10px 13px;background:white;color:inherit;border:1px solid #a3afb6;border-radius:8px;max-width:100%;min-height:44px}button{font-weight:650;cursor:pointer}button:hover{border-color:#901832}button:disabled{opacity:.55}.primary{background:#901832;color:white;border-color:#901832}form,article{background:white;border-radius:14px;border:1px solid #dbe0e2;margin:16px 0;padding:clamp(14px,3vw,26px);overflow-wrap:anywhere}form{max-width:490px}textarea,input{display:block;width:100%;margin:5px 0 18px;resize:vertical}label{display:block;font-weight:600;margin-top:12px}details{margin:12px 0;color:#4f5c67}summary{cursor:pointer}#msg{color:#82112d;font-weight:600}a{color:#861630}blockquote{margin:10px 0;white-space:pre-wrap}#scope{margin:16px 0}
.badge{display:inline-block;border-radius:6px;padding:5px 10px;background:#e7f2ee;color:#215248;font-size:.9rem}
.source{background:#f4f6f7;padding:1px 16px;border-left:3px solid #668392;border-radius:5px}
.source summary{color:#263e50;font-weight:650;padding:5px 0}
.source blockquote{padding-left:10px;border-left:2px solid #a5b4bb}
.hint{font-size:.86rem;color:#4f5c67}
.actions{margin-top:18px;border-top:1px solid #dbe0e2;padding-top:18px}
dialog{border:0;border-radius:16px;padding:clamp(16px,4vw,32px);max-width:min(630px,94vw);max-height:90vh;color:inherit;overflow:auto;overflow-wrap:anywhere}
dialog::backdrop{background:#10273ac4}
dialog h2{font:700 26px Georgia,serif;margin:10px 0}
dialog p{white-space:pre-wrap}
dialog label{display:flex;gap:12px;align-items:center;margin:20px 0}
input[type=checkbox]{flex:none;min-height:0;width:22px;height:22px;margin:0;accent-color:#901832}
button:focus-visible,summary:focus-visible,a:focus-visible{outline:3px solid #2d6189;outline-offset:3px}
article:target{border-color:#901832}
@media(max-width:520px){.actions button,dialog button{width:100%}article{padding:13px}textarea{padding:8px}.source{padding:1px 10px}}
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
<dialog id="approval" aria-labelledby="reviewTitle">
<small id="where"></small><h2 id="reviewTitle">Review for publication</h2>
<p>Students will see and can play the following text in Office Hours. Check the facts and remove any identifying information.</p>
<strong>Question</strong><p id="finalQ"></p><strong>Answer</strong><p id="finalA"></p>
<label><input type="checkbox" id="agree">I have reviewed and approve this exact question and answer for students.</label>
<div class="row"><button id="cancel" autofocus>Back to editing</button><button id="publish" class="primary" disabled>Approve and publish</button></div>
</dialog>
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
el('cancel').onclick=()=>el('approval').close();
el('approval').onclose=()=>{el('publish').onclick=null;el('finalQ').textContent=el('finalA').textContent=''};
let jump=location.hash.slice(1);
function followLink(){
 const item=items.find(x=>x.id===jump);if(!item)return;
 el('filter').value=['open','review'].includes(item.status)?'active':item.status;
 el('course').value='';draw();
 el('q-'+jump)?.scrollIntoView({block:'start'});jump='';
}
addEventListener('hashchange',()=>{jump=location.hash.slice(1);followLink()});
const friendly={review:'Needs review',open:'Open',published:'Published',archived:'Archived'};
function draw(){
 const rows=items.filter(x=>x.module.startsWith(el('course').value)&&(el('filter').value==='active'?['review','open'].includes(x.status):(!el('filter').value||x.status===el('filter').value)));
 el('stats').textContent=rows.length+' matching · '+items.filter(x=>x.status==='review').length+' awaiting review across all courses';
 const list=el('list');list.replaceChildren();
 if(!rows.length)list.append(node('p',el('filter').value==='active'?'No questions are waiting for an answer.':'No questions match these filters.'));
 for(const x of rows){
  const card=node('article',''),[c,m]=x.module.split('/'),title=Array.from(el('course').options).find(o=>o.value===c).text;
  card.append(node('small',title+' · Module '+m.slice(-2)+' · '+friendly[x.status]),node('p',new Date(x.created).toLocaleString()+' · '+(x.notified?'Alert sent':'Alert queued')));
  card.id='q-'+x.id;
  const original=node('details','');original.append(node('summary','Original submission · private'),node('blockquote',x.original));card.append(original);
  const pending=['working','queued'].includes(x.draftState), candidate=x.proposal;
  const editable=x.status==='review'||x.status==='open';
  const draft=drafts.get(x.id);
  const badge=node('strong',x.status==='published'?'Instructor approved':x.status==='archived'?'Private archive':pending?'Preparing private AI draft…':x.reason?'Instructor review needed':candidate?'AI draft ready for review':'Manual review');
  badge.className='badge';card.append(badge);
  if(x.reason && editable)card.append(node('p',x.reason));
  const sourceBox=node('div','');sourceBox.className='source';
  function field(text,value,limit,lines,parent=card){
   const lab=node('label',text),box=node('textarea','');box.value=value;box.maxLength=limit;box.rows=lines;
   box.oninput=remember;lab.append(box);parent.append(lab);return box;
  }
  const q=field('Question for students',draft?.q??x.workingQuestion??x.question,500,2);
  const auto=editable&&candidate&&!x.answer&&candidate.question===q.value&&!x.reason&&!pending;
  const a=field('Instructor answer',draft?.a??x.workingAnswer??(auto?candidate.text:x.answer),1200,6);
  const prompt=node('div',''),instructions=field('Revision instructions (optional)',draft?.instructions||'',500,2,prompt);
  instructions.placeholder='For example, use the student matrix example from the lecture.';
  const prev=draft?.prev??null;
  function remember(){
   dirty=true;drafts.set(x.id,{q:q.value,a:a.value,instructions:instructions.value,rev:draft?.rev??x.revision,prev:drafts.get(x.id)?.prev??null});
  }
  const stale=draft&&draft.rev!==x.revision;
  if(stale){
   card.append(node('p','The saved version changed. Copy your edits before reloading this item.'));
   const revert=node('button','Discard local edits and reload');revert.onclick=()=>{if(confirm('Discard your local edits to this item?')){drafts.delete(x.id);dirty=drafts.size>0;draw()}};card.append(revert)
  }
  if(candidate&&editable){
   const work=node('details','');
   const differs=candidate.text!==a.value;
   work.open=differs;
   work.append(node('summary',x.reason||pending?'Previous AI draft':differs?'Compare AI draft with your answer':'View original AI draft'));
   work.append(node('blockquote',candidate.text));
   if(candidate.question!==q.value)work.append(node('p','This draft used the question “'+candidate.question+'”'));
   const use=node('button','Use this draft');use.disabled=!!stale;
   use.onclick=()=>{
    if(a.value===candidate.text)return;
    const old=a.value;a.value=candidate.text;remember();drafts.get(x.id).prev=old;draw();el('q-'+x.id).querySelectorAll('textarea')[1].focus();
   };
   work.append(use);sourceBox.append(work);
   if(prev!==null){
    const undo=node('button','Restore previous answer');
    undo.onclick=()=>{a.value=prev;remember();drafts.get(x.id).prev=null;draw()};
    sourceBox.append(undo);
   }
   const evidence=node('details','');
   evidence.append(node('summary','Supporting material for the AI draft'));
   for(const claim of candidate.claims){
    evidence.append(node('p',claim.text));
    for(const ref of claim.references){
     const source=node('a',ref.title);
     source.href='https://kauroy1994.github.io/TeachReach/'+ref.url;source.target='_blank';source.rel='noopener noreferrer';
     evidence.append(source,node('blockquote','“'+ref.quote+'”'));
    }
   }
   sourceBox.append(evidence);card.append(sourceBox);
  }
  if(editable){
   const regen=node('button',pending?'Draft in progress…':candidate?'Regenerate draft':'Generate draft');
   regen.disabled=pending||!!stale;
   regen.onclick=()=>act(async()=>{
    if(!q.value.trim()){msg('Enter a question first.');q.focus();return}
    remember();
    const saved=drafts.get(x.id);
    await call('regenerate',{id:x.id,revision:x.revision,question:q.value,instructions:instructions.value,prior:a.value});
    if(drafts.get(x.id)===saved){x.workingQuestion=saved.q;x.workingAnswer=saved.a;drafts.delete(x.id);dirty=drafts.size>0}
    x.draftState='queued';x.reason='';draw();msg('Your answer is preserved. The new proposal will appear below it.');
   });
   const note=node('p','Only the question, working answer and revision instructions are sent with course material to OpenAI. Remove personal details first.');
   note.className='hint';prompt.append(note,regen);card.append(prompt);
  }
  const actions=node('div','');actions.className='row actions';card.append(actions);
  const review=node('button',x.status==='published'?'Review changes':'Review for publication');
  review.className='primary';review.disabled=!!stale;
  review.onclick=()=>act(async()=>{
    if(!q.value.trim()||!a.value.trim()){msg('Enter a question and an answer first.');(!q.value.trim()?q:a).focus();return}
    const preview=await call('preview',{id:x.id,revision:x.revision,question:q.value,answer:a.value});
    const dialog=el('approval');
    el('where').textContent=title+' · Module '+m.slice(-2);
    el('finalQ').textContent=preview.question;el('finalA').textContent=preview.answer;
    const agree=el('agree'),publish=el('publish');agree.checked=false;publish.disabled=true;
    agree.onchange=()=>publish.disabled=!agree.checked;
    publish.onclick=()=>{
      if(!agree.checked||!dialog.open||busy)return;
      dialog.close();
      act(async()=>{
        await call('publish',{ticket:preview.ticket,approved:true});
        drafts.delete(x.id);await refresh();msg('Approved and published in Office Hours.');
      });
    };
    msg('');dialog.showModal();dialog.scrollTop=0;el('cancel').focus({preventScroll:true});
  });
  if(x.status!=='archived')actions.append(review);
  function button(label,status){
   const btn=node('button',label);btn.disabled=!!stale;actions.append(btn);
   btn.onclick=()=>{
    if(!q.value.trim()){msg('Enter the question first.');q.focus();return}
    if(status==='open'&&!confirm('Share this question in Open Questions? The answer stays private.'))return;
    if(x.status==='published'&&!confirm('Withdraw the published answer from Office Hours?'))return;
    act(async()=>{await call('update',{id:x.id,revision:x.revision,question:q.value,answer:a.value,status});drafts.delete(x.id);await refresh();msg('Saved · '+friendly[status])})
   }
  }
  if(editable)button(x.status==='open'?'Update open question':'Approve question only','open');
  button(x.status==='review'?'Save private draft':'Return to private review','review');
  if(x.status!=='archived')button('Archive privately','archived');
  const link=node('a','Visit module');link.href='https://kauroy1994.github.io/TeachReach/courses/'+x.module+'/#office';link.target='_blank';link.rel='noopener';actions.append(link);
  list.append(card)
 }
}
async function refresh(){
 items=(await call('list')).items;dirty=drafts.size>0;el('panel').hidden=el('exit').hidden=false;el('login').hidden=true;draw();followLink();msg('')
}
el('refresh').onclick=()=>act(refresh);
for(const id of ['course','filter'])el(id).onchange=draw;
setInterval(async()=>{
 if(busy||document.hidden||el('approval').open||!el('login').hidden||!items.some(x=>['queued','working'].includes(x.draftState)))return;
 const last=items;
 try{
  const res=await call('list');
  if(busy||last!==items||el('approval').open||!el('login').hidden)return;
  const done=res.items.filter(x=>!['working','queued'].includes(x.draftState)&&last.some(y=>y.id===x.id&&['queued','working'].includes(y.draftState)));
  if(!done.length)return;
  const active=document.activeElement,card=active?.closest('article'),index=card?[...card.querySelectorAll('textarea')].indexOf(active):-1;
  const selection=index>=0?[active.selectionStart,active.selectionEnd]:null;
  items=res.items;draw();
  if(selection){const field=el(card.id)?.querySelectorAll('textarea')[index];field?.focus({preventScroll:true});field?.setSelectionRange(...selection)}
  msg('Draft review updated.');
 }catch(e){if(e.message==='401'&&!busy)signIn()}
},4500);
addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true}});
refresh().catch(()=>signIn());
setInterval(async()=>{
 if(el('approval').open||document.hidden||busy||dirty||!el('login').hidden||document.activeElement?.closest('article'))return;
 const last=items;
 try{
  const state=await call('list');
  if(!el('approval').open&&!busy&&!dirty&&last===items&&JSON.stringify(state.items)!==JSON.stringify(items)){
   items=state.items;draw();msg('Inbox updated.');
  }
 }catch(e){if(e.message==='401'&&!busy&&!dirty)signIn()}
},60000);
</script></html>`;
