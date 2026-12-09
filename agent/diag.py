"""Diagnostic: do our purchase links resolve as affiliate links? Also make an affiliate link for the AliExpress home page."""
import json, sys, random, urllib.request, urllib.parse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ali import Ali
ROOT = Path(__file__).resolve().parent.parent
P = json.loads((ROOT / "data/products.json").read_text("utf-8"))
C = json.loads((ROOT / "data/coupons.json").read_text("utf-8"))
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
out = {"links": []}
sample = random.sample(P, 6) + C[:2]
for p in sample:
    url = p.get("url") or p.get("link")
    rec = {"id": p.get("id") or p.get("page"), "start": url[:60]}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as r:
            final = r.geturl()
        q = urllib.parse.parse_qs(urllib.parse.urlparse(final).query)
        rec.update(final=final[:300], aff_keys=sorted(k for k in q if k.startswith(("aff", "sk", "terminal", "tt"))))
    except Exception as e:
        rec["error"] = repr(e)[:200]
    out["links"].append(rec)
try:
    ali = Ali()
    res = ali.call("aliexpress.affiliate.link.generate", promotion_link_type=0, source_values="https://he.aliexpress.com/")
    out["home_link"] = res
except Exception as e:
    out["home_link_error"] = str(e)[:300]
(ROOT / "data/diag.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), "utf-8")
