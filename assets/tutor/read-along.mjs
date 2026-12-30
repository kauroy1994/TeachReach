// Read along using the same decoded audio clock as the avatar. No student text or
// audio leaves the browser for alignment. The MP3 response has no word marks.
const operators = {"<=":"less than or equal to","≤":"less than or equal to",
  ">=":"greater than or equal to","≥":"greater than or equal to","<":"less than",
  ">":"greater than","@":"matrix multiply","×":"times","→":"to"};
const tokenPattern = /[\p{L}\p{N}_]+(?:[’'][\p{L}\p{N}_]+|(?<=\d)\.\d+)*|<=|>=|[≤≥<>@×→=+−÷%*/^&-]/gu;

function sentences(text) {
  if (typeof Intl.Segmenter === "function") {
    return Array.from(new Intl.Segmenter("en",{granularity:"sentence"}).segment(text),s=>s.segment);
  }
  return text.split(/(?<=[.!?\n])(?=\s)/u);
}

// Use the same normalization, UTF-8 limit and sentence cutoff as voice.mjs.
// Carry original word indices through expansions such as ≤ and compact formulas.
export function transcript(texts) {
  const words=[], parts=[], groups=[];
  let chunk="", part=[], offset=0;
  const bytes=new TextEncoder();
  function flush() {
    if (chunk) parts.push({text:chunk,words:part});
    part=[]; chunk="";
  }
  for (const text of texts) {
    const ranges=[];
    for (const sentence of sentences(text)) {
      const range={text:sentence,words:[]};
      for (const match of sentence.matchAll(tokenPattern)) {
        const raw=match[0], from=match.index;
        const word={raw,from,index:words.length,start:offset+from,range,
          weight:0, pause:0};
        words.push(word);
        range.words.push(word);
      }
      for (let i=0;i<range.words.length;i++) {
        const word=range.words[i], next=range.words[i+1];
        const tail=sentence.slice(word.from+word.raw.length,next?.from);
        word.pause=!next?2:/[,;:\n—]/.test(tail)?1:0;
      }
      ranges.push(range);
      offset+=sentence.length;
    }
    groups.push(ranges);
    offset++;
  }
  const text=texts.join(" ");
  let cursor=0;
  for (const match of text.matchAll(/<=|>=|[≤≥<>@×→]|[^\s\[\]•≤≥<>@×→]+/gu)) {
    const start=match.index, end=start+match[0].length;
    const ids=[];
    while (cursor<words.length && words[cursor].start<end) {
      if (words[cursor].start>=start) ids.push(words[cursor]);
      cursor++;
    }
    for (const token of (operators[match[0]] || match[0]).split(" ")) {
      if ((chunk.length>550 && /[.!?]$/.test(chunk)) ||
          bytes.encode(chunk+" "+token).length>900) flush();
      chunk+=(chunk?" ":"")+token;
      for (const word of ids) {
        let item=part.at(-1);
        if (item?.word!==word) {
          item={word,weight:0};
          part.push(item);
        }
        const s=operators[word.raw]?token:word.raw;
        const syllables=s.match(/[aeiouy]+/gi)?.length || 1;
        const digits=s.match(/\d/g)?.length || 0;
        const weight=digits?1+.62*digits:.64+.42*syllables+.085*s.length;
        item.weight+=weight;
        word.weight+=weight;
      }
    }
  }
  flush();
  return {words,groups,parts};
}

// Locate speech onsets and pauses in 10 ms frames. Align text boundaries to
// those frames with a duration prior. A strong pause is a better sentence
// boundary than an equally close dip between syllables.
export function align(buffer, items) {
  if (!items.length) return [];
  const samples=buffer.getChannelData(0), hop=Math.max(1,Math.round(buffer.sampleRate/100));
  const n=Math.ceil(samples.length/hop), energy=new Float32Array(n);
  let peak=0;
  for (let i=0;i<n;i++) {
    let sum=0;
    const end=Math.min(samples.length,(i+1)*hop);
    for (let j=i*hop;j<end;j++) sum+=samples[j]*samples[j];
    energy[i]=Math.sqrt(sum/hop);
    peak=Math.max(peak,energy[i]);
  }
  const floor=Math.max(.001,peak*.038);
  let first=0,last=n;
  while (first<n && energy[first]<floor) first++;
  while (last>first && energy[last-1]<floor) last--;
  if (last-first<items.length) {first=0;last=n;}
  const clock=new Float64Array(n+1), breaks=[];
  for (let i=first;i<last;) {
    if (energy[i]>=floor) {clock[i+1]=clock[i]+1;i++;continue;}
    let j=i+1;
    while (j<last && energy[j]<floor) j++;
    const gap=j-i;
    for (let k=i;k<j;k++) clock[k+1]=clock[k]+(gap>=8 ? .08 : .7);
    if (gap>=3) breaks.push({at:j,gap});
    i=j;
  }
  const total=items.reduce((sum,x)=>sum+x.weight,0);
  const anchors=[{index:0,frame:first}];
  let weight=0;
  for (let i=1;i<items.length;i++) {
    const prev=items[i-1];
    weight+=prev.weight;
    const target=clock[last]*weight/total;
    if (!prev.word.pause) continue;
    const strong=prev.word.pause===2;
    const radius=Math.min(strong?165:65,(last-first)*.13);
    let best=null, score=0;
    for (const br of breaks) {
      if (br.gap<(strong?10:6)) continue;
      const prevAnchor=anchors.at(-1);
      if (br.at-prevAnchor.frame<(i-prevAnchor.index)*3 || last-br.at<(items.length-i)*3) continue;
      const distance=Math.abs(clock[br.at]-target);
      const quality=Math.min(1,br.gap/(strong?30:17))-distance/radius;
      if (quality>score) {best=br.at;score=quality;}
    }
    if (best!==null) anchors.push({index:i,frame:best});
  }
  anchors.push({index:items.length,frame:last});
  const marks=[];
  for (let a=1;a<anchors.length;a++) {
    const left=anchors[a-1],right=anchors[a];
    let amount=0, pos=left.frame, acc=0;
    for (let i=left.index;i<right.index;i++) amount+=items[i].weight;
    for (let i=left.index;i<right.index;i++) {
      const target=clock[left.frame]+(clock[right.frame]-clock[left.frame])*acc/amount;
      while (pos<right.frame && clock[pos]<target) pos++;
      let at=pos;
      if (i>left.index) {
        let cost=Infinity;
        for (let j=Math.max(left.frame,pos-7);j<Math.min(right.frame,pos+8);j++) {
          const value=Math.abs(j-pos)/8+Math.min(1,energy[j]/(3*floor));
          if (value<cost) {cost=value;at=j;}
        }
      }
      const seconds=at*hop/buffer.sampleRate;
      marks.push({time:Math.max(seconds,(marks.at(-1)?.time??-.01)+.01),word:items[i].word});
      acc+=items[i].weight;
    }
  }
  return marks;
}

function span(name,text="") {
  const node=document.createElement("span");
  node.className=name;
  node.textContent=text;
  return node;
}

// Decorate only the plain answer text. Preserve links, source quotations,
// disclosure controls, whitespace, and any neighboring worked examples.
export function reader(container,answer,questionNode=null) {
  let plan,active,follow=false,listeners;
  function build() {
    const targets=questionNode ? [questionNode] : container.matches(".tr-tutor-turn")
      ? [...container.querySelectorAll(":scope > .tr-tutor-claim")]
      : [container.querySelector(":scope > #faqAnswer") || container.querySelector(":scope > p")];
    const nodes=targets.map(el=>el?.firstChild);
    if (!nodes.length || nodes.some(node=>node?.nodeType!==Node.TEXT_NODE)) return;
    const texts=nodes.map(node=>node.data);
    if (texts.join(" ").trim()!==answer.trim()) return;
    const model=transcript(texts);
    nodes.forEach((node,i)=>{
      const fragment=document.createDocumentFragment();
      for (const range of model.groups[i]) {
        const line=range.node=span("tr-sentence");
        let at=0;
        for (const word of range.words) {
          word.node=span("tr-word",word.raw);
          line.append(range.text.slice(at,word.from),word.node);
          at=word.from+word.raw.length;
        }
        line.append(range.text.slice(at));
        fragment.append(line);
      }
      node.replaceWith(fragment);
    });
    return model;
  }
  function clear() {
    active?.node.classList.remove("tr-speaking");
    active?.range.node.classList.remove("tr-reading");
    active=null;
  }
  function show(word) {
    if (!word || active===word) return;
    if (active?.range!==word.range) {
      active?.range.node.classList.remove("tr-reading");
      word.range.node.classList.add("tr-reading");
    }
    active?.node.classList.remove("tr-speaking");
    active=word;
    word.node.classList.add("tr-speaking");
    if (!follow) return;
    const r=word.node.getBoundingClientRect();
    const top=document.getElementById("tr-global-nav")?.getBoundingClientRect().bottom || 0;
    let outside=r.top<top+10 || r.bottom>innerHeight-16;
    const frame=window.frameElement;
    if (frame) {
      const box=frame.getBoundingClientRect();
      const header=frame.ownerDocument.getElementById("tr-global-nav");
      outside ||= box.top+r.top<(header?.getBoundingClientRect().bottom || 0)+10 ||
        box.top+r.bottom>frame.ownerDocument.documentElement.clientHeight-16;
    }
    if (outside) word.node.scrollIntoView({block:"center",inline:"nearest",behavior:"instant"});
  }
  function start() {
    plan ||= build();
    if (!plan || listeners) return;
    follow=!matchMedia("(prefers-reduced-motion: reduce)").matches;
    listeners=new AbortController();
    const pause=()=>{follow=false;};
    const opts={passive:true,signal:listeners.signal};
    for (const doc of [document,window.frameElement?.ownerDocument]) {
      if (!doc) continue;
      for (const event of ["wheel","touchmove","pointerdown"]) doc.addEventListener(event,pause,opts);
      doc.addEventListener("keydown",e=>{
        if (["PageUp","PageDown","ArrowUp","ArrowDown","Home","End"," "].includes(e.key)) pause();
      },opts);
    }
  }
  return {
    segment(buffer,part,total) {
      start();
      if (!plan?.words.length) return ()=>{};
      const list=plan.parts.length===total ? plan.parts[part].words :
        plan.words.slice(Math.floor(part*plan.words.length/total),Math.floor((part+1)*plan.words.length/total))
          .map(word=>({word,weight:word.weight||1}));
      const marks=align(buffer,list);
      let index=-1;
      return elapsed=>{
        while (index+1<marks.length && marks[index+1].time<=elapsed) index++;
        if (index>=0) show(marks[index].word);
      };
    },
    boundary(index) {
      start();
      if (!plan) return;
      show(plan.words.find(word=>word.start+word.raw.length>index));
    },
    clear,
    stop() {
      clear();
      listeners?.abort();
      listeners=null;
    }
  };
}
