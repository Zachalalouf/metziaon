// Small enhancements: listing sort, search results, active search query.
(() => {
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // copy coupon codes
  document.addEventListener('click', async ev => {
    const b = ev.target.closest('[data-copy]');
    if (!b) return;
    const code = b.dataset.copy;
    let ok = false;
    try { await navigator.clipboard.writeText(code); ok = true; } catch (e) {
      const t = document.createElement('textarea'); t.value = code; document.body.appendChild(t); t.select();
      try { ok = document.execCommand('copy'); } catch (e2) {} t.remove();
    }
    if (b.classList.contains('alt')) { b.textContent = ok ? code + ' ✓' : code; return; }
    b.textContent = ok ? 'הועתק ✓' : 'סמנו והעתיקו';
    b.classList.toggle('ok', ok);
    setTimeout(() => { b.textContent = 'העתקה'; b.classList.remove('ok'); }, 2200);
  });

  // hide coupons that expired since the last build
  const now = Date.now();
  document.querySelectorAll('.gen[data-end]').forEach(c => { const end = +c.dataset.end; if (end && end < now) c.remove(); });
  document.querySelectorAll('.cp[data-end]').forEach(c => { const end = +c.dataset.end; if (end && end < now) c.remove(); });

  // coupon category filter
  const cf = document.querySelector('.cp-filter');
  if (cf) cf.addEventListener('click', ev => {
    const b = ev.target.closest('button[data-cat]');
    if (!b) return;
    cf.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b ? 'true' : 'false'));
    document.querySelectorAll('#cps .cp').forEach(c => { c.style.display = !b.dataset.cat || c.dataset.cat === b.dataset.cat ? '' : 'none'; });
  });

  // sort buttons on category pages
  const sortBox = document.querySelector('.sort');
  const grid = document.querySelector('.lh ~ .grid');
  if (sortBox && grid) {
    sortBox.addEventListener('click', ev => {
      const b = ev.target.closest('button[data-sort]');
      if (!b) return;
      sortBox.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b ? 'true' : 'false'));
      const k = b.dataset.sort;
      const items = [...grid.children];
      items.sort((a, c) => k === 'price' ? (+a.dataset.price || 1e9) - (+c.dataset.price || 1e9)
        : k === 'orders' ? (+c.dataset.orders) - (+a.dataset.orders)
        : (+c.dataset.new) - (+a.dataset.new));
      items.forEach(x => grid.appendChild(x));
    });
  }

  // search page
  const res = document.getElementById('res');
  if (res) {
    const q = new URLSearchParams(location.search).get('q') || '';
    const input = document.querySelector('.search input');
    if (input) input.value = q;
    document.getElementById('sh').textContent = q ? `תוצאות עבור "${q}"` : 'חיפוש';
    fetch('/search.json').then(r => r.json()).then(data => {
      const hit = q.trim() ? window.zsRank(data, q).map(x => x.p) : data;
      if (q.trim() && window.zsLog) window.zsLog(q, hit.length);
      if (!hit.length) {
        res.className = '';
        res.innerHTML = '<div class="empty"><b>לא מצאנו מוצרים לחיפוש הזה</b>נסו מילה כללית יותר, למשל "מטבח" או "טלפון".</div>';
        return;
      }
      res.innerHTML = hit.filter(p => /^https:\/\//.test(p.m)).map(p => {
        const img = /^https:\/\//.test(p.m) ? `<img src="${esc(p.m)}" data-full="${esc(p.f)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="imgFail(this)">` : '';
        const meta = (p.r ? `<span class="star">★ ${p.r}%</span>` : '') + (p.o ? `<span>${p.o >= 1000 ? Math.floor(p.o / 1000) + ' אלף+' : p.o} הזמנות</span>` : '');
        return `<a class="pc" href="p/${esc(p.i)}"><div class="ph">${img}${p.p ? `<span class="tag">₪${esc(p.p)}</span>` : ''}</div><h3>${esc(p.t)}</h3><div class="meta">${meta}</div></a>`;
      }).join('');
    }).catch(() => { res.innerHTML = '<div class="empty"><b>החיפוש לא נטען</b>רעננו את הדף ונסו שוב.</div>'; });
  }
})();

// anonymous counting (no cookies): page views and clicks on "buy" buttons, for the admin panel
(() => {
  if (!/^https:$/.test(location.protocol) || /\.github\.io$/.test(location.hostname) || navigator.webdriver) return;
  const send = (url, data) => {
    const body = JSON.stringify(data);
    if (!(navigator.sendBeacon && navigator.sendBeacon(url, body))) fetch(url, { method: 'POST', body, keepalive: true }).catch(() => {});
  };
  const utm = new URLSearchParams(location.search).get('utm_source') || '';
  const ref = document.referrer && !document.referrer.startsWith(location.origin) ? document.referrer : '';
  send('/api/hit', { p: location.pathname, r: ref, u: utm });
  document.addEventListener('click', ev => {
    const a = ev.target.closest('a[data-pid]');
    if (a) send('/api/click', { id: a.dataset.pid });
  });
})();


// email updates: short forms (home, departments) and the full /subscribe page (sign up or manage)
(() => {
  const post = (url, body) => fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
    .then(r => r.json().then(d => (r.ok ? d : Promise.reject(new Error(d.error || 'משהו השתבש')))));
  const params = new URLSearchParams(location.search), token = params.get('t');
  const full = document.getElementById('subFull');
  const say = (form, text, ok) => { const m = form.querySelector('.sub-msg'); m.textContent = text; m.className = 'sub-msg ' + (ok ? 'ok' : 'bad'); };
  const checked = (form, name) => [...form.querySelectorAll(`input[name="${name}"]:checked`)].map(i => i.value);

  document.querySelectorAll('.sub-form').forEach(form => form.addEventListener('submit', async ev => {
    ev.preventDefault();
    if (form === full && token) return; // manage mode is handled below
    const email = form.email.value.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return say(form, 'כתובת המייל לא נראית תקינה');
    if (!form.consent.checked) return say(form, 'כדי להירשם צריך לסמן את תיבת ההסכמה');
    const cats = form.dataset.cats ? [form.dataset.cats] : checked(form, 'cats');
    const freq = (checked(form, 'freq')[0]) || 'weekly';
    const btn = form.querySelector('button[type=submit]');
    btn.disabled = true;
    try {
      const r = await post('/api/sub/subscribe', { email, cats, freq, consent: true, website: form.website ? form.website.value : '' });
      say(form, r.message, true);
      form.email.value = '';
    } catch (e) { say(form, e.message); } finally { btn.disabled = false; }
  }));

  if (!full) return;
  const flash = document.getElementById('subFlash');
  const show = t => { flash.textContent = t; flash.hidden = false; };
  if (params.get('ok') === 'confirmed') show('ההרשמה אושרה. מעכשיו תקבלו עדכונים במייל לפי מה שבחרתם.');
  if (params.get('ok') === 'unsub') show('הוסרתם מרשימת התפוצה ולא תקבלו יותר מיילים. אפשר להירשם שוב בכל רגע.');
  if (params.get('err') === 'link') show('הקישור לא תקין או שפג תוקפו. אפשר להירשם מחדש כאן.');
  if (!token) return;
  // manage mode
  document.getElementById('subH').textContent = 'ניהול העדכונים';
  document.getElementById('subLead').textContent = 'אפשר לשנות כאן תחומים ותדירות, או להפסיק לקבל מיילים.';
  full.querySelector('.sub-email').hidden = true;
  full.querySelector('.sub-consent').hidden = true;
  const btn = document.getElementById('subBtn'), unsub = document.getElementById('unsubBtn');
  btn.textContent = 'שמירת השינויים';
  fetch('/api/sub/me?t=' + encodeURIComponent(token)).then(r => r.json()).then(d => {
    if (d.error) return say(full, d.error);
    full.querySelectorAll('input[name=cats]').forEach(i => (i.checked = d.cats.includes(i.value)));
    full.querySelectorAll('input[name=freq]').forEach(i => (i.checked = i.value === d.freq));
    unsub.hidden = d.status === 'unsub';
    say(full, `העדכונים נשלחים ל־${d.email}` + (d.status === 'unsub' ? ' (כרגע מוסרים מהרשימה; שמירה תחזיר אתכם)' : d.status === 'pending' ? ' (ממתין לאישור במייל)' : ''), true);
  });
  full.addEventListener('submit', async ev => {
    ev.preventDefault();
    btn.disabled = true;
    try {
      await post('/api/sub/update', { t: token, cats: checked(full, 'cats'), freq: checked(full, 'freq')[0] || 'weekly' });
      say(full, 'נשמר.', true);
      unsub.hidden = false;
    } catch (e) { say(full, e.message); } finally { btn.disabled = false; }
  });
  unsub.addEventListener('click', async () => {
    unsub.disabled = true;
    try {
      await fetch('/api/sub/unsubscribe?t=' + encodeURIComponent(token), { method: 'POST' });
      say(full, 'הוסרתם מרשימת התפוצה. אפשר לחזור בכל רגע בלחיצה על "שמירת השינויים".', true);
      unsub.hidden = true;
    } finally { unsub.disabled = false; }
  });
})();
