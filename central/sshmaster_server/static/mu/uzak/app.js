// masterui.app/uzak arayüzü: giriş, bilgisayar kartları, uzak masaüstü ve konsol. Kaynak: masterui deposu web/ (siteye scripts/web-kopya.js ile kopyalanır).
import { api, login, saved, newId, createLink, createSession, deviceName } from './link.js'; import { t, lang } from './texts.js';
const $ = (q, e = document) => e.querySelector(q); const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const app = $('#app'); const view = $('#view'); const typist = $('#typist'); const PORTAL = /^https?:/.test($('meta[name=mt-portal]').content) ? $('meta[name=mt-portal]').content : 'https://mastertool.download';
const ICE = window.__muiIce || [{ urls: ['stun:stun.cloudflare.com:3478', 'stun:stun.l.google.com:19302'] }]; const TOUCH = matchMedia('(pointer: coarse)').matches;
const ICON = { desk: '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8.5 20h7M12 16.5V20"/>', shell: '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M7 9.5l3 2.5-3 2.5M12.5 15h4.5"/>', restart: '<path d="M4 12a8 8 0 1 0 2.6-5.9M4 4v4.5h4.5"/>', power: '<path d="M12 3v9M6.6 6.6a8 8 0 1 0 10.8 0"/>', exit: '<path d="M10 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h5M15 8l4 4-4 4M19 12H9"/>', back: '<path d="M15 5l-7 7 7 7"/>', keys: '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M8 14.2h8"/>', up: '<path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/>', fit: '<path d="M4 9V5.5A1.5 1.5 0 0 1 5.5 4H9M15 4h3.5A1.5 1.5 0 0 1 20 5.5V9M20 15v3.5a1.5 1.5 0 0 1-1.5 1.5H15M9 20H5.5A1.5 1.5 0 0 1 4 18.5V15"/>' };
const icon = (k) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>`; const newer = (a, b) => { const p = (v) => String(v).split(/[.-]/).map((x) => parseInt(x, 10) || 0); const [x, y] = [p(a), p(b)]; for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); return false; };
const isWin = (d) => /^windows/i.test(d.os); const osName = (s) => { const m = /^Windows_NT 10\.0\.(\d+)/.exec(s); return m ? `Windows ${Number(m[1]) >= 22000 ? 11 : 10}` : s; };
document.documentElement.lang = lang; document.title = `${t('title')} · Master UI`;

let me = null; let link = null; let data = null; let latest = ''; let state = 'wait'; const jobs = { upd: new Map(), pwr: new Map() }; let ses = null;   // ses: açık uzak masaüstü / konsol ekranı

// ---- giriş
function loginPage(note = '') {
  app.innerHTML = `<main class="login"><img src="/uzak/icon.svg" alt="" width="64" height="64"><h1>${esc(t('title'))}</h1><p class="dim">${esc(t('lead'))}</p>
    <form><label>${esc(t('email'))}<input name="email" type="email" autocomplete="username" inputmode="email" autocapitalize="none" required></label><label>${esc(t('pass'))}<input name="password" type="password" autocomplete="current-password" required></label>
    <label class="check"><input name="keep" type="checkbox"><span>${esc(t('keep'))}</span></label><p class="err" role="alert">${esc(note)}</p><button class="btn primary">${esc(t('login'))}</button></form>
    <p class="dim small">${esc(t('acct'))}</p><nav><a href="${esc(PORTAL)}/sifremi-unuttum">${esc(t('forgot'))}</a><a href="${esc(PORTAL)}/kayit">${esc(t('signup'))}</a></nav></main>`;
  const f = $('form'); const err = $('.err'); const b = $('button', f); f.addEventListener('submit', async (e) => {
    e.preventDefault(); if (b.disabled) return; b.disabled = true; b.textContent = t('wait'); err.textContent = '';
    try { const r = await login(f.email.value.trim(), f.password.value); me = { id: newId(), key: r.key, email: r.email }; if (f.keep.checked) { me.keep = true; await saved.put({ id: me.id, key: me.key, email: me.email }); } start(); } catch (x) { b.disabled = false; b.textContent = t('login'); const k = `e.${x.code}`; err.textContent = t(k) === k ? t('e.other') : t(k); }
  });
}
// Aynı tarayıcıda ikinci sekme ayrı bir kimlikle bağlanır: iki sekme aynı kimliği kullansa iletiler karışırdı
const own = () => new Promise((ok) => { if (!navigator.locks) { ok(true); return; } navigator.locks.request('mui-uzak', { ifAvailable: true }, (l) => { ok(!!l); return l ? new Promise(() => {}) : undefined; }).catch(() => ok(true)); });
async function start() {
  if (me.keep && !(await own())) me = { ...me, id: newId(), keep: false, extra: true }; state = 'wait'; data = null; draw();
  link = createLink({ id: me.id, key: me.key, name: deviceName(), onList: (v) => { data = v; settle(); draw(); }, onMessage: message, onState: (s) => { if (s === 'out') { quit(t('expired')); return; } if (s !== state) { state = s; draw(); } } }); link.kick(); versions();
}
const versions = () => api('/releases/latest', { method: 'GET' }).then((r) => { latest = (r && r.version) || ''; draw(); }).catch(() => {});
async function quit(note = '') { const l = link; link = null; closeView(); jobs.upd.clear(); jobs.pwr.clear(); data = null; me = null; loginPage(note); await saved.clear(); if (l) await l.stop({ forget: true }); if (!note) await api('/auth/logout', { body: {} }).catch(() => {}); }

// ---- bilgisayar kartları
const ago = (ms) => { const m = Math.max(1, Math.round((Date.now() - ms) / 60000)); return m < 60 ? t('min', { n: m }) : m < 1440 ? t('hour', { n: Math.round(m / 60) }) : t('day', { n: Math.round(m / 1440) }); };
const LIVE = { upd: ['ask', 'work', 'perm', 'setup'], pwr: ['ask', 'count', 'go', 'boot'] };
function jobRow(d) {
  const u = jobs.upd.get(d.id); const p = jobs.pwr.get(d.id); const out = [];
  if (u) out.push(`<div class="job" data-job="upd">${LIVE.upd.includes(u.st) ? '<i class="spin"></i>' : ''}<span>${esc(t(`u.${u.st}`, { p: u.pct ? `%${u.pct}` : '' }))}</span>${LIVE.upd.includes(u.st) ? '' : `<button class="btn small" data-a="clear" data-v="upd">${esc(t('ok'))}</button>`}</div>`);
  if (p) out.push(`<div class="job" data-job="pwr" data-st="${p.st}">${LIVE.pwr.includes(p.st) ? '<i class="spin"></i>' : ''}<span>${esc(t(`p.${p.st}`, { n: Math.max(0, Math.ceil((p.to - Date.now()) / 1000)) }))}</span>${p.st === 'held' && d.online ? `<button class="btn small bad" data-a="force">${esc(t('force'))}</button>` : ''}${p.st === 'go' ? '' : `<button class="btn small" data-a="clear" data-v="pwr">${esc(t(['ask', 'count'].includes(p.st) ? 'cancel' : 'ok'))}</button>`}</div>`); return out.join('');
}
function card(d) {
  const old = latest && d.ver && newer(latest, d.ver); const can = old && d.online && isWin(d) && d.open; const busy = (k) => { const j = jobs[k].get(d.id); return j && LIVE[k].includes(j.st); };
  const note = !d.online ? '' : isWin(d) && !d.open ? t('noRemote') : !d.sh && newer('0.2.5', d.ver) ? t('needShell') : !d.sh ? t('noRemote') : ''; const act = (a, k, on, cls = '') => `<button class="act${cls}" data-a="${a}" ${on ? '' : 'disabled'}>${icon(k)}<span>${esc(t(a))}</span></button>`;
  return `<article class="pc${d.online ? '' : ' off'}" data-id="${esc(d.id)}"><header><i class="dot${d.online ? ' on' : ''}"></i><div><h2>${esc(d.name)}</h2><p class="dim">${esc([d.online ? t('on') : t('off', { v: ago(d.seen) }), osName(d.os)].filter(Boolean).join(' · '))}</p></div></header>
    ${d.ver ? `<p class="ver"><span>Master UI ${esc(d.ver)}${latest && !old ? ` · ${esc(t('latest'))}` : ''}</span>${can && !busy('upd') ? `<button class="btn small accent" data-a="update">${icon('up')}${esc(t('update', { v: latest }))}</button>` : old && d.online && !isWin(d) ? `<small>${esc(t('manual', { v: latest }))}</small>` : ''}</p>` : ''}
    ${d.online ? `<div class="acts">${isWin(d) ? act('desk', 'desk', d.open, ' main') : ''}${act('shell', 'shell', d.sh, isWin(d) ? '' : ' main')}${act('restart', 'restart', d.pw && !busy('pwr'))}${act('shutdown', 'power', d.pw && !busy('pwr'), ' bad')}</div>` : ''}${jobRow(d)}${note ? `<p class="note">${esc(note)}</p>` : ''}</article>`;
}
let shown = ''; function draw() {
  if (!me) return; const l = data && data.list; const empty = (a, b) => `<div class="empty"><h2>${esc(t(a))}</h2><p class="dim">${esc(t(b))}</p>${a === 'none' ? `<a class="btn" href="/">${esc(t('get'))}</a>` : ''}</div>`;
  const html = `<header class="top"><img src="/uzak/icon.svg" alt="" width="30" height="30"><h1>${esc(t('title'))}</h1><button class="btn ghost" data-a="logout" title="${esc(me.email)}">${icon('exit')}<span>${esc(t('logout'))}</span></button></header>
    <main class="list">${state === 'offline' ? `<p class="bar" role="status">${esc(t('offline'))}</p>` : ''}${!l ? `<p class="load"><i class="spin"></i>${esc(t('loading'))}</p>` : l.length ? l.map(card).join('') : data.hidden ? empty('hidden', 'hiddenText') : empty('none', 'noneText')}</main>`;
  if (html === shown && app.querySelector('.top')) return; shown = html; const f = document.activeElement && app.contains(document.activeElement) ? [document.activeElement.closest('.pc')?.dataset.id, document.activeElement.dataset.a] : null; app.innerHTML = html;
  if (f && f[1]) { const e = $(`${f[0] ? `.pc[data-id="${CSS.escape(f[0])}"] ` : ''}[data-a="${f[1]}"]`, app); if (e) e.focus({ preventScroll: true }); }
}
setInterval(() => { if (me) draw(); }, 1000); setInterval(() => { if (me && link) versions(); }, 1800000);

// ---- güncelleme ve güç: iletiler ve durumlar programdakiyle aynı (src/remote/update.js, power.js)
function setJob(kind, id, o, st, more = {}) {
  Object.assign(o, more); o.st = st; clearTimeout(o.timer); jobs[kind].set(id, o); const at = (ms, s) => { o.timer = setTimeout(() => { if (jobs[kind].get(id) === o) { if (s) setJob(kind, id, o, s); else { jobs[kind].delete(id); draw(); } } }, ms); };
  if (kind === 'upd') { if (st === 'ask') at(25000, 'silent'); else if (LIVE.upd.includes(st)) at(900000, 'silent'); else if (st === 'done') at(8000); } else if (st === 'ask') at(25000, 'silent'); else if (st === 'count') { o.to = Date.now() + 30000; at(55000, 'silent'); } else if (st === 'go') at(120000, 'held'); else if (st === 'boot') at(900000); draw();
}
function power(d, act, force = false) { const o = { sid: newId(), act, to: 0 }; const old = jobs.pwr.get(d.id); if (old) clearTimeout(old.timer); setJob('pwr', d.id, o, 'ask'); link.send(d.id, { k: 'pwr', sid: o.sid, act, ...(force ? { force: true } : {}) }).catch(() => setJob('pwr', d.id, o, 'silent')); }
function update(d) { const o = { sid: newId(), pct: 0 }; setJob('upd', d.id, o, 'ask'); link.send(d.id, { k: 'upd', sid: o.sid }).catch(() => setJob('upd', d.id, o, 'silent')); }
function clear(kind, id) { const o = jobs[kind].get(id); if (!o) return; clearTimeout(o.timer); if (kind === 'pwr' && ['ask', 'count'].includes(o.st)) link.send(id, { k: 'pwrx', sid: o.sid }).catch(() => {}); jobs[kind].delete(id); draw(); }
function settle() {   // liste değişince: kapanan, geri gelen ve güncellenen bilgisayarın işi biter
  for (const [id, o] of [...jobs.pwr]) { const d = data.list.find((x) => x.id === id); if (!d) continue; if (!d.online && ['go', 'held'].includes(o.st)) { if (o.act === 'restart') setJob('pwr', id, o, 'boot'); else clear('pwr', id); } else if (d.online && o.st === 'boot') clear('pwr', id); }
  for (const [id, o] of [...jobs.upd]) { const d = data.list.find((x) => x.id === id); if (d && d.online && latest && !newer(latest, d.ver) && LIVE.upd.includes(o.st)) setJob('upd', id, o, 'done'); }
}
function message(from, m) {
  if (ses && ses.link && ses.link.take(from, m)) return; if (m.k === 'pwrs') { const o = jobs.pwr.get(from); if (o && o.sid === m.sid) setJob('pwr', from, o, ['count', 'go', 'off', 'denied', 'busy', 'rec', 'fail'].includes(m.st) ? m.st : 'fail'); } else if (m.k === 'upds') { const o = jobs.upd.get(from); if (o && o.sid === m.sid) setJob('upd', from, o, ['work', 'perm', 'setup', 'off', 'rec', 'none', 'login', 'denied', 'portable', 'fail'].includes(m.st) ? m.st : 'fail', { pct: Number.isInteger(m.pct) && m.pct >= 0 && m.pct <= 100 ? m.pct : 0 }); }
}
function sure(title, text, yes, bad) {
  const q = $('#ask'); q.innerHTML = `<h2>${esc(title)}</h2><p>${esc(text)}</p><div class="row"><button class="btn" value="no">${esc(t('cancel'))}</button><button class="btn ${bad ? 'bad' : 'primary'}" value="yes">${esc(yes)}</button></div>`;
  return new Promise((ok) => { q.onclose = () => ok(q.returnValue === 'yes'); q.onclick = (e) => { if (e.target === q) q.close('no'); else if (e.target.value) q.close(e.target.value); }; q.returnValue = ''; q.showModal(); $('button', q).focus(); });
}
app.addEventListener('click', async (e) => {
  const b = e.target.closest('[data-a]'); if (!b || b.disabled || !me) return; const a = b.dataset.a; if (a === 'logout') { quit(); return; } const id = b.closest('.pc').dataset.id; const d = data.list.find((x) => x.id === id); if (!d) return;
  if (a === 'desk' || a === 'shell') openView(d, a); else if (a === 'update') update(d); else if (a === 'clear') clear(b.dataset.v, id); else if (a === 'force') power(d, (jobs.pwr.get(id) || {}).act || 'shutdown', true);
  else if (await sure(t(a === 'restart' ? 'sureR' : 'sureS', { name: d.name }), t(a === 'restart' ? 'sureText' : 'sureSText'), t(a), a === 'shutdown') && link) power(d, a);
});

// ---- yazı girişi: telefon klavyesi harfleri tek tek değil kelimeyi değiştirerek yazar; eski ve yeni metin karşılaştırılıp fark gönderilir
const PAD = '\u200b\u200b\u200b\u200b'; const typing = { text: () => {}, back: () => {}, enter: () => {} }; let was = PAD; const reset = () => { typist.value = was = PAD; typist.setSelectionRange(PAD.length, PAD.length); };
typist.addEventListener('focus', reset); typist.addEventListener('input', (e) => {
  const v = typist.value; const [a, b] = [[...was], [...v]]; let i = 0; while (i < a.length && i < b.length && a[i] === b[i]) i++; const add = b.slice(i).join('').replace(/\u200b/g, ''); for (let n = a.length - i; n > 0; n--) typing.back(); was = v;
  add.split('\n').forEach((x, n) => { if (n) typing.enter(); if (x) typing.text(x); }); if (!e.isComposing && (v.length > 60 || !v.startsWith('\u200b\u200b') || add.includes('\n'))) reset();
});
typist.addEventListener('compositionend', () => setTimeout(() => { if (typist.value.length > 60 || !typist.value.startsWith('\u200b\u200b')) reset(); }, 0));

// ---- uzak masaüstü ve konsolun ortak ekranı
let wake = null; const awake = async (on) => { try { if (on) wake = await navigator.wakeLock.request('screen'); else if (wake) { await wake.release(); wake = null; } } catch { /* desteklenmiyor */ } };
const place = () => { const v = window.visualViewport; if (v && !view.hidden) { view.style.height = `${v.height}px`; view.style.transform = `translateY(${v.offsetTop}px)`; if (ses && ses.fit) ses.fit(); } }; if (window.visualViewport) { visualViewport.addEventListener('resize', place); visualViewport.addEventListener('scroll', place); } addEventListener('resize', place);
const KEYS = { desk: [['Esc', 'Escape'], ['Tab', 'Tab'], ['Ctrl', '*ControlLeft'], ['Alt', '*AltLeft'], ['Shift', '*ShiftLeft'], ['Win', 'MetaLeft'], ['←', 'ArrowLeft'], ['↑', 'ArrowUp'], ['↓', 'ArrowDown'], ['→', 'ArrowRight'], ['Del', 'Delete'], ['Alt+Tab', 'AltLeft Tab'], ['Ctrl+Shift+Esc', 'ControlLeft ShiftLeft Escape'], ['F5', 'F5'], ['Home', 'Home'], ['End', 'End'], ['PgUp', 'PageUp'], ['PgDn', 'PageDown']],
  shell: [['Esc', '\x1b'], ['Tab', '\t'], ['Ctrl', '*ctrl'], ['Alt', '*alt'], ['Ctrl+C', '\x03'], ['←', '^D'], ['↑', '^A'], ['↓', '^B'], ['→', '^C'], ['Home', '^H'], ['End', '^F'], ['PgUp', '\x1b[5~'], ['PgDn', '\x1b[6~'], ['Ctrl+D', '\x04'], ['Ctrl+Z', '\x1a'], ['|', '|'], ['~', '~'], ['/', '/'], ['-', '-']] };
function openView(d, kind) {
  closeView(); history.pushState({ v: 1 }, ''); document.body.classList.add('viewing'); view.hidden = false; view.className = `v-${kind}`;
  view.innerHTML = `<header><button class="tool" data-t="back" aria-label="${esc(t('back'))}">${icon('back')}</button><b>${esc(d.name)}</b><small></small><select hidden aria-label="${esc(t('screen', { n: '' }))}"></select>${kind === 'desk' ? `<button class="tool" data-t="cad" hidden>Ctrl+Alt+Del</button><button class="tool" data-t="fit" hidden aria-label="${esc(t('fit'))}">${icon('fit')}</button>` : `<button class="tool" data-t="copy">${esc(t('copy'))}</button><button class="tool" data-t="paste">${esc(t('paste'))}</button>`}<button class="tool" data-t="keys" aria-label="${esc(t('keys'))}">${icon('keys')}</button></header>
    <div id="stage">${kind === 'desk' ? '<video autoplay muted playsinline disablepictureinpicture></video>' : '<div id="term"></div>'}</div><div class="keys">${KEYS[kind].map(([n, k]) => `<button data-k="${esc(k)}">${esc(n)}</button>`).join('')}</div>
    <div class="msg"><i class="spin"></i><p></p><small></small><div class="row"><button class="btn" data-t="back">${esc(t('back'))}</button><button class="btn primary" data-t="again" hidden>${esc(t('again'))}</button></div></div>`;
  const s = ses = { d, kind, live: false, ch: null, mods: new Set() }; const say = (x, hint = '', again = false) => { const m = $('.msg', view); m.hidden = !x; $('p', m).textContent = x || ''; $('small', m).textContent = hint; $('[data-t=again]', m).hidden = !again; $('.spin', m).hidden = again; }; s.say = say;
  s.send = (o) => { if (s.live && s.ch && s.ch.readyState === 'open') s.ch.send(JSON.stringify(o)); }; s.idle = () => say(''); (kind === 'desk' ? desktop : shell)(s); s.connect(); place(); awake(true);
}
function connect(s, extra, onChannel, onTrack = () => {}) {
  s.live = false; if (s.link) s.link.close(); s.say(t('s.ask', { name: s.d.name }));
  s.link = createSession({ link, to: s.d.id, kind: s.kind === 'desk' ? 'ask' : 'sh', extra, ice: ICE, onTrack, onChannel: (ch) => { s.ch = ch; onChannel(ch); }, onStage(st) { if (ses !== s) return; if (st === 'on') { s.live = true; view.classList.add('live'); s.idle(); if (s.up) s.up(); } else s.say(t(`s.${st}`, { name: s.d.name }), st === 'wait' ? t('s.waitHint') : ''); },
    onEnd(why) { if (ses !== s) return; s.live = false; view.classList.remove('live'); typist.blur(); const k = `w.${why}`; s.say(t(k) === k ? t('w.peer') : t(k), '', true); } });
}
function closeView(back) { const s = ses; if (!s) return; ses = null; if (s.link) s.link.close(); if (s.stop) s.stop(); typist.blur(); awake(false); view.hidden = true; view.classList.remove('live'); view.innerHTML = ''; document.body.classList.remove('viewing'); if (!back && history.state && history.state.v) history.back(); }
addEventListener('popstate', () => closeView(true));
view.addEventListener('click', async (e) => {
  const s = ses; if (!s) return; const k = e.target.closest('[data-k]'); if (k) { if (k.dataset.k[0] === '*' && k.dataset.k.length > 1) { const m = k.dataset.k.slice(1); if (!s.mods.delete(m)) s.mods.add(m); k.classList.toggle('on', s.mods.has(m)); } else s.key(k.dataset.k); return; }
  const a = (e.target.closest('[data-t]') || {}).dataset; if (!a) return; if (a.t === 'back') closeView(); else if (a.t === 'again') s.connect(); else if (a.t === 'keys') { view.classList.toggle('show-keys'); if (document.activeElement === typist) typist.blur(); else typist.focus({ preventScroll: true }); place(); } else if (s.tool) s.tool(a.t);
});
// Tuş şeridi klavyeyi kapatmasın: düğmeler odak almaz
view.addEventListener('pointerdown', (e) => { if (e.target.closest('.keys')) e.preventDefault(); }); view.addEventListener('mousedown', (e) => { if (e.target.closest('.keys')) e.preventDefault(); });
const modsOff = (s) => { s.mods.clear(); view.querySelectorAll('.keys .on').forEach((x) => x.classList.remove('on')); };

// ---- uzak masaüstü
function desktop(s) {
  const stage = $('#stage'); const video = $('video', stage); const info = $('header small', view); const sel = $('select', view); let lock = ''; let z = 1; let px = 0; let py = 0; stage.tabIndex = 0;
  s.connect = () => connect(s, { name: deviceName() }, (ch) => { ch.onmessage = (x) => { let d; try { d = JSON.parse(x.data); } catch { return; } if (d.k !== 'info' || !Array.isArray(d.displays)) return; lock = ['lock', 'secure', 'guard'].includes(d.lock) ? d.lock : ''; if (s.live) s.idle(); sel.replaceChildren(...d.displays.map((q, i) => new Option(`${t('screen', { n: i + 1 })} · ${q.w}×${q.h}`, q.key))); sel.value = d.cur; sel.hidden = d.displays.length < 2; }; }, (st) => { video.srcObject = st; video.play().catch(() => {}); });
  s.idle = () => { $('[data-t=cad]', view).hidden = lock !== 'guard'; s.say(lock && lock !== 'guard' ? t(`l.${lock}`) : ''); }; const send = (o) => { if (!lock || lock === 'guard' || o.k === 'up' || o.k === 'disp') s.send(o); };
  sel.onchange = () => { send({ k: 'up' }); send({ k: 'disp', key: sel.value }); home(); };
  // Görüntü ekrana sığdırılır; yakınlaştırınca kenarlar içeride kalacak kadar kaydırılır
  const draw1 = () => { const [w, h] = [stage.clientWidth, stage.clientHeight]; const [vw, vh] = [video.videoWidth || 16, video.videoHeight || 9]; const f = Math.min(w / vw, h / vh) * z; const [a, b] = [vw * f, vh * f]; const lim = (p, size, box) => (size <= box ? (box - size) / 2 : Math.min(0, Math.max(box - size, p))); px = lim(px, a, w); py = lim(py, b, h); video.style.cssText = `width:${a}px;height:${b}px;transform:translate(${px}px,${py}px)`; $('[data-t=fit]', view).hidden = z === 1; };
  const zoom = (n, cx, cy) => { const o = z; z = Math.max(1, Math.min(6, n)); const r = stage.getBoundingClientRect(); const [x, y] = [cx - r.left, cy - r.top]; px = x - ((x - px) * z) / o; py = y - ((y - py) * z) / o; draw1(); }; const home = () => { z = 1; draw1(); }; s.fit = draw1; const ro = new ResizeObserver(draw1); ro.observe(stage); video.addEventListener('resize', draw1); video.addEventListener('loadedmetadata', draw1);
  const pos = (x, y) => { const r = video.getBoundingClientRect(); return { x: Math.max(0, Math.min(1, (x - r.left) / (r.width || 1))), y: Math.max(0, Math.min(1, (y - r.top) / (r.height || 1))) }; };
  let next = null; const flush = () => { if (next) { const p = next; next = null; send({ k: 'm', ...p }); } }; const move = (x, y) => { if (!next) setTimeout(flush, 12); next = pos(x, y); }; const press = (b, d, p) => { flush(); send({ k: 'b', b, d, ...p }); }; const tap = (b, x, y) => { const p = pos(x, y); send({ k: 'm', ...p }); press(b, 1, p); press(b, 0, p); };
  let wx = 0; let wy = 0; const wheel = (dx, dy) => { wx += dx; wy += dy; const x = Math.trunc(wx); const y = Math.trunc(wy); wx -= x; wy -= y; if (x || y) send({ k: 'w', x, y }); };

  // Dokunma: dokun = tıkla · uzun bas = sağ tık · uzun basıp sürükle = sol tuşla taşı · tek parmak = kaydır (yakınken görüntüyü) · iki parmak = kaydır / yakınlaştır
  const P = new Map(); let mode = ''; let hold = 0; let from = null; let two = null; let last = null; const mid = () => { const [a, b] = [...P.values()]; return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, d: Math.hypot(a.x - b.x, a.y - b.y) }; };
  stage.addEventListener('pointerdown', (e) => { if (e.pointerType === 'mouse') return; e.preventDefault(); try { stage.setPointerCapture(e.pointerId); } catch { /* bitti */ } P.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (P.size === 1) { mode = 'tap'; from = { x: e.clientX, y: e.clientY }; hold = setTimeout(() => { if (mode === 'tap') { mode = 'hold'; if (navigator.vibrate) navigator.vibrate(12); } }, 450); } else if (P.size === 2) { clearTimeout(hold); if (mode === 'drag') press(0, 0, pos(from.x, from.y)); mode = 'two'; two = { ...mid(), k: '' }; two.d0 = two.d; two.x0 = two.x; two.y0 = two.y; } });
  stage.addEventListener('pointermove', (e) => { if (e.pointerType === 'mouse') { move(e.clientX, e.clientY); return; } const p = P.get(e.pointerId); if (!p) return; const [dx, dy] = [e.clientX - p.x, e.clientY - p.y]; p.x = e.clientX; p.y = e.clientY;
    if (mode === 'two') { const m = mid(); if (!two.k) two.k = Math.abs(m.d - two.d0) > 24 ? 'zoom' : Math.hypot(m.x - two.x0, m.y - two.y0) > 12 ? 'wheel' : ''; if (two.k === 'zoom') { px += m.x - two.x; py += m.y - two.y; zoom((z * m.d) / (two.d || 1), m.x, m.y); } else if (two.k === 'wheel') wheel(-(m.x - two.x) * 3, (m.y - two.y) * 3); two.x = m.x; two.y = m.y; two.d = m.d; return; }
    const far = Math.hypot(e.clientX - from.x, e.clientY - from.y); if (mode === 'tap' && far > 10) { clearTimeout(hold); mode = z > 1 ? 'pan' : 'wheel'; if (mode === 'wheel') send({ k: 'm', ...pos(from.x, from.y) }); } else if (mode === 'hold' && far > 6) { mode = 'drag'; const q = pos(from.x, from.y); send({ k: 'm', ...q }); press(0, 1, q); }
    if (mode === 'pan') { px += dx; py += dy; draw1(); } else if (mode === 'wheel') wheel(-dx * 3, dy * 3); else if (mode === 'drag') { from = { x: e.clientX, y: e.clientY }; move(e.clientX, e.clientY); } });
  const lift = (e) => { if (!P.delete(e.pointerId)) return; clearTimeout(hold); if (P.size) return; const done = mode; mode = ''; if (e.type === 'pointercancel') { if (done === 'drag') press(0, 0, pos(from.x, from.y)); return; }
    if (done === 'tap') { const near = last && Date.now() - last.at < 450 && Math.hypot(last.x - from.x, last.y - from.y) < 28; const at = near ? last : from; tap(0, at.x, at.y); last = near ? null : { ...from, at: Date.now() }; } else if (done === 'hold') tap(2, from.x, from.y); else if (done === 'drag') press(0, 0, pos(e.clientX, e.clientY)); }; stage.addEventListener('pointerup', lift); stage.addEventListener('pointercancel', lift); for (const ev of ['touchstart', 'touchend']) stage.addEventListener(ev, (e) => e.preventDefault(), { passive: false });

  // Fare
  const btns = new Set(); stage.addEventListener('mousedown', (e) => { e.preventDefault(); stage.focus({ preventScroll: true }); btns.add(e.button); press(e.button, 1, pos(e.clientX, e.clientY)); }); const mup = (e) => { if (btns.delete(e.button)) press(e.button, 0, pos(e.clientX, e.clientY)); }; addEventListener('mouseup', mup); stage.addEventListener('contextmenu', (e) => e.preventDefault()); stage.addEventListener('auxclick', (e) => e.preventDefault());
  stage.addEventListener('wheel', (e) => { e.preventDefault(); if (e.ctrlKey) { zoom(z * Math.exp(-e.deltaY / 200), e.clientX, e.clientY); return; } const m = e.deltaMode === 1 ? 40 : 1.2; wheel(e.deltaX * m, -e.deltaY * m); }, { passive: false });

  // Klavye: gerçek klavyede tuşun yeri, telefon klavyesinde metin gider
  const held = new Set(); const kd = (e, d) => { if (document.activeElement !== stage || !s.live || !e.code) return; e.preventDefault(); if (d) held.add(e.code); else held.delete(e.code); send({ k: 'k', c: e.code, d }); }; const dn = (e) => kd(e, 1); const upk = (e) => kd(e, 0); const free = () => { if (held.size || btns.size) send({ k: 'up' }); held.clear(); btns.clear(); }; addEventListener('keydown', dn, true); addEventListener('keyup', upk, true); addEventListener('blur', free);
  s.key = (l) => { const a = [...s.mods, ...l.split(' ')]; for (const c of a) send({ k: 'k', c, d: 1 }); for (const c of a.reverse()) send({ k: 'k', c, d: 0 }); modsOff(s); };
  typing.back = () => s.key('Backspace'); typing.enter = () => s.key('Enter'); typing.text = (x) => { const c = x.length === 1 && s.mods.size ? /[a-z]/i.test(x) ? `Key${x.toUpperCase()}` : /\d/.test(x) ? `Digit${x}` : '' : ''; if (c) { s.key(c); return; } const l = [...x]; while (l.length) send({ k: 't', s: l.splice(0, 16).join('') }); };
  s.tool = (a) => { if (a === 'fit') home(); else if (a === 'cad') send({ k: 'cad' }); }; s.up = () => { draw1(); if (!TOUCH) stage.focus({ preventScroll: true }); else if (!sessionStorage.getItem('ipucu')) { sessionStorage.setItem('ipucu', '1'); tip(t('touch')); } };
  let f0 = 0; const st = setInterval(async () => { if (!s.live || !s.link) return; let rtt = 0; let f = 0; for (const x of ((await s.link.stats()) || new Map()).values()) { if (x.type === 'candidate-pair' && x.nominated && x.currentRoundTripTime !== undefined) rtt = x.currentRoundTripTime; if (x.type === 'inbound-rtp' && x.kind === 'video') f = x.framesDecoded || 0; } info.textContent = `${Math.round(rtt * 1000)} ms · ${Math.max(0, Math.round((f - f0) / 2))} fps`; f0 = f; }, 2000);
  s.stop = () => { clearInterval(st); ro.disconnect(); video.srcObject = null; removeEventListener('mouseup', mup); removeEventListener('keydown', dn, true); removeEventListener('keyup', upk, true); removeEventListener('blur', free); };
}
function tip(x) { const e = document.createElement('p'); e.className = 'tip'; e.textContent = x; view.append(e); setTimeout(() => e.remove(), 6000); }

// ---- konsol
function shell(s) {
  const box = $('#term'); let size = Number(localStorage.getItem('mui.yazi')) || (TOUCH ? 12 : 14); const term = new window.Terminal({ fontSize: size, fontFamily: 'ui-monospace, SFMono-Regular, Menlo, "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace', cursorBlink: true, scrollback: 5000, theme: { background: '#0c0e13', foreground: '#dfe5f0', cursor: '#7aa8ff', selectionBackground: '#3a4a73' } }); const fit = new window.FitAddon.FitAddon(); term.loadAddon(fit); term.open(box);
  const put = (x) => { for (let i = 0; i < x.length; i += 8192) s.send({ k: 'in', s: x.slice(i, i + 8192) }); }; term.onData(put); term.onResize(({ cols, rows }) => s.send({ k: 'size', c: cols, r: rows })); s.fit = () => { if (box.clientWidth) try { fit.fit(); } catch { /* henüz çizilmedi */ } }; const ro = new ResizeObserver(() => s.fit()); ro.observe(box);
  if (TOUCH) { term.textarea.inputMode = 'none'; term.textarea.readOnly = true; box.addEventListener('click', () => { if (!getSelection().toString()) { view.classList.add('show-keys'); typist.focus({ preventScroll: true }); place(); } }); }
  s.connect = () => { s.fit(); term.reset(); connect(s, { c: term.cols, r: term.rows }, (ch) => { ch.onmessage = (e) => { if (e.data instanceof ArrayBuffer) term.write(new Uint8Array(e.data)); }; }); };
  // Ctrl / Alt düğmesi bir sonraki harfe uygulanır
  const withMods = (x) => { if (!s.mods.size) return x; let y = x; if (s.mods.has('ctrl') && /^[a-z@[\\\]^_ ]$/i.test(x)) y = String.fromCharCode(x.toUpperCase().charCodeAt(0) & 31); if (s.mods.has('alt')) y = `\x1b${y}`; modsOff(s); return y; };
  s.key = (k) => put(/^\^[A-H]$/.test(k) ? `\x1b${term.modes.applicationCursorKeysMode ? 'O' : '['}${{ A: 'A', B: 'B', C: 'C', D: 'D', H: 'H', F: 'F' }[k[1]]}` : withMods(k)); typing.text = (x) => put(withMods(x)); typing.back = () => put('\x7f'); typing.enter = () => put('\r');
  const all = () => { const b = term.buffer.active; const l = []; for (let i = b.viewportY; i < b.viewportY + term.rows; i++) { const x = b.getLine(i); if (x) l.push(x.translateToString(true)); } return l.join('\n').trimEnd(); };
  s.tool = async (a) => { if (a === 'copy') { try { await navigator.clipboard.writeText(term.getSelection() || all()); tip(t('copied')); } catch { /* izin yok */ } } else if (a === 'paste') { let x = ''; try { x = await navigator.clipboard.readText(); } catch { tip(t('noPaste')); typist.focus({ preventScroll: true }); return; } if (x) term.paste(x); if (!TOUCH) term.focus(); } };
  s.up = () => { s.fit(); s.send({ k: 'size', c: term.cols, r: term.rows }); if (TOUCH) view.classList.add('show-keys'); else term.focus(); place(); }; s.term = term; s.stop = () => { ro.disconnect(); term.dispose(); };
}

// ---- açılış; sayfa yeniden görününce bağlantı hemen tazelenir, kapatılınca listeden düşer
document.addEventListener('visibilitychange', () => { if (!document.hidden && link) { link.kick(); if (ses) awake(true); } }); addEventListener('online', () => link && link.kick());
addEventListener('pagehide', (e) => { if (!e.persisted && link) { if (ses && ses.link) ses.link.close(); link.stop({ forget: !me.keep }); } });
window.__mui = { get ses() { return ses; }, get me() { return me && { id: me.id, keep: !!me.keep }; } };
saved.get().then((v) => { if (v && v.key && v.id) { me = { ...v, keep: true }; start(); } else loginPage(); });
