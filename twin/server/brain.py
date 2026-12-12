"""Swappable LLM 'brain'. Providers: file_bridge, claude_api, gemini, ollama."""
import asyncio, json, os, pathlib, re, time, uuid
import httpx
from .persona import system_prompt, user_prompt, parse_reply

STRONG_HINT = re.compile(r"\b(why|prove|derive|compare|explain how|difference|analy[sz]e)\b", re.I)

class Brain:
    def __init__(self, cfg, root):
        self.cfg, self.root = cfg, pathlib.Path(root)
        self.bridge = self.root / "bridge"
        for d in ("requests", "responses", "done"):
            (self.bridge / d).mkdir(parents=True, exist_ok=True)

    async def answer(self, question, history, chunks, teacher=None):
        provider = self.cfg["brain"]["provider"]
        sys_p = system_prompt(self.cfg, teacher)
        if provider == "file_bridge":
            raw = await self._file_bridge(question, history, chunks, sys_p)
        elif provider == "claude_api":
            raw = await self._claude(question, history, chunks, sys_p)
        elif provider == "gemini":
            raw = await self._gemini(question, history, chunks, sys_p)
        elif provider == "ollama":
            raw = await self._ollama(question, history, chunks, sys_p)
        else:
            raise ValueError(f"unknown provider {provider}")
        r = parse_reply(raw)
        r["sources"] = sorted({c["source"] for c in chunks})
        return r

    # --- file bridge: Claude (in the chat) reads requests/ and writes responses/ ---
    async def _file_bridge(self, question, history, chunks, sys_p):
        rid = f"{int(time.time())}-{uuid.uuid4().hex[:6]}"
        req = {"id": rid, "system": sys_p, "history": history, "question": question,
               "context": chunks,
               "reply_format": 'Write bridge/responses/%s.json as {"emotion": "...", "text": "...", "handoff": false}' % rid}
        (self.bridge / "requests" / f"{rid}.json").write_text(json.dumps(req, indent=2), encoding="utf-8")
        resp = self.bridge / "responses" / f"{rid}.json"
        deadline = time.time() + self.cfg["brain"]["timeout_seconds"]
        while time.time() < deadline:
            if resp.exists():
                await asyncio.sleep(0.3)  # let the write finish
                raw = resp.read_text(encoding="utf-8")
                (self.bridge / "requests" / f"{rid}.json").replace(self.bridge / "done" / f"{rid}.req.json")
                resp.replace(self.bridge / "done" / f"{rid}.resp.json")
                return raw
            await asyncio.sleep(1)
        raise TimeoutError("no response in bridge/responses before timeout")

    def _msgs(self, question, history, chunks):
        return history + [{"role": "user", "content": user_prompt(question, chunks)}]

    async def _claude(self, question, history, chunks, sys_p):
        c = self.cfg["brain"]["claude_api"]
        model = c["strong_model"] if STRONG_HINT.search(question) else c["model"]
        async with httpx.AsyncClient(timeout=60) as h:
            r = await h.post("https://api.anthropic.com/v1/messages",
                headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                json={"model": model, "max_tokens": 400, "system": sys_p,
                      "messages": self._msgs(question, history, chunks)})
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json()["content"])

    async def _gemini(self, question, history, chunks, sys_p):
        model = self.cfg["brain"]["gemini"]["model"]
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in self._msgs(question, history, chunks)]
        async with httpx.AsyncClient(timeout=60) as h:
            r = await h.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": os.environ["GEMINI_API_KEY"]},
                json={"systemInstruction": {"parts": [{"text": sys_p}]}, "contents": contents})
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]

    async def _ollama(self, question, history, chunks, sys_p):
        o = self.cfg["brain"]["ollama"]
        # think=False: Qwen3 otherwise reasons for seconds before answering (and leaks <think> text).
        # num_ctx caps the context (and so the GPU memory it reserves); keep_alive keeps it loaded between questions.
        # Ollama 0.40 ignored think=False for qwen3 (7 Dec 2026), so also use Qwen3's own "/no_think" switch and
        # drop anything up to a closing </think> (the opening tag is not always returned).
        # Best fix: a non-thinking model (qwen3:4b-instruct); the switches below only matter for thinking models.
        msgs = self._msgs(question, history, chunks)
        if "qwen3" in o["model"] and "instruct" not in o["model"]:
            msgs[-1] = {**msgs[-1], "content": msgs[-1]["content"] + " /no_think"}
        async with httpx.AsyncClient(timeout=120) as h:
            r = await h.post(o["url"] + "/api/chat", json={"model": o["model"], "stream": False, "think": False,
                "keep_alive": o.get("keep_alive", "30m"), "options": {"num_ctx": o.get("num_ctx", 4096)},
                "messages": [{"role": "system", "content": sys_p}] + msgs})
            r.raise_for_status()
            text = r.json()["message"]["content"]
            return text.split("</think>")[-1].strip()
