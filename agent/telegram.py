"""Posts to the site's Telegram channel through a bot (standard library only).

Needs two secrets: TELEGRAM_BOT_TOKEN (from @BotFather) and TELEGRAM_CHAT (the channel, e.g. @shave_deals).
The bot must be an admin of the channel with permission to post. Without the secrets, nothing is sent.
"""
import json
import os
import time
import urllib.error
import urllib.request
from html import escape


class Telegram:
    def __init__(self, site_url, dry=False):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat = os.environ.get("TELEGRAM_CHAT", "")
        self.site = site_url.rstrip("/")
        self.dry = dry
        self.sent = 0
        self.errors = []

    @property
    def on(self):
        return self.dry or bool(self.token and self.chat)

    def _api(self, method, payload):
        if self.dry:
            print("  [telegram dry]", method, json.dumps(payload, ensure_ascii=False)[:160])
            self.sent += 1
            return True
        req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/{method}",
                                     data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    ok = json.loads(r.read()).get("ok", False)
                self.sent += ok
                time.sleep(3.5)  # stay well under Telegram's posting limits
                return ok
            except urllib.error.HTTPError as e:
                body = e.read(300).decode("utf-8", "replace")
                if e.code == 429:  # told to slow down
                    try:
                        wait = json.loads(body)["parameters"]["retry_after"]
                    except Exception:
                        wait = 10
                    time.sleep(wait + 1)
                    continue
                self.errors.append(f"{method} {e.code}: {body[:160]}")
                return False
            except Exception as e:
                self.errors.append(f"{method}: {e!r}"[:200])
                time.sleep(5)
        return False

    def product(self, p, headline=""):
        """One product post: photo, name, price, rating, coupon, and two buttons."""
        stars = f"★ {p['rating']:.0f}%" if p.get("rating") else ""
        orders = f"{p['orders']:,} הזמנות" if p.get("orders") else ""
        meta = " · ".join(x for x in (stars, orders) if x)
        lines = []
        if headline:
            lines.append(f"<b>{escape(headline)}</b>")
        lines.append(f"<b>{escape(p['title'])}</b>")
        if p.get("price"):
            lines.append(f"💰 ₪{int(p['price'])}" + (f"  <s>₪{int(p['was'])}</s>" if p.get("was") else "") + (f"  |  {meta}" if meta else ""))
        if p.get("short"):
            lines.append(escape(p["short"]))
        c = p.get("coupon") or {}
        if c.get("code"):
            lines.append(f"🎟 קופון: <code>{escape(c['code'])}</code> ({escape(str(c.get('value', '')))} הנחה)")
        lines.append("<i>קישור שותפים</i>")
        buttons = [[{"text": "לפרטים באתר", "url": f"{self.site}/p/{p['id']}?utm_source=telegram"}]]
        if str(p.get("url", "")).startswith("https://"):
            buttons[0].append({"text": "לרכישה", "url": p["url"]})
        return self._api("sendPhoto", {"chat_id": self.chat, "photo": p["img"], "caption": "\n".join(lines)[:1000],
                                       "parse_mode": "HTML", "reply_markup": {"inline_keyboard": buttons}})

    def article(self, a, image=""):
        """An article post: photo of a product from the article when there is one, title, excerpt and a button."""
        text = f"📖 <b>{escape(a['title'])}</b>\n{escape(a.get('excerpt', ''))}"
        buttons = {"inline_keyboard": [[{"text": "לקריאה באתר", "url": f"{self.site}/a/{a['id']}?utm_source=telegram"}]]}
        if image:
            return self._api("sendPhoto", {"chat_id": self.chat, "photo": image, "caption": text[:1000],
                                           "parse_mode": "HTML", "reply_markup": buttons})
        return self._api("sendMessage", {"chat_id": self.chat, "text": text, "parse_mode": "HTML",
                                         "link_preview_options": {"is_disabled": True}, "reply_markup": buttons})
