import { reader } from "./read-along.mjs?v=2";
const site = new URL("../../", import.meta.url);
const worker = "https://teachreach-office-hours.kauroy1994.workers.dev";
const courses = { "ml-foundations": ["CS 483/583", 16], "neurosymbolic-ai": ["CS 691", 16], "research-mentoring": ["CS 696", 8] };
const modules = Object.entries(courses).flatMap(([course, [, count]]) =>
  Array.from({ length: count }, (_, i) => course + "/module-" + String(i + 1).padStart(2, "0")));
const cache = new Map();

// Preserve operators, signs, variable case and word order when selecting an exact answer.
function exactKey(question) {
  return question.normalize("NFC").trim().replace(/[ \t\r\n]+/g, " ").replace(/\?$/, "").trim();
}

function sourceURL(path) {
  if (typeof path !== "string" || !/^courses\/(ml-foundations|neurosymbolic-ai|research-mentoring)\//.test(path)) return null;
  const link = new URL(path, site);
  return link.origin === site.origin && link.pathname.startsWith(site.pathname + "courses/") ? link.href : null;
}

function courseLabel(path) {
  const [, course, number] = path.match(/^courses\/([^/]+)\/(?:module-(\d+)\/)?/) || [];
  return courses[course] ? courses[course][0] + (number ? " · Module " + number : "") : "";
}

function prepared(module) {
  if (!cache.has(module)) {
    const url = new URL("assets/tutor/answers/" + module + ".json?v=3", site);
    cache.set(module, fetch(url, {signal: AbortSignal.timeout(8000)}).then(async response => {
      if (!response.ok) throw new Error("Lesson unavailable");
      const rows = await response.json();
      return rows.filter(row => row.module === module && row.question && row.answer && sourceURL(row.url));
    }).catch(() => {
      cache.delete(module);
      return [];
    }));
  }
  return cache.get(module);
}

// Match complete orientation requests. Questions with extra conditions go to the tutor.
function wantsOverview(question) {
  const text = question.toLowerCase().replace(/’/g, "'").replace(/what's/g, "what is")
    .trim().replace(/[?.!]+$/, "").replace(/^please | please$/g, "").replace(/\s+/g, " ");
  return /^(?:what is (?:this|the current) (?:module|lesson) (?:about|on)|what (?:does|will) this (?:module|lesson) cover|what (?:topics|concepts) (?:are covered|will we cover) (?:in |by )?(?:this (?:module|lesson)|here)|what (?:will|should) (?:i|we) (?:learn|know)(?: (?:in|from|after|by the end of) this (?:module|lesson)| here)?|(?:summarize|summarise|explain) this (?:module|lesson)|(?:can you )?give me (?:a summary|an overview) of this (?:module|lesson)|what are (?:the |this module's )?learning (?:goals|objectives|outcomes)(?: (?:of|for) this (?:module|lesson))?)$/.test(text);
}

function exactAnswer(rows, question) {
  const key = exactKey(question);
  const matches = rows.filter(row => row.kind !== "overview" && (exactKey(row.question) === key ||
    row.variants?.some(variant => exactKey(variant).toLowerCase() === key.toLowerCase())));
  if (new Set(matches.map(row => row.answer)).size === 1) return matches[0];
}

const stop = new Set(("a an the i my me we it how why what is are was should can could would when where " +
  "to of from and or with without in for as if be not do did does this that these those explain please " +
  "give example examples module slide slides work").split(" "));
function terms(text) {
  return [...new Set((text.toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).filter(t => t.length > 1 && !stop.has(t)))];
}

function related(rows, question, module) {
  const query = terms(question);
  const scored = rows.filter(row => row.kind !== "overview" || row.module === module).map(row => {
    const words = new Set(terms(row.question));
    const matches = query.filter(t => words.has(t)).length;
    const score = matches ? matches / Math.sqrt(query.length * words.size) : 0;
    return {row, score: score * (row.module === module ? 1.15 : 1)};
  }).filter(x => x.score >= 0.34).sort((a,b) => b.score - a.score);
  const unique = new Map();
  for (const {row} of scored) {
    if (!unique.has(row.question)) unique.set(row.question, row);
    if (unique.size === 3) break;
  }
  return [...unique.values()];
}

function element(tag, text, css) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (css) node.className = css;
  return node;
}

function link(text, url, target = "_blank") {
  const a = element("a", text);
  a.href = url;
  a.target = target;
  a.rel = "noopener";
  return a;
}

let apiPromise;
let verificationAttempt = 0;
function loadVerification() {
  if (apiPromise) return apiPromise;
  apiPromise = new Promise((resolve, reject) => {
    const script = element("script");
    const callback = "teachReachTurnstileLoaded" + (++verificationAttempt);
    const timer = setTimeout(() => fail("The verification service took too long to start. Try again."), 30000);
    function cleanup() {
      clearTimeout(timer);
      delete window[callback];
      script.onerror = null;
    }
    function fail(message) {
      cleanup();
      script.remove();
      apiPromise = undefined;
      reject(new Error(message));
    }
    // Turnstile calls this when its asynchronous API is ready to render a widget.
    window[callback] = () => {
      if (typeof window.turnstile?.render !== "function") {
        fail("The verification service could not start. Try again.");
        return;
      }
      cleanup();
      resolve(window.turnstile);
    };
    script.onerror = () => fail("The verification service could not download from challenges.cloudflare.com. Try again.");
    script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=" + callback;
    document.head.append(script);
  });
  return apiPromise;
}

async function verify(container, siteKey, action="teachreach_office") {
  const api = await loadVerification();
  let id, timer;
  try {
    return await new Promise((resolve, reject) => {
      const fail = () => reject(new Error("Verification did not finish. Your question is ready to try again."));
      timer = setTimeout(fail, 120000);
      id = api.render(container, {
        sitekey: siteKey, action, size: "compact", theme: "light",
        callback: resolve, "error-callback": fail, "expired-callback": fail, "timeout-callback": fail
      });
    });
  } finally {
    clearTimeout(timer);
    if (id != null) api.remove(id);
  }
}

const unavailable = "The live tutor is unavailable right now. You can register your question for the instructor.";
// Narration is opt-in. Only public question identifiers or server-issued tickets leave the page.
let voiceContext, stopCurrent;
function voicePanel(container, row, tickets, before = null, questionTickets) {
  const questionNode=container.matches(".tr-tutor-turn") ? container.querySelector("h3") :
    container.matches("[data-faq]") ? container.querySelector("summary") :
    container.matches("details") ? container.previousElementSibling : container.querySelector("#faqQuestion");
  const hasQuestion=!!(questionNode && row.question && (!tickets || questionTickets?.length));
  if (hasQuestion) questionNode.classList.add("tr-narrated-question");
  const label=hasQuestion ? "question and answer" : "answer";
  const panel = element("section","","tr-voice");
  panel.setAttribute("aria-label","Listen to the "+label);
  const face = element("div","","tr-voice-face");
  face.setAttribute("aria-hidden","true");
  face.style.backgroundImage = 'url("' + new URL("./roy-pilot.webp",import.meta.url).href + '")';
  const body = element("div");
  const actions = element("div","","tr-tutor-actions");
  const play = element("button","Play "+label);
  const stop = element("button","Stop");
  play.type = stop.type = "button";
  stop.disabled = true;
  const note = element("span","AI avatar · Synthetic voice");
  const info = element("div");
  info.setAttribute("role","status");
  actions.append(play,stop);
  body.append(element("strong","Prof. Roy"),note,actions,info);
  panel.append(face,body);
  container.insertBefore(panel,before);
  let deviceStop, source, analyser, raf, active = 0;
  const sections=[];
  if (hasQuestion) sections.push({name:"Question",tickets:questionTickets,
    count:questionTickets?.length||1,reading:reader(container,questionNode.textContent,questionNode)});
  sections.push({name:"Answer",tickets,count:tickets?.length||1,reading:reader(container,row.answer)});
  const audio = new Map();

  function disconnect() {
    cancelAnimationFrame(raf);
    for (const section of sections) section.reading.clear();
    if (source) {
      source.onended=null;
      source.stop();
      source.disconnect();
      source=null;
    }
    analyser?.disconnect();
    analyser=null;
    face.style.backgroundPosition = "0% 0%";
  }
  function reset(message) {
    active++;
    for (const section of sections) section.reading.stop();
    stop.onclick=halt;
    disconnect();
    play.disabled = false;
    play.textContent = (audio.size ? "Replay " : "Play ")+label;
    stop.disabled = true;
    info.textContent = message;
    if (stopCurrent===halt || stopCurrent===deviceStop) stopCurrent=null;
  }
  const halt = () => reset("Stopped");
  stop.onclick = halt;
  const details = panel.closest("details");
  if (details) {
    const stopIfClosed=()=>{
      if ((!details.open || details.hidden) && stopCurrent &&
          (stopCurrent===halt || stopCurrent===deviceStop)) stopCurrent();
    };
    details.addEventListener("toggle",stopIfClosed);
    new MutationObserver(stopIfClosed).observe(details,{attributes:true,attributeFilter:["hidden"]});
  }

  // Retain compressed segments only in this player. A live ticket is single-use.
  function load(index,part) {
    const section=sections[index], key=index+":"+part;
    if (!audio.has(key)) {
      const request = tickets ? {ticket:section.tickets[part]} : {module:row.module,question:row.question,part};
      if (!tickets && section.name==="Question") {
        request.section="question";
        request.question=row.spokenQuestion || row.question;
      }
      if(!tickets && row.publication){request.publication=row.publication;request.revision=row.revision}
      const pending = fetch(worker + "/voice", {method:"POST",body:JSON.stringify(request),
        headers:{"Content-Type":"application/json"},signal:AbortSignal.timeout(60000)})
        .then(async res => {
          if (!res.ok) throw Error(String(res.status));
          if (!tickets) section.count = Number(res.headers.get("X-Voice-Parts")) || 1;
          return res.arrayBuffer();
        }).catch(error=>{audio.delete(key);throw error;});
      audio.set(key,pending);
    }
    return audio.get(key);
  }
  play.onclick = async () => {
    stopCurrent?.();
    window.speechSynthesis?.cancel();
    stopCurrent = halt;
    const version = ++active;
    play.disabled = true;
    stop.disabled = false;
    const failed = err => {
      if (version!==active) return;
      reset(err.message==="410" ? "This audio link expired. Ask the question again to refresh it." :
        err.message==="429" ? "Speech is busy. Try again in a minute." :
        "Speech is unavailable. You can still read the answer or use device narration.");
      if (window.speechSynthesis && !actions.querySelector(".tr-device")) {
        const fallback=element("button","Use device voice","tr-device");
        fallback.type="button";
        fallback.onclick=()=>{
          stopCurrent?.();
          window.speechSynthesis.cancel();
          const prefix=hasQuestion ? questionNode.textContent+"\n" : "";
          const speech=new SpeechSynthesisUtterance(prefix+row.answer);
          const boundary=at=>{
            if(stopCurrent!==cancel) return;
            if(at<prefix.length) sections[0].reading.boundary(at);
            else {
              if(hasQuestion) sections[0].reading.clear();
              sections.at(-1).reading.boundary(at-prefix.length);
            }
          };
          const end=()=>{if(stopCurrent===cancel) reset("Device narration finished");};
          const cancel=()=>{reset("Stopped");window.speechSynthesis.cancel();};
          deviceStop=stopCurrent=cancel;
          stop.onclick=()=>{cancel();stop.onclick=halt;};
          stop.disabled=false;
          play.disabled=true;
          info.textContent="Playing with your device voice";
          speech.onstart=()=>boundary(0);
          speech.onboundary=e=>boundary(e.charIndex);
          speech.onend=end;
          speech.onerror=()=>{if(stopCurrent===cancel)reset("Device narration is unavailable.");};
          window.speechSynthesis.speak(speech);
        };
        actions.append(fallback);
      }
    };
    async function speak(index,part) {
      const section=sections[index], {reading,name}=section;
      info.textContent="Preparing "+name.toLowerCase()+"…";
      const ctx = voiceContext;
      const bytes=await load(index,part);
      const total=section.count;
      const next=part+1<total ? [index,part+1] : index+1<sections.length ? [index+1,0] : null;
      if (version!==active) return;
      const buffer=await ctx.decodeAudioData(bytes.slice(0));
      if (version!==active) return;
      // Highlighting is supplemental. A layout mismatch must never prevent playback.
      let highlight;
      try { highlight=reading.segment(buffer,part,total); }
      catch { reading.stop(); }
      analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      const values = new Float32Array(analyser.fftSize);
      source = ctx.createBufferSource();
      source.buffer=buffer;
      source.connect(analyser);
      analyser.connect(ctx.destination);
      source.onended = () => {
        if (version!==active) return;
        disconnect();
        if (next) speak(...next).catch(failed);
        else reset("Finished");
      };
      const start = ctx.currentTime, reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
      source.start();
      if (next) load(...next).catch(()=>{});
      let last=-1,level=0;
      function animate(){
        if (version!==active) return;
        const elapsed=ctx.currentTime-start, sec=Math.floor(elapsed);
        if (sec!==last) {
          last=sec;
          info.textContent=name+(total>1?" "+(part+1)+" of "+total:"")+" · "+sec+" / "+Math.ceil(buffer.duration)+" s";
        }
        if (highlight) {
          try { highlight(elapsed); }
          catch { highlight=null; reading.stop(); }
        }
        if (!reduced) {
          analyser.getFloatTimeDomainData(values);
          let energy=0, crosses=0;
          for (let i=0;i<values.length;i++){
            energy+=values[i]*values[i];
            if (i && (values[i]>0)!==(values[i-1]>0)) crosses++;
          }
          level=.48*level+.52*Math.sqrt(energy/values.length);
          const mouth=level<.009?0:level<.027?1:crosses<12?3:level<.079?2:4;
          const blink=(elapsed+1.2)%3.7<.14;
          face.style.backgroundPosition=(mouth*25)+"% "+(blink?100:0)+"%";
        }
        raf=requestAnimationFrame(animate);
      }
      animate();
    }
    try {
      voiceContext ||= new AudioContext();
      await voiceContext.resume();
      if (version===active) await speak(0,0);
    } catch(err) {failed(err);}
  };
  return {panel,play,stop,remove(){
    if (stopCurrent && (stopCurrent===halt || stopCurrent===deviceStop)) stopCurrent();
    panel.remove();
  }};
}
window.addEventListener("pagehide",()=>stopCurrent?.());
// Module tabs hide their iframe without unloading it. Cancel pending speech as well.
const narrow = matchMedia("(max-width:700px)");
function revealAnswer(turn) {
  if (window.frameElement && !window.frameElement.getClientRects().length) return;
  turn.focus({preventScroll:true});
  turn.scrollIntoView({block:narrow.matches || matchMedia("(max-height:500px)").matches ? "start" : "nearest",behavior:"instant"});
}
if (window.frameElement) {
  const frame=window.frameElement;
  const section=frame.closest("[data-section],.embed-page");
  if (section) {
    const stopIfHidden=()=>{
      if (!frame.getClientRects().length || section.hidden) {
        stopCurrent?.();
        window.speechSynthesis?.cancel();
      }
    };
    new MutationObserver(stopIfHidden).observe(section,{attributes:true,attributeFilter:["hidden","class","style"]});
  }
}

function attachReadings(rows) {
  const byURL = new Map(rows.map(row=>[row.url,row]));
  const prefix = "courses/" + rows[0].module + "/";
  // The first three ML modules share a single answer card and selectable question list.
  const title = document.getElementById("faqQuestion");
  if (title) {
    const byQuestion = new Map(rows.filter(r=>r.url.includes("/office.html?faq=")).map(r=>[exactKey(r.question),r]));
    const controls = document.getElementById("voiceBtnAnswer").parentElement;
    const jump=document.getElementById("playExample");
    const preview=document.getElementById("exampleQuestion");
    const browse=document.getElementById("browseQuestions");
    let current;
    function update(){
      // Wrapping the title for highlighting is not a change of selection.
      if (title.querySelector(".tr-sentence")) return;
      current?.remove();
      current=null;
      const row=byQuestion.get(exactKey(title.textContent));
      for (const node of [controls,document.getElementById("voiceStatusAnswer")])
        node.classList.toggle("tr-replaced",!!row);
      if (row) current=voicePanel(controls.parentElement,row,null,controls);
      preview.textContent=title.textContent;
      jump.hidden=!row;
    }
    jump.onclick=()=>{
      if (!current) return;
      current.panel.scrollIntoView({block:"center",behavior:"instant"});
      if (!current.play.disabled) current.play.click();
      current.stop.focus({preventScroll:true});
    };
    browse.onclick=()=>{
      stopCurrent?.();
      const search=document.getElementById("faqSearch");
      search.focus({preventScroll:true});
      search.closest(".room-search-wrap").scrollIntoView({block:"center",behavior:"instant"});
    };
    const list=document.getElementById("faqList");
    const back=element("button","Back to questions","tr-back-questions");
    back.type="button";
    const stopSelected=()=>{
      if (current && !current.stop.disabled) current.stop.click();
    };
    document.getElementById("faqSearch")?.addEventListener("input",stopSelected);
    for (const id of ["topicFilters","clearSearch","refreshFaq"]) {
      document.getElementById(id)?.addEventListener("click",event=>{
        if (event.target.closest("button")) stopSelected();
      },true);
    }
    back.onclick=()=>{
      stopSelected();
      const target=list.querySelector("button.active") || list.querySelector("button") || document.getElementById("faqSearch");
      target.focus({preventScroll:true});
      target.scrollIntoView({block:"center",behavior:"instant"});
    };
    title.before(back);
    list.addEventListener("click",event=>{
      if (!narrow.matches || !event.target.closest("button")) return;
      requestAnimationFrame(()=>{
        title.tabIndex=-1;
        title.focus({preventScroll:true});
        back.scrollIntoView({block:"start",behavior:"instant"});
      });
    });
    new MutationObserver(update).observe(title,{childList:true,subtree:true,characterData:true});
    update();
  }
  for (const faq of document.querySelectorAll("details[data-faq]")) {
    const row=byURL.get(prefix+"office.html#"+faq.id);
    const listen=faq.querySelector("[data-listen]");
    if (!row || !listen) continue;
    voicePanel(faq,row,null,listen.parentElement);
    listen.classList.add("tr-replaced");
    faq.querySelector("[data-stop]")?.classList.add("tr-replaced");
  }
  for (const article of document.querySelectorAll("article.worked[id]")) {
    const row=byURL.get(prefix+"index.html#"+article.id);
    const reasoning=Array.from(article.querySelectorAll("details")).find(d=>
      /reasoning|answer/i.test(d.querySelector("summary")?.textContent || ""));
    if (row && reasoning) voicePanel(reasoning,row);
  }
}

async function liveAnswer(module, question, history, challenge, status) {
  let config;
  try {
    const response = await fetch(worker + "/config", {signal: AbortSignal.timeout(8000)});
    if (response.ok) config = await response.json();
  } catch { /* Local office hours and the instructor form remain available. */ }
  if (!config || typeof config.siteKey !== "string" || !config.siteKey) throw new Error(unavailable);
  status.textContent = "Checking your browser…";
  const token = await verify(challenge, config.siteKey);
  status.textContent = "Looking for an answer in TeachReach…";
  const response = await fetch(worker + "/ask?avatar=1&question=1", {
    method: "POST", headers: {"Content-Type":"application/json"}, signal: AbortSignal.timeout(55000),
    body: JSON.stringify({module, question, history, token})
  });
  if (response.status === 429) throw new Error("The tutor has reached its question limit. Try again later or register your question.");
  if (!response.ok) throw new Error(unavailable);
  const result = await response.json();
  if (result.status === "uncovered") return result;
  const validClaim = claim => typeof claim?.text === "string" && claim.text.trim() &&
    Array.isArray(claim.references) && claim.references.length && claim.references.every(ref =>
      ref && sourceURL(ref.url) && typeof ref.title === "string" && ref.title.trim() &&
      typeof ref.quote === "string" && ref.quote.trim());
  if (result.status !== "answered" || !Array.isArray(result.claims) || !result.claims.length || !result.claims.every(validClaim)) {
    throw new Error(unavailable);
  }
  return result;
}

function drawClaims(answer, claims) {
  const sources = new Map();
  for (const claim of claims) {
    const p = element("p", claim.text, "tr-tutor-claim");
    for (const ref of claim.references) {
      const key = JSON.stringify([ref.url, ref.quote]);
      if (!sources.has(key)) sources.set(key, {ref, n: sources.size + 1});
      const n = sources.get(key).n;
      const citation = link("[" + n + "]", sourceURL(ref.url));
      citation.setAttribute("aria-label", "Reference " + n + ", " + courseLabel(ref.url) + " · " + ref.title);
      p.append(" ", citation);
    }
    answer.append(p);
  }
  const refs = element("div", "", "tr-tutor-refs");
  refs.append(element("strong", "References"));
  const ol = element("ol");
  for (const {ref} of sources.values()) {
    const li = element("li");
    const details = element("details");
    details.append(element("summary", "View source passage"), element("blockquote", ref.quote));
    li.append(link(courseLabel(ref.url) + " · " + ref.title, sourceURL(ref.url)), details);
    ol.append(li);
  }
  refs.append(ol);
  answer.append(refs);
}

function attach(host) {
  const module = host.dataset.module;
  if (!modules.includes(module)) return;
  function registration() {
    const url = host.dataset.register;
    const local = url.startsWith("#");
    const register = link("Register a new question", url, local ? "_self" : "_top");
    if (local) register.addEventListener("click", () => {
      const details = document.getElementById(url.slice(1));
      if (details?.tagName === "DETAILS") {
        details.open = true;
        details.querySelector("summary")?.focus();
      }
    });
    return register;
  }
  const heading = element("h2", "Ask the TeachReach tutor");
  const intro = element("p", "Ask about this module or another TeachReach lesson. Each answer includes links to the course material that supports it.");
  const log = element("div", "", "tr-tutor-log");
  const form = element("form");
  const label = element("label", "Your question");
  const field = element("textarea");
  field.id = "tr-tutor-question-" + module.replace("/", "-");
  field.maxLength = 500;
  field.rows = 3;
  field.required = true;
  label.htmlFor = field.id;
  const notice = element("p", "Questions requiring live AI and your two most recent answered questions are sent to OpenAI. Use only course-related information you are comfortable sharing.", "tr-tutor-notice");
  intro.textContent = "Ask a question or try an example. Press Play to hear Prof. Roy’s AI avatar read the question and explain the answer. Follow the highlighted words as you listen.";
  notice.append(" Playing audio may send the question and answer text to OpenRouter and Fish Audio for synthetic speech. Avoid personal information.");
  const actions = element("div", "", "tr-tutor-actions");
  const submit = element("button", "Ask question");
  submit.type = "submit";
  actions.append(submit, registration());
  const status = element("p", "", "tr-tutor-status");
  status.setAttribute("role", "status");
  const challenge = element("div", "", "tr-tutor-challenge");
  const feedback = element("div", "", "tr-tutor-feedback");
  const example = element("div", "", "tr-tutor-example");
  prepared(module).then(rows => {
    if (rows.length) attachReadings(rows);
    const row = rows.find(item => item.question.length <= 150 && item.answer.length >= 12);
    if (!row) return;
    const pick = element("button", row.question);
    pick.type = "button";
    pick.addEventListener("click", () => {
      if (pending) return;
      field.value = row.question;
      field.focus();
    });
    example.append("Try a question from this module: ", pick);
  });
  form.append(label, field, example, notice, actions, challenge, status);
  host.append(heading, intro, log, form, feedback);
  let pending = false;
  const history = [];

  function record(question, claims, row, tickets, questionTickets) {
    const turn = element("article", "", "tr-tutor-turn");
    turn.tabIndex = -1;
    turn.append(element("h3", question));
    drawClaims(turn, claims);
    if (row || tickets?.length) voicePanel(turn,row || {question,answer:claims.map(c=>c.text).join(" ")},tickets,turn.querySelector(".tr-tutor-claim"),questionTickets);
    log.append(turn);
    history.push(question);
    if (history.length > 2) history.shift();
    field.value = "";
    status.textContent = "Answer ready with references.";
    revealAnswer(turn);
  }

  function showPrepared(row, question = row.question) {
    const variant=row.variants?.find(s=>exactKey(s).toLowerCase()===exactKey(question).toLowerCase());
    const spokenQuestion=variant || (row.kind==="overview" ? question : row.question);
    record(question, [{text:row.answer, references:[{title:row.title, url:row.url, quote:row.quote || row.answer}]}],{...row,spokenQuestion});
  }

  function offerRelated(rows, question) {
    const suggestions = related(rows, question, module);
    if (suggestions.length) {
      feedback.append(element("strong", "Related questions already answered in TeachReach"));
      const list = element("ul");
      for (const row of suggestions) {
        const li = element("li");
        const pick = element("button", row.question);
        pick.type = "button";
        pick.addEventListener("click", () => {
          feedback.replaceChildren();
          showPrepared(row);
        });
        li.append(pick);
        list.append(li);
      }
      feedback.append(list);
    }
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const question = field.value.trim();
    if (pending) return;
    if (!question) {
      field.setCustomValidity("Enter a question.");
      field.reportValidity();
      field.setCustomValidity("");
      return;
    }
    stopCurrent?.();
    pending = true;
    field.readOnly = true;
    submit.disabled = true;
    feedback.replaceChildren();
    status.textContent = "Checking the course materials…";
    let rows = [];
    try {
      const local = await prepared(module);
      const overview = wantsOverview(question) && local.find(row => row.kind === "overview");
      if (overview) return showPrepared(overview, question);
      const match = exactAnswer(instructorRows,question) || exactAnswer(local, question);
      if (match) return showPrepared(match, question);
      const other = (await Promise.all(modules.filter(m => m !== module).map(prepared))).flat();
      rows = [...local, ...other];
      const cross = exactAnswer(rows, question);
      if (cross) return showPrepared(cross, question);
      const result = await liveAnswer(module, question, history, challenge, status);
      if (result.status === "answered") return record(question, result.claims, null, result.voiceTickets || (result.voiceTicket && [result.voiceTicket]),result.questionTickets);
      const turn = element("article", "", "tr-tutor-turn");
      turn.tabIndex = -1;
      const fallback = element("p", "I couldn’t verify an answer in the TeachReach materials I found. ");
      const register = registration();
      register.textContent = "Please register a new question.";
      fallback.append(register);
      turn.append(element("h3", question), fallback);
      log.append(turn);
      field.value = "";
      offerRelated(rows, question);
      status.textContent = "No supported answer found.";
      revealAnswer(turn);
    } catch (err) {
      const known = [unavailable, "Verification", "The verification service", "The tutor has reached"];
      status.textContent = known.some(prefix => err?.message?.startsWith(prefix)) ? err.message : unavailable;
      offerRelated(rows, question);
    } finally {
      pending = false;
      field.readOnly = false;
      submit.disabled = false;
    }
  });
}

document.querySelectorAll("[data-tr-tutor]").forEach(attach);

// The module only receives a count for unreviewed questions. Drafts and
// original text never enter this document.
function connectQuestions(module,host,formRoot,openRoot) {
  const tab=document.querySelector('[data-tab="open"],.activity-nav a[href="#open"]');
  const replies=element("section","","tr-published");
  replies.hidden=true;
  if(host)host.after(replies);
  const page="courses/"+module+"/";
  const office="#office";
  const open=formRoot?"#open":"index.html#open";
  const actions=element("div","","tr-inbox-actions");
  const countLink=link("Open Questions",open,"_top");
  const reload=element("button","Refresh");
  reload.type="button";
  if(host){
    actions.append(countLink,reload);
    host.prepend(actions);
  }
  const notice=element("p","Loading questions…");
  const list=element("div");
  if(openRoot){
    const refreshButton=element("button","Refresh questions");
    refreshButton.type="button";
    refreshButton.onclick=()=>refresh();
    openRoot.append(notice,list,refreshButton,document.createTextNode("  "),link("See answered questions",office,"_self"));
    notice.setAttribute("role","status");
  }
  let fingerprint="",loading;
  async function update(){
    try {
      const res=await fetch(worker+"/questions?module="+encodeURIComponent(module),{signal:AbortSignal.timeout(10000),cache:"no-store"});
      if(!res.ok)throw Error();
      const {items,pending}=await res.json();
      const waiting=items.filter(x=>x.status==="open"),answers=items.filter(x=>x.status==="published");
      const total=waiting.length+pending;
      const label="Open Questions ("+total+")";
      countLink.textContent=label;
      if(tab)tab.textContent=label;
      notice.textContent=(pending ? pending+(pending===1?" question is":" questions are")+" awaiting privacy review. ":"")+
        (waiting.length?"These questions are waiting for an instructor answer.":pending?"Approved wording will appear here.":"No questions are waiting for an answer.");
      list.replaceChildren(...waiting.map(x=>element("p",x.question,"tr-waiting")));
      const signature=JSON.stringify(answers);
      if(host && signature!==fingerprint){
        if(fingerprint && replies.querySelector("details[open]"))stopCurrent?.();
        fingerprint=signature;
        replies.hidden=!answers.length;
        replies.replaceChildren(element("h2","Answers from Prof. Roy"));
        instructorRows=answers.map(x=>({...x,module,publication:x.id,title:"Instructor answer",url:page+"#office"}));
        for(const row of instructorRows){
          const faq=element("details");
          faq.dataset.faq="";
          const body=element("p",row.answer);
          faq.append(element("summary",row.question),body);
          replies.append(faq);
          voicePanel(faq,row,null,body);
        }
      }
    } catch{
      notice.textContent="Questions could not be loaded. Please refresh.";
      countLink.textContent="Open Questions";
      if(tab)tab.textContent="Open Questions";
      list.replaceChildren();
    }
  }
  function refresh(){
    if(!loading)loading=update().finally(()=>{loading=null});
    return loading;
  }
  reload.onclick=refresh;
  tab?.addEventListener("click",refresh);
  window.addEventListener("hashchange",()=>{
    if(location.hash==="#open"||location.hash==="#office")refresh();
    if(location.hash==="#register" && formRoot?.closest("details"))formRoot.closest("details").open=true;
  });
  document.querySelector('[data-tab="office"]')?.addEventListener("click",()=>{
    for(const f of document.querySelectorAll('iframe[title*="office" i]'))f.contentWindow?.postMessage("tr-refresh",location.origin);
  });
  window.addEventListener("message",e=>{if(e.origin===location.origin && e.data==="tr-refresh")refresh()});
  window.addEventListener("focus",refresh);
  window.addEventListener("pageshow",refresh);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh()});
  setInterval(()=>{if(!document.hidden&&(openRoot?.getClientRects().length||host?.getClientRects().length))refresh()},60000);
  refresh();
  if(!formRoot)return;
  const form=element("form");
  const label=element("label","Your question for Prof. Roy");
  const box=element("textarea");
  box.id=label.htmlFor="tr-registration-text";
  box.rows=5;box.maxLength=500;box.minLength=5;box.required=true;
  box.placeholder="Which slide, example or step would you like explained?";
  const submit=element("button","Send to instructor");
  const challenge=element("div","","tr-tutor-challenge");
  const status=element("p");
  status.setAttribute("role","status");
  form.append(label,box,element("p","Use course content only. Leave out names, grades and personal details. TeachReach saves your question and emails it to the instructor. OpenAI may process it to draft a private reply. The instructor reviews what students see and must approve the answer before it can appear or be read aloud in Office Hours."),challenge,submit,status);
  formRoot.replaceChildren(form,link("View open questions",open,"_self"));
  if(location.hash==="#register" && formRoot.closest("details"))formRoot.closest("details").open=true;
  form.onsubmit=async e=>{
    e.preventDefault();
    const question=box.value.trim();
    if(submit.disabled)return;
    if(question.length<5){status.textContent="Please enter at least five characters.";return}
    submit.disabled=true;box.readOnly=true;
    try{
      status.textContent="Checking your browser…";
      const config=await (await fetch(worker+"/config",{signal:AbortSignal.timeout(10000)})).json();
      if(!config.siteKey)throw Error();
      const token=await verify(challenge,config.siteKey,"teachreach_register");
      status.textContent="Sending your question…";
      const res=await fetch(worker+"/register",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({module,question,token,history:[]}),signal:AbortSignal.timeout(20000)});
      if(res.status===429){status.textContent="The submission limit was reached. Your text is saved here. Please try again later.";return}
      if(!res.ok || !(await res.json()).accepted)throw Error();
      box.value="";
      status.textContent="Question received. Check Open Questions for review status and Office Hours for the answer.";
      refresh();
    } catch { status.textContent="Could not confirm submission. Your question is still here. Please try again." }
    finally{submit.disabled=false;box.readOnly=false}
  };
}
let instructorRows=[];
const registrationRoot=document.querySelector("[data-tr-register]");
const tutorRoot=document.querySelector("[data-tr-tutor]");
const currentModule=(registrationRoot || tutorRoot)?.dataset.module;
if(modules.includes(currentModule))connectQuestions(currentModule,tutorRoot,registrationRoot,document.querySelector("[data-tr-open]"));
