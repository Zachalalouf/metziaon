"""Image checks: a product is only published with an image that really loads."""
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
_cache = {}


def https(u):
    u = str(u or "").strip()
    if u.startswith("//"):
        u = "https:" + u
    return u if u.startswith("https://") else ""


def probe(url, referer=""):
    """True when the URL answers with a real image (not an error page or a 1x1 pixel)."""
    url = https(url)
    if not url:
        return False
    key = (url, referer)
    if key in _cache:
        return _cache[key]
    ok = False
    try:
        headers = {"User-Agent": UA, "Range": "bytes=0-4095", "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}
        if referer:
            headers["Referer"] = referer
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
            ctype = r.headers.get("Content-Type", "")
            total = r.headers.get("Content-Range", "").rsplit("/", 1)[-1]
            size = int(total) if total.isdigit() else int(r.headers.get("Content-Length") or 0)
            head = r.read(16)
            # the CDN may answer a .jpg address with WebP or AVIF, depending on Accept
            magic = (head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or head[8:12] == b"WEBP"
                     or head[:4] == b"GIF8" or head[4:12] in (b"ftypavif", b"ftypavis"))
            ok = r.status in (200, 206) and (ctype.startswith("image/") or magic) and magic and size > 2000
    except Exception:
        ok = False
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
    """First URL that loads (with the site's referer, like a visitor's browser). Returns (img, thumb) or (None, None)."""
    for u in urls:
        if probe(u, referer) and probe(u):
            t = thumb_of(u)
            return u, (t if t and probe(t, referer) else u)
    return None, None
