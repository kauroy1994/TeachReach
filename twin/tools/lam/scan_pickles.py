"""Static scan of pickle-based model files (nothing is loaded or executed).
Lists every module.name a pickle would import (GLOBAL / STACK_GLOBAL / INST opcodes) and flags anything outside an
allowlist of tensor/array/container types. Handles raw pickles, torch zip checkpoints (*/data.pkl) and TorchScript
archives (reports their code/ files, which TorchScript compiles rather than unpickles arbitrary globals from).
Usage: .venv-lam\Scripts\python.exe -I tools\lam\scan_pickles.py <file-or-dir> [...]
"""
import io
import pickle
import pickletools
import sys
import zipfile
from pathlib import Path

SAFE_PREFIXES = ("torch.", "collections.", "numpy.", "chumpy.", "scipy.sparse.", "_codecs.", "copyreg._reconstructor",
                 "builtins.set", "builtins.frozenset", "builtins.slice", "builtins.complex", "builtins.object",
                 "builtins.bytearray", "builtins.list", "builtins.dict", "builtins.tuple", "builtins.int",
                 "builtins.float", "builtins.str", "builtins.bool", "__builtin__.set", "__builtin__.object",
                 "copy_reg._reconstructor", "__torch__.")
DANGEROUS = ("os.", "posix.", "nt.", "subprocess.", "builtins.eval", "builtins.exec", "builtins.compile",
             "builtins.open", "builtins.getattr", "builtins.__import__", "__builtin__.eval", "runpy.", "socket.",
             "shutil.", "importlib.", "pty.", "sys.", "webbrowser.", "requests.", "urllib.")
EXTS = {".pkl", ".pt", ".pth", ".ckpt", ".bin", ".trcd", ".pickle", ".npy", ".npz"}


class _Dummy:
    """Stand-in for every global: accepts any construction/state, never imports or runs real code."""
    def __init__(self, *a, **k): pass
    def __call__(self, *a, **k): return _Dummy()
    def __setstate__(self, state): pass
    def __setitem__(self, k, v): pass
    def append(self, x): pass
    def extend(self, x): pass


class _RecordingUnpickler(pickle.Unpickler):
    def __init__(self, f, found):
        super().__init__(f, encoding="latin1")
        self.found = found

    def find_class(self, module, name):
        self.found.add(f"{module}.{name}")
        return _Dummy

    def persistent_load(self, pid):
        return _Dummy()


def globals_in(data: bytes):
    found, strings = set(), []
    try:
        for op, arg, _ in pickletools.genops(io.BytesIO(data)):
            if op.name in ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "BINUNICODE8"):
                strings.append(arg)
            elif op.name in ("GLOBAL", "INST"):
                found.add(arg.replace(" ", "."))
            elif op.name == "STACK_GLOBAL" and len(strings) >= 2:
                found.add(f"{strings[-2]}.{strings[-1]}")
    except Exception:
        # e.g. Python 2 pickles with latin1 byte strings: walk them with a recording unpickler that maps every
        # global to an inert dummy (nothing is imported or executed)
        try:
            _RecordingUnpickler(io.BytesIO(data), found).load()
            found.add("<scanned with recording unpickler>")
        except Exception as e:
            found.add(f"<parse stopped: {type(e).__name__}: {e}>")
    return found


def scan(path: Path):
    raw = path.read_bytes()
    results = {}
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = z.namelist()
            for n in names:
                if n.endswith(".pkl"):
                    results[n] = globals_in(z.read(n))
            code = [n for n in names if "/code/" in n and n.endswith(".py")]
            if code:
                results["<torchscript code files>"] = {f"{len(code)} files e.g. {code[0]}"}
    elif raw[:6] == b"\x93NUMPY":
        hdr = raw[10:10 + int.from_bytes(raw[8:10], "little")].decode("latin1")
        results["<npy header>"] = {hdr.strip()}
        if "|O" in hdr or "'O'" in hdr or "object" in hdr:
            results["<npy object array: pickled payload>"] = globals_in(raw[10 + len(hdr):])
    elif raw[:12] == b"\x80\x02\x8a\nl\xfc\x9cF\xf9 j\xa8":
        # legacy torch.save: magic, protocol, sys_info, DATA, storage keys pickles, then raw storage bytes
        bio, found = io.BytesIO(raw), set()
        for i in range(5):
            start = bio.tell()
            for op, _, pos in pickletools.genops(bio):
                if op.name == "STOP":
                    break
            found |= globals_in(raw[start:bio.tell()])
        results["<legacy torch.save, 5 pickles>"] = found
    else:
        results["<raw pickle>"] = globals_in(raw)
    return results


def main():
    files = []
    for a in sys.argv[1:]:
        p = Path(a)
        files += [f for f in p.rglob("*") if f.suffix.lower() in EXTS] if p.is_dir() else [p]
    any_bad = False
    for f in sorted(files):
        if f.suffix == ".npz":
            with zipfile.ZipFile(f) as z:
                res = {}
                for n in z.namelist():
                    b = z.read(n)
                    hl = int.from_bytes(b[8:10], "little")
                    res[n] = globals_in(b[10 + hl:]) if b"|O" in b[:10 + hl] else {"plain array"}
        else:
            res = scan(f)
        flat = set().union(*res.values()) if res else set()
        bad = sorted(g for g in flat if g.startswith(DANGEROUS))
        unknown = sorted(g for g in flat if not g.startswith(SAFE_PREFIXES) and not g.startswith("<") and g not in bad
                         and g != "plain array" and not g.startswith("{"))
        status = "DANGEROUS" if bad else ("REVIEW" if unknown else "ok")
        any_bad |= bool(bad)
        print(f"[{status}] {f} ({f.stat().st_size/1e6:.1f} MB)")
        imports = sorted(g for g in flat if not g.startswith(("<", "{")) and g != "plain array" and "files e.g." not in g)
        print(f"    imports ({len(imports)}): {imports[:12]}{' ...' if len(imports) > 12 else ''}")
        for k, v in res.items():
            extra = sorted(x for x in v if x.startswith("<") or x.startswith("{") or "files e.g." in x)
            if extra:
                print(f"    {k}: {extra[:3]}")
        if bad:
            print("    dangerous:", bad)
        if unknown:
            print("    non-allowlisted imports:", unknown[:30])
    sys.exit(1 if any_bad else 0)


if __name__ == "__main__":
    main()
