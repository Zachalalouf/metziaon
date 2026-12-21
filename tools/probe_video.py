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
import subprocess
allv = list(withv)
for kw in ["shoe organizer", "car seat organizer", "baby bath", "cable organizer", "kitchen gadget"]:
    time.sleep(2)
    res = a.search(kw, page_size=50)
    v = [d for d in res if d.get("product_video_url")]
    print("search", kw, ":", len(v), "of", len(res))
    allv += v[:2]
for d in allv[:10]:
    u = d["product_video_url"]
    try:
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        Path("/tmp/v.mp4").write_bytes(data)
        info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", "/tmp/v.mp4"], capture_output=True, text=True).stdout)
        st = info["streams"][0]
        n = len(list(Path("/tmp/fr").glob("*"))) if Path("/tmp/fr").exists() else 0
        Path("/tmp/fr").mkdir(exist_ok=True)
        dur = float(info["format"]["duration"])
        for j, t in enumerate((1, dur * 0.35, dur * 0.7)):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", "/tmp/v.mp4", "-frames:v", "1", "-vf", "scale=320:-1", f"/tmp/fr/{n:02d}_{j}.jpg"])
        print("video", len(data) // 1024, "KB", st["width"], "x", st["height"], round(float(info["format"]["duration"]), 1), "s", d["product_title"][:50])
    except Exception as e:
        print("download failed:", e)
