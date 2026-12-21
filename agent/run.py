"""Agent: twice a day, refresh prices, add products in every category, write articles tied to them.

Usage:
  python agent/run.py                      # normal run
  python agent/run.py --links "URL1,URL2"  # add specific products (links or IDs)
  python agent/run.py --dry-run            # test without API keys (fake data)

Order of a run (token-lean): plan articles -> search (article keywords + rotating keywords)
-> one Claude call per category picks and writes 5 products -> coupons from those products
-> articles written from the products just added.
"""
import argparse
import json
import math
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ali import Ali, AliError, rating, orders, price  # noqa: E402
from writer import Writer  # noqa: E402
import checks  # noqa: E402
from coupons import parse_promo, active as coupon_active  # noqa: E402
from telegram import Telegram  # noqa: E402
from images import WHY, candidates as img_candidates, pick_image, probe  # noqa: E402

REFERER = ""
DROPS = []  # (product, old price) found by refresh() in this run
PRODUCTS_ALL = []  # the full catalog, for looking up article images  # the site loads images without a referrer; checks do the same
DATA = ROOT / "data"


ADMIN_HIDDEN = set()  # products hidden in the admin panel (data/overrides.json): never posted or written about
ADMIN_PINNED = set()  # products pinned in the admin panel: never deleted automatically


def load(name, default):
    f = DATA / name
    return json.loads(f.read_text("utf-8")) if f.exists() else default


def save(name, obj):
    DATA.mkdir(exist_ok=True)
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")


def log(*a):
    print(*a, flush=True)


def clean_list(v, n=6):
    return [str(x).strip() for x in (v or []) if str(x).strip()][:n] if isinstance(v, list) else []


def https(u):
    u = str(u or "")
    if u.startswith("//"):
        u = "https:" + u
    return u if u.startswith("https://") else ""


class FakeAli:
    """Stand-in for --dry-run."""
    seen = []

    def search(self, keywords, page=1, **_):
        rnd = random.Random(keywords + str(page))
        base = abs(hash(keywords + str(page))) % 10**6
        out = [{"product_id": str(1005000000000 + base * 100 + i), "product_title": f"{keywords} {rnd.choice(['pro','mini','set','2pcs','new'])} model {i}",
                "product_main_image_url": "https://ae01.alicdn.com/demo.jpg", "target_sale_price": str(rnd.randint(5, 380)),
                "evaluate_rate": f"{rnd.uniform(90, 99):.1f}%", "discount": f"{rnd.randint(0, 70)}%",
                "lastest_volume": rnd.randint(200, 20000), "promotion_link": f"https://s.click.aliexpress.com/e/_demo{i}",
                "promo_code_info": ({"promo_code": f"DEMO{i}{base % 97}", "code_value": f"On order over ILS 30 , get ILS {rnd.randint(4, 20)} off",
                                     "code_mini_spend": "30", "code_availabletime_end": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + rnd.randint(2, 20) * 86400))} if i % 4 == 0 else None)}
               for i in range(50)]
        FakeAli.seen += out
        return out

    def details(self, ids):
        return [{"product_id": str(i), "product_title": f"detail {i}", "target_sale_price": "33",
                 "evaluate_rate": "96%", "lastest_volume": 900, "product_main_image_url": "https://ae01.alicdn.com/x.jpg",
                 "promotion_link": "https://s.click.aliexpress.com/e/_demo"} for i in ids]


def verified_image(raw):
    """(img, thumb) that really load, or (None, None)."""
    if raw.get("_img"):
        return raw["_img"], raw.get("_thumb") or raw["_img"]
    return pick_image(img_candidates(raw), REFERER)


def type_key(title):
    """First two words of the Hebrew name: 'מתקן ייבוש', 'מחזיק מוצץ'. Two products with the same key are the same kind."""
    return " ".join(re.sub(r"[^\w\s]", "", str(title)).split()[:2])


def build_product(raw, cat, w):
    """A catalog entry from the API data and the written page (w)."""
    now = int(time.time() * 1000)
    return {
        "id": "ae-" + str(raw["product_id"]), "raw_title": str(raw.get("product_title", ""))[:200], "ali_id": str(raw["product_id"]),
        "store": "ali", "cat": cat["id"],
        "title": str(w.get("title") or raw.get("product_title", ""))[:90],
        "short": str(w.get("short", ""))[:140], "desc": str(w.get("desc", "")),
        "pros": clean_list(w.get("pros")), "cons": clean_list(w.get("cons"), 3),
        "specs": clean_list(w.get("specs"), 8), "tip": str(w.get("tip", "")),
        "keywords": clean_list(w.get("keywords"), 6),
        "url": https(raw.get("promotion_link")) or https(raw.get("product_detail_url")),
        "img": raw["_img"], "thumb": raw.get("_thumb") or raw["_img"],
        "price": price(raw), "rating": rating(raw), "orders": orders(raw), "ship": "",
        "created": now, "checked": now, "hidden": False, "coupon": parse_promo(raw),
        **({"video": https(raw["product_video_url"])} if raw.get("product_video_url") else {}),
    }


def refresh(ali, products, n):
    """Re-check prices, stock and images. Costs no Claude tokens: the AliExpress API answers 20 products per call."""
    live = sorted([p for p in products if p.get("store") == "ali" and p.get("ali_id")], key=lambda p: p.get("checked", 0))[:n]
    if not live:
        return
    got, unknown = {}, set()
    for i in range(0, len(live), 20):
        chunk = [p["ali_id"] for p in live[i:i + 20]]
        try:
            got.update({str(r["product_id"]): r for r in ali.details(chunk)})
        except Exception as e:  # an API or network error says nothing about these products
            unknown.update(chunk)
            log("  check failed for a batch:", e)
    now = int(time.time() * 1000)
    checked = [p for p in live if p["ali_id"] not in unknown]
    missing = [p for p in checked if p["ali_id"] not in got]
    # a burst of "missing" means the API had a bad moment, not that half the catalog sold out
    trust_missing = len(missing) <= max(5, len(checked) // 3)
    if not trust_missing:
        log(f"  {len(missing)} of {len(checked)} products missing in the API answer: not hiding them this time")
    no_img = []
    for p in checked:
        r = got.get(p["ali_id"])
        if not r:
            if trust_missing:
                p["checked"] = now
                hide(p, "stock", now)
            continue
        p["checked"] = now
        unhide(p)
        new_price = price(r) or p.get("price", 0)
        if new_price and new_price != p.get("price"):
            hist = p.setdefault("price_hist", [])
            hist.append([time.strftime("%Y-%m-%d"), new_price])
            del hist[:-30]
            if p.get("price") and new_price <= p["price"] * 0.85:
                DROPS.append((p, p["price"]))
        p["price"] = new_price
        p["rating"], p["orders"] = rating(r) or p.get("rating"), orders(r) or p.get("orders")
        p["coupon"] = parse_promo(r)
        p["url"] = https(r.get("promotion_link")) or p.get("url")
        if r.get("product_video_url"):  # the seller's own video: used for the demo videos (tools/demo.py)
            p["video"] = https(r["product_video_url"])
        else:
            p.pop("video", None)
        img, thumb = verified_image(r)
        if img:
            p["img"], p["thumb"] = img, thumb
        elif not probe(p.get("img"), REFERER):
            no_img.append(p)
    # a burst of failures means a network problem on this run, not broken products
    if no_img and len(no_img) <= max(3, len(checked) // 2):
        for p in no_img:
            hide(p, "image", now)
            log(f"  hidden (no working image): {p['title']}")
    log(f"checked {len(checked)} products ({len(unknown)} not reachable), hidden now: {sum(1 for p in products if p.get('hidden'))}")


def hide(p, reason, now):
    if not p.get("hidden"):
        p["hidden_since"] = now
    p["hidden"], p["hidden_reason"] = True, reason
    p.setdefault("hidden_since", now)


def unhide(p):
    p["hidden"] = False
    p.pop("hidden_reason", None)
    p.pop("hidden_since", None)


def prune(products, articles, days):
    """Products hidden by the checks for `days` days are deleted for good; their pages redirect to the category
    (data/removed.json -> _redirects). Products you pinned in the admin panel are never deleted."""
    now = int(time.time() * 1000)
    cutoff = now - days * 86400000
    for p in products:  # products hidden before this field existed start counting now
        if p.get("hidden") and not p.get("hidden_since"):
            p["hidden_since"] = now
    gone = [p for p in products if p.get("hidden") and p["hidden_since"] < cutoff and p["id"] not in ADMIN_PINNED]
    if not gone:
        return 0
    removed = load("removed.json", {})
    for p in gone:
        removed[p["id"]] = {"cat": p.get("cat"), "title": p.get("title", "")[:80], "at": now, "why": p.get("hidden_reason", "")}
    ids = {p["id"] for p in gone}
    products[:] = [p for p in products if p["id"] not in ids]
    for a in articles:  # article cards of deleted products simply disappear
        if a.get("products"):
            a["products"] = [i for i in a["products"] if i not in ids]
    save("removed.json", removed)
    log(f"removed {len(gone)} products that were unavailable for {days}+ days")
    return len(gone)


def guess_cat(raw, cats):
    text = " ".join(str(raw.get(k, "")) for k in ("product_title", "first_level_category_name", "second_level_category_name")).lower()
    best = max(cats, key=lambda c: sum(w in text for k in c["keywords"] for w in k.split()))
    return best



WORD = re.compile(r"[a-z0-9]+")


def words(t):
    return set(w for w in WORD.findall(str(t).lower()) if len(w) > 2)


def similar(a, b):
    a, b = words(a), words(b)
    return len(a & b) / max(1, len(a | b))


def score(r):
    """Quality score: rating matters most, then proven demand, then a real discount."""
    disc = 0.0
    try:
        disc = float(str(r.get("discount", "0")).strip("%")) / 100
    except ValueError:
        pass
    return (rating(r) - 90) * 0.6 + math.log10(max(orders(r), 1)) * 2 + min(disc, 0.6) * 2



def fix_images(ali, products):
    """Check every product's image (hidden ones too); repair from the gallery, otherwise hide it."""
    pool = [p for p in products if p.get("hidden_reason") != "stock"]
    bad = [p for p in pool if not probe(p.get("img"), REFERER)]
    log(f"image check: {len(bad)} of {len(pool)} do not load")
    report = {"checked": len(pool), "broken": len(bad), "fixed": [], "hidden": [], "restored": [],
              "why": {p["id"]: WHY.get(p.get("img"), "") for p in bad}}
    if pool and len(bad) > 0.6 * len(pool):
        log("too many failures, probably a network problem on this run: changing nothing")
        report["aborted"] = True
        return report
    for p in pool:
        if p not in bad and p.get("hidden"):
            p["hidden"] = False
            p.pop("hidden_reason", None)
            report["restored"].append(p["id"])
    got = {}
    ids = [p["ali_id"] for p in bad if p.get("ali_id")]
    if ids:
        try:
            got = {str(r["product_id"]): r for r in ali.details(ids)}
        except AliError as e:
            log("details failed:", e)
    for p in bad:
        r = got.get(p.get("ali_id"))
        img, thumb = verified_image(r) if r else (None, None)
        if img:
            p["img"], p["thumb"] = img, thumb
            p["hidden"] = False
            p.pop("hidden_reason", None)
            report["fixed"].append(p["id"])
        else:
            p["hidden"], p["hidden_reason"] = True, "image"
            report["hidden"].append(p["id"])
    for p in products:
        if not p.get("hidden") and not p.get("thumb"):
            _, t = pick_image([p["img"]], REFERER)
            p["thumb"] = t or p["img"]
    log(f"fixed {len(report['fixed'])}, restored {len(report['restored'])}, hidden {len(report['hidden'])}")
    return report


def next_keywords(cat, state, writer, k):
    """Rotate through a category's search terms; ask Claude for more only when the list runs out."""
    kw = state.setdefault("kw", {}).setdefault(cat["id"], {"extra": [], "used": []})
    allk = cat["keywords"] + kw["extra"]
    pool = [x for x in allk if x not in kw["used"]]
    if len(pool) < k:
        try:
            fresh = [x for x in writer.keywords(cat["name"], allk) if x not in allk]
            kw["extra"] = (kw["extra"] + fresh)[-40:]
            log(f"  new keywords for {cat['id']}: {fresh}")
        except Exception as e:
            log("  keyword ideas failed:", e)
        kw["used"] = []
        pool = cat["keywords"] + kw["extra"]
    pick = pool[:k]
    kw["used"] += pick
    return pick


def blocked_re(q):
    return re.compile(r"\b(" + "|".join(re.escape(w) for w in q["blocked_words"]) + r")\b", re.I)


def candidates_for(cat, raws, products, q, blocked, have, limit):
    """Best unseen, good-quality products for a category: scored, de-duplicated, with a working image."""
    titles = [p.get("raw_title") or p.get("title", "") for p in products if p.get("cat") == cat["id"]]
    seen, out, per_kw = set(), [], {}
    cap = max(3, limit // 4)  # no single search term may fill the list: keeps the product types varied
    for r in sorted(raws, key=lambda r: score(r) + (3 if (parse_promo(r) or {}).get("value_ils", 0) >= 3 else 0), reverse=True):
        pid = str(r.get("product_id"))
        t = str(r.get("product_title", ""))
        if pid in have or pid in seen or not https(r.get("promotion_link")):
            continue
        if rating(r) < q["min_rating_percent"] or orders(r) < q["min_orders"] or not (q["min_price_ils"] <= price(r) <= q["max_price_ils"]):
            continue
        if blocked.search(t.lower()) or any(w in t.lower() for w in cat.get("blocked", [])) or any(similar(t, x) >= q["similarity_limit"] for x in titles):
            continue
        if per_kw.get(r.get("_kw"), 0) >= cap:
            continue
        seen.add(pid)
        img, thumb = verified_image(r)
        if not img:
            continue
        r["_img"], r["_thumb"] = img, thumb
        r["_coupon"] = bool(parse_promo(r))
        per_kw[r.get("_kw")] = per_kw.get(r.get("_kw"), 0) + 1
        out.append(r)
        titles.append(t)
        if len(out) >= limit:
            break
    return out


def plan_wanted(writer, cfg, wanted):
    """Turn up to 3 pending visitor searches into extra search terms for this run."""
    pending = [w for w in wanted if not w.get("done")][:3]
    if not pending:
        return {}
    try:
        mapped = writer.wanted([w["term"] for w in pending], cfg["categories"])
    except Exception as e:
        log("wanted searches failed:", e)
        return {}
    extra = {}
    for w in pending:
        m = mapped.get(w["term"]) or {}
        if not m.get("cat") or not m.get("keywords"):
            w["done"], w["found"] = int(time.time() * 1000), 0  # not something we can or should add
            log(f"  wanted '{w['term']}': skipped")
            continue
        w["_kws"] = m["keywords"]
        e = extra.setdefault(m["cat"], {"keywords": [], "terms": []})
        e["keywords"] += m["keywords"]
        e["terms"].append(w["term"])
        log(f"  wanted '{w['term']}' -> {m['cat']} {m['keywords']}")
    return extra


def close_wanted(wanted, added):
    now = int(time.time() * 1000)
    for w in wanted:
        kws = w.pop("_kws", None)
        if kws is not None:
            w["done"], w["found"] = now, sum(1 for p in added if p.get("found_by") in kws)


def add_products(ali, writer, cfg, products, state, plan, per_cat, extra_kws=None):
    q = cfg["quality"]
    blocked = blocked_re(q)
    have = {p.get("ali_id") for p in products}
    topic_by_cat = {a["cat"]: a for a in plan}
    added, jobs, slices, gathered = [], {}, {}, {}
    for cat in cfg["categories"]:
        want = (extra_kws or {}).get(cat["id"], {"keywords": [], "terms": []})
        kws = list(want["keywords"]) + list(topic_by_cat.get(cat["id"], {}).get("keywords", []))
        kws += next_keywords(cat, state, writer, max(1, cfg.get("keywords_per_category", 3) - len(kws)))
        raws = []
        for kw in kws:
            for page in range(1, cfg.get("pages_per_keyword", 2) + 1):
                try:
                    found = ali.search(kw, max_price_ils=q["max_price_ils"], page=page)
                    for r in found:
                        r["_kw"] = kw
                    raws += found
                except AliError as e:
                    log("  search failed:", kw, e)
        limit = max(q["candidates_for_ai"], per_cat * 2)
        cands = candidates_for(cat, raws, products, q, blocked, have, limit)
        # too few good candidates for a full quota: try up to 2 more search terms
        for _ in range(2 + per_cat // 5):
            if len(cands) >= per_cat + 3:
                break
            for kw in next_keywords(cat, state, writer, 1):
                try:
                    found = ali.search(kw, max_price_ils=q["max_price_ils"], page=1)
                    for r in found:
                        r["_kw"] = kw
                    raws += found
                except AliError as e:
                    log("  search failed:", kw, e)
            cands = candidates_for(cat, raws, products, q, blocked, have, limit)
        if want["keywords"]:  # candidates for visitor requests go first, so the writer sees them
            first = [r for r in cands if r.get("_kw") in want["keywords"]][:3]
            cands = first + [r for r in cands if r not in first]
        if not cands:
            log(f"  {cat['id']}: no good candidates ({len(raws)} scanned)")
            continue
        topic = topic_by_cat.get(cat["id"], {}).get("topic", "")
        if want["terms"]:  # visitors searched for these and found nothing: prefer a fitting product
            topic = (topic + "; " if topic else "") + "מבקרים חיפשו ולא מצאו: " + ", ".join(want["terms"]) + " – אם יש מועמד מתאים, כלול אותו"
        titles = [p["title"] for p in products if p.get("cat") == cat["id"]]
        # one request per 5 products, each with its own slice of candidates; all categories go out in one batch
        left, pool, j = per_cat, list(cands), 0
        while left > 0 and pool:
            k = min(5, left)
            batch = pool[: max(12, k * 2)]
            jobs[(cat["id"], j)] = None if writer.dry else writer.pick_job(cat["name"], batch, titles, k, topic)
            slices[(cat["id"], j)] = (batch, k)
            pool = [r for r in pool if r not in batch]
            left, j = left - k, j + 1
        gathered[cat["id"]] = (cands, len(raws))

    answers = {} if writer.dry else writer.run_many(jobs)
    for cat in cfg["categories"]:
        if cat["id"] not in gathered:
            continue
        cands, scanned = gathered[cat["id"]]
        pages = {}
        for key, (batch, k) in slices.items():
            if key[0] != cat["id"]:
                continue
            try:
                pages.update(writer.read_pages(answers.get(key), batch, k))
            except Exception as e:
                log(f"  {cat['id']}: writer failed:", e)
        n = 0
        kinds = {type_key(p["title"]) for p in products if p.get("cat") == cat["id"]}
        for r in cands:
            w = pages.get(str(r["product_id"]))
            if not w or n >= per_cat:
                continue
            if type_key(w.get("title")) in kinds:
                log(f"  skipped same kind: {w.get('title')}")
                continue
            kinds.add(type_key(w.get("title")))
            p = build_product(r, cat, w)
            p["found_by"] = r.get("_kw", "")
            products.append(p)
            have.add(p["ali_id"])
            added.append(p)
            n += 1
        log(f"+ {cat['id']}: {n} products ({scanned} scanned, {len(cands)} candidates)")
    return added


def add_links(ali, writer, cfg, products, links):
    ids = re.findall(r"(\d{9,})", links or "")
    have = {p.get("ali_id") for p in products}
    ids = [i for i in dict.fromkeys(ids) if i not in have]
    if not ids:
        return []
    by_cat = {}
    for r in ali.details(ids):
        img, thumb = verified_image(r)
        if not img:
            log(f"  skipped manual product {r.get('product_id')}: image does not load")
            continue
        r["_img"], r["_thumb"] = img, thumb
        by_cat.setdefault(guess_cat(r, cfg["categories"])["id"], []).append(r)
    added = []
    cats = {c["id"]: c for c in cfg["categories"]}
    for cid, raws in by_cat.items():
        pages = writer.pick_and_write(cats[cid]["name"], raws, [], len(raws))
        for r in raws:
            w = pages.get(str(r["product_id"]))
            if w:
                p = build_product(r, cats[cid], w)
                products.append(p)
                added.append(p)
                log(f"+ manual product [{cid}] {p['title']}")
    return added


def build_coupons(products):
    """Coupons shown on the site: active codes on visible catalog products, one card per code."""
    now = int(time.time() * 1000)
    out, codes = [], set()
    for p in sorted(products, key=lambda p: -((p.get("coupon") or {}).get("value_ils") or 0)):
        c = p.get("coupon")
        if p.get("hidden") or not c or not c.get("code") or c["code"] in codes:
            continue
        c = {**c, "seen": now}
        if (c.get("value_ils") or 3) < 3 or not coupon_active(c, now):
            continue
        codes.add(c["code"])
        out.append({**c, "product_id": p.get("ali_id"), "title": p["title"], "img": p.get("thumb") or p["img"],
                    "link": p.get("url"), "cat": p["cat"], "price": p.get("price", 0), "page": p["id"]})
    return out


def write_articles(writer, cfg, products, articles, plan, added):
    """One article per planned topic, built on products from its category (this run's first)."""
    cats = {c["id"]: c for c in cfg["categories"]}
    appear = {}
    for a in articles:
        for i in a.get("products") or []:
            appear[i] = appear.get(i, 0) + 1
    new_ids = {p["id"] for p in added}
    out, ready = [], []
    for item in plan:
        pool = [p for p in products if p.get("cat") == item["cat"] and not p.get("hidden") and p["id"] not in ADMIN_HIDDEN]
        if len(pool) < 3:
            continue
        ready.append((item, sorted(pool, key=lambda p: (p["id"] not in new_ids, appear.get(p["id"], 0), -p.get("created", 0)))[:14]))
    if writer.dry:
        answers = {i: writer.article(it["topic"], cats[it["cat"]]["name"], c, it.get("style", ""), it.get("query", "")) for i, (it, c) in enumerate(ready)}
    else:
        answers = writer.run_many({i: writer.article_job(it["topic"], cats[it["cat"]]["name"], c, it.get("style", ""), it.get("query", ""))
                                   for i, (it, c) in enumerate(ready)})
    for i, (item, cands) in enumerate(ready):
        cid, a = item["cat"], answers.get(i)
        if not isinstance(a, dict):
            log("article failed:", a)
            continue
        valid = {p["id"] for p in cands}
        body = str(a.get("body", ""))
        ids = [x for x in dict.fromkeys(re.findall(r"\[\[([\w-]+)\]\]", body)) if x in valid]
        body = re.sub(r"\[\[([\w-]+)\]\]", lambda m: m.group(0) if m.group(1) in valid else "", body)
        if len(ids) < 2:
            log("article skipped (too few products):", item["topic"])
            continue
        title = str(a.get("title") or item["topic"])[:120]
        if checks.is_duplicate(title, [x.get("title", "") for x in articles]):
            log("article skipped (duplicate of an existing title):", title)
            continue
        art = {"id": "a-" + time.strftime("%Y%m%d") + "-" + format(random.randrange(36**4), "x"),
               "kind": "article", "store": "", "cat": cid,
               "title": title, "excerpt": str(a.get("excerpt", ""))[:220],
               "body": body, "products": ids, "style": item.get("style", ""), "query": item.get("query", ""),
               "created": int(time.time() * 1000)}
        notes = checks.check_article(art, {p["id"]: p for p in products if not p.get("hidden")})
        if notes:
            log("article fixed:", art["title"], "|", "; ".join(notes))
        if len(art["products"]) < 2:
            log("article skipped (too few products after checks):", art["title"])
            continue
        articles.insert(0, art)
        for x in ids:
            appear[x] = appear.get(x, 0) + 1
        out.append(art)
        if item.get("_backlog") is not None:
            item["_backlog"]["done"], item["_backlog"]["article"] = art["created"], art["id"]
        log(f"+ article [{cid}] {art['title']}")
    return out


def post_telegram(tg, cfg, added, arts):
    added = [p for p in added if p["id"] not in ADMIN_HIDDEN]
    """The run's best finds (one per category), real price drops, and new articles."""
    tcfg = cfg.get("telegram", {})
    if not tg.on:
        return
    def worth(p):
        c = (p.get("coupon") or {}).get("value_ils") or 0
        return (p.get("rating") or 0) / 10 + math.log10(max(p.get("orders") or 1, 1)) * 2 + min(c, 30) / 5
    best, cats = [], set()
    for p in sorted(added, key=worth, reverse=True):
        if p["cat"] not in cats:
            cats.add(p["cat"])
            best.append(p)
    for p in best[: tcfg.get("products_per_run", 5)]:
        tg.product(p)
    drops = sorted([d for d in DROPS if d[0]["id"] not in ADMIN_HIDDEN], key=lambda d: (d[0].get("orders") or 0), reverse=True)
    for p, old in drops[: tcfg.get("drops_per_run", 2)]:
        if (p.get("orders") or 0) >= 300 and not p.get("hidden"):
            tg.product({**p, "was": old}, headline=f"ירד במחיר: ₪{int(old)} ← ₪{int(p['price'])}")
    by_id = {p["id"]: p for p in PRODUCTS_ALL}
    for a in arts[: tcfg.get("articles_per_run", 1)]:
        imgs = [by_id[i]["img"] for i in a.get("products") or [] if i in by_id and by_id[i].get("img")]
        tg.article(a, imgs[0] if imgs else "")
    log(f"telegram: {tg.sent} posts" + (f", errors: {tg.errors[:2]}" if tg.errors else ""))


def style_for(name, styles):
    return next((s for s in styles if s.startswith(name or "-")), styles[0])


def from_backlog(writer, cfg, articles, last, n):
    """Topics from data/topics.json (written around Google searches; you can add more in the panel) come first.
    One per category, least recently written categories first. Costs no planning tokens."""
    topics = load("topics.json", [])
    cats = {c["id"] for c in cfg["categories"]}
    titles = [a.get("title", "") for a in articles]
    pending = [t for t in topics if not t.get("done") and not checks.is_duplicate(t["topic"], titles)]
    need_kw = [t for t in pending if not t.get("keywords") or t.get("cat") not in cats][:3]
    if need_kw:  # added by hand: one small call for category + search terms
        try:
            mapped = writer.topic_keywords([t["topic"] for t in need_kw], cfg["categories"])
            for t in need_kw:
                m = mapped.get(t["topic"]) or {}
                if m.get("cat") and m.get("keywords"):
                    t["cat"], t["keywords"] = m["cat"], m["keywords"]
                else:
                    t["done"] = int(time.time() * 1000)  # not a fit for the site
        except Exception as e:
            log("topic keywords failed:", e)
    ready = [t for t in pending if not t.get("done") and t.get("cat") in cats and t.get("keywords")]
    ready.sort(key=lambda t: (not t.get("admin"), last.get(t["cat"], 0), random.random()))
    plan, used = [], set()
    for t in ready:
        if t["cat"] in used:
            continue
        plan.append({"cat": t["cat"], "topic": t["topic"], "query": t.get("query", ""), "keywords": t["keywords"][:2],
                     "style": style_for(t.get("style"), cfg["article_styles"]), "_backlog": t})
        used.add(t["cat"])
        if len(plan) >= n:
            break
    save("topics.json", topics)
    return plan


def plan_articles(writer, cfg, articles, state, n):
    """Topics from the backlog first, then Claude plans the rest around what people search for."""
    if n <= 0:
        return []
    last = state.setdefault("art_cat_last", {})
    plan = from_backlog(writer, cfg, articles, last, n)
    if len(plan) < n:
        taken = {a["cat"] for a in plan}
        order = sorted([c for c in cfg["categories"] if c["id"] not in taken], key=lambda c: (last.get(c["id"], 0), random.random()))[: max(n + 2, 5)]
        try:
            plan += writer.plan(order, [a.get("title", "") for a in articles if a.get("kind") != "guide"], cfg["article_styles"], n - len(plan))
        except Exception as e:
            log("planning failed:", e)
    for a in plan:
        last[a["cat"]] = int(time.time())
    for a in plan:
        log(f"  plan [{a['cat']}] {a['topic']} {a['keywords']}")
    return plan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--links", default="")
    ap.add_argument("--products", type=int, help="products per category")
    ap.add_argument("--articles", type=int)
    ap.add_argument("--fix-images", action="store_true")
    ap.add_argument("--refresh-all", action="store_true")
    ap.add_argument("--telegram-test", action="store_true", help="post the newest products to Telegram and stop")
    ap.add_argument("--only", default="", help="category id: run only for this category")
    a = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
    if a.only:
        cfg["categories"] = [c for c in cfg["categories"] if c["id"] == a.only] or cfg["categories"]
    products, articles, state = load("products.json", []), load("articles.json", []), load("state.json", {})
    ov = load("overrides.json", {})
    ADMIN_HIDDEN.update(k for k, v in (ov.get("products") or {}).items() if v.get("hidden"))
    ADMIN_PINNED.update(k for k, v in (ov.get("products") or {}).items() if v.get("pin"))
    PRODUCTS_ALL[:] = products
    ali = FakeAli() if a.dry_run else Ali()
    writer = Writer(cfg, dry=a.dry_run)
    global pick_image, probe
    if a.dry_run:  # no network in tests: treat every image as working
        pick_image = lambda urls, ref="": (urls[0], urls[0]) if urls else (None, None)
        probe = lambda u, ref="": bool(u)
    if a.telegram_test:
        tg = Telegram(cfg["site_url"], dry=a.dry_run)
        newest = sorted([p for p in products if not p.get("hidden") and p["id"] not in ADMIN_HIDDEN], key=lambda p: -p.get("created", 0))[:20]
        post_telegram(tg, {**cfg, "telegram": {**cfg.get("telegram", {}), "products_per_run": 3, "drops_per_run": 0}}, newest,
                      [x for x in articles if x.get("kind") != "guide"][:1])
        state["telegram_test"] = {"at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "sent": tg.sent, "errors": tg.errors[:3]}
        save("state.json", state)
        return
    if a.fix_images:
        save("image_report.json", fix_images(ali, products))

    try:
        refresh(ali, products, len(products) if a.refresh_all else cfg["refresh_per_run"])
        prune(products, articles, cfg.get("remove_after_days", 21))
    except AliError as e:
        log("refresh failed:", e)
    manual = add_links(ali, writer, cfg, products, a.links)
    n_art = cfg["articles_per_run"] if a.articles is None else a.articles
    per_cat = cfg["products_per_category"] if a.products is None else a.products
    plan = plan_articles(writer, cfg, articles, state, n_art)
    wanted = load("wanted.json", [])
    extra = plan_wanted(writer, cfg, wanted) if per_cat > 0 else {}
    added = add_products(ali, writer, cfg, products, state, plan, per_cat, extra) if per_cat > 0 else []
    if wanted:
        close_wanted(wanted, added)
        save("wanted.json", wanted)
    arts = write_articles(writer, cfg, products, articles, plan, added) if n_art > 0 else []
    if any(x.get("_backlog") is not None for x in plan):
        topics = load("topics.json", [])
        by_topic = {t["topic"]: t for t in topics}
        for x in plan:
            b = x.get("_backlog")
            if b is not None and b["topic"] in by_topic:
                t = by_topic[b["topic"]]
                t["tries"] = t.get("tries", 0) + 1
                if b.get("done"):
                    t["done"], t["article"] = b["done"], b.get("article")
                elif t["tries"] >= 2:  # two failed attempts (no fitting products): give up on it
                    t["done"] = int(time.time() * 1000)
        save("topics.json", topics)
    coupons = build_coupons(products)
    tg = Telegram(cfg["site_url"], dry=a.dry_run)
    try:
        post_telegram(tg, cfg, added + manual, arts)
    except Exception as e:
        log("telegram failed:", e)

    state["last_run"] = {"at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "products": len(manual) + len(added),
                         "by_category": {c["id"]: sum(1 for p in added if p["cat"] == c["id"]) for c in cfg["categories"]},
                         "articles": [x["title"] for x in arts], "coupons": len(coupons), "claude": writer.usage,
                         "telegram": {"sent": tg.sent, "errors": tg.errors[:3]},
                         "last_bad_answer": writer.last_bad}
    save("coupons.json", coupons)
    save("products.json", products)
    for aid, notes in checks.audit_articles(articles, products).items():  # prices change: re-check every article
        log("article re-checked:", aid, "|", "; ".join(notes))
    save("articles.json", articles)
    save("state.json", state)
    u = writer.usage
    log(f"done: {len(manual) + len(added)} new products, {len(arts)} new articles, {len(coupons)} coupons, "
        f"total {len(products)} / {len(articles)}. Claude: {u['calls']} calls, {u['input']} in / {u['output']} out tokens")


if __name__ == "__main__":
    main()
