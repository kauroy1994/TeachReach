// The browser can redeem a single-use ticket, never submit arbitrary speech.
const moduleOne = "ml-foundations/module-01";
const endpoint = "https://openrouter.ai/api/v1/audio/speech";
const enabled = env => !!(env.OPENROUTER_API_KEY && env.ROY_VOICE && env.BUDGET);
const vault = env => env.BUDGET.get(env.BUDGET.idFromName("voice-pilot-v1"));

export async function offerVoice(env, module, claims) {
  if (module !== moduleOne || !enabled(env)) return {};
  const text = claims.map(c => c.text).join(" ").replace(/[\[\]<>]/gu," ").replace(/\s+/gu," ").trim();
  if (!text || new TextEncoder().encode(text).length > 1200 ||
      /https?:\/\/|@|(?:\d[ -]?){9}/iu.test(text)) return {};
  try {
    const ticket = crypto.randomUUID();
    const response = await vault(env).fetch("https://budget.internal/issue", {
      method:"POST", body:JSON.stringify({ticket, text})
    });
    if (response.ok) return {voiceTicket:ticket};
  } catch { /* Text and sources remain available. */ }
  return {};
}

export async function redeemVoice(env, data, ip, respond, fetcher) {
  if (!enabled(env) || !ip || typeof data?.ticket !== "string" ||
      !/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(data.ticket) ||
      Object.keys(data).length !== 1) return respond({error:"Invalid ticket"},400);
  let step="limit";
  try {
    if (!(await env.BURST.limit({key:"voice:"+ip})).success) return respond({error:"Busy"},429);
    step="ticket";
    const answer = await vault(env).fetch("https://budget.internal/redeem",{method:"POST",body:data.ticket});
    if (!answer.ok) return respond({error:"Expired"},410);
    const input = await answer.text();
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
    step='playback';
    const headers = new Headers(respond(null,204).headers);
    headers.set("Content-Type","audio/mpeg");
    return new Response(audio.body,{headers});
  } catch (err) {
    const reason = ["redirect","header","timeout","illegal invocation","connection","signal","network","subrequest","fetch"].find(t=>String(err.message).toLowerCase().includes(t));
    return respond({error:"Voice unavailable",status:step+"-"+(reason || "retry")},503);
  }
}
