// Shared helpers for the Cloudflare Pages Functions (site stats + admin panel).
// Secrets live in Cloudflare (Pages -> Settings -> Variables and secrets), never in the repo:
//   ADMIN_PASSWORD  panel password (at least 14 characters)
//   GITHUB_TOKEN    fine-grained token, "Contents: read and write" on this repo only
// Binding: DB (a D1 database) for visit and click counts.

const enc = new TextEncoder();

export const json = (data, status = 200, headers = {}) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...headers },
  });

export const hex = buf => [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");

export async function sha256(text) {
  return hex(await crypto.subtle.digest("SHA-256", enc.encode(text)));
}

async function hmacKey(secret) {
  return crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
}

export async function hmac(secret, text) {
  return hex(await crypto.subtle.sign("HMAC", await hmacKey(secret), enc.encode(text)));
}

// compares two strings without leaking where they differ
export async function sameSecret(a, b) {
  const [x, y] = await Promise.all([sha256("cmp:" + a), sha256("cmp:" + b)]);
  let diff = 0;
  for (let i = 0; i < x.length; i++) diff |= x.charCodeAt(i) ^ y.charCodeAt(i);
  return diff === 0;
}

export function today(offsetDays = 0) {
  const d = new Date(Date.now() - offsetDays * 86400000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jerusalem" }).format(d); // YYYY-MM-DD
}

let schemaReady = false;
export async function ensureSchema(db) {
  if (schemaReady || !db) return;
  await db.batch([
    db.prepare("CREATE TABLE IF NOT EXISTS views (day TEXT, path TEXT, n INTEGER, PRIMARY KEY (day, path))"),
    db.prepare("CREATE TABLE IF NOT EXISTS visitors (day TEXT, h TEXT, PRIMARY KEY (day, h))"),
    db.prepare("CREATE TABLE IF NOT EXISTS clicks (day TEXT, pid TEXT, n INTEGER, PRIMARY KEY (day, pid))"),
    db.prepare("CREATE TABLE IF NOT EXISTS refs (day TEXT, src TEXT, n INTEGER, PRIMARY KEY (day, src))"),
    db.prepare("CREATE TABLE IF NOT EXISTS login_fail (k TEXT, ts INTEGER)"),
    db.prepare("CREATE TABLE IF NOT EXISTS searches (day TEXT, q TEXT, results INTEGER, n INTEGER, PRIMARY KEY (day, q))"),
    db.prepare("CREATE TABLE IF NOT EXISTS subs (email TEXT PRIMARY KEY, token TEXT UNIQUE, cats TEXT, freq TEXT, status TEXT, created INTEGER, confirmed INTEGER, mailed INTEGER, last_sent INTEGER, consent TEXT)"),
    db.prepare("CREATE TABLE IF NOT EXISTS sub_rl (k TEXT, ts INTEGER)"),
  ]);
  schemaReady = true;
}

const BOT = /bot|crawl|spider|slurp|preview|facebookexternalhit|whatsapp|telegram|headless|lighthouse|python|curl|wget|httpclient|java\//i;
export const isBot = req => {
  const ua = req.headers.get("user-agent") || "";
  return !ua || ua.length < 20 || BOT.test(ua);
};

// a request that changes something must come from our own pages
export function sameOrigin(req) {
  const origin = req.headers.get("origin");
  if (!origin) return false;
  return origin === new URL(req.url).origin;
}
