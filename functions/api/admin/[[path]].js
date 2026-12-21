// Admin API for zeshave.co.il/admin. Every route except login needs a valid session cookie;
// every change needs a same-origin request. Edits are commits to the GitHub repo, so the site rebuilds by itself.
import { ensureSchema, hmac, json, sameOrigin, sameSecret, sha256, today } from "../../../lib/common.js";

const COOKIE = "__Host-zs";
const SESSION_HOURS = 12;
const REPO = env => env.GITHUB_REPO || "Zachalalouf/metziaon";
const MIN_PASSWORD = 14;

// ---------- session ----------
const sessionKey = env => hmac(env.ADMIN_PASSWORD, "zeshave-session-v1"); // a new password ends all sessions

async function makeSession(env) {
  const exp = Date.now() + SESSION_HOURS * 3600000;
  return `${exp}.${await hmac(await sessionKey(env), "s:" + exp)}`;
}

async function validSession(req, env) {
  if (!env.ADMIN_PASSWORD) return false;
  const m = (req.headers.get("cookie") || "").match(/(?:^|;\s*)__Host-zs=([0-9]+)\.([0-9a-f]{64})/);
  if (!m || +m[1] < Date.now()) return false;
  return sameSecret(m[2], await hmac(await sessionKey(env), "s:" + m[1]));
}

const cookie = (value, maxAge) => `${COOKIE}=${value}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${maxAge}`;

async function login(req, env) {
  if (!env.ADMIN_PASSWORD || env.ADMIN_PASSWORD.length < MIN_PASSWORD)
    return json({ error: "הפאנל עוד לא הוגדר: חסרה סיסמה (ADMIN_PASSWORD, לפחות 14 תווים) בהגדרות Cloudflare." }, 503);
  const db = env.DB;
  const ipKey = (await sha256("ip:" + (req.headers.get("cf-connecting-ip") || ""))).slice(0, 24);
  const now = Date.now();
  if (db) {
    await ensureSchema(db);
    await db.prepare("DELETE FROM login_fail WHERE ts < ?1").bind(now - 86400000).run();
    const mine = await db.prepare("SELECT COUNT(*) AS n FROM login_fail WHERE k = ?1 AND ts > ?2").bind(ipKey, now - 15 * 60000).first();
    const all = await db.prepare("SELECT COUNT(*) AS n FROM login_fail WHERE ts > ?1").bind(now - 3600000).first();
    if ((mine?.n || 0) >= 5 || (all?.n || 0) >= 40)
      return json({ error: "יותר מדי ניסיונות. נסו שוב בעוד 15 דקות." }, 429);
  }
  let password = "";
  try {
    password = String((await req.json()).password || "").slice(0, 200);
  } catch {}
  if (!(await sameSecret(password, env.ADMIN_PASSWORD))) {
    if (db) await db.prepare("INSERT INTO login_fail (k, ts) VALUES (?1, ?2)").bind(ipKey, now).run();
    await new Promise(r => setTimeout(r, 700));
    return json({ error: "סיסמה שגויה" }, 401);
  }
  if (db) await db.prepare("DELETE FROM login_fail WHERE k = ?1").bind(ipKey).run();
  return json({ ok: true }, 200, { "set-cookie": cookie(await makeSession(env), SESSION_HOURS * 3600) });
}

// ---------- GitHub (the repo is the source of truth) ----------
function b64ToText(b64) {
  const bin = atob(b64.replace(/\n/g, ""));
  return new TextDecoder().decode(Uint8Array.from(bin, c => c.charCodeAt(0)));
}
function textToB64(text) {
  const bytes = new TextEncoder().encode(text);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

async function gh(env, path, init = {}) {
  if (!env.GITHUB_TOKEN) throw new Error("חסר GITHUB_TOKEN בהגדרות Cloudflare, ולכן אי אפשר לשמור שינויים.");
  const r = await fetch(`https://api.github.com/repos/${REPO(env)}/${path}`, {
    ...init,
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`, "user-agent": "zeshave-admin", "x-github-api-version": "2022-11-28",
      accept: "application/vnd.github+json", ...(init.headers || {}),
    },
  });
  if (!r.ok) {
    const t = await r.text();
    const err = new Error(`GitHub ${r.status}: ${t.slice(0, 160)}`);
    err.status = r.status;
    throw err;
  }
  return r;
}

async function readFile(env, path) {
  const meta = await (await gh(env, `contents/${path}?ref=main`)).json();
  if (meta.content && meta.encoding === "base64") return { text: b64ToText(meta.content), sha: meta.sha };
  const raw = await gh(env, `contents/${path}?ref=main`, { headers: { accept: "application/vnd.github.raw+json" } });
  return { text: await raw.text(), sha: meta.sha };
}
const readJSON = async (env, path) => {
  const f = await readFile(env, path);
  return { data: JSON.parse(f.text), sha: f.sha };
};

async function writeFile(env, path, text, sha, message) {
  const body = { message, content: textToB64(text), branch: "main", ...(sha ? { sha } : {}) };
  return gh(env, `contents/${path}`, { method: "PUT", body: JSON.stringify(body), headers: { "content-type": "application/json" } });
}

// read, change and write back; a parallel change (409/422 conflict) is retried once on fresh data
async function updateJSON(env, path, change, message) {
  for (let attempt = 0; attempt < 2; attempt++) {
    let data, sha;
    try {
      ({ data, sha } = await readJSON(env, path));
    } catch (e) {
      if (e.status !== 404) throw e;
      data = {};
    }
    const next = change(data);
    try {
      await writeFile(env, path, JSON.stringify(next, null, 2) + "\n", sha, message);
      return next;
    } catch (e) {
      if (attempt || (e.status !== 409 && e.status !== 422)) throw e;
    }
  }
}

// ---------- routes ----------
const clean = (v, n) => String(v ?? "").replace(/\r/g, "").slice(0, n);
const int = (v, lo, hi) => {
  const x = Math.round(Number(v));
  if (!Number.isFinite(x) || x < lo || x > hi) throw new Error(`ערך לא תקין: ${v} (מותר ${lo}–${hi})`);
  return x;
};

async function stats(env, url) {
  const db = env.DB;
  if (!db) return { ready: false };
  await ensureSchema(db);
  const days = Math.min(90, Math.max(1, +url.searchParams.get("days") || 30));
  const from = today(days - 1);
  const [views, uniq, clicks, pages, top, refs, searched, missed, subs] = await Promise.all([
    db.prepare("SELECT day, SUM(n) AS n FROM views WHERE day >= ?1 GROUP BY day").bind(from).all(),
    db.prepare("SELECT day, COUNT(*) AS n FROM visitors WHERE day >= ?1 GROUP BY day").bind(from).all(),
    db.prepare("SELECT day, SUM(n) AS n FROM clicks WHERE day >= ?1 GROUP BY day").bind(from).all(),
    db.prepare("SELECT path, SUM(n) AS n FROM views WHERE day >= ?1 GROUP BY path ORDER BY n DESC LIMIT 15").bind(from).all(),
    db.prepare("SELECT pid, SUM(n) AS n FROM clicks WHERE day >= ?1 GROUP BY pid ORDER BY n DESC LIMIT 15").bind(from).all(),
    db.prepare("SELECT src, SUM(n) AS n FROM refs WHERE day >= ?1 GROUP BY src ORDER BY n DESC LIMIT 10").bind(from).all(),
    db.prepare("SELECT q, SUM(n) AS n, MIN(results) AS results FROM searches WHERE day >= ?1 GROUP BY q ORDER BY n DESC LIMIT 15").bind(from).all(),
    db.prepare("SELECT q, SUM(n) AS n FROM searches WHERE day >= ?1 GROUP BY q HAVING MAX(results) <= 1 ORDER BY n DESC LIMIT 15").bind(from).all(),
    db.prepare("SELECT status, freq, cats FROM subs").all(),
  ]);
  // keep the visitor table small: only daily hashes of the last 100 days
  await db.prepare("DELETE FROM visitors WHERE day < ?1").bind(today(100)).run();
  const by = (rows, key = "day") => Object.fromEntries((rows.results || []).map(r => [r[key], r.n]));
  const v = by(views), u = by(uniq), c = by(clicks);
  const series = [];
  for (let i = days - 1; i >= 0; i--) {
    const d = today(i);
    series.push({ day: d, views: v[d] || 0, visitors: u[d] || 0, clicks: c[d] || 0 });
  }
  const sr = subs.results || [], byCat = {};
  for (const x of sr.filter(x => x.status === "active")) for (const c of (x.cats || "").split(",").filter(Boolean).concat(x.cats ? [] : ["*"])) byCat[c] = (byCat[c] || 0) + 1;
  return { ready: true, series, pages: pages.results || [], clicks: top.results || [], refs: refs.results || [],
           searched: searched.results || [], missed: missed.results || [],
           subs: { active: sr.filter(x => x.status === "active").length, pending: sr.filter(x => x.status === "pending").length,
                   unsub: sr.filter(x => x.status === "unsub").length, daily: sr.filter(x => x.status === "active" && x.freq === "daily").length, byCat } };
}

async function catalog(env) {
  const [p, a, o, c, s] = await Promise.all([
    readJSON(env, "data/products.json"), readJSON(env, "data/articles.json"),
    readJSON(env, "data/overrides.json").catch(() => ({ data: {} })), readJSON(env, "config.json"),
    readJSON(env, "data/state.json").catch(() => ({ data: {} })),
  ]);
  const w = await readJSON(env, "data/wanted.json").catch(() => ({ data: [] }));
  const tp = await readJSON(env, "data/topics.json").catch(() => ({ data: [] }));
  const ov = o.data || {};
  const cfg = c.data;
  return {
    categories: cfg.categories.map(x => ({ id: x.id, name: x.name })),
    products: p.data.map(x => ({
      id: x.id, title: x.title, cat: x.cat, price: x.price, img: x.thumb || x.img, orders: x.orders, rating: x.rating,
      created: x.created, auto_hidden: x.hidden ? (x.hidden_reason || "auto") : "",
    })),
    articles: a.data.map(x => ({ id: x.id, title: x.title, cat: x.cat, kind: x.kind, created: x.created, np: (x.products || []).length })),
    reels_done: ((s.data || {}).reels_done || []).slice(-300),
    overrides: { products: ov.products || {}, articles: ov.articles || {} },
    settings: {
      products_per_category: cfg.products_per_category, articles_per_run: cfg.articles_per_run,
      telegram: { products_per_run: cfg.telegram?.products_per_run ?? 5, drops_per_run: cfg.telegram?.drops_per_run ?? 2, articles_per_run: cfg.telegram?.articles_per_run ?? 1 },
      quality: {
        min_rating_percent: cfg.quality.min_rating_percent, min_orders: cfg.quality.min_orders,
        min_price_ils: cfg.quality.min_price_ils, max_price_ils: cfg.quality.max_price_ils,
      },
      blocked_words: cfg.quality.blocked_words || [],
    },
    last_run: (s.data || {}).last_run || null,
    wanted: Array.isArray(w.data) ? w.data : [],
    topics: summarizeTopics(tp.data),
  };
}

async function item(env, url) {
  const type = url.searchParams.get("type") === "articles" ? "articles" : "products";
  const id = clean(url.searchParams.get("id"), 60);
  const [{ data }, o] = await Promise.all([readJSON(env, `data/${type}.json`), readJSON(env, "data/overrides.json").catch(() => ({ data: {} }))]);
  const x = data.find(v => v.id === id);
  if (!x) return json({ error: "לא נמצא" }, 404);
  return json({ item: x, override: ((o.data || {})[type] || {})[id] || {} });
}

const FIELDS = { products: { title: 90, short: 200, desc: 2500, tip: 300 }, articles: { title: 140, excerpt: 300, body: 20000 } };

async function override(env, body) {
  const type = body.type === "articles" ? "articles" : "products";
  const id = clean(body.id, 60);
  if (!/^[\w-]+$/.test(id)) throw new Error("מזהה לא תקין");
  const patch = body.patch || {};
  const next = await updateJSON(env, "data/overrides.json", data => {
    data.products ||= {};
    data.articles ||= {};
    const cur = { ...(data[type][id] || {}) };
    for (const flag of ["hidden", "pin"]) if (flag in patch) patch[flag] ? (cur[flag] = true) : delete cur[flag];
    for (const [f, max] of Object.entries(FIELDS[type])) {
      if (!(f in patch)) continue;
      const v = clean(patch[f], max).trim();
      v ? (cur[f] = v) : delete cur[f]; // empty = back to the agent's text
    }
    if (Object.keys(cur).length) data[type][id] = cur;
    else delete data[type][id];
    return data;
  }, `admin: ${type === "products" ? "מוצר" : "כתבה"} ${id}`);
  return { ok: true, override: next[type][id] || {} };
}

async function settings(env, b) {
  const words = Array.isArray(b.blocked_words) ? b.blocked_words : String(b.blocked_words || "").split(/[,\n]/);
  const blocked = [...new Set(words.map(w => clean(w, 40).trim().toLowerCase()).filter(Boolean))].slice(0, 200);
  const v = {
    ppc: int(b.products_per_category, 0, 15), apr: int(b.articles_per_run, 0, 6),
    tp: int(b.telegram?.products_per_run, 0, 15), td: int(b.telegram?.drops_per_run, 0, 10), ta: int(b.telegram?.articles_per_run, 0, 6),
    rating: int(b.quality?.min_rating_percent, 50, 100), orders: int(b.quality?.min_orders, 0, 100000),
    pmin: int(b.quality?.min_price_ils, 0, 5000), pmax: int(b.quality?.max_price_ils, 1, 5000),
  };
  if (v.pmin >= v.pmax) throw new Error("המחיר המינימלי חייב להיות נמוך מהמקסימלי");
  await updateJSON(env, "config.json", cfg => {
    cfg.products_per_category = v.ppc;
    cfg.articles_per_run = v.apr;
    cfg.telegram = { ...(cfg.telegram || {}), products_per_run: v.tp, drops_per_run: v.td, articles_per_run: v.ta };
    Object.assign(cfg.quality, { min_rating_percent: v.rating, min_orders: v.orders, min_price_ils: v.pmin, max_price_ils: v.pmax, blocked_words: blocked });
    return cfg;
  }, "admin: הגדרות הסוכן");
  return { ok: true };
}

async function runAgent(env, b) {
  const parts = ["run-agent"];
  if (b.products !== undefined && b.products !== "") parts.push(`products=${int(b.products, 0, 15)}`);
  if (b.articles !== undefined && b.articles !== "") parts.push(`articles=${int(b.articles, 0, 6)}`);
  const ids = (String(b.links || "").match(/\d{9,}/g) || []).slice(0, 20);
  if (ids.length) parts.push(`links=${ids.join(",")}`);
  if (b.only && /^[a-z]+$/.test(b.only)) parts.push(`only=${b.only}`);
  const path = "trigger/admin-run.txt";
  let sha;
  try {
    sha = (await (await gh(env, `contents/${path}?ref=main`)).json()).sha;
  } catch (e) {
    if (e.status !== 404) throw e;
  }
  await writeFile(env, path, new Date().toISOString() + "\n", sha, `[${parts.join(" ")}] מהפאנל`);
  return { ok: true, message: parts.join(" ") };
}

// a video on request: writes trigger/reels.txt, which starts the "reels" workflow; the video arrives on Telegram
async function makeReels(env, b) {
  const ids = (Array.isArray(b.articles) ? b.articles : []).map(String).filter(x => /^a-\d{8}-[0-9a-f]{3,12}$/.test(x)).slice(0, 4);
  const line = ids.length ? `articles=${ids.join(",")}` : `count=${int(b.count, 1, 3)}`;
  const path = "trigger/reels.txt";
  let sha;
  try {
    sha = (await (await gh(env, `contents/${path}?ref=main`)).json()).sha;
  } catch (e) {
    if (e.status !== 404) throw e;
  }
  await writeFile(env, path, line + "\n" + new Date().toISOString() + "\n", sha, "סרטון מהפאנל");
  return { ok: true };
}

// products visitors looked for and did not find: the agent searches for them on its next run
async function wanted(env, b) {
  const term = clean(b.term, 60).replace(/[<>]/g, "").trim();
  if (term.length < 2) throw new Error("חסרה מילת חיפוש");
  const next = await updateJSON(env, "data/wanted.json", data => {
    const list = Array.isArray(data) ? data : [];
    const cur = list.find(x => x.term === term);
    if (b.remove) return list.filter(x => x.term !== term);
    if (!cur) list.push({ term, at: Date.now() });
    else if (cur.done) { delete cur.done; delete cur.found; cur.at = Date.now(); }
    return list.slice(-100);
  }, `admin: חיפוש מבוקש "${term}"`);
  return { ok: true, wanted: next };
}

// article topics around Google searches: the agent takes the ones you add first
async function topic(env, b) {
  const text = clean(b.topic, 120).replace(/[<>]/g, "").trim();
  if (text.length < 6) throw new Error("כתבו נושא של כמה מילים");
  const query = clean(b.query, 60).replace(/[<>]/g, "").trim();
  const next = await updateJSON(env, "data/topics.json", data => {
    let list = Array.isArray(data) ? data : [];
    if (b.remove) return list.filter(x => x.topic !== text);
    if (!list.some(x => x.topic === text)) list.push({ topic: text, query, admin: true, at: Date.now() });
    return list;
  }, `admin: נושא לכתבה "${text.slice(0, 40)}"`);
  return { ok: true, topics: summarizeTopics(next) };
}

function summarizeTopics(list) {
  list = Array.isArray(list) ? list : [];
  return {
    pending: list.filter(t => !t.done).length,
    items: list.filter(t => t.admin || t.done).sort((a, b) => (b.done || b.at || 0) - (a.done || a.at || 0)).slice(0, 20)
      .map(t => ({ topic: t.topic, done: !!t.done, article: t.article || "" })),
  };
}

async function runs(env) {
  try {
    const r = await (await gh(env, "actions/runs?per_page=6")).json();
    return { runs: (r.workflow_runs || []).map(x => ({ name: x.display_title, status: x.status, result: x.conclusion, at: x.created_at, url: x.html_url })) };
  } catch {
    return { runs: [] }; // the token may lack "Actions: read"; that's optional
  }
}

export async function onRequest(ctx) {
  const { request: req, env, params } = ctx;
  const route = (params.path || []).join("/");
  const method = req.method;
  try {
    if (method !== "GET" && !sameOrigin(req)) return json({ error: "בקשה ממקור לא מורשה" }, 403);
    if (route === "login" && method === "POST") return login(req, env);
    if (route === "logout" && method === "POST") return json({ ok: true }, 200, { "set-cookie": cookie("", 0) });
    if (!(await validSession(req, env))) return json({ error: "צריך להתחבר" }, 401);
    const url = new URL(req.url);
    if (route === "me") return json({ ok: true, github: !!env.GITHUB_TOKEN, stats: !!env.DB, mail: !!env.RESEND_API_KEY });
    if (route === "stats" && method === "GET") return json(await stats(env, url));
    if (route === "catalog" && method === "GET") return json(await catalog(env));
    if (route === "item" && method === "GET") return item(env, url);
    if (route === "runs" && method === "GET") return json(await runs(env));
    const body = method === "POST" ? await req.json().catch(() => ({})) : {};
    if (route === "override" && method === "POST") return json(await override(env, body));
    if (route === "settings" && method === "POST") return json(await settings(env, body));
    if (route === "run" && method === "POST") return json(await runAgent(env, body));
    if (route === "wanted" && method === "POST") return json(await wanted(env, body));
    if (route === "topic" && method === "POST") return json(await topic(env, body));
    if (route === "reels" && method === "POST") return json(await makeReels(env, body));
    return json({ error: "לא נמצא" }, 404);
  } catch (e) {
    return json({ error: String(e.message || e) }, e.status && e.status < 500 ? 400 : 500);
  }
}
