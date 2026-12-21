// zeshave.co.il/admin – talks only to /api/admin/* on the same site.
(() => {
  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = n => (+n || 0).toLocaleString("he-IL");
  const safeImg = u => (/^https:\/\//.test(u || "") ? u : "");
  let CAT = {}, DATA = null, shown = 60;

  async function api(path, opts = {}) {
    const r = await fetch("/api/admin/" + path, {
      method: opts.body ? "POST" : "GET", credentials: "same-origin",
      headers: opts.body ? { "content-type": "application/json" } : {},
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    const data = await r.json().catch(() => ({ error: "תשובה לא תקינה מהשרת" }));
    if (r.status === 401 && path !== "login") { showLogin(); throw new Error(data.error || "צריך להתחבר"); }
    if (!r.ok) throw new Error(data.error || "שגיאה " + r.status);
    return data;
  }

  function toast(text) {
    const t = $("#toast");
    t.textContent = text;
    t.classList.add("on");
    clearTimeout(toast.t);
    toast.t = setTimeout(() => t.classList.remove("on"), 3200);
  }

  // ---------- login ----------
  function showLogin() {
    document.querySelectorAll(".view").forEach(v => (v.hidden = true));
    $("#tabs").hidden = $("#logout").hidden = true;
    $("#login").hidden = false;
    $("#pw").focus();
  }
  $("#loginForm").addEventListener("submit", async ev => {
    ev.preventDefault();
    const b = ev.submitter || ev.target.querySelector("button");
    b.disabled = true;
    $("#loginErr").textContent = "";
    try {
      await api("login", { body: { password: $("#pw").value } });
      $("#pw").value = "";
      start();
    } catch (e) {
      $("#loginErr").textContent = e.message;
    } finally {
      b.disabled = false;
    }
  });
  $("#logout").addEventListener("click", async () => {
    await api("logout", { body: {} }).catch(() => {});
    location.reload();
  });

  // ---------- tabs ----------
  function tab(name) {
    document.querySelectorAll("#tabs button").forEach(b => b.setAttribute("aria-pressed", b.dataset.tab === name ? "true" : "false"));
    document.querySelectorAll(".view").forEach(v => (v.hidden = v.id !== name));
    history.replaceState(null, "", "#" + name);
  }
  $("#tabs").addEventListener("click", ev => {
    const b = ev.target.closest("button[data-tab]");
    if (b) tab(b.dataset.tab);
  });

  async function start() {
    const me = await api("me");
    $("#login").hidden = true;
    $("#tabs").hidden = $("#logout").hidden = false;
    const notes = [];
    if (!me.github) notes.push("כדי לשמור שינויים ולהפעיל את הסוכן מכאן חסר <b>GITHUB_TOKEN</b> בהגדרות Cloudflare.");
    if (!me.stats) notes.push("ספירת הכניסות עוד לא מחוברת: חסר חיבור למסד הנתונים (DB) בהגדרות Cloudflare.");
    if (!me.mail) notes.push("העדכונים במייל עוד לא שולחים: חסר <b>RESEND_API_KEY</b> בהגדרות Cloudflare.");
    $("#setupNotes").innerHTML = notes.map(n => `<div class="note">${n}</div>`).join("");
    tab(["home", "products", "articles", "settings"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "home");
    loadStats();
    if (me.github) {
      loadCatalog();
      loadRuns();
    } else {
      $("#lastRun").textContent = "לא זמין בלי GITHUB_TOKEN.";
    }
  }

  // ---------- overview ----------
  async function loadStats() {
    let s;
    try { s = await api("stats?days=30"); } catch (e) { $("#kpis").innerHTML = `<div class="note">${esc(e.message)}</div>`; return; }
    if (!s.ready) { $("#kpis").innerHTML = ""; return; }
    const sum = (k, n) => s.series.slice(-n).reduce((a, d) => a + d[k], 0);
    const t = s.series[s.series.length - 1] || {};
    const kpi = (v, label, sub) => `<div class="kpi"><b>${num(v)}</b><span>${label}</span>${sub ? `<small>${sub}</small>` : ""}</div>`;
    const v30 = sum("views", 30), c30 = sum("clicks", 30);
    $("#kpis").innerHTML = kpi(t.visitors, "מבקרים היום", `${num(t.views)} צפיות`) + kpi(sum("visitors", 7), "מבקרים ב־7 ימים", `${num(sum("views", 7))} צפיות`)
      + kpi(sum("visitors", 30), "מבקרים ב־30 ימים", `${num(v30)} צפיות`)
      + kpi(c30, "קליקים לקנייה (30 ימים)", v30 ? `${((c30 / v30) * 100).toFixed(1)}% מהצפיות` : "");
    const max = Math.max(1, ...s.series.map(d => d.views));
    $("#chart").innerHTML = s.series.map(d => `<div class="d" data-tip="${esc(d.day.slice(5).split("-").reverse().join("."))}: ${d.visitors} מבקרים, ${d.views} צפיות, ${d.clicks} קליקים">`
      + `<span class="v" style="height:${(d.views / max) * 100}%"></span><span class="u" style="height:${(d.visitors / max) * 100}%"></span></div>`).join("");
    const row = (label, n, href) => `<li><span>${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(label)}</a>` : esc(label)}</span><b>${num(n)}</b></li>`;
    const empty = '<li class="muted">אין עדיין נתונים</li>';
    $("#topPages").innerHTML = s.pages.map(p => row(pageName(p.path), p.n, p.path)).join("") || empty;
    topClicks = s.clicks;
    renderClicks();
    $("#searched").innerHTML = (s.searched || []).map(x => `<li><span>${esc(x.q)}<em>${x.results ? `${num(x.results)} תוצאות` : "אין תוצאות"}</em></span><b>${num(x.n)}</b></li>`).join("") || empty;
    $("#missed").innerHTML = (s.missed || []).map(x => `<li><span>${esc(x.q)}<em>${num(x.n)} פעמים</em></span><button type="button" class="small" data-want="${esc(x.q)}">למצוא</button></li>`).join("")
      || '<li class="muted">אין חיפושים בלי תוצאות</li>';
    const sb = s.subs || { active: 0, pending: 0, unsub: 0, daily: 0, byCat: {} };
    $("#subsBox").innerHTML = `<b style="font-size:26px;color:var(--ink)">${num(sb.active)}</b> פעילים · ${num(sb.daily)} יומי · ${num(sb.pending)} ממתינים לאישור · ${num(sb.unsub)} הוסרו`;
    $("#subsCats").innerHTML = Object.entries(sb.byCat).sort((a, b) => b[1] - a[1]).map(([c, n]) => `<li><span>${c === "*" ? "כל התחומים" : esc(CAT[c] || c)}</span><b>${num(n)}</b></li>`).join("");
    const SRC = { direct: "ישיר / קישור שמור", search: "מנועי חיפוש", telegram: "טלגרם", email: "מייל" };
    $("#refs").innerHTML = s.refs.map(r => row(SRC[r.src] || r.src, r.n)).join("") || empty;
  }
  let topClicks = [];
  function renderClicks() {
    const byId = Object.fromEntries((DATA?.products || []).map(p => [p.id, p.title]));
    $("#topClicks").innerHTML = topClicks.map(c => `<li><span><a href="/p/${esc(c.pid)}" target="_blank" rel="noopener">${esc(byId[c.pid] || c.pid)}</a></span><b>${num(c.n)}</b></li>`).join("")
      || '<li class="muted">אין עדיין נתונים</li>';
  }
  function pageName(path) {
    if (path === "/" || path === "/index.html" || path === "/index") return "דף הבית";
    const m = path.match(/^\/(p|a|c)\/([\w-]+)(?:\.html)?$/);
    if (m && DATA) {
      if (m[1] === "p") return (DATA.products.find(p => p.id === m[2]) || {}).title || path;
      if (m[1] === "a") return (DATA.articles.find(a => a.id === m[2]) || {}).title || path;
      if (m[1] === "c") return "מחלקה: " + (CAT[m[2]] || m[2]);
    }
    return path;
  }

  async function loadRuns() {
    const r = await api("runs").catch(() => ({ runs: [] }));
    const ST = { success: ["הצליחה", "ok"], failure: ["נכשלה", "bad"], cancelled: ["בוטלה", ""], null: ["רצה עכשיו…", ""] };
    $("#runs").innerHTML = r.runs.slice(0, 5).map(x => {
      const [t, c] = ST[x.status === "completed" ? x.result : null] || [x.result || x.status, ""];
      return `<li><span class="${c}">●</span><span>${new Date(x.at).toLocaleString("he-IL", { dateStyle: "short", timeStyle: "short" })} – ${esc(t)}</span></li>`;
    }).join("");
  }

  function fillReels() {
    const done = new Set(DATA.reels_done || []);
    const list = DATA.articles.filter(a => a.kind !== "guide" && (a.np || 0) >= 3 && !(DATA.overrides.articles[a.id] || {}).hidden)
      .sort((a, b) => (b.created || 0) - (a.created || 0)).slice(0, 60);
    $("#reelArt").innerHTML = `<option value="">הכתבות הבאות בתור (בלי סרטון עדיין)</option>` +
      list.map(a => `<option value="${esc(a.id)}">${done.has(a.id) ? "✓ " : ""}${esc(a.title)}</option>`).join("");
  }

  $("#reelForm").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, b = f.querySelector("button");
    b.disabled = true;
    $("#reelMsg").className = "msg full";
    try {
      await api("reels", { body: f.article.value ? { articles: [f.article.value] } : { count: f.count.value } });
      $("#reelMsg").textContent = "בהכנה. הסרטון יגיע אליכם בטלגרם תוך 5 עד 10 דקות.";
    } catch (e) {
      $("#reelMsg").textContent = e.message;
      $("#reelMsg").classList.add("bad");
    }
    b.disabled = false;
  });

  $("#runForm").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, b = f.querySelector("button");
    b.disabled = true;
    $("#runMsg").className = "msg full";
    try {
      const r = await api("run", { body: { products: f.products.value, articles: f.articles.value, links: f.links.value } });
      $("#runMsg").textContent = "הסוכן הופעל. הוא רץ בערך שעה, והאתר מתעדכן כשהוא מסיים.";
      f.reset();
      setTimeout(loadRuns, 8000);
    } catch (e) {
      $("#runMsg").textContent = e.message;
      $("#runMsg").classList.add("bad");
    } finally {
      b.disabled = false;
    }
  });

  // ---------- wanted searches ----------
  function renderWanted() {
    const list = (DATA?.wanted || []).slice().reverse();
    $("#wanted").innerHTML = list.map(w => `<li><span>${esc(w.term)}<em>${w.done ? (w.found ? `נוספו ${num(w.found)} מוצרים` : "לא נמצאו מוצרים מתאימים") : "ממתין להרצה הבאה"}</em></span>`
      + `<button type="button" class="small ghost" data-unwant="${esc(w.term)}">הסרה</button></li>`).join("") || '<li class="muted">אין בקשות</li>';
  }
  async function want(term, remove) {
    const r = await api("wanted", { body: { term, remove: !!remove } });
    if (DATA) DATA.wanted = r.wanted;
    renderWanted();
    toast(remove ? "הוסר." : `"${term}" נשלח לסוכן. הוא יחפש בהרצה הבאה.`);
  }
  document.addEventListener("click", async ev => {
    const b = ev.target.closest("[data-want],[data-unwant]");
    if (!b) return;
    b.disabled = true;
    try { await want(b.dataset.want || b.dataset.unwant, !!b.dataset.unwant); } catch (e) { toast(e.message); } finally { b.disabled = false; }
  });
  $("#wantForm").addEventListener("submit", async ev => {
    ev.preventDefault();
    const t = ev.target.term.value.trim();
    if (!t) return;
    try { await want(t); ev.target.reset(); } catch (e) { toast(e.message); }
  });

  // ---------- article topics ----------
  function renderTopics() {
    const t = DATA?.topics || { pending: 0, items: [] };
    $("#topicCount").textContent = `${num(t.pending)} נושאים ממתינים.`;
    $("#topics").innerHTML = t.items.map(x => `<li><span>${x.done && x.article ? `<a href="/a/${esc(x.article)}" target="_blank" rel="noopener">${esc(x.topic)}</a>` : esc(x.topic)}`
      + `<em>${x.done ? (x.article ? "נכתבה" : "דולג") : "ממתין"}</em></span>${x.done ? "" : `<button type="button" class="small ghost" data-untopic="${esc(x.topic)}">הסרה</button>`}</li>`).join("")
      || '<li class="muted">עוד לא הוספתם נושאים</li>';
  }
  $("#topicForm").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target;
    try {
      const r = await api("topic", { body: { topic: f.topic.value, query: f.query.value } });
      if (DATA) DATA.topics = r.topics;
      renderTopics();
      f.reset();
      toast("הנושא נוסף. הסוכן יכתוב עליו באחת ההרצות הקרובות.");
    } catch (e) { toast(e.message); }
  });
  document.addEventListener("click", async ev => {
    const b = ev.target.closest("[data-untopic]");
    if (!b) return;
    try {
      const r = await api("topic", { body: { topic: b.dataset.untopic, remove: true } });
      if (DATA) DATA.topics = r.topics;
      renderTopics();
    } catch (e) { toast(e.message); }
  });

  // ---------- catalog ----------
  async function loadCatalog() {
    try {
      DATA = await api("catalog");
    } catch (e) {
      $("#lastRun").textContent = e.message;
      return;
    }
    CAT = Object.fromEntries(DATA.categories.map(c => [c.id, c.name]));
    fillReels();
    $("#pcat").innerHTML = '<option value="">כל הקטגוריות</option>' + DATA.categories.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("");
    const lr = DATA.last_run;
    $("#lastRun").innerHTML = lr
      ? `ריצה אחרונה: <b>${esc(lr.at)}</b><br>${num(lr.products)} מוצרים חדשים, ${(lr.articles || []).length} כתבות, ${num(lr.telegram?.sent)} פוסטים בטלגרם.`
        + (lr.claude ? `<br><span class="muted">Claude: ${num(lr.claude.calls)} קריאות, ${num(lr.claude.input)} טוקנים נכנסים, ${num(lr.claude.output)} יוצאים${lr.claude.batched ? ` (${num(lr.claude.batched)} בחצי מחיר)` : ""}</span>` : "")
      : "עוד אין נתונים.";
    fillSettings(DATA.settings);
    renderWanted();
    renderTopics();
    renderProducts();
    renderArticles();
    renderClicks();
    loadStats();
  }

  const ovP = id => DATA.overrides.products[id] || {};
  const ovA = id => DATA.overrides.articles[id] || {};

  function renderProducts() {
    if (!DATA) return;
    const q = $("#pq").value.trim().toLowerCase(), c = $("#pcat").value, f = $("#pfilter").value;
    let list = DATA.products.filter(p => {
      const o = ovP(p.id), hidden = o.hidden || p.auto_hidden;
      if (c && p.cat !== c) return false;
      if (f === "shown" && hidden) return false;
      if (f === "hidden" && !hidden) return false;
      if (f === "pin" && !o.pin) return false;
      if (f === "edited" && !["title", "short", "desc", "tip"].some(k => o[k])) return false;
      return !q || (o.title || p.title || "").toLowerCase().includes(q) || p.id.includes(q);
    });
    list.sort((a, b) => (!!ovP(b.id).pin - !!ovP(a.id).pin) || b.created - a.created);
    $("#pcount").textContent = `${num(list.length)} מוצרים`;
    $("#plist").innerHTML = list.slice(0, shown).map(p => {
      const o = ovP(p.id), hidden = o.hidden || p.auto_hidden;
      const why = p.auto_hidden ? (p.auto_hidden === "stock" ? "אזל מהמלאי" : "תמונה לא עובדת") : "";
      return `<div class="pi${hidden ? " off" : ""}" data-id="${esc(p.id)}">
        <img src="${esc(safeImg(p.img))}" alt="" loading="lazy" referrerpolicy="no-referrer">
        <div><h3>${esc(o.title || p.title)}</h3><div class="meta"><span>${esc(CAT[p.cat] || p.cat)}</span>${p.price ? `<span>₪${esc(p.price)}</span>` : ""}
          ${p.orders ? `<span>${num(p.orders)} הזמנות</span>` : ""}${o.pin ? '<span class="tag p">מוצמד</span>' : ""}
          ${o.hidden ? '<span class="tag h">הוסתר על ידך</span>' : why ? `<span class="tag h">${why}</span>` : ""}</div></div>
        <div class="acts">
          <button type="button" class="small ghost" data-act="pin">${o.pin ? "ביטול הצמדה" : "הצמדה"}</button>
          <button type="button" class="small ghost" data-act="hide">${o.hidden ? "הצגה" : "הסתרה"}</button>
          <button type="button" class="small ghost" data-act="edit">עריכה</button>
          ${hidden ? "" : `<a class="small" href="/p/${esc(p.id)}" target="_blank" rel="noopener">צפייה</a>`}
        </div></div>`;
    }).join("") || '<p class="muted">לא נמצאו מוצרים.</p>';
    $("#pmore").hidden = list.length <= shown;
  }
  ["#pq", "#pcat", "#pfilter"].forEach(s => $(s).addEventListener("input", () => { shown = 60; renderProducts(); }));
  $("#pmore").addEventListener("click", () => { shown += 60; renderProducts(); });

  function renderArticles() {
    if (!DATA) return;
    const q = $("#aq").value.trim().toLowerCase();
    const list = DATA.articles.filter(a => !q || (ovA(a.id).title || a.title).toLowerCase().includes(q)).sort((a, b) => b.created - a.created);
    $("#alist").innerHTML = list.map(a => {
      const o = ovA(a.id);
      return `<div class="pi${o.hidden ? " off" : ""}" data-id="${esc(a.id)}" data-type="articles" style="grid-template-columns:1fr auto">
        <div><h3>${esc(o.title || a.title)}</h3><div class="meta"><span>${a.kind === "guide" ? "מדריך" : esc(CAT[a.cat] || a.cat || "")}</span>
        <span>${a.created ? new Date(a.created).toLocaleDateString("he-IL") : ""}</span>${o.hidden ? '<span class="tag h">מוסתרת</span>' : ""}
        ${["title", "excerpt", "body"].some(k => o[k]) ? '<span class="tag">נערכה</span>' : ""}</div></div>
        <div class="acts"><button type="button" class="small ghost" data-act="hide">${o.hidden ? "הצגה" : "הסתרה"}</button>
        <button type="button" class="small ghost" data-act="edit">עריכה</button>
        ${o.hidden ? "" : `<a class="small" href="/a/${esc(a.id)}" target="_blank" rel="noopener">צפייה</a>`}</div></div>`;
    }).join("") || '<p class="muted">לא נמצאו כתבות.</p>';
  }
  $("#aq").addEventListener("input", renderArticles);

  async function save(type, id, patch, okText) {
    const r = await api("override", { body: { type, id, patch } });
    DATA.overrides[type][id] = r.override;
    if (!Object.keys(r.override).length) delete DATA.overrides[type][id];
    type === "products" ? renderProducts() : renderArticles();
    toast(okText + " האתר יתעדכן בעוד דקה־שתיים.");
  }

  document.addEventListener("click", async ev => {
    const b = ev.target.closest("button[data-act]");
    if (!b) return;
    const row = b.closest("[data-id]"), id = row.dataset.id, type = row.dataset.type || "products";
    const o = type === "products" ? ovP(id) : ovA(id);
    b.disabled = true;
    try {
      if (b.dataset.act === "hide") await save(type, id, { hidden: !o.hidden }, o.hidden ? "מוצג שוב." : "הוסתר.");
      else if (b.dataset.act === "pin") await save(type, id, { pin: !o.pin }, o.pin ? "ההצמדה בוטלה." : "הוצמד לראש המחלקה.");
      else if (b.dataset.act === "edit") await openEditor(type, id);
    } catch (e) {
      toast(e.message);
    } finally {
      b.disabled = false;
    }
  });

  // ---------- editor ----------
  const FIELDS = {
    products: [["title", "שם המוצר", 1, 90], ["short", "משפט קצר", 2, 200], ["desc", "תיאור (פסקאות מופרדות בשורה ריקה)", 8, 2500], ["tip", "טיפ לפני שקונים", 2, 300]],
    articles: [["title", "כותרת", 1, 140], ["excerpt", "תקציר", 2, 300], ["body", "תוכן (## לכותרת משנה, [[מזהה]] לכרטיס מוצר)", 18, 20000]],
  };
  let editing = null;
  async function openEditor(type, id) {
    const r = await api(`item?type=${type}&id=${encodeURIComponent(id)}`);
    editing = { type, id };
    $("#edTitle").textContent = type === "products" ? "עריכת מוצר" : "עריכת כתבה";
    $("#edFields").innerHTML = FIELDS[type].map(([k, label, rows, max]) => {
      const v = r.override[k] ?? r.item[k] ?? "";
      const input = rows > 1 ? `<textarea name="${k}" rows="${rows}" maxlength="${max}">${esc(v)}</textarea>` : `<input name="${k}" maxlength="${max}" value="${esc(v)}">`;
      return `<label>${label}${input}</label>`;
    }).join("");
    $("#edFields").dataset.orig = JSON.stringify(Object.fromEntries(FIELDS[type].map(([k]) => [k, r.item[k] ?? ""])));
    $("#edMsg").textContent = "";
    $("#ed").showModal();
  }
  $("#edCancel").addEventListener("click", () => $("#ed").close());
  $("#edForm").addEventListener("submit", async ev => {
    ev.preventDefault();
    const orig = JSON.parse($("#edFields").dataset.orig || "{}"), patch = {};
    for (const [k] of FIELDS[editing.type]) {
      const v = ev.target[k].value.trim();
      patch[k] = v === String(orig[k]).trim() ? "" : v; // unchanged = keep the agent's text
    }
    const btn = ev.target.querySelector("button[type=submit]");
    btn.disabled = true;
    try {
      await save(editing.type, editing.id, patch, "נשמר.");
      $("#ed").close();
    } catch (e) {
      $("#edMsg").textContent = e.message;
    } finally {
      btn.disabled = false;
    }
  });

  // ---------- settings ----------
  function fillSettings(s) {
    const f = $("#setForm");
    f.products_per_category.value = s.products_per_category;
    f.articles_per_run.value = s.articles_per_run;
    f.tg_products.value = s.telegram.products_per_run;
    f.tg_drops.value = s.telegram.drops_per_run;
    f.tg_articles.value = s.telegram.articles_per_run;
    for (const k of ["min_rating_percent", "min_orders", "min_price_ils", "max_price_ils"]) f[k].value = s.quality[k];
    f.blocked_words.value = s.blocked_words.join(", ");
  }
  $("#setForm").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, b = f.querySelector("button");
    b.disabled = true;
    $("#setMsg").className = "msg";
    try {
      await api("settings", { body: {
        products_per_category: f.products_per_category.value, articles_per_run: f.articles_per_run.value,
        telegram: { products_per_run: f.tg_products.value, drops_per_run: f.tg_drops.value, articles_per_run: f.tg_articles.value },
        quality: { min_rating_percent: f.min_rating_percent.value, min_orders: f.min_orders.value, min_price_ils: f.min_price_ils.value, max_price_ils: f.max_price_ils.value },
        blocked_words: f.blocked_words.value,
      } });
      $("#setMsg").textContent = "נשמר. ההגדרות ייכנסו לתוקף בהרצה הבאה של הסוכן.";
    } catch (e) {
      $("#setMsg").textContent = e.message;
      $("#setMsg").classList.add("bad");
    } finally {
      b.disabled = false;
    }
  });

  start().catch(() => showLogin());
})();
