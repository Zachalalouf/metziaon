"""Diagnostic: re-test images that failed, with several header sets."""
import json, urllib.request, urllib.error, time
from pathlib import Path
from images import UA
ROOT = Path(__file__).resolve().parent.parent
d = {p["id"]: p for p in json.loads((ROOT / "data/products.json").read_text("utf-8"))}
rep = json.loads((ROOT / "data/image_report.json").read_text("utf-8"))
ids = list(rep.get("why", {}))[:8]
ok_ids = [i for i in d if i not in rep.get("why", {}) and not d[i].get("hidden")][:2]
out = []
for i in ids + ok_ids:
    url = d[i]["img"]
    for name, hdrs in (("bare", {}), ("ua", {"User-Agent": UA}), ("browser", {"User-Agent": UA, "Accept": "image/avif,image/webp,*/*", "Referer": "https://zachalalouf.github.io/", "Sec-Fetch-Dest": "image"})):
        rec = {"id": i, "bad": i in ids, "url": url, "h": name}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdrs), timeout=20) as r:
                rec.update(status=r.status, ctype=r.headers.get("Content-Type"), size=len(r.read()))
        except urllib.error.HTTPError as e:
            rec.update(status=e.code, body=e.read(200).decode("utf-8", "replace"))
        except Exception as e:
            rec["error"] = repr(e)[:150]
        out.append(rec)
        time.sleep(0.5)
(ROOT / "data/diag.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), "utf-8")
