"""Image checks: a product is only published with an image that really loads."""
import time
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
_cache = {}


def https(u):
    u = str(u or "").strip()
    if u.startswith("//"):
        u = "https:" + u
    return u if u.startswith("https://") else ""


WHY = {}  # url -> reason of the last failure, for the report


def _fetch(url, referer):
    headers = {"User-Agent": UA, "Range": "bytes=0-4095", "Accept": "image/avif,image/webp,image/*,*/*;q=0.8", "Sec-Fetch-Dest": "image"}
    if referer:
        headers["Referer"] = referer
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=25) as r:
        ctype = (r.headers.get("Content-Type") or "").lower()
        total = (r.headers.get("Content-Range") or "").rsplit("/", 1)[-1]
        size = int(total) if total.isdigit() else int(r.headers.get("Content-Length") or 0)
        head = r.read(32)
        return r.status, ctype, size, head


def probe(url, referer=""):
    """True when the URL answers with a real image (not an error page or a tiny pixel)."""
    url = https(url)
    if not url:
        return False
    key = (url, referer)
    if key in _cache:
        return _cache[key]
    ok, why = False, ""
    for attempt in range(3):
        try:
            status, ctype, size, head = _fetch(url, referer)
            looks_html = head.lstrip()[:1] == b"<" or "html" in ctype or "json" in ctype
            is_image = ctype.startswith("image/") or head[:3] == b"\xff\xd8\xff" or head[:4] in (b"\x89PNG", b"RIFF", b"GIF8") or head[4:8] == b"ftyp"
            ok = status in (200, 206) and is_image and not looks_html and (size == 0 or size > 1500)
            why = "" if ok else f"status={status} type={ctype} size={size}"
            break
        except urllib.error.HTTPError as e:
            why = f"http {e.code}"
            if e.code in (403, 404, 410):
                break
        except Exception as e:  # timeouts, resets: try again
            why = repr(e)[:120]
        time.sleep(1.5 * (attempt + 1))
    if not ok:
        WHY[url] = why
    _cache[key] = ok
    return ok


def candidates(raw):
    """Main image first, then the gallery images the API returns."""
    out = [https(raw.get("product_main_image_url"))]
    small = raw.get("product_small_image_urls") or {}
    if isinstance(small, dict):
        small = small.get("string") or []
    if isinstance(small, str):
        small = [small]
    out += [https(u) for u in small]
    return [u for u in dict.fromkeys(out) if u]


def thumb_of(url):
    return url + "_480x480.jpg" if url.lower().endswith((".jpg", ".jpeg", ".png")) else ""


def pick_image(urls, referer=""):
    """First URL that loads the way the site requests it (pages send no referrer). Returns (img, thumb) or (None, None)."""
    for u in urls:
        if probe(u, referer):
            t = thumb_of(u)
            return u, (t if t and probe(t, referer) else u)
    return None, None
