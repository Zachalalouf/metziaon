// Counts clicks on "buy" buttons (per product, per day). No cookies, nothing personal stored.
import { ensureSchema, isBot, today } from "../../lib/common.js";

export async function onRequestPost({ request, env, waitUntil }) {
  const db = env.DB;
  if (!db || isBot(request) || (request.headers.get("cookie") || "").includes("__Host-zs=")) return new Response(null, { status: 204 });
  let pid = "";
  try {
    pid = String(JSON.parse((await request.text()).slice(0, 200)).id || "");
  } catch {
    return new Response(null, { status: 204 });
  }
  if (!/^[\w-]{1,40}$/.test(pid)) return new Response(null, { status: 204 });
  waitUntil((async () => {
    await ensureSchema(db);
    await db.prepare("INSERT INTO clicks (day, pid, n) VALUES (?1, ?2, 1) ON CONFLICT(day, pid) DO UPDATE SET n = n + 1").bind(today(), pid).run();
  })().catch(() => {}));
  return new Response(null, { status: 204 });
}
