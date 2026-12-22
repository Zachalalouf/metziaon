"""Animated themed videos: every element moves in on its own beat, with sound effects.

Frame by frame with Pillow (30 fps), piped into ffmpeg. Text is on screen from the very first frame
(people decide in under a second whether to keep watching), products fly in, prices pop, and a short
whoosh / pop marks every beat. Everything that matters stays inside the TikTok / Reels safe area.
"""
import json
import math
import os
import random
import struct
import subprocess
import urllib.request
import wave

from PIL import Image, ImageDraw, ImageFilter

import reels as R

W, H, FPS = R.W, R.H, R.FPS
GREEN, GREEN_D, YELLOW, INK, WHITE = R.GREEN, R.GREEN_D, R.YELLOW, R.INK, R.WHITE
SAFE_TOP, SAFE_BOTTOM, SAFE_L, SAFE_R, SAFE_CX = R.SAFE_TOP, R.SAFE_BOTTOM, R.SAFE_L, R.SAFE_R, R.SAFE_CX
SR = 44100


# ---------- easing ----------
def clamp(x):
    return max(0.0, min(1.0, x))


def out_cubic(t):
    t = clamp(t)
    return 1 - (1 - t) ** 3


def out_back(t, s=1.9):
    t = clamp(t) - 1
    return 1 + (s + 1) * t ** 3 + s * t ** 2


def prog(t, start, dur):
    return clamp((t - start) / dur)


# ---------- sprites ----------
def put(frame, spr, cx, cy, scale=1.0, alpha=1.0):
    if scale <= 0.02 or alpha <= 0.02:
        return
    im = spr
    if abs(scale - 1) > 0.005:
        im = spr.resize((max(1, int(spr.width * scale)), max(1, int(spr.height * scale))), Image.BILINEAR)
    if alpha < 0.99:
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    frame.paste(im, (int(cx - im.width / 2), int(cy - im.height / 2)), im)


def shadowed(im, radius=34, blur=20, off=18, strength=110):
    """A rounded RGBA sprite with a soft shadow baked in (the sprite grows by 2*pad)."""
    pad = blur * 2
    out = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((pad, pad + off, pad + im.width, pad + im.height + off), radius, fill=(0, 0, 0, strength))
    out = Image.alpha_composite(out, sh.filter(ImageFilter.GaussianBlur(blur)))
    out.paste(im, (pad, pad), im)
    return out


def product_card(im, max_w, max_h, pad=34, radius=34):
    ph = R.contain(im, max_w - 2 * pad, max_h - 2 * pad)
    c = Image.new("RGB", (ph.width + 2 * pad, ph.height + 2 * pad), WHITE)
    c.paste(ph, (pad, pad))
    return shadowed(R.rounded(c, radius), radius)


def square_card(im, size, radius=30):
    return shadowed(R.card(im, size, radius), radius, blur=14, off=12, strength=100)


def text_sprite(lines, f, fill, width, gap=1.12, shadow=None, align="center"):
    lh = int(f.size * gap)
    im = Image.new("RGBA", (int(width), lh * len(lines) + int(f.size * 0.45)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, line in enumerate(lines):
        x, anchor = (im.width // 2, "ma") if align == "center" else (im.width - 4, "ra")
        R.draw_text(d, (x, i * lh), line, f, fill, shadow, anchor=anchor)
    return im


def pill(text, f, fill, color, pad_x=44, h=None):
    h = h or int(f.size * 1.9)
    w = int(R.tlen(text, f) + 2 * pad_x)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=fill)
    R.draw_text(d, (w // 2, h // 2), text, f, color, anchor="mm")
    return im


def circle(text, size, fill, f, color):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=fill)
    d.text((size // 2, size // 2 + 2), text, font=f, fill=color, anchor="mm")
    return shadowed(im, size // 2, blur=10, off=8, strength=90)


def price_sprite(price, size=118):
    im = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    R.price_tag(ImageDraw.Draw(im), size, size, price, size=size)
    return shadowed(im, size, blur=12, off=10, strength=100)


def green_bg(seed=0):
    bg = Image.new("RGB", (W + 120, H + 120), GREEN)
    d = ImageDraw.Draw(bg)
    rnd = random.Random(seed)
    for _ in range(3):
        r = rnd.randint(380, 620)
        x, y = rnd.randint(-200, W + 200), rnd.randint(-200, H + 200)
        d.ellipse((x - r, y - r, x + r, y + r), fill=tuple(min(255, c + 13) for c in GREEN))
    return bg


def photo_bg(im):
    bg = R.cover(im, (W + 120) // 4, (H + 120) // 4).filter(ImageFilter.GaussianBlur(9)).resize((W + 120, H + 120), Image.BILINEAR)
    return Image.blend(bg, Image.new("RGB", bg.size, GREEN_D), 0.5)


def pan(bg, t, dur, dx=1, dy=1):
    """A slow camera drift over a slightly larger background (a crop, no resizing per frame)."""
    k = t / dur
    x = int(60 + dx * (k - 0.5) * 100)
    y = int(60 + dy * (k - 0.5) * 100)
    return bg.crop((x, y, x + W, y + H))


# ---------- the hook line ----------
def hook_text(article, items):
    """The opening line. A manual one from data/hooks.json wins; otherwise Claude writes several options and picks
    the clearest (one small call); otherwise the article title."""
    main, _ = R.split_title(article["title"])
    try:
        manual = json.loads((R.ROOT / "data" / "hooks.json").read_text("utf-8")).get(article["id"])
        if manual:
            return manual
    except Exception:
        pass
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return main
    names = "\n".join(f"- {p['title']}" for p in items)
    prompt = f"""אתה קופירייטר ישראלי שכותב לטיקטוק. כתוב שורת פתיחה לסרטון קצר שמציג את המוצרים האלה.
נושא: {article['title']}
המוצרים:
{names}

השורה מופיעה על המסך בשנייה הראשונה, לפני שהצופה יודע משהו על הסרטון. לכן:
- עברית מדוברת וטבעית, כמו שישראלי אומר לחבר. לא תרגום, לא שפה של פרסומת.
- משפט שלם וברור לגמרי בלי שום הקשר: מי שגולל מבין מיד על מה הסרטון ולמי הוא מיועד.
- נוגע בבעיה או ברצון מוכר של הצופה (בלגן, חוסר מקום, חיסכון, ילדים משועממים).
- 3 עד 7 מילים. בלי אימוג'י, בלי מספרים, בלי מירכאות, בלי הבטחות שקריות.

טובות: "אין לכם מקום לכלום בבית?", "הילדים משתעממים בנסיעות?", "עברתם דירה? תתחילו מזה", "המטבח שלכם קטן מדי?"
גרועות (לא ברורות בלי הקשר או לא טבעיות): "הבית נראה אחרי הביקור?", "פתרונות חכמים לחיים", "המוצר שישנה לכם הכל".

כתוב 6 אפשרויות, כל אחת בשורה. אחר כך, בשורה האחרונה, כתוב "נבחרה: " ואת הברורה והטבעית ביותר."""
    body = json.dumps({"model": "claude-sonnet-5-5", "max_tokens": 400, "output_config": {"effort": "low"},
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = "".join(c.get("text", "") for c in json.loads(r.read())["content"] if c.get("type") == "text")
        line = [l for l in out.splitlines() if "נבחרה" in l][-1]
        text = line.split(":", 1)[1].strip().strip('"\'״׳ .-')
        if 2 <= len(text.split()) <= 9 and len(text) <= 48:
            return text
    except Exception as e:
        print("hook line failed:", e)
    return main


# ---------- scenes: each returns (duration, draw(t) -> frame, sound cues) ----------
def scene_hook(hook, images, n, dur=2.5):
    bg = green_bg(1)
    f = None
    for size in (112, 100, 90, 80):
        f = R.font("disp", size)
        lines = R.wrap(hook, f, SAFE_R - SAFE_L, 3)
        if len(lines) <= 2 or size == 80:
            break
    title = text_sprite(lines, f, WHITE, SAFE_R - SAFE_L + 40, gap=1.08, shadow=(0, 0, 0, 100))
    tag = pill(f"{n} מוצרים ששווה להכיר", R.font("bold", 46), YELLOW, INK)
    ty = SAFE_TOP + 30
    tag_y = ty + title.height + 40
    grid_top = tag_y + tag.height // 2 + 50
    gap = 26
    k = min(len(images), 6)
    cols = 2 if k <= 4 else 3
    rows = (k + cols - 1) // cols
    cell = min(420, (SAFE_BOTTOM - grid_top - 40 - gap * (rows - 1)) // rows, (SAFE_R - SAFE_L - gap * (cols - 1)) // cols)
    cards = [square_card(im, cell) for im in images[:k]]
    centers = []
    for i in range(k):  # right to left, rows centered (a short last row sits in the middle)
        r, c = divmod(i, cols)
        in_row = min(cols, k - r * cols)
        x = SAFE_CX + ((in_row - 1) / 2 - c) * (cell + gap)
        centers.append((x, grid_top + cell / 2 + r * (cell + gap)))

    def draw(t):
        fr = pan(bg, t, dur, 1, 0)
        s = 1 + 0.10 * (1 - out_cubic(prog(t, 0, 0.35)))  # text is readable at frame 0, settles with a small punch
        put(fr, title, SAFE_CX, ty + title.height / 2, s)
        k = out_back(prog(t, 0.20, 0.35))
        put(fr, tag, SAFE_CX, tag_y, k)
        for i, (c, (cx, cy)) in enumerate(zip(cards, centers)):
            k = prog(t, i * 0.06, 0.32)
            put(fr, c, cx, cy + (1 - out_back(k, 1.4)) * 500, 1, clamp(0.35 + k * 3))
        return fr
    cues = [(0.0, "whoosh"), (0.20, "pop")] + [(i * 0.06 + 0.2, "tick") for i in range(len(cards))]
    return dur, draw, cues


def scene_product(im, p, idx, n):
    dur = 3.1
    bg = photo_bg(im)
    box_w = SAFE_R - SAFE_L
    f_t, f_r = R.font("bold", 56), R.font("text", 42)
    t_lines = R.wrap(p["title"], f_t, box_w - 80, 2)
    reason = next((str(x) for x in (p.get("pros") or []) if str(x).strip()), p.get("short", ""))
    r_lines = R.wrap(reason, f_r, box_w - 140, 1) if reason else []
    lh_t, lh_r = int(f_t.size * 1.2), int(f_r.size * 1.3)
    box_h = 50 + lh_t * len(t_lines) + (lh_r + 14 if r_lines else 0) + 30
    box = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(box)
    d.rounded_rectangle((0, 0, box_w - 1, box_h - 1), 36, fill=WHITE)
    y = R.block(d, t_lines, f_t, box_w - 40, 26, INK, gap=1.2)
    if r_lines:
        R.check_icon(d, box_w - 78, y + 14, 34, GREEN)
        R.block(d, r_lines, f_r, box_w - 92, y + 4, (70, 90, 82), gap=1.3)
    box = shadowed(box, 36, blur=16, off=12, strength=90)
    box_cy = SAFE_BOTTOM - 70 - (box.height - 32) / 2
    card_max_h = int(box_cy - (box.height - 32) / 2 - 50 - (SAFE_TOP + 10))
    card = product_card(im, box_w, min(card_max_h, 800))
    card_cy = SAFE_TOP + 10 + card.height / 2 - 40
    card_l = SAFE_CX - (card.width - 80) / 2
    card_b = card_cy + (card.height - 80) / 2
    num = circle(str(idx), 132, YELLOW, R.font("disp", 90), INK)
    price = price_sprite(p["price"]) if p.get("price") else None
    dots = Image.new("RGBA", (n * 34, 20), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    for i in range(n):
        dd.ellipse((i * 34 + 9, 2, i * 34 + 25, 18), fill=(255, 255, 255, 240 if n - 1 - i < idx else 90))
    direction = 1 if idx % 2 else -1

    def draw(t):
        fr = pan(bg, t, dur, direction, 1)
        k = out_back(prog(t, 0, 0.42), 1.3)
        float_y = math.sin(t * 2.2) * 6 if t > 0.5 else 0
        put(fr, card, SAFE_CX + (1 - k) * 1000 * direction, card_cy + float_y)
        put(fr, num, card_l + 30, SAFE_TOP + 30 + float_y, out_back(prog(t, 0.28, 0.3)))
        kb = out_cubic(prog(t, 0.30, 0.35))
        put(fr, box, SAFE_CX, box_cy + (1 - kb) * 160, 1, kb)
        if price:
            kp = prog(t, 0.75, 0.38)
            put(fr, price, card_l + 70, card_b - 30 + float_y, out_back(kp, 2.6), clamp(kp * 4))
        put(fr, dots, SAFE_CX, SAFE_BOTTOM - 40, 1, kb)
        return fr
    cues = [(0.0, "whoosh"), (0.28, "tick")] + ([(0.80, "pop")] if price else [])
    return dur, draw, cues


def scene_end(images, n):
    dur = 2.8
    bg = green_bg(7)
    fan = [square_card(im, 330).rotate((-10, 0, 10)[i], expand=True, resample=Image.BICUBIC) for i, im in enumerate(images[:3])]
    f_h = R.font("disp", 80)
    head = text_sprite(R.wrap(f"כל ה־{n} עם הסבר בעברית", f_h, SAFE_R - SAFE_L, 2), f_h, WHITE, SAFE_R - SAFE_L + 40, shadow=(0, 0, 0, 90))
    sub = text_sprite(["מחירים וקישורים באתר"], R.font("text", 46), (215, 235, 226), SAFE_R - SAFE_L)
    cta = pill("עקבו לעוד מציאות כל יום", R.font("bold", 54), YELLOW, INK, h=124)
    if cta.width > SAFE_R - SAFE_L:
        cta = pill("עקבו לעוד מציאות", R.font("bold", 54), YELLOW, INK, h=124)
    site = pill(R.SITE, R.font("bold", 50), WHITE, GREEN, h=96)
    fan_y = SAFE_TOP + 210
    head_y = fan_y + 260 + head.height / 2
    sub_y = head_y + head.height / 2 + 30
    cta_y = sub_y + sub.height + 90
    site_y = cta_y + 150

    def draw(t):
        fr = pan(bg, t, dur, -1, 1)
        for i, c in enumerate(fan):
            k = prog(t, i * 0.06 - 0.06, 0.34)
            put(fr, c, SAFE_CX + (-230, 0, 230)[i], fan_y + (50, 0, 50)[i] + (1 - out_back(k, 1.5)) * -500, 1, clamp(k * 3))
        put(fr, head, SAFE_CX, head_y, out_back(prog(t, 0.12, 0.32)))
        put(fr, sub, SAFE_CX, sub_y + sub.height / 2, 1, prog(t, 0.45, 0.3))
        pulse = 1 + 0.045 * math.sin(max(0, t - 0.9) * 7) if t > 0.9 else out_back(prog(t, 0.55, 0.35))
        put(fr, cta, SAFE_CX, cta_y, pulse)
        put(fr, site, SAFE_CX, site_y, 1, prog(t, 0.8, 0.3))
        return fr
    return dur, draw, [(0.0, "whoosh"), (0.25, "pop"), (0.55, "tick")]


# ---------- sound effects (made here: no licensed audio) ----------
def sfx(kind):
    rnd = random.Random(kind)
    if kind == "whoosh":
        n = int(SR * 0.32)
        out, lp = [], 0.0
        for i in range(n):
            k = i / n
            lp += (rnd.uniform(-1, 1) - lp) * (0.05 + 0.25 * k)  # noise that opens up
            out.append(lp * math.sin(math.pi * k) ** 1.5 * 0.55)
        return out
    if kind == "pop":
        n = int(SR * 0.09)
        return [math.sin(2 * math.pi * (900 * (1 - i / n) + 280) * i / SR) * (1 - i / n) ** 2 * 0.45 for i in range(n)]
    n = int(SR * 0.04)  # tick
    return [math.sin(2 * math.pi * 1700 * i / SR) * (1 - i / n) ** 3 * 0.22 for i in range(n)]


def write_audio(cues, total, path):
    buf = [0.0] * int(SR * total + SR)
    cache = {}
    for t, kind in cues:
        s = cache.setdefault(kind, sfx(kind))
        o = int(t * SR)
        for i, v in enumerate(s):
            if o + i < len(buf):
                buf[o + i] += v
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        frames = bytearray()
        for v in buf[:int(SR * total)]:
            x = int(max(-1, min(1, v)) * 32000)
            frames += struct.pack("<hh", x, x)
        w.writeframes(bytes(frames))


# ---------- render ----------
def render(article, items, images, cover_img, out, tmp):
    n = len(items)
    hook = hook_text(article, items)
    scenes = [scene_hook(hook, images, n)]
    scenes += [scene_product(im, p, i, n) for i, (p, im) in enumerate(zip(items, images), 1)]
    scenes.append(scene_end(images, n))
    cover_dur = 0.5  # the cover is the last frame: pick it as the cover in TikTok
    total = sum(s[0] for s in scenes) + cover_dur
    cues, t0 = [], 0.0
    for dur, _, c in scenes:
        cues += [(t0 + t, k) for t, k in c]
        t0 += dur
    cues.append((t0, "whoosh"))
    wav = tmp / "sfx.wav"
    write_audio(cues, total, wav)
    proc = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast",
                             "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest",
                             "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    for dur, draw, _ in scenes:
        for i in range(int(round(dur * FPS))):
            proc.stdin.write(draw(i / FPS).convert("RGB").tobytes())
    cov = cover_img.convert("RGB").tobytes()
    for _ in range(int(cover_dur * FPS)):
        proc.stdin.write(cov)
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError("ffmpeg failed")
    return hook
