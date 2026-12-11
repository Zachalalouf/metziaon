// Records what visitors search for (search page + shopping assistant) and how many results they got.
// Only the search words are kept, per day; anything that looks personal (email, phone, link) is dropped.
import { ensureSchema, isBot, today } from "../../lib/common.js";

export function cleanQuery(raw) {
  let q = String(raw || "").toLowerCase().replace(/[\u0000-\u001f<>]/g, " ").replace(/\s+/g, " ").trim();
  if (!q || q.length < 2 || q.length > 80) return "";
  if (/@|https?:|www\.|\.(com|co\.il|net|org)\b/.test(q) || /\d[\d\s-]{6,}/.test(q)) return "";
  return q.slice(0, 60);
}

export async function onRequestPost({ request, env, waitUntil }) {
  const db = env.DB;
  if (!db || isBot(request) || (request.headers.get("cookie") || "").includes("__Host-zs=")) return new Response(null, { status: 204 });
  let body = {};
  try {
    body = JSON.parse((await request.text()).slice(0, 400));
  } catch {
    return new Response(null, { status: 204 });
  }
  const q = cleanQuery(body.q);
  const n = Math.max(0, Math.min(999, parseInt(body.n, 10) || 0));
  if (!q) return new Response(null, { status: 204 });
  waitUntil((async () => {
    await ensureSchema(db);
    await db.prepare("INSERT INTO searches (day, q, results, n) VALUES (?1, ?2, ?3, 1) ON CONFLICT(day, q) DO UPDATE SET n = n + 1, results = ?3")
      .bind(today(), q, n).run();
  })().catch(() => {}));
  return new Response(null, { status: 204 });
}
