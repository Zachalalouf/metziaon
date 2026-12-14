"""Hebrew content writer using the Claude API (standard library only).

Token budget per run (2 runs a day). Product pages and articles go out as Message Batches (half price):
  1 call  plan the run's 3 articles (fast model, ~1k tokens)
  10 calls pick 5 products per category AND write their pages, in one batch each (fast model)
  3 calls write the articles (main model)
  + rarely: fresh search keywords for a category that ran out (fast model)
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

API = "https://api.anthropic.com/v1/messages"

SYSTEM = """אתה עורך באתר המלצות בעברית בשם {site}, שמפנה למוצרים באליאקספרס בקישורי שותפים.
- עברית טבעית, חמה וברורה, לקונים ישראלים שלא תמיד מנוסים בקנייה מחו"ל.
- לא ממציאים עובדות, מידות, חומרים או ביקורות. רק מה שבנתונים או ברור מהכותרת. לא ידוע – משמיטים.
- לא כותבים שבדקנו או ניסינו את המוצר. לא מבטיחים זמני משלוח או מחירים.
- מחזירים JSON תקין בלבד, בלי טקסט נוסף."""


class Writer:
    def __init__(self, cfg, api_key=None, dry=False):
        self.site, self.dry = cfg["site_name"], dry
        self.main = cfg.get("claude_model", "claude-sonnet-5-5")
        self.fast = cfg.get("claude_model_fast", "claude-haiku-5-5")
        self.key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.usage = {"calls": 0, "input": 0, "output": 0}
        self.last_bad = None
        self.batch_wait = float(cfg.get("batch_wait_minutes", 45))
        if not dry and not self.key:
            raise RuntimeError("Missing ANTHROPIC_API_KEY")

    def _params(self, prompt, max_tokens, fast):
        req_body = {"model": self.fast if fast else self.main, "max_tokens": max_tokens,
                    "system": SYSTEM.format(site=self.site),
                    "messages": [{"role": "user", "content": prompt}]}
        # newer models think by default, and thinking tokens are billed as output. Writing here needs little of it:
        # the fast model runs without thinking, the main model with low effort.
        if fast:
            req_body["thinking"] = {"type": "disabled"}
        else:
            req_body["output_config"] = {"effort": "low"}
        return req_body

    def _http(self, method, url, payload=None, timeout=120):
        req = urllib.request.Request(url, data=json.dumps(payload).encode() if payload is not None else None, method=method,
                                     headers={"x-api-key": self.key, "anthropic-version": "2023-06-01",
                                              "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode()

    def _count(self, data, batched=False):
        u = data.get("usage", {})
        self.usage["calls"] += 1
        self.usage["input"] += u.get("input_tokens", 0)
        self.usage["output"] += u.get("output_tokens", 0)
        if batched:
            self.usage["batched"] = self.usage.get("batched", 0) + 1

    def _call(self, prompt, max_tokens, fast):
        body = json.dumps(self._params(prompt, max_tokens, fast)).encode()
        err = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(API, data=body, headers={
                    "x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=240) as r:
                    data = json.loads(r.read().decode())
                self._count(data)
                return "".join(b.get("text", "") for b in data.get("content", [])), data.get("stop_reason")
            except urllib.error.HTTPError as e:
                err = f"HTTP {e.code}: {e.read(300).decode('utf-8', 'replace')}"
                if e.code in (400, 401, 403, 404):
                    break
            except Exception as e:  # network: try again
                err = e
            time.sleep(6 * (attempt + 1))
        raise RuntimeError(f"Claude API failed: {err}")

    def _ask(self, prompt, max_tokens=2000, fast=True):
        """One call; the answer is parsed once. A bad answer is not retried (that would only burn tokens)."""
        return self._parse(*self._call(prompt, max_tokens, fast))

    def _parse(self, text, stop):
        m = re.search(r"\{.*\}", text, re.S)
        try:
            return json.loads(m.group(0))
        except Exception:
            self.last_bad = {"stop": stop, "text": text[-1500:]}
            # salvage complete objects from a cut-off list (e.g. stop == "max_tokens")
            items, dec, i = [], json.JSONDecoder(), 0
            while True:
                i = text.find('{"id"', i)
                if i < 0:
                    break
                try:
                    obj, end = dec.raw_decode(text, i)
                    items.append(obj)
                    i = end
                except ValueError:
                    i += 5
            if items:
                return {"products": items, "_salvaged": True}
            raise RuntimeError(f"unreadable answer (stop={stop})")

    # ---------- Message Batches: same models and answers at half the price ----------
    def run_many(self, jobs, wait_min=None):
        """jobs: {key: (prompt, max_tokens, fast)} -> {key: parsed answer or Exception}.
        Sent as one Message Batch (50% cheaper); whatever is not back in time is cancelled and asked directly."""
        if not jobs:
            return {}
        if self.dry:
            return {k: RuntimeError("dry run") for k in jobs}
        wait_min = wait_min if wait_min is not None else self.batch_wait
        out, ids = {}, {f"j{i}": k for i, k in enumerate(jobs)}
        if wait_min > 0 and len(jobs) > 1:
            try:
                b = json.loads(self._http("POST", API + "/batches", {"requests": [
                    {"custom_id": cid, "params": self._params(*jobs[k])} for cid, k in ids.items()]}))
                deadline, status = time.time() + wait_min * 60, b
                while status.get("processing_status") != "ended" and time.time() < deadline:
                    time.sleep(20)
                    status = json.loads(self._http("GET", f"{API}/batches/{b['id']}"))
                if status.get("processing_status") != "ended":
                    self._http("POST", f"{API}/batches/{b['id']}/cancel", {})
                    for _ in range(30):  # cancelling finishes quickly; finished answers are still delivered
                        time.sleep(10)
                        status = json.loads(self._http("GET", f"{API}/batches/{b['id']}"))
                        if status.get("processing_status") == "ended":
                            break
                if status.get("results_url"):
                    for line in self._http("GET", status["results_url"], timeout=180).splitlines():
                        if not line.strip():
                            continue
                        row = json.loads(line)
                        k, res = ids.get(row.get("custom_id")), row.get("result", {})
                        if k is None or res.get("type") != "succeeded":
                            continue
                        msg = res["message"]
                        self._count(msg, batched=True)
                        text = "".join(c.get("text", "") for c in msg.get("content", []))
                        try:
                            out[k] = self._parse(text, msg.get("stop_reason"))
                        except Exception as e:
                            out[k] = e
            except Exception as e:  # batch API trouble: fall back to direct calls below
                self.last_bad = {"stop": "batch", "text": str(e)[:500]}
        for k, job in jobs.items():  # anything missing: ask directly (full price)
            if k not in out:
                try:
                    out[k] = self._ask(*job)
                except Exception as e:
                    out[k] = e
        return out

    # ---------- planning ----------
    def plan(self, cats, recent_titles, styles, n):
        """n article ideas, each in a different category, with English search terms to find its products."""
        if self.dry:
            return [{"cat": c["id"], "topic": f"נושא לדוגמה ב{c['name']}", "style": styles[i % len(styles)],
                     "keywords": [c["keywords"][0]]} for i, c in enumerate(cats[:n])]
        cl = ", ".join(f'{c["id"]}={c["name"]}' for c in cats)
        where = f"כל אחת בקטגוריה אחרת מתוך: {cl}" if len(cats) >= n else f"בקטגוריה: {cl}. כל כתבה בנושא שונה"
        prompt = f"""תכנן {n} כתבות חדשות לאתר, {where}.
המטרה: כתבות שאנשים בישראל מחפשים בגוגל ויגיעו אלינו מהחיפוש. כל כתבה עונה על בעיה או צורך אמיתי ונפוץ,
למשל "5 מוצרים שכל רכב חייב", "מוצרים שימנעו את הביקור הבא של האינסטלטור", "איך מנקים שיער של כלב מהספה".
לכל כתבה: query = מה אדם מקליד בגוגל (2–5 מילים בעברית, כמו שמחפשים באמת), ו־topic = כותרת שכוללת את הביטוי הזה בטבעיות.
עדיף נושאים שנשארים רלוונטיים כל השנה. בלי חדשות, בלי מותגים, בלי מוצרים רפואיים או מסוכנים.
סגנונות אפשריים: {" | ".join(styles)}
אל תחזור על נושאים שכבר נכתבו:
{chr(10).join("- " + t for t in recent_titles[-60:]) or "(אין)"}
לכל כתבה תן 2 מונחי חיפוש באנגלית לאליאקספרס (2–4 מילים, בלי מותגים) שימצאו מוצרים שמתאימים לה.
JSON: {{"articles": [{{"cat": "id", "topic": "כותרת", "query": "מה מחפשים בגוגל", "style": "אחד הסגנונות", "keywords": ["...", "..."]}}]}}"""
        res = self._ask(prompt, max_tokens=800)
        out = []
        for a in res.get("articles", []):
            if isinstance(a, dict) and a.get("cat") in {c["id"] for c in cats} and a.get("topic"):
                out.append({"cat": a["cat"], "topic": str(a["topic"])[:120], "style": str(a.get("style") or styles[0]),
                            "query": str(a.get("query") or "")[:60],
                            "keywords": [str(k).lower()[:40] for k in (a.get("keywords") or [])][:2]})
        return out[:n]

    def topic_keywords(self, topics, cats):
        """Topics added by hand (admin panel) get a category and English AliExpress search terms. One small call."""
        return self.wanted(topics, cats)

    def wanted(self, terms, cats):
        """Hebrew searches visitors made (and found nothing) -> category + English AliExpress search terms. One small call."""
        if self.dry:
            return {t: {"cat": cats[0]["id"], "keywords": ["demo " + str(i)]} for i, t in enumerate(terms)}
        cl = ", ".join(f'{c["id"]}={c["name"]}' for c in cats)
        prompt = f"""מבקרים חיפשו באתר ולא מצאו: {" | ".join(terms)}
לכל חיפוש: הקטגוריה המתאימה מתוך {cl}, ו־2 מונחי חיפוש באנגלית לאליאקספרס (2–4 מילים, בלי מותגים).
חיפוש לא הגיוני, לא חוקי, מסוכן או לא מתאים לאתר משפחתי: "cat": null.
JSON: {{"items": [{{"term": "...", "cat": "id", "keywords": ["...", "..."]}}]}}"""
        res = self._ask(prompt, max_tokens=120 + 70 * len(terms))
        ids = {c["id"] for c in cats}
        out = {}
        for x in res.get("items", []):
            if isinstance(x, dict) and x.get("term") in terms:
                out[x["term"]] = {"cat": x.get("cat") if x.get("cat") in ids else None,
                                  "keywords": [str(k).lower()[:40] for k in (x.get("keywords") or [])][:2]}
        return out

    def keywords(self, cat_name, used):
        """Fresh English search terms for a category whose list ran out."""
        if self.dry:
            return []
        prompt = f"""הצע 10 מונחי חיפוש באנגלית לאליאקספרס בקטגוריה "{cat_name}", למוצרים שימושיים לבית ישראלי.
כל מונח מתת־נושא אחר, 2–4 מילים, בלי מותגים. לא אלה: {", ".join(used[-60:])}
JSON: {{"keywords": ["..."]}}"""
        res = self._ask(prompt, max_tokens=300)
        return [str(x).strip().lower() for x in res.get("keywords", []) if str(x).strip()][:10]

    # ---------- products: choose and write in one call ----------
    def pick_and_write(self, cat_name, candidates, existing_titles, k, topic=""):
        """From compact candidate lines, choose up to k products and write their pages. Returns {id: page}."""
        if self.dry:
            return self.read_pages(None, candidates, k)
        return self.read_pages(self._ask(*self.pick_job(cat_name, candidates, existing_titles, k, topic)), candidates, k)

    def read_pages(self, res, candidates, k):
        if self.dry:
            return {str(c["product_id"]): {"title": "מוצר לדוגמה: " + str(c.get("product_title", ""))[:36], "short": "תיאור קצר לדוגמה",
                                           "desc": "תיאור לדוגמה.", "pros": ["יתרון 1", "יתרון 2"], "cons": ["חיסרון 1"],
                                           "specs": ["חומר: לדוגמה"], "tip": "טיפ לדוגמה", "keywords": ["דוגמה"]} for c in candidates[:k]}
        if isinstance(res, Exception):
            raise res
        valid = {str(c["product_id"]) for c in candidates}
        out = {}
        for p in (res or {}).get("products", []):
            if isinstance(p, dict) and str(p.get("id")) in valid and p.get("title"):
                out[str(p["id"])] = p
        return out

    def pick_job(self, cat_name, candidates, existing_titles, k, topic=""):
        lines = []
        for c in candidates:
            extra = " | קופון" if c.get("_coupon") else ""
            lines.append(f"{c['product_id']} | {str(c.get('product_title',''))[:100]} | ₪{c.get('target_sale_price')} | "
                         f"{c.get('evaluate_rate')} | {c.get('lastest_volume')} הזמנות{extra}")
        have = "; ".join(t[:40] for t in existing_titles[-25:]) or "אין"
        focus = f'\nתן עדיפות למוצרים שמתאימים גם לכתבה "{topic}".' if topic else ""
        prompt = f"""אתה קניין של חנות מציאות ישראלית בסגנון "מקס סטוק", קטגוריה "{cat_name}".
בחר {k} מוצרים מהמועמדים: שימושיים, חכמים, שווים את המחיר. כל מוצר מסוג אחר: לא שני מוצרים מאותו סוג (למשל שתי מגזרות ציפורניים), ולא סוג שכבר יש באתר. פסול: כמעט זהה למה שכבר באתר, חיקוי מותג, מסוכן, תלוי מידה (בגדים), תקע לא מתאים לישראל, נראה לא אמין.{focus}
כבר באתר: {have}
מועמדים (id | כותרת | מחיר | דירוג | הזמנות):
{chr(10).join(lines)}

לכל מוצר שבחרת כתוב דף קצר. החזר JSON דחוס בשורה אחת, בלי רווחים מיותרים:
{{"products": [{{"id": "...", "title": "שם בעברית עד 55 תווים", "short": "משפט אחד עד 90 תווים",
"desc": "2 פסקאות קצרות (עד 50 מילים בסך הכול), מופרדות ב-\\n\\n", "pros": ["3 יתרונות קצרים"], "cons": ["1–2 דברים לשים לב"],
"specs": ["עד 4, בפורמט 'שם: ערך', רק מה שידוע"], "tip": "משפט אחד", "keywords": ["3 מילות חיפוש בעברית"]}}]}}"""
        return (prompt, 1100 * k + 400, True)

    # ---------- articles ----------
    def article(self, topic, cat_name, products, style="", query=""):
        if self.dry:
            return self.article_job(topic, cat_name, products, style, query)
        return self._ask(*self.article_job(topic, cat_name, products, style, query))

    def article_job(self, topic, cat_name, products, style="", query=""):
        if self.dry:
            ids = [p["id"] for p in products[:3]]
            body = "פתיחה לדוגמה.\n\n" + "\n\n".join(f"## מוצר {i+1}\n\nטקסט לדוגמה.\n\n[[{pid}]]" for i, pid in enumerate(ids))
            return {"title": topic, "excerpt": "תקציר לדוגמה", "body": body}
        lst = "\n".join(f"{p['id']} | {p['title']} | ₪{round(float(p.get('price') or 0))} | {p.get('short','')[:70]}" for p in products)
        q = query or topic
        prompt = f"""כתוב כתבה בנושא "{topic}" (קטגוריה: {cat_name}), בסגנון: {style or "רשימת המלצות"}.
הכתבה צריכה להופיע בגוגל למי שמחפש "{q}": היא חייבת לענות על החיפוש הזה טוב יותר מכל עמוד אחר.
מוצרים באתר (id | שם | מחיר נוכחי | תיאור). בחר 3–6 שבאמת מתאימים לנושא:
{lst}

כללי עובדות (חובה):
- אם בכותרת או בתקציר יש תקציב (למשל "מתחת ל־50 ש\"ח"), כל מוצר שתבחר חייב להיות במחיר הזה או פחות, לפי העמודה "מחיר נוכחי". אם אין לפחות 3 מוצרים מתאימים בתקציב, אל תכתוב תקציב בכותרת.
- מספר בכותרת או בתקציר (למשל "5 רעיונות", "שלושה פריטים") חייב להיות בדיוק מספר כרטיסי המוצר בכתבה.
- אל תכתוב מחירים בגוף הכתבה. המחיר מופיע בכרטיס ומשתנה בחנות.
- כל טענה על מוצר חייבת להתבסס על השם והתיאור שלו בלבד. אל תמציא תכונות, מידות או שימושים.

כללי גוגל:
- title: עד 65 תווים, כולל את הביטוי "{q}" או קרוב מאוד אליו, ברור ולא מתחכם.
- excerpt: 120–155 תווים (זה התיאור שמופיע בגוגל), כולל את הביטוי, אומר מה הקורא יקבל.
- הפסקה הראשונה עונה ישירות על השאלה ב־2–3 משפטים, לפני הרשימה.
- כותרות המשנה מתארות את הבעיה או השימוש (לא רק שם מוצר), במילים שאנשים מחפשים.

שדה body: פסקאות מופרדות בשורה ריקה; "## " לכותרת משנה; "- " לרשימה; כרטיס מוצר בשורה נפרדת בדיוק [[id]] ממזהי הרשימה בלבד.
מבנה: פתיחה שעונה על השאלה, ואז לכל מוצר כותרת משנה, 2–3 משפטים למה הוא עוזר, והכרטיס. בכתבת "איך" – הסבר את השלבים ושלב את המוצרים בהם.
אחרי המוצרים: "## שאלות נפוצות" עם 2–3 פסקאות קצרות, כל אחת מתחילה בשאלה שאנשים שואלים על הנושא ומיד התשובה (בלי מחירים). סיום בטיפ קצר. 450–650 מילים.
JSON: {{"title": "כותרת", "excerpt": "תיאור לגוגל", "body": "..."}}"""
        return (prompt, 2800, False)
