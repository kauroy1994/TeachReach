"""Tiny dependency-free BM25 retrieval over the files in course/."""
import math, re, pathlib
from collections import Counter

TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("a an the of and or to in on for is are was were be it this that with as at by from".split())

def tok(s):
    return [t for t in TOKEN.findall(s.lower()) if t not in STOP]

def read_file(p: pathlib.Path) -> str:
    ext = p.suffix.lower()
    try:
        if ext in (".txt", ".md", ".csv"):
            return p.read_text(encoding="utf-8", errors="ignore")
        if ext == ".pdf":
            from pypdf import PdfReader
            return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
        if ext == ".pptx":
            from pptx import Presentation
            out = []
            for i, slide in enumerate(Presentation(str(p)).slides, 1):
                for sh in slide.shapes:
                    if getattr(sh, "has_text_frame", False):
                        out.append(f"[slide {i}] " + sh.text_frame.text)
            return "\n".join(out)
    except Exception as e:
        print(f"[retrieval] could not read {p.name}: {e}")
    return ""

class Index:
    def __init__(self, folder, cfg, docs=None):
        """folder: index every readable file in it. docs: or index these dicts ({"source", "text", ...extra
        fields kept on each hit}) instead, e.g. TeachReach's published passages."""
        self.folder, self.cfg, self.docs = (pathlib.Path(folder) if folder else None), cfg, docs
        self.build()

    def _add(self, source, text, extra=None):
        size, ov = self.cfg["chunk_words"], self.cfg["overlap_words"]
        words = text.split()
        step = max(1, size - ov)
        for i in range(0, len(words), step):
            piece = " ".join(words[i:i + size])
            if piece:
                self.chunks.append({"source": source, "text": piece, "tf": Counter(tok(piece)), "extra": extra or {}})

    def build(self):
        self.chunks, self.files = [], []
        if self.docs is not None:
            for d in self.docs:
                self._add(d["source"], d["text"], {k: v for k, v in d.items() if k not in ("source", "text")})
            self.files = sorted({d["source"] for d in self.docs})
        else:
            for p in sorted(self.folder.glob("**/*")):
                if not p.is_file():
                    continue
                text = read_file(p)
                if not text.strip():
                    continue
                self.files.append(p.name)
                self._add(p.name, text)
        self.N = len(self.chunks)
        self.df = Counter(t for c in self.chunks for t in c["tf"])
        self.avg = (sum(sum(c["tf"].values()) for c in self.chunks) / self.N) if self.N else 1
        print(f"[retrieval] indexed {self.N} chunks from {len(self.files)} files")

    def search(self, query, k=4, boost=None):
        """boost(chunk) -> score multiplier (e.g. prefer the student's current module)."""
        q, k1, b = tok(query), 1.5, 0.75
        scored = []
        for c in self.chunks:
            dl, s = sum(c["tf"].values()), 0.0
            for t in q:
                f = c["tf"].get(t, 0)
                if f:
                    idf = math.log(1 + (self.N - self.df[t] + 0.5) / (self.df[t] + 0.5))
                    s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / self.avg))
            if s > 0:
                scored.append((s * (boost(c) if boost else 1), c))
        scored.sort(key=lambda x: -x[0])
        return [{"source": c["source"], "text": c["text"], "score": round(s, 2), **c["extra"]} for s, c in scored[:k]]
