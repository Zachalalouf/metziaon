"""Builds the static site from data/*.json into _site/ (standard library only)."""
import json
import re
import shutil
import time
from html import escape as e
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
P = [p for p in json.loads((ROOT / "data/products.json").read_text("utf-8")) if not p.get("hidden")]
A = json.loads((ROOT / "data/articles.json").read_text("utf-8"))
CATS = {c["id"]: c for c in cfg["categories"]}
STORES = {"ali": ("אליאקספרס", "t-ali", "var(--ali)"), "amz": ("אמזון", "t-amz", "var(--amz)"), "ksp": ("KSP", "t-ksp", "var(--ksp)")}
SITE, URL = cfg["site_name"], cfg["site_url"].rstrip("/")
P.sort(key=lambda p: -p.get("created", 0))
A.sort(key=lambda a: -a.get("created", 0))
PID = {p["id"]: p for p in P}
safe_id = lambda s: re.sub(r"[^\w-]", "", str(s))
https = lambda u: u if isinstance(u, str) and u.startswith("https://") else ""


def cat(cid):
    return CATS.get(cid) or next(iter(CATS.values()))


def nis(n):
    try:
        return f"₪{round(float(n))}" if float(n) > 0 else ""
    except (TypeError, ValueError):
        return ""


def img(p, r, big=False):
    c = cat(p.get("cat"))
    if https(p.get("img")):
        return f'<div class="pimg" style="background:var(--soft)"><img src="{e(p["img"])}" alt="{e(p.get("title",""))}" loading="lazy"></div>'
    return f'<div class="pimg" style="background:{c["color"]}22"><span style="font:800 {"72" if big else "40"}px Rubik;color:{c["color"]}">{e(c["name"][0])}</span></div>'


def tag(s):
    t = STORES.get(s, STORES["ali"])
    return f'<span class="tag {t[1]}">{t[0]}</span>'


def card(p, r):
    return (f'<a class="pc" href="{r}p/{safe_id(p["id"])}.html">{img(p, r)}<div class="b"><h3>{e(p.get("title",""))}</h3>'
            f'<div class="s">{e(p.get("short",""))}</div><div class="row"><span class="price">{nis(p.get("price")) or "למחיר"}</span>{tag(p.get("store"))}</div></div></a>')


def grid(lst, r):
    return f'<div class="grid">{"".join(card(p, r) for p in lst)}</div>' if lst else '<div class="empty">בקרוב יעלו לכאן מוצרים.</div>'


def glist(lst, r):
    if not lst:
        return '<div class="empty">בקרוב.</div>'
    return '<div class="glist">' + "".join(
        f'<a class="gc {"guide" if a.get("kind")=="guide" else ""}" href="{r}a/{safe_id(a["id"])}.html"><span class="note">'
        f'{"מדריך קנייה" if a.get("kind")=="guide" else "כתבה · " + e(cat(a.get("cat"))["name"])}</span><h3>{e(a.get("title",""))}</h3>'
        f'<div style="color:var(--mute)">{e(a.get("excerpt",""))}</div></a>' for a in lst) + '</div>'


def page(path, title, desc, body, r, hero=False, image=""):
    canon = f"{URL}/{path}".replace("/index.html", "/")
    nav = "".join(f'<a href="{r}c/{c}.html">{e(v["name"])}</a>' for c, v in CATS.items())
    fcats = "".join(f'<a href="{r}c/{c}.html">{e(v["name"])}</a>' for c, v in CATS.items())
    fguides = "".join(f'<a href="{r}a/{safe_id(a["id"])}.html">{e(a["title"])}</a>' for a in A if a.get("kind") == "guide")
    html = f'''<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc[:160])}"><link rel="canonical" href="{e(canon)}">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc[:160])}"><meta property="og:type" content="website">{f'<meta property="og:image" content="{e(image)}">' if image else ''}
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Rubik:wght@500;700;800&family=Assistant:wght@400;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{r}style.css"></head><body>
<header><div class="wrap top"><a class="brand" href="{r}index.html"><i>{e(SITE[0])}</i>{e(SITE)}</a>
<form class="search" action="{r}search.html" role="search"><input name="q" type="search" placeholder="מה מחפשים היום?" aria-label="חיפוש"><button>חיפוש</button></form>
<nav class="toplinks"><a href="{r}guides.html">מדריכי קנייה</a></nav></div>
<nav class="cats" aria-label="קטגוריות"><div class="wrap">{nav}</div></nav></header>
{HERO.replace("{r}", r) if hero else ""}<main>{body}</main>
<footer class="band"><div class="wrap"><div><div class="brand" style="font-size:26px;color:#fff">{e(SITE)}</div>
<p style="font-size:14.5px">גילוי נאות: האתר משתמש בקישורי שותפים. כשקונים דרך קישור שלנו, אנחנו עשויים לקבל עמלה קטנה, בלי עלות נוספת לכם. המחירים משוערים ומשתנים בחנות. התוכן נכתב בעזרת בינה מלאכותית על בסיס נתוני החנות.</p></div>
<div><h3>קטגוריות</h3>{fcats}</div><div><h3>עזרה בקנייה</h3>{fguides}</div></div></footer></body></html>'''
    f = OUT / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(html, "utf-8")


HERO = f'''<section class="hero band"><div class="wrap"><div><h1>{e(cfg["tagline"])}</h1>
<p>אנחנו בוחרים מוצרים שווים, מסבירים מה חשוב לדעת, ומלמדים צעד אחר צעד איך להזמין מחו"ל בבטחה. לא קונים אצלנו: כל כפתור מוביל ישר למוצר בחנות.</p>
<a class="btn" href="{{r}}guides.html">איך קונים באליאקספרס?</a>
<div class="trust"><div>✓ מוצרים עם דירוג גבוה</div><div>✓ מדריכים בעברית</div><div>✓ מתעדכן כל יום</div></div></div>
<svg class="shelf" viewBox="0 0 520 380" aria-hidden="true"><rect x="20" y="20" width="480" height="340" rx="18" fill="#d62839"/><rect x="36" y="36" width="448" height="308" rx="10" fill="#fff6dc"/>
<g fill="#b01e2e"><rect x="36" y="168" width="448" height="12"/><rect x="36" y="300" width="448" height="12"/></g>
<rect x="60" y="92" width="70" height="76" rx="6" fill="#1f5fbf"/><rect x="142" y="60" width="54" height="108" rx="10" fill="#0e9384"/><rect x="208" y="110" width="96" height="58" rx="8" fill="#ff9900"/>
<path d="M330 168v-62a34 34 0 0 1 68 0v62z" fill="#7b4fd6"/><rect x="412" y="78" width="48" height="90" rx="22" fill="#e43225"/>
<rect x="62" y="236" width="110" height="64" rx="8" fill="#ffc93c"/><circle cx="222" cy="262" r="38" fill="#0e9384"/><rect x="276" y="212" width="40" height="88" rx="8" fill="#1d1416"/>
<rect x="282" y="220" width="28" height="58" rx="3" fill="#6ec1ff"/><rect x="332" y="246" width="128" height="54" rx="27" fill="#1f5fbf"/>
<g transform="rotate(-8 420 70)"><rect x="372" y="44" width="110" height="44" rx="8" fill="#ffc93c" stroke="#1d1416" stroke-width="3"/><text x="427" y="74" text-anchor="middle" font-family="Rubik,Arial" font-weight="800" font-size="22" fill="#1d1416">מציאה!</text></g></svg></div></section>'''


def body_html(text, r):
    out = []
    for bl in re.split(r"\n{2,}", str(text or "")):
        bl = bl.strip()
        m = re.fullmatch(r"\[\[([\w-]+)\]\]", bl)
        if m:
            p = PID.get(m.group(1))
            if p:
                out.append(f'<a class="inl" href="{r}p/{safe_id(p["id"])}.html">{img(p, r)}<div><b>{e(p["title"])}</b>'
                           f'<div class="note">{e(p.get("short",""))}</div></div><span class="btn">לפרטים</span></a>')
        elif bl.startswith("## "):
            out.append(f"<h2>{e(bl[3:])}</h2>")
        elif re.match(r"^- ", bl, re.M):
            out.append("<ul>" + "".join(f"<li>{e(l[2:] if l.startswith('- ') else l)}</li>" for l in bl.splitlines()) + "</ul>")
        elif bl:
            out.append(f"<p>{e(bl)}</p>")
    return "".join(out)


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copy(ROOT / "site/style.css", OUT / "style.css")
    r = ""
    cat_tiles = "".join(f'<a href="c/{c}.html"><span class="ic" style="background:{v["color"]}22;color:{v["color"]};font:800 30px Rubik">{e(v["name"][0])}</span>{e(v["name"])}</a>' for c, v in CATS.items())
    home = (f'<section class="band"><div class="wrap"><div class="sec-h"><h2>קטגוריות</h2></div><div class="catgrid">{cat_tiles}</div></div></section>'
            f'<section class="band" style="background:var(--soft)"><div class="wrap"><div class="sec-h"><h2>חדש באתר</h2></div>{grid(P[:16], r)}</div></section>'
            f'<section class="band"><div class="wrap"><div class="sec-h"><h2>כתבות והמלצות</h2><a class="btn ghost" href="guides.html">לכל הכתבות</a></div>{glist([a for a in A if a.get("kind")!="guide"][:6], r)}</div></section>'
            f'<section class="band" style="background:var(--soft)"><div class="wrap"><div class="sec-h"><h2>פעם ראשונה בחו"ל? נלמד אותך</h2></div>{glist([a for a in A if a.get("kind")=="guide"], r)}</div></section>')
    page("index.html", f"{SITE} – {cfg['tagline']}", cfg["tagline"], home, r, hero=True)

    r = "../"
    for cid, c in CATS.items():
        lst = [p for p in P if p.get("cat") == cid]
        page(f"c/{cid}.html", f"{c['name']} – מציאות מאליאקספרס | {SITE}", f"מוצרים שווים בקטגוריית {c['name']}, עם הסבר בעברית וקישור ישיר לחנות.",
             f'<section class="band"><div class="wrap"><p class="crumb"><a href="../index.html">ראשי</a> › {e(c["name"])}</p><div class="sec-h"><h2>{e(c["name"])}</h2><span class="note">{len(lst)} מוצרים</span></div>{grid(lst, r)}</div></section>', r)

    for p in P:
        c, st = cat(p.get("cat")), STORES.get(p.get("store"), STORES["ali"])
        guide = next((a for a in A if a.get("kind") == "guide" and a.get("store") == p.get("store")), None)
        arts = [a for a in A if p["id"] in (a.get("products") or [])]
        sim = [x for x in P if x.get("cat") == p.get("cat") and x["id"] != p["id"]][:8]
        specs = "".join(f'<tr><td>{e(s.split(":",1)[0])}</td><td>{e(s.split(":",1)[1])}</td></tr>' if ":" in s else f'<tr><td colspan="2">{e(s)}</td></tr>' for s in p.get("specs") or [])
        meta = " · ".join(x for x in [f"דירוג {p['rating']:.0f}%" if p.get("rating") else "", f"{p['orders']:,} הזמנות" if p.get("orders") else ""] if x)
        desc = "".join(f"<p>{e(x)}</p>" for x in re.split(r"\n{2,}", p.get("desc") or "") if x.strip())
        pros = "".join(f"<li>{e(x)}</li>" for x in p.get("pros") or [])
        cons = "".join(f"<li>{e(x)}</li>" for x in p.get("cons") or [])
        url = https(p.get("url"))
        body = f'''<section class="band"><div class="wrap"><p class="crumb"><a href="../index.html">ראשי</a> › <a href="../c/{e(c["id"])}.html">{e(c["name"])}</a> › {e(p["title"])}</p>
<div class="pp"><div>{img(p, r, True)}</div><div>{tag(p.get("store"))}<h1>{e(p["title"])}</h1><p class="lead">{e(p.get("short",""))}</p>
<div class="row"><span class="price" style="font-size:24px">{nis(p.get("price")) or "מחיר בחנות"}</span><span class="note">מחיר משוער · {e(meta)}</span></div>
{f'<a class="btn cta" style="background:{st[2]}" href="{e(url)}" target="_blank" rel="sponsored nofollow noopener">לצפייה ורכישה ב{st[0]} ←</a>' if url else ''}
<p class="note">הקנייה מתבצעת באתר {st[0]}. {f'פעם ראשונה? <a href="../a/{safe_id(guide["id"])}.html">מדריך קנייה צעד אחר צעד</a>' if guide else ''}</p>
{f'<div class="box"><h3>למה זה שווה</h3>{desc}</div>' if desc else ''}
{f'<div class="box pc2"><div><h3>יתרונות</h3><ul>{pros}</ul></div><div><h3>לשים לב</h3><ul>{cons}</ul></div></div>' if pros or cons else ''}
{f'<div class="box"><h3>מפרט</h3><table>{specs}</table></div>' if specs else ''}
{f'<div class="box">' + (f'<p style="margin:0 0 6px"><b>משלוח לישראל:</b> {e(p["ship"])}</p>' if p.get("ship") else '') + (f'<p style="margin:0"><b>טיפ:</b> {e(p["tip"])}</p>' if p.get("tip") else '') + '</div>' if p.get("ship") or p.get("tip") else ''}
</div></div></div></section>
{f'<section class="band" style="background:var(--soft)"><div class="wrap"><div class="sec-h"><h2>כתבות שמדברות על המוצר</h2></div>{glist(arts, r)}</div></section>' if arts else ''}
{f'<section class="band"><div class="wrap"><div class="sec-h"><h2>עוד ב{e(c["name"])}</h2></div>{grid(sim, r)}</div></section>' if sim else ''}'''
        page(f"p/{safe_id(p['id'])}.html", f"{p['title']} | {SITE}", p.get("short") or p["title"], body, r, image=https(p.get("img")))

    for a in A:
        prods = [PID[i] for i in a.get("products") or [] if i in PID]
        inline = set(re.findall(r"\[\[([\w-]+)\]\]", a.get("body", "")))
        rest = [p for p in prods if p["id"] not in inline]
        body = (f'<section class="band"><div class="wrap"><article class="art"><p class="crumb"><a href="../index.html">ראשי</a> › <a href="../guides.html">מדריכים וכתבות</a></p>'
                f'<span class="note">{"מדריך קנייה" if a.get("kind")=="guide" else "כתבה"}</span><h1>{e(a["title"])}</h1><p class="lead" style="color:var(--mute)">{e(a.get("excerpt",""))}</p>'
                f'{body_html(a.get("body"), r)}</article></div></section>'
                + (f'<section class="band" style="background:var(--soft)"><div class="wrap"><div class="sec-h"><h2>המוצרים מהכתבה</h2></div>{grid(rest, r)}</div></section>' if rest else ""))
        page(f"a/{safe_id(a['id'])}.html", f"{a['title']} | {SITE}", a.get("excerpt") or a["title"], body, r, image=https(prods[0].get("img")) if prods else "")

    r = ""
    g = [a for a in A if a.get("kind") == "guide"]
    page("guides.html", f"מדריכי קנייה וכתבות | {SITE}", "מדריכים בעברית לקנייה באליאקספרס ובאמזון, וכתבות המלצות.",
         f'<section class="band"><div class="wrap"><div class="sec-h"><h2>מדריכי קנייה</h2></div>{glist(g, r)}<div class="sec-h" style="margin-top:40px"><h2>כתבות והמלצות</h2></div>{glist([a for a in A if a.get("kind")!="guide"], r)}</div></section>', r)

    idx = [{"i": safe_id(p["id"]), "t": p["title"], "s": p.get("short", ""), "k": " ".join(p.get("keywords") or []) + " " + cat(p.get("cat"))["name"],
            "p": nis(p.get("price")), "m": https(p.get("img")), "st": p.get("store", "ali")} for p in P]
    (OUT / "search.json").write_text(json.dumps(idx, ensure_ascii=False), "utf-8")
    page("search.html", f"חיפוש | {SITE}", "חיפוש מוצרים", SEARCH, r)

    urls = ["", "guides.html"] + [f"c/{c}.html" for c in CATS] + [f"p/{safe_id(p['id'])}.html" for p in P] + [f"a/{safe_id(a['id'])}.html" for a in A]
    day = time.strftime("%Y-%m-%d")
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                     + "".join(f"<url><loc>{e(URL + '/' + u)}</loc><lastmod>{day}</lastmod></url>" for u in urls) + "</urlset>", "utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {URL}/sitemap.xml\n", "utf-8")
    (OUT / ".nojekyll").write_text("")
    print(f"built {len(urls)} pages into {OUT}")


SEARCH = '''<section class="band"><div class="wrap"><div class="sec-h"><h2 id="sh">חיפוש</h2></div><div id="res" class="grid"></div></div></section>
<script>
{const q=new URLSearchParams(location.search).get('q')||'',x=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const T={ali:['אליאקספרס','t-ali'],amz:['אמזון','t-amz'],ksp:['KSP','t-ksp']};
document.querySelector('.search input').value=q;document.getElementById('sh').textContent=q?'תוצאות עבור "'+q+'"':'חיפוש';
fetch('search.json').then(r=>r.json()).then(d=>{const w=q.toLowerCase().split(/\\s+/).filter(Boolean);
const hit=d.filter(p=>w.every(t=>(p.t+' '+p.s+' '+p.k).toLowerCase().includes(t)));
document.getElementById('res').innerHTML=hit.length?hit.map(p=>`<a class="pc" href="p/${x(p.i)}.html"><div class="pimg" style="background:var(--soft)">${/^https:\\/\\//.test(p.m)?`<img src="${x(p.m)}" alt="" loading="lazy">`:''}</div><div class="b"><h3>${x(p.t)}</h3><div class="s">${x(p.s)}</div><div class="row"><span class="price">${x(p.p||'למחיר')}</span><span class="tag ${(T[p.st]||T.ali)[1]}">${(T[p.st]||T.ali)[0]}</span></div></div></a>`).join(''):'<div class="empty">לא נמצאו מוצרים. נסו מילה אחרת.</div>'})}
</script>'''

if __name__ == "__main__":
    build()
