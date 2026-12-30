// masterui.app/uzak arayüzü: giriş, bilgisayar menüsü, sekmeler, ayarlar ve oturumlar. Bölümler ayrı dosyalardadır (desk, cam, files, mon, call).
// Kaynak: masterui deposu web/ (siteye scripts/web-kopya.js ile kopyalanır).
import { api, login, saved, newId, createLink, createSession, deviceName } from './link.js'; import { t, lang } from './texts.js';
import { $, $$, esc, icon, TOUCH, newer, prefs, apply, toast, ACCENTS } from './ui.js';
import { desktop, shell, KEYS } from './desk.js'; import { camera } from './cam.js'; import { files } from './files.js'; import { monitor } from './mon.js'; import { call } from './call.js';
const app = $('#app'); const typist = $('#typist'); const PORTAL = /^https?:/.test($('meta[name=mt-portal]').content) ? $('meta[name=mt-portal]').content : 'https://mastertool.download';
const ICE = window.__muiIce || [{ urls: ['stun:stun.cloudflare.com:3478', 'stun:stun.l.google.com:19302'] }];
const HOST = window.__muiHost || null;   // Android uygulamasının içinde: kapatma düğmesi, oturum açık kalır, ekranı uygulama açık tutar (android/bridge/uzak.js)
const isWin = (d) => /^windows/i.test(d.os); const isAndroid = (d) => /^android/i.test(d.os); const APP = globalThis.__muiHost || null; const osName = (s) => { const m = /^Windows_NT 10\.0\.(\d+)/.exec(s); return m ? `Windows ${Number(m[1]) >= 22000 ? 11 : 10}` : s; };
document.documentElement.lang = lang; document.title = `${t('title')} · Master UI`; apply();

let me = null; let link = null; let data = null; let rel = { v: '', f: {} }; let state = 'wait'; const jobs = { upd: new Map(), pwr: new Map() };
let sel = ''; let tab = 'home'; const panes = new Map(); let ses = null;   // panes: 'bilgisayar:sekme' → açık bölüm; ses: görünen bölüm
const TABS = [['home', 'home'], ['desk', 'desk'], ['cam', 'cam'], ['files', 'files'], ['mon', 'mon'], ['call', 'call'], ['shell', 'shell']]; const MODS = { desk: desktop, shell, cam: camera, files, mon: monitor, call };
const KIND = { desk: 'ask', shell: 'sh', cam: 'cam', files: 'fs', mon: 'mon', call: 'call' }; const NEW = '0.2.7';   // dosyalar, sistem ve görüşme bu sürümle geldi

// ---- giriş
function loginPage(note = '') {
  document.body.className = 'at-login'; const f5 = [['desk', 'desk'], ['cam', 'cam'], ['files', 'files'], ['mon', 'mon'], ['call', 'call']];
  app.innerHTML = `<main class="login"><section class="hero" aria-hidden="true"><svg class="net" viewBox="0 0 520 400"><g class="wires"><path d="M260 200 96 86"/><path d="M260 200 430 96"/><path d="M260 200 120 318"/><path d="M260 200 420 310"/></g>
      <g class="node n1"><rect x="56" y="58" width="80" height="54" rx="9"/><path d="M82 126h28"/></g><g class="node n2"><rect x="392" y="68" width="76" height="52" rx="9"/><path d="M416 134h28"/></g><g class="node n3"><rect x="84" y="292" width="72" height="50" rx="9"/><path d="M106 356h28"/></g><g class="node n4"><rect x="384" y="284" width="72" height="50" rx="9"/><path d="M406 348h28"/></g>
      <g class="core"><circle cx="260" cy="200" r="46"/><circle cx="260" cy="200" r="30"/><path d="M247 200l9 9 17-19"/></g></svg>
      <h2>${esc(t('heroTitle'))}</h2><ul>${f5.map(([k, i]) => `<li>${icon(i)}<span><b>${esc(t(`tab.${k}`))}</b>${esc(t(`hero.${k}`))}</span></li>`).join('')}</ul></section>
    <section class="card">${HOST ? `<button type="button" class="tool host-x" data-a="close" aria-label="${esc(t('close'))}">${icon('x')}</button>` : ''}<img src="/uzak/icon.svg" alt="" width="56" height="56"><h1>${esc(t('title'))}</h1><p class="dim">${esc(t('lead'))}</p>
    <form><label>${esc(t('email'))}<input name="email" type="email" autocomplete="username" inputmode="email" autocapitalize="none" required></label><label>${esc(t('pass'))}<input name="password" type="password" autocomplete="current-password" required></label>
    <label class="check"><input name="keep" type="checkbox"${HOST ? ' checked' : ''}><span>${esc(t('keep'))}</span></label><p class="err" role="alert">${esc(note)}</p><button class="btn primary big">${esc(t('login'))}</button></form>
    <p class="fine">${icon('lock')}<span>${esc(t('acct'))} ${esc(t('safe'))}</span></p><nav><a href="${esc(PORTAL)}/sifremi-unuttum">${esc(t('forgot'))}</a><a href="${esc(PORTAL)}/kayit">${esc(t('signup'))}</a></nav></section></main>`;
  const f = $('form'); const err = $('.err'); const b = $('button', f); f.addEventListener('submit', async (e) => {
    e.preventDefault(); if (b.disabled) return; b.disabled = true; b.textContent = t('wait'); err.textContent = '';
    try { const r = await login(f.email.value.trim(), f.password.value); me = { id: newId(), key: r.key, email: r.email }; if (f.keep.checked) { me.keep = true; await saved.put({ id: me.id, key: me.key, email: me.email }); } start(); } catch (x) { b.disabled = false; b.textContent = t('login'); const k = `e.${x.code}`; err.textContent = t(k) === k ? t('e.other') : t(k); }
  });
}
// Aynı tarayıcıda ikinci sekme ayrı bir kimlikle bağlanır: iki sekme aynı kimliği kullansa iletiler karışırdı
const own = () => new Promise((ok) => { if (!navigator.locks) { ok(true); return; } navigator.locks.request('mui-uzak', { ifAvailable: true }, (l) => { ok(!!l); return l ? new Promise(() => {}) : undefined; }).catch(() => ok(true)); });
async function start() {
  if (me.keep && !(await own())) me = { ...me, id: newId(), keep: false, extra: true }; state = 'wait'; data = null; build(); draw();
  link = createLink({ id: me.id, key: me.key, name: deviceName(), card: APP && APP.card ? APP.card : null, onList: (v) => { data = v; settle(); draw(); }, onMessage: message, onState: (s) => { if (s === 'out') { quit(t('expired')); return; } if (s !== state) { state = s; draw(); } } }); link.kick(); versions(); if (APP && APP.take) APP.changed = () => { if (link) link.changed(); };
}
// Sistemlerin sürümü ayrı ilerler: version Windows'un, files öbür sistemlerin en yeni paketleri. Sistemi bilinmeyen bir cihaza "yeni sürüm var" denmez
const versions = () => api('/releases/latest', { method: 'GET' }).then((r) => { const f = {}; for (const x of (r && Array.isArray(r.files) ? r.files : [])) if (x && x.kind && x.version) f[x.kind] = String(x.version); rel = { v: (r && r.version) || '', f }; draw(); }).catch(() => {});
const latestOf = (d) => { const o = String((d && d.os) || ''); if (isWin(d || {})) return rel.v; const k = /android/i.test(o) ? 'android' : /mac|darwin/i.test(o) ? 'mac-arm64' : o ? 'ubuntu' : ''; return (k && rel.f[k]) || ''; };
async function quit(note = '') { const l = link; link = null; for (const p of [...panes.values()]) drop(p); ses = null; jobs.upd.clear(); jobs.pwr.clear(); data = null; me = null; sel = ''; tab = 'home'; loginPage(note); await saved.clear(); if (l) await l.stop({ forget: true }); if (!note) await api('/auth/logout', { body: {} }).catch(() => {}); }

// ---- iskelet: solda bilgisayarlar, ortada bölüm, yanda sekmeler
function build() {
  document.body.className = ''; app.innerHTML = `<div class="shell"><aside class="rail"><a class="brand" href="/" title="Master UI"><img src="/uzak/icon.svg" alt="Master UI" width="34" height="34"></a><nav class="pcs" aria-label="${esc(t('title'))}"></nav>
    <div class="rail-end">${HOST ? `<button class="rbtn" data-a="close" title="${esc(t('close'))}" aria-label="${esc(t('close'))}">${icon('x')}</button>` : ''}<button class="rbtn" data-a="settings" title="${esc(t('settings'))}" aria-label="${esc(t('settings'))}">${icon('gear')}</button><button class="rbtn" data-a="logout" title="${esc(t('logout'))} · ${esc(me.email)}" aria-label="${esc(t('logout'))}">${icon('exit')}</button></div></aside>
    <section class="main"><header class="head"></header><p class="bar" role="status" hidden></p><div class="body"><div class="panes"><section class="pane p-home" data-tab="home"></section></div><nav class="tabs" aria-label="${esc(t('sections'))}"></nav></div></section></div>`;
  layout();
}
const layout = () => { const s = $('.shell'); if (!s) return; const p = prefs.get(); s.dataset.tabs = p.tabs; s.classList.toggle('no-labels', !p.labels); }; prefs.on(() => { layout(); shown = {}; draw(); });
const cur = () => (data && data.list.find((x) => x.id === sel)) || null;
// Sekmenin açılamama nedeni; açılabiliyorsa boş
function gate(d, k) {
  if (k === 'home') return ''; if (!d.online) return t('w.away');
  if (k === 'desk') return !isWin(d) && !isAndroid(d) ? t('winOnly') : d.open ? '' : t(isAndroid(d) ? 'noRemoteTab' : 'noRemote'); if (k === 'shell') return d.sh ? '' : newer('0.2.5', d.ver) ? t('needShell') : t('noRemote');
  if (k === 'cam') return d.cam ? '' : t('camOff'); if (newer(NEW, d.ver)) return t('needNew', { v: NEW }); if (k === 'call') return ''; return d.sh ? '' : t('noRemote');
}
const ago = (ms) => { const m = Math.max(1, Math.round((Date.now() - ms) / 60000)); return m < 60 ? t('min', { n: m }) : m < 1440 ? t('hour', { n: Math.round(m / 60) }) : t('day', { n: Math.round(m / 1440) }); };
const initials = (n) => { const w = String(n).trim().split(/[\s._-]+/).filter(Boolean); return ((w[0] || '?')[0] + (w[1] ? w[1][0] : (w[0] || '')[1] || '')).toUpperCase(); };
const LIVE = { upd: ['ask', 'work', 'perm', 'setup'], pwr: ['ask', 'count', 'go', 'boot'] };
function jobRow(d) {
  const u = jobs.upd.get(d.id); const p = jobs.pwr.get(d.id); const out = [];
  if (u) out.push(`<div class="job" data-job="upd">${LIVE.upd.includes(u.st) ? '<i class="spin"></i>' : ''}<span>${esc(t(`u.${u.st}`, { p: u.pct ? `%${u.pct}` : '' }))}</span>${LIVE.upd.includes(u.st) ? '' : `<button class="btn small" data-a="clear" data-v="upd">${esc(t('ok'))}</button>`}</div>`);
  if (p) out.push(`<div class="job" data-job="pwr" data-st="${p.st}">${LIVE.pwr.includes(p.st) ? '<i class="spin"></i>' : ''}<span>${esc(t(`p.${p.st}`, { n: Math.max(0, Math.ceil((p.to - Date.now()) / 1000)) }))}</span>${p.st === 'held' && d.online ? `<button class="btn small bad" data-a="force">${esc(t('force'))}</button>` : ''}${p.st === 'go' ? '' : `<button class="btn small" data-a="clear" data-v="pwr">${esc(t(['ask', 'count'].includes(p.st) ? 'cancel' : 'ok'))}</button>`}</div>`); return out.join('');
}
function home(d) {
  const latest = latestOf(d); const old = latest && d.ver && newer(latest, d.ver); const can = old && d.online && isWin(d) && d.open; const busy = (k) => { const j = jobs[k].get(d.id); return j && LIVE[k].includes(j.st); };
  const tile = ([k, i]) => { const why = gate(d, k); const on = panes.get(`${d.id}:${k}`); return `<button class="tile${why ? ' no' : ''}${on && on.live ? ' live' : ''}" data-go="${k}"><span class="tico">${icon(i)}</span><b>${esc(t(`tab.${k}`))}</b><small>${esc(why ? why : t(`tile.${k}`))}</small></button>`; };
  return `<div class="home"><div class="hero-pc${d.online ? ' on' : ''}"><span class="ava big">${esc(initials(d.name))}<i class="dot${d.online ? ' on' : ''}"></i></span><div><h2>${esc(d.name)}</h2><p class="dim">${esc(d.online ? t('on') : t('off', { v: ago(d.seen) }))}${d.os ? ` · ${esc(osName(d.os))}` : ''}</p>
      ${d.ver ? `<p class="ver"><span>Master UI ${esc(d.ver)}${latest && !old ? ` · ${esc(t('latest'))}` : ''}</span>${can && !busy('upd') ? `<button class="btn small accent" data-a="update">${icon('up')}${esc(t('update', { v: latest }))}</button>` : old && d.online && !isWin(d) ? `<small>${esc(t('manual', { v: latest }))}</small>` : ''}</p>` : ''}</div>
      ${d.online ? `<div class="pw"><button class="btn small" data-a="restart" ${d.pw && !busy('pwr') ? '' : 'disabled'}>${icon('restart')}${esc(t('restart'))}</button><button class="btn small bad" data-a="shutdown" ${d.pw && !busy('pwr') ? '' : 'disabled'}>${icon('power')}${esc(t('shutdown'))}</button></div>` : ''}</div>
    ${jobRow(d)}<div class="tiles">${TABS.slice(1).map(tile).join('')}</div></div>`;
}
let shown = {}; const put = (k, e, html) => { if (!e || shown[k] === html) return false; shown[k] = html; e.innerHTML = html; return true; };
function draw() {
  if (!me || !$('.shell')) return; const l = data && data.list; if (l && !l.some((x) => x.id === sel)) sel = (l.find((x) => x.online) || l[0] || {}).id || ''; const d = cur();
  put('pcs', $('.pcs'), !l ? '' : l.map((x) => `<button class="pc${x.online ? ' on' : ' off'}${x.id === sel ? ' sel' : ''}" data-id="${esc(x.id)}" title="${esc(x.name)} · ${esc(x.online ? t('on') : t('off', { v: ago(x.seen) }))}" aria-current="${x.id === sel}"><span class="ava">${esc(initials(x.name))}<i class="dot${x.online ? ' on' : ''}"></i></span><small>${esc(x.name)}</small></button>`).join(''));
  const bar = $('.bar'); bar.hidden = state !== 'offline'; bar.textContent = t('offline'); const hm = $('.p-home');
  if (!d) { put('head', $('.head'), `<div class="who"><h1>${esc(t('title'))}</h1></div>`); put('tabs', $('.tabs'), ''); const empty = (a, b) => `<div class="empty"><h2>${esc(t(a))}</h2><p class="dim">${esc(t(b))}</p>${a === 'none' ? `<a class="btn" href="/">${esc(t('get'))}</a>` : ''}</div>`; put('home', hm, !l ? `<p class="load"><i class="spin"></i>${esc(t('loading'))}</p>` : data.hidden ? empty('hidden', 'hiddenText') : empty('none', 'noneText')); show(); return; }
  put('head', $('.head'), `<div class="who"><h1>${esc(d.name)}</h1><p class="dim"><i class="dot${d.online ? ' on' : ''}"></i>${esc(d.online ? t('on') : t('off', { v: ago(d.seen) }))}${d.os ? ` · ${esc(osName(d.os))}` : ''}${d.ver ? ` · Master UI ${esc(d.ver)}` : ''}</p></div>`);
  put('tabs', $('.tabs'), TABS.map(([k, i]) => { const p = panes.get(`${d.id}:${k}`); return `<button class="tab${k === tab ? ' sel' : ''}${gate(d, k) ? ' no' : ''}${p && p.live ? ' live' : ''}" data-tab="${k}" title="${esc(t(`tab.${k}`))}" aria-current="${k === tab}">${icon(i)}<span>${esc(k === 'desk' ? t('tab.deskShort') : t(`tab.${k}`))}</span><i class="lamp"></i></button>`; }).join(''));
  const f = document.activeElement && hm.contains(document.activeElement) ? document.activeElement.dataset.a : ''; if (put('home', hm, home(d)) && f) { const e = $(`[data-a="${f}"]`, hm); if (e) e.focus({ preventScroll: true }); } show();
}
setInterval(() => { if (me) draw(); }, 1000); setInterval(() => { if (me && link) versions(); }, 1800000);

// ---- bölümler: her bilgisayarın her sekmesi kendi oturumunu tutar; masaüstü ve kamera sekmeden çıkınca kapanır
function drop(p) { panes.delete(p.pid); if (p.link) p.link.close(); if (p.stop) try { p.stop(); } catch (e) { console.warn(e.message); } p.root.remove(); if (ses === p) { ses = null; unmax(true); } }
function pane(d, k) {
  const key = `${d.id}:${k}`; let s = panes.get(key); if (s) return s; const root = document.createElement('section'); root.className = `pane p-${k}`; root.dataset.tab = k; root.hidden = true;
  root.innerHTML = `<header class="pbar"><button class="tool only-max" data-t="back" aria-label="${esc(t('back'))}">${icon('back')}</button><b>${esc(t(`tab.${k}`))}</b><small class="pinfo"></small><span class="ptools"></span>${['desk', 'shell'].includes(k) ? `<button class="tool" data-t="keys" aria-label="${esc(t('keys'))}">${icon('keys')}</button>` : ''}<button class="tool not-max" data-t="max" aria-label="${esc(t('full'))}" title="${esc(t('full'))}">${icon('full')}</button></header>
    <div class="pbody"></div>${KEYS[k] ? `<div class="keys">${KEYS[k].map(([n, c]) => `<button data-k="${esc(c)}">${esc(n)}</button>`).join('')}</div>` : ''}<div class="msg" hidden><i class="spin"></i><p></p><small></small><div class="row"><button class="btn primary" data-t="again" hidden>${esc(t('again'))}</button></div></div>`;
  $('.panes').append(root); s = { pid: key, d, kind: k, root, body: $('.pbody', root), tools: $('.ptools', root), info: $('.pinfo', root), live: false, ch: null, link: null, mods: new Set(), wants: true };
  s.say = (x, hint = '', again = false, quiet = false) => { const m = $(':scope > .msg', root); m.hidden = !x; $('p', m).textContent = x || ''; $('small', m).textContent = hint; $('[data-t=again]', m).hidden = !again; $('.spin', m).hidden = again || quiet; }; s.idle = () => s.say('');
  s.send = (o) => { if (s.live && s.ch && s.ch.readyState === 'open') s.ch.send(JSON.stringify(o)); };
  s.open = (extra, onChannel, onTrack, local) => {
    s.live = false; if (s.link) s.link.close(); s.say(t(k === 'call' ? 's.ring' : 's.ask', { name: s.d.name }));
    s.link = createSession({ link, to: s.d.id, kind: KIND[k], extra, ice: ICE, local, onTrack, onChannel: (ch) => { s.ch = ch; onChannel(ch); },
      onStage(st) { if (!panes.has(key)) return; if (st === 'on') { s.live = true; root.classList.add('live'); s.idle(); if (s.up) s.up(); shown = {}; draw(); } else s.say(t(k === 'call' && st === 'wait' ? 's.ringing' : `s.${st}`, { name: s.d.name }), st === 'wait' && k !== 'call' ? t('s.waitHint') : ''); },
      onEnd(why) { if (!panes.has(key)) return; s.live = false; s.link = null; s.ch = null; s.wants = why === 'closed'; root.classList.remove('live'); if (ses === s) typist.blur(); if (s.down) s.down(why); const w = k === 'call' && t(`wc.${why}`) !== `wc.${why}` ? `wc.${why}` : `w.${why}`; if (why !== 'closed') s.say(t(w) === w ? t('w.peer') : t(w), '', true); shown = {}; draw(); } });
  };
  s.env = { typing, typist, place, modsOff, tip: (x) => tip(s, x), isMax: () => root.classList.contains('max'), toast }; MODS[k](s); panes.set(key, s); return s;
}
// Görünen bölümü seçili bilgisayara ve sekmeye uydurur
function show() {
  const d = cur(); const hm = $('.p-home'); const k = d ? tab : 'home'; const want = d && k !== 'home' ? `${d.id}:${k}` : ''; const now = ses ? ses.pid : '';
  if (ses && now !== want) { const o = ses; ses = null; o.root.hidden = true; typist.blur(); if (o.leave && o.leave()) { if (o.link) o.link.close(); o.live = false; o.root.classList.remove('live'); } }
  hm.hidden = !!want; if (!want) return; const why = gate(d, k); let s = panes.get(want);
  if (!s && why) { hm.hidden = false; if (put('home', hm, `<div class="empty"><span class="tico">${icon(TABS.find((x) => x[0] === k)[1])}</span><h2>${esc(t(`tab.${k}`))}</h2><p class="dim">${esc(why)}</p></div>`)) shown.home = ''; return; }
  if (!s) s = pane(d, k); s.d = d; if (ses !== s) { ses = s; s.root.hidden = false; if (s.enter) s.enter(); if (!s.live && !s.link && s.wants && !why) s.connect(); if (s.fit) s.fit(); if (TOUCH && ['desk', 'shell'].includes(k)) max(s); }
}
function go(id, k) { if (id) sel = id; tab = k; shown.tabs = shown.pcs = ''; draw(); }

// ---- tam ekran: telefonda masaüstü ve konsol ekranın tamamını kaplar, klavye açılınca sığar
let wake = null; const awake = async (on) => { if (HOST) { HOST.awake(on); return; } try { if (on) wake = await navigator.wakeLock.request('screen'); else if (wake) { await wake.release(); wake = null; } } catch { /* desteklenmiyor */ } };
function place() { const v = window.visualViewport; const s = ses; if (!s) return; if (v && s.root.classList.contains('max')) { s.root.style.height = `${v.height}px`; s.root.style.transform = `translateY(${v.offsetTop}px)`; } else { s.root.style.height = ''; s.root.style.transform = ''; } if (s.fit) s.fit(); }
if (window.visualViewport) { visualViewport.addEventListener('resize', place); visualViewport.addEventListener('scroll', place); } addEventListener('resize', place);
function max(s) { if (s.root.classList.contains('max')) return; history.pushState({ v: 1 }, ''); s.root.classList.add('max'); document.body.classList.add('viewing'); place(); awake(true); }
function unmax(back) { const e = $('.pane.max'); if (e) { e.classList.remove('max', 'show-keys'); e.style.height = ''; e.style.transform = ''; } document.body.classList.remove('viewing'); awake(false); typist.blur(); if (!back && history.state && history.state.v) history.back(); if (ses && ses.fit) setTimeout(() => ses && ses.fit(), 0); }
addEventListener('popstate', () => { if ($('.pane.max')) { unmax(true); if (TOUCH && ses && ['desk', 'shell'].includes(ses.kind)) go('', 'home'); } });
const modsOff = (s) => { s.mods.clear(); $$('.keys .on', s.root).forEach((x) => x.classList.remove('on')); };
function tip(s, x) { const e = document.createElement('p'); e.className = 'tip'; e.textContent = x; s.root.append(e); setTimeout(() => e.remove(), 6000); }

// ---- yazı girişi: telefon klavyesi harfleri tek tek değil kelimeyi değiştirerek yazar; eski ve yeni metin karşılaştırılıp fark gönderilir
const PAD = '\u200b\u200b\u200b\u200b'; const typing = { text: () => {}, back: () => {}, enter: () => {} }; let was = PAD; const reset = () => { typist.value = was = PAD; typist.setSelectionRange(PAD.length, PAD.length); };
typist.addEventListener('focus', reset); typist.addEventListener('input', (e) => {
  const v = typist.value; const [a, b] = [[...was], [...v]]; let i = 0; while (i < a.length && i < b.length && a[i] === b[i]) i++; const add = b.slice(i).join('').replace(/\u200b/g, ''); for (let n = a.length - i; n > 0; n--) typing.back(); was = v;
  add.split('\n').forEach((x, n) => { if (n) typing.enter(); if (x) typing.text(x); }); if (!e.isComposing && (v.length > 60 || !v.startsWith('\u200b\u200b') || add.includes('\n'))) reset();
});
typist.addEventListener('compositionend', () => setTimeout(() => { if (typist.value.length > 60 || !typist.value.startsWith('\u200b\u200b')) reset(); }, 0));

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
  for (const [id, o] of [...jobs.upd]) { const d = data.list.find((x) => x.id === id); if (d && d.online && latestOf(d) && !newer(latestOf(d), d.ver) && LIVE.upd.includes(o.st)) setJob('upd', id, o, 'done'); }
  for (const p of [...panes.values()]) if (!data.list.some((x) => x.id === p.d.id)) drop(p);
}
function message(from, m) {
  if (APP && APP.take && link && APP.take(from, m, { send: (to, x) => link.send(to, x), name: (id) => ((data && data.list.find((d) => d.id === id)) || {}).name || '' })) return;
  for (const p of panes.values()) if (p.link && p.link.take(from, m)) return;
  if (m.k === 'pwrs') { const o = jobs.pwr.get(from); if (o && o.sid === m.sid) setJob('pwr', from, o, ['count', 'go', 'off', 'denied', 'busy', 'rec', 'fail'].includes(m.st) ? m.st : 'fail'); } else if (m.k === 'upds') { const o = jobs.upd.get(from); if (o && o.sid === m.sid) setJob('upd', from, o, ['work', 'perm', 'setup', 'off', 'rec', 'none', 'login', 'denied', 'portable', 'fail'].includes(m.st) ? m.st : 'fail', { pct: Number.isInteger(m.pct) && m.pct >= 0 && m.pct <= 100 ? m.pct : 0 }); }
}
function sure(title, text, yes, bad) {
  const q = $('#ask'); q.className = ''; q.innerHTML = `<h2>${esc(title)}</h2><p>${esc(text)}</p><div class="row"><button class="btn" value="no">${esc(t('cancel'))}</button><button class="btn ${bad ? 'bad' : 'primary'}" value="yes">${esc(yes)}</button></div>`;
  return new Promise((ok) => { q.onclose = () => ok(q.returnValue === 'yes'); q.onclick = (e) => { if (e.target === q) q.close('no'); else if (e.target.value) q.close(e.target.value); }; q.returnValue = ''; q.showModal(); $('button', q).focus(); });
}

// ---- ayarlar
let setAt = 'look';
function settings() {
  const q = $('#ask'); q.className = 'set'; const names = [['look', 'eye', t('set.look')], ['files', 'files', t('tab.files')], ['lang', 'globe', t('set.lang')], ['acct', 'lock', t('set.acct')]];
  const paint = () => {
    const p = prefs.get(); const seg = (k, list) => `<div class="seg" role="radiogroup">${list.map(([v, n]) => `<button role="radio" aria-checked="${p[k] === v}" data-set="${k}" data-v="${v}">${esc(n)}</button>`).join('')}</div>`; const sw = (k, n, hint) => `<label class="sw"><span><b>${esc(n)}</b>${hint ? `<small>${esc(hint)}</small>` : ''}</span><input type="checkbox" data-set="${k}" ${p[k] ? 'checked' : ''}><i></i></label>`;
    const sec = { look: () => `<h3>${esc(t('set.theme'))}</h3>${seg('theme', [['dark', t('set.dark')], ['light', t('set.light')], ['auto', t('set.auto')]])}<h3>${esc(t('set.accent'))}</h3><div class="swatches">${Object.entries(ACCENTS).map(([k, c]) => `<button data-set="accent" data-v="${k}" aria-pressed="${p.accent === k}" aria-label="${esc(t(`set.c.${k}`))}" title="${esc(t(`set.c.${k}`))}" style="--c:${c}"></button>`).join('')}</div><h3>${esc(t('set.tabs'))}</h3>${seg('tabs', [['right', t('set.right')], ['left', t('set.left')]])}${sw('labels', t('set.labels'), t('set.labelsHint'))}`,
      files: () => `${sw('hidden', t('set.hidden'), t('set.hiddenHint'))}<p class="note">${esc(t('set.filesNote'))}</p>`,
      lang: () => `<h3>${esc(t('set.lang'))}</h3>${seg('lang', [['auto', t('set.auto')], ['tr', 'Türkçe'], ['en', 'English']])}<p class="note">${esc(t('set.langNote'))}</p>`,
      acct: () => `<div class="acct"><span class="ava big">${esc(initials(me.email))}</span><div><b>${esc(me.email)}</b><small>${esc(me.keep ? t('set.kept') : t('set.notKept'))}</small></div></div><div class="row left"><a class="btn small" href="${esc(PORTAL)}/hesap" target="_blank" rel="noopener">${esc(t('set.account'))}</a><button class="btn small bad" data-a="logout">${icon('exit')}${esc(t('logout'))}</button></div><p class="note">${esc(t('safe'))}</p>` };
    q.innerHTML = `<header><h2>${esc(t('settings'))}</h2><button class="tool" data-x="1" aria-label="${esc(t('close'))}">${icon('x')}</button></header><div class="set-body"><nav>${names.map(([k, i, n]) => `<button data-sec="${k}" aria-current="${k === setAt}">${icon(i)}<span>${esc(n)}</span></button>`).join('')}</nav><div class="set-sec" data-at="${setAt}">${sec[setAt]()}</div></div>`;
  };
  q.onclose = null; q.onclick = (e) => {
    if (e.target === q || e.target.closest('[data-x]')) { q.close(); return; } const n = e.target.closest('[data-sec]'); if (n) { setAt = n.dataset.sec; paint(); $(`[data-sec=${setAt}]`, q).focus(); return; }
    const b = e.target.closest('button[data-set]'); if (b) { const k = b.dataset.set; if (k === 'lang' && prefs.get().lang !== b.dataset.v) { prefs.set({ lang: b.dataset.v }); location.reload(); return; } prefs.set({ [k]: b.dataset.v }); paint(); const again = $(`button[data-set=${k}][data-v=${b.dataset.v}]`, q); if (again) again.focus(); return; }
    if (e.target.closest('[data-a=logout]')) { q.close(); quit(); }
  };
  q.onchange = (e) => { const b = e.target.closest('input[data-set]'); if (b) prefs.set({ [b.dataset.set]: b.checked }); }; paint(); if (!q.open) q.showModal();
}

// ---- tıklamalar
app.addEventListener('click', async (e) => {
  if (HOST && e.target.closest('[data-a=close]')) { HOST.close(); return; } if (!me) return; const pc = e.target.closest('.pc[data-id]'); if (pc) { go(pc.dataset.id, tab); return; } const tb = e.target.closest('.tab[data-tab]'); if (tb) { go('', tb.dataset.tab); return; } const g = e.target.closest('[data-go]'); if (g) { go('', g.dataset.go); return; }
  const pe = e.target.closest('.pane:not(.p-home)'); const s = pe && [...panes.values()].find((x) => x.root === pe);
  if (s) {
    const k = e.target.closest('[data-k]'); if (k) { if (k.dataset.k[0] === '*' && k.dataset.k.length > 1) { const m = k.dataset.k.slice(1); if (!s.mods.delete(m)) s.mods.add(m); k.classList.toggle('on', s.mods.has(m)); } else if (s.key) s.key(k.dataset.k); return; }
    const a = (e.target.closest('[data-t]') || {}).dataset; if (!a) return;
    if (a.t === 'back') { unmax(); if (TOUCH && ['desk', 'shell'].includes(s.kind)) go('', 'home'); } else if (a.t === 'max') max(s); else if (a.t === 'again') { s.wants = true; s.connect(); } else if (a.t === 'keys') { s.root.classList.toggle('show-keys'); if (document.activeElement === typist) typist.blur(); else if (TOUCH) typist.focus({ preventScroll: true }); place(); } else if (s.tool) s.tool(a.t, e.target.closest('[data-t]'));
    return;
  }
  const b = e.target.closest('[data-a]'); if (!b || b.disabled) return; const a = b.dataset.a; if (a === 'logout') { quit(); return; } if (a === 'settings') { settings(); return; } const d = cur(); if (!d) return; const id = d.id;
  if (a === 'update') update(d); else if (a === 'clear') clear(b.dataset.v, id); else if (a === 'force') power(d, (jobs.pwr.get(id) || {}).act || 'shutdown', true);
  else if (['restart', 'shutdown'].includes(a) && await sure(t(a === 'restart' ? 'sureR' : 'sureS', { name: d.name }), t(a === 'restart' ? 'sureText' : 'sureSText'), t(a), a === 'shutdown') && link) power(d, a);
});
// Tuş şeridi klavyeyi kapatmasın: düğmeler odak almaz
app.addEventListener('pointerdown', (e) => { if (e.target.closest('.keys')) e.preventDefault(); }); app.addEventListener('mousedown', (e) => { if (e.target.closest('.keys')) e.preventDefault(); });

// ---- açılış; sayfa yeniden görününce bağlantı hemen tazelenir, kapatılınca listeden düşer
document.addEventListener('visibilitychange', () => { if (!document.hidden && link) { link.kick(); if ($('.pane.max')) awake(true); } }); addEventListener('online', () => link && link.kick());
addEventListener('pagehide', (e) => { if (!e.persisted && link) { for (const p of panes.values()) if (p.link) p.link.close(); link.stop({ forget: !me.keep }); } });
addEventListener('beforeunload', (e) => { if ([...panes.values()].some((p) => p.busy && p.busy())) { e.preventDefault(); e.returnValue = ''; } });
window.__mui = { get view() { return { out: !me, state, list: data ? data.list : null }; }, get live() { return [...panes.values()].some((p) => !!p.link); },
  // Uygulama sayfayı kapatırken: süren dosya indirmesi dışında bütün bölümler kapanır
  rest() { for (const p of [...panes.values()]) if (!(p.kind === 'files' && p.busy && p.busy())) drop(p); tab = 'home'; shown = {}; draw(); }, get ses() { return ses; }, get me() { return me && { id: me.id, keep: !!me.keep }; }, pane: (k) => { const d = cur(); return d && panes.get(`${d.id}:${k}`); }, go };
saved.get().then((v) => { if (v && v.key && v.id) { me = { ...v, keep: true }; start(); } else loginPage(); });
