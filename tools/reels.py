"""Short vertical videos (TikTok / Instagram Reels / Shorts) for products on the site.

No Claude tokens: everything comes from the product data the agent already wrote.
Each video is about 14 seconds, 1080x1920, H.264, with no music (add a trending sound in the app).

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
import shutil
import subprocess
import sys
import tempfile
import time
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


def font(kind, size):
    key = (kind, size)
    if key in _fonts:
        return _fonts[key]
    cache = Path(tempfile.gettempdir()) / "zs-fonts"
    cache.mkdir(exist_ok=True)
    path = cache / Path(FONT_URLS[kind]).name
    if not path.exists() or path.stat().st_size < 10000:
        try:
            req = urllib.request.Request(FONT_URLS[kind], headers={"User-Agent": UA})
            path.write_bytes(urllib.request.urlopen(req, timeout=30).read())
        except Exception:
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


def background(im, top=0.19, max_h=0.62):
    """Product photo in front of a blurred, darkened copy of itself: fills 9:16 without cropping the product."""
    bg = cover(im, W // 4, H // 4).filter(ImageFilter.GaussianBlur(10)).resize((W, H), Image.BILINEAR)
    bg = Image.blend(bg, Image.new("RGB", (W, H), GREEN_D), 0.45)
    fg = contain(im, W - 80, int(H * max_h))
    card = rounded(fg, 36)
    shadow = Image.new("RGBA", (card.width + 80, card.height + 80), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((40, 50, card.width + 40, card.height + 50), 36, fill=(0, 0, 0, 120))
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    top = int(H * top)
    bg.paste(shadow, ((W - shadow.width) // 2, top - 40), shadow)
    bg.paste(card, ((W - card.width) // 2, top), card)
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
    bg = background(im, top=0.29, max_h=0.56)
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
        price_tag(d, 230, H - 380, p["price"])
    return bg, tx


def scene_point(im, text, idx):
    bg = background(im)
    tx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tx.paste(Image.new("RGBA", (W, 640), (*GREEN_D, 255)), (0, H - 640), gradient(640, 0, 240))
    d = ImageDraw.Draw(tx)
    f = font("bold", 66)
    lines = wrap(text, f, W - 300, 2)
    lh = int(f.size * 1.25)
    box_h = 70 + lh * len(lines)
    y0 = H - 260 - box_h
    d.rounded_rectangle((60, y0, W - 60, y0 + box_h), 40, fill=WHITE)
    d.ellipse((W - 190, y0 + box_h // 2 - 50, W - 90, y0 + box_h // 2 + 50), fill=GREEN)
    check_icon(d, W - 168, y0 + box_h // 2 - 26, 56, WHITE)
    block(d, lines, f, W - 220, y0 + 34, INK, gap=1.25)
    for i in range(3):  # progress dots
        cx = W // 2 + (i - 1) * 34
        d.ellipse((cx - 8, H - 172, cx + 8, H - 156), fill=(255, 255, 255, 235 if i < idx else 90))
    return bg, tx


def scene_end(im, p):
    bg = Image.new("RGB", (W, H), GREEN)
    d0 = ImageDraw.Draw(bg)
    for r, a in ((900, 18), (650, 14)):
        d0.ellipse((W - r // 2, -r // 2, W + r // 2, r // 2), fill=tuple(min(255, c + a) for c in GREEN))
    card = Image.new("RGB", (W - 200, int((W - 200) * 0.9)), WHITE)
    ph = contain(im, card.width - 60, card.height - 60)
    card.paste(ph, ((card.width - ph.width) // 2, (card.height - ph.height) // 2))
    card = rounded(card, 44)
    bg.paste(card, (100, 170), card)
    tx = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tx)
    y = 170 + card.height + 110
    y = block(d, wrap(p["title"], font("disp", 70), W - 160, 2), font("disp", 70), W - 80, y, WHITE)
    stats = []
    if p.get("rating"):
        stats.append(f"דירוג {p['rating']:g}%")
    if p.get("orders"):
        stats.append(f"{p['orders']:,} הזמנות")
    if stats:
        draw_text(d, (W - 80, y + 14), " · ".join(stats), font("text", 42), (215, 235, 226))
    if p.get("price"):
        price_tag(d, 215, 170 + card.height - 50, p["price"], size=124)
    f_cta = font("bold", 56)
    d.rounded_rectangle((80, H - 330, W - 80, H - 200), 65, fill=YELLOW)
    draw_text(d, (W // 2, H - 300), "הקישור בביו", f_cta, INK, anchor="ma")
    f_logo, f_site = font("disp", 52), font("text", 40)
    d.rounded_rectangle((W - 80 - 170, H - 150, W - 80, H - 70), 22, fill=WHITE)
    draw_text(d, (W - 80 - 85, H - 142), "שווה", f_logo, GREEN, anchor="ma")
    d.text((80, H - 110), SITE, font=f_site, fill=WHITE, anchor="lm")
    return bg, tx


# ---------- video ----------
def ffmpeg(*args):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])


def clip(bg, tx, seconds, path, zoom_in=True, tmp=None):
    """One scene: the background slowly zooms, the text layer fades in on top and does not move."""
    b, t = tmp / (path.stem + "_bg.jpg"), tmp / (path.stem + "_tx.png")
    bg.resize((W * 2, H * 2), Image.BICUBIC).save(b, quality=92)  # a larger source keeps the slow zoom smooth
    tx.save(t)
    n = int(seconds * FPS)
    z = f"1+0.07*on/{n}" if zoom_in else f"1.07-0.07*on/{n}"
    ffmpeg("-loop", "1", "-i", str(b), "-loop", "1", "-i", str(t), "-filter_complex",
           f"[0:v]zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS}[bg];"
           f"[1:v]format=rgba,fade=t=in:st=0.15:d=0.35:alpha=1[tx];[bg][tx]overlay=0:0:shortest=1,format=yuv420p[v]",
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
    lines += ["", "הקישור בביו, ועוד מציאות כל יום בערוץ הטלגרם", "", " ".join(tags)]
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
    pool = [p for p in products if not p.get("hidden") and p.get("img") and p.get("pros") and p["id"] not in done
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
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception as e:
        print("telegram send failed:", e)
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
    a = ap.parse_args()
    if not features.check("raqm"):
        print("WARNING: Pillow has no libraqm – Hebrew text would render backwards. Install libraqm0.")
        sys.exit(1)
    cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
    products = json.loads((ROOT / "data/products.json").read_text("utf-8"))
    state_f = ROOT / "data/state.json"
    state = json.loads(state_f.read_text("utf-8")) if state_f.exists() else {}
    done = set(state.get("reels_done", []))
    if a.ids:
        want = set(a.ids.split(","))
        chosen = [p for p in products if p["id"] in want]
    else:
        chosen = pick(products, a.pick or cfg.get("reels_per_run", 2), done)
    if not chosen:
        print("no products for reels")
        return
    gal = gallery_for(chosen)
    chat = os.environ.get("TELEGRAM_REELS_CHAT") or state.get("reels_chat") or (find_private_chat() if a.send else None)
    if a.send and chat and not state.get("reels_chat") and not os.environ.get("TELEGRAM_REELS_CHAT"):
        state["reels_chat"] = chat
    made = []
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
