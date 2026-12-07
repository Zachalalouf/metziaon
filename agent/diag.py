"""Diagnostic: what promo/coupon data does the affiliate API return for this account?"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ali import Ali, FIELDS
ROOT = Path(__file__).resolve().parent.parent
ali = Ali()
out = {}
def run(name, method, **kw):
    try:
        res = ali.call(method, **kw)
        prods = ali._products(res)
        keys = sorted({k for p in prods for k in p})
        promo = [p.get("promo_code_info") for p in prods if p.get("promo_code_info")]
        out[name] = {"n": len(prods), "keys": keys, "with_promo": len(promo), "promo_samples": promo[:3],
                     "other": {k: v for k, v in res.items() if k != "products"} if isinstance(res, dict) else str(res)[:300]}
    except Exception as e:
        out[name] = {"error": str(e)[:400]}
run("query_default_fields", "aliexpress.affiliate.product.query", keywords="kitchen gadgets", page_size=50, target_currency="ILS", target_language="EN", ship_to_country="IL")
run("query_with_fields", "aliexpress.affiliate.product.query", keywords="phone holder", page_size=50, target_currency="ILS", target_language="EN", ship_to_country="IL", fields=FIELDS)
run("hotproduct", "aliexpress.affiliate.hotproduct.query", keywords="led light", page_size=50, target_currency="ILS", target_language="EN", ship_to_country="IL")
run("featuredpromo_get", "aliexpress.affiliate.featuredpromo.get", fields="promo_name,promo_desc,product_num")
for name in ("Hot Product", "Best Seller", "weeklydeals", "New Arrival"):
    run("fp_" + name, "aliexpress.affiliate.featuredpromo.products.get", promotion_name=name, page_size=50, target_currency="ILS", target_language="EN", country="IL")
(ROOT / "data/diag.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), "utf-8")
print(json.dumps(out, indent=1, ensure_ascii=False)[:3000])
