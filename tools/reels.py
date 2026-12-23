"""Short vertical videos (TikTok / Instagram Reels / Shorts) for products on the site.

No Claude tokens: everything comes from the product data the agent already wrote.
Themed videos are animated in tools/motion.py (about 21 seconds, with sound effects; add a trending sound in the app).

    python tools/reels.py --pick 2            # newest strong products -> out/reels/*.mp4 + captions
    python tools/reels.py --ids ae-123,ae-456 # specific products
    python tools/reels.py --pick 2 --send     # also send to the private Telegram chat for reels

Needs: ffmpeg, Pillow with libraqm (Hebrew shaping), the AliExpress API keys for gallery images (optional).
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out" / "reels"
W, H, FPS = 1080, 1920, 30
GREEN, GREEN_D, YELLOW, INK, WHITE = (23, 74, 60), (15, 58, 46), (255, 212, 59), (20, 32, 27), (255, 255, 255)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
SITE = "zeshave.co.il"
# TikTok / Reels cover the bottom (caption, name, sound) and the right edge (like, comment, share): keep text inside
SAFE_TOP, SAFE_BOTTOM, SAFE_L, SAFE_R = 180, H - 520, 60, W - 160
SAFE_CX = (SAFE_L + SAFE_R) // 2

HOOKS = ["מצאתי את זה באליאקספרס", "המוצר הזה שווה כל שקל", "לא תאמינו כמה זה עולה", "למה לא הכרתי את זה קודם?",
         "מוצר קטן, הבדל גדול", "שווה להכיר"]
CAT_TAGS = {"kitchen": "מטבח", "home": "בית", "tools": "כליעבודה", "tech": "גאדגטים", "car": "רכב", "kids": "ילדים",
            "baby": "תינוקות", "beauty": "טיפוח", "sport": "ספורט", "pets": "כלבים", "office": "משרד"}

# ---------- fonts ----------
FONT_URLS = {
    "disp": "https://raw.githubusercontent.com/google/fonts/main/ofl/secularone/SecularOne-Regular.ttf",
    "bold": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsanshebrew/IBMPlexSansHebrew-Bold.ttf",
    "text": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsanshebrew/IBMPlexSansHebrew-Medium.ttf",
}
FALLBACK = ["/usr/share/fonts/truetype/google-fonts/ofl/opensans/OpenSans[wdth,wght].ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
_fonts = {}
_font_fail = set()


def font(kind, size):
    key = (kind, size)
    if key in _fonts:
        return _fonts[key]
    cache = Path(tempfile.gettempdir()) / "zs-fonts"
    cache.mkdir(exist_ok=True)
    path = cache / Path(FONT_URLS[kind]).name
    if (not path.exists() or path.stat().st_size < 10000) and kind not in _font_fail:
        try:
            req = urllib.request.Request(FONT_URLS[kind], headers={"User-Agent": UA})
            path.write_bytes(urllib.request.urlopen(req, timeout=30).read())
        except Exception:
            _font_fail.add(kind)
            path = None
    f = None
    if path and path.exists() and path.stat().st_size > 10000:
        f = ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)
    else:
        for p in FALLBACK:
            if os.path.exists(p):
                f = ImageFont.truetype(p, size, layout_engine=ImageFont.Layout.RAQM)
                try:
                    f.set_variation_by_axes([100, 800 if kind != "text" else 600])
                except Exception:
                    pass
                break
    _fonts[key] = f
    return f


# ---------- text helpers (Hebrew, right to left) ----------
def tlen(text, f):
    return f.getlength(text, direction="rtl", language="he")


def wrap(text, f, width, max_lines=3):
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if tlen(test, f) <= width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and tlen(lines[-1] + "…", f) > width:
            lines[-1] = lines[-1].rsplit(" ", 1)[0] if " " in lines[-1] else lines[-1][:-1]
        lines[-1] += "…"
    return lines


def draw_text(d, xy_right, text, f, fill, shadow=None, anchor="ra"):
    x, y = xy_right
    if shadow:
        for dx, dy in ((0, 4), (2, 5), (0, 6)):
            d.text((x + dx, y + dy), text, font=f, fill=shadow, anchor=anchor, direction="rtl", language="he")
    d.text((x, y), text, font=f, fill=fill, anchor=anchor, direction="rtl", language="he")


def block(d, lines, f, x_right, y, fill, gap=1.18, shadow=None, center=False):
    lh = int(f.size * gap)
    for i, line in enumerate(lines):
        if center:
            draw_text(d, (W // 2, y + i * lh), line, f, fill, shadow, anchor="ma")
        else:
            draw_text(d, (x_right, y + i * lh), line, f, fill, shadow)
    return y + len(lines) * lh


# ---------- images ----------
def fetch_image(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
    for attempt in range(3):
        try:
            data = urllib.request.urlopen(req, timeout=25).read()
            im = Image.open(io.BytesIO(data))
            im.load()
            if min(im.size) >= 300:
                return im.convert("RGB")
            return None
        except Exception:
            time.sleep(1 + attempt)
    return None


def cover(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * s + 1)), max(h, int(im.height * s + 1))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def contain(im, w, h):
    s = min(w / im.width, h / im.height)
    return im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)


def rounded(im, r):
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width, im.height), r, fill=255)
    out = Image.new("RGBA", im.size)
    out.paste(im, (0, 0), mask)
    return out


def background(im, top=0.19, max_h=0.62, max_w=W - 80, cx=W // 2):
    """Product photo in front of a blurred, darkened copy of itself: fills 9:16 without cropping the product."""
    bg = cover(im, W // 4, H // 4).filter(ImageFilter.GaussianBlur(10)).resize((W, H), Image.BILINEAR)
    bg = Image.blend(bg, Image.new("RGB", (W, H), GREEN_D), 0.45)
    fg = contain(im, max_w, int(H * max_h))
    card = rounded(fg, 36)
    shadow = Image.new("RGBA", (card.width + 80, card.height + 80), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((40, 50, card.width + 40, card.height + 50), 36, fill=(0, 0, 0, 120))
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    top = int(H * top)
    bg.paste(shadow, (cx - shadow.width // 2, top - 40), shadow)
    bg.paste(card, (cx - card.width // 2, top), card)
    return bg


def gradient(h, top_alpha, bottom_alpha):
    g = Image.new("L", (1, h))
    for y in range(h):
        g.putpixel((0, y), int(top_alpha + (bottom_alpha - top_alpha) * y / max(1, h - 1)))
    return g.resize((W, h))


def price_tag(d, cx, cy, price, size=150):
    d.ellipse((cx - size, cy - size, cx + size, cy + size), fill=YELLOW)
    f_big, f_cur, f_small = font("disp", int(size * 0.78)), font("bold", int(size * 0.42)), font("bold", int(size * 0.28))
    d.text((cx, cy - size * 0.38), "רק", font=f_small, fill=INK, anchor="mm", direction="rtl", language="he")
    num, cur = str(price), "₪"  # the display font has no shekel sign: draw it in the text font
    wn, wc = f_big.getlength(num), f_cur.getlength(cur)
    x0 = cx - (wn + wc + 6) / 2
    d.text((x0, cy + size * 0.18), cur, font=f_cur, fill=INK, anchor="lm")
    d.text((x0 + wc + 6, cy + size * 0.14), num, font=f_big, fill=INK, anchor="lm")


def check_icon(d, x, y, s, color):
    d.line([(x, y + s * 0.55), (x + s * 0.38, y + s * 0.9), (x + s, y + s * 0.1)], fill=color, width=max(6, int(s * 0.16)), joint="curve")


# ---------- scenes: (still background, transparent text layer) ----------
def scene_hook(im, p, hook):
    bg = background(im, top=0.27, max_h=0.42, max_w=SAFE_R - SAFE_L, cx=SAFE_CX)
    tx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tx.paste(Image.new("RGBA", (W, 520), (*GREEN_D, 255)), (0, 0), gradient(520, 235, 0))
    d = ImageDraw.Draw(tx)
    f_tag = font("bold", 40)
    tag = "מציאה מאליאקספרס"
    tw = tlen(tag, f_tag) + 56
    d.rounded_rectangle((W - 70 - tw, 110, W - 70, 176), 33, fill=YELLOW)
    draw_text(d, (W - 98, 120), tag, f_tag, INK)
    block(d, wrap(hook, font("disp", 96), W - 140, 2), font("disp", 96), W - 70, 215, WHITE, shadow=(0, 0, 0, 110))
    if p.get("price"):
        price_tag(d, 230, SAFE_BOTTOM - 170, p["price"])
    return bg, tx


def scene_point(im, text, idx):
    bg = background(im, top=0.10, max_h=0.42, max_w=SAFE_R - SAFE_L, cx=SAFE_CX)
    tx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tx.paste(Image.new("RGBA", (W, 640), (*GREEN_D, 255)), (0, H - 640), gradient(640, 0, 240))
    d = ImageDraw.Draw(tx)
    f = font("bold", 66)
    lines = wrap(text, f, SAFE_R - SAFE_L - 200, 2)
    lh = int(f.size * 1.25)
    box_h = 70 + lh * len(lines)
    y0 = SAFE_BOTTOM - 40 - box_h
    d.rounded_rectangle((SAFE_L, y0, SAFE_R, y0 + box_h), 40, fill=WHITE)
    d.ellipse((SAFE_R - 130, y0 + box_h // 2 - 50, SAFE_R - 30, y0 + box_h // 2 + 50), fill=GREEN)
    check_icon(d, SAFE_R - 108, y0 + box_h // 2 - 26, 56, WHITE)
    block(d, lines, f, SAFE_R - 160, y0 + 34, INK, gap=1.25)
    for i in range(3):  # progress dots
        cx = W // 2 + (i - 1) * 34
        d.ellipse((cx - 8, SAFE_BOTTOM - 20, cx + 8, SAFE_BOTTOM - 4), fill=(255, 255, 255, 235 if i < idx else 90))
    return bg, tx


def scene_end(im, p):
    bg = Image.new("RGB", (W, H), GREEN)
    d0 = ImageDraw.Draw(bg)
    for r, a in ((900, 18), (650, 14)):
        d0.ellipse((W - r // 2, -r // 2, W + r // 2, r // 2), fill=tuple(min(255, c + a) for c in GREEN))
    card = Image.new("RGB", (680, 600), WHITE)
    ph = contain(im, card.width - 60, card.height - 60)
    card.paste(ph, ((card.width - ph.width) // 2, (card.height - ph.height) // 2))
    card = rounded(card, 44)
    bg.paste(card, (SAFE_CX - card.width // 2, SAFE_TOP), card)
    tx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tx)
    y = SAFE_TOP + card.height + 50
    y = block(d, wrap(p["title"], font("disp", 64), SAFE_R - SAFE_L, 2), font("disp", 64), SAFE_R, y, WHITE)
    stats = []
    if p.get("rating"):
        stats.append(f"דירוג {p['rating']:g}%")
    if p.get("orders"):
        stats.append(f"{p['orders']:,} הזמנות")
    if stats:
        draw_text(d, (SAFE_R, y + 10), " · ".join(stats), font("text", 40), (215, 235, 226))
        y += 60
    if p.get("price"):
        price_tag(d, SAFE_CX - card.width // 2 + 40, SAFE_TOP + card.height - 40, p["price"], size=110)
    f_cta = font("bold", 56)
    cy = min(y + 30, SAFE_BOTTOM - 240)
    d.rounded_rectangle((SAFE_L, cy, SAFE_R, cy + 120), 60, fill=YELLOW)
    draw_text(d, (SAFE_CX, cy + 32), "עקבו לעוד מציאות כל יום", font("bold", 52), INK, anchor="ma")
    d.rounded_rectangle((SAFE_R - 170, cy + 160, SAFE_R, cy + 240), 22, fill=WHITE)
    draw_text(d, (SAFE_R - 85, cy + 168), "שווה", font("disp", 52), GREEN, anchor="ma")
    d.text((SAFE_L, cy + 200), SITE, font=font("bold", 42), fill=WHITE, anchor="lm")
    return bg, tx


# ---------- themed videos: one problem / audience / niche, several products ----------
COUNT_RE = r"(^|\s|\()\d{1,2}(?=\s+(מוצרים|כלים|פריטים|דברים|אביזרים|מתנות|גאדג|המלצות|רעיונות|טיפים|פתרונות|שיטות|דרכים))"


def split_title(title):
    """'Kids who love the outdoors: 4 products under 50' -> ('Kids who love the outdoors', '4 products under 50')."""
    for sep in (":", " – ", " - "):
        if sep in title:
            a, b = title.split(sep, 1)
            if len(a.strip()) >= 8:
                return a.strip(), b.strip()
    return title.strip(), ""


# TikTok / Reels cover the bottom of the screen (caption, name, sound) and the right edge (like, comment, share).
# Everything that matters stays inside this box.


def centered(d, lines, f, y, fill, gap=1.15, shadow=None):
    lh = int(f.size * gap)
    for i, line in enumerate(lines):
        draw_text(d, (SAFE_CX, y + i * lh), line, f, fill, shadow, anchor="ma")
    return y + len(lines) * lh


def card(im, size, radius=30, pad=30):
    c = Image.new("RGB", (size, size), WHITE)
    ph = contain(im, size - pad, size - pad)
    c.paste(ph, ((size - ph.width) // 2, (size - ph.height) // 2))
    return rounded(c, radius)


def paste_shadowed(bg, c, x, y, radius=30):
    sh = Image.new("RGBA", (c.width + 60, c.height + 60), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((30, 40, c.width + 30, c.height + 40), radius, fill=(0, 0, 0, 90))
    sh = sh.filter(ImageFilter.GaussianBlur(16))
    bg.paste(sh, (x - 30, y - 30), sh)
    bg.paste(c, (x, y), c)


# The cover: the same layout on every video, so the profile grid looks like one series.
# The profile grid shows the middle 3:4 of the frame (about y 240-1680), so everything sits there.
def scene_cover(images, title, n):
    bg = Image.new("RGB", (W, H), GREEN)
    ImageDraw.Draw(bg).ellipse((W - 520, 120, W + 420, 1060), fill=tuple(min(255, c + 16) for c in GREEN))
    for i in (0, 2, 1):  # a fan of three products, the middle one on top
        if i >= len(images):
            continue
        c = card(images[i], 400, 30).rotate((-10, 0, 10)[i], expand=True, resample=Image.BICUBIC)
        bg.paste(c, (int(W / 2 - c.width / 2 + (-250, 0, 250)[i]), 270 + (60, 0, 60)[i]), c)
    d = ImageDraw.Draw(bg)
    main, _ = split_title(title)
    main = re.sub(COUNT_RE, lambda m: m.group(1) + str(n), main)
    for size in (118, 104, 92, 82):
        f = font("disp", size)
        lines = wrap(main, f, W - 140, 3)
        if len(lines) <= 3 and all(tlen(l, f) <= W - 140 for l in lines):
            break
    lh = int(f.size * 1.08)
    y = 1210 - (len(lines) * lh) // 2
    for i, line in enumerate(lines):
        draw_text(d, (W // 2, y + i * lh), line, f, WHITE, (0, 0, 0, 90), anchor="ma")
    f_p = font("bold", 54)
    label = f"{n} מוצרים ששווה להכיר"
    pw = tlen(label, f_p) + 90
    d.rounded_rectangle((W // 2 - pw // 2, y - 150, W // 2 + pw // 2, y - 40), 55, fill=YELLOW)
    draw_text(d, (W // 2, y - 125), label, f_p, INK, anchor="ma")
    return bg


def scene_theme_hook(images, title, n):
    bg = Image.new("RGB", (W, H), GREEN)
    ImageDraw.Draw(bg).ellipse((W - 520, -420, W + 420, 520), fill=tuple(min(255, c + 16) for c in GREEN))
    tx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tx)
    main, sub = split_title(title)
    main, sub = (re.sub(COUNT_RE, lambda m: m.group(1) + str(n), x) for x in (main, sub))
    f_tag = font("bold", 42)
    tag_lines = wrap(sub or f"{n} מוצרים ששווה להכיר", f_tag, W - 220, 2)
    th = 30 + int(f_tag.size * 1.2) * len(tag_lines)
    tw = max(tlen(l, f_tag) for l in tag_lines) + 60
    d.rounded_rectangle((W - 70 - tw, SAFE_TOP, W - 70, SAFE_TOP + th), 30, fill=YELLOW)
    block(d, tag_lines, f_tag, W - 100, SAFE_TOP + 12, INK, gap=1.2)
    f_main = font("disp", 88 if len(main) < 34 else 76)
    y = block(d, wrap(main, f_main, W - 140, 3), f_main, W - 70, SAFE_TOP + th + 30, WHITE, gap=1.12, shadow=(0, 0, 0, 90))
    # 2x2 board of the products, inside the safe box
    gap = 30
    cell = min(380, (SAFE_R - SAFE_L - gap) // 2, (SAFE_BOTTOM - (y + 40) - gap) // 2)
    x0 = SAFE_CX - cell - gap // 2
    y0 = max(y + 40, SAFE_BOTTOM - 2 * cell - gap - 10)
    for i, im in enumerate(images[:4]):
        paste_shadowed(bg, card(im, cell, 30), x0 + (i % 2) * (cell + gap), y0 + (i // 2) * (cell + gap))
    return bg, tx


def scene_item(im, p, idx, n):
    bg = background(im, top=0.10, max_h=0.40, max_w=SAFE_R - SAFE_L, cx=SAFE_CX)
    tx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tx.paste(Image.new("RGBA", (W, 700), (*GREEN_D, 255)), (0, H - 700), gradient(700, 0, 200))
    d = ImageDraw.Draw(tx)
    # big number, top left (the top right is TikTok's search button)
    d.ellipse((SAFE_L, SAFE_TOP, SAFE_L + 130, SAFE_TOP + 130), fill=YELLOW)
    d.text((SAFE_L + 65, SAFE_TOP + 67), str(idx), font=font("disp", 88), fill=INK, anchor="mm")
    f_t, f_r = font("bold", 54), font("text", 40)
    inner_r, inner_w = SAFE_R - 44, SAFE_R - SAFE_L - 88
    t_lines = wrap(p["title"], f_t, inner_w, 2)
    reason = next((str(x) for x in (p.get("pros") or []) if str(x).strip()), p.get("short", ""))
    r_lines = wrap(reason, f_r, inner_w - 50, 1) if reason else []
    lh_t, lh_r = int(f_t.size * 1.22), int(f_r.size * 1.3)
    box_h = 56 + lh_t * len(t_lines) + (lh_r + 10 if r_lines else 0) + 92
    y0 = SAFE_BOTTOM - box_h - 40
    d.rounded_rectangle((SAFE_L, y0, SAFE_R, y0 + box_h), 36, fill=WHITE)
    y = block(d, t_lines, f_t, inner_r, y0 + 30, INK, gap=1.22)
    if r_lines:
        check_icon(d, inner_r - 36, y + 12, 32, GREEN)
        y = block(d, r_lines, f_r, inner_r - 50, y + 4, (70, 90, 82), gap=1.3) + 10
    if p.get("price"):
        f_p, f_c = font("disp", 54), font("bold", 34)
        num = str(p["price"])
        wn, wc = f_p.getlength(num), f_c.getlength("₪")
        cw = wn + wc + 56
        d.rounded_rectangle((inner_r - cw, y + 4, inner_r, y + 74), 35, fill=YELLOW)
        d.text((inner_r - cw + 24, y + 43), "₪", font=f_c, fill=INK, anchor="lm")
        d.text((inner_r - cw + 28 + wc, y + 39), num, font=f_p, fill=INK, anchor="lm")
    for i in range(n):  # progress dots, just under the box
        cx = SAFE_CX + int((i - (n - 1) / 2) * 34)
        d.ellipse((cx - 8, y0 + box_h + 18, cx + 8, y0 + box_h + 34), fill=(255, 255, 255, 235 if i < idx else 90))
    return bg, tx


def scene_theme_end(images, n):
    bg = Image.new("RGB", (W, H), GREEN)
    ImageDraw.Draw(bg).ellipse((-380, H - 700, 560, H + 240), fill=tuple(min(255, c + 14) for c in GREEN))
    for i, im in enumerate(images[:3]):  # a fan of the products
        c = card(im, 330, 28).rotate((-9, 0, 9)[i], expand=True, resample=Image.BICUBIC)
        bg.paste(c, (int(SAFE_CX - c.width / 2 + (-230, 0, 230)[i]), SAFE_TOP + 40 + (50, 0, 50)[i]), c)
    tx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tx)
    f_h, f_s = font("disp", 78), font("text", 44)
    y = centered(d, wrap(f"כל ה־{n} עם הסבר בעברית", f_h, SAFE_R - SAFE_L - 40, 2), f_h, SAFE_TOP + 470, WHITE)
    y = centered(d, wrap("מחירים וקישורים באתר", f_s, SAFE_R - SAFE_L - 40, 1), f_s, y + 16, (215, 235, 226))
    y += 50
    d.rounded_rectangle((SAFE_L, y, SAFE_R, y + 120), 60, fill=YELLOW)
    draw_text(d, (SAFE_CX, y + 30), "עקבו לעוד מציאות כל יום", font("bold", 52), INK, anchor="ma")
    y += 170
    d.rounded_rectangle((SAFE_R - 170, y, SAFE_R, y + 80), 22, fill=WHITE)
    draw_text(d, (SAFE_R - 85, y + 8), "שווה", font("disp", 52), GREEN, anchor="ma")
    d.text((SAFE_L, y + 40), SITE, font=font("bold", 44), fill=WHITE, anchor="lm")
    return bg, tx


def theme_caption(article, items, hook=None):
    tags = ["#אליאקספרס", "#מציאות", "#שווה", "#קניותאונליין", "#" + CAT_TAGS.get(article.get("cat"), "מוצריםשווים")]
    n = len(items)
    title = re.sub(COUNT_RE, lambda m: m.group(1) + str(n), article["title"])
    lines = ([hook, title, ""] if hook and hook not in title else [title, ""])
    for i, p in enumerate(items, 1):
        lines.append(f"{i}. {p['title']}" + (f" – בערך ₪{p['price']}" if p.get("price") else ""))
    lines += ["", "📌 שמרו לפעם הבאה ועקבו לעוד מציאות כל יום", "כל המוצרים עם קישורים באתר zeshave.co.il", "", " ".join(tags)]
    return "\n".join(lines)


def make_theme_reel(article, items, cfg, tmp):
    pairs = [(p, fetch_image(p["img"])) for p in items]
    pairs = [(p, im) for p, im in pairs if im is not None][:5]
    if len(pairs) < 3:
        raise RuntimeError("not enough working images")
    items, images = [p for p, _ in pairs], [im for _, im in pairs]
    n = len(items)
    cover = scene_cover(images, article["title"], n)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{article['id']}.mp4"
    try:  # the animated version (tools/motion.py); the simpler one below if it fails
        sys.path.insert(0, str(Path(__file__).parent))
        import motion
        hook = motion.render(article, items, images, cover, out, tmp)
        cover.save(OUT / f"{article['id']}-cover.jpg", quality=92)
        (OUT / f"{article['id']}.txt").write_text(theme_caption(article, items, hook), "utf-8")
        return out
    except Exception as e:
        print("motion render failed, using the simple version:", e)
    empty = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    scenes = [((cover, empty), 0.8), (scene_theme_hook(images, article["title"], n), 2.4)]
    for i, (p, im) in enumerate(pairs, 1):
        scenes.append((scene_item(im, p, i, n), 3.1))
    scenes.append((scene_theme_end(images, n), 2.6))
    clips, durs = [], []
    for i, ((bg, tx), sec) in enumerate(scenes):
        c = tmp / f"s{i}.mp4"
        clip(bg, tx, sec, c, zoom_in=i % 2 == 0, tmp=tmp, still=i == 0)
        clips.append(c)
        durs.append(sec)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{article['id']}.mp4"
    join(clips, durs, out)
    cover.save(OUT / f"{article['id']}-cover.jpg", quality=92)
    (OUT / f"{article['id']}.txt").write_text(theme_caption(article, items), "utf-8")
    return out


# products that social networks tend to limit or remove (weapons, even toy ones; adult items)
RISKY = ("אקדח", "רובה", "סכין", "פגיון", "חרב", "תחמושת", "כדור רובה", "נשק", "gun", "pistol", "rifle", "knife", "blade",
         "sword", "ammo", "bullet", "taser", "צעצוע מבוגרים", "סקסי", "sexy", "lingerie", "הלבשה תחתונה", "vape", "סיגריה")


def safe_for_social(p):
    text = " ".join(str(p.get(k, "")) for k in ("title", "short", "title_en")).lower()
    return not any(w in text for w in RISKY)


def pick_themes(articles, products, n, done, max_days=4):
    """Newest articles (each is one problem / audience / niche) with at least 3 live products."""
    by_id = {p["id"]: p for p in products if not p.get("hidden") and p.get("img") and safe_for_social(p)}
    now = time.time() * 1000
    out = []
    for a in sorted(articles, key=lambda a: -a.get("created", 0)):
        if a["id"] in done or a.get("kind") == "guide" or now - a.get("created", 0) > max_days * 86400000:
            continue
        items = [by_id[i] for i in a.get("products") or [] if i in by_id][:5]
        if len(items) >= 3:
            out.append((a, items))
        if len(out) >= n:
            break
    return out


# ---------- video ----------
def ffmpeg(*args):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])


def clip(bg, tx, seconds, path, zoom_in=True, tmp=None, still=False):
    """One scene: the background slowly zooms, the text layer fades in on top and does not move."""
    b, t = tmp / (path.stem + "_bg.jpg"), tmp / (path.stem + "_tx.png")
    bg.resize((W * 2, H * 2), Image.BICUBIC).save(b, quality=92)  # a larger source keeps the slow zoom smooth
    tx.save(t)
    n = int(seconds * FPS)
    z = "1" if still else (f"1+0.07*on/{n}" if zoom_in else f"1.07-0.07*on/{n}")
    ffmpeg("-loop", "1", "-i", str(b), "-loop", "1", "-i", str(t), "-filter_complex",
           f"[0:v]zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS}[bg];"
           f"[1:v]format=rgba{'' if still else ',fade=t=in:st=0.15:d=0.35:alpha=1'}[tx];[bg][tx]overlay=0:0:shortest=1,format=yuv420p[v]",
           "-map", "[v]", "-t", f"{seconds}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(path))


def join(clips, durations, out, fade=0.35):
    inputs, chain, offset, last = [], "", 0.0, "0:v"
    for c in clips:
        inputs += ["-i", str(c)]
    for i in range(1, len(clips)):
        offset += durations[i - 1] - fade
        label = f"v{i}"
        trans = "slideleft" if i < len(clips) - 1 else "fade"
        chain += f"[{last}][{i}:v]xfade=transition={trans}:duration={fade}:offset={offset:.3f}[{label}];"
        last = label
    total = sum(durations) - fade * (len(clips) - 1)
    # a silent audio track: some apps handle video-only files badly
    ffmpeg(*inputs, "-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=stereo", "-filter_complex", chain.rstrip(";"),
           "-map", f"[{last}]", "-map", f"{len(clips)}:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-shortest", "-movflags", "+faststart", str(out))


def caption(p, cfg):
    tags = ["#אליאקספרס", "#מציאות", "#שווה", "#קניותאונליין", "#" + CAT_TAGS.get(p.get("cat"), "מוצריםשווים")]
    lines = [p["title"], "", p.get("short", "")]
    if p.get("price"):
        lines += ["", f"בערך ₪{p['price']}" + (f" · דירוג {p['rating']:g}%" if p.get("rating") else "")]
    lines += ["", "📌 שמרו לפעם הבאה ועקבו לעוד מציאות כל יום", "המוצר עם קישור באתר zeshave.co.il", "", " ".join(tags)]
    return "\n".join(lines).strip()


def make_reel(p, gallery, cfg, tmp):
    images = [im for im in (fetch_image(u) for u in gallery) if im is not None]
    if not images:
        raise RuntimeError("no usable images")
    while len(images) < 4:
        images.append(images[len(images) % max(1, len(images))])
    pros = [str(x) for x in (p.get("pros") or []) if str(x).strip()][:3]
    if len(pros) < 3:
        pros += [s.split(":", 1)[-1].strip() for s in (p.get("specs") or [])][: 3 - len(pros)]
    hook = HOOKS[int(hashlib.md5(p["id"].encode()).hexdigest(), 16) % len(HOOKS)]
    scenes = [(scene_hook(images[0], p, hook), 3.2)]
    for i, text in enumerate(pros[:3]):
        scenes.append((scene_point(images[1 + i % (len(images) - 1)], text, i + 1), 2.6))
    scenes.append((scene_end(images[0], p), 3.4))
    clips, durs = [], []
    for i, ((bg, tx), sec) in enumerate(scenes):
        c = tmp / f"s{i}.mp4"
        clip(bg, tx, sec, c, zoom_in=i % 2 == 0, tmp=tmp)
        clips.append(c)
        durs.append(sec)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{p['id']}.mp4"
    join(clips, durs, out)
    (OUT / f"{p['id']}.txt").write_text(caption(p, cfg), "utf-8")
    return out


# ---------- choosing products and sending ----------
def gallery_for(products):
    """Main image plus up to 3 gallery images per product, from the AliExpress API (if keys are present)."""
    out = {p["id"]: [p["img"]] for p in products}
    try:
        sys.path.insert(0, str(ROOT / "agent"))
        from ali import Ali
        ali = Ali()
        for r in ali.details([p["ali_id"] for p in products if p.get("ali_id")]):
            pid = "ae-" + str(r.get("product_id"))
            small = (r.get("product_small_image_urls") or {}).get("string") or []
            if pid in out:
                out[pid] += [u for u in small if u and u not in out[pid]][:3]
    except Exception as e:
        print("gallery images unavailable:", e)
    return out


def pick(products, n, done):
    now = time.time() * 1000
    pool = [p for p in products if not p.get("hidden") and p.get("img") and p.get("pros") and p["id"] not in done and safe_for_social(p)
            and now - p.get("created", 0) < 3 * 86400000]
    pool.sort(key=lambda p: ((p.get("orders") or 0) ** 0.5 * (p.get("rating") or 90) / 100), reverse=True)
    out, cats = [], set()
    for p in pool:  # different departments in the same run
        if p.get("cat") not in cats:
            out.append(p)
            cats.add(p.get("cat"))
        if len(out) >= n:
            break
    return out


def send_telegram(path, text, chat):
    token = os.environ.get("TELEGRAM_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not (token and chat):
        print("telegram: no token or chat for reels")
        return False
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in (("chat_id", str(chat)), ("caption", text[:1000]), ("supports_streaming", "true")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="video"; filename="{path.name}"\r\nContent-Type: video/mp4\r\n\r\n'.encode()
                 + path.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendVideo", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    for attempt in range(3):  # big videos sometimes time out: try again
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.loads(r.read()).get("ok", False)
        except Exception as e:
            print("telegram send failed:", e)
            time.sleep(10)
    return False


def send_text(text, chat):
    token = os.environ.get("TELEGRAM_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not (token and chat):
        return False
    body = urllib.parse.urlencode({"chat_id": str(chat), "text": text[:4000]}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=body, timeout=30) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception as e:
        print("telegram text failed:", e)
        return False


def find_private_chat():
    """The private chat of whoever last sent /start (or anything) to the bot."""
    token = os.environ.get("TELEGRAM_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        return None
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates?limit=50", timeout=30) as r:
            ups = json.loads(r.read()).get("result", [])
        chats = [u["message"]["chat"]["id"] for u in ups if u.get("message", {}).get("chat", {}).get("type") == "private"]
        return chats[-1] if chats else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pick", type=int, default=0)
    ap.add_argument("--ids", default="")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--single", action="store_true", help="one product per video instead of themed videos")
    ap.add_argument("--articles", default="", help="make themed videos for these article ids (comma separated)")
    a = ap.parse_args()
    if not features.check("raqm"):
        print("WARNING: Pillow has no libraqm – Hebrew text would render backwards. Install libraqm0.")
        sys.exit(1)
    cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
    products = json.loads((ROOT / "data/products.json").read_text("utf-8"))
    state_f = ROOT / "data/state.json"
    state = json.loads(state_f.read_text("utf-8")) if state_f.exists() else {}
    done = set(state.get("reels_done", []))
    articles = json.loads((ROOT / "data/articles.json").read_text("utf-8"))
    count = a.pick or cfg.get("reels_per_run", 2)
    chat = os.environ.get("TELEGRAM_REELS_CHAT") or state.get("reels_chat") or (find_private_chat() if a.send else None)
    if a.send and chat and not state.get("reels_chat") and not os.environ.get("TELEGRAM_REELS_CHAT"):
        state["reels_chat"] = chat
    made = []
    # themed videos: several products around one problem / audience / niche (from the agent's articles)
    themes = [] if (a.ids or a.single) else pick_themes(articles, products, count, done)
    if a.articles:
        want = a.articles.split(",")
        themes = [t for t in pick_themes([x for x in articles if x["id"] in want], products, len(want), set(), max_days=10000)]
        count = len(themes)
    for art, items in themes:
        tmp = Path(tempfile.mkdtemp(prefix="reel-"))
        try:
            out = make_theme_reel(art, items, cfg, tmp)
            made.append(art["id"])
            print("made", out, f"{out.stat().st_size // 1024} KB")
            if a.send:
                print("sent to telegram:", send_telegram(out, (OUT / f"{art['id']}.txt").read_text("utf-8"), chat))
        except Exception as e:
            print("reel failed for", art["id"], e)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    left = count - len(made)
    if a.ids:
        want = set(a.ids.split(","))
        chosen = [p for p in products if p["id"] in want]
    else:
        chosen = pick(products, left, done) if left > 0 else []
    gal = gallery_for(chosen) if chosen else {}
    if not chosen and not made:
        print("nothing to make")
        return
    for p in chosen:
        tmp = Path(tempfile.mkdtemp(prefix="reel-"))
        try:
            out = make_reel(p, gal[p["id"]], cfg, tmp)
            made.append(p["id"])
            print("made", out, f"{out.stat().st_size // 1024} KB")
            if a.send:
                ok = send_telegram(out, (OUT / f"{p['id']}.txt").read_text("utf-8"), chat)
                print("sent to telegram:", ok)
        except Exception as e:
            print("reel failed for", p["id"], e)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    if made and not a.ids:
        state["reels_done"] = (list(done) + made)[-300:]
        state_f.write_text(json.dumps(state, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
