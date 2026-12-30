// Only course answers from the build or single-use, audited live tickets may be spoken.
const endpoint = "https://openrouter.ai/api/v1/audio/speech";
const enabled = env => !!(env.OPENROUTER_API_KEY && env.ROY_VOICE && env.BUDGET);
const vault = env => env.BUDGET.get(env.BUDGET.idFromName("voice-pilot-v1"));


// Leave room for multibyte notation. Prefer breaks between complete sentences.
export function parts(text) {
  const clean = text.replace(/[\[\]]/gu," ").replace(/<=|≤/g," less than or equal to ")
    .replace(/>=|≥/g," greater than or equal to ").replace(/</g," less than ").replace(/>/g," greater than ")
    .replace(/@/g," matrix multiply ").replace(/×/g," times ").replace(/→/g," to ")
    .replace(/•/g," ").replace(/\s+/gu," ").trim();
  const chunks = [];
  let current = "";
  const bytes = new TextEncoder();
  for (const word of clean.split(" ")) {
    if (current && ((current.length > 550 && /[.!?]$/.test(current)) ||
        bytes.encode(current + " " + word).length > 900)) {
      chunks.push(current);
      current = "";
    }
    if (bytes.encode(word).length > 900) return [];
    current = current ? current + " " + word : word;
  }
  if (current) chunks.push(current);
  return chunks;
}

export async function offerVoice(env, module, claims) {
  if (!enabled(env)) return {};
  const text = claims.map(c => c.text).join(" ");
  if (/https?:\/\/|\S@\S|(?:\d[ -]?){9}/iu.test(text)) return {};
  const chunks = parts(text);
  if (!chunks.length || chunks.length > 10) return {};
  try {
    const tickets = await Promise.all(chunks.map(async text => {
      const ticket = crypto.randomUUID();
      const response = await vault(env).fetch("https://budget.internal/issue", {
        method:"POST", body:JSON.stringify({ticket, text})
      });
      if (!response.ok) throw Error();
      return ticket;
    }));
    return {voiceTicket:tickets[0], ...(tickets.length > 1 ? {voiceTickets:tickets} : {})};
  } catch { return {}; }
}

async function publicKey(input) {
  const hash = await crypto.subtle.digest("SHA-256",new TextEncoder().encode(input));
  return "lesson-s21-v1:" + Array.from(new Uint8Array(hash), b=>b.toString(16).padStart(2,"0")).join("");
}

// The overview matcher only accepts fixed course phrases, never free-form text.
function wantsOverview(question) {
  const text = question.toLowerCase().replace(/’/g, "'").replace(/what's/g, "what is")
    .trim().replace(/[?.!]+$/, "").replace(/^please | please$/g, "").replace(/\s+/g, " ");
  return /^(?:what is (?:this|the current) (?:module|lesson) (?:about|on)|what (?:does|will) this (?:module|lesson) cover|what (?:topics|concepts) (?:are covered|will we cover) (?:in |by )?(?:this (?:module|lesson)|here)|what (?:will|should) (?:i|we) (?:learn|know)(?: (?:in|from|after|by the end of) this (?:module|lesson)| here)?|(?:summarize|summarise|explain) this (?:module|lesson)|(?:can you )?give me (?:a summary|an overview) of this (?:module|lesson)|what are (?:the |this module's )?learning (?:goals|objectives|outcomes)(?: (?:of|for) this (?:module|lesson))?)$/.test(text);
}

export async function redeemVoice(env, data, ip, respond, fetcher, catalog) {
  if (!enabled(env) || !ip) return respond({error:"Voice unavailable"},503);
  const ticket = typeof data?.ticket === "string" && Object.keys(data).length === 1 &&
    /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(data.ticket);
  const questionOnly = data?.section === "question";
  const orientation = questionOnly && typeof data.question==="string" && data.question.length<=120 &&
    wantsOverview(data.question) && catalog?.get(data.module)?.get("What is this module about?");
  const saved = typeof data?.module === "string" && typeof data.question === "string" &&
    Number.isInteger(data.part) && data.part >= 0 && Object.keys(data).length === (questionOnly ? 4 : 3) &&
    (orientation || catalog?.get(data.module)?.get(data.question));
  if (!ticket && !saved) return respond({error:"Unknown answer"},400);
  let step="limit";
  try {
    if (!(await env.BURST.limit({key:"voice:"+ip})).success) return respond({error:"Busy"},429);
    let input, key;
    const headers = new Headers(respond(null,204).headers);
    headers.set("Content-Type","audio/mpeg");
    if (saved) {
      const chunks = parts(questionOnly ? data.question : saved);
      input = chunks[data.part];
      if (!input) return respond({error:"Unknown segment"},400);
      headers.set("Access-Control-Expose-Headers","X-Voice-Parts");
      headers.set("X-Voice-Parts",String(chunks.length));
      key = await publicKey(input);
      const cached = await env.ROY_VOICE.get(key,"arrayBuffer").catch(()=>null);
      if (cached?.byteLength) return new Response(cached,{headers});
    } else {
      step="ticket";
      const answer = await vault(env).fetch("https://budget.internal/redeem",{method:"POST",body:data.ticket});
      if (!answer.ok) return respond({error:"Expired"},410);
      input = await answer.text();
    }
    step="reference";
    const [clip, transcript] = await Promise.all(["roy-mp3-v1","roy-words-v1"].map(k=>env.ROY_VOICE.get(k)));
    if (!clip || !input) return respond({error:"Voice unavailable",status:clip?"empty":"missing"},503);
    const refs = [{type:"input_audio",input_audio:{data:"data:audio/mpeg;base64,"+clip.trim()}}];
    if (transcript) refs.push({type:"text",text:transcript});
    step="network";
    const audio = await fetcher(endpoint, {
      method:"POST", signal:AbortSignal.timeout(45000), redirect:"manual",
      headers:{Authorization:"Bearer "+env.OPENROUTER_API_KEY,"Content-Type":"application/json"},
      body:JSON.stringify({model:"fish-audio/s2.1-pro",input,input_references:refs,response_format:"mp3"})
    });
    if (!audio.ok || !audio.body || !/^(audio\/|application\/octet-stream)/i.test(audio.headers.get("Content-Type") || "")) {
      const msg = await audio.json().catch(()=>null);
      const reason = String(msg?.error?.message || "");
      const tag = ["credit","auth","provider","endpoint","audio","reference","input","model","format","policy","limit","key","voice"].find(k=>reason.toLowerCase().includes(k));
      return respond({error:"Speech provider unavailable",status:"provider-"+audio.status+"-"+(tag || "response")},502);
    }
    if (key) {
      const bytes = await audio.arrayBuffer();
      if (!bytes.byteLength) return respond({error:"Empty audio"},502);
      // Only public course segments can enter this namespace. Never cache student conversations.
      try { await env.ROY_VOICE.put(key,bytes,{expirationTtl:2592000}); } catch { /* Still play this response. */ }
      return new Response(bytes,{headers});
    }
    return new Response(audio.body,{headers});
  } catch (err) {
    const reason = ["redirect","header","timeout","illegal invocation","connection","signal","network","subrequest","fetch"].find(t=>String(err.message).toLowerCase().includes(t));
    return respond({error:"Voice unavailable",status:step+"-"+(reason || "retry")},503);
  }
}
