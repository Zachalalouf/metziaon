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
    end = (parse_time(info.get("code_availabletime_end"))
           or parse_time(info.get("code_availability_end_time_utc"))
           or parse_time(info.get("code_availability_end_time_pst"), pst=True)
           or parse_time(info.get("code_availability_end_time")))
    start = (parse_time(info.get("code_availabletime_start"))
             or parse_time(info.get("code_availability_start_time_utc"))
             or parse_time(info.get("code_availability_start_time_pst"), pst=True))
    raw_value = str(info.get("code_value") or "").strip()
    off, over = value_parts(raw_value)
    mini = str(info.get("code_mini_spend") or "").strip()
    return {
        "code": code,
        "value": off or raw_value,
        "value_ils": amount_ils(off),
        "min_spend": over or (f"ILS {mini}" if re.fullmatch(r"[0-9.]+", mini) else mini),
        "raw_value": raw_value,
        "start": start, "end": end,
        "kind": str(info.get("code_campaigntype") or "").strip(),
        "qty": str(info.get("code_quantity") or ""),
        "url": https(info.get("code_promotionurl")),
    }


def value_parts(text):
    """'On order over ILS 3.0 , get ILS 2.99 off' -> ('ILS 2.99', 'ILS 3.0'); '10% off' -> ('10%', '')."""
    t = re.sub(r"\s+", " ", text or "")
    over = re.search(r"over\s+((?:ILS|US\s?\$|USD|\$|₪)\s?[0-9.,]+)", t, re.I)
    off = re.search(r"get\s+((?:ILS|US\s?\$|USD|\$|₪)\s?[0-9.,]+|[0-9]+(?:\.[0-9]+)?\s?%)\s*off", t, re.I)
    if not off:
        off = re.search(r"((?:ILS|US\s?\$|USD|\$|₪)\s?[0-9.,]+|[0-9]+\s?%)\s*off", t, re.I)
    return (off.group(1).strip() if off else ""), (over.group(1).strip() if over else "")


def amount_ils(v, usd_rate=3.6):
    """Approximate value in ILS, for filtering only."""
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)", v or "")
    if not m or "%" in (v or ""):
        return 0
    n = float(m.group(1))
    return round(n * usd_rate, 2) if re.search(r"\$|USD", v) else n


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
