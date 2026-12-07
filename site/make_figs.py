"""Draws the illustrated phone screens used in the buying guides (site/figs/*.svg).
Schematic illustrations, not real screenshots: neutral UI, the step's key control ringed in yellow."""
from html import escape as e
from pathlib import Path

OUT = Path(__file__).resolve().parent / "figs"
W, H = 320, 640
FONT = "IBM Plex Sans Hebrew, Arial, sans-serif"
INK, MUTE, LINE, SOFT, ULTRA, TAG = "#15142b", "#7a7990", "#e4e4ee", "#f3f3f7", "#2e2be0", "#ffd43b"
X0, X1 = 28, 292  # content edges inside the phone


def t(x, y, s, size=13, color=INK, weight=400, anchor="start"):
    # direction=rtl: anchor "start" sits on the right edge
    return f'<text x="{x}" y="{y}" direction="rtl" text-anchor="{anchor}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{color}">{e(s)}</text>'


def box(x, y, w, h, fill="#fff", stroke=LINE, r=10):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}"/>'


def ring(x, y, w, h, n=None):
    s = f'<rect x="{x-3}" y="{y-3}" width="{w+6}" height="{h+6}" rx="13" fill="none" stroke="{TAG}" stroke-width="3.5"/>'
    if n is not None:
        s += f'<circle cx="{x-4}" cy="{y-4}" r="13" fill="{ULTRA}"/><text x="{x-4}" y="{y+1}" text-anchor="middle" font-family="{FONT}" font-size="14" font-weight="700" fill="#fff">{n}</text>'
    return s


def field(y, label, value, hi=False):
    s = t(X1, y, label, 11.5, MUTE) + box(X0, y + 14, X1 - X0, 36) + t(X1 - 12, y + 37, value, 13)
    return s


def button(y, label, primary=True, h=44):
    fill, color = (ULTRA, "#fff") if primary else ("#fff", INK)
    return box(X0, y, X1 - X0, h, fill, ULTRA if primary else LINE, 22) + t((X0 + X1) / 2, y + h / 2 + 5, label, 14, color, 600, "middle")


def photo(x, y, w, h, hue="#dcd8f0"):
    return (box(x, y, w, h, SOFT, "none", 12)
            + f'<circle cx="{x + w*0.42}" cy="{y + h*0.55}" r="{min(w, h)*0.22}" fill="{hue}"/>'
            + f'<rect x="{x + w*0.5}" y="{y + h*0.3}" width="{w*0.25}" height="{h*0.35}" rx="6" fill="#c9c4e6"/>')


def phone(title, body, back=True):
    bar = (f'<rect x="0" y="0" width="{W}" height="{H}" rx="40" fill="{INK}"/>'
           f'<rect x="10" y="10" width="{W-20}" height="{H-20}" rx="32" fill="#fff"/>'
           f'<rect x="{W/2-45}" y="18" width="90" height="22" rx="11" fill="{INK}"/>'
           + t(X1, 72, title, 17, INK, 700)
           + (f'<path d="M{X0+4} 66l8-7M{X0+4} 66l8 7" stroke="{INK}" stroke-width="2.2" fill="none" stroke-linecap="round"/>' if back else "")
           + f'<line x1="10" y1="88" x2="{W-10}" y2="88" stroke="{LINE}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{e(title)}">'
            + bar + body + "</svg>")


def tabbar(active):
    items = ["החשבון", "עגלה", "ראשי"]
    s = f'<line x1="10" y1="{H-74}" x2="{W-10}" y2="{H-74}" stroke="{LINE}"/>'
    for i, name in enumerate(items):
        cx = 70 + i * 90
        col = ULTRA if name == active else MUTE
        s += f'<circle cx="{cx}" cy="{H-52}" r="9" fill="none" stroke="{col}" stroke-width="2"/>' + t(cx, H - 30, name, 11, col, 600 if name == active else 400, "middle")
    return s


FIGS = {}

# 1. sign up
FIGS["signup"] = phone("כניסה / הרשמה", (
    t(X1, 128, "ברוכים הבאים", 20, INK, 700) + t(X1, 152, "הירשמו עם מייל או עם חשבון קיים", 12.5, MUTE)
    + field(178, "כתובת מייל", "name@gmail.com") + ring(X0, 192, X1 - X0, 36, 1)
    + field(248, "סיסמה (8 תווים לפחות)", "••••••••")
    + button(318, "המשך") + ring(X0, 318, X1 - X0, 44, 2)
    + t((X0 + X1) / 2, 390, "או", 12, MUTE, 400, "middle")
    + button(408, "המשך עם Google", False) + button(462, "המשך עם Apple", False)
    + t((X0 + X1) / 2, 540, "נשלח קוד אימות למייל. מקלידים אותו ומסיימים.", 11.5, MUTE, 400, "middle")
), back=False)

# 2. settings: country, language, currency
rows = [("מדינת משלוח", "ישראל"), ("שפה", "עברית"), ("מטבע", "₪ שקל")]
body = t(X1, 124, "הגדרות", 15, INK, 700)
for i, (k, v) in enumerate(rows):
    y = 142 + i * 58
    body += box(X0, y, X1 - X0, 46) + t(X1 - 12, y + 28, k, 13.5) + t(X0 + 26, y + 28, v, 13.5, ULTRA, 600, "end") \
        + f'<path d="M{X0+12} {y+23}l-0 0M{X0+16} {y+18}l-5 5 5 5" stroke="{MUTE}" stroke-width="2" fill="none"/>'
body += ring(X0, 142, X1 - X0, 162, 1) + box(X0, 330, X1 - X0, 46) + t(X1 - 12, 358, "כתובות למשלוח", 13.5) + ring(X0, 330, X1 - X0, 46, 2)
body += box(X0, 386, X1 - X0, 46) + t(X1 - 12, 414, "אמצעי תשלום", 13.5) + tabbar("החשבון")
FIGS["settings"] = phone("החשבון שלי", body)

# 3. address form
FIGS["address"] = phone("כתובת חדשה", (
    field(110, "שם מלא", "Israel Israeli") + field(178, "טלפון נייד", "+972 50 123 4567") + ring(X0, 192, X1 - X0, 36, 1)
    + field(246, "רחוב ומספר בית", "Herzl 10, apt 4") + field(314, "עיר", "Tel Aviv")
    + field(382, "מיקוד (7 ספרות)", "6100000") + ring(X0, 396, X1 - X0, 36, 2)
    + button(464, "שמירת הכתובת")
    + t((X0 + X1) / 2, 538, "הטלפון חייב להיות נכון: חברת השילוח", 11.5, MUTE, 400, "middle")
    + t((X0 + X1) / 2, 556, "שולחת אליו הודעה כשהחבילה מגיעה", 11.5, MUTE, 400, "middle")
))

# 4. product page with options
body = photo(X0, 100, X1 - X0, 200)
body += f'<rect x="{X1-74}" y="314" width="74" height="30" rx="6" fill="{TAG}"/>' + t(X1 - 10, 335, "₪29", 17, "#2a2200", 700)
body += t(X0 + 2, 334, "★ 98% · 5,000+ נמכרו", 11.5, "#0e9f6e", 600, "end")
body += t(X1, 368, "מארגן מגירות מתכוונן, סט 6", 14, INK, 600)
body += t(X1, 398, "צבע:", 12, MUTE)
for i, (c, sel) in enumerate([("#2e2be0", True), ("#e7e3d8", False), ("#9aa0a6", False)]):
    x = X1 - 58 - i * 52
    body += f'<rect x="{x}" y="408" width="44" height="44" rx="10" fill="{c}" stroke="{ULTRA if sel else LINE}" stroke-width="{3 if sel else 1}"/>'
body += t(X1, 478, "גודל:", 12, MUTE)
for i, (s, sel) in enumerate([("S", False), ("M", True), ("L", False)]):
    x = X1 - 58 - i * 52
    body += box(x, 488, 44, 34, "#fff", ULTRA if sel else LINE, 8) + t(x + 22, 510, s, 13, ULTRA if sel else INK, 600, "middle")
body += ring(X1 - 162, 404, 162, 122, 1)
body += box(X0, 548, 126, 44, "#fff", LINE, 22) + t(X0 + 63, 575, "הוספה לעגלה", 13, INK, 600, "middle")
body += box(X0 + 138, 548, X1 - X0 - 138, 44, ULTRA, ULTRA, 22) + t(X0 + 138 + (X1 - X0 - 138) / 2, 575, "קנייה עכשיו", 13.5, "#fff", 600, "middle")
body += ring(X0 + 138, 548, X1 - X0 - 138, 44, 2)
FIGS["product"] = phone("דף המוצר", body)

# 5. checkout
body = box(X0, 104, X1 - X0, 70) + t(X1 - 12, 128, "משלוח אל: Israel Israeli", 13, INK, 600) + t(X1 - 12, 150, "Herzl 10, Tel Aviv · 050-1234567", 11.5, MUTE)
body += ring(X0, 104, X1 - X0, 70, 1)
body += box(X0, 186, X1 - X0, 74) + photo(X1 - 64, 194, 56, 56) + t(X1 - 74, 214, "מארגן מגירות, כחול, M", 12.5) + t(X1 - 74, 238, "כמות: 1", 11.5, MUTE) + t(X0 + 12, 238, "₪29", 13, INK, 700, "end")
body += box(X0, 272, X1 - X0, 50) + t(X1 - 12, 294, "משלוח: עם מספר מעקב", 12.5) + t(X1 - 12, 312, "הגעה משוערת: 10–20 ימי עסקים", 11, MUTE)
body += box(X0, 334, X1 - X0, 50) + t(X1 - 12, 364, "תשלום: כרטיס אשראי •••• 1234", 12.5) + ring(X0, 334, X1 - X0, 50, 2)
body += t(X1, 416, "מחיר המוצרים", 12.5, MUTE) + t(X0, 416, "₪29.00", 12.5, MUTE, 400, "end")
body += t(X1, 438, "משלוח", 12.5, MUTE) + t(X0, 438, "₪0.00", 12.5, MUTE, 400, "end")
body += t(X1, 460, "מסים (אם יש)", 12.5, MUTE) + t(X0, 460, "₪0.00", 12.5, MUTE, 400, "end")
body += f'<line x1="{X0}" y1="474" x2="{X1}" y2="474" stroke="{LINE}"/>' + t(X1, 500, "סה״כ לתשלום", 15, INK, 700) + t(X0, 500, "₪29.00", 15, INK, 700, "end")
body += ring(X0, 482, X1 - X0, 26, 3) + button(540, "ביצוע ההזמנה") + ring(X0, 540, X1 - X0, 44, 4)
FIGS["checkout"] = phone("סיכום הזמנה", body)

# 6. orders list
body = ""
tabs = ["הכל", "לתשלום", "למשלוח", "נשלח", "לביקורת"]
x = X1
for i, name in enumerate(tabs):
    w = 10 + len(name) * 7.4
    on = name == "נשלח"
    body += box(x - w, 100, w, 30, INK if on else SOFT, "none", 15) + t(x - w / 2, 120, name, 10.5, "#fff" if on else INK, 600, "middle")
    x -= w + 4
for i in range(2):
    y = 146 + i * 168
    body += box(X0, y, X1 - X0, 154) + t(X1 - 12, y + 24, "נשלח · בדרך אלייך", 12, "#0e9f6e", 600) + photo(X1 - 76, y + 36, 64, 64)
    body += t(X1 - 86, y + 58, "מארגן מגירות מתכוונן" if i == 0 else "מנורת לילה עם חיישן", 12.5) + t(X1 - 86, y + 80, "₪29.00 · כמות 1", 11.5, MUTE)
    body += box(X0 + 12, y + 112, 110, 32, "#fff", ULTRA, 16) + t(X0 + 67, y + 133, "מעקב משלוח", 12, ULTRA, 600, "middle")
    body += box(X0 + 132, y + 112, 120, 32, "#fff", LINE, 16) + t(X0 + 192, y + 133, "פרטי ההזמנה", 12, INK, 600, "middle")
body += ring(X0 + 12, 258, 110, 32, 1) + ring(X0 + 132, 258, 120, 32, 2)
body += t(X1, 496, "החשבון ← ההזמנות שלי", 12, MUTE) + tabbar("החשבון")
FIGS["orders"] = phone("ההזמנות שלי", body)

# 7. order details: protection timer + return/refund
body = box(X0, 104, X1 - X0, 64, "#eef9f3", "none") + t(X1 - 12, 130, "הגנת קונה פעילה", 13, "#0e9f6e", 700) + t(X1 - 12, 152, "נותרו 23 יום · 04 שעות", 12, INK)
body += ring(X0, 104, X1 - X0, 64, 1)
body += box(X0, 180, X1 - X0, 92) + photo(X1 - 76, 192, 64, 64) + t(X1 - 86, 214, "מארגן מגירות מתכוונן", 12.5) + t(X1 - 86, 236, "₪29.00", 12, MUTE)
body += box(X0, 284, X1 - X0, 74) + t(X1 - 12, 308, "מספר מעקב: LP00123456789", 12) + t(X1 - 12, 330, "סטטוס: הגיע לישראל", 12, MUTE)
body += box(X0, 380, X1 - X0, 44, "#fff", ULTRA, 22) + t((X0 + X1) / 2, 407, "החזרה / החזר כספי", 14, ULTRA, 600, "middle") + ring(X0, 380, X1 - X0, 44, 2)
body += box(X0, 436, X1 - X0, 44, "#fff", LINE, 22) + t((X0 + X1) / 2, 463, "שליחת הודעה למוכר", 13.5, INK, 600, "middle")
body += box(X0, 504, X1 - X0, 56, "#fff4f2", "#ffd2cc", 12) + t(X1 - 12, 528, "אישור קבלה – רק אחרי שבדקתם", 12.5, "#c0392b", 700) + t(X1 - 12, 548, "את המוצר ושהכול תקין", 11.5, "#c0392b")
FIGS["order-detail"] = phone("פרטי ההזמנה", body)

# 8. dispute form
body = t(X1, 122, "מה תרצו לבקש?", 14, INK, 700)
body += box(X0, 134, X1 - X0, 52, "#ecebff", ULTRA, 12) + t(X1 - 14, 156, "החזר כספי בלבד", 13, INK, 700) + t(X1 - 14, 175, "המוצר לא הגיע או לא שווה החזרה", 11, MUTE)
body += box(X0, 194, X1 - X0, 52) + t(X1 - 14, 216, "החזרת המוצר והחזר כספי", 13, INK, 600) + t(X1 - 14, 235, "שולחים את המוצר בחזרה", 11, MUTE)
body += ring(X0, 134, X1 - X0, 112, 1)
body += field(274, "סיבה", "המוצר שונה מהתיאור") + ring(X0, 288, X1 - X0, 36, 2)
body += field(344, "סכום ההחזר המבוקש", "₪29.00 (מלא)")
body += t(X1, 418, "תמונות או סרטון (חובה כמעט תמיד)", 11.5, MUTE)
for i in range(3):
    x = X1 - 64 - i * 72
    body += box(x, 426, 64, 56, SOFT, LINE, 10) + (f'<path d="M{x+32} {440}v28M{x+18} {454}h28" stroke="{MUTE}" stroke-width="2.4"/>' if i == 2 else f'<circle cx="{x+30}" cy="454" r="13" fill="#d6d2ec"/>')
body += ring(X1 - 208, 426, 208, 56, 3)
body += t(X1, 508, "תיאור קצר באנגלית פשוטה", 11.5, MUTE) + box(X0, 516, X1 - X0, 32) + t(X1 - 12, 537, "Item is broken, see photos", 12)
body += button(566, "שליחה", h=40) + ring(X0, 566, X1 - X0, 40, 4)
FIGS["dispute"] = phone("פתיחת בקשה להחזר", body)


def main():
    OUT.mkdir(exist_ok=True)
    for name, svg in FIGS.items():
        (OUT / f"{name}.svg").write_text(svg, "utf-8")
    print(f"wrote {len(FIGS)} figures to {OUT}")


if __name__ == "__main__":
    main()
