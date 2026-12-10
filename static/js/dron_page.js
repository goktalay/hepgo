// DRON İZLEME SAYFASI (/static/dron.html?task=<görev>&drone=<dron>): Canlı Uçuş dron kartındaki düğmeyle AYRI PENCEREDE açılır (çok ekran).
// Yalnız tek dronun canlı telemetrisi: hareketli HUD + eklenip çıkarılabilen / sürüklenerek sıralanan veri kutuları + isteğe bağlı kamera.
// Telemetri /ws/drone/live ({t:'watch', task_id}); komut gönderilmez.
// Görünüm türü, kutu listesi, kutu boyutu ve dron başına kamera seçimi localStorage 'hepgo.dron.sayfa' altında saklanır.
// Saf yardımcılar (kutu kataloğu, biçimleme, yerleşim kaydı) modules/dron_page_core.js — tests/test_dron_page.mjs.
import { initLang, registerCatalog, t } from './i18n.js';
import './i18n.en.js';
import './i18n.en.extra.js';
import './i18n.en.extra2.js';
import './i18n.de.js';
import './i18n.fr.js';
import './i18n.es.js';
import './i18n.ar.js';
import './i18n.ru.js';
import { createPlayer, drawHudFrame, ensureCamCss } from './modules/drone_camera.js';
import { hudFields } from './modules/drone_camera_core.js';
import { EN, LAYOUTS, LINK_WINDOW, SIZES, STORE_KEY, WIDGETS, bridgeOf, linkSample, loadPrefs, newLinkSeries, pickSysid, savePrefs, toggleWidget, moveWidget, widgetValue } from './modules/dron_page_core.js';

registerCatalog('en', EN);
initLang();
const q = new URLSearchParams(location.search);
const taskId = Number(q.get('task')) || 0;
let droneId = Number(q.get('drone')) || 0;
// Kartın kendi telemetri hedefi (?bridge=&sysid=; hepgo_kart.js): aynı köprüde birden çok dron varken ya da uçuşa sysid atanmamışken
// her pencere tıklanan kartın dronunu gösterir (uçuş eşlemesi belirsiz kalsa da). Dron seçiciden başka dron seçilince bırakılır.
let pinned = q.get('bridge') != null && q.get('sysid') != null && Number.isFinite(Number(q.get('bridge'))) && Number.isFinite(Number(q.get('sysid')))
  ? `${Number(q.get('bridge'))}:${Number(q.get('sysid'))}` : null;
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const getJson = async url => { const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store' }); if (!r.ok) throw new Error(String(r.status)); return r.json(); };
const fail = msg => { $('bar').hidden = $('main').hidden = $('link').hidden = true; $('err').hidden = false; $('err').textContent = msg; };
const lang = document.documentElement.lang || 'tr';

let prefs = loadPrefs(localStorage.getItem(STORE_KEY));
const persist = () => { try { localStorage.setItem(STORE_KEY, savePrefs(prefs)); } catch { /* kota / özel kip */ } };

// ---------------- telemetri (kendi soketi; ana ekran kapalıyken de çalışır) ----------------
const states = new Map();   // `${bridge_id}:${sysid}` → {state, at}
let flights = [], flight = null, online = false, ws = null, wsTimer = null, closed = false;
function connect() {
  if (closed) return;
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/drone/live`);
  ws.onopen = () => ws.send(JSON.stringify({ t: 'watch', task_id: taskId }));
  ws.onmessage = ev => {
    let m; try { m = JSON.parse(ev.data); } catch { return; }
    const now = Date.now();
    if (m.t === 'status') states.set(`${m.bridge_id}:${m.sysid}`, { state: m.state, at: now });
    else if (m.t === 'hello') {
      if (Array.isArray(m.flights) && m.flights.length) { flights = m.flights; pickFlight(); }
      for (const b of m.bridges || []) for (const [sid, st] of Object.entries(b.drones || {})) states.set(`${b.bridge_id}:${sid}`, { state: st, at: now });
    } else if (m.t === 'bridge' && m.online === false) {
      for (const k of [...states.keys()]) if (k.startsWith(`${m.bridge_id}:`)) states.delete(k);
    }
  };
  ws.onclose = () => { if (!closed) wsTimer = setTimeout(connect, 3000); };
}
// Çift hat (uçuşta iki köprü, ör. GSM + RFD900): iki hattın anahtarları; tek hatlı uçuşta null.
function dualKeys() {
  if (!flight || flight.bridge2_id == null || flight.bridge_id == null) return null;
  const sid = flight.sysid != null ? Number(flight.sysid) : pinned ? Number(pinned.split(':')[1]) : pickSysid(flight, [...states.keys()]);
  if (sid == null) return null;
  if (pinned && ![flight.bridge_id, flight.bridge2_id].map(Number).includes(Number(pinned.split(':')[0]))) return null;   // başka dronun penceresi
  return [`${Number(flight.bridge_id)}:${sid}`, `${Number(flight.bridge2_id)}:${sid}`];
}
let dualPick = null;   // gösterilen hat: 3 sn'dir veri gelmiyorsa ve öteki canlıysa ötekine geçilir
function current() {
  const dk = dualKeys();
  if (dk) {
    const now = Date.now(), fresh = k => states.has(k) && now - states.get(k).at < 3000;
    if (!dk.includes(dualPick) || !fresh(dualPick)) dualPick = dk.find(fresh) || (dk.includes(dualPick) ? dualPick : dk.find(k => states.has(k)) || dk[0]);
    return states.get(dualPick) || null;
  }
  if (pinned) return states.get(pinned) || null;
  if (!flight) return null;
  const bid = bridgeOf(flight);
  if (bid == null) return null;
  const sid = pickSysid(flight, [...states.keys()]);
  return sid == null ? null : states.get(`${bid}:${sid}`) || null;
}
const flightName = f => [f.label, f.name].filter((x, i, a) => x && a.indexOf(x) === i).join(' · ') || `#${f.drone_id}`;
function pickFlight() {
  flight = flights.find(f => Number(f.drone_id) === droneId) || flights[0] || null;
  if (flight) droneId = Number(flight.drone_id);
}

// ---------------- HUD (gökyüzü/yer + yeşil gösterge; kamera penceresiyle aynı çizim) ----------------
const canvas = $('hud').querySelector('canvas');
function drawHud(st) {
  const r = canvas.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
  const W = Math.round(r.width), H = Math.round(r.height);
  if (W < 40 || H < 40) return;
  if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) { canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr); }
  const g = canvas.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const F = hudFields(st, t), s = Math.max(0.7, Math.min(1.4, Math.min(W, H) / 360));
  g.fillStyle = '#0a1018'; g.fillRect(0, 0, W, H);
  if (st && F.roll != null && F.pitch != null) {   // yapay ufuk: drawHudFrame'in eğim merdiveniyle aynı ölçek (5·s px/°)
    const R = Math.hypot(W, H);
    g.save(); g.translate(W / 2, H / 2); g.rotate(-F.roll * Math.PI / 180); g.translate(0, F.pitch * 5 * s);
    const sky = g.createLinearGradient(0, -R, 0, 0); sky.addColorStop(0, '#0b3a78'); sky.addColorStop(1, '#3f86d6');
    const gnd = g.createLinearGradient(0, 0, 0, R); gnd.addColorStop(0, '#7a5a26'); gnd.addColorStop(1, '#3a2a10');
    g.fillStyle = sky; g.fillRect(-R, -R * 2, R * 2, R * 2);
    g.fillStyle = gnd; g.fillRect(-R, 0, R * 2, R * 2);
    g.restore();
  }
  drawHudFrame(g, W, H, F, { live: !!st && !document.body.classList.contains('stale'), lag: null, hasDrone: !!st });
}

// ---------------- veri kutuları ----------------
const dataEl = $('data');
const tiles = new Map();   // key → {root, val}
let dragKey = null;
function buildTiles() {
  dataEl.replaceChildren(); tiles.clear();
  for (const key of prefs.widgets) {
    const w = WIDGETS[key];
    if (!w) continue;
    const root = el('div', 'tile'), val = el('div', `vl${w.text ? ' txt' : ''}`, '—'), rm = el('button', 'rm', '×');
    val.style.color = w.color;
    rm.type = 'button'; rm.title = t('Kutuyu kaldır');
    rm.addEventListener('click', e => { e.stopPropagation(); prefs = toggleWidget(prefs, key, false); persist(); buildTiles(); buildMenu(); });
    root.draggable = true;
    root.addEventListener('dragstart', e => { dragKey = key; root.classList.add('drag'); try { e.dataTransfer.setData('text/plain', key); e.dataTransfer.effectAllowed = 'move'; } catch { /* */ } });
    root.addEventListener('dragend', () => { dragKey = null; root.classList.remove('drag'); dataEl.querySelectorAll('.over').forEach(x => x.classList.remove('over')); });
    root.addEventListener('dragover', e => { if (dragKey && dragKey !== key) { e.preventDefault(); root.classList.add('over'); } });
    root.addEventListener('dragleave', () => root.classList.remove('over'));
    root.addEventListener('drop', e => { e.preventDefault(); if (dragKey && dragKey !== key) { prefs = moveWidget(prefs, dragKey, key); persist(); buildTiles(); } });
    root.append(el('div', 'lb', `${t(w.label)}${w.unit ? ` (${w.unit})` : ''}`), val, rm);
    dataEl.append(root); tiles.set(key, { val });
  }
  if (!tiles.size) dataEl.append(Object.assign(el('div', null, t('Veri kutusu yok. Sağ üstteki "Veri ekle" ile ekleyin.')), { id: 'empty' }));
}
function buildMenu() {
  const menu = $('menu');
  menu.replaceChildren(el('h4', null, t('Gösterilecek veriler')));
  for (const [key, w] of Object.entries(WIDGETS)) {
    const lb = el('label'), cb = el('input'), sw = el('i');
    cb.type = 'checkbox'; cb.checked = prefs.widgets.includes(key);
    cb.addEventListener('change', () => { prefs = toggleWidget(prefs, key, cb.checked); persist(); buildTiles(); });
    sw.style.background = w.color;
    lb.append(cb, sw, document.createTextNode(`${t(w.label)}${w.unit ? ` (${w.unit})` : ''}`));
    menu.append(lb);
  }
  const acts = el('div', 'acts'), def = el('button', null, t('Varsayılana dön')), cls = el('button', null, t('Kapat'));
  def.type = cls.type = 'button';
  def.addEventListener('click', () => { prefs = { ...loadPrefs(null), layout: prefs.layout, size: prefs.size, cams: prefs.cams }; persist(); buildTiles(); buildMenu(); });
  cls.addEventListener('click', () => { menu.hidden = true; $('b-add').classList.remove('on'); });
  acts.append(def, cls); menu.append(acts);
}

// ---------------- kamera ----------------
let player = null, cameras = [];
function setCamera(camId) {
  try { player?.stop(); } catch { /* */ }
  player = null; $('cam').replaceChildren();
  const cam = cameras.find(c => c.id === camId);
  document.body.classList.toggle('has-cam', !!cam);
  if (!cam) return;
  ensureCamCss();
  player = createPlayer({ cameraId: cam.id, hud: true, getTelemetry: () => current()?.state || null });
  $('cam').append(player.el);
}
function fillCameras() {
  const sel = $('s-cam'), want = prefs.cams[String(droneId)] ?? cameras.find(c => c.hud_drone_id === droneId)?.id ?? 0;
  sel.replaceChildren(new Option(t('— kamera yok —'), ''), ...cameras.map(c => new Option(c.name, String(c.id), false, c.id === want)));
  setCamera(Number(sel.value) || 0);
}

// ---------------- üst şerit + döngü ----------------
function setLayout(v) { document.body.dataset.layout = LAYOUTS[v] ? v : 'yan'; }
function setSize(v) { document.documentElement.style.setProperty('--tw', `${SIZES[v] || SIZES.orta}px`); }
function header(cur) {
  const st = cur?.state, fresh = !!cur && Date.now() - cur.at < 4000;
  document.body.classList.toggle('stale', !fresh);
  const link = $('b-link'), mode = $('b-mode'), arm = $('b-arm');
  link.textContent = fresh ? t('CANLI') : cur ? t('VERİ GELMİYOR') : t('BAĞLI DEĞİL');
  link.className = `pill ${fresh ? 'ok' : cur ? 'warn' : 'bad'}`;
  mode.textContent = st?.mode || '—';
  arm.textContent = st?.armed ? 'ARMED' : 'DISARMED';
  arm.className = `pill ${st?.armed ? 'bad' : 'ok'}`;
}
function tick() {
  const cur = current(), st = cur?.state || null;
  header(cur);
  for (const [key, tile] of tiles) {
    const s = widgetValue(key, st, lang);
    if (tile.val.textContent !== s) tile.val.textContent = s;
  }
  if (document.body.dataset.layout !== 'veri') drawHud(st);
}
// ---------------- bağlantı zaman çizgisi (en altta): drondan gelen paket/sn, son 2 dk ----------------
let linkSeries = newLinkSeries(), linkKey = null, dualSeries = null, dualKey = null;
const LINK_COLORS = ['#4fdc8a', '#35d0ff'];
const bridgeNames = () => [flight?.bridge_name || `#${flight?.bridge_id}`, flight?.bridge2_name || `#${flight?.bridge2_id}`];
function linkTickDual(dk, now) {   // iki hat: iki çizgi (yeşil / camgöbeği), gösterilen hat ● ile
  const key = dk.join('|');
  if (key !== dualKey) { dualKey = key; dualSeries = [newLinkSeries(), newLinkSeries()]; }
  current();
  const rates = dk.map((k, i) => linkSample(dualSeries[i], states.get(k)?.state?.pkt, now));
  const seen = dualSeries.some(s => s.seen), lost = seen && dualSeries.every(s => s.lostAt != null), names = bridgeNames();
  const box = $('link');
  box.classList.toggle('lost', lost); box.classList.toggle('wait', !seen);
  const v = $('link-v');
  v.textContent = '';
  dk.forEach((k, i) => {
    const s = dualSeries[i], sp = el('span', null, `${k === dualPick ? '● ' : ''}${names[i]} ${!s.seen ? '—' : s.lostAt != null ? t('KESİK') : Math.round(rates[i])}`);
    sp.style.color = s.seen && s.lostAt != null ? '#ff5a5a' : LINK_COLORS[i]; sp.style.marginLeft = '10px';
    v.append(sp);
  });
  const c = box.querySelector('canvas'), w = c.clientWidth, h = c.clientHeight;
  if (!w || !h) return;
  const o = window.devicePixelRatio || 1;
  if (c.width !== Math.round(w * o) || c.height !== Math.round(h * o)) { c.width = Math.round(w * o); c.height = Math.round(h * o); }
  const x = c.getContext('2d');
  x.setTransform(o, 0, 0, o, 0, 0); x.clearRect(0, 0, w, h);
  const top = Math.max(10, ...dualSeries[0].points, ...dualSeries[1].points) * 1.15, step = w / (LINK_WINDOW - 1), base = h - 1.5;
  x.lineWidth = 1; x.strokeStyle = 'rgba(255,255,255,.08)';
  for (let sec = 0; sec < LINK_WINDOW; sec += 30) { const gx = w - sec * step; x.beginPath(); x.moveTo(gx, 0); x.lineTo(gx, base); x.stroke(); }
  x.strokeStyle = 'rgba(255,255,255,.14)'; x.beginPath(); x.moveTo(0, base + 0.5); x.lineTo(w, base + 0.5); x.stroke();
  dualSeries.forEach((s, j) => {
    const pts = s.points, n = pts.length, first = LINK_WINDOW - n;
    x.lineWidth = dk[j] === dualPick ? 2.2 : 1.4; x.lineJoin = 'round';
    for (let i = 1; i < n; i++) {
      const zero = pts[i] <= 0 && pts[i - 1] <= 0, lift = zero ? j * 3 : 0;   // sıfırda iki çizgi üst üste binmesin
      x.strokeStyle = zero ? '#ff5a5a' : LINK_COLORS[j];
      x.beginPath(); x.moveTo((first + i - 1) * step, base - (pts[i - 1] / top) * (h - 5) - lift); x.lineTo((first + i) * step, base - (pts[i] / top) * (h - 5) - lift); x.stroke();
    }
  });
}
function linkTick() {
  const dk = dualKeys();
  if (dk) { linkTickDual(dk, Date.now()); return; }
  dualKey = null;
  const cur = current(), now = Date.now();
  const key = pinned || (flight ? `f${flight.drone_id}` : '');
  if (key !== linkKey) { linkKey = key; linkSeries = newLinkSeries(); }   // başka dron seçildi: grafik sıfırdan
  const s = linkSeries, rate = linkSample(s, cur?.state?.pkt, now), lost = s.lostAt != null;
  const box = $('link');
  box.classList.toggle('lost', lost); box.classList.toggle('wait', !s.seen);
  $('link-v').textContent = !s.seen ? t('veri bekleniyor') : lost ? `${t('KESİK')} · ${Math.round((now - s.lostAt) / 1000)} ${t('sn')}` : `${Math.round(rate)} ${t('paket/sn')}`;
  const c = box.querySelector('canvas'), w = c.clientWidth, h = c.clientHeight;
  if (!w || !h) return;
  const o = window.devicePixelRatio || 1;
  if (c.width !== Math.round(w * o) || c.height !== Math.round(h * o)) { c.width = Math.round(w * o); c.height = Math.round(h * o); }
  const x = c.getContext('2d'), pts = s.points, n = pts.length;
  x.setTransform(o, 0, 0, o, 0, 0); x.clearRect(0, 0, w, h);
  const top = Math.max(10, ...pts) * 1.15, step = w / (LINK_WINDOW - 1), base = h - 1.5, first = LINK_WINDOW - n;
  const X = i => (first + i) * step, Y = v => base - (v / top) * (h - 5);
  x.lineWidth = 1; x.strokeStyle = 'rgba(255,255,255,.08)';
  for (let sec = 0; sec < LINK_WINDOW; sec += 30) { const gx = w - sec * step; x.beginPath(); x.moveTo(gx, 0); x.lineTo(gx, base); x.stroke(); }   // 30 sn çizgileri
  x.strokeStyle = 'rgba(255,255,255,.14)'; x.beginPath(); x.moveTo(0, base + 0.5); x.lineTo(w, base + 0.5); x.stroke();
  if (!n) return;
  x.beginPath(); x.moveTo(X(0), base);
  for (let i = 0; i < n; i++) x.lineTo(X(i), Y(pts[i]));
  x.lineTo(X(n - 1), base); x.closePath(); x.fillStyle = 'rgba(60,200,110,.20)'; x.fill();
  x.lineWidth = 1.8; x.lineJoin = 'round';
  for (let i = 1; i < n; i++) {   // paket varken yeşil, sıfırken kırmızı
    x.strokeStyle = pts[i] <= 0 && pts[i - 1] <= 0 ? '#ff5a5a' : '#4fdc8a';
    x.beginPath(); x.moveTo(X(i - 1), Y(pts[i - 1])); x.lineTo(X(i), Y(pts[i])); x.stroke();
  }
}
function title() {
  let name = flight ? flightName(flight) : `#${droneId}`;
  if (pinned && flight && flight.sysid == null && flight.sim_bridge_id == null) name += ` · SYS${pinned.split(':')[1]}`;   // uçuşa sysid atanmamış: pencereler ayırt edilsin
  $('b-name').textContent = name; $('b-name').title = name;
  document.title = `${name} · ${t('Dron izleme')} · HEPGO`;
}

async function main() {
  if (!taskId) return fail(t('Görev seçilmedi. Bu sayfa Canlı Uçuş ekranındaki dron kartından açılır.'));
  try {
    const live = await getJson(`/api/field/tasks/${taskId}/live`);
    flights = live.flights || [];
  } catch (e) {
    return fail(['401', '403'].includes(e.message) ? t('Oturum yok ya da yetkiniz yok; HEPGO\'ya giriş yapın.') : t('Görev bilgisi alınamadı.'));
  }
  pickFlight();
  if (!flight) return fail(t('Bu görevde dron yok.'));
  try { const tc = await getJson(`/api/drone/tasks/${taskId}/cameras`); cameras = [...(tc.assigned || []), ...(tc.available || [])]; } catch { cameras = []; }
  $('bar').hidden = $('main').hidden = $('link').hidden = false;
  $('link-l').textContent = t('BAĞLANTI'); $('link').title = t('Drondan gelen paket sayısı (son 2 dk). Çizgi sıfıra inerse bağlantı kesilmiştir.');
  // etiketler / seçiciler
  $('l-layout').textContent = t('Görünüm'); $('l-cam').textContent = t('Kamera'); $('l-size').textContent = t('Kutu boyutu'); $('b-add').textContent = `+ ${t('Veri ekle')}`;
  $('b-full').textContent = t('Tam ekran');
  const sl = $('s-layout'), ss = $('s-size'), sd = $('s-drone');
  sl.append(...Object.entries(LAYOUTS).map(([k, v]) => new Option(t(v), k, false, k === prefs.layout)));
  ss.append(...Object.keys(SIZES).map(k => new Option(t({ kucuk: 'Küçük', orta: 'Orta', buyuk: 'Büyük' }[k]), k, false, k === prefs.size)));
  sl.addEventListener('change', () => { prefs.layout = sl.value; persist(); setLayout(sl.value); });
  ss.addEventListener('change', () => { prefs.size = ss.value; persist(); setSize(ss.value); });
  if (flights.length > 1) {
    sd.hidden = false; sd.title = t('Dron');
    sd.append(...flights.map(f => new Option(flightName(f), String(f.drone_id), false, Number(f.drone_id) === droneId)));
    sd.addEventListener('change', () => {
      droneId = Number(sd.value); pinned = null; pickFlight(); title(); fillCameras();
      q.set('drone', String(droneId)); q.delete('bridge'); q.delete('sysid'); history.replaceState(null, '', `${location.pathname}?${q}`);
    });
  }
  $('s-cam').addEventListener('change', () => { const id = Number($('s-cam').value) || 0; prefs.cams[String(droneId)] = id; persist(); setCamera(id); });
  $('b-add').addEventListener('click', () => { const m = $('menu'); m.hidden = !m.hidden; $('b-add').classList.toggle('on', !m.hidden); });
  $('b-full').addEventListener('click', () => { if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen?.().catch(() => {}); });
  setLayout(prefs.layout); setSize(prefs.size); title(); buildTiles(); buildMenu(); fillCameras();
  connect();
  setInterval(tick, 100);
  linkTick(); setInterval(linkTick, 1000);
  window.addEventListener('pagehide', () => { closed = true; clearTimeout(wsTimer); try { ws?.close(); } catch { /* */ } try { player?.stop(); } catch { /* */ } });
}
main();
