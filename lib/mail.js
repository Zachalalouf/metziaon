// Email for the "new products" updates: sending through Resend, and the Hebrew email templates.
// Israeli law (Communications Law, section 30A): advertising email needs prior consent, the word "פרסומת"
// at the start of the subject, the sender's name and contact details, and an easy way to unsubscribe in every message.
// Secrets (Cloudflare Pages -> Variables and secrets): RESEND_API_KEY. Optional: MAIL_FROM.

export const SITE_URL = "https://zeshave.co.il";
const SENDER = "צח אללוף (עוסק פטור)";
const CONTACT = "Info@Zach-tech.co.il";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const from = env => env.MAIL_FROM || "שווה <updates@zeshave.co.il>";

async function resend(env, path, body) {
  if (!env.RESEND_API_KEY) throw new Error("חסר RESEND_API_KEY בהגדרות Cloudflare");
  const r = await fetch("https://api.resend.com" + path, {
    method: "POST",
    headers: { authorization: `Bearer ${env.RESEND_API_KEY}`, "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(`Resend ${r.status}: ${JSON.stringify(data).slice(0, 200)}`);
  return data;
}

const unsubHeaders = token => ({
  "List-Unsubscribe": `<${SITE_URL}/api/sub/unsubscribe?t=${token}>, <mailto:${CONTACT}?subject=unsubscribe>`,
  "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
});

function shell(inner, footer) {
  return `<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head>
<body style="margin:0;background:#f3f6f4;font-family:Arial,Helvetica,sans-serif;color:#14201b" dir="rtl">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f6f4"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#ffffff;border-radius:16px;overflow:hidden">
<tr><td style="background:#174a3c;padding:18px 24px;text-align:right"><span style="display:inline-block;background:#ffffff;color:#174a3c;font-weight:bold;font-size:22px;padding:4px 12px;border-radius:8px">שווה</span>
<span style="color:#cfe6dc;font-size:14px;margin-right:10px">מוצרים ששווה להכיר</span></td></tr>
<tr><td style="padding:24px;text-align:right;font-size:16px;line-height:1.6">${inner}</td></tr>
<tr><td style="padding:16px 24px 24px;text-align:right;font-size:12px;line-height:1.6;color:#5d6b65;border-top:1px solid #e3e9e6">${footer}</td></tr>
</table></td></tr></table></body></html>`;
}

const footerText = (token, why) =>
  `${why}<br>השולח: ${SENDER}, ${CONTACT}. האתר מקבל עמלה על חלק מהרכישות דרך הקישורים (קישורי שותפים).<br>`
  + (token ? `<a href="${SITE_URL}/subscribe?t=${token}" style="color:#174a3c">שינוי הקטגוריות והתדירות</a> · <a href="${SITE_URL}/api/sub/unsubscribe?t=${token}" style="color:#174a3c">הסרה מרשימת התפוצה</a>` : "");

export async function sendConfirm(env, email, token, cats, catNames) {
  const list = cats.length ? cats.map(c => catNames[c] || c).join(", ") : "כל הקטגוריות";
  const inner = `<h1 style="font-size:22px;margin:0 0 12px">רק עוד לחיצה אחת</h1>
<p style="margin:0 0 16px">ביקשתם לקבל במייל עדכונים על מוצרים חדשים באתר שווה, בנושאים: <b>${esc(list)}</b>.</p>
<p style="margin:0 0 22px"><a href="${SITE_URL}/api/sub/confirm?t=${token}" style="display:inline-block;background:#174a3c;color:#ffffff;text-decoration:none;font-weight:bold;padding:12px 22px;border-radius:999px">כן, אני רוצה לקבל עדכונים</a></p>
<p style="margin:0;color:#5d6b65;font-size:14px">אם לא ביקשתם את זה, אפשר פשוט להתעלם מהמייל. בלי אישור לא נשלח לכם כלום.</p>`;
  return resend(env, "/emails", {
    from: from(env), to: [email], reply_to: CONTACT, subject: "אישור הרשמה לעדכונים משווה",
    html: shell(inner, footerText("", "קיבלתם את המייל כי מישהו הזין את הכתובת הזו בטופס ההרשמה באתר zeshave.co.il.")),
  });
}

export async function sendManageLink(env, email, token) {
  const inner = `<h1 style="font-size:22px;margin:0 0 12px">אתם כבר רשומים</h1>
<p style="margin:0 0 20px">הכתובת הזו כבר מקבלת עדכונים משווה. אפשר לשנות את הקטגוריות או את התדירות כאן:</p>
<p style="margin:0"><a href="${SITE_URL}/subscribe?t=${token}" style="display:inline-block;background:#174a3c;color:#ffffff;text-decoration:none;font-weight:bold;padding:12px 22px;border-radius:999px">ניהול העדכונים</a></p>`;
  return resend(env, "/emails", {
    from: from(env), to: [email], reply_to: CONTACT, subject: "ניהול העדכונים שלך בשווה", headers: unsubHeaders(token),
    html: shell(inner, footerText(token, "קיבלתם את המייל כי ביקשתם להירשם שוב באתר zeshave.co.il.")),
  });
}

function productCard(p) {
  const url = `${SITE_URL}/p/${encodeURIComponent(p.id)}?utm_source=email`;
  return `<tr><td style="padding:10px 0;border-bottom:1px solid #edf1ef">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
<td width="96" valign="top"><a href="${url}"><img src="${esc(p.m)}" width="88" height="88" alt="" style="display:block;width:88px;height:88px;object-fit:cover;border-radius:10px;border:1px solid #e3e9e6"></a></td>
<td valign="top" style="padding-right:12px;text-align:right">
<a href="${url}" style="color:#14201b;text-decoration:none;font-weight:bold;font-size:15px;line-height:1.4">${esc(p.t)}</a>
${p.s ? `<div style="color:#5d6b65;font-size:13px;line-height:1.5;margin-top:4px">${esc(p.s)}</div>` : ""}
<div style="margin-top:6px;font-size:13px">${p.p ? `<span style="background:#ffd43b;color:#14201b;font-weight:bold;padding:2px 8px;border-radius:999px">₪${esc(p.p)}</span>` : ""}
<a href="${url}" style="color:#174a3c;font-weight:bold;margin-right:8px">לפרטים</a></div></td></tr></table></td></tr>`;
}

// one digest per subscriber; returns {subject, html, headers}
export function digest(sub, items, catNames) {
  const names = [...new Set(items.map(p => catNames[p.c]).filter(Boolean))];
  const where = names.length <= 2 ? names.join(" ו") : `${names.slice(0, 2).join(", ")} ועוד`;
  const subject = `פרסומת: ${items.length} מוצרים חדשים${where ? " ב" + where : ""} | שווה`;
  const inner = `<h1 style="font-size:21px;margin:0 0 6px">${sub.freq === "daily" ? "החדשים של היום" : "החדשים של השבוע"}</h1>
<p style="margin:0 0 10px;color:#5d6b65;font-size:14px">מוצרים שהסוכן שלנו בחר עם דירוג גבוה ואלפי קונים, בתחומים שבחרתם.</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">${items.map(productCard).join("")}</table>
<p style="margin:18px 0 0"><a href="${SITE_URL}/?utm_source=email" style="display:inline-block;background:#174a3c;color:#ffffff;text-decoration:none;font-weight:bold;padding:11px 20px;border-radius:999px">לכל המוצרים באתר</a></p>`;
  return {
    subject,
    html: shell(inner, footerText(sub.token, "קיבלתם את המייל כי נרשמתם לעדכונים באתר zeshave.co.il ואישרתם את ההרשמה.")),
    headers: unsubHeaders(sub.token),
  };
}

// up to 100 messages per call (Resend batch); returns the number accepted
export async function sendBatch(env, messages) {
  if (!messages.length) return 0;
  const res = await resend(env, "/emails/batch", messages.map(m => ({ from: from(env), reply_to: CONTACT, ...m })));
  return (res.data || []).length || messages.length;
}
