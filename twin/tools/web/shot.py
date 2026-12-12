"""Screenshot a page with headless Edge after a real wait (WebGL heads need seconds of live frames).

Usage: .venv\\Scripts\\python.exe tools\\web\\shot.py <url> <out.png> [--wait 18] [--size 900x700]
Starts Edge headless with remote debugging, waits, captures via the DevTools protocol, closes Edge.
"""
import argparse
import asyncio
import base64
import json
import subprocess
import tempfile
import time
import urllib.request

import websockets

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


async def capture(ws_url, out, js=None):
    async with websockets.connect(ws_url, max_size=50_000_000) as ws:
        if js:
            await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                      "params": {"expression": js, "returnByValue": True, "awaitPromise": True}}))
            while True:
                m = json.loads(await ws.recv())
                if m.get("id") == 1:
                    print("eval:", json.dumps(m.get("result", {}).get("result", {}).get("value", m))[:2000])
                    break
            await asyncio.sleep(1.5)   # let a few frames render with the change
        await ws.send(json.dumps({"id": 2, "method": "Page.captureScreenshot", "params": {"format": "png"}}))
        while True:
            m = json.loads(await ws.recv())
            if m.get("id") == 2:
                open(out, "wb").write(base64.b64decode(m["result"]["data"]))
                return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--wait", type=float, default=18)
    ap.add_argument("--size", default="900x700")
    ap.add_argument("--port", type=int, default=9333)
    ap.add_argument("--eval", default=None, help="JavaScript to run (and print) before the screenshot")
    args = ap.parse_args()
    w, h = args.size.split("x")
    prof = tempfile.mkdtemp(prefix="edgeshot_")
    p = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={args.port}", f"--user-data-dir={prof}",
                          "--no-first-run", "--no-default-browser-check", "--disable-sync", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", f"--window-size={w},{h}",
                          "--autoplay-policy=no-user-gesture-required", args.url],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(args.wait)
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{args.port}/json"))
        page = next(t for t in tabs if t.get("type") == "page" and t.get("url", "").startswith(args.url.split("?")[0]))
        asyncio.run(capture(page["webSocketDebuggerUrl"], args.out, args.eval))
        print("wrote", args.out)
    finally:
        p.terminate()


if __name__ == "__main__":
    main()
