"""Demo videos: the sellers' own product videos, edited into one video of up to a minute.

Usually 2 products from the same department, about 22-26 seconds each. The product is shown in use,
with Hebrew lines on screen that explain it step by step (the problem, how it works, why it is worth it,
the price). The original soundtrack is removed (music rights); our own sound effects mark each beat and a
trending sound is added in the app. Text stays inside the TikTok / Reels safe area.

    python tools/demo.py --count 1 --send
    python tools/demo.py --ids ae-1,ae-2
"""
import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import motion as M  # noqa: E402
import reels as R  # noqa: E402

ROOT, OUT = R.ROOT, R.OUT
W, H, FPS = R.W, R.H, R.FPS
GREEN, YELLOW, INK, WHITE = R.GREEN, R.YELLOW, R.INK, R.WHITE
SAFE_TOP, SAFE_BOTTOM, SAFE_L, SAFE_R, SAFE_CX = R.SAFE_TOP, R.SAFE_BOTTOM, R.SAFE_L, R.SAFE_R, R.SAFE_CX
# the seller's logo and captions usually sit at the edges and corners: trim them
EDGE_CROP = "crop=iw*0.88:ih*0.80:iw*0.06:ih*0.07"

# like the big product channels: only the product's name on screen, the explanation is in the voice.
# SUBTITLES = True puts the spoken lines on screen as well (under a smaller video).
SUBTITLES = False
VID_TOP, VID_BOTTOM = (330, 1150) if SUBTITLES else (330, SAFE_BOTTOM - 30)
CAP_TOP = 1180
MAX_PER_PRODUCT, MIN_PER_PRODUCT = 10.0, 7.0
PER_VIDEO = 3  # three products per video, all solving the same problem
MIN_CLARITY = int(os.environ.get("MIN_CLARITY") or 8)  # a product is shown only if its video makes it clear what it does and why it is good


# ---------- which products ----------
def with_videos(products):
    """Products whose seller video we know. The agent stores it on every check; if the catalog does not
    have them yet, ask the API once here (20 products per call)."""
    live = [p for p in products if not p.get("hidden") and p.get("ali_id") and R.safe_for_social(p) and p.get("img")]
    if sum(1 for p in live if p.get("video")) >= 10:
        return [p for p in live if p.get("video")]
    try:
        from ali import Ali
        ali = Ali()
    except Exception as e:
        print("no AliExpress access:", e)
        return [p for p in live if p.get("video")]
    got = {}
    for i in range(0, len(live), 20):
        for attempt in range(8):
            try:
                got.update({str(r["product_id"]): r for r in ali.details([p["ali_id"] for p in live[i:i + 20]])})
                break
            except Exception as e:
                if "ApiCallLimit" not in str(e):
                    print("details failed:", e)
                    break
                time.sleep(2 + attempt * 2)
        time.sleep(1.2)
    out = []
    for p in live:
        u = (got.get(p["ali_id"]) or {}).get("product_video_url")
        if u:
            p["video"] = "https:" + u if u.startswith("//") else u
            out.append(p)
    print(f"{len(out)} of {len(live)} products have a seller video")
    return out


CHOSEN_TYPE = {}  # index in the last choose_set call -> kind of product
PRODUCT_TYPE = {}  # product id -> kind of product, for this run


def choose_set(titles, theme, want):
    """Indices of up to `want` products for one video: they fit the theme, suit a broad audience (nothing made for
    one car or phone model), and no two are the same kind of product. None if the call fails."""
    if not os.environ.get("ANTHROPIC_API_KEY") or not titles:
        return None
    lines = "\n".join(f"{i}. {t[:110]}" for i, t in enumerate(titles))
    try:
        data = claude(f"""נושא הסרטון: "{theme}". אלה מוצרים מאליאקספרס, מסודרים לפי פופולריות:
{lines}

בחר עד {want} מוצרים לסרטון אחד:
- מתאימים באמת לנושא, ומושכים קהל ישראלי רחב.
- לא מוצרים לקהל מצומצם: לא לדגם או מותג מסוים (טסלה, אייפון 15, BMW), לא נישה (אקווריום, טיפוח וקוסמטיקה, פרפין, ציוד מקצועי).
- כל מוצר חייב לעשות בעצמו בדיוק את מה שהנושא אומר: בנושא "חימום" – רק מוצרים שמחממים בעצמם (לא בקבוק תרמי, לא מייבש,
  לא מעסה, לא גרב); מקרן לרכב לא מתאים ל"מתנות לבית".
- אין שני מוצרים מאותו סוג או לאותו איבר/שימוש: לא שתי מנורות, לא שני מברגים, לא גרביים יחד עם מחממי רגליים
  (שניהם "לרגליים"), ולא שני כלים שעושים את אותה פעולה (מברשת לניקוז, נחש לניקוז ווו לשיער – כולם "ניקוז", אחד בלבד).
  שלושה מוצרים שונים שכל אחד פותר חלק אחר של אותה בעיה. לכל מוצר כתוב את הסוג הרחב שלו במילה אחת או שתיים (למשל "לרגליים", "תאורה", "ניקוי רכב").
- לכל סוג מותר להוסיף מוצר גיבוי אחד מאותו סוג (עם אותה מילת סוג בדיוק), למקרה שהסרטון של הראשון לא טוב.
החזר JSON בלבד, מהמושך ביותר: {{"items": [{{"id": 0, "type": "..."}}]}}""", max_tokens=1500, effort="low")
        first, backup, count = [], [], {}
        for it in data["items"]:
            i, kind = int(it["id"]), str(it.get("type", "")).strip()
            if not (0 <= i < len(titles)) or i in first or i in backup or count.get(kind, 0) >= 2:
                continue
            (first if not count.get(kind) else backup).append(i)
            count[kind] = count.get(kind, 0) + 1
            CHOSEN_TYPE[i] = kind
        out = (first + backup)[:want]
        print("chosen:", [(i, CHOSEN_TYPE.get(i)) for i in out])
        return out
    except Exception as e:
        print("choosing the set failed:", e)
        return None


def fits_theme(raws, theme):
    """One small call: which of these really fit the video's theme and would make people want them."""
    if not os.environ.get("ANTHROPIC_API_KEY") or not raws:
        return raws
    lines = "\n".join(f"{i}. {str(r.get('product_title', ''))[:110]}" for i, r in enumerate(raws))
    try:
        data = claude(f"""נושא הסרטון: "{theme}". אלה מוצרים מאליאקספרס (הכותרות באנגלית):
{lines}

בחר רק מוצרים שבאמת מתאימים לנושא, שקהל ישראלי רחב ירצה (לא נישה כמו אקווריום, לא קוסמטיקה מקצועית),
ושונים זה מזה (לא שני מוצרים מאותו סוג). סדר מהמושך ביותר. החזר JSON בלבד: {{"ids": [מספרים]}}""", max_tokens=300, effort="low")
        keep = [raws[int(i)] for i in data["ids"] if 0 <= int(i) < len(raws)]
        print("fits theme:", len(keep), "of", len(raws))
        return keep
    except Exception as e:
        print("theme filter failed:", e)
        return raws


def scout(cat_id, keywords, products, want=10, theme="", exclude=()):
    """Trend products for a theme: AliExpress search sorted by sales in the last 30 days, only ones with a seller
    video and good ratings. New ones get a Hebrew page from the agent's writer and join the catalog (and the site)."""
    import run as A  # the agent
    from ali import Ali, orders, rating
    cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
    q = cfg["quality"]
    blocked = A.blocked_re(q)
    ali = Ali()
    have = {p.get("ali_id"): p for p in products if not p.get("hidden")}
    raws, seen = [], set()
    for kw, page in [(k, pg) for k in keywords for pg in (1, 2)]:
        for attempt in range(6):
            try:
                found = ali.search(kw, max_price_ils=q["max_price_ils"], page=page)
                break
            except Exception as e:
                if "ApiCallLimit" not in str(e):
                    print("search failed:", kw, e)
                    found = []
                    break
                time.sleep(2 + attempt * 2)
        for r in found:
            pid = str(r.get("product_id"))
            if pid in have and have[pid]["id"] in exclude:  # already shown in an earlier video
                continue
            if pid in seen or not r.get("product_video_url") or blocked.search(str(r.get("product_title", "")).lower()):
                continue
            if orders(r) < 100 or rating(r) < 90:  # sales in the last 30 days: 100+ is a real trend
                continue
            seen.add(pid)
            r["_kw"] = kw
            raws.append(r)
        time.sleep(1.2)
    raws.sort(key=lambda r: -orders(r))
    raws = raws[:30]
    idx = choose_set([str(r.get("product_title", "")) for r in raws], theme or cat_id, want)
    picked = [raws[i] for i in idx] if idx else raws[:want]
    for i in idx or []:
        PRODUCT_TYPE["ae-" + str(raws[i]["product_id"])] = CHOSEN_TYPE.get(i)
    print(f"scout {cat_id}: {len(raws)} with video; picked", [(r['_kw'], orders(r)) for r in picked])
    out, new = [], []
    for r in picked:
        pid = str(r["product_id"])
        if pid in have:
            have[pid]["video"] = A.https(r["product_video_url"])
            out.append(have[pid])
            continue
        img, thumb = A.verified_image(r)
        if img:
            r["_img"], r["_thumb"] = img, thumb
            new.append(r)
    if new:
        from writer import Writer
        cat = next(c for c in cfg["categories"] if c["id"] == cat_id)
        pages = Writer(cfg).pick_and_write(cat["name"], new, [p["title"] for p in products if p.get("cat") == cat_id], len(new))
        for r in new:
            w = pages.get(str(r["product_id"]))
            if w:
                p = A.build_product(r, cat, w)
                p["found_by"] = "trend: " + r["_kw"]
                products.append(p)
                out.append(p)
    order = {str(r["product_id"]): i for i, r in enumerate(picked)}
    out.sort(key=lambda p: order.get(p["ali_id"], 99))
    return [p for p in out if p.get("video") and R.safe_for_social(p)]


def pick_pairs(cands, n, done, last_cats):
    by_cat = {}
    for p in cands:
        if p["id"] not in done:
            by_cat.setdefault(p["cat"], []).append(p)
    score = lambda p: (p.get("orders") or 0) ** 0.5 * (p.get("rating") or 90)
    cats = sorted((c for c, ps in by_cat.items() if len(ps) >= 4), key=lambda c: (c in last_cats, -max(map(score, by_cat[c]))))
    out = []
    for c in cats:
        if len(out) >= n:
            break
        ps = sorted(by_cat[c], key=lambda p: -score(p))
        if len(ps) >= 3:
            out.append(ps[:PER_VIDEO + 7])  # a spare or two, in case a video is unusable
    return out


# ---------- the words ----------
def claude(prompt, max_tokens=1200, effort="medium", images=None, model="claude-sonnet-5-5"):
    """Asks once more if the reply is not valid JSON."""
    try:
        return _claude(prompt, max_tokens, effort, images, model)
    except (json.JSONDecodeError, ValueError):
        return _claude(prompt + "\n\nחשוב: JSON תקין בלבד. בתוך הטקסטים אל תשתמש במירכאות כפולות (\"), רק ב־״ או ׳.", max_tokens, effort, images, model)


def _claude(prompt, max_tokens=1200, effort="medium", images=None, model="claude-sonnet-5-5"):
    """images: list of (label, jpeg bytes), placed before the prompt."""
    import base64
    key = os.environ.get("ANTHROPIC_API_KEY")
    content = []
    for label, data in images or []:
        content.append({"type": "text", "text": label})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(data).decode()}})
    content.append({"type": "text", "text": prompt})
    opts = {"thinking": {"type": "disabled"}} if "haiku" in model else {"output_config": {"effort": effort}}
    body = json.dumps({"model": model, "max_tokens": max_tokens, **opts,
                       "messages": [{"role": "user", "content": content}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            text = "".join(c.get("text", "") for c in json.loads(r.read())["content"] if c.get("type") == "text")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from None
    raw = text[text.index("{"):text.rindex("}") + 1]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # usually a Hebrew abbreviation with an unescaped quote (ש"ח); swap those for the Hebrew gershayim
        import re as _re
        return json.loads(_re.sub(r'(?<=[\u0590-\u05FF])"(?=[\u0590-\u05FF])', "״", raw))


HEBREW_RULES = """כללי עברית (חובה):
- עברית תקנית וטבעית, כמו שכותב קופירייטר ישראלי מקצועי. לא תרגום מאנגלית.
- ה' הידיעה ומילות יחס במקומן: "מחפשים את המתג בחושך?" ולא "מחפשים מתג בחושך?"; "הרכב שלכם מלא בלגן?" ולא "הרכב מלא בלגן?".
- התאמה מלאה במין ובמספר (מנורה עובדת, מתקן עובד, כפפות רכות).
- פנייה ברבים לקהל ("אתם"), באופן עקבי.
- משפטים שלמים וברורים בלי הקשר. בלי קיצורים, בלי סלנג גס, בלי סימני קריאה כפולים, בלי אימוג'י.
- הכול בעברית שכל ישראלי מבין, בלי מונחים לועזיים כשיש מילה עברית מקובלת:
  פאוורבנק ← מטען נייד; סמארט פלאג ← שקע חכם; היילייטר ← מרקר; גאדג'ט ← אביזר (בשורת פתיחה מותר "גאדג'טים");
  ספליטר ← מפצל; הולדר ← מעמד; אורגנייזר ← מארגן. מותר רק מונחים שכולם אומרים: USB, LED, וייפיי, בלוטות'.
- בלי שמות מותגים ובלי מספרי דגם או מפרט טכני (UGREEN, MT-79, 25000mAh, 100W). במקום מפרט – מה הוא נותן:
  "מטען נייד חזק שטוען גם מחשב נייד", "מספיק לכמה טעינות מלאות של הטלפון".
- שמות מוצרים בעברית פשוטה וקצרה.
- בלי מירכאות כפולות (") בתוך הטקסט; לקיצורים ולציטוט השתמש ב־״ או ׳."""


def script(items, hook=None, lengths=None):
    """Two Claude calls: write (an opening line; per product a short name and four beats), then proofread the Hebrew."""
    fallback = {"hook": hook or "", "items": [{"name": p["title"], "beats": [x for x in [p.get("short")] + (p.get("pros") or []) if x][:4]} for p in items]}
    if hook or not os.environ.get("ANTHROPIC_API_KEY"):  # names and lines come from watching the videos
        return fallback
    desc = "\n\n".join(f"מוצר {i}: {p['title']}\nתקציר: {p.get('short', '')}\nיתרונות: {'; '.join(p.get('pros') or [])}\n"
                       f"חסרונות: {'; '.join(p.get('cons') or [])}\nתיאור: {str(p.get('desc', ''))[:500]}\nמחיר: ₪{p.get('price')}"
                       for i, p in enumerate(items, 1))
    prompt = f"""אתה קופירייטר ישראלי שכותב לטיקטוק. אנחנו עורכים סרטון של כדקה שמראה {len(items)} מוצרים בשימוש
(הסרטונים המקוריים של המוכרים), כ־10 שניות לכל מוצר, ועל המסך מופיעות שורות קצרות בעברית.
הסרטון נפתח ב־3 שניות שבהן רואים את תמונות כל המוצרים ואת שורת הפתיחה.

{desc}

כתוב:
0. טקסט לקריינות: בעל הערוץ יקריא אותו בקולו מעל הסרטון, בקצב רגוע של כ־2.3 מילים בשנייה.
   "hook_vo" – מה שהוא אומר ב־3 שניות הפתיחה (5 עד 7 מילים, אפשר כמו שורת הפתיחה או קרוב אליה).
   לכל מוצר "vo" – קטע דיבור רציף וטבעי, בגוף ראשון ובפנייה לצופים ("תראו את זה", "אני אוהב ש..."),
   שמסביר את הבעיה, מה המוצר עושה ולמה כדאי לקנות. אורך: {{VO_WORDS}}. בלי מחיר (הוא מופיע על המסך).
   "outro_vo" – סיום של כ־6 מילים שמזמין לעקוב ולהיכנס לאתר שווה.
1. "hook": שורת פתיחה שעוצרת גלילה. היא חייבת להתאים לכל המוצרים יחד (לא רק לראשון), ולא לסתור את מה שמוצג:
   אם מוכרים כלים למטבח, לא כותבים "המטבח מלא בכלים מיותרים". 3 עד 7 מילים, נוגעת בבעיה או ברצון מוכר.
   טובות: "אין לכם מקום לכלום בבית?", "הילדים משתעממים בנסיעות?", "מחפשים את המתג בחושך?".
   גרועות: "הבית נראה אחרי הביקור?", "פתרונות חכמים לחיים", "מחפשים מתג בחושך?".
2. לכל מוצר: "name" – שם קצר וברור בעברית (2 עד 5 מילים), ו־"beats" – בדיוק 4 שורות שמופיעות זו אחר זו בזמן שרואים
   את המוצר: (א) הבעיה המוכרת שהוא פותר, (ב) מה הוא עושה ואיך, (ג) היתרון שהכי ישכנע לקנות, (ד) למי הוא מתאים או טיפ קצר.
   כל שורה עד 9 מילים. בלי מחיר ובלי הבטחות שלא כתובות בתיאור.

{HEBREW_RULES}

החזר JSON בלבד: {{"hook": "...", "hook_vo": "...", "items": [{{"name": "...", "beats": ["...", "...", "...", "..."], "vo": "..."}}], "outro_vo": "..."}}"""
    words = [max(14, int(L * 2.3)) for L in (lengths or [10.0] * len(items))]
    prompt = prompt.replace("{VO_WORDS}", ", ".join(f"מוצר {i}: כ־{w} מילים" for i, w in enumerate(words, 1)))
    try:
        data = claude(prompt, max_tokens=2000)
        assert len(data["items"]) == len(items) and all(len(x["beats"]) >= 3 for x in data["items"])
    except Exception as e:
        print("script failed:", e)
        return fallback
    try:  # a second pair of eyes on the Hebrew
        fixed = claude(f"""אתה עורך לשון ומגיה עברית. לפניך טקסטים שיופיעו על המסך בסרטון טיקטוק.
תקן כל שגיאה: דקדוק, ה' הידיעה, מילות יחס, התאמת מין ומספר, ניסוח לא טבעי או מתורגם, וחוסר בהירות.
אל תשנה את המשמעות ואל תאריך: כל שורה נשארת עד 9 מילים, השמות עד 5 מילים, שורת הפתיחה עד 7 מילים.
בטקסטי הקריינות (hook_vo, vo, outro_vo) שמור על אותו אורך בערך, ודאג שיישמעו טבעיים כשקוראים אותם בקול.
אם שורה כבר תקינה וטבעית, השאר אותה כמו שהיא.

{HEBREW_RULES}

הטקסטים:
{json.dumps(data, ensure_ascii=False)}

החזר JSON בלבד באותו מבנה בדיוק.""", effort="medium")
        if len(fixed["items"]) == len(data["items"]) and fixed.get("hook"):
            data = fixed
    except Exception as e:
        print("proofreading failed:", e)
    if hook:
        data["hook"] = hook
    data["hook_vo"] = data["hook"]  # what is said is what is on screen
    try:  # voice-over texts written by hand, per product (data/voice.json)
        manual = json.loads((ROOT / "data" / "voice.json").read_text("utf-8"))
        for p, x in zip(items, data["items"]):
            if manual.get(p["id"]):
                x["vo"] = manual[p["id"]]
    except Exception:
        pass
    data["items"] = [{**x, "beats": [str(b).strip().rstrip(".") for b in x["beats"]]} for x in data["items"]]
    return data


# ---------- overlays (transparent PNGs, full frame) ----------
def layer():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def header_png(idx, n, name, price, path):
    im = layer()
    d = ImageDraw.Draw(im)
    room = SAFE_R - SAFE_L - 150 - (90 if n > 1 else 0)
    for size in (64, 56, 50, 44):  # the whole name, smaller if needed
        f = R.font("disp", size)
        if R.tlen(name, f) <= room:
            break
    lines = R.wrap(name, f, room, 1)
    d.rounded_rectangle((SAFE_L, SAFE_TOP, SAFE_R, SAFE_TOP + 120), 36, fill=GREEN)
    d.ellipse((SAFE_R - 108, SAFE_TOP + 12, SAFE_R - 12, SAFE_TOP + 108), fill=YELLOW)
    d.text((SAFE_R - 60, SAFE_TOP + 62), str(idx), font=R.font("disp", 64), fill=INK, anchor="mm")
    R.draw_text(d, (SAFE_R - 130, SAFE_TOP + 60), lines[0], f, WHITE, anchor="rm")
    if n > 1:
        d.text((SAFE_L + 30, SAFE_TOP + 60), f"{idx}/{n}", font=R.font("bold", 38), fill=(200, 225, 214), anchor="lm")
    im.save(path)


def caption_png(text, path, accent=False):
    im = layer()
    d = ImageDraw.Draw(im)
    f = R.font("bold", 54)
    lines = R.wrap(text, f, SAFE_R - SAFE_L - 80, 2)
    lh = int(f.size * 1.25)
    h = 50 + lh * len(lines)
    y0 = CAP_TOP + (SAFE_BOTTOM - 30 - CAP_TOP - h) // 2
    d.rounded_rectangle((SAFE_L, y0, SAFE_R, y0 + h), 34, fill=YELLOW if accent else WHITE)
    for i, line in enumerate(lines):
        R.draw_text(d, (SAFE_CX, y0 + 24 + i * lh), line, f, INK, anchor="ma")
    im.save(path)


def price_png(price, path):
    im = layer()
    d = ImageDraw.Draw(im)
    R.price_tag(d, SAFE_L + 120, VID_BOTTOM - 110, price, size=112)
    im.save(path)


def hook_png(text, path):
    im = layer()
    d = ImageDraw.Draw(im)
    for size in (96, 86, 76):
        f = R.font("disp", size)
        lines = R.wrap(text, f, SAFE_R - SAFE_L - 80, 3)
        if len(lines) <= 2 or size == 76:
            break
    lh = int(f.size * 1.12)
    h = 70 + lh * len(lines)
    y0 = (VID_TOP + VID_BOTTOM) // 2 - h // 2
    d.rounded_rectangle((SAFE_L, y0, SAFE_R, y0 + h), 44, fill=YELLOW)
    for i, line in enumerate(lines):
        R.draw_text(d, (SAFE_CX, y0 + 30 + i * lh), line, f, INK, anchor="ma")
    im.save(path)


# ---------- video ----------
def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                        "-of", "json", str(path)], capture_output=True, text=True)
    info = json.loads(r.stdout or "{}")
    st = (info.get("streams") or [{}])[0]
    return float((info.get("format") or {}).get("duration") or 0), st.get("width", 0), st.get("height", 0)


def video_urls(url):
    """The API's internalPullVideo address stopped answering (Jan 2027); the same video is served publicly at
    video.aliexpress-media.com/play/... by its videoId. Try that first, the original after."""
    import re as _re
    m = _re.search(r"videoId=(\d+)", url)
    out = [f"https://video.aliexpress-media.com/play/u/ae_sg_item/1/p/1/e/6/t/10301/{m.group(1)}.mp4"] if m else []
    return out + [url]


def download(url, path):
    last = None
    for u in video_urls(url):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": R.UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
            if len(data) > 50000:
                path.write_bytes(data)
                return path
        except Exception as e:
            last = e
    raise RuntimeError(f"video not reachable: {last}")


def plan(dur):
    """Where to start (past the logo intro), how fast, and how long the part is on our timeline."""
    start = min(2.5, dur * 0.08) if dur > 14 else 0.3
    usable = max(0.0, dur - start - 0.4)
    speed = 1.15 if usable / 1.15 >= MAX_PER_PRODUCT else 1.0
    out_len = min(MAX_PER_PRODUCT, usable / speed)
    return start, speed, out_len


def product_part(src, start, speed, length, overlays, out, aspect=1.0):
    """overlays: list of (png, t_from, t_to) on this part's own timeline."""
    args = ["-ss", f"{start:.2f}", "-t", f"{length * speed + 0.2:.2f}", "-i", str(src)]
    for png, _, _ in overlays:
        args += ["-loop", "1", "-t", f"{length:.2f}", "-i", str(png)]
    fg_w, fg_h = W, VID_BOTTOM - VID_TOP
    f = [f"[0:v]setpts=(PTS-STARTPTS)/{speed},fps={FPS},{EDGE_CROP},split[a][b]",
         f"[a]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,crop={W // 4}:{H // 4},boxblur=8:2,"
         f"eq=brightness=-0.18:saturation=0.8,scale={W}:{H}[bg]",
         # a wide video is shown taller, its sides trimmed a little (at most about a quarter of the width)
         (f"[b]scale=-2:{min(fg_h, int(W / aspect * 1.33))},crop='min(iw,{W})':ih[fg]" if aspect > 1.05 and not SUBTITLES
          else f"[b]scale={fg_w}:{fg_h}:force_original_aspect_ratio=decrease[fg]"),
         f"[bg][fg]overlay=(W-w)/2:{VID_TOP}+({fg_h}-h)/2[v0]"]
    last = "v0"
    for i, (_, a, b) in enumerate(overlays, 1):
        f.append(f"[{i}:v]format=rgba,fade=t=in:st={a:.2f}:d=0.25:alpha=1,fade=t=out:st={max(a, b - 0.25):.2f}:d=0.25:alpha=1[o{i}]")
        f.append(f"[{last}][o{i}]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[v{i}]")
        last = f"v{i}"
    R.ffmpeg(*args, "-filter_complex", ";".join(f), "-map", f"[{last}]", "-t", f"{length:.2f}", "-an",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out))


def frames_part(draw, dur, out):
    proc = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                             "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for i in range(int(round(dur * FPS))):
        proc.stdin.write(draw(i / FPS).convert("RGB").tobytes())
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError("ffmpeg failed")


def cjk_counts(src, dur, tmp, step=1.5):
    """How much Chinese writing shows on screen, sampled every `step` seconds (tesseract; empty if missing)."""
    if not shutil.which("tesseract"):
        return []
    counts = []
    t = 0.0
    while t < dur - 0.2:
        img = tmp / "ocr.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1",
                        "-vf", f"{EDGE_CROP},scale=640:-2", str(img)], capture_output=True)
        r = subprocess.run(["tesseract", str(img), "stdout", "-l", "chi_sim+eng", "--psm", "11"], capture_output=True, text=True)
        # Chinese characters, and Latin words (logos, captions); single stray letters do not count
        latin = sum(len(w) for w in r.stdout.split() if len(w) >= 3 and w.isascii() and w.isalpha())
        counts.append(sum(1 for ch in r.stdout if "\u4e00" <= ch <= "\u9fff") + latin * 0.5)
        t += step
    return counts


def best_window(counts, dur, length, speed, min_start, step=1.5):
    """The start where the part we use shows the least Chinese writing."""
    span = length * speed
    if not counts or dur - span <= min_start:
        return min_start, sum(counts) / max(1, len(counts)) if counts else 0
    best = None
    s0 = min_start
    while s0 + span <= dur - 0.3:
        a, b = int(s0 / step), int((s0 + span) / step) + 1
        score = sum(counts[a:b]) / max(1, b - a)
        if best is None or score < best[1] - 0.01:
            best = (s0, score)
        s0 += 0.5
    return best or (min_start, 0)


def prepare(p, tmp):
    """Download one seller video and choose its part. None if it is unusable."""
    try:
        src = download(p["video"], tmp / f"{p['id']}.mp4")
    except Exception as e:
        print("download failed", p["id"], e)
        return None
    dur, w, h = probe(src)
    if dur < MIN_PER_PRODUCT + 1 or not w:
        return None
    start, speed, length = plan(dur)
    counts = cjk_counts(src, dur, tmp)
    start, chinese = best_window(counts, dur, length, speed, start)
    print(f"{p['id']}: {dur:.0f}s, part from {start:.1f}s, chinese per frame {chinese:.1f}")
    return {"p": p, "src": src, "start": start, "speed": speed, "length": length, "chinese": chinese,
            "aspect": w * 0.88 / max(1, h * 0.80), "dur": dur, "counts": counts}


def make_demo(cands, tmp, hook=None, chosen=False):
    if not chosen and len(cands) > 3:
        idx = choose_set([p["title"] for p in cands], hook or cands[0].get("cat", ""), PER_VIDEO + 4)
        cands = [cands[i] for i in idx] if idx and len(idx) >= 3 else cands
    prepared = [x for x in (prepare(p, tmp) for p in cands) if x]
    prepared = [x for x in prepared if x["chinese"] < 10] or prepared  # skip videos full of writing and logos
    try:  # lines written by hand: {"<product id>": [{"t": 0.2, "text": "..."}, ...]} in data/voice.json
        manual = json.loads((ROOT / "data" / "voice.json").read_text("utf-8"))
    except Exception:
        manual = {}
    theme = hook or ""
    if not theme:
        theme = script([x["p"] for x in prepared[:PER_VIDEO]]).get("hook", "")
    # the most appealing first; each product has to pass the clarity test, the next one takes its place if not
    accepted, used = [], []
    kinds = set()
    for x in prepared:
        if len(accepted) >= PER_VIDEO:
            break
        kind = PRODUCT_TYPE.get(x["p"]["id"])
        if kind and kind in kinds:  # a backup whose first choice already made it in
            continue
        m = manual.get(x["p"]["id"])
        if isinstance(m, dict):
            x["name"], m = m.get("name"), m.get("lines")
        if isinstance(m, list) and m:
            x["timed"], x["manual"] = fit_times([{"t": float(l["t"]), "text": l["text"]} for l in m], x["length"]), True
            accepted.append(x)
            continue
        timed = timed_voice(x, x["p"]["title"], tmp, len(used) + 1, used, theme)
        if timed or not os.environ.get("ANTHROPIC_API_KEY"):
            x["timed"] = timed
            if timed:
                used.append(timed[0]["text"])
            accepted.append(x)
            if kind:
                kinds.add(kind)
    if len(accepted) < 3:
        raise RuntimeError("fewer than three products with a clear video")
    prepared = accepted
    items = [x["p"] for x in prepared]
    images = [R.fetch_image(p["img"]) or Image.new("RGB", (600, 600), (240, 240, 236)) for p in items]
    sc = script(items, theme or None, [x["length"] for x in prepared])
    for x, words in zip(prepared, sc["items"]):
        if x.get("name"):
            words["name"] = x["name"]
        if x.get("manual"):
            words["manual"] = True
        if x.get("timed"):
            words["timed"] = x["timed"]
            words["vo"] = " ".join(l["text"] for l in x["timed"])
    sc = proofread_timed(sc)
    sc["hook"] = exact_hook(sc.get("hook") or theme, [w["name"] for w in sc["items"]])
    hook = sc.get("hook") or R.split_title(items[0]["title"])[0]
    n = len(items)
    parts, cues, t0 = [], [], 0.0
    # the opening: the main pictures of all the products with the opening line (the first 3 seconds)
    dur_h, draw_h, cues_h = M.scene_hook(hook, images, n, dur=3.0)
    frames_part(draw_h, dur_h, tmp / "hook.mp4")
    parts.append(tmp / "hook.mp4")
    cues += cues_h
    t0 += dur_h
    for i, (x, words) in enumerate(zip(prepared, sc["items"]), 1):
        p, length = x["p"], x["length"]
        ov = []
        header_png(i, n, words["name"], p.get("price"), tmp / f"h{i}.png")
        ov.append((tmp / f"h{i}.png", 0.0, length))
        # on screen: the voice-over itself, piece by piece at speaking pace (subtitles for viewers, a prompter
        # for whoever records the voice); without a voice-over text, the four short lines
        timed = words.get("timed")
        if not timed:
            pieces = chunks(words["vo"]) if words.get("vo") else [b for b in words["beats"] if str(b).strip()][:4]
            weights = [len(c.split()) + 1.5 for c in pieces]
            t, timed = 0.2, []
            for c, wgt in zip(pieces, weights):
                timed.append({"t": t, "text": c})
                t += (length - 0.4) * wgt / sum(weights)
        for k, line in enumerate(timed if SUBTITLES else []):
            end = timed[k + 1]["t"] if k + 1 < len(timed) else length - 0.1
            caption_png(line["text"], tmp / f"c{i}_{k}.png")
            ov.append((tmp / f"c{i}_{k}.png", line["t"], end))
        if not words.get("vo"):
            cues += [(t0 + a + 0.05, "tick") for _, a, _ in ov[1:]]
        if p.get("price"):
            price_png(p["price"], tmp / f"p{i}.png")
            pa = length * 0.45
            ov.append((tmp / f"p{i}.png", pa, length))
            cues.append((t0 + pa, "pop"))
        out = tmp / f"part{i}.mp4"
        product_part(x["src"], x["start"], x["speed"], length, ov, out, x.get("aspect", 1.0))
        parts.append(out)
        cues.append((t0, "whoosh"))
        t0 += length
    dur_end, draw_end, end_cues = scene_outro(images)
    frames_part(draw_end, dur_end, tmp / "end.mp4")
    parts.append(tmp / "end.mp4")
    cues += [(t0 + t, k) for t, k in end_cues]
    t0 += dur_end
    cover = R.scene_cover(images, hook, n)
    frames_part(lambda t: cover, 0.5, tmp / "cover.mp4")
    parts.append(tmp / "cover.mp4")
    t0 += 0.5
    (tmp / "list.txt").write_text("".join(f"file '{p}'\n" for p in parts))
    R.ffmpeg("-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-c", "copy", str(tmp / "joined.mp4"))
    M.write_audio(cues, t0, tmp / "sfx.wav")
    OUT.mkdir(parents=True, exist_ok=True)
    vid = "d-" + "-".join(p["id"].replace("ae-", "")[-6:] for p in items)
    out = OUT / f"{vid}.mp4"
    R.ffmpeg("-i", str(tmp / "joined.mp4"), "-i", str(tmp / "sfx.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out))
    cover.save(OUT / f"{vid}-cover.jpg", quality=92)
    (OUT / f"{vid}.txt").write_text(demo_caption(items, sc, hook), "utf-8")
    (OUT / f"{vid}-vo.txt").write_text(narration(sc, [x["length"] for x in prepared], dur_h, dur_end), "utf-8")
    return out, items


def chunks(text, max_words=6):
    """The spoken text in short on-screen pieces, split at punctuation where possible."""
    import re as _re
    out = []
    for sent in _re.split(r"(?<=[.!?,:;])\s+", str(text).strip()):
        words = sent.split()
        while words:
            n = len(words) if len(words) <= max_words else (max_words if len(words) - max_words >= 3 else (len(words) + 1) // 2)
            out.append(" ".join(words[:n]).rstrip(".,;:"))
            words = words[n:]
    return [c for c in out if c]


def watch(x, tmp, step=1.5):
    """Frames of the part we use, on our own timeline (t=0 is where the product appears)."""
    frames, t = [], 0.3
    while t < x["length"] - 0.2:
        img = tmp / "watch.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{x['start'] + t * x['speed']:.2f}", "-i", str(x["src"]),
                        "-frames:v", "1", "-vf", f"{EDGE_CROP},scale=448:-2", "-q:v", "5", str(img)], capture_output=True)
        if img.exists():
            frames.append((t, img.read_bytes()))
        t += step
    return frames


OPENERS = ['"זה..." / "זאת..."', '"אם ... – ..." (בעיה מוכרת)', '"במקום ל... – ..."', '"וזה..." / "וזאת..."', '"ואם ... – ..."']


def direct(x, name, tmp):
    """Claude looks through the whole seller video and picks the part that shows the product doing its job best
    (a clear demonstration of the main benefit, little writing on screen). Moves x["start"] there."""
    dur, span = x["dur"], x["length"] * x["speed"]
    lo, hi = min(2.0, dur * 0.08) if dur > 14 else 0.3, dur - span - 0.3
    if hi - lo < 2 or not os.environ.get("ANTHROPIC_API_KEY"):
        return
    step = max(1.5, (dur - lo) / 18)
    frames, t = [], lo
    counts = x.get("counts") or []
    while t < dur - 0.3:
        img = tmp / "direct.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(x["src"]), "-frames:v", "1",
                        "-vf", f"{EDGE_CROP},scale=384:-2", "-q:v", "6", str(img)], capture_output=True)
        if img.exists():
            c = counts[int(t / 1.5)] if counts and int(t / 1.5) < len(counts) else 0
            frames.append((f"שנייה {t:.1f} (כיתוב על המסך: {'הרבה' if c >= 8 else 'מעט' if c >= 2 else 'אין'})", img.read_bytes()))
        t += step
    p = x["p"]
    try:
        data = claude(f"""לפניך תמונות מכל אורך הסרטון של המוכר עבור: {p['title']} ("{name}").
יתרונות: {'; '.join(p.get('pros') or [])}
בחר קטע רציף של {span:.0f} שניות (מתחיל בין {lo:.1f} ל־{hi:.1f}) שהכי טוב מראה את המוצר עובד ואת היתרון העיקרי שלו בפעולה,
ושיש בו הכי מעט כיתוב ולוגואים. העדף הדגמה אמיתית על פני צילום סטטי של המוצר או מסך פתיחה.
החזר JSON בלבד: {{"start": שנייה, "shows": "מה רואים בקטע, במשפט"}}""", max_tokens=1500, effort="low", images=frames)
        x["start"] = max(lo, min(hi, float(data["start"])))
        x["shows"] = str(data.get("shows", ""))
        print(f"{p['id']}: part from {x['start']:.1f}s – {x['shows'][:80]}")
    except Exception as e:
        print("choosing the part failed:", p["id"], e)


def timed_voice(x, name, tmp, idx=1, used=(), theme=""):
    """One look at the whole seller video: Claude picks the part that shows the product doing its job best (little
    writing on screen), names the product and writes the voice-over for that part, each line at the moment it shows."""
    p, L, speed, dur = x["p"], x["length"], x["speed"], x["dur"]
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    span = L * speed
    lo = min(2.0, dur * 0.08) if dur > 14 else 0.3
    hi = max(lo, dur - span - 0.3)
    step = max(1.2, (dur - 0.3 - lo) / 14)
    counts = x.get("counts") or []
    frames, t = [], lo
    while t < dur - 0.3:
        img = tmp / "look.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(x["src"]), "-frames:v", "1",
                        "-vf", f"{EDGE_CROP},scale=384:-2", "-q:v", "6", str(img)], capture_output=True)
        if img.exists():
            c = counts[int(t / 1.5)] if counts and int(t / 1.5) < len(counts) else 0
            frames.append((f"שנייה {t:.1f}{' (הרבה כיתוב)' if c >= 8 else ''}", img.read_bytes()))
        t += step
    if not frames:
        return None
    opener, before = OPENERS[(idx - 1) % len(OPENERS)], " | ".join(used) or "אין"
    prompt = f"""לפניך תמונות מכל אורך הסרטון של המוכר (ליד כל תמונה – השנייה שלה בסרטון).
המוצר: {p['title']}
יתרונות: {'; '.join(p.get('pros') or [])}
תיאור: {str(p.get('desc', ''))[:300]}
נושא הסרטון שלנו: "{theme}".

1. "start": בחר קטע רציף של {span:.0f} שניות שמתחיל בין {lo:.1f} ל־{hi:.1f}, שהכי טוב מראה את המוצר עובד ואת היתרון העיקרי שלו
   (הדגמה אמיתית, לא מסך פתיחה או צילום סטטי), ועם הכי מעט כיתוב ולוגואים.
0. "score": מ־1 עד 10 – עד כמה הקטע הכי טוב בסרטון ממחיש את המוצר לצופה שגולל בלי קול, כמו בערוצי המוצרים הגדולים:
   רואים בבירור מה המוצר ולמה הוא משמש, רואים אותו בפעולה (אדם משתמש בו, או התוצאה לפני ואחרי), והיתרון מובן תוך 2 שניות.
   ציון נמוך (1–5): רק צילום סטטי של המוצר, מסך פתיחה, בד או חלקים בלי שימוש, הדגמה מוזרה שלא מסבירה (בגד בתוך דלי מים),
   טקסט רב על המסך, או משהו שלא ברור מה רואים. הורד ציון כשמה שמודגם הוא פרט שולי ולא הסיבה לקנות אותו.
   חובה: המוצר עושה בעצמו בדיוק את מה ששורת הפתיחה מבטיחה. אם הפתיחה על חימום – המוצר עצמו מחמם (לא מייבש, לא מעסה,
   לא גרב סרוגה); אם על ניקוי רכב – הוא מנקה רכב. אם לא – ציון 4 לכל היותר, גם אם ההדגמה מצוינת. "why": משפט קצר שמסביר את הציון.
2. "name": שם קצר ומדויק בעברית (2 עד 4 מילים) – מה המוצר באמת, לפי הכותרת שלו ומה שרואים (מכנסיים תרמיים, לא תחתונים;
   מדרסים, לא כרית). יופיע ככותרת, וחייב להתאים בדיוק למה שנאמר בקריינות.
3. "lines": הקריינות לקטע, בסגנון ערוצי המוצרים הגדולים: משפט אחד חזק, לכל היותר שניים – מה זה + מה מיוחד בו + מה זה נותן לכם.
   המטרה: שהצופה ירצה לקנות – הבעיה שהמוצר פותר או התועלת בחיים, ולא תיאור יבש.
   דוגמאות: "זה פח שמחליף לבד את השקית, וכשהוא מתמלא הוא אוטם אותה",
   "זאת ביצה אלקטרונית שעוזרת לדעת מתי להוציא את הביצה, רכה, בינונית או קשה, לפי הטעם שלכם".
   פתיחה למוצר הזה: {opener}. פתיחות המוצרים הקודמים: {before} – אל תחזור עליהן.
   - שורות של 3 עד 7 מילים; לכל שורה "at" – השנייה בסרטון המקורי (בתוך הקטע שבחרת) שבה רואים את מה שהיא אומרת.
   - בסך הכול כ־{int(L * 2.3)} מילים, משפט שלם עד סופו עם פיסוק תקין (פסיקים, מקף), ומתאים לנושא הסרטון.
   - רק מה שרואים בקטע או התוצאה שלו; יתרון שלא רואים – אל תזכיר. בלי מחיר. פנייה לצופים ברבים.

{HEBREW_RULES}

אם הציון מתחת ל־8, מספיק להחזיר score ו־why.
החזר JSON בלבד: {{"score": 8, "why": "...", "start": 0.0, "name": "...", "lines": [{{"at": 0.0, "text": "..."}}]}}"""
    try:
        data = claude(prompt, max_tokens=1500, effort="low", images=frames)
        x["score"] = float(data.get("score", 0) or 0)
        print(f"{p['id']}: clarity {x['score']:.0f} – {str(data.get('why', ''))[:90]}")
        if x["score"] < MIN_CLARITY:
            return None
        x["start"] = max(lo, min(hi, float(data.get("start", x["start"]))))
        if str(data.get("name", "")).strip():
            x["name"] = str(data["name"]).strip()
        lines = sorted(({"t": (float(l["at"]) - x["start"]) / speed, "text": str(l["text"]).strip()}
                        for l in data["lines"] if str(l.get("text", "")).strip()), key=lambda l: l["t"])
        print(f"{p['id']}: part from {x['start']:.1f}s, {x.get('name', '')}")
        return fit_times(lines, L) if lines else None
    except Exception as e:
        print("watching failed:", p["id"], e)
        return None


def fit_times(lines, L):
    """Keep the lines in order and long enough to say. Nothing is dropped: if they run past the end of the
    part, the starts are squeezed proportionally so the whole sentence fits."""
    out, t = [], 0.2
    for l in lines:
        start = max(t, l["t"])
        out.append({"t": start, "text": l["text"]})
        t = start + max(1.6, len(l["text"].split()) / 2.5)
    end_needed = t
    if end_needed > L - 0.2 and len(out) > 1:
        k = (L - 0.2 - 0.2) / (end_needed - 0.2)
        for l in out:
            l["t"] = 0.2 + (l["t"] - 0.2) * k
    return [{"t": round(l["t"], 2), "text": l["text"]} for l in out]


def exact_hook(hook, names):
    """The opening line has to promise exactly what these products do; keep it if it does, otherwise rewrite it."""
    if not os.environ.get("ANTHROPIC_API_KEY") or not names:
        return hook
    try:
        data = claude(f"""שורת הפתיחה של סרטון טיקטוק: "{hook}"
המוצרים שמוצגים בו, אחד אחרי השני: {", ".join(names)}

האם השורה מתאימה לכל המוצרים האלה יחד (כל אחד מהם עושה את מה שהיא מבטיחה)?
אם כן – החזר אותה בדיוק כמו שהיא ("fits": true). שורה כללית שנכונה לכולם (למשל "גאדג׳טים שחוסכים לכם זמן במטבח") – מתאימה.
אם לא – כתוב שורה חדשה שמתאימה לכל המוצרים יחד, לא רק לאחד מהם (לא "מי עוד נלחם עם צנצנת סגורה?" כשרק מוצר אחד פותח צנצנות).
3 עד 7 מילים, עברית מדוברת וטבעית, שעוצרת גלילה. בלי מספרים, בלי אימוג'י.
החזר JSON בלבד: {{"fits": true, "hook": "..."}}""", max_tokens=800, effort="low")
        if data.get("fits") is True:
            return hook
        new = str(data.get("hook", "")).strip().strip('"״')
        if new and new != hook:
            print(f"opening line rewritten: {hook} -> {new}")
        return new or hook
    except Exception as e:
        print("checking the opening line failed:", e)
        return hook


def proofread_timed(sc):
    timed = [(i, k, l["text"]) for i, x in enumerate(sc["items"]) if not x.get("manual") for k, l in enumerate(x.get("timed") or [])]
    if not timed or not os.environ.get("ANTHROPIC_API_KEY"):
        return sc
    for attempt in range(2):
      try:
        fixed = claude(f"""אתה עורך לשון ומגיה עברית. אלה שורות קריינות קצרות לסרטון טיקטוק (כל שורה מוקראת ומופיעה ככתובית).
תקן דקדוק, ה' הידיעה, מילות יחס, התאמת מין ומספר וניסוח לא טבעי. אל תשנה את המשמעות, אל תאחד ואל תפצל שורות,
ושמור על אורך דומה (עד 7 מילים). שורה תקינה – השאר כמו שהיא.
כל משפט חייב להיות שלם ומובן (לא "הוא מזמין אתכם ואת הילדים" בלי להשלים למה). בלי מירכאות כפולות בתוך השורות.

{HEBREW_RULES}

{json.dumps([t for _, _, t in timed], ensure_ascii=False)}

החזר JSON בלבד: {{"lines": ["...", ...]}} באותו מספר שורות ובאותו סדר.""")
        if len(fixed["lines"]) == len(timed):
            for (i, k, _), new in zip(timed, fixed["lines"]):
                sc["items"][i]["timed"][k]["text"] = str(new).strip()
            break
      except Exception as e:
        print("proofreading timed lines failed:", e)
    return sc


# the closing words, said and shown the same way in every video
OUTRO = [(0.2, "הלינק למוצרים נמצא באתר שלנו"), (2.5, "הקישור בתגובה הראשונה"), (4.3, "ומוזמנים לעקוב לעוד מוצרים שווים")]


def scene_outro(images):
    """The closing card: each closing line appears when it is said and stays; the site address underneath."""
    dur = OUTRO[-1][0] + 2.6
    bg = M.green_bg(7)
    fan = [M.square_card(im, 280).rotate((-10, 0, 10)[i], expand=True, resample=Image.BICUBIC) for i, im in enumerate(images[:3])]
    f = R.font("disp", 62)
    texts = [M.text_sprite(R.wrap(txt, f, SAFE_R - SAFE_L, 2), f, WHITE, SAFE_R - SAFE_L + 40, shadow=(0, 0, 0, 90)) for _, txt in OUTRO]
    site = M.pill(R.SITE, R.font("bold", 52), YELLOW, INK, h=104)
    fan_y = SAFE_TOP + 170
    y = fan_y + 230
    ys = []
    for t in texts:
        ys.append(y + t.height / 2)
        y += t.height + 24
    site_y = min(y + 70, SAFE_BOTTOM - 60)

    def draw(t):
        fr = M.pan(bg, t, dur, -1, 1)
        for i, c in enumerate(fan):
            k = M.prog(t, i * 0.06, 0.34)
            fr_y = fan_y + (40, 0, 40)[i] + (1 - M.out_back(k, 1.5)) * -400
            M.put(fr, c, SAFE_CX + (-220, 0, 220)[i], fr_y, 1, M.clamp(k * 3))
        for (a, _), spr, cy in zip(OUTRO, texts, ys):
            M.put(fr, spr, SAFE_CX, cy, M.out_back(M.prog(t, a, 0.3)))
        pulse = 1 + 0.04 * math.sin(max(0, t - 1) * 6)
        M.put(fr, site, SAFE_CX, site_y, pulse * M.out_back(M.prog(t, 0.4, 0.3)))
        return fr
    return dur, draw, [(0.0, "whoosh")] + [(a, "pop") for a, _ in OUTRO]


def mmss(t):
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def narration(sc, lengths, intro, end):
    """The script for recording the voice over the video, with the time each part starts."""
    lines = ["🎙️ תמלול לקריינות", "מקליטים בטיקטוק (קריינות / Voiceover). כשהשם של מוצר מופיע על המסך, מקריאים את המשפט שלו.", ""]
    t = 0.0
    lines += [f"[{mmss(t)}] פתיחה", sc.get("hook_vo") or sc.get("hook", ""), ""]
    t += intro
    for i, (x, L) in enumerate(zip(sc["items"], lengths), 1):
        lines.append(f"[{mmss(t)}] {i}. {x['name']}")
        if x.get("timed"):
            lines.append(" ".join(l["text"] for l in x["timed"]))
        else:
            lines.append(x.get("vo") or " ".join(x["beats"]))
        lines.append("")
        t += L
    lines.append(f"[{mmss(t)}] סיום")
    lines.append(" ".join(txt + "." for _, txt in OUTRO))
    return "\n".join(lines)


def demo_caption(items, sc, hook):
    tags = ["#אליאקספרס", "#מציאות", "#שווה", "#קניותאונליין", "#" + R.CAT_TAGS.get(items[0].get("cat"), "מוצריםשווים")]
    lines = [hook + " 👇", ""]
    for i, (p, w) in enumerate(zip(items, sc["items"]), 1):
        lines.append(f"{i}. {w['name']}" + (f" – בערך ₪{p['price']}" if p.get("price") else ""))
        if w.get("beats"):
            lines.append("   " + str(w["beats"][min(2, len(w["beats"]) - 1)]))
    lines += ["", f"איזה מהם הייתם קונים? כתבו מספר מ־1 עד {len(items)} בתגובות 👇",
              "📌 שמרו ועקבו לעוד מציאות כל יום", "כל המוצרים עם קישורים באתר zeshave.co.il", "", " ".join(tags)]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--ids", default="", help="products for one video, comma separated")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--hook", default="", help="the opening line, instead of a written one")
    ap.add_argument("--auto", action="store_true", help="the next theme from data/video_themes.json")
    ap.add_argument("--search", default="", help='a trend theme: "cat|keyword, keyword, ..."')
    a = ap.parse_args()
    products = json.loads((ROOT / "data/products.json").read_text("utf-8"))
    state_f = ROOT / "data/state.json"
    state = json.loads(state_f.read_text("utf-8")) if state_f.exists() else {}
    done = set(state.get("demo_done", []))
    if a.auto:
        # the next themes that were not used lately; up to two tries per video (cheap searches, a few looks each)
        themes = json.loads((ROOT / "data/video_themes.json").read_text("utf-8"))
        recent = state.get("demo_themes", [])[-16:]
        order = sorted(range(len(themes)), key=lambda i: (themes[i]["hook"] in recent, recent.index(themes[i]["hook"]) if themes[i]["hook"] in recent else -1))
        groups, tries = [], 0
        for i in order:
            if len(groups) >= a.count + 1 or tries >= a.count + 3:  # one spare theme, in case a video fails
                break
            th = themes[i]
            tries += 1
            found = scout(th["cat"], th["keywords"], products, theme=th["hook"], exclude=done)
            if len(found) >= 3:
                groups.append((found, th["hook"]))
            else:
                print("theme skipped (too few products with video):", th["hook"])
            state.setdefault("demo_themes", []).append(th["hook"])
        (ROOT / "data/products.json").write_text(json.dumps(products, ensure_ascii=False, indent=1), "utf-8")
    elif a.search:
        cat_id, kws = a.search.split("|", 1)
        repeat = cat_id.strip().endswith("!")  # "tech!|..." may use products shown in earlier videos
        found = scout(cat_id.strip().rstrip("!"), [k.strip() for k in kws.split(",") if k.strip()], products, theme=a.hook,
                      exclude=() if repeat else done)
        (ROOT / "data/products.json").write_text(json.dumps(products, ensure_ascii=False, indent=1), "utf-8")
        groups = [(found, a.hook)] if len(found) >= 3 else []
        if not groups:
            print("scout: fewer than 3 usable products")
    elif a.ids:
        want = a.ids.split(",")
        cands = with_videos([p for p in products if p["id"] in want])
        groups = [([p for w in want for p in cands if p["id"] == w], a.hook)]
    else:
        groups = [(g, a.hook) for g in pick_pairs(with_videos(products), a.count, done, state.get("demo_cats", [])[-3:])]
    chat = os.environ.get("TELEGRAM_REELS_CHAT") or state.get("reels_chat")
    made = 0
    for items, hook in groups:
        items = [p for p in items if p["id"] not in done]  # nothing from a video made a moment ago
        if len(items) < 3 or made >= max(1, a.count):
            continue
        tmp = Path(tempfile.mkdtemp(prefix="demo-"))
        try:
            out, items = make_demo(items, tmp, hook or None, chosen=bool(a.search or a.ids or a.auto))
            print("made", out, f"{out.stat().st_size // 1024} KB", round(probe(out)[0], 1), "s")
            made += 1
            done.update(p["id"] for p in items)
            state.setdefault("demo_cats", []).append(items[0]["cat"])
            if a.send and chat:
                print("sent to telegram:", R.send_telegram(out, out.with_suffix(".txt").read_text("utf-8"), chat))
                vo = out.with_name(out.stem + "-vo.txt")
                if vo.exists():
                    R.send_text(vo.read_text("utf-8"), chat)
        except Exception as e:
            print("demo failed:", [p["id"] for p in items], e)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    state["demo_done"] = list(done)[-400:]
    state["demo_cats"] = state.get("demo_cats", [])[-20:]
    state["demo_themes"] = state.get("demo_themes", [])[-40:]
    state_f.write_text(json.dumps(state, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
