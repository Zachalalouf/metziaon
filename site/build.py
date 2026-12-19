"""Builds the static site from data/*.json into _site/ (standard library only)."""
import json
import re
import shutil
import time
from datetime import datetime
from html import escape as e
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    NOW = datetime.now(ZoneInfo("Asia/Jerusalem"))
except Exception:
    NOW = datetime.now()

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
# edits made in the admin panel (zeshave.co.il/admin) live in data/overrides.json and win over the agent's data
_of = ROOT / "data/overrides.json"
OV = json.loads(_of.read_text("utf-8")) if _of.exists() else {}
OVP, OVA = OV.get("products") or {}, OV.get("articles") or {}
EDITABLE_P, EDITABLE_A = ("title", "short", "desc", "tip"), ("title", "excerpt", "body")


def _apply(item, ov, fields):
    for k in fields:
        if isinstance(ov.get(k), str) and ov[k].strip():
            item[k] = ov[k].strip()
    return item


# a product without a working image is never published
P = [_apply(p, OVP.get(p["id"], {}), EDITABLE_P) for p in json.loads((ROOT / "data/products.json").read_text("utf-8"))
     if not p.get("hidden") and not OVP.get(p["id"], {}).get("hidden") and str(p.get("img", "")).startswith("https://")]
A = [_apply(a, OVA.get(a["id"], {}), EDITABLE_A) for a in json.loads((ROOT / "data/articles.json").read_text("utf-8"))
     if not OVA.get(a["id"], {}).get("hidden")]
CATS = {c["id"]: c for c in cfg["categories"]}
_cf = ROOT / "data/coupons.json"
_now_ms = time.time() * 1000
C = [c for c in (json.loads(_cf.read_text("utf-8")) if _cf.exists() else [])
     if str(c.get("img", "")).startswith("https://") and str(c.get("link", "")).startswith("https://")
     and (not c.get("end") or c["end"] > _now_ms + 6 * 3600 * 1000)]
C = list({c["code"]: c for c in reversed(C)}.values())
C.sort(key=lambda c: (c.get("end") or 9e15))
CP_BY_PAGE = {c["page"]: c for c in C if c.get("page")}
_gf = ROOT / "data/coupons_general.json"
GEN = [g for g in (json.loads(_gf.read_text("utf-8")).get("campaigns", []) if _gf.exists() else [])
       if g.get("tiers") and (not g.get("end") or g["end"] > _now_ms)]
STORES = {"ali": ("אליאקספרס", "var(--ali)"), "amz": ("אמזון", "var(--amz)"), "ksp": ("KSP", "var(--ksp)")}
SITE, URL = cfg["site_name"], cfg["site_url"].rstrip("/")
P.sort(key=lambda p: (not OVP.get(p["id"], {}).get("pin"), -p.get("created", 0)))
A.sort(key=lambda a: -a.get("created", 0))
PID = {p["id"]: p for p in P}
NEW_MS = max([p.get("created", 0) for p in P] or [0]) - 12 * 3600 * 1000  # the latest daily batch
MONTHS = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]
DAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]
TODAY = f"יום {DAYS[NOW.weekday()]}, {NOW.day} ב{MONTHS[NOW.month - 1]}"

safe_id = lambda s: re.sub(r"[^\w-]", "", str(s))
https = lambda u: u if isinstance(u, str) and u.startswith("https://") else ""

ICON = {
    "search": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    "out": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
    "bulb": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/></svg>',
    "book": '<svg viewBox="0 0 40 40" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" aria-hidden="true"><path d="M20 10c-3-2.5-8-3-13-2v22c5-1 10-.5 13 2 3-2.5 8-3 13-2V8c-5-1-10-.5-13 2zM20 10v22"/></svg>',
}


def cat(cid):
    return CATS.get(cid) or next(iter(CATS.values()))


def nis(n):
    try:
        return round(float(n)) if float(n) > 0 else 0
    except (TypeError, ValueError):
        return 0


def ptag(p, cls=""):
    n = nis(p.get("price"))
    return f'<span class="tag {cls}">₪{n}</span>' if n else ""


def orders_txt(n):
    n = int(n or 0)
    if n >= 1000:
        return f"{n // 1000} אלף+ הזמנות"
    return f"{n} הזמנות" if n else ""


def thumb(p):
    """The agent stores a thumbnail it has verified; otherwise use the full image."""
    return https(p.get("thumb")) or https(p.get("img"))


def pimg(p, size="thumb", eager=False):
    u = https(p.get("img"))
    if not u:
        c = cat(p.get("cat"))
        return f'<span class="ini" style="color:{c["color"]};background:{c["color"]}18">{e(c["name"][0])}</span>'
    src = thumb(p) if size == "thumb" else u
    load = 'fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<img src="{e(src)}" data-full="{e(u)}" alt="{e(p.get("title",""))}" {load} decoding="async" '
            f'referrerpolicy="no-referrer" onerror="imgFail(this)">')


def meta(p):
    bits = []
    if p.get("rating"):
        bits.append(f'<span class="star">★ {p["rating"]:.0f}%</span>')
    if p.get("orders"):
        bits.append(f"<span>{orders_txt(p['orders'])}</span>")
    return f'<div class="meta">{"".join(bits)}</div>' if bits else ""


def card(p, r):
    st = STORES.get(p.get("store"), STORES["ali"])
    new = '<span class="new">חדש</span>' if p.get("created", 0) >= NEW_MS else ""
    cpn = CP_BY_PAGE.get(p["id"])
    if cpn:
        new += f'<span class="cpb">קופון {e(money(cpn.get("value")) or "")}</span>'
    return (f'<a class="pc" href="{r}p/{safe_id(p["id"])}.html" data-price="{nis(p.get("price"))}" data-orders="{int(p.get("orders") or 0)}" data-new="{int(p.get("created") or 0)}">'
            f'<div class="ph">{pimg(p)}{new}{f'<i class="st" style="background:{st[1]}" title="{st[0]}"></i>' if p.get("store") not in (None, "ali") else ""}{ptag(p)}</div>'
            f'<h3>{e(p.get("title",""))}</h3>{meta(p)}</a>')


def grid(lst, r, cls="grid"):
    if not lst:
        return '<div class="empty"><b>עוד אין כאן מוצרים</b>הסוכן שלנו מוסיף מציאות חדשות כל בוקר.</div>'
    return f'<div class="{cls}">{"".join(card(p, r) for p in lst)}</div>'


def collage(ids, r):
    imgs = [PID[i] for i in ids if i in PID and https(PID[i].get("img"))][:3]
    return '<div class="col">' + "".join(f"<span>{pimg(p)}</span>" for p in imgs) + "</div>"


def acard(a, r):
    kind = "מדריך קנייה" if a.get("kind") == "guide" else cat(a.get("cat"))["name"]
    return (f'<a class="ac" href="{r}a/{safe_id(a["id"])}.html">{collage(a.get("products") or [], r)}'
            f'<span class="kind">{e(kind)}</span><h3>{e(a.get("title",""))}</h3><p>{e(a.get("excerpt",""))}</p></a>')


def money(v):
    """'US $3.00' -> '$3', '₪10.00' -> '₪10'; other text unchanged."""
    t = str(v or "").strip()
    m = re.search(r"(US\s*\$|\$|₪|ILS|USD)\s*([0-9]+(?:\.[0-9]+)?)", t)
    if not m:
        return t
    sym = "₪" if m.group(1) in ("₪", "ILS") else "$"
    n = float(m.group(2))
    n = round(n) if n >= 10 else round(n, 1)
    return f"{sym}{n:g}"


def until(ms):
    if not ms:
        return "בדקו את התוקף בקופה"
    d = datetime.fromtimestamp(ms / 1000)
    left = (ms - _now_ms) / 3600000
    if left < 48:
        return f"נגמר בעוד {max(1, int(left))} שעות"
    return f"בתוקף עד {d.day}.{d.month}"


def coupon_box(p):
    c = next((x for x in C if x.get("page") == p["id"]), None)
    if not c:
        return ""
    return (f'<div class="cp-inline"><div><b>קופון: {e(money(c.get("value")) or "הנחה")} הנחה</b>'
            f'<span>{until(c.get("end"))}. מדביקים את הקוד בעמוד התשלום.</span></div>'
            f'<div class="cp-code"><code>{e(c["code"])}</code><button type="button" data-copy="{e(c["code"])}">העתקה</button></div></div>')


def coupon_card(c, r):
    href = f"{r}p/{safe_id(c['page'])}.html" if c.get("page") else c["link"]
    ext = "" if c.get("page") else ' target="_blank" rel="sponsored nofollow noopener"'
    soon = c.get("end") and c["end"] - _now_ms < 48 * 3600000
    val = money(c.get("value")) or "הנחה"
    mins = f'בקנייה מעל {e(money(c["min_spend"]))}' if c.get("min_spend") and money(c["min_spend"]) not in ("$0", "₪0") else "בלי מינימום"
    return (f'<article class="cp" data-end="{int(c.get("end") or 0)}" data-cat="{e(c.get("cat",""))}"><a class="cp-ph" href="{e(href)}"{ext}>'
            f'<img src="{e(c["img"])}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="imgFail(this)"></a>'
            f'<div class="cp-b"><div class="cp-val"><b>{e(val)}</b><span>הנחה</span></div>'
            f'<a class="cp-t" href="{e(href)}"{ext}>{e(c.get("title",""))}</a>'
            f'<p class="cp-m">{mins}<br><span class="{"hot" if soon else ""}">{until(c.get("end"))}</span></p>'
            f'<div class="cp-code"><code>{e(c["code"])}</code><button type="button" data-copy="{e(c["code"])}">העתקה</button></div></div></article>')


def general_block(compact=False):
    """Site-wide codes, grouped by campaign: pick the tier that fits the cart total."""
    if compact:
        g = GEN[0]
        items = "".join(
            f'<div class="gm"><b>{e(t.get("currency","$"))}{t["off"]:g} הנחה</b><span>בקנייה מעל {e(t.get("currency","$"))}{t["min"]:g}</span>'
            f'<div class="cp-code"><code>{e(t["code"])}</code><button type="button" data-copy="{e(t["code"])}">העתקה</button></div></div>' for t in g["tiers"][:4])
        return (f'<div class="gen" data-end="{int(g.get("end") or 0)}"><div class="gen-h"><div><h3>{e(g["title"])}: קודים לכל האתר</h3>'
                f'<p>בוחרים את המדרגה לפי סכום העגלה.</p></div><span class="gen-until">{until(g.get("end"))}</span></div><div class="gen-mini">{items}</div></div>')
    out = ""
    for g in GEN:
        rows = "".join(
            f'<tr data-end="{int(g.get("end") or 0)}"><td><b>{e(t.get("currency","$"))}{t["off"]:g}</b> הנחה</td>'
            f'<td>בקנייה מעל {e(t.get("currency","$"))}{t["min"]:g}</td>'
            f'<td><div class="cp-code"><code>{e(t["code"])}</code><button type="button" data-copy="{e(t["code"])}">העתקה</button></div>'
            + (f'<small>קוד חלופי: <button type="button" class="alt" data-copy="{e(t["alt"])}">{e(t["alt"])}</button></small>' if t.get("alt") else "")
            + "</td></tr>" for t in (g["tiers"][:4] if compact else g["tiers"]))
        out += (f'<div class="gen" data-end="{int(g.get("end") or 0)}"><div class="gen-h"><div><h3>{e(g["title"])}</h3><p>{e(g.get("note",""))}</p></div>'
                f'<span class="gen-until">{until(g.get("end"))}</span></div>'
                f'<table class="gen-t stack"><thead><tr><th>הנחה</th><th>מינימום קנייה</th><th>קוד</th></tr></thead><tbody>{rows}</tbody></table>'
                + (f'<p class="gen-src">הקודים נאספו ממקורות ציבוריים ({e(g.get("source",""))}) ונבדקו לאחרונה ב־{e(g.get("checked",""))}. לא כל קוד עובד על כל מוצר.</p>' if not compact else "")
                + "</div>")
    return out


TG = (cfg.get("telegram") or {}).get("url", "")
TG_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M21.5 4.3 2.9 11.5c-1.3.5-1.3 1.2-.2 1.5l4.8 1.5 1.8 5.6c.2.6.4.8.9.8.4 0 .6-.2.9-.4l2.3-2.2 4.7 3.5c.9.5 1.5.2 1.7-.8l3.1-14.6c.3-1.3-.5-1.9-1.4-1.5zM9.6 14.4l8.6-7.7c.4-.3-.1-.5-.6-.2L7.9 13.4l.6 4.4z"/></svg>'


def tg_band():
    if not TG:
        return ""
    return (f'<section class="tg-band"><div class="wrap tg-in"><div class="tg-ic">{TG_ICON}</div><div><h2>המציאות של היום, ישר לטלפון</h2>'
            f'<p>פעמיים ביום אנחנו שולחים לערוץ הטלגרם את 5 המוצרים הכי שווים, קופונים חדשים, והתראות כשמוצר פופולרי יורד במחיר.</p></div>'
            f'<a class="btn tg-btn" href="{e(TG)}" target="_blank" rel="noopener">{TG_ICON}הצטרפות לערוץ</a></div></section>')


MAIL_ICON = '<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m4 7 8 6 8-6"/></svg>'


def sub_band(r, cid=None):
    """Email updates about new products; on a department page it signs up for that department."""
    if not cfg.get("email_updates"):
        return ""
    name = CATS[cid]["name"] if cid else ""
    title = f"מוצרים חדשים ב{name}, ישר למייל" if cid else "המוצרים החדשים, ישר למייל"
    text = (f"פעם בשבוע נשלח לכם את המוצרים החדשים ב{name} שהסוכן שלנו בחר. בלי ספאם, ואפשר להסיר בלחיצה."
            if cid else "בוחרים את התחומים שמעניינים אתכם, ופעם בשבוע מקבלים את המוצרים החדשים בהם. בלי ספאם, ואפשר להסיר בלחיצה.")
    return (f'<section class="mail-band"><div class="wrap mail-in"><div class="mail-ic">{MAIL_ICON}</div><div><h2>{e(title)}</h2><p>{e(text)}</p></div>'
            f'<form class="sub-form sub-mini" data-cats="{e(cid or "")}" novalidate>'
            f'<label class="vh" for="se-{e(cid or "all")}">כתובת מייל</label><input id="se-{e(cid or "all")}" type="email" name="email" required autocomplete="email" placeholder="כתובת המייל שלכם" dir="ltr">'
            f'<input type="text" name="website" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">'
            f'<button type="submit" class="btn">להרשמה</button>'
            f'<label class="consent"><input type="checkbox" name="consent" required> אני מסכים/ה לקבל במייל עדכונים ופרסומות על מוצרים מהאתר. <a href="{r}subscribe.html">בחירת תחומים ותדירות</a></label>'
            f'<p class="sub-msg" role="status"></p></form></div></section>')


def tg_line():
    return (f'<a class="tg-line" href="{e(TG)}" target="_blank" rel="noopener">{TG_ICON}רוצים לדעת כשהמחיר יורד? הצטרפו לערוץ הטלגרם</a>') if TG else ""


LEGAL_NAV = [("disclosure", "גילוי נאות ושותפות"), ("terms", "תנאי שימוש"), ("privacy", "מדיניות פרטיות"), ("accessibility", "הצהרת נגישות")]


def legal_pages():
    """Renders site/legal/*.md: a 'title:' and 'lead:' header, '---', then the usual body markup."""
    for key, _ in LEGAL_NAV:
        f = ROOT / "site" / "legal" / f"{key}.md"
        if not f.exists():
            continue
        head, _, text = f.read_text("utf-8").partition("\n---\n")
        meta = dict(line.split(": ", 1) for line in head.splitlines() if ": " in line)
        toc = []
        content = body_html(text, "", toc)
        nav = "".join(f'<a href="{k}.html"{" aria-current=page" if k == key else ""}>{e(v)}</a>' for k, v in LEGAL_NAV)
        body = (f'<header class="ah"><div class="wrap ah-in lg-h"><div><span class="kind" style="color:var(--ultra);font-weight:600">מידע משפטי</span>'
                f'<h1>{e(meta.get("title", ""))}</h1><p class="lead">{e(meta.get("lead", ""))}</p>'
                f'<p class="gmeta">עודכן לאחרונה: {LEGAL_DATE}</p></div><nav class="lg-nav" aria-label="מסמכים משפטיים">{nav}</nav></div></header>'
                f'<article class="wrap"><div class="prose legal-doc">{content}</div></article>')
        page(f"{key}.html", f"{meta.get('title', '')} | {SITE}", meta.get("lead", ""), body, "")


LEGAL_DATE = "7.12.2026"

COUPON_HOW = """<ol class="cp-how">
<li><b>מעתיקים את הקוד</b><span>לוחצים "העתקה" ליד הקופון.</span></li>
<li><b>נכנסים למוצר</b><span>הקופון שייך למוצר הזה או לחנות שמוכרת אותו.</span></li>
<li><b>מדביקים בקופה</b><span>בעמוד התשלום, בשדה "קוד קופון" או "Promo code", ולוחצים "החלה".</span></li></ol>"""


def guides_sorted():
    return sorted([a for a in A if a.get("kind") == "guide"], key=lambda a: a.get("order", 99))


def guide_cards(r):
    g = guides_sorted()
    return '<div class="guides">' + "".join(
        f'<a class="gd" href="{r}a/{safe_id(a["id"])}.html">{ICON["book"]}<div><h3>{e(a["title"])}</h3><p>{e(a.get("excerpt",""))}</p></div></a>'
        for a in g) + "</div>"


CLEAN_HREF = re.compile(r'((?:href|action)=")(?![a-z]+:|#|//)([^"#?]*?)(index)?\.html((?:[?#][^"]*)?")')


def clean_urls(html):
    """Cloudflare serves /x.html at /x (and redirects the .html form), so links point at the final address."""
    return CLEAN_HREF.sub(lambda m: m.group(1) + ((m.group(2) or "./") if m.group(3) else m.group(2)) + m.group(4), html)


def clean_path(path):
    return re.sub(r"(^|/)index\.html$", r"\1", path).removesuffix(".html")


def ld_json(items):
    return "".join('<script type="application/ld+json">' + json.dumps(x, ensure_ascii=False).replace("</", "<\\/") + "</script>" for x in items if x)


def breadcrumb_ld(*parts):
    """parts: (name, path) pairs after the home page."""
    items = [("ראשי", "")] + list(parts)
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": f"{URL}/{clean_path(u)}"} for i, (n, u) in enumerate(items)]}


def page(path, title, desc, body, r, image="", on="", mbar="", ld=(), og_type="website", noindex=False):
    canon = f"{URL}/{clean_path(path)}"
    desc = " ".join(str(desc).split())
    if len(desc) > 158:  # cut on a word boundary, not mid-word
        desc = desc[:157].rsplit(" ", 1)[0].rstrip(",.:;–-") + "…"
    rail = "".join(f'<a href="{r}c/{c}.html"{" class=on" if on == c else ""}>{e(v["name"])}</a>' for c, v in CATS.items())
    fcats = "".join(f'<a href="{r}c/{c}.html">{e(v["name"])}</a>' for c, v in CATS.items())
    flegal = "".join(f'<a href="{r}{k}.html">{e(v)}</a>' for k, v in LEGAL_NAV)
    fguides = "".join(f'<a href="{r}a/{safe_id(a["id"])}.html">{e(a["title"])}</a>' for a in guides_sorted())
    html = f'''<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{e(title)}</title><meta name="description" content="{e(desc[:160])}"><link rel="canonical" href="{e(canon)}"><meta name="theme-color" content="#174a3c"><meta name="referrer" content="no-referrer">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc[:160])}"><meta property="og:type" content="{og_type}">{'<meta name="robots" content="noindex, follow">' if noindex else ''}<meta property="og:url" content="{e(canon)}"><meta property="og:locale" content="he_IL"><meta property="og:site_name" content="{e(SITE)} – {e(cfg['tagline'])}">
<meta property="og:image" content="{e(image or URL + '/og.png')}">{'' if image else '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="' + e(SITE) + ' – ' + e(cfg['tagline']) + '">'}
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{e(image or URL + '/og.png')}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 40 40'%3E%3Crect width='40' height='40' rx='11' fill='%23174a3c'/%3E%3Ctext x='20' y='28' text-anchor='middle' font-size='22' font-family='Arial' font-weight='700' fill='%23ffffff'%3E{e(SITE[0])}%3C/text%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Hebrew:wght@400;500;600;700&family=Secular+One&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{r}style.css?v={int(time.time())}"><script>function imgFail(i){{if(i.dataset.full&&i.src!==i.dataset.full){{i.src=i.dataset.full;return}}var c=i.closest('.pc,.inl,.shelf a,.pics span,.col span');if(c)c.remove();else i.style.visibility='hidden'}}</script></head><body{' class="has-mbar"' if mbar else ''}>
<a class="skip" href="#main">דילוג לתוכן</a>
<header class="hd"><div class="wrap"><div class="hd-row"><a class="logo" href="{r}index.html" aria-label="{e(SITE)} – דף הבית"><b>{e(SITE)}</b><small>SHAVE</small></a>
<form class="search" action="{r}search.html" role="search">{ICON["search"]}<input name="q" type="search" placeholder="מה מחפשים? מארגן, פנס, מעמד לטלפון…" aria-label="חיפוש מוצרים"><button>חיפוש</button></form>
<nav class="hd-links"><a class="hd-link" href="{r}coupons.html">קופונים</a><a class="hd-link" href="{r}guides.html">איך קונים?</a></nav></div>
<nav class="rail" aria-label="קטגוריות">{rail}</nav></div></header>
<main id="main" tabindex="-1">{body}</main>
<footer class="ft"><div class="wrap"><div class="ft-in"><div><a class="logo" href="{r}index.html"><b>{e(SITE)}</b><small>SHAVE</small></a>
<p>מוצרים ששווה להכיר מאליאקספרס, עם הסבר בעברית ומדריכים למי שקונה מחו"ל בפעם הראשונה. מתעדכן פעמיים ביום.</p></div>
<div><h3>קטגוריות</h3>{fcats}</div><div><h3>עזרה בקנייה</h3>{fguides}<a href="{r}guides.html">כל הכתבות</a><a href="{r}coupons.html">קופונים</a>{f'<a href="{r}subscribe.html">עדכונים במייל</a>' if cfg.get("email_updates") else ""}</div>
<div><h3>מידע משפטי</h3>{flegal}</div></div>
<div class="legal">גילוי נאות: האתר משתמש בקישורי שותפים. כשקונים דרך קישור שלנו, אנחנו עשויים לקבל עמלה קטנה, בלי עלות נוספת לכם (<a href="{r}disclosure.html">פרטים</a>). המחירים משוערים ומשתנים בחנות. התוכן נכתב בעזרת בינה מלאכותית על בסיס נתוני החנות. האתר עצמאי ואינו קשור רשמית לאליאקספרס. © {NOW.year} צח אללוף. האתר והסוכן נבנו על ידי <a href="https://www.zach-tech.co.il/">ZACH TECH</a>.</div></div></footer>
{mbar}{ld_json(ld)}<script src="{r}app.js" defer></script><script src="{r}assistant.js" defer></script></body></html>'''
    f = OUT / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(clean_urls(html), "utf-8")


def fmt(text, r):
    """Inline formatting: **bold** and [links](https://... or guide:id)."""
    h = e(text)
    h = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", h)

    def link(m):
        label, target = m.group(1), m.group(2)
        if target.startswith("guide:"):
            return f'<a href="{r}a/{safe_id(target[6:])}.html">{label}</a>'
        if target.startswith("page:"):
            return f'<a href="{r}{safe_id(target[5:])}.html">{label}</a>'
        if target.startswith("mailto:"):
            return f'<a href="{target}">{label}</a>'
        if target.startswith("https://"):
            return f'<a href="{target}" target="_blank" rel="noopener">{label}</a>'
        return label
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, h)


def figure(kind, name, cap, r):
    clean = re.sub(r"[^\w.-]", "", name)
    src = f"{r}figs/{safe_id(name)}.svg" if kind == "fig" else f"{r}guide-img/{clean}"
    return (f'<figure class="shot{" real" if kind == "img" else ""}"><img src="{e(src)}" alt="{e(cap)}" loading="lazy">'
            f'<figcaption>{fmt(cap, r)}</figcaption></figure>')


def body_html(text, r, toc=None):
    out, step, sec = [], 0, 0
    for bl in re.split(r"\n{2,}", str(text or "")):
        bl = bl.strip()
        if not bl:
            continue
        m = re.fullmatch(r"\[\[([\w-]+)\]\]", bl)
        f = re.fullmatch(r"\[\[(fig|img):([^|\]]+)\|?([^\]]*)\]\]", bl)
        if m:
            p = PID.get(m.group(1))
            if p:
                out.append(f'<a class="inl" href="{r}p/{safe_id(p["id"])}.html"><div class="ph">{pimg(p)}</div><div><b>{e(p["title"])}</b>'
                           f'<span class="mute small">{e(p.get("short",""))}</span><div class="ln">{ptag(p)}{meta(p)}<span class="go">לפרטים</span></div></div></a>')
        elif f:
            out.append(figure(f.group(1), f.group(2).strip(), f.group(3).strip(), r))
        elif bl.startswith("## "):
            sec += 1
            title, _, rest = bl[3:].partition("\n")
            title = title.strip()
            if toc is not None:
                toc.append((f"s{sec}", title))
            out.append(f'<h2 id="s{sec}">{fmt(title, r)}</h2>')
            if rest.strip():
                out.append(body_html(rest.strip(), r))
        elif bl.startswith("### "):
            step += 1
            head, _, rest = bl[4:].partition("\n")
            out.append(f'<h3 class="st"><span class="sn">{step}</span>{fmt(head.strip(), r)}</h3>')
            if rest.strip():
                out.append(body_html(rest.strip(), r))
        elif bl.startswith("> "):
            out.append(f'<div class="callout tip"><b>טיפ</b><p>{fmt(bl[2:], r)}</p></div>')
        elif bl.startswith("! "):
            out.append(f'<div class="callout warn"><b>חשוב</b><p>{fmt(bl[2:], r)}</p></div>')
        elif re.match(r"^- ", bl, re.M):
            lines = bl.splitlines()
            intro = [l for l in lines if not l.startswith("- ")]
            items = [l[2:] for l in lines if l.startswith("- ")]
            out.append("".join(f"<p>{fmt(l, r)}</p>" for l in intro) + "<ul>" + "".join(f"<li>{fmt(l, r)}</li>" for l in items) + "</ul>")
        else:
            out.append(f"<p>{fmt(bl, r)}</p>")
    return "".join(out)


def crumb(r, *parts):
    items = [f'<a href="{r}index.html">ראשי</a>'] + list(parts)
    return '<nav class="crumb wrap" aria-label="מיקום">' + '<span aria-hidden="true">/</span>'.join(items) + "</nav>"


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copy(ROOT / "site/style.css", OUT / "style.css")
    shutil.copy(ROOT / "site/app.js", OUT / "app.js")
    shutil.copy(ROOT / "site/assistant.js", OUT / "assistant.js")
    shutil.copy(ROOT / "site/_headers", OUT / "_headers")  # security headers on Cloudflare Pages
    shutil.copytree(ROOT / "site/admin", OUT / "admin", dirs_exist_ok=True)  # the admin panel (static; data via /api/admin)
    if (ROOT / "site/og.png").exists():
        shutil.copy(ROOT / "site/og.png", OUT / "og.png")
    for folder in ("figs", "guide-img"):
        if (ROOT / "site" / folder).exists():
            shutil.copytree(ROOT / "site" / folder, OUT / folder)

    # ---------- home ----------
    r = ""
    with_img = [p for p in P if https(p.get("img"))]
    fresh = [p for p in P if p.get("created", 0) >= NEW_MS]
    shelf = "".join(f'<a href="p/{safe_id(p["id"])}.html">{pimg(p, eager=i == 0)}{ptag(p)}<span class="nm">{e(p["title"])}</span></a>'
                    for i, p in enumerate(with_img[:6]))
    hero = f'''<section class="hero"><div class="wrap hero-in"><div>
<span class="today"><i></i>{TODAY}: {len(fresh) or len(P[:6])} מוצרים חדשים על המדף</span>
<h1>מוצרים ששווה להכיר, מאליאקספרס ובעברית</h1>
<p class="lead lede">פעמיים ביום אנחנו סורקים אלפי מוצרים ומשאירים רק את אלה עם דירוג גבוה ואלפי קונים מרוצים. אתם בוחרים, וקונים ישירות בחנות.</p>
<div class="hero-cta"><a class="btn light" href="#new">למוצרים של היום</a><a class="btn line" href="guides.html">קונים בפעם הראשונה?</a></div></div>
<div class="shelf">{shelf}</div></div></section>
<section class="how"><div class="wrap"><ol>
<li><div><b>בוחרים כאן</b><span>כל מוצר עם הסבר, יתרונות ומה לשים לב</span></div></li>
<li><div><b>קונים באליאקספרס</b><span>הכפתור מוביל ישר לדף המוצר בחנות</span></div></li>
<li><div><b>מקבלים הביתה</b><span>עם מספר מעקב, ומדריך אם משהו משתבש</span></div></li></ol></div></section>'''

    cat_tiles = ""
    for cid, c in CATS.items():
        lst = [p for p in with_img if p.get("cat") == cid][:3]
        pics = "".join(f"<span>{pimg(p)}</span>" for p in lst) or f'<span style="background:{c["color"]}22"></span>'
        n = sum(1 for p in P if p.get("cat") == cid)
        cat_tiles += f'<a class="cat" href="c/{cid}.html"><div class="pics">{pics}</div><h3>{e(c["name"])}</h3><small>{n} מוצרים</small></a>'

    rows = ""
    order = sorted(CATS, key=lambda c: -max([p.get("created", 0) for p in P if p.get("cat") == c] or [0]))
    for i, cid in enumerate(order):
        lst = [p for p in P if p.get("cat") == cid][:10]
        if len(lst) < 3:
            continue
        band = " band-shelf" if i % 2 == 0 else ""
        rows += (f'<section class="sec{band}"><div class="wrap"><div class="sec-h"><h2>{e(CATS[cid]["name"])}</h2>'
                 f'<a class="more" href="c/{cid}.html">לכל ה{e(CATS[cid]["name"])} ({sum(1 for p in P if p.get("cat")==cid)})</a></div>{grid(lst, r, "row")}</div></section>')

    arts = [a for a in A if a.get("kind") != "guide"][:3]
    home = (hero
            + f'<section class="sec" id="new"><div class="wrap"><div class="sec-h"><div><h2>חדש על המדף</h2><p>המוצרים שהסוכן שלנו בחר בימים האחרונים.</p></div></div>{grid(P[:8], r)}</div></section>'
            + (f'<section class="sec cp-band"><div class="wrap"><div class="sec-h"><div><h2>קופונים פעילים</h2><p>קודי הנחה שהסוכן מצא הבוקר על מוצרים עם דירוג גבוה. מעתיקים, ומדביקים בקופה.</p></div><a class="more" href="coupons.html">לכל הקופונים</a></div>{general_block(compact=True) if GEN else ""}<div class="cps">{"".join(coupon_card(c, r) for c in C[:3])}</div></div></section>' if C or GEN else "")
            + tg_band() + sub_band(r)
            + f'<section class="sec band-shelf"><div class="wrap"><div class="sec-h"><h2>מחלקות</h2></div><div class="cats">{cat_tiles}</div></div></section>'
            + (f'<section class="sec"><div class="wrap"><div class="sec-h"><div><h2>כתבות והמלצות</h2><p>רעיונות, רשימות ומדריכי בחירה סביב נושא אחד.</p></div><a class="more" href="guides.html">לכל הכתבות</a></div><div class="arts">{"".join(acard(a, r) for a in arts)}</div></div></section>' if arts else "")
            + f'<section class="sec band-ultra"><div class="wrap"><div class="sec-h"><div><h2>קונים מחו"ל בפעם הראשונה?</h2><p>שלושה מדריכים קצרים שעונים על כל מה שמלחיץ: הזמנה, משלוח, מכס והחזרים.</p></div></div>{guide_cards(r)}</div></section>'
            + rows)
    page("index.html", f"{SITE} – {cfg['tagline']}", cfg["tagline"], home, r, ld=[
        {"@context": "https://schema.org", "@type": "WebSite", "name": SITE, "alternateName": "SHAVE", "url": URL + "/", "inLanguage": "he",
         "potentialAction": {"@type": "SearchAction", "target": URL + "/search?q={search_term_string}", "query-input": "required name=search_term_string"}},
        {"@context": "https://schema.org", "@type": "Organization", "name": SITE, "url": URL + "/", "logo": URL + "/og.png",
         "sameAs": [cfg.get("telegram", {}).get("url")] if cfg.get("telegram", {}).get("url") else []}])

    # ---------- categories ----------
    r = "../"
    for cid, c in CATS.items():
        lst = [p for p in P if p.get("cat") == cid]
        intro = c.get("intro") or f"מוצרים שווים בקטגוריית {c['name']}, עם הסבר בעברית וקישור ישיר לחנות."
        cat_arts = sorted([a for a in A if a.get("cat") == cid and a.get("kind") != "guide"], key=lambda a: -a.get("created", 0))[:6]
        arts_html = (f'<section class="sec band-shelf"><div class="wrap"><div class="sec-h"><h2>כתבות על {e(c["name"])}</h2></div>'
                     f'<div class="arts">{"".join(acard(a, r) for a in cat_arts)}</div></div></section>') if cat_arts else ""
        body = (crumb(r, e(c["name"])) + f'<section class="wrap" style="padding-bottom:64px"><div class="lh"><div><h1>{e(c["name"])}</h1><p class="mute" style="margin:8px 0 0;max-width:68ch">{e(intro)}</p><p class="mute" style="margin:6px 0 0">{len(lst)} מוצרים</p></div>'
                f'<div class="sort" role="group" aria-label="מיון"><button aria-pressed="true" data-sort="new">הכי חדש</button><button aria-pressed="false" data-sort="orders">הכי נמכר</button><button aria-pressed="false" data-sort="price">מחיר: מהזול</button></div></div>'
                f'{grid(lst, r)}</section>' + arts_html + sub_band(r, cid))
        page(f"c/{cid}.html", f"{c['name']} – מציאות מאליאקספרס | {SITE}", intro, body, r, on=cid,
             ld=[breadcrumb_ld((c["name"], f"c/{cid}"))])

    # ---------- products ----------
    for p in P:
        c, st = cat(p.get("cat")), STORES.get(p.get("store"), STORES["ali"])
        guide = next((a for a in guides_sorted() if a["id"] == "guide-order" and p.get("store") == "ali"), None)
        arts = [a for a in A if p["id"] in (a.get("products") or [])]
        sim = [x for x in P if x.get("cat") == p.get("cat") and x["id"] != p["id"]][:10]
        url = https(p.get("url"))
        specs = "".join(f'<tr><td>{e(s.split(":",1)[0].strip())}</td><td>{e(s.split(":",1)[1].strip())}</td></tr>' if ":" in s else f'<tr><td colspan="2">{e(s)}</td></tr>' for s in p.get("specs") or [])
        desc = "".join(f"<p>{e(x)}</p>" for x in re.split(r"\n{2,}", p.get("desc") or "") if x.strip())
        pros = "".join(f"<li>{e(x)}</li>" for x in p.get("pros") or [])
        cons = "".join(f"<li>{e(x)}</li>" for x in p.get("cons") or [])
        stats = "".join(x for x in [
            f'<div><b>★ {p["rating"]:.0f}%</b><small>דירוג קונים</small></div>' if p.get("rating") else "",
            f'<div><b>{int(p["orders"]):,}</b><small>הזמנות</small></div>' if p.get("orders") else "",
            f'<div><b>{e(p["ship"])}</b><small>משלוח לישראל</small></div>' if p.get("ship") else ""])
        cta = f'<a class="btn" data-pid="{e(p["id"])}" href="{e(url)}" target="_blank" rel="sponsored nofollow noopener">לצפייה ורכישה ב{st[0]} {ICON["out"]}</a>' if url else ""
        body = f'''{crumb(r, f'<a href="../c/{e(c["id"])}.html">{e(c["name"])}</a>', e(p["title"]))}
<section class="wrap pp"><div class="pp-photo">{pimg(p, "full", eager=True)}</div><div>
<span class="store"><i style="background:{st[1]}"></i>נמכר ב{st[0]}</span>
<h1>{e(p["title"])}</h1><p class="lead">{e(p.get("short",""))}</p>
<div class="buy"><div class="buy-top">{ptag(p, "big")}<div class="stats">{stats}</div></div>{cta}
{coupon_box(p)}{tg_line()}<p class="fine">קישור שותפים: אם תקנו דרכו, אנחנו עשויים לקבל עמלה, בלי עלות נוספת לכם. המחיר משוער ונבדק לאחרונה ב{datetime.fromtimestamp(p.get("checked", p.get("created", 0)) / 1000).strftime("%d.%m")}. הקנייה, התשלום והמשלוח מתבצעים באתר {st[0]}.</p></div>
{f'<div class="blk"><h2>למה זה שווה</h2>{desc}</div>' if desc else ''}
{f'<div class="blk pc2"><div><h3>יתרונות</h3><ul>{pros}</ul></div><div class="cons"><h3>כדאי לשים לב</h3><ul>{cons}</ul></div></div>' if pros or cons else ''}
{f'<div class="blk"><h2>מפרט</h2><table class="specs">{specs}</table></div>' if specs else ''}
{f'<div class="blk"><div class="tip">{ICON["bulb"]}<p><b>טיפ לפני שקונים:</b> {e(p["tip"])}</p></div></div>' if p.get("tip") else ''}
{f'<div class="blk"><div class="first"><div><b>פעם ראשונה ב{st[0]}?</b><span>מדריך קצר, צעד אחר צעד, מההרשמה ועד החבילה.</span></div><a class="btn line" href="../a/{safe_id(guide["id"])}.html">למדריך</a></div></div>' if guide else ''}
</div></section>
{f'<section class="sec band-shelf"><div class="wrap"><div class="sec-h"><h2>כתבות שמזכירות את המוצר</h2></div><div class="arts">{"".join(acard(a, r) for a in arts[:3])}</div></div></section>' if arts else ''}
{f'<section class="sec"><div class="wrap"><div class="sec-h"><h2>עוד מ{e(c["name"])}</h2><a class="more" href="../c/{e(c["id"])}.html">לכל המחלקה</a></div>{grid(sim, r, "row")}</div></section>' if sim else ''}'''
        mbar = f'<div class="mbar">{ptag(p)}<a class="btn" data-pid="{e(p["id"])}" href="{e(url)}" target="_blank" rel="sponsored nofollow noopener">לרכישה ב{st[0]}</a></div>' if url else ""
        prod_ld = {"@context": "https://schema.org", "@type": "Product", "name": p["title"], "image": [https(p.get("img"))],
                   "description": (p.get("short") or p["title"])[:300], "sku": p.get("ali_id") or p["id"], "category": c["name"]}
        if p.get("price"):
            prod_ld["offers"] = {"@type": "Offer", "price": str(p["price"]), "priceCurrency": "ILS", "availability": "https://schema.org/InStock",
                                 "url": f"{URL}/p/{safe_id(p['id'])}", "seller": {"@type": "Organization", "name": st[0]}}
        page(f"p/{safe_id(p['id'])}.html", f"{p['title']} | {SITE}", p.get("short") or p["title"], body, r, image=https(p.get("img")), on=p.get("cat"), mbar=mbar,
             og_type="product", ld=[prod_ld, breadcrumb_ld((c["name"], f"c/{c['id']}"), (p["title"], f"p/{safe_id(p['id'])}"))])

    # ---------- articles and guides ----------
    gs = guides_sorted()
    # related articles: same department, shared products and shared title words; only when there is a real link
    STOPW = set("של עם על את או גם כל איך מה למה מוצרים מוצר שכל שכדאי שחייבים בבית לבית הכי בלי עד".split())
    def tw(t):
        return {w.lstrip("והבלמשכ")[:5] for w in re.findall(r"[\u0590-\u05FF]{3,}", t or "") if w not in STOPW}

    def related(a, k=4):
        mine, words = set(a.get("products") or []), tw(a.get("title"))
        scored = []
        for b in A:
            if b is a or b.get("kind") == "guide":
                continue
            sc = (3 if b.get("cat") == a.get("cat") else 0) + 2 * len(mine & set(b.get("products") or [])) + len(words & tw(b.get("title")))
            if sc >= 2:
                scored.append((sc, b.get("created", 0), b))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        return [b for _, _, b in scored[:k]]

    for a in A:
        prods = [PID[i] for i in a.get("products") or [] if i in PID]
        inline = set(re.findall(r"\[\[([\w-]+)\]\]", a.get("body", "")))
        rest = [p for p in prods if p["id"] not in inline]
        is_guide = a.get("kind") == "guide"
        toc = []
        content = body_html(a.get("body"), r, toc)
        if is_guide:
            figs = re.findall(r"\[\[fig:([\w-]+)", a.get("body", ""))
            visual = (f'<div class="ah-phone"><img src="../figs/{safe_id(figs[0])}.svg" alt=""></div>' if figs
                      else f'<div class="col" style="background:var(--ultra);display:grid;place-items:center;color:var(--tag)">{ICON["book"].replace("<svg", "<svg width=96 height=96")}</div>')
            idx = next((i for i, g in enumerate(gs) if g["id"] == a["id"]), 0)
            nxt = gs[idx + 1] if idx + 1 < len(gs) else None
            meta_line = f'<p class="gmeta">מדריך {idx + 1} מתוך {len(gs)}' + (f' · {a["minutes"]} דקות קריאה' if a.get("minutes") else "") + "</p>"
            needs = (f'<div class="needs"><b>מה צריך לפני שמתחילים</b><ul>' + "".join(f"<li>{fmt(n, r)}</li>" for n in a["needs"]) + "</ul></div>") if a.get("needs") else ""
            tocb = (f'<nav class="toc" aria-label="תוכן המדריך"><b>במדריך</b><ol>' + "".join(f'<li><a href="#{i}">{e(t)}</a></li>' for i, t in toc) + "</ol></nav>") if len(toc) > 1 else ""
            note = '<p class="figs-note">האיורים במדריך ממחישים את המסכים באפליקציה. אליאקספרס מעדכנת את העיצוב מדי פעם, ולכן המסך אצלכם יכול להיראות מעט אחרת – שמות הכפתורים בדרך כלל זהים.</p>' if figs else ""
            gnext = (f'<a class="gnext" href="{safe_id(nxt["id"])}.html"><span>המדריך הבא</span><b>{e(nxt["title"])}</b></a>') if nxt else ""
            body = (f'<header class="ah">' + crumb(r, '<a href="../guides.html">מדריכי קנייה</a>') + f'<div class="wrap ah-in"><div><span class="kind" style="color:var(--ultra);font-weight:600">מדריך קנייה</span><h1>{e(a["title"])}</h1><p class="lead">{e(a.get("excerpt",""))}</p>{meta_line}</div>{visual}</div></header>'
                    + f'<article class="wrap"><div class="prose guide">{needs}{tocb}{content}{note}{gnext}</div></article>'
                    + f'<section class="sec band-ultra"><div class="wrap"><div class="sec-h"><h2>כל מדריכי הקנייה</h2></div>{guide_cards(r)}</div></section>')
        else:
            visual = collage(a.get("products") or [], r) if prods else f'<div class="col" style="background:var(--ultra);display:grid;place-items:center;color:var(--tag)">{ICON["book"].replace("<svg", "<svg width=96 height=96")}</div>'
            body = (f'<header class="ah">' + crumb(r, '<a href="../guides.html">מדריכים וכתבות</a>') + f'<div class="wrap ah-in"><div><span class="kind" style="color:var(--ultra);font-weight:600">{e(cat(a.get("cat"))["name"])}</span><h1>{e(a["title"])}</h1><p class="lead">{e(a.get("excerpt",""))}</p><p class="gmeta">הכתבה כוללת קישורי שותפים (<a href="../disclosure.html">מה זה אומר</a>).</p></div>{visual}</div></header>'
                    + f'<article class="wrap"><div class="prose">{content}</div></article>'
                    + ((lambda rel: f'<section class="sec"><div class="wrap"><div class="sec-h"><h2>עוד כתבות בנושא</h2></div><div class="arts">{"".join(acard(b, r) for b in rel)}</div></div></section>' if rel else "")(related(a)))
                    + (f'<section class="sec band-shelf"><div class="wrap"><div class="sec-h"><h2>המוצרים מהכתבה</h2></div>{grid(rest, r)}</div></section>' if rest else "")
                    + f'<section class="sec band-ultra"><div class="wrap"><div class="sec-h"><h2>עוד מדריכים</h2></div>{guide_cards(r)}</div></section>')
        a_img = next((https(x.get("img")) for x in (PID.get(i) for i in a.get("products") or []) if x and x.get("img")), URL + "/og.png")
        a_date = datetime.fromtimestamp((a.get("created") or 0) / 1000).strftime("%Y-%m-%d") if a.get("created") else NOW.strftime("%Y-%m-%d")
        art_ld = {"@context": "https://schema.org", "@type": "Article", "headline": a["title"][:110], "description": (a.get("excerpt") or "")[:300],
                  "image": [a_img], "datePublished": a_date, "dateModified": a_date, "inLanguage": "he",
                  "author": {"@type": "Organization", "name": SITE, "url": URL}, "publisher": {"@type": "Organization", "name": SITE, "url": URL},
                  "mainEntityOfPage": f"{URL}/a/{safe_id(a['id'])}"}
        page(f"a/{safe_id(a['id'])}.html", f"{a['title']} | {SITE}", a.get("excerpt") or a["title"], body, r, on=a.get("cat") if not is_guide else "",
             og_type="article", image=a_img if a_img != URL + "/og.png" else "",
             ld=[art_ld, breadcrumb_ld(("מדריכים וכתבות", "guides"), (a["title"], f"a/{safe_id(a['id'])}"))])

    # old guide addresses keep working
    for old, new in {"guide-aliexpress": "guide-order"}.items():
        if old not in {a["id"] for a in A} and new in {a["id"] for a in A}:
            (OUT / "a" / f"{old}.html").write_text(f'<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={new}.html"><link rel="canonical" href="{URL}/a/{new}.html"><a href="{new}.html">למדריך</a>', "utf-8")

    # ---------- guides index ----------
    r = ""
    arts = [a for a in A if a.get("kind") != "guide"]
    page("guides.html", f"מדריכי קנייה וכתבות | {SITE}", "מדריכים בעברית לקנייה באליאקספרס, וכתבות המלצות.",
         f'<section class="sec band-ultra"><div class="wrap"><div class="sec-h"><div><h1 style="font-size:clamp(34px,4.6vw,56px)">איך קונים מחו"ל בלי לחץ</h1><p>כל מה שצריך לדעת לפני ההזמנה הראשונה, ואחריה.</p></div></div>{guide_cards(r)}</div></section>'
         f'<section class="sec"><div class="wrap"><div class="sec-h"><h2>כתבות והמלצות</h2></div><div class="arts">{"".join(acard(a, r) for a in arts)}</div></div></section>', r)

    # ---------- coupons ----------
    r = ""
    chips = '<button aria-pressed="true" data-cat="">הכול</button>' + "".join(
        f'<button aria-pressed="false" data-cat="{cid}">{e(CATS[cid]["name"])}</button>' for cid in CATS if any(c.get("cat") == cid for c in C))
    cbody = (f'<section class="sec cp-hero"><div class="wrap cp-hero-in"><div><h1>קופונים לאליאקספרס</h1>'
             f'<p class="lead">קוד קופון הוא קוד קצר שמוריד את המחיר בקופה. הסוכן שלנו בודק כל בוקר אילו מוצרים שווים מגיעים עם קוד הנחה, ומעלה אותם לכאן.</p></div>'
             f'<div class="cp-how-box"><b>איך משתמשים בקופון?</b>{COUPON_HOW}</div></div></section>'
             + (f'<section class="wrap" style="padding-top:36px"><div class="sec-h"><div><h2>קודים לכל האתר</h2><p>עובדים על כמעט כל מוצר. בוחרים את המדרגה לפי סכום העגלה: למשל עגלה של $60 מקבלת את ההנחה של "מעל $59".</p></div></div>{general_block()}</section>' if GEN else "")
             + f'<section class="wrap" style="padding-block:28px 64px"><div class="lh"><div><h2 style="font-size:28px">{len(C)} קופונים על מוצרים</h2>'
             f'<p class="mute" style="margin:6px 0 0">קופונים של מוכרים, למוצר מסוים. מסודרים לפי מה שנגמר הכי מהר.</p></div><div class="sort cp-filter" role="group" aria-label="סינון לפי מחלקה">{chips}</div></div>'
             + (f'<div class="cps" id="cps">{"".join(coupon_card(c, r) for c in C)}</div>' if C else '<div class="empty"><b>אין כרגע קופונים פעילים</b>הסוכן בודק כל בוקר. שווה לחזור מחר.</div>')
             + '<div class="callout tip" style="margin-top:28px"><b>טוב לדעת</b><p>לכל קופון יש תאריך תפוגה, ולרובם גם סכום קנייה מינימלי. קופון של חנות עובד רק על מוצרים של אותה חנות. אם הקוד לא נקלט בקופה, כנראה שהוא נוצל או פג – נסו קופון אחר.</p></div></section>')
    cbody += tg_band()
    page("coupons.html", f"קופונים לאליאקספרס | {SITE}", "קודי הנחה פעילים לאליאקספרס, מתעדכנים כל בוקר, עם הסבר פשוט איך משתמשים.", cbody, r)

    legal_pages()

    # ---------- search ----------
    idx = [{"i": safe_id(p["id"]), "t": p["title"], "s": p.get("short", ""), "k": " ".join(p.get("keywords") or []) + " " + cat(p.get("cat"))["name"],
            "p": nis(p.get("price")), "m": thumb(p), "f": https(p.get("img")), "r": round(p.get("rating") or 0), "o": int(p.get("orders") or 0), "c": p.get("cat", "")} for p in P]
    (OUT / "search.json").write_text(json.dumps(idx, ensure_ascii=False), "utf-8")
    # products of the last 8 days for the email updates (read by functions/api/sub)
    week = (NOW.timestamp() - 8 * 86400) * 1000
    feed = {"cats": {cid: c["name"] for cid, c in CATS.items()}, "built": int(NOW.timestamp() * 1000),
            "products": [{"id": p["id"], "t": p["title"], "s": (p.get("short") or "")[:140], "p": p.get("price"), "m": https(p.get("thumb") or p.get("img")),
                          "c": p.get("cat"), "o": int(p.get("orders") or 0), "r": p.get("rating"), "at": p.get("created", 0)}
                         for p in P if p.get("created", 0) >= week]}
    (OUT / "feed.json").write_text(json.dumps(feed, ensure_ascii=False), "utf-8")
    page("search.html", f"חיפוש | {SITE}", "חיפוש מוצרים",
         '<section class="wrap" style="padding-block:32px 64px"><div class="lh"><h1 id="sh">חיפוש</h1></div><div id="res" class="grid"></div></section>', r, noindex=True)
    cat_boxes = "".join(f'<label class="chip-box"><input type="checkbox" name="cats" value="{e(cid)}"><span>{e(c["name"])}</span></label>' for cid, c in CATS.items())
    page("subscribe.html", f"עדכונים במייל | {SITE}", "קבלו במייל את המוצרים החדשים באתר, רק בתחומים שבחרתם.",
         f'''<section class="wrap sub-page"><div class="lh"><div><h1 id="subH">עדכונים במייל</h1>
<p class="lead" id="subLead">בוחרים תחומים ותדירות, ומקבלים במייל רק את המוצרים החדשים שמתאימים לכם. בלי ספאם, ואפשר להסיר בכל רגע.</p></div></div>
<p class="sub-flash" id="subFlash" role="status" hidden></p>
<form class="sub-form sub-full" id="subFull" novalidate>
<div class="sub-email"><label for="sEmail">כתובת מייל</label><input id="sEmail" type="email" name="email" autocomplete="email" dir="ltr" placeholder="name@example.com"></div>
<fieldset><legend>אילו תחומים מעניינים אתכם?</legend><p class="mute">בלי בחירה, תקבלו מכל התחומים.</p><div class="chips">{cat_boxes}</div></fieldset>
<fieldset><legend>באיזו תדירות?</legend><div class="chips">
<label class="chip-box"><input type="radio" name="freq" value="weekly" checked><span>פעם בשבוע</span></label>
<label class="chip-box"><input type="radio" name="freq" value="daily"><span>כל יום שיש חדשים</span></label></div></fieldset>
<input type="text" name="website" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
<label class="consent sub-consent"><input type="checkbox" name="consent"> אני מסכים/ה לקבל מהאתר שווה עדכונים ופרסומות במייל על מוצרים חדשים, לפי מה שבחרתי. אפשר להסיר את ההסכמה בכל רגע בקישור שבכל מייל. פרטים ב<a href="{r}privacy.html">מדיניות הפרטיות</a>.</label>
<div class="sub-actions"><button type="submit" class="btn" id="subBtn">להרשמה</button><button type="button" class="btn line" id="unsubBtn" hidden>הסרה מרשימת התפוצה</button></div>
<p class="sub-msg" role="status"></p></form></section>''', r, noindex=True)
    # a real 404 page: without it Cloudflare Pages answers unknown addresses with the home page (a "soft 404" for Google)
    page("404.html", f"הדף לא נמצא | {SITE}", "הדף לא נמצא", '<section class="wrap" style="padding-block:56px 80px"><div class="lh"><h1>הדף לא נמצא</h1>'
         '<p class="lead">ייתכן שהמוצר כבר לא זמין, או שהכתובת השתנתה.</p><p><a class="btn" href="/">לדף הבית</a> <a class="btn line" href="/search.html">לחיפוש מוצרים</a></p></div></section>', "/", noindex=True)
    # products that were removed for good send visitors (and Google) to their category
    gone = json.loads((ROOT / "data/removed.json").read_text("utf-8")) if (ROOT / "data/removed.json").exists() else {}
    live_ids = {p["id"] for p in P}
    rules = [f"/p/{safe_id(pid)} /c/{v.get('cat') or ''} 301" for pid, v in sorted(gone.items(), key=lambda kv: -kv[1].get("at", 0))
             if pid not in live_ids and v.get("cat") in CATS][:1900]
    (OUT / "_redirects").write_text("\n".join(rules) + "\n", "utf-8")

    day = NOW.strftime("%Y-%m-%d")
    ymd = lambda ms: datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d") if ms else day
    newest = lambda cid: max([x.get("created", 0) for x in P if x.get("cat") == cid] or [0])
    urls = ([("", day), ("guides", day), ("coupons", day)] + [(k, "") for k, _ in LEGAL_NAV]
            + [(f"c/{c}", ymd(newest(c))) for c in CATS]
            + [(f"p/{safe_id(p['id'])}", ymd(p.get("created"))) for p in P] + [(f"a/{safe_id(a['id'])}", ymd(a.get("created"))) for a in A])
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                     + "".join(f"<url><loc>{e(URL + '/' + u)}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>" for u, d in urls) + "</urlset>", "utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /api/\nSitemap: {URL}/sitemap.xml\n", "utf-8")
    (OUT / ".nojekyll").write_text("")
    print(f"built {len(urls)} pages into {OUT}")


if __name__ == "__main__":
    build()
