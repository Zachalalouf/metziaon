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
    fetch('search.json').then(r => r.json()).then(data => {
      const words = q.toLowerCase().split(/\s+/).filter(Boolean);
      const hit = words.length ? data.filter(p => words.every(w => (p.t + ' ' + p.s + ' ' + p.k).toLowerCase().includes(w))) : data;
      if (!hit.length) {
        res.className = '';
        res.innerHTML = '<div class="empty"><b>לא מצאנו מוצרים לחיפוש הזה</b>נסו מילה כללית יותר, למשל "מטבח" או "טלפון".</div>';
        return;
      }
      res.innerHTML = hit.filter(p => /^https:\/\//.test(p.m)).map(p => {
        const img = /^https:\/\//.test(p.m) ? `<img src="${esc(p.m)}" data-full="${esc(p.f)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="imgFail(this)">` : '';
        const meta = (p.r ? `<span class="star">★ ${p.r}%</span>` : '') + (p.o ? `<span>${p.o >= 1000 ? Math.floor(p.o / 1000) + ' אלף+' : p.o} הזמנות</span>` : '');
        return `<a class="pc" href="p/${esc(p.i)}.html"><div class="ph">${img}${p.p ? `<span class="tag">₪${esc(p.p)}</span>` : ''}</div><h3>${esc(p.t)}</h3><div class="meta">${meta}</div></a>`;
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
