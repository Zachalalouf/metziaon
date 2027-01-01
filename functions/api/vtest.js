// temporary: can Cloudflare reach AliExpress seller videos? Answers only with the status and size of one fixed video.
export async function onRequestGet() {
  const u = "https://video-offline-sg.aliexpress-media.com/internalPullVideo?appKey=ae_sg@aefeedsg&videoId=4000205678378";
  const t = Date.now();
  try {
    const r = await fetch(u, { headers: { "User-Agent": "Mozilla/5.0" }, signal: AbortSignal.timeout(20000) });
    const b = await r.arrayBuffer();
    return new Response(JSON.stringify({ status: r.status, bytes: b.byteLength, type: r.headers.get("content-type"), ms: Date.now() - t, final: r.url }), { headers: { "content-type": "application/json" } });
  } catch (e) {
    return new Response(JSON.stringify({ error: String(e), ms: Date.now() - t }), { headers: { "content-type": "application/json" } });
  }
}
