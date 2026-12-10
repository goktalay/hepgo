// Canlı izleme linki — dış izleyici sayfası. Şifre sonrası Canlı Uçuş harekât ekranının SALT OKUNUR kipini (static/ops ?izle=<token>:
// 3B harita + dron kartı / PFD; hepgo_ws.js IZLE) bir çerçevede açar ve üstüne Canlı Uçuş'taki yüzen kamera pencerelerini koyar
// (drone_camera.js: taşı / oran korunarak boyutlandır / kenara yapış; yeşil HUD). Yalnız /api/pub/izle + /ws/pub/izle uçları kullanılır;
// komut gönderilemez, ayrı pencere / köprü / dron ataması gibi uygulama işlevleri yoktur.
import { registerCatalog, setLang } from '../js/i18n.js';
import { createCameraWindows, ensureCamCss, icon } from '../js/modules/drone_camera.js';

const TOKEN = decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || '');
const API = `/api/pub/izle/${encodeURIComponent(TOKEN)}`;
const $ = id => document.getElementById(id);

// ---------------- dil ----------------
const TEXT = {
  tr: { gate_title: 'Canlı uçuş izleme', gate_sub: 'İzlemek için adınızı ve size verilen şifreyi girin.', name: 'Ad soyad', need_name: 'Lütfen adınızı ve soyadınızı yazın.', password: 'Şifre', watch: 'İzle',
    ended_title: 'Yayın sona erdi', ended_sub: 'Bu izleme bağlantısı artık etkin değil.', bad: 'Bağlantı geçersiz ya da şifre hatalı.',
    many: 'Çok fazla deneme yapıldı; birkaç dakika sonra yeniden deneyin.', net: 'Sunucuya ulaşılamadı; yeniden deneyin.', cams: 'Kameralar', open: 'açık', watching: '{n} kişi izliyor',
    kicked_title: 'İzleme erişiminiz kaldırıldı', kicked_sub: 'Yayın yöneticisi bu cihazın izlemesini sonlandırdı.', kicked: 'Bu cihazın izleme erişimi kaldırıldı.' },
  en: { gate_title: 'Live flight view', gate_sub: 'Enter your name and the password you were given.', name: 'Full name', need_name: 'Please enter your first and last name.', password: 'Password', watch: 'Watch',
    ended_title: 'The broadcast has ended', ended_sub: 'This viewing link is no longer active.', bad: 'The link is invalid or the password is wrong.',
    many: 'Too many attempts; try again in a few minutes.', net: 'Could not reach the server; try again.', cams: 'Cameras', open: 'open', watching: '{n} watching',
    kicked_title: 'Your access was removed', kicked_sub: 'The broadcast manager ended viewing on this device.', kicked: 'Viewing access for this device was removed.' },
};
// Kamera penceresi metinleri (drone_camera.js Türkçe kaynak metinle çalışır; uygulamanın tam sözlüğü buraya yüklenmez)
registerCatalog('en', {
  'Bağlanıyor…': 'Connecting…', 'Kaynak açılıyor…': 'Opening source…', 'Canlı': 'Live', 'Görüntü yok': 'No video', 'Kaynak hatası': 'Source error',
  'H.265 kaynak': 'H.265 source', 'Köprü çevrim dışı': 'Video link offline', 'Bekliyor': 'Waiting', 'Yayın durdu': 'Stream stopped', 'Yetki yok': 'Not authorized',
  'Durduruldu': 'Stopped', 'Başlat': 'Start', 'HUD aç/kapat': 'Toggle HUD', 'Yayını başlat': 'Start stream', 'Yayını durdur (köprü kaynağı kapatır)': 'Stop stream',
  'Düşük bant: yalnız 2 sn\'de bir anlık görüntü (JPEG)': 'Low bandwidth: one snapshot every 2 s (JPEG)', 'Yeniden bağlanılıyor': 'Reconnecting',
  'Kapat': 'Close', 'Taşımak için sürükleyin': 'Drag to move', 'Boyutlandır (oran korunur)': 'Resize (keeps aspect ratio)', 'HUD: bağlı dron': 'HUD: drone',
  '— dron —': '— drone —', 'YER HIZI': 'GND SPD', 'İRTİFA': 'ALT', 'CANLI': 'LIVE', 'BEKLİYOR': 'WAITING', 'GECİKME': 'DELAY',
  'HUD: bağlı dron telemetrisi yok': 'HUD: no drone telemetry', 'GPS YOK': 'NO GPS', 'FIX YOK': 'NO FIX', '{n} UYDU': '{n} SAT', '{s} sn': '{s} s',
  'son parça {s} sn önce': 'last chunk {s} s ago', '{ms} ms gecikme': '{ms} ms delay', 'Görüntü şu anda izlenemiyor': 'Video is not available right now',
  'Bu tarayıcı canlı akışı (MSE) oynatamıyor; JPEG anlık görüntü gösteriliyor.': 'This browser cannot play the live stream; showing snapshots instead.',
  'Uydu veri kısıtı: dakikada {n} kare': 'Limited link: {n} frames per minute', 'Dakikada {n} kare': '{n} frames per minute',
});
const lang = (navigator.language || 'tr').toLowerCase().startsWith('tr') ? 'tr' : 'en';
const T = k => (TEXT[lang] || TEXT.tr)[k] || k;
document.documentElement.lang = lang;   // harekât ekranı dilini buradan alır (hepgo_patch.js hepgoDil)
document.documentElement.dataset.theme = 'dark';   // … temayı da (hepgo_ws.js parentTema)
setLang(lang);
document.querySelectorAll('[data-i]').forEach(e => { e.textContent = T(e.dataset.i); });

// ---------------- giriş ----------------
const show = id => { for (const k of ['gate', 'view', 'ended']) $(k).hidden = k !== id; };
async function getJson(url, opts) {
  const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store', ...opts });
  let body = null;
  try { body = await r.json(); } catch { /* */ }
  return { status: r.status, body };
}
async function boot() {
  let res;
  try { res = await getJson(API); } catch { res = { status: 0, body: null }; }
  if (res.body && res.body.auth) return start(res.body);
  show('gate');
  $('nm').focus();
}
$('gate-form').addEventListener('submit', async ev => {
  ev.preventDefault();
  const btn = $('gate-btn'), err = $('gate-err');
  btn.disabled = true; err.hidden = true;
  try {
    const res = await getJson(`${API}/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password: $('pw').value, name: $('nm').value.trim() }) });
    if (res.status === 200 && res.body && res.body.auth) { $('pw').value = ''; return start(res.body); }
    err.textContent = T(res.status === 429 ? 'many' : res.body?.detail === 'kicked' ? 'kicked' : res.body?.detail === 'name' ? 'need_name' : res.status === 403 || res.status === 422 ? 'bad' : 'net');
  } catch { err.textContent = T('net'); }
  err.hidden = false; btn.disabled = false; $('pw').select();
});

// ---------------- izleme ----------------
let wins = null, ended = false;
function finish(kicked = false) {
  if (ended) return;
  ended = true;
  if (kicked) { $('ended-title').textContent = T('kicked_title'); $('ended-sub').textContent = T('kicked_sub'); }
  try { wins?.dispose(); } catch { /* */ }
  $('ops').removeAttribute('src');
  show('ended');
}
function start(info) {
  if (!info.live) { ended = true; return show('ended'); }
  document.title = info.title ? `${info.title} · ${info.company || ''}`.replace(/ · $/, '') : document.title;
  const frame = $('ops');
  const ver = new URL(import.meta.url).searchParams.get('v') || '';
  frame.src = `/static/ops/index.html?izle=${encodeURIComponent(TOKEN)}${ver ? `&v=${encodeURIComponent(ver)}` : ''}`;
  show('view');
  window.addEventListener('message', e => {
    if (e.origin !== location.origin || e.source !== frame.contentWindow || !e.data || typeof e.data !== 'object') return;
    if (e.data.t === 'izle-ended') finish();
    else if (e.data.t === 'izle-kicked') finish(true);
    else if (e.data.t === 'izle-viewers') {   // yalnız sayı: kimlerin izlediği izleyiciye gönderilmez
      const w = $('watchers'), n = Number(e.data.n) || 0;
      w.hidden = n < 1;
      w.replaceChildren(icon('eye'), ` ${T('watching').replace('{n}', n)}`);
    }
    else if (e.data.t === 'izle-auth' && !ended) location.reload();   // şifre oturumu düştü: şifre ekranına dön
  });
  if (info.cameras.length) cameras(info, frame);
}

// Yüzen kamera pencereleri: Canlı Uçuş'takiyle aynı bileşen; HUD telemetrisi harekât ekranının (çerçeve) tamponundan okunur.
function cameras(info, frame) {
  ensureCamCss();
  const hud = Object.fromEntries(info.cameras.map(c => [c.id, c.hud ?? null]));   // kamera → takma dron kimliği (izleyici değiştirebilir; yalnız yerel)
  const telemetry = camId => {
    const key = hud[camId];
    if (key == null) return null;
    try { return frame.contentWindow.HEPGO_WS.durum()[`1:${key}`]?.state || null; } catch { return null; }
  };
  const stage = $('cams');
  wins = createCameraWindows(stage, {
    getHud: telemetry,
    popout: false,
    top: innerWidth < 700 ? 60 + 50 * info.drones.length : 56,   // telefonda pencereler katlı dron kartlarının altından başlar
    droneOptions: info.drones.length > 1 ? cam => ({ list: info.drones.map(d => ({ drone_id: d.key, label: d.name })), value: hud[cam.id], onChange: v => { hud[cam.id] = v; } }) : null,
    playerOpts: cam => ({ watchPath: `/ws/pub/izle/${encodeURIComponent(TOKEN)}/video?camera_id=${cam.id}`, snapshotUrl: `${API}/snapshot/${cam.id}.jpg` }),
    onClose: () => draw(),
  });
  const fab = document.createElement('button');
  fab.type = 'button'; fab.className = 'iz-fab';
  const list = document.createElement('div');
  list.className = 'iz-list'; list.hidden = true;
  function draw() {
    fab.replaceChildren(icon('cam'), ` ${T('cams')} (${info.cameras.length})`);
    list.replaceChildren(...info.cameras.map(c => {
      const b = document.createElement('button');
      b.type = 'button'; b.className = wins.has(c.id) ? 'on' : '';
      const dot = document.createElement('i'), name = document.createElement('span');
      name.textContent = c.name;
      b.append(dot, name);
      if (wins.has(c.id)) { const s = document.createElement('small'); s.textContent = T('open'); b.append(s); }
      b.addEventListener('click', () => { if (wins.has(c.id)) wins.close(c.id); else wins.open(c, { autostart: true }); draw(); });
      return b;
    }));
  }
  fab.addEventListener('click', () => { list.hidden = !list.hidden; });
  wins.layer.append(fab, list);
  for (const c of info.cameras) wins.open(c, { autostart: true });
  draw();
}

boot();
