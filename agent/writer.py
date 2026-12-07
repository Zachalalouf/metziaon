"""Hebrew content writer using the Claude API (standard library only)."""
import json
import os
import re
import time
import urllib.request

API = "https://api.anthropic.com/v1/messages"

SYSTEM = """אתה עורך תוכן של אתר המלצות בעברית בשם {site}, שמפנה למוצרים באליאקספרס בקישורי שותפים.
כללים:
- כתוב בעברית טבעית, חמה וברורה, לקהל ישראלי שלא תמיד מנוסה בקנייה מחו"ל.
- כנות מעל הכול: אל תמציא עובדות, מידות, חומרים או ביקורות של אנשים. השתמש רק במה שמופיע בנתונים או במה שברור מהכותרת. אם משהו לא ידוע – השמט.
- אל תכתוב שבדקנו או ניסינו את המוצר בעצמנו.
- אל תבטיח זמני משלוח או מחירים מדויקים; המחירים משתנים.
- החזר JSON תקין בלבד, בלי טקסט נוסף."""


class Writer:
    def __init__(self, model, site_name, api_key=None, dry=False):
        self.model, self.site, self.dry = model, site_name, dry
        self.key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        if not dry and not self.key:
            raise RuntimeError("Missing ANTHROPIC_API_KEY")

    def _ask(self, prompt, max_tokens=2500):
        body = json.dumps({"model": self.model, "max_tokens": max_tokens,
                           "system": SYSTEM.format(site=self.site),
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        for attempt in range(3):
            try:
                req = urllib.request.Request(API, data=body, headers={
                    "x-api-key": self.key, "anthropic-version": "2023-06-01",
                    "content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = json.loads(r.read().decode())
                text = "".join(b.get("text", "") for b in data.get("content", []))
                m = re.search(r"\{.*\}", text, re.S)
                return json.loads(m.group(0))
            except Exception as e:
                err = e
                time.sleep(5 * (attempt + 1))
        raise RuntimeError(f"Claude API failed: {err}")

    def product(self, raw, cat_name):
        if self.dry:
            t = raw.get("product_title", "")[:40]
            return {"title": "מוצר לדוגמה: " + t, "short": "תיאור קצר לדוגמה", "desc": "תיאור לדוגמה.",
                    "pros": ["יתרון 1", "יתרון 2"], "cons": ["חיסרון 1"], "specs": ["חומר: לדוגמה"],
                    "tip": "טיפ לדוגמה", "keywords": ["דוגמה"]}
        facts = {k: raw.get(k) for k in ("product_title", "first_level_category_name", "second_level_category_name",
                                         "target_sale_price", "target_original_price", "discount",
                                         "evaluate_rate", "lastest_volume")}
        prompt = f"""כתוב דף מוצר לאתר, בקטגוריה "{cat_name}".
נתוני המוצר מאליאקספרס (המחיר בשקלים):
{json.dumps(facts, ensure_ascii=False)}

החזר JSON בדיוק במבנה הזה:
{{"title": "שם מוצר קצר וברור בעברית (עד 60 תווים)",
 "short": "משפט אחד שמסביר למה זה שימושי (עד 100 תווים)",
 "desc": "2–3 פסקאות קצרות: מה זה, למי זה מתאים, ואיך משתמשים. פסקאות מופרדות ב-\\n\\n",
 "pros": ["3–4 יתרונות שנובעים מהנתונים"],
 "cons": ["1–2 דברים שכדאי לשים לב אליהם, בכנות"],
 "specs": ["פרטים בפורמט 'שם: ערך', רק מה שידוע מהכותרת"],
 "tip": "טיפ מעשי אחד לקנייה (למשל לבחור את הגרסה הנכונה בדף המוצר)",
 "keywords": ["3–5 מילות חיפוש בעברית"]}}"""
        return self._ask(prompt)

    def coupon_titles(self, items):
        """Short Hebrew names for coupon products: {product_id: title}."""
        if self.dry or not items:
            return {str(i["product_id"]): "מוצר לדוגמה: " + str(i.get("product_title", ""))[:30] for i in items}
        lst = "\n".join(f"- id={i['product_id']} | {str(i.get('product_title',''))[:140]}" for i in items)
        prompt = f"""תרגם לעברית שם מוצר קצר וברור (עד 45 תווים) לכל אחד מהמוצרים. בלי שמות מותגים מומצאים ובלי מילים שיווקיות.
{lst}
החזר JSON: {{"titles": {{"id": "שם בעברית"}}}}"""
        res = self._ask(prompt, max_tokens=1500)
        t = res.get("titles", {})
        return {str(k): str(v)[:60] for k, v in t.items()} if isinstance(t, dict) else {}

    def pick(self, cat_name, candidates, existing_titles, k):
        """Ask Claude to choose the k best candidates for an Israeli audience."""
        if self.dry:
            return [str(c["product_id"]) for c in candidates[:k]]
        lst = "\n".join(f"- id={c['product_id']} | {c.get('product_title','')[:120]} | ₪{c.get('target_sale_price')} | "
                        f"דירוג {c.get('evaluate_rate')} | {c.get('lastest_volume')} הזמנות" for c in candidates)
        have = "\n".join("- " + t for t in existing_titles[-40:]) or "(אין עדיין)"
        prompt = f"""אתה קניין של חנות מציאות ישראלית בסגנון "מקס סטוק", בקטגוריה "{cat_name}".
בחר עד {k} מוצרים מהרשימה שהכי שווה להציג לקונים בישראל.
עדיף: שימושי ביומיום, מפתיע או חכם, תמורה טובה למחיר, מתאים לבית ישראלי.
פסול: מוצרים כמעט זהים למה שכבר יש באתר, חיקויים של מותגים, מוצרים מסוכנים, מוצרים שתלויים במידה מדויקת (כמו בגדים), תקע חשמל שלא מתאים לישראל, וכל דבר שנראה זבל או לא אמין.
אם אף מוצר לא מספיק טוב, החזר רשימה ריקה.

מוצרים שכבר באתר בקטגוריה:
{have}

מועמדים:
{lst}

החזר JSON: {{"picks": [{{"id": "...", "reason": "משפט קצר"}}]}}"""
        res = self._ask(prompt, max_tokens=800)
        return [str(x.get("id")) for x in res.get("picks", []) if isinstance(x, dict)][:k]

    def keywords(self, cat_name, used):
        """Fresh English search terms for a category, to keep variety growing."""
        if self.dry:
            return []
        prompt = f"""הצע 6 מונחי חיפוש חדשים באנגלית לאליאקספרס בקטגוריה "{cat_name}", שמובילים למוצרים שימושיים ופופולריים לבית ישראלי.
מגוון: כל מונח מתת־נושא אחר. 2–4 מילים לכל מונח. בלי שמות מותגים.
אל תחזור על אלה: {", ".join(used[-60:])}
החזר JSON: {{"keywords": ["..."]}}"""
        res = self._ask(prompt, max_tokens=400)
        return [str(x).strip().lower() for x in res.get("keywords", []) if str(x).strip()][:6]

    def topic(self, cat_name, style, existing_titles):
        if self.dry:
            return f"נושא לדוגמה ב{cat_name}"
        prompt = f"""הצע נושא אחד לכתבה חדשה באתר המציאות, בקטגוריה "{cat_name}", בסגנון: {style}.
הנושא צריך להיות שונה מהותית מהכתבות שכבר יש:
{chr(10).join('- ' + t for t in existing_titles[-50:]) or '(אין)'}
החזר JSON: {{"topic": "כותרת עבודה קצרה"}}"""
        return str(self._ask(prompt, max_tokens=200).get("topic", "")).strip()

    def article(self, topic, cat_name, products, style=""):
        if self.dry:
            ids = [p["id"] for p in products[:3]]
            body = "פתיחה לדוגמה.\n\n" + "\n\n".join(f"## מוצר {i+1}\n\nטקסט לדוגמה.\n\n[[{pid}]]" for i, pid in enumerate(ids))
            return {"title": topic, "excerpt": "תקציר לדוגמה", "body": body}
        lst = "\n".join(f"- id={p['id']} | {p['title']} | {p.get('short','')} | ₪{p.get('price','')}" for p in products)
        prompt = f"""כתוב כתבה לאתר בנושא: "{topic}" (קטגוריה: {cat_name}).
סגנון הכתבה: {style or "רשימת המלצות"}.
אלה המוצרים הזמינים באתר, וקודם מופיעים אלה שעוד לא הופיעו בכתבות. בחר 4–7 שבאמת מתאימים לנושא (אם יש פחות מתאימים, בחר פחות):
{lst}

מבנה התוכן (שדה body):
- פסקאות מופרדות בשורה ריקה.
- כותרת משנה מתחילה ב-"## ".
- רשימה: שורות שמתחילות ב-"- ".
- כדי להציג כרטיס מוצר, שים בשורה נפרדת בדיוק: [[id]] (למשל [[ae-1005001234]]). השתמש רק במזהים מהרשימה.
- פתיחה קצרה שמתאימה לסגנון, ואז לכל מוצר כותרת משנה, 2–3 משפטים למה הוא שווה ולמי הוא מתאים, ואחריהם הכרטיס.
- סיום עם טיפ קנייה קצר מחו"ל.

החזר JSON: {{"title": "כותרת מושכת ולא מוגזמת", "excerpt": "תקציר של משפט אחד", "body": "..."}}"""
        return self._ask(prompt, max_tokens=4000)
