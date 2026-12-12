// Yer Kontrol ekran kabuğu: ekran.html?e=<harita|gosterge|telemetri|gorev|sure|kamera>&d=<dron no>  (kamera ekranında &k=<kamera no>)
// Başlığı kurar, /ws/gcs/drone/<id> kanalına bağlanır (koparsa yeniden), veriyi `ctx` üzerinden ekran modülüne (./ekran_<e>.js) verir.
//
// EKRAN MODÜLÜ SÖZLEŞMESİ — her ekran dosyası şunu dışa verir:
//     export const baslik = 'HARİTA';                 // başlıkta görünen ekran adı
//     export function init(kok, ctx) { … }            // kok: <main> öğesi (boş, position:relative, tüm alan)
// ctx:
//   ctx.drone     {id, name, color, vehicle ('plane'|'copter'), vehicle_text, link_text}          (hello / kayıt değişince güncellenir)
//   ctx.s         son durum paketi ya da null:
//                   {now (sunucu epoch sn), online (köprü bağlı mı), connected_at (epoch|null), telemetry (son 5 sn'de kalp atışı var mı), sysid,
//                    d: null | {armed, mode, lat, lon, alt (m AMSL), alt_rel (eve göre m), hdg (°), vx, vy, vz (m/sn), airspeed, groundspeed (m/sn),
//                               throttle (%), climb (m/sn), roll, pitch, yaw (°), volt (V), curr (A), batt_pct, mah, fix (GPS fix türü 0-6), sats, hdop,
//                               rpm, wp_dist (m; sıradaki noktaya), mission_seq (etkin görev öğesi; 0 = ev), mission_count, home_lat, home_lon, home_alt,
//                               last_text (son STATUSTEXT), flight_s (ARM'dan beri sn), dist_m (ARM'dan beri kat edilen m), type_name, sysid},
//                    flight: null | {armed_at, takeoff_at, land_at (epoch|null), max_alt},
//                    mission_at,
//                    mp: {active, host, port, connected?, peer?, locked_ip?, transport?, rx_packets?, tx_packets?, closes_in_s?, opened_by?}}   — Mission Planner / QGC aktarımı
//   ctx.d         kısayol: ctx.s && ctx.s.d (yoksa null)
//   ctx.mission   null | {items: [{seq, frame, command, param1..4, x (lat·1e7), y (lon·1e7), z (m)} …], at (epoch)}   — drondan son okunan görev
//                 DİKKAT: köprü ev kaydını (drondaki sıra 0) listeye KOYMAZ ve yeniden numaralar → items[i].seq = i, drondaki sıra = seq + 1.
//                 Yani ctx.d.mission_seq (drondaki etkin sıra) N ise etkin öğe items[N - 1]'dir; mission_count = items.length + 1.
//   ctx.trail     [[lat, lon, alt_rel, epoch], …]  — sunucudaki iz (bağlanınca gelir; ekran kendi ekler)
//   ctx.canCommand  görev okuma yetkisi var mı
//   ctx.on(olay, fn)   olaylar: 'state' (her durum paketi, ~5 Hz) · 'mission' · 'drone' (ad / renk değişti) · 'conn' (WS açıldı / kapandı: fn(bagli))
//   ctx.readMission()  → Promise<{ok, count?, error?}>  drondan yüklü görevi okutur (sonuç 'mission' olayıyla gelir)
//   ctx.mpRelay(ac)    → Promise<{ok, error?}>  Mission Planner / QGroundControl için sunucudaki TCP portunu açar (true) / kapatır (false)
//   ctx.cmd(ad, params) → Promise<{ok, result?, error?}>  drona komut (arm, disarm, set_mode, takeoff, land, rtl, altitude_change, set_home, reboot,
//                      mission_run / _pause / _resume / _jump / _clear, param_list / _get / _set) — yazma yetkisi gerekir; uzun akışlar 120 sn bekler
//   ctx.ask(ne)        → Promise<{ok, …}>  salt okunur: 'modes' {items} · 'params' {items: {ad: [değer, sıra, toplam, tür]}, count} · 'console' {lines} · 'arm_check' {report}
//   ctx.now()          sunucu saatine göre şimdiki epoch (sn) — süre hesapları bununla yapılır (istemci saati yanlış olabilir)
//   ctx.toast(metin, hata?)   alt ortada kısa bildirim
//   ctx.fmt  {sure(sn) → '1:02:03' | '02:03', saat(epoch) → '14:03:22', sayi(v, ondalik=0, yok='—'), mesafe(m) → '850 m' | '12,4 km'}
//   ctx.css(metin)     ekranın stilini <head>'e ekler
//   ctx.params         URLSearchParams
const P = new URLSearchParams(location.search);
const EKRAN = (P.get('e') || 'harita').replace(/[^a-z]/g, '');
const DRON = Number(P.get('d')) || 0;
const $ = id => document.getElementById(id);
const dinleyici = {};
// Sürüm: tarayıcı modülleri 4 saat önbellekte tutuyor; her yayında artırılır (ekran.html ve ekran_telemetri.js içindeki ?v= ile birlikte) ki eski ve yeni dosya karışmasın.
const SURUM = '149';
let ws = null, saatFarki = 0, uyariZ = 0, bekleyen = null, mpBekleyen = null, istekNo = 0;
const istekler = new Map();   // rid → çözücü (cmd / ask)
function istek(govde, sureMs) {
  return new Promise(coz => {
    if (!ws || ws.readyState !== 1) return coz({ ok: false, error: 'Sunucu bağlantısı yok' });
    const rid = 'r' + (++istekNo); istekler.set(rid, coz); ws.send(JSON.stringify({ ...govde, rid }));
    setTimeout(() => { if (istekler.delete(rid)) coz({ ok: false, error: 'Sunucu yanıt vermedi' }); }, sureMs);
  });
}

const iki = n => String(n).padStart(2, '0');
const fmt = {
  sure(s) { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return (h ? h + ':' + iki(m) : iki(m)) + ':' + iki(s % 60); },
  saat(e) { if (!e) return '—'; const d = new Date(e * 1000); return iki(d.getHours()) + ':' + iki(d.getMinutes()) + ':' + iki(d.getSeconds()); },
  sayi(v, n = 0, yok = '—') { return (v === null || v === undefined || Number.isNaN(Number(v))) ? yok : Number(v).toLocaleString('tr-TR', { minimumFractionDigits: n, maximumFractionDigits: n }); },
  mesafe(m) { if (m === null || m === undefined) return '—'; return m >= 1000 ? fmt.sayi(m / 1000, m >= 10000 ? 1 : 2) + ' km' : fmt.sayi(m) + ' m'; },
};
const ctx = {
  drone: { id: DRON, name: '—', color: '#2f81f7', vehicle: 'copter', vehicle_text: '', link_text: '' }, s: null, d: null, mission: null, trail: [], canCommand: false,
  params: P, fmt,
  on(olay, fn) { (dinleyici[olay] = dinleyici[olay] || []).push(fn); },
  now() { return Date.now() / 1000 + saatFarki; },
  toast(metin, hata) { const u = $('yk-uyari'); u.textContent = metin; u.className = 'yk-uyari' + (hata ? ' hata' : ''); u.hidden = false; clearTimeout(uyariZ); uyariZ = setTimeout(() => { u.hidden = true; }, hata ? 6000 : 3500); },
  css(metin) { const st = document.createElement('style'); st.textContent = metin; document.head.appendChild(st); },
  readMission() {
    return new Promise(coz => {
      if (!ws || ws.readyState !== 1) return coz({ ok: false, error: 'Sunucu bağlantısı yok' });
      if (bekleyen) return coz({ ok: false, error: 'Görev zaten okunuyor' });
      bekleyen = coz; ws.send(JSON.stringify({ t: 'mission_read' }));
      setTimeout(() => { if (bekleyen === coz) { bekleyen = null; coz({ ok: false, error: 'Görev okuma zaman aşımına uğradı' }); } }, 70000);
    });
  },
  cmd(name, params) { return istek({ t: 'cmd', name, params: params || {} }, 120000); },
  ask(what) { return istek({ t: 'ask', what }, 15000); },
  scr(op, params, sureMs) { return istek({ t: 'scr', op, ...(params || {}) }, sureMs || 60000); },      // Lua script yönetimi → {ok, state, list?, error?}
  mpRelay(ac) {
    return new Promise(coz => {
      if (!ws || ws.readyState !== 1) return coz({ ok: false, error: 'Sunucu bağlantısı yok' });
      if (mpBekleyen) return coz({ ok: false, error: 'Önceki istek sürüyor' });
      mpBekleyen = coz; ws.send(JSON.stringify({ t: ac ? 'mp_start' : 'mp_stop' }));
      setTimeout(() => { if (mpBekleyen === coz) { mpBekleyen = null; coz({ ok: false, error: 'Sunucu yanıt vermedi' }); } }, 15000);
    });
  },
  // Aktarımın IP kilidi: ip verilirse kilit o (reddedilmiş) adrese devredilir, verilmezse kilit kaldırılır → {ok, error?}
  mpKilit(ip) {
    return new Promise(coz => {
      if (!ws || ws.readyState !== 1) return coz({ ok: false, error: 'Sunucu bağlantısı yok' });
      if (mpBekleyen) return coz({ ok: false, error: 'Önceki istek sürüyor' });
      mpBekleyen = coz; ws.send(JSON.stringify(ip ? { t: 'mp_allow', ip } : { t: 'mp_reset' }));
      setTimeout(() => { if (mpBekleyen === coz) { mpBekleyen = null; coz({ ok: false, error: 'Sunucu yanıt vermedi' }); } }, 15000);
    });
  },
};
function yay(olay, ...a) { for (const fn of dinleyici[olay] || []) { try { fn(...a); } catch (e) { console.error(e); } } }

let kanalsiz = false;   // kamera ekranı: başlığı (ad, durum) ekran modülü yönetir
function baslikCiz() {
  if (kanalsiz) return;
  const d = ctx.drone, s = ctx.s, t = s && s.d;
  document.documentElement.style.setProperty('--dron', d.color || '#2f81f7');
  $('yk-ad').textContent = d.name || '—';
  $('yk-tip').textContent = d.vehicle_text || '';
  const durum = $('yk-durum');
  if (!ws || ws.readyState !== 1) { durum.textContent = 'SUNUCU YOK'; durum.className = 'yk-rozet kapali'; }
  else if (!s || !s.online) { durum.textContent = 'ÇEVRİMDIŞI'; durum.className = 'yk-rozet kapali'; }
  else if (!s.telemetry) { durum.textContent = 'TELEMETRİ YOK'; durum.className = 'yk-rozet uyari'; }
  else { durum.textContent = 'ÇEVRİMİÇİ'; durum.className = 'yk-rozet acik'; }
  const mod = $('yk-mod'), arm = $('yk-arm');
  mod.hidden = arm.hidden = !(t && s.online);
  if (t && s.online) {
    mod.textContent = t.mode || '—';
    arm.textContent = t.armed ? 'ARM' : 'DISARM'; arm.className = 'yk-rozet ' + (t.armed ? 'uyari' : 'bos');
  }
  $('yk-ek').textContent = s && s.online && s.connected_at ? 'Bağlı: ' + fmt.sure(ctx.now() - s.connected_at) : '';
  document.title = (d.name || 'Yer Kontrol') + ' · ' + ($('yk-ekran').textContent || 'Yer Kontrol');
}
function saat() { const n = new Date(); $('yk-saat').textContent = iki(n.getHours()) + ':' + iki(n.getMinutes()) + ':' + iki(n.getSeconds()); }

function baglan() {
  ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/gcs/drone/' + DRON);
  ws.onopen = () => { yay('conn', true); baslikCiz(); };
  ws.onmessage = ev => {
    let m; try { m = JSON.parse(ev.data); } catch { return; }
    if (m.t === 'hello') { Object.assign(ctx.drone, m.drone); ctx.trail = m.trail || []; ctx.canCommand = !!m.can_command; ctx.guest = !!m.guest; yay('drone', ctx.drone); yay('trail', ctx.trail); }
    else if (m.t === 'drone') { Object.assign(ctx.drone, m.drone); yay('drone', ctx.drone); }
    else if (m.t === 's') { saatFarki = m.now - Date.now() / 1000; ctx.s = m; ctx.d = m.d; yay('state', m); }
    else if (m.t === 'mission') { ctx.mission = m.items ? { items: m.items, at: m.at } : null; yay('mission', ctx.mission); }
    else if (m.t === 'mission_res') { const c = bekleyen; bekleyen = null; if (c) c(m); }
    else if (m.t === 'cmd_res' || m.t === 'ask_res' || m.t === 'scr_res') { const c = istekler.get(m.rid); if (c) { istekler.delete(m.rid); c(m); } }
    else if (m.t === 'mp_res') { const c = mpBekleyen; mpBekleyen = null; if (m.ok && m.mp && ctx.s) { ctx.s.mp = m.mp; yay('state', ctx.s); } if (c) c(m); }
    baslikCiz();
  };
  ws.onclose = ev => {
    yay('conn', false); baslikCiz();
    if (ev.code === 4403) {
      let misafir = !!ctx.guest; try { misafir = misafir || localStorage.getItem('yk-misafir') === '1'; } catch { /* özel kip */ }
      if (misafir) {   // misafir oturumu kapandı / süresi doldu / bu dronun izni kaldırıldı
        bosEkran('Oturum kapalı', 'Erişiminiz sona ermiş ya da oturumunuz kapanmış olabilir.');
        const a = document.createElement('a'); a.href = '/yer-kontrol'; a.className = 'yk-dugme'; a.style.textDecoration = 'none'; a.textContent = 'Giriş sayfası'; $('yk-govde').firstChild.appendChild(a);
      } else bosEkran('Yetki yok', 'Bu ekran için oturum açmış olmanız ve Yer Kontrol › Dronlar yetkiniz olması gerekir.');
      return;
    }
    if (ev.code === 4404) { bosEkran('Dron kaydı bulunamadı', 'Kayıt silinmiş olabilir. Yer Kontrol modülünden ekranı yeniden açın.'); return; }
    setTimeout(baglan, 2000);
  };
}
// Tam ekran: başlıktaki düğme, F tuşu ya da boş alana çift tıklama. Tarayıcı izin vermezse (iframe, eski Safari) düğme gizlenir.
function tamEkranKur() {
  const dugme = $('yk-tam'), kok = document.documentElement;
  const iste = kok.requestFullscreen || kok.webkitRequestFullscreen, cik = document.exitFullscreen || document.webkitExitFullscreen;
  if (!iste || !cik) { dugme.hidden = true; return; }
  const acik = () => !!(document.fullscreenElement || document.webkitFullscreenElement);
  const degis = () => { try { const p = acik() ? cik.call(document) : iste.call(kok); if (p && p.catch) p.catch(() => ctx.toast('Tam ekran açılamadı', true)); } catch { ctx.toast('Tam ekran açılamadı', true); } };
  const ciz = () => {
    const a = acik(); dugme.classList.toggle('acik', a); $('yk-tam-yazi').textContent = a ? 'KÜÇÜLT' : 'TAM EKRAN'; dugme.title = a ? 'Tam ekrandan çık (F / Esc)' : 'Tam ekran (F)';
    $('yk-tam-yol').setAttribute('d', a ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5');
  };
  dugme.onclick = degis;
  document.addEventListener('fullscreenchange', ciz); document.addEventListener('webkitfullscreenchange', ciz);
  document.addEventListener('keydown', e => {
    if (e.key !== 'f' && e.key !== 'F') return;
    if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target && e.target.tagName) || '') || (e.target && e.target.isContentEditable)) return;
    e.preventDefault(); degis();
  });
}
function bosEkran(b, m) { const k = $('yk-govde'); k.innerHTML = ''; const d = document.createElement('div'); d.className = 'yk-bos'; d.innerHTML = '<b></b><span></span>'; d.children[0].textContent = b; d.children[1].textContent = m; k.appendChild(d); }

(async function () {
  tamEkranKur();
  saat(); setInterval(() => { saat(); baslikCiz(); }, 1000);
  let mod;
  try { mod = await import('./ekran_' + EKRAN + '.js?v=' + SURUM); } catch (e) { console.error(e); bosEkran('Ekran yüklenemedi', 'Bilinmeyen ekran: ' + EKRAN); return; }
  $('yk-ekran').textContent = mod.baslik || '';
  try { mod.init($('yk-govde'), ctx); } catch (e) { console.error(e); bosEkran('Ekran başlatılamadı', String(e && e.message || e)); return; }
  kanalsiz = !!mod.kanalsiz;
  if (mod.kanalsiz) return;   // kamera ekranı: dron kanalı kullanmaz, başlığı kendi yönetir
  if (!DRON) { bosEkran('Dron seçilmedi', 'Ekranı Yer Kontrol modülündeki dron satırından açın.'); return; }
  baglan();
}());
