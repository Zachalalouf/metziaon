"""Fact checks for articles, run on every new article and on every existing one each run.

The writing model never sees live prices after an article is published, and prices change, so the
claims an article makes are checked against the catalog in code, not trusted:

* A budget in the title or excerpt ("מתחת ל־50 ש"ח", "פחות מ־₪100", "עד 30 שקל") must hold for every
  product card. Cards over the budget are removed with their section. If fewer than MIN_CARDS remain,
  the budget phrase is taken out of the title and excerpt instead, so the article never claims it.
* A count in the title or excerpt ("6 מציאות", "שלושה פריטים") must match the number of product cards.
* A new article whose title is nearly the same as an existing one is a duplicate and is not published.
"""
import re

MIN_CARDS = 3
CARD = re.compile(r"\[\[([\w-]+)\]\]")

# "מתחת ל־50 ש"ח", "פחות מ-₪100", "עד 30 שקל", "מתחת לכ־26 ש״ח", "בפחות מ־20 ₪"
BUDGET = re.compile(
    r"\s*[,:–-]?\s*(?:ב?מחיר\s+)?(?:מתחת|פחות|בפחות|עד|לא\s+יותר)\s*(?:מ|ל)?\s*(?:כ)?\s*[־-]?\s*(?:₪\s*)?"
    r"(\d+(?:[.,]\d+)?)\s*(?:ש[\"״]ח|₪|שקלים|שקל)?")
CURRENCY_NEAR = re.compile(r"ש[\"״]ח|₪|שקל")

NUM_WORDS = {  # masculine, feminine
    2: ("שניים", "שתיים"), 3: ("שלושה", "שלוש"), 4: ("ארבעה", "ארבע"), 5: ("חמישה", "חמש"),
    6: ("שישה", "שש"), 7: ("שבעה", "שבע"), 8: ("שמונה", "שמונה"), 9: ("תשעה", "תשע"), 10: ("עשרה", "עשר"),
}
COUNT_NOUNS = r"(?:רעיונות|מציאות|מוצרים|פריטים|כלים|מתנות|גאדג׳טים|גאדג'טים|אביזרים|פתרונות|דברים|טיפים|דרכים|מוצרי)"
DIGIT_COUNT = re.compile(r"(?<![\d.,])(\d{1,2})(\s+)(?=" + COUNT_NOUNS + r")")
WORD_COUNT = re.compile(r"(?<![\w])(" + "|".join(w for pair in NUM_WORDS.values() for w in pair) + r")(\s+)(?=" + COUNT_NOUNS + r")")


def budget_of(text):
    """The budget an article claims (a number followed by a currency, after מתחת/פחות/עד), or None."""
    for m in BUDGET.finditer(text or ""):
        tail = (text or "")[m.start(): m.end() + 6]
        if CURRENCY_NEAR.search(tail):
            return float(m.group(1).replace(",", "."))
    return None


def strip_budget(text):
    def drop(m):
        tail = text[m.start(): m.end() + 6]
        return "" if CURRENCY_NEAR.search(tail) else m.group(0)
    out = BUDGET.sub(drop, text)
    return re.sub(r"\s{2,}", " ", out).strip(" ,:–-")


def fix_counts(text, n):
    """Make digit and word counts before a counted noun say n."""
    if not text:
        return text
    text = DIGIT_COUNT.sub(lambda m: f"{n}{m.group(2)}", text)

    def word(m):
        for pair in NUM_WORDS.values():
            if m.group(1) in pair:
                gender = pair.index(m.group(1))
                return (NUM_WORDS.get(n, (str(n), str(n)))[gender]) + m.group(2)
        return m.group(0)
    return WORD_COUNT.sub(word, text)


def remove_cards(body, drop):
    """Remove cards in `drop` together with the "## " section that holds them."""
    parts = re.split(r"(?m)^(?=## )", body)
    kept = [p for p in parts if not (set(CARD.findall(p)) & drop)]
    out = "".join(kept)
    return CARD.sub(lambda m: "" if m.group(1) in drop else m.group(0), out)


def check_article(art, products_by_id):
    """Fix an article in place. Returns a list of what changed (empty when it was already right)."""
    if art.get("kind") == "guide":
        return []
    notes = []
    body = str(art.get("body", ""))
    cards = [c for c in dict.fromkeys(CARD.findall(body))]
    live = [c for c in cards if c in products_by_id]
    cap = budget_of(art.get("title", "")) or budget_of(art.get("excerpt", ""))
    if cap is not None:
        over = {c for c in live if float(products_by_id[c].get("price") or 0) > cap}
        if over and len(live) - len(over) >= MIN_CARDS:
            body = remove_cards(body, over)
            notes.append(f"removed {len(over)} card(s) over ₪{cap:g}")
        elif over:
            art["title"] = strip_budget(art.get("title", ""))
            art["excerpt"] = strip_budget(art.get("excerpt", ""))
            notes.append(f"budget ₪{cap:g} removed from title (only {len(live) - len(over)} product(s) fit)")
    art["body"] = body
    cards = [c for c in dict.fromkeys(CARD.findall(body))]
    art["products"] = cards
    n = len([c for c in cards if c in products_by_id])  # only cards that show on the page
    for field in ("title", "excerpt"):
        before = art.get(field, "")
        after = fix_counts(before, n)
        if after != before:
            art[field] = after
            notes.append(f"{field} count -> {n}")
    return notes


def words(title):
    return {w for w in re.findall(r"[\w׳']+", title or "") if len(w) > 2 and not w.isdigit()}


def is_duplicate(title, existing_titles, threshold=0.6):
    a = words(title)
    if not a:
        return False
    for t in existing_titles:
        b = words(t)
        if b and len(a & b) / len(a | b) >= threshold:
            return True
    return False


def audit_articles(articles, products):
    """Run check_article on every article against current prices. Returns {article id: notes}."""
    by_id = {p["id"]: p for p in products if not p.get("hidden")}
    changed = {}
    for art in articles:
        notes = check_article(art, by_id)
        if notes:
            changed[art.get("id")] = notes
    return changed
