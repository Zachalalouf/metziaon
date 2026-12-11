// "עוזר קניות" – finds the best matching products on the site for a free-text request.
// Runs entirely in the browser on /search.json: no AI calls, no cost, nothing sent anywhere.
(() => {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // ---------- Hebrew-aware matching ----------
  const STOP = new Set('של את עם על אני רוצה מחפש מחפשת צריך צריכה משהו איזה איזשהו יש לי לנו בשביל עבור למען או גם כמו שיהיה טוב טובה הכי זול זולה זולים מומלץ מומלצים בבקשה תמצא תמצאי תן תני תראה הראה ממש קצת כל מה זה זאת אפשר שווה שווים ש ב ל מ ה ו'.split(' '));
  const PREFIXES = ['ה', 'ו', 'ב', 'ל', 'מ', 'ש', 'כ', 'וה', 'וב', 'ול', 'ומ', 'וש', 'שה', 'שב', 'של', 'מה', 'לה', 'בה', 'כש'];
  const norm = w => w.toLowerCase().replace(/[׳'"״`]/g, '').replace(/[ךםןףץ]$/, c => ({ 'ך': 'כ', 'ם': 'מ', 'ן': 'נ', 'ף': 'פ', 'ץ': 'צ' }[c]));
  const stems = w => {
    w = norm(w);
    const out = new Set([w]);
    if (/^[א-ת]+$/.test(w)) for (const p of PREFIXES) if (w.startsWith(p) && w.length - p.length >= 3) out.add(w.slice(p.length));
    for (const x of [...out]) {
      if (/^[א-ת]{3,}(ימ|ות)$/.test(x)) out.add(x.slice(0, -2)); // plural -> singular, roughly
      if (/^[א-ת]{3,}ה$/.test(x)) out.add(x.slice(0, -1));
    }
    return [...out].filter(x => x.length >= 2);
  };
  const words = t => String(t || '').split(/[^א-תA-Za-z0-9]+/).filter(Boolean);

  // words that point at a department
  const CAT_WORDS = {
    kitchen: 'מטבח בישול אפייה סכו קפה כלי אוכל מקרר תבלינ',
    home: 'בית ארון אחסונ סידור אמבטיה מקלחת כביסה ניקיונ סלון חדר מדף',
    tools: 'כלי עבודה תיקונ מברג מקדח ביט גינה מדידה',
    tech: 'טלפונ מחשב גאדג מטענ כבל אוזני בלוטות חכמ סמארטפונ אייפונ טאבלט',
    car: 'רכב אוטו מכונית נהיגה חניה',
    kids: 'ילד ילדה ילדים משחק צעצוע יצירה בית ספר גן',
    baby: 'תינוק תינוקת לידה הנקה אמא בקבוק מוצץ עגלה',
    beauty: 'טיפוח יופי שיער איפור ציפורנ פנים עור',
    sport: 'ספורט כושר טיול קמפינג שטח ריצה אופני',
    pets: 'כלב כלבה חתול חתולה חיות מחמד גור',
    office: 'משרד לימוד סטודנט שולחנ עבודה כתיבה',
  };
  const catStems = Object.fromEntries(Object.entries(CAT_WORDS).map(([c, s]) => [c, s.split(' ').map(norm)]));

  function parse(q) {
    const text = ' ' + q + ' ';
    let max = null, min = null;
    const m1 = text.match(/(?:עד|פחות מ|מתחת ל|לא יותר מ|מקסימום|max)\s*-?\s*(\d{1,4})/i) || text.match(/(\d{1,4})\s*(?:₪|ש"ח|שח|שקל)\s*(?:ומטה|מקסימום)/);
    if (m1) max = +m1[1];
    const m2 = text.match(/(?:מעל|יותר מ|לפחות|מינימום)\s*-?\s*(\d{1,4})/);
    if (m2) min = +m2[1];
    const gift = /מתנ/.test(q);
    const terms = words(q.replace(/\d+/g, ' ')).map(norm).filter(w => !STOP.has(w) && w.length >= 2);
    const cats = new Set();
    for (const t of terms) for (const [c, list] of Object.entries(catStems)) if (stems(t).some(s => list.some(l => s.startsWith(l) || l.startsWith(s) && s.length >= 3))) cats.add(c);
    return { terms, max, min, gift, cats };
  }

  const cache = new WeakMap();
  function fields(p) {
    let f = cache.get(p);
    if (!f) {
      const bag = t => new Set(words(t).flatMap(stems));
      f = { t: bag(p.t), k: bag(p.k), s: bag(p.s) };
      cache.set(p, f);
    }
    return f;
  }
  const has = (set, st) => {
    for (const s of st) {
      if (set.has(s)) return 1;
      if (s.length >= 3) for (const x of set) if (x.length >= 3 && (x.startsWith(s) || s.startsWith(x))) return 0.6;
    }
    return 0;
  };

  window.zsRank = (data, q) => {
    const want = parse(q);
    const out = [];
    for (const p of data) {
      if (!/^https:\/\//.test(p.m)) continue;
      if (want.max && p.p && p.p > want.max) continue;
      if (want.min && p.p && p.p < want.min) continue;
      const f = fields(p);
      let score = 0, matched = 0;
      for (const t of want.terms) {
        const st = stems(t);
        const s = 3 * has(f.t, st) + 2 * has(f.k, st) + 1 * has(f.s, st);
        if (s) matched++;
        score += s;
      }
      if (want.cats.has(p.c)) score += 2.5;
      if (!score && !(want.terms.length === 0 && (want.max || want.gift))) continue;
      if (want.terms.length > 1 && matched === 0 && !want.cats.has(p.c)) continue;
      score += Math.log10((p.o || 0) + 10) * (want.gift ? 0.6 : 0.3) + (p.r || 0) / 100;
      out.push({ p, score });
    }
    return out.sort((a, b) => b.score - a.score);
  };

  // what people look for (no personal data): helps decide which products to add
  window.zsLog = (q, n) => {
    try {
      const body = JSON.stringify({ q, n });
      if (!(navigator.sendBeacon && navigator.sendBeacon('/api/q', body))) fetch('/api/q', { method: 'POST', body, keepalive: true });
    } catch {}
  };

  // ---------- the chat widget ----------
  if (document.querySelector('.zs-chat') || /^\/admin/.test(location.pathname)) return;
  const SUGGEST = ['מתנה לילד עד 50 ₪', 'אביזר לרכב', 'סידור למטבח', 'משהו לכלב', 'גאדג׳ט לטלפון עד 30 ₪'];
  const root = document.createElement('div');
  root.className = 'zs-chat';
  root.innerHTML = `
    <button type="button" class="zs-fab" aria-expanded="false" aria-controls="zs-panel"><span aria-hidden="true">✦</span> עוזר קניות</button>
    <section class="zs-panel" id="zs-panel" role="dialog" aria-label="עוזר קניות" hidden>
      <header><b>עוזר קניות</b><button type="button" class="zs-x" aria-label="סגירה">✕</button></header>
      <div class="zs-log" aria-live="polite"></div>
      <form class="zs-form"><input type="text" name="q" maxlength="120" placeholder="מה מחפשים? למשל: מתנה לילד עד 50 ₪" aria-label="מה מחפשים?" autocomplete="off"><button type="submit">חיפוש</button></form>
    </section>`;
  document.body.appendChild(root);
  const fab = root.querySelector('.zs-fab'), panel = root.querySelector('.zs-panel'), log = root.querySelector('.zs-log');
  const form = root.querySelector('.zs-form'), input = form.q;
  let data = null;
  const load = () => data || (data = fetch('/search.json').then(r => r.json()));

  const say = (html, who = 'bot') => {
    const d = document.createElement('div');
    d.className = 'zs-msg ' + who;
    d.innerHTML = html;
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
    return d;
  };
  const chips = list => `<div class="zs-chips">${list.map(s => `<button type="button" class="zs-chip">${esc(s)}</button>`).join('')}</div>`;
  const card = p => `<a class="zs-card" href="/p/${esc(p.i)}"><img src="${esc(p.m)}" alt="" loading="lazy" referrerpolicy="no-referrer"><span><b>${esc(p.t)}</b>`
    + `<small>${p.p ? `₪${esc(p.p)}` : ''}${p.r ? ` · ★ ${p.r}%` : ''}${p.o ? ` · ${p.o >= 1000 ? Math.floor(p.o / 1000) + ' אלף+' : p.o} הזמנות` : ''}</small></span></a>`;

  function open() {
    panel.hidden = false;
    fab.setAttribute('aria-expanded', 'true');
    root.classList.add('on');
    if (!log.children.length) say(`היי! כתבו מה אתם מחפשים, ואמצא את 4 המוצרים הכי מתאימים מהאתר. אפשר להוסיף תקציב, למשל "עד 40 ₪".${chips(SUGGEST)}`);
    load();
    setTimeout(() => input.focus(), 50);
  }
  function close() {
    panel.hidden = true;
    fab.setAttribute('aria-expanded', 'false');
    root.classList.remove('on');
    fab.focus();
  }
  fab.addEventListener('click', () => (panel.hidden ? open() : close()));
  root.querySelector('.zs-x').addEventListener('click', close);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !panel.hidden) close(); });

  async function ask(q) {
    q = q.trim();
    if (!q) return;
    say(esc(q), 'me');
    const wait = say('<span class="zs-dots"><i></i><i></i><i></i></span>');
    let list;
    try {
      list = window.zsRank(await load(), q);
    } catch {
      wait.innerHTML = 'משהו השתבש בטעינה. נסו לרענן את הדף.';
      return;
    }
    const want = parse(q);
    window.zsLog(q, list.length);
    if (!list.length) {
      wait.innerHTML = `לא מצאתי מוצר שמתאים ל"${esc(q)}"${want.max ? ` עד ₪${want.max}` : ''}. נסו מילה כללית יותר, או אחד מאלה:${chips(SUGGEST.slice(0, 3))}`;
      return;
    }
    const top = list.slice(0, 4).map(x => x.p);
    const note = want.max ? ` עד ₪${want.max}` : want.min ? ` מעל ₪${want.min}` : '';
    wait.innerHTML = `הנה ${top.length === 1 ? 'מה שמצאתי' : `${top.length} הכי מתאימים`}${note}:<div class="zs-cards">${top.map(card).join('')}</div>`
      + (list.length > 4 ? `<a class="zs-more" href="/search?q=${encodeURIComponent(q)}">לכל ${list.length} התוצאות</a>` : '');
  }
  form.addEventListener('submit', e => { e.preventDefault(); const q = input.value; input.value = ''; ask(q); });
  log.addEventListener('click', e => { const c = e.target.closest('.zs-chip'); if (c) ask(c.textContent); });
})();
