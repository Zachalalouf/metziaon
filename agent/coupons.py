"""Coupons: collects promo codes that the AliExpress affiliate API attaches to products."""
import json
import re
import time
from datetime import datetime, timedelta, timezone

DAY = 24 * 3600 * 1000


def https(u):
    u = str(u or "").strip()
    if u.startswith("//"):
        u = "https:" + u
    return u if u.startswith("https://") else ""


def parse_time(v, pst=False):
    """Epoch ms from the API's time formats; None when unknown."""
    if v in (None, ""):
        return None
    s = str(v).strip()
    if s.isdigit():
        n = int(s)
        return n if n > 10**11 else n * 1000
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s[:19] if "T" in fmt or " " in fmt else s[:10], fmt)
            dt = dt.replace(tzinfo=timezone(timedelta(hours=-8)) if pst else timezone.utc)
            return int(dt.timestamp() * 1000)
        except ValueError:
            continue
    return None


def parse_promo(raw):
    """The product's promo code, or None. Tolerates the field-name variants seen in the API."""
    info = (raw or {}).get("promo_code_info") or {}
    if isinstance(info, str):
        try:
            info = json.loads(info)
        except ValueError:
            info = {}
    if isinstance(info, list):
        info = info[0] if info else {}
    if not isinstance(info, dict):
        return None
    code = str(info.get("promo_code") or info.get("code") or "").strip()
    if not code or len(code) > 40 or not re.fullmatch(r"[A-Za-z0-9_\-]+", code):
        return None
    end = (parse_time(info.get("code_availability_end_time_utc"))
           or parse_time(info.get("code_availability_end_time_pst"), pst=True)
           or parse_time(info.get("code_availability_end_time")))
    start = (parse_time(info.get("code_availability_start_time_utc"))
             or parse_time(info.get("code_availability_start_time_pst"), pst=True)
             or parse_time(info.get("code_availability_start_time")))
    return {
        "code": code,
        "value": str(info.get("code_value") or "").strip(),
        "min_spend": str(info.get("code_mini_spend") or "").strip(),
        "start": start, "end": end,
        "kind": str(info.get("code_campaigntype") or "").strip(),
        "url": https(info.get("code_promotionurl")),
    }


def active(c, now_ms=None, margin_hours=6):
    now_ms = now_ms or int(time.time() * 1000)
    if c.get("end") and c["end"] < now_ms + margin_hours * 3600 * 1000:
        return False
    if c.get("start") and c["start"] > now_ms + DAY:
        return False
    # without a known end date, keep a coupon only for 3 days after we last saw it
    if not c.get("end") and c.get("seen", 0) < now_ms - 3 * DAY:
        return False
    return True
