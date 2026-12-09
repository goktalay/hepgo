// Canlı izleme linki — dış izleyici sayfası. Uygulamanın hiçbir modülünü yüklemez; yalnız /api/pub/izle + /ws/pub/izle (şifre sonrası).
// Görüntü protokolü: ikili çerçeve = [tür:1][yük] — 1 init (ftyp+moov) · 2 anahtar parça · 3 ara parça (docs/dron-kopru-protokolu.md).
/* global L */
const TOKEN = decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || '');
const API = `/api/pub/izle/${encodeURIComponent(TOKEN)}`;
const WS = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/pub/izle/${encodeURIComponent(TOKEN)}`;
const $ = id => document.getElementById(id);

// ---------------- dil ----------------
const TEXT = {
  tr: { gate_title: 'Canlı uçuş izleme', gate_sub: 'İzlemek için size verilen şifreyi girin.', password: 'Şifre', watch: 'İzle', live: 'CANLI',
    follow: 'Takip', alt: 'İrtifa', speed: 'Hız', vs: 'Dikey hız', hdg: 'Yön', dist: 'Mesafe', time: 'Uçuş süresi', batt: 'Batarya', state: 'Durum',
    ended_title: 'Yayın sona erdi', ended_sub: 'Bu izleme bağlantısı artık etkin değil.', bad: 'Bağlantı geçersiz ya da şifre hatalı.',
    many: 'Çok fazla deneme yapıldı; birkaç dakika sonra yeniden deneyin.', net: 'Sunucuya ulaşılamadı; yeniden deneyin.',
    flying: 'Uçuşta', ground: 'Yerde', nolink: 'Bağlantı bekleniyor', waiting: 'Görüntü bekleniyor…', connecting: 'Görüntüye bağlanılıyor…',
    novideo: 'Görüntü şu anda yok', unsupported: 'Tarayıcınız bu görüntüyü oynatamıyor', busy: 'İzleyici sayısı sınırda; biraz sonra yeniden denenecek',
    limited: 'Bu uçuşta canlı görüntü kısıtlı', notlive: 'Uçuş henüz başlamadı ya da yayın duraklatıldı.' },
  en: { gate_title: 'Live flight view', gate_sub: 'Enter the password you were given to watch.', password: 'Password', watch: 'Watch', live: 'LIVE',
    follow: 'Follow', alt: 'Altitude', speed: 'Speed', vs: 'Vertical speed', hdg: 'Heading', dist: 'Distance', time: 'Flight time', batt: 'Battery', state: 'Status',
    ended_title: 'The broadcast has ended', ended_sub: 'This viewing link is no longer active.', bad: 'The link is invalid or the password is wrong.',
    many: 'Too many attempts; try again in a few minutes.', net: 'Could not reach the server; try again.',
    flying: 'In flight', ground: 'On the ground', nolink: 'Waiting for link', waiting: 'Waiting for video…', connecting: 'Connecting to video…',
    novideo: 'No video right now', unsupported: 'Your browser cannot play this video', busy: 'Viewer limit reached; retrying shortly',
    limited: 'Live video is limited on this flight', notlive: 'The flight has not started yet or the broadcast is paused.' },
};
let lang = (() => { try { return localStorage.getItem('izle.lang'); } catch { return null; } })() || ((navigator.language || 'tr').toLowerCase().startsWith('tr') ? 'tr' : 'en');
const T = k => (TEXT[lang] || TEXT.tr)[k] || k;
function applyLang() {
  document.documentElement.lang = lang;
  document.querySelectorAll('[data-i]').forEach(e => { e.textContent = T(e.dataset.i); });
  $('lang').textContent = lang === 'tr' ? 'EN' : 'TR';
  render();
}
$('lang').addEventListener('click', () => { lang = lang === 'tr' ? 'en' : 'tr'; try { localStorage.setItem('izle.lang', lang); } catch { /* */ } applyLang(); camMsg(); });

// ---------------- durum ----------------
const S = { info: null, tel: {}, sel: null, cam: null, follow: true, ended: false, wsOk: false };
const show = id => { for (const k of ['gate', 'view', 'ended']) $(k).hidden = k !== id; };

async function getJson(url, opts) {
  const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store', ...opts });
  let body = null;
  try { body = await r.json(); } catch { /* */ }
  return { status: r.status, body };
}

async function boot() {
  applyLang();
  let res;
  try { res = await getJson(API); } catch { res = { status: 0, body: null }; }
  if (res.body && res.body.auth) return start(res.body);
  show('gate');
  $('pw').focus();
}

$('gate-form').addEventListener('submit', async ev => {
  ev.preventDefault();
  const btn = $('gate-btn'), err = $('gate-err');
  btn.disabled = true; err.hidden = true;
  try {
    const res = await getJson(`${API}/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password: $('pw').value }) });
    if (res.status === 200 && res.body && res.body.auth) { $('pw').value = ''; return start(res.body); }
    err.textContent = T(res.status === 429 ? 'many' : res.status === 403 || res.status === 422 ? 'bad' : 'net');
  } catch { err.textContent = T('net'); }
  err.hidden = false; btn.disabled = false; $('pw').select();
});

// ---------------- izleme ----------------
let map = null, tiles = null;
const marks = {};   // key → {marker, trail, pts}
const fmt = (v, d = 0) => (v == null || !Number.isFinite(Number(v)) ? null : Number(v).toFixed(d));
const dur = s => { s = Math.max(0, Math.floor(Number(s) || 0)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return `${h ? `${h}:` : ''}${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; };
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const droneName = d => d.name || '—';
const UAV_SVG = '<svg class="uav" viewBox="0 0 34 34" aria-hidden="true"><path d="M17 2l4.2 11.5L32 17v3l-10.8-1.6L19.6 27l3.4 2.6V32l-6-1.6-6 1.6v-2.4l3.4-2.6-1.6-8.6L2 20v-3l10.8-3.5z" fill="#3b82f6" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/></svg>';

function start(info) {
  S.info = info;
  S.sel = info.drones.length ? info.drones[0].key : null;
  S.cam = info.cameras.length ? info.cameras[0].id : null;
  show('view');
  $('title').textContent = info.title || '';
  document.title = `${info.title || T('gate_title')} · ${info.company || ''}`;
  buildChips();
  $('stage').classList.toggle('has-cam', !!S.cam);
  $('cam-wrap').hidden = !S.cam;
  initMap();
  connectTel();
  if (S.cam) player.open(S.cam);
  render();
}

function buildChips() {
  const dn = $('drones'); dn.textContent = '';
  dn.hidden = S.info.drones.length < 2;
  for (const d of S.info.drones) {
    const b = document.createElement('button'); b.type = 'button'; b.dataset.key = d.key;
    b.append(document.createElement('i'), document.createTextNode(droneName(d)));
    b.addEventListener('click', () => { S.sel = d.key; S.follow = true; render(); focusSel(true); });
    dn.append(b);
  }
  const cn = $('cams'); cn.textContent = '';
  cn.hidden = S.info.cameras.length < 2;
  for (const c of S.info.cameras) {
    const b = document.createElement('button'); b.type = 'button'; b.dataset.cam = c.id; b.textContent = c.name;
    b.addEventListener('click', () => { if (S.cam === c.id) return; S.cam = c.id; player.open(c.id); render(); });
    cn.append(b);
  }
}

function initMap() {
  if (map) return;
  map = L.map('map', { zoomControl: true, attributionControl: true, worldCopyJump: true }).setView([39.0, 35.0], 5);
  map.attributionControl.setPrefix('');
  tiles = L.tileLayer(`${API}/tile/{z}/{x}/{y}`, { maxZoom: 19, maxNativeZoom: 18, attribution: 'Imagery © Esri, Maxar, Earthstar Geographics' }).addTo(map);
  map.on('dragstart', () => { S.follow = false; render(); });
  $('follow').addEventListener('click', () => { S.follow = !S.follow; render(); focusSel(true); });
  window.addEventListener('resize', () => map.invalidateSize());
  setTimeout(() => map.invalidateSize(), 50);
}

function focusSel(zoom) {
  const m = marks[S.sel];
  if (!map || !m || !S.follow) return;
  const ll = m.marker.getLatLng();
  if (zoom && map.getZoom() < 15) map.setView(ll, 16); else map.panTo(ll, { animate: true, duration: 0.25 });
}

function updateMap() {
  if (!map) return;
  for (const d of S.info.drones) {
    const st = S.tel[d.key];
    const ok = st && Number.isFinite(Number(st.lat)) && Number.isFinite(Number(st.lon)) && (Math.abs(st.lat) > 1e-6 || Math.abs(st.lon) > 1e-6);
    let m = marks[d.key];
    if (!ok) { if (m) m.marker.getElement()?.querySelector('.uav')?.classList.add('dim'); continue; }
    const ll = [Number(st.lat), Number(st.lon)];
    if (!m) {
      const icon = L.divIcon({ className: '', html: UAV_SVG, iconSize: [34, 34], iconAnchor: [17, 17] });
      m = marks[d.key] = { marker: L.marker(ll, { icon, interactive: false, keyboard: false }).addTo(map), trail: L.polyline([], { color: '#60a5fa', weight: 3, opacity: 0.85 }).addTo(map), pts: [], first: true };
      m.marker.bindTooltip(esc(d.name || ''), { permanent: true, direction: 'right', offset: [16, 0], className: 'uav-lbl' });
    }
    m.marker.setLatLng(ll);
    const el = m.marker.getElement()?.querySelector('.uav');
    if (el) { el.style.transform = `rotate(${Number(st.hdg ?? st.yaw ?? 0) || 0}deg)`; el.classList.toggle('dim', !st.online); }
    const last = m.pts[m.pts.length - 1];
    if (!last || Math.abs(last[0] - ll[0]) > 2e-6 || Math.abs(last[1] - ll[1]) > 2e-6) {
      m.pts.push(ll); if (m.pts.length > 3000) m.pts.splice(0, m.pts.length - 3000);
      m.trail.setLatLngs(m.pts);
    }
    if (d.key === S.sel && S.follow) { focusSel(m.first); m.first = false; }
  }
}

function render() {
  if (!S.info) return;
  const st = S.tel[S.sel] || null, on = !!(st && st.online);
  const set = (id, txt, cls = '') => { const e = $(id); e.textContent = txt == null ? '—' : txt; e.className = cls; };
  const num = (v, d, unit) => (fmt(v, d) == null ? null : `${fmt(v, d)} ${unit}`);
  const vs = st ? (st.climb != null ? st.climb : (st.vz != null ? -st.vz : null)) : null;
  set('t-alt', st && num(st.alt_rel != null ? st.alt_rel : st.alt, 0, 'm'));
  set('t-spd', st && (fmt(st.groundspeed, 1) == null ? null : `${fmt(Number(st.groundspeed) * 3.6, 0)} km/h`));
  set('t-vs', st && (fmt(vs, 1) == null ? null : `${vs > 0 ? '+' : ''}${fmt(vs, 1)} m/s`));
  set('t-hdg', st && (fmt(st.hdg ?? st.yaw, 0) == null ? null : `${((Number(fmt(st.hdg ?? st.yaw, 0)) % 360) + 360) % 360}°`));
  set('t-dist', st && (fmt(st.dist_m, 0) == null ? null : (st.dist_m >= 1000 ? `${(st.dist_m / 1000).toFixed(2)} km` : `${fmt(st.dist_m, 0)} m`)));
  set('t-time', st && st.flight_s ? dur(st.flight_s) : null);
  set('t-batt', st && (fmt(st.batt_pct, 0) == null ? null : `${fmt(st.batt_pct, 0)}%`), st && st.batt_pct != null && st.batt_pct < 25 ? 'low' : '');
  set('t-state', !on ? T('nolink') : st.armed ? T('flying') : T('ground'), on ? '' : 'off');
  $('live').classList.toggle('on', on && S.wsOk);
  $('follow').classList.toggle('on', S.follow);
  document.querySelectorAll('#drones button').forEach(b => {
    b.classList.toggle('on', String(b.dataset.key) === String(S.sel));
    const s = S.tel[b.dataset.key]; b.firstChild.className = s && s.online ? 'ok' : '';
  });
  document.querySelectorAll('#cams button').forEach(b => b.classList.toggle('on', String(b.dataset.cam) === String(S.cam)));
}

function ended() {
  if (S.ended) return;
  S.ended = true;
  player.close();
  show('ended');
}

let telWs = null, telRetry = null;
function connectTel() {
  if (S.ended) return;
  clearTimeout(telRetry);
  const ws = new WebSocket(WS);
  telWs = ws;
  ws.onopen = () => { S.wsOk = true; render(); };
  ws.onmessage = ev => {
    let m; try { m = JSON.parse(ev.data); } catch { return; }
    if (m.t === 'tel') { S.tel = m.drones || {}; updateMap(); render(); }
    else if (m.t === 'ended' || (m.t === 'error' && m.error === 'auth')) { ended(); if (m.t === 'error') location.reload(); }
  };
  ws.onclose = ev => {
    if (telWs !== ws) return;
    S.wsOk = false; render();
    if (ev.code === 4410) return ended();
    if (ev.code === 4403) return location.reload();   // çerez süresi doldu: yeniden şifre
    if (!S.ended) telRetry = setTimeout(connectTel, ev.code === 4429 ? 15000 : 3000);
  };
}

// ---------------- görüntü ----------------
let camState = 'connecting';
function camMsg(state) {
  if (state) camState = state;
  $('cam-msg').textContent = camState === 'canli' ? '' : T({ connecting: 'connecting', waiting: 'waiting', novideo: 'novideo', unsupported: 'unsupported', busy: 'busy', limited: 'limited' }[camState] || 'waiting');
}
const player = (() => {
  const video = $('video');
  const MS = window.ManagedMediaSource || window.MediaSource;
  let ws = null, ms = null, sb = null, q = [], url = null, mime = null, retry = null, edgeT = null, camId = null, closed = true;
  function reset() {
    try { if (ms && ms.readyState === 'open') ms.endOfStream(); } catch { /* */ }
    sb = null; q = []; ms = null;
    if (url) { URL.revokeObjectURL(url); url = null; }
  }
  function startMse(m) {
    reset();
    if (!MS || !m || !MS.isTypeSupported(m)) { camMsg('unsupported'); return; }
    const src = new MS(); ms = src;
    if (window.ManagedMediaSource && MS === window.ManagedMediaSource) video.disableRemotePlayback = true;
    url = URL.createObjectURL(src); video.src = url;
    src.addEventListener('sourceopen', () => {
      if (ms !== src) return;
      try { sb = src.addSourceBuffer(m); sb.mode = 'sequence'; sb.addEventListener('updateend', pump); pump(); } catch { camMsg('unsupported'); }
    }, { once: true });
  }
  function pump() {
    if (!sb || sb.updating || !q.length) return;
    const chunk = q.shift();
    try { sb.appendBuffer(chunk); } catch (e) {
      if (e.name === 'QuotaExceededError') {
        q.unshift(chunk);
        try { const b = sb.buffered; if (b.length) sb.remove(b.start(0), Math.max(b.start(0) + 1, video.currentTime - 2)); } catch { /* */ }
      }
    }
  }
  function edge() {   // canlı uca yakın oynat: gecikme büyürse hızlan / atla, eski tamponu sil
    if (!sb || !video.buffered.length) return;
    const end = video.buffered.end(video.buffered.length - 1), lag = Math.max(0, end - video.currentTime);
    if (lag > 1.5) video.currentTime = Math.max(0, end - 0.2);
    video.playbackRate = lag > 0.5 ? 1.15 : 1;
    if (video.paused) video.play().catch(() => {});
    const startT = video.buffered.start(0);
    if (video.currentTime - startT > 20 && !sb.updating) { try { sb.remove(startT, video.currentTime - 10); } catch { /* */ } }
  }
  function connect() {
    if (closed || S.ended) return;
    clearTimeout(retry);
    if (ws) { ws.onclose = null; try { ws.close(); } catch { /* */ } }
    reset(); camMsg('connecting');
    const sock = new WebSocket(`${WS}/video?camera_id=${encodeURIComponent(camId)}`);
    sock.binaryType = 'arraybuffer';
    ws = sock;
    let limited = false;
    sock.onmessage = ev => {
      if (typeof ev.data === 'string') {
        let m; try { m = JSON.parse(ev.data); } catch { return; }
        if (m.mime) mime = m.mime;
        if (m.t === 'hello') camMsg(m.bridge_online && m.state === 'canli' ? 'waiting' : m.bridge_online ? 'waiting' : 'novideo');
        else if (m.t === 'init') startMse(mime || 'video/mp4; codecs="avc1.42E01E"');
        else if (m.t === 'state') { if (m.state !== 'canli') camMsg(['kopru_cevrimdisi', 'durdu', 'hata', 'kare_yok'].includes(m.state) ? 'novideo' : 'waiting'); }
        else if (m.t === 'error') { limited = !!m.limit_pm; camMsg(limited ? 'limited' : 'novideo'); }
        return;
      }
      const u = new Uint8Array(ev.data);
      if (u.length < 2 || u[0] < 1 || u[0] > 3) return;
      if (u[0] === 1 && !ms) startMse(mime || 'video/mp4; codecs="avc1.42E01E"');
      if (!ms) return;
      q.push(u.slice(1));
      if (q.length > 120) q.splice(0, q.length - 60);
      if (u[0] !== 1 && camState !== 'canli' && camState !== 'unsupported') camMsg('canli');
      pump();
    };
    sock.onopen = () => { const ping = () => { if (ws === sock && sock.readyState === 1) { try { sock.send('{"t":"ping"}'); } catch { /* */ } setTimeout(ping, 10000); } }; ping(); };
    sock.onclose = ev => {
      if (ws !== sock) return;
      ws = null;
      if (closed || S.ended || ev.code === 4410 || ev.code === 4403) return;
      if (ev.code === 4429) camMsg('busy'); else if (!limited) camMsg('novideo');
      retry = setTimeout(connect, ev.code === 4429 ? 15000 : limited ? 60000 : 4000);
    };
  }
  return {
    open(id) { camId = id; closed = false; clearInterval(edgeT); edgeT = setInterval(edge, 500); connect(); },
    close() { closed = true; clearTimeout(retry); clearInterval(edgeT); if (ws) { ws.onclose = null; try { ws.close(); } catch { /* */ } ws = null; } reset(); },
  };
})();
$('cam-full').addEventListener('click', () => {
  const el = $('video').parentElement;
  if (document.fullscreenElement) document.exitFullscreen?.(); else (el.requestFullscreen || el.webkitRequestFullscreen || (() => $('video').webkitEnterFullscreen?.())).call(el);
});
document.addEventListener('visibilitychange', () => { if (!document.hidden && S.info && !S.ended && (!telWs || telWs.readyState > 1)) connectTel(); });

boot();
