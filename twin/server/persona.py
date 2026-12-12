"""Persona prompt and reply parsing (emotion tag + hand-off flag)."""
import json, re

EMOTIONS = ["neutral", "warm", "serious", "encouraging", "curious", "apologetic"]

def system_prompt(cfg, teacher=None):
    """teacher: optional override of cfg["teacher"] (e.g. the TeachReach persona)."""
    t = {**cfg["teacher"], **(teacher or {})}
    return (
        f"You are the AI teaching assistant digital twin of {t['name']}, for the course '{t['course']}'. "
        f"Speaking style: {t['style_notes']}\n"
        "You are speaking aloud in a live conversation: answer in 2-5 short spoken sentences, no markdown, no lists.\n"
        "Answer ONLY from the provided course material. If it does not cover the question, say so plainly and "
        "offer to pass it to the teacher; never invent facts, dates or policies. Mention the source name briefly "
        "when you rely on it (for example 'as in the syllabus').\n"
        f"Hand off to the real teacher (reply with [handoff]) for: {', '.join(t['handoff_topics'])}.\n"
        "You are an AI and must say so if asked.\n"
        f"Begin every reply with exactly one emotion tag from: {', '.join('['+e+']' for e in EMOTIONS)}."
    )

def format_context(chunks):
    if not chunks:
        return "(no relevant course material found)"
    return "\n\n".join(f"[{c['source']}]\n{c['text']}" for c in chunks)

def user_prompt(question, chunks):
    return f"COURSE MATERIAL:\n{format_context(chunks)}\n\nSTUDENT QUESTION: {question}"

def parse_reply(raw):
    raw = (raw or "").strip()
    try:
        d = json.loads(raw)
        text, emo, handoff = d.get("text", ""), d.get("emotion", "neutral"), bool(d.get("handoff", False))
    except Exception:
        text, emo, handoff = raw, "neutral", False
        m = re.match(r"\s*\[(\w+)\]\s*", text)
        if m:
            tag = m.group(1).lower()
            if tag == "handoff":
                handoff = True
            elif tag in EMOTIONS:
                emo = tag
            text = text[m.end():]
        if "[handoff]" in text.lower():
            handoff = True
            text = re.sub(r"\[handoff\]", "", text, flags=re.I).strip()
    if emo not in EMOTIONS:
        emo = "neutral"
    return {"text": text.strip(), "emotion": emo, "handoff": handoff}
