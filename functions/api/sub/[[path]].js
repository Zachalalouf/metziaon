// Email updates about new products, by department and frequency.
//   POST /api/sub/subscribe   {email, cats[], freq, consent, website(honeypot)}  -> confirmation email (double opt-in)
//   GET  /api/sub/confirm?t=  -> active
//   GET  /api/sub/me?t=       -> current choices (email partly hidden)
//   POST /api/sub/update      {t, cats[], freq}
//   GET|POST /api/sub/unsubscribe?t=   (POST = one-click unsubscribe from the mail app)
//   POST /api/sub/send        {mode: daily|weekly}  only from this repo's GitHub Actions (OIDC token), sends the digests
import { ensureSchema, hex, json, sameOrigin, sha256 } from "../../../lib/common.js";
import { SITE_URL, digest, sendBatch, sendConfirm, sendManageLink } from "../../../lib/mail.js";

const EMAIL = /^[^\s@<>"]{1,64}@[a-z0-9.-]{1,180}\.[a-z]{2,24}$/i;
const now = () => Date.now();
const newToken = () => hex(crypto.getRandomValues(new Uint8Array(20)));
const mask = e => e.replace(/^(.)(.*)(@.*)$/, (m, a, b, c) => a + "•".repeat(Math.min(6, Math.max(2, b.length))) + c);

async function feed(env, req) {
  const url = new URL("/feed.json", req.url);
  const r = env.ASSETS ? await env.ASSETS.fetch(new Request(url)) : await fetch(url);
  if (!r.ok) throw new Error("feed.json לא נמצא");
  return r.json();
}

function cleanCats(list, cats) {
  return [...new Set((Array.isArray(list) ? list : []).map(String).filter(c => c in cats))];
}
const cleanFreq = f => (f === "daily" ? "daily" : "weekly");

async function bySubToken(db, t) {
  if (!/^[0-9a-f]{40}$/.test(t || "")) return null;
  return db.prepare("SELECT * FROM subs WHERE token = ?1").bind(t).first();
}

async function limited(db, req) {
  const k = (await sha256("sub:" + (req.headers.get("cf-connecting-ip") || ""))).slice(0, 24);
  const t = now();
  await db.prepare("DELETE FROM sub_rl WHERE ts < ?1").bind(t - 86400000).run();
  const mine = await db.prepare("SELECT COUNT(*) AS n FROM sub_rl WHERE k = ?1 AND ts > ?2").bind(k, t - 3600000).first();
  const all = await db.prepare("SELECT COUNT(*) AS n FROM sub_rl WHERE ts > ?1").bind(t - 3600000).first();
  if ((mine?.n || 0) >= 5 || (all?.n || 0) >= 150) return true;
  await db.prepare("INSERT INTO sub_rl (k, ts) VALUES (?1, ?2)").bind(k, t).run();
  return false;
}

const DONE = "שלחנו לכם מייל. כדי להתחיל לקבל עדכונים, לחצו על הקישור שבו (אם הוא לא מגיע, בדקו גם בתיקיית הספאם).";

async function subscribe(req, env) {
  const db = env.DB;
  const b = await req.json().catch(() => ({}));
  if (b.website) return json({ ok: true, message: DONE }); // a bot filled the hidden field
  const email = String(b.email || "").trim().toLowerCase();
  if (!EMAIL.test(email) || email.length > 120) return json({ error: "כתובת המייל לא נראית תקינה" }, 400);
  if (b.consent !== true) return json({ error: "צריך לאשר קבלת עדכונים במייל" }, 400);
  if (await limited(db, req)) return json({ error: "יותר מדי ניסיונות. נסו שוב בעוד שעה." }, 429);
  const f = await feed(env, req);
  const cats = cleanCats(b.cats, f.cats), freq = cleanFreq(b.freq);
  const cur = await db.prepare("SELECT * FROM subs WHERE email = ?1").bind(email).first();
  const consent = `טופס באתר ${new Date().toISOString()}`;
  if (cur && cur.status === "active") {
    if (now() - (cur.mailed || 0) > 10 * 60000) {
      await sendManageLink(env, email, cur.token);
      await db.prepare("UPDATE subs SET mailed = ?2 WHERE email = ?1").bind(email, now()).run();
    }
    return json({ ok: true, message: DONE }); // same answer either way: the form never tells who is subscribed
  }
  const token = cur ? cur.token : newToken();
  if (cur) {
    await db.prepare("UPDATE subs SET cats = ?2, freq = ?3, status = 'pending', consent = ?4 WHERE email = ?1").bind(email, cats.join(","), freq, consent).run();
  } else {
    await db.prepare("INSERT INTO subs (email, token, cats, freq, status, created, consent) VALUES (?1, ?2, ?3, ?4, 'pending', ?5, ?6)")
      .bind(email, token, cats.join(","), freq, now(), consent).run();
  }
  if (!cur || now() - (cur.mailed || 0) > 5 * 60000) {
    await sendConfirm(env, email, token, cats, f.cats);
    await db.prepare("UPDATE subs SET mailed = ?2 WHERE email = ?1").bind(email, now()).run();
  }
  return json({ ok: true, message: DONE });
}

async function confirm(url, env) {
  const s = await bySubToken(env.DB, url.searchParams.get("t"));
  if (!s) return Response.redirect(`${SITE_URL}/subscribe?err=link`, 302);
  if (s.status !== "active")
    await env.DB.prepare("UPDATE subs SET status = 'active', confirmed = ?2, last_sent = ?2 WHERE token = ?1").bind(s.token, now()).run();
  return Response.redirect(`${SITE_URL}/subscribe?t=${s.token}&ok=confirmed`, 302);
}

async function unsubscribe(req, url, env) {
  const s = await bySubToken(env.DB, url.searchParams.get("t"));
  if (s) await env.DB.prepare("UPDATE subs SET status = 'unsub' WHERE token = ?1").bind(s.token).run();
  if (req.method === "POST") return json({ ok: true });
  return Response.redirect(`${SITE_URL}/subscribe?${s ? `t=${s.token}&` : ""}ok=unsub`, 302);
}

// ---------- digests (called by GitHub Actions) ----------
let JWKS = null;
const b64u = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(s.length / 4) * 4, "=")), c => c.charCodeAt(0));

async function fromOurGithub(req, env) {
  const m = (req.headers.get("authorization") || "").match(/^Bearer ([\w-]+)\.([\w-]+)\.([\w-]+)$/);
  if (!m) return false;
  const head = JSON.parse(new TextDecoder().decode(b64u(m[1])));
  const claims = JSON.parse(new TextDecoder().decode(b64u(m[2])));
  if (head.alg !== "RS256") return false;
  if (!JWKS) JWKS = (await (await fetch("https://token.actions.githubusercontent.com/.well-known/jwks")).json()).keys || [];
  const jwk = JWKS.find(k => k.kid === head.kid);
  if (!jwk) return false;
  const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
  const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64u(m[3]), new TextEncoder().encode(`${m[1]}.${m[2]}`));
  const t = Math.floor(now() / 1000);
  return ok && claims.iss === "https://token.actions.githubusercontent.com" && claims.aud === "zeshave-digest"
    && claims.repository === (env.GITHUB_REPO || "Zachalalouf/metziaon") && claims.ref === "refs/heads/main" && claims.exp > t && claims.nbf <= t + 60;
}

async function send(req, env) {
  if (!(await fromOurGithub(req, env))) return json({ error: "forbidden" }, 403);
  const b = await req.json().catch(() => ({}));
  const mode = b.mode === "daily" ? "daily" : "weekly";
  const cap = Math.max(1, Math.min(500, parseInt(env.MAIL_DAILY_CAP || "95", 10)));
  const f = await feed(env, req);
  const gap = mode === "daily" ? 20 * 3600000 : 6.5 * 86400000;
  const window = mode === "daily" ? 30 * 3600000 : 7.5 * 86400000;
  const subs = (await env.DB.prepare("SELECT * FROM subs WHERE status = 'active' AND freq = ?1 AND (last_sent IS NULL OR last_sent < ?2) ORDER BY last_sent LIMIT 400")
    .bind(mode, now() - gap).all()).results || [];
  const messages = [], sentTo = [];
  let skipped = 0;
  for (const s of subs) {
    if (messages.length >= cap) break;
    const cats = (s.cats || "").split(",").filter(Boolean);
    const since = Math.max(s.last_sent || 0, now() - window);
    const items = f.products.filter(p => p.at > since && (!cats.length || cats.includes(p.c)) && /^https:/.test(p.m || ""))
      .sort((a, b) => b.o - a.o).slice(0, mode === "daily" ? 6 : 8);
    if (items.length < (mode === "daily" ? 2 : 3)) { skipped++; continue; } // nothing worth an email this time
    const d = digest(s, items, f.cats);
    messages.push({ to: [s.email], subject: d.subject, html: d.html, headers: d.headers });
    sentTo.push(s.token);
  }
  let sent = 0;
  if (!b.dry) {
    for (let i = 0; i < messages.length; i += 100) {
      sent += await sendBatch(env, messages.slice(i, i + 100));
      const done = sentTo.slice(i, i + 100);
      await env.DB.batch(done.map(t => env.DB.prepare("UPDATE subs SET last_sent = ?2 WHERE token = ?1").bind(t, now())));
    }
  }
  return json({ ok: true, mode, candidates: subs.length, sent, skipped, dry: !!b.dry, waiting: Math.max(0, subs.length - messages.length - skipped) });
}

export async function onRequest({ request: req, env, params }) {
  const route = (params.path || []).join("/");
  const url = new URL(req.url);
  if (!env.DB) return json({ error: "העדכונים במייל עוד לא מחוברים" }, 503);
  try {
    await ensureSchema(env.DB);
    if (route === "send" && req.method === "POST") return send(req, env);
    if (route === "confirm" && req.method === "GET") return confirm(url, env);
    if (route === "unsubscribe") return unsubscribe(req, url, env);
    if (req.method === "POST" && !sameOrigin(req)) return json({ error: "בקשה ממקור לא מורשה" }, 403);
    if (route === "subscribe" && req.method === "POST") return subscribe(req, env);
    if (route === "me" && req.method === "GET") {
      const s = await bySubToken(env.DB, url.searchParams.get("t"));
      if (!s) return json({ error: "הקישור לא תקין או שפג תוקפו" }, 404);
      return json({ email: mask(s.email), cats: (s.cats || "").split(",").filter(Boolean), freq: s.freq, status: s.status, catNames: (await feed(env, req)).cats });
    }
    if (route === "update" && req.method === "POST") {
      const b = await req.json().catch(() => ({}));
      const s = await bySubToken(env.DB, b.t);
      if (!s) return json({ error: "הקישור לא תקין" }, 404);
      const f = await feed(env, req);
      const status = s.status === "unsub" || s.status === "pending" ? (s.confirmed ? "active" : s.status) : s.status;
      await env.DB.prepare("UPDATE subs SET cats = ?2, freq = ?3, status = ?4 WHERE token = ?1").bind(s.token, cleanCats(b.cats, f.cats).join(","), cleanFreq(b.freq), status).run();
      return json({ ok: true, status });
    }
    return json({ error: "לא נמצא" }, 404);
  } catch (e) {
    return json({ error: String(e.message || e) }, 500);
  }
}
