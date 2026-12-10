// Page view counter. No cookies, no IP stored: a visitor is counted once a day by a salted one-way hash.
import { ensureSchema, isBot, sha256, today } from "../../lib/common.js";

const SEARCH = /(^|\.)(google|bing|duckduckgo|yahoo|yandex)\./;

function source(ref, selfHost, utm) {
  if (utm) return utm.slice(0, 30);
  if (!ref) return "direct";
  try {
    const h = new URL(ref).hostname.replace(/^www\./, "");
    if (h === selfHost || h.endsWith(".pages.dev")) return "";
    if (SEARCH.test(h)) return "search";
    if (/(^|\.)t\.me$|telegram/.test(h)) return "telegram";
    if (/facebook|instagram|fb\.com/.test(h)) return "facebook/instagram";
    if (/whatsapp/.test(h)) return "whatsapp";
    return h.slice(0, 40);
  } catch {
    return "direct";
  }
}

export async function onRequestPost({ request, env, waitUntil }) {
  const db = env.DB;
  if (!db || isBot(request) || (request.headers.get("cookie") || "").includes("__Host-zs=")) return new Response(null, { status: 204 });
  let body = {};
  try {
    body = JSON.parse((await request.text()).slice(0, 600));
  } catch {
    return new Response(null, { status: 204 });
  }
  const path = String(body.p || "").split(/[?#]/)[0];
  if (!/^\/[\w\-./]{0,150}$/.test(path) || path.startsWith("/admin")) return new Response(null, { status: 204 });
  const day = today();
  const ip = request.headers.get("cf-connecting-ip") || "";
  const ua = request.headers.get("user-agent") || "";
  const h = (await sha256(`${day}|${ip}|${ua}|${env.STATS_SALT || env.ADMIN_PASSWORD || "zs"}`)).slice(0, 20);
  const src = source(String(body.r || ""), new URL(request.url).hostname.replace(/^www\./, ""), String(body.u || "").replace(/[^\w-]/g, ""));
  waitUntil((async () => {
    await ensureSchema(db);
    const q = [
      db.prepare("INSERT INTO views (day, path, n) VALUES (?1, ?2, 1) ON CONFLICT(day, path) DO UPDATE SET n = n + 1").bind(day, path),
      db.prepare("INSERT OR IGNORE INTO visitors (day, h) VALUES (?1, ?2)").bind(day, h),
    ];
    if (src) q.push(db.prepare("INSERT INTO refs (day, src, n) VALUES (?1, ?2, 1) ON CONFLICT(day, src) DO UPDATE SET n = n + 1").bind(day, src));
    await db.batch(q);
  })().catch(() => {}));
  return new Response(null, { status: 204 });
}
