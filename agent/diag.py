"""One-off diagnostic: how the image CDN answers from the runner."""
import json, urllib.request, sys
from pathlib import Path
from images import UA
ROOT = Path(__file__).resolve().parent.parent
d = json.loads((ROOT / "data/products.json").read_text("utf-8"))
out = []
for p in d[:4]:
    for url in (p["img"], p["img"] + "_480x480.jpg"):
        for hdrs in ({"User-Agent": UA}, {"User-Agent": UA, "Range": "bytes=0-4095"},
                     {"User-Agent": UA, "Referer": "https://zachalalouf.github.io/"}, {}):
            rec = {"url": url[-60:], "hdrs": list(hdrs)}
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=hdrs), timeout=20) as r:
                    body = r.read(4096)
                    rec.update(status=r.status, ctype=r.headers.get("Content-Type"), clen=r.headers.get("Content-Length"),
                               crange=r.headers.get("Content-Range"), head=body[:12].hex(), got=len(body))
            except Exception as e:
                rec["error"] = repr(e)[:200]
            out.append(rec)
(ROOT / "data/diag.json").write_text(json.dumps(out, indent=1), "utf-8")
print(json.dumps(out, indent=1))
