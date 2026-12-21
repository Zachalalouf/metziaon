"""Probe: does the AliExpress affiliate API give product videos, and can we download them?"""
import json, sys, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from ali import Ali
P = [p for p in json.loads(Path("data/products.json").read_text("utf-8")) if not p.get("hidden")]
P = sorted(P, key=lambda p: -p.get("created", 0))[:40]
a = Ali()
import time
_call = a.call
def call(*x, **k):
    for i in range(8):
        try:
            return _call(*x, **k)
        except Exception as e:
            if "ApiCallLimit" not in str(e): raise
            time.sleep(3 + i * 2)
    return _call(*x, **k)
a.call = call
import time
det = []
for i in range(0, len(P), 20):
    det += a.details([p["ali_id"] for p in P[i:i + 20]]); time.sleep(2)
print("details:", len(det))
keys = set()
for d in det:
    keys |= set(d.keys())
print("keys:", sorted(keys))
withv = [d for d in det if d.get("product_video_url")]
print("with video:", len(withv), "of", len(det))
time.sleep(2)
res = a.search("kitchen organizer", page_size=50)
print("search with video:", sum(1 for d in res if d.get("product_video_url")), "of", len(res))
for d in (withv or [d for d in res if d.get("product_video_url")])[:4]:
    u = d["product_video_url"]
    print("url:", u[:160])
    try:
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        Path("/tmp/v.mp4").write_bytes(data)
        import subprocess
        info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,codec_name:format=duration", "-of", "json", "/tmp/v.mp4"], capture_output=True, text=True).stdout
        print("downloaded", len(data) // 1024, "KB", info.replace("\n", " ")[:300])
    except Exception as e:
        print("download failed:", e)
