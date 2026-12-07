"""AliExpress Affiliate API client (standard library only)."""
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

GATEWAY = "https://api-sg.aliexpress.com/sync"
FIELDS = ("product_id,product_title,product_main_image_url,product_small_image_urls,"
          "target_sale_price,target_original_price,discount,evaluate_rate,lastest_volume,"
          "first_level_category_name,second_level_category_name,promotion_link,product_detail_url,ship_to_days,promo_code_info")


class AliError(Exception):
    pass


class Ali:
    def __init__(self, app_key=None, app_secret=None, tracking_id=None):
        self.key = app_key or os.environ.get("ALI_APP_KEY", "")
        self.secret = app_secret or os.environ.get("ALI_APP_SECRET", "")
        self.tracking = tracking_id or os.environ.get("ALI_TRACKING_ID", "")
        if not (self.key and self.secret and self.tracking):
            raise AliError("Missing ALI_APP_KEY / ALI_APP_SECRET / ALI_TRACKING_ID")

    def _sign(self, params):
        s = self.secret + "".join(k + str(params[k]) for k in sorted(params)) + self.secret
        return hashlib.md5(s.encode("utf-8")).hexdigest().upper()

    def call(self, method, **extra):
        ts = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
        params = {"method": method, "app_key": self.key, "sign_method": "md5", "timestamp": ts,
                  "format": "json", "v": "2.0", "tracking_id": self.tracking}
        params.update({k: v for k, v in extra.items() if v not in (None, "")})
        params["sign"] = self._sign(params)
        body = urllib.parse.urlencode(params).encode()
        last = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(GATEWAY, data=body, headers={
                    "Content-Type": "application/x-www-form-urlencoded;charset=utf-8"})
                with urllib.request.urlopen(req, timeout=40) as r:
                    data = json.loads(r.read().decode("utf-8"))
                break
            except Exception as e:  # network hiccup
                last = e
                time.sleep(3 * (attempt + 1))
        else:
            raise AliError(f"{method} failed: {last}")
        if "error_response" in data:
            raise AliError(f"{method}: {data['error_response']}")
        root = data.get(method.replace(".", "_") + "_response", {})
        res = root.get("resp_result", {})
        if str(res.get("resp_code")) != "200":
            raise AliError(f"{method}: {res.get('resp_code')} {res.get('resp_msg')}")
        return res.get("result", {}) or {}

    @staticmethod
    def _products(result):
        prods = (result.get("products") or {}).get("product") or []
        return prods if isinstance(prods, list) else [prods]

    # every product the API returned during this run (the coupon step scans them too)
    seen = []

    def search(self, keywords, page_size=50, max_price_ils=None, page=1):
        # no "fields" parameter: with it the API leaves out promo_code_info
        r = self.call("aliexpress.affiliate.product.query", keywords=keywords, page_no=page,
                      page_size=page_size, sort="LAST_VOLUME_DESC", target_currency="ILS",
                      target_language="EN", ship_to_country="IL",
                      max_sale_price=int(max_price_ils * 100) if max_price_ils else None)
        prods = self._products(r)
        Ali.seen += prods
        return prods

    def details(self, ids):
        out = []
        ids = [str(i) for i in ids]
        for i in range(0, len(ids), 20):
            r = self.call("aliexpress.affiliate.productdetail.get", product_ids=",".join(ids[i:i + 20]),
                          target_currency="ILS", target_language="EN", country="IL")
            out += self._products(r)
        return out


def rating(p):
    try:
        return float(str(p.get("evaluate_rate", "0")).strip("%"))
    except ValueError:
        return 0.0


def orders(p):
    try:
        return int(p.get("lastest_volume") or 0)
    except (TypeError, ValueError):
        return 0


def price(p):
    try:
        return round(float(p.get("target_sale_price") or 0))
    except (TypeError, ValueError):
        return 0
