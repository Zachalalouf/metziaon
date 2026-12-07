"""Daily agent: refresh prices, add new AliExpress products, write articles.

Usage:
  python agent/run.py                      # normal daily run
  python agent/run.py --links "URL1,URL2"  # add specific products (links or IDs)
  python agent/run.py --dry-run            # test without API keys (fake data)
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
from coupons import parse_promo, active as coupon_active  # noqa: E402
from images import WHY, candidates as img_candidates, pick_image, probe  # noqa: E402

REFERER = ""  # set from config in main()


class NoImage(Exception):
    pass

DATA = ROOT / "data"


def load(name, default):
    f = DATA / name
    return json.loads(f.read_text("utf-8")) if f.exists() else default


def save(name, obj):
    DATA.mkdir(exist_ok=True)
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")


def log(*a):
    print(*a, flush=True)


def clean_list(v, n=6):
    return [str(x).strip() for x in (v or []) if str(x).strip()][:n]


def https(u):
    u = str(u or "")
    if u.startswith("//"):
        u = "https:" + u
    return u if u.startswith("https://") else ""


class FakeAli:
    """Stand-in for --dry-run."""
    def search(self, keywords, **_):
        rnd = random.Random(keywords)
        base = abs(hash(keywords)) % 10**6
        return [{"product_id": str(1005000000000 + base * 10 + i), "product_title": f"{keywords} {rnd.choice(['pro','mini','set','2pcs','new'])} model {i}",
                 "product_main_image_url": "https://ae01.alicdn.com/demo.jpg", "target_sale_price": str(rnd.randint(5, 500)),
                 "evaluate_rate": f"{rnd.uniform(85, 99):.1f}%", "discount": f"{rnd.randint(0, 70)}%",
                 "lastest_volume": rnd.randint(50, 20000), "promotion_link": f"https://s.click.aliexpress.com/e/_demo{i}",
                 "promo_code_info": ({"promo_code": f"DEMO{i}{base % 97}", "code_value": f"US ${rnd.randint(1, 8)}.00", "code_mini_spend": f"US ${rnd.randint(10, 40)}.00",
                                      "code_availability_end_time_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + rnd.randint(1, 20) * 86400))} if i % 3 == 0 else None)}
                for i in range(20)]

    def details(self, ids):
        return [{"product_id": str(i), "product_title": f"detail {i}", "target_sale_price": "33",
                 "evaluate_rate": "96%", "lastest_volume": 900,
                 "promotion_link": "https://s.click.aliexpress.com/e/_demo"} for i in ids]


def verified_image(raw):
    """(img, thumb) that really load, or (None, None)."""
    if raw.get("_img"):
        return raw["_img"], raw.get("_thumb") or raw["_img"]
    return pick_image(img_candidates(raw), REFERER)


def make_product(raw, cat, writer):
    img, thumb = verified_image(raw)
    if not img:
        raise NoImage(raw.get("product_id"))
    w = writer.product(raw, cat["name"])
    now = int(time.time() * 1000)
    return {
        "id": "ae-" + str(raw["product_id"]), "raw_title": str(raw.get("product_title", ""))[:200], "ali_id": str(raw["product_id"]), "store": "ali", "cat": cat["id"],
        "title": str(w.get("title") or raw.get("product_title", ""))[:90],
        "short": str(w.get("short", ""))[:140], "desc": str(w.get("desc", "")),
        "pros": clean_list(w.get("pros")), "cons": clean_list(w.get("cons"), 3),
        "specs": clean_list(w.get("specs"), 10), "tip": str(w.get("tip", "")),
        "keywords": clean_list(w.get("keywords"), 6),
        "url": https(raw.get("promotion_link")) or https(raw.get("product_detail_url")),
        "img": img, "thumb": thumb,
        "price": price(raw), "rating": rating(raw), "orders": orders(raw),
        "ship": (f"בערך {raw['ship_to_days']} ימים" if str(raw.get("ship_to_days", "")).isdigit() else ""),
        "created": now, "checked": now, "hidden": False, "coupon": parse_promo(raw),
    }


def refresh(ali, products, n):
    live = sorted([p for p in products if p.get("store") == "ali" and p.get("ali_id")], key=lambda p: p.get("checked", 0))[:n]
    if not live:
        return
    got = {str(r["product_id"]): r for r in ali.details([p["ali_id"] for p in live])}
    now = int(time.time() * 1000)
    no_img = []
    for p in live:
        r = got.get(p["ali_id"])
        p["checked"] = now
        if not r:
            p["hidden"], p["hidden_reason"] = True, "stock"
            continue
        p["hidden"] = False
        p.pop("hidden_reason", None)
        p["price"] = price(r) or p.get("price", 0)
        p["rating"], p["orders"] = rating(r) or p.get("rating"), orders(r) or p.get("orders")
        p["coupon"] = parse_promo(r)
        p["url"] = https(r.get("promotion_link")) or p.get("url")
        img, thumb = verified_image(r)
        if img:
            p["img"], p["thumb"] = img, thumb
        elif not probe(p.get("img"), REFERER):
            no_img.append(p)
    # a burst of failures means a network problem on this run, not broken products
    if no_img and len(no_img) <= max(3, len(live) // 2):
        for p in no_img:
            p["hidden"], p["hidden_reason"] = True, "image"
            log(f"  hidden (no working image): {p['title']}")
    log(f"refreshed {len(live)} products, hidden now: {sum(1 for p in products if p.get('hidden'))}")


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


def passes(r, q, blocked):
    t = str(r.get("product_title", "")).lower()
    return (rating(r) >= q["min_rating_percent"] and orders(r) >= q["min_orders"]
            and q["min_price_ils"] <= price(r) <= q["max_price_ils"]
            and https(r.get("promotion_link")) and img_candidates(r)
            and not blocked.search(t))


def next_keywords(cat, state, writer, k=2):
    """Rotate through keywords in order; when all are used, ask Claude for fresh ones."""
    kw = state.setdefault("kw", {}).setdefault(cat["id"], {"extra": [], "used": []})
    pool = [x for x in cat["keywords"] + kw["extra"] if x not in kw["used"]]
    if len(pool) < k:
        try:
            fresh = [x for x in writer.keywords(cat["name"], cat["keywords"] + kw["extra"]) if x not in kw["extra"]]
            kw["extra"] += fresh
            log(f"  new keywords for {cat['id']}: {fresh}")
        except Exception as e:
            log("  keyword ideas failed:", e)
        kw["used"] = []
        pool = [x for x in cat["keywords"] + kw["extra"]]
    pick = pool[:k]
    kw["used"] += pick
    return pick


def category_order(cfg, products, state):
    """Categories with the fewest products and the longest wait go first."""
    count = {c["id"]: 0 for c in cfg["categories"]}
    for p in products:
        if not p.get("hidden") and p.get("cat") in count:
            count[p["cat"]] += 1
    last = state.get("cat_last", {})
    return sorted(cfg["categories"], key=lambda c: (count[c["id"]], last.get(c["id"], 0), random.random()))


def add_new(ali, writer, cfg, products, state, n):
    q = cfg["quality"]
    blocked = re.compile(r"\b(" + "|".join(re.escape(w) for w in q["blocked_words"]) + r")\b", re.I)
    have = {p.get("ali_id") for p in products}
    order = category_order(cfg, products, state)
    # one product per category per round, so every run spreads across categories
    plan = [order[i % len(order)] for i in range(n)]
    added = []
    for cat in plan:
        cat_titles = [p.get("raw_title") or p.get("title", "") for p in products if p.get("cat") == cat["id"]]
        found = []
        for kw in next_keywords(cat, state, writer):
            try:
                found += ali.search(kw, max_price_ils=q["max_price_ils"])
            except AliError as e:
                log("  search failed:", kw, e)
        seen, cands = set(), []
        for r in sorted(found, key=score, reverse=True):
            pid = str(r.get("product_id"))
            if pid in have or pid in seen or not passes(r, q, blocked):
                continue
            if any(similar(r.get("product_title", ""), t) >= q["similarity_limit"] for t in cat_titles):
                continue
            seen.add(pid)
            img, thumb = verified_image(r)
            if not img:
                log(f"  skipped (image does not load): {pid}")
                continue
            r["_img"], r["_thumb"] = img, thumb
            cands.append(r)
            if len(cands) >= q["candidates_for_ai"]:
                break
        state.setdefault("cat_last", {})[cat["id"]] = int(time.time())
        if not cands:
            log(f"  no good candidates in {cat['id']}")
            continue
        try:
            picks = writer.pick(cat["name"], cands, [p["title"] for p in products if p.get("cat") == cat["id"]], 1)
        except Exception as e:
            log("  picker failed, using top score:", e)
            picks = [str(cands[0]["product_id"])]
        for r in cands:
            if str(r["product_id"]) not in picks:
                continue
            try:
                p = make_product(r, cat, writer)
            except Exception as e:
                log("  writer failed:", e)
                continue
            products.append(p)
            have.add(p["ali_id"])
            added.append(p)
            log(f"+ product [{cat['id']}] {p['title']}  (score {score(r):.1f})")
    return added


def add_links(ali, writer, cfg, products, links):
    ids = re.findall(r"(\d{9,})", links or "")
    have = {p.get("ali_id") for p in products}
    ids = [i for i in dict.fromkeys(ids) if i not in have]
    if not ids:
        return []
    added = []
    for r in ali.details(ids):
        cat = guess_cat(r, cfg["categories"])
        try:
            p = make_product(r, cat, writer)
        except NoImage:
            log(f"  skipped manual product {r.get('product_id')}: image does not load")
            continue
        products.append(p)
        added.append(p)
        log(f"+ manual product [{cat['id']}] {p['title']}")
    return added


def write_articles(writer, cfg, products, articles, state, n):
    visible = [p for p in products if not p.get("hidden")]
    cats = {c["id"]: c for c in cfg["categories"]}
    used_topics = set(state.get("topics_used", []))
    titles = [a.get("title", "") for a in articles]
    appear = {}
    for a in articles:
        for i in a.get("products") or []:
            appear[i] = appear.get(i, 0) + 1
    styles = cfg["article_styles"]
    last = state.setdefault("art_cat_last", {})
    by_cat = {}
    for p in visible:
        by_cat.setdefault(p["cat"], []).append(p)
    # categories ready for an article (4+ products), least recently written first
    ready = sorted([c for c in by_cat if len(by_cat[c]) >= 4 and c in cats], key=lambda c: (last.get(c, 0), random.random()))
    runs = state.get("article_runs", 0)
    out = []
    for i in range(n):
        # every 5th article spans categories; also used while no category has 4 products yet
        general = len(visible) >= 6 and ((runs + i) % 5 == 4 or (not ready and i == 0))
        if general:
            cid, cname = "", "כללי"
            pool = visible
            topics = [t for t in cfg.get("general_topics", []) if t not in used_topics]
        else:
            if not ready:
                break
            cid = ready.pop(0)
            cname = cats[cid]["name"]
            pool = by_cat[cid]
            topics = [t for t in cats[cid].get("topics", []) if t not in used_topics]
        style = styles[(state.get("style_i", 0)) % len(styles)]
        state["style_i"] = state.get("style_i", 0) + 1
        try:
            topic = topics[0] if topics else writer.topic(cname, style, titles)
        except Exception as e:
            log("topic failed:", e)
            continue
        # products not yet featured in articles first, then by newest
        cands = sorted(pool, key=lambda p: (appear.get(p["id"], 0), -p.get("created", 0)))[:20]
        try:
            a = writer.article(topic, cname, cands, style)
        except Exception as e:
            log("article failed:", e)
            continue
        valid = {p["id"] for p in cands}
        body = str(a.get("body", ""))
        ids = [x for x in dict.fromkeys(re.findall(r"\[\[([\w-]+)\]\]", body)) if x in valid]
        body = re.sub(r"\[\[([\w-]+)\]\]", lambda m: m.group(0) if m.group(1) in valid else "", body)
        if len(ids) < 2:
            log("article skipped (too few products):", topic)
            continue
        pc = [next(p["cat"] for p in cands if p["id"] == x) for x in ids]
        art = {"id": "a-" + time.strftime("%Y%m%d") + "-" + format(random.randrange(36**4), "x"),
               "kind": "article", "store": "", "cat": cid or max(set(pc), key=pc.count),
               "title": str(a.get("title") or topic)[:120], "excerpt": str(a.get("excerpt", ""))[:220],
               "body": body, "products": ids, "style": style, "created": int(time.time() * 1000)}
        articles.insert(0, art)
        titles.append(art["title"])
        for x in ids:
            appear[x] = appear.get(x, 0) + 1
        state.setdefault("topics_used", []).append(topic)
        used_topics.add(topic)
        if cid:
            last[cid] = int(time.time())
        out.append(art)
        log(f"+ article [{cid or 'general'}] {art['title']}")
    state["article_runs"] = runs + len(out)
    return out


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


def collect_coupons(ali, writer, cfg, products, coupons, state):
    """Scan a keyword per category for products that carry a promo code; keep the good ones."""
    q = cfg["quality"]
    cc = cfg.get("coupons", {})
    now = int(time.time() * 1000)
    by_key = {(c["product_id"], c["code"]): c for c in coupons}
    catalog = {p.get("ali_id"): p for p in products if not p.get("hidden")}
    blocked = re.compile(r"\b(" + "|".join(re.escape(w) for w in q["blocked_words"]) + r")\b", re.I)
    # codes already attached to catalog products
    for p in catalog.values():
        c = p.get("coupon")
        if c and c.get("code"):
            k = (p["ali_id"], c["code"])
            by_key[k] = {**by_key.get(k, {}), **c, "product_id": p["ali_id"], "title": p["title"], "img": p.get("thumb") or p["img"],
                         "link": p.get("url"), "cat": p["cat"], "price": p.get("price", 0), "page": p["id"], "seen": now}
    fresh = []
    idx = state.get("coupon_kw", 0)
    pool = []
    for cat in cfg["categories"]:
        for j in range(cc.get("keywords_per_category", 2)):
            kw = cat["keywords"][(idx * 2 + j) % len(cat["keywords"])]
            for page in range(1, cc.get("pages", 2) + 1):
                try:
                    pool += [(r, cat) for r in ali.search(kw, max_price_ils=q["max_price_ils"], page=page)]
                except AliError as e:
                    log("  coupon search failed:", kw, e)
    # products seen earlier in this run (new-product searches) count too
    for r in getattr(ali, "seen", []):
        pool.append((r, guess_cat(r, cfg["categories"])))
    log(f"  scanning {len(pool)} products for coupons, {sum(1 for r, _ in pool if r.get('promo_code_info'))} carry a code")
    for r, cat in pool:
        if True:
            c = parse_promo(r)
            if not c:
                continue
            if not state.get("coupon_sample"):
                state["coupon_sample"] = r.get("promo_code_info")
            pid = str(r.get("product_id"))
            if (pid, c["code"]) in by_key:
                by_key[(pid, c["code"])]["seen"] = now
                continue
            if rating(r) < cc.get("min_rating_percent", 90) or orders(r) < cc.get("min_orders", 100) or blocked.search(str(r.get("product_title", "")).lower()):
                continue
            # a coupon worth showing: real saving, and not almost the whole price of a tiny item
            if c.get("value_ils") and c["value_ils"] < cc.get("min_value_ils", 3):
                continue
            c.update(seen=now, created=now)
            if not coupon_active(c, now):
                continue
            img, thumb = verified_image(r)
            if not img:
                continue
            fresh.append((r, c, cat, thumb))
    state["coupon_kw"] = idx + 1
    # spread new coupons across categories (round robin), then cap
    groups = {}
    for item in fresh:
        groups.setdefault(item[2]["id"], []).append(item)
    mixed = []
    while any(groups.values()):
        for k in list(groups):
            if groups[k]:
                mixed.append(groups[k].pop(0))
    fresh = mixed[: cc.get("new_per_run", 12)]
    titles = {}
    if fresh:
        try:
            titles = writer.coupon_titles([r for r, _, _, _ in fresh])
        except Exception as e:
            log("  coupon titles failed:", e)
    added = 0
    for r, c, cat, thumb in fresh:
        pid = str(r["product_id"])
        mine = catalog.get(pid)
        # a good product with a coupon joins the catalog, so the code shows on a real product page
        if not mine and added < cc.get("add_as_products", 6) and rating(r) >= q["min_rating_percent"] and orders(r) >= cc.get("min_orders", 100):
            try:
                mine = make_product(r, cat, writer)
                products.append(mine)
                catalog[pid] = mine
                added += 1
                log(f"+ product with coupon [{cat['id']}] {mine['title']}")
            except Exception as e:
                log("  could not add coupon product:", e)
                mine = None
        c.update(product_id=pid, title=(mine or {}).get("title") or titles.get(pid) or str(r.get("product_title", ""))[:60], img=thumb,
                 link=https(r.get("promotion_link")) or c.get("url"), cat=cat["id"], price=price(r),
                 rating=rating(r), orders=orders(r), page=mine["id"] if mine else "")
        by_key[(pid, c["code"])] = c
        log(f"+ coupon {c['code']} ({c['value']}) {c['title']}")
    live, codes = [], set()
    for c in sorted(by_key.values(), key=lambda c: (not c.get("page"), -(c.get("value_ils") or 0))):
        # one card per code: a store coupon shows once, preferably on a product from our catalog
        if coupon_active(c, now) and c["code"] not in codes:
            codes.add(c["code"])
            live.append(c)
    # newest first, capped
    live.sort(key=lambda c: -(c.get("seen") or 0))
    return live[: cc.get("max_active", 80)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--links", default="")
    ap.add_argument("--products", type=int)
    ap.add_argument("--articles", type=int)
    ap.add_argument("--fix-images", action="store_true")
    ap.add_argument("--refresh-all", action="store_true")
    a = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text("utf-8"))
    products, articles, state = load("products.json", []), load("articles.json", []), load("state.json", {})
    ali = FakeAli() if a.dry_run else Ali()
    writer = Writer(cfg["claude_model"], cfg["site_name"], dry=a.dry_run)
    global REFERER, pick_image, probe
    if a.dry_run:  # no network in tests: treat every image as working
        pick_image = lambda urls, ref="": (urls[0], urls[0]) if urls else (None, None)
        probe = lambda u, ref="": bool(u)
    # the site sends no Referer for images: the AliExpress CDN refuses some images
    # when another site is named as referer (hotlink protection), so test the same way
    REFERER = ""
    if a.fix_images:
        save("image_report.json", fix_images(ali, products))

    try:
        refresh(ali, products, len(products) if a.refresh_all else cfg["refresh_per_run"])
    except AliError as e:
        log("refresh failed:", e)
    manual = add_links(ali, writer, cfg, products, a.links)
    n = cfg["products_per_run"] if a.products is None else a.products
    new = add_new(ali, writer, cfg, products, state, n) if n > 0 else []
    na = cfg["articles_per_run"] if a.articles is None else a.articles
    arts = write_articles(writer, cfg, products, articles, state, na) if na > 0 else []

    coupons = load("coupons.json", [])
    try:
        coupons = collect_coupons(ali, writer, cfg, products, coupons, state)
        log(f"coupons active: {len(coupons)}")
    except Exception as e:
        log("coupons failed:", e)
    save("coupons.json", coupons)
    save("products.json", products)
    save("articles.json", articles)
    save("state.json", state)
    log(f"done: {len(manual) + len(new)} new products, {len(arts)} new articles, total {len(products)} / {len(articles)}")


if __name__ == "__main__":
    main()
