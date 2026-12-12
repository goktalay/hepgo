// Yer Kontrol: tek bir dronun (ve kameranın) özel işlevlerle izlenmesi. Kayıtlar Windows köprü programından (Yer Kontrol Köprüsü) eklenir ve oradaki
// "▶" ile çevrimiçi olur; burada bağlantı durumu / geçmişi görülür ve ayrı monitörler için ekranlar (static/gcs/ekran.html) açılır.
// Arka uç: app/gcs.py (/api/gcs/…). Alt modüller: gcs.drones (Dronlar), gcs.cameras (Kameralar).
import { api, upload } from '../api.js';
import { clear, confirmDialog, every, field, fmtDateTime, h, modal, pageHead, segmented, toast, toastError } from '../ui.js';

const EKRANLAR = [['harita', 'Harita', '1'], ['gosterge', 'Göstergeler', '2'], ['telemetri', 'Telemetri', '3'], ['gorev', 'Görev', '4'], ['sure', 'Süre', '5']];
const sure = s => { s = Math.max(0, Math.round(s || 0)); const g = Math.floor(s / 86400), sa = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return g ? `${g} g ${sa} sa` : sa ? `${sa} sa ${m} dk` : m ? `${m} dk ${s % 60} sn` : `${s} sn`; };
const boyut = b => (b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.round((b || 0) / 1e3)} KB`);
const zaman = iso => (iso ? fmtDateTime(iso) : '—');
const DURUM = { ACIK: ['green', 'Açık'], KAPANDI: ['gray', 'Kapandı'], KOPTU: ['red', 'Koptu'], KESILDI: ['yellow', 'Kesildi'] };

function ekranAc(e, q) {
  const w = Math.min(1600, screen.availWidth), hh = Math.min(900, screen.availHeight);
  window.open(`/static/gcs/ekran.html?e=${e}&${q}`, `yk_${e}_${q}`, `popup=yes,width=${w},height=${hh}`);
}
const bilgi = (etiket, deger) => h('div', { style: { minWidth: '110px' } }, h('div', { class: 'small muted' }, etiket), h('div', { style: { fontWeight: '600', fontVariantNumeric: 'tabular-nums' } }, deger));

async function gecmis(tur, kayit) {
  const v = await api.get(`/api/gcs/${tur}/${kayit.id}/sessions`);
  const oturum = v.sessions || [], ucus = v.flights || [];
  modal({ title: `${kayit.name} · bağlantı geçmişi`, wide: true, actions: [{ label: 'Kapat' }], body: h('div', null,
    h('div', { style: { display: 'flex', gap: '18px', flexWrap: 'wrap', marginBottom: '12px' } },
      bilgi('İlk bağlantı', zaman(kayit.first_at)), bilgi('Toplam bağlı süre', sure(kayit.total_s)), bilgi('Bağlantı sayısı', String(kayit.sessions || 0)), bilgi('Kopma sayısı', String(kayit.drops || 0))),
    oturum.length ? h('div', { style: { maxHeight: '46vh', overflow: 'auto' } }, h('table', { class: 'table' },
      h('thead', null, h('tr', null, h('th', null, 'Başlangıç'), h('th', null, 'Bitiş'), h('th', null, 'Süre'), h('th', null, 'Durum'), tur === 'drones' ? h('th', null, 'Paket') : null)),
      h('tbody', null, oturum.map(s => { const d = DURUM[s.status] || ['gray', s.status || '—']; return h('tr', null, h('td', null, zaman(s.started_at)), h('td', null, s.ended_at ? zaman(s.ended_at) : '—'),
        h('td', null, sure(s.seconds)), h('td', null, h('span', { class: `badge ${s.open || s.ended_at == null ? 'green' : d[0]}` }, s.open || s.ended_at == null ? 'Açık' : d[1])), tur === 'drones' ? h('td', null, String(s.packets ?? '—')) : null); }))))
      : h('div', { class: 'card empty' }, 'Henüz bağlantı kaydı yok.'),
    ucus.length ? h('div', { style: { marginTop: '14px' } }, h('h4', { style: { margin: '0 0 6px' } }, 'Uçuşlar'), h('div', { style: { maxHeight: '30vh', overflow: 'auto' } }, h('table', { class: 'table' },
      h('thead', null, h('tr', null, h('th', null, 'Motor çalıştı'), h('th', null, 'Kalkış'), h('th', null, 'İniş'), h('th', null, 'Azami irtifa'), h('th', null, 'Mesafe'))),
      h('tbody', null, ucus.map(u => h('tr', null, h('td', null, zaman(u.armed_at)), h('td', null, zaman(u.takeoff_at)), h('td', null, zaman(u.land_at)),
        h('td', null, u.max_alt != null ? `${Math.round(u.max_alt)} m` : '—'), h('td', null, u.dist_m != null ? (u.dist_m >= 1000 ? `${(u.dist_m / 1000).toFixed(2)} km` : `${Math.round(u.dist_m)} m`) : '—'))))))) : null) });
}

function duzenle(tur, kayit, done) {
  const ad = h('input', { class: 'input', value: kayit.name, maxlength: 60 }), renk = h('input', { type: 'color', value: kayit.color || '#2f81f7', style: { width: '64px', height: '36px', padding: '2px' } });
  modal({ title: `${kayit.name} · düzenle`, body: h('div', null, field('Ad', ad), field('Renk', renk),
    h('p', { class: 'small muted' }, 'Bağlantı ayarları (bağlantı tipi, adres, port…) Yer Kontrol Köprüsü programından değiştirilir.')),
  actions: [{ label: 'Vazgeç' }, { label: 'Kaydet', class: 'primary', onClick: async () => {
    if (!ad.value.trim()) { toast('Ad gerekli', 'err'); return true; }
    const govde = tur === 'drones' ? { name: ad.value.trim(), color: renk.value, vehicle: kayit.vehicle, software: kayit.software, link: kayit.link }
      : { name: ad.value.trim(), color: renk.value, kind: kayit.kind, url: kayit.url, resolution: kayit.resolution, fps: kayit.fps, bitrate_kbps: kayit.bitrate_kbps, transport: kayit.transport, rtp_port: kayit.rtp_port, codec: kayit.codec, username: kayit.username || null };
    await api.put(`/api/gcs/${tur}/${kayit.id}`, govde); toast('Kaydedildi'); done();
  } }] });
}

// ---------------- kartlar (köprü programındaki kart diliyle: koyu zemin, durum rozetleri, canlı etkileşimli grafik) ----------------
const STIL = `
.ykm-izgara{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,520px),1fr));gap:14px}
.ykm{--bg2:#0f1520;--yuzey:#141b28;--yuzey2:#1a2334;--cizgi:#243047;--cizgi2:#31405c;--m:#e6edf6;--m2:#a5b2c6;--m3:#6f7d93;--ok:#34d399;--uy:#fbbf24;--kt:#f87171;--renk:#22d3ee;
  position:relative;background:linear-gradient(165deg,#172033,#101624);border:1px solid var(--cizgi);border-radius:16px;padding:16px 16px 14px 20px;color:var(--m);display:flex;flex-direction:column;gap:12px;
  box-shadow:0 10px 30px rgba(8,12,20,.28);transition:border-color .15s,transform .15s;min-width:0}
.ykm:hover{border-color:var(--cizgi2)}
.ykm::before{content:"";position:absolute;left:0;top:16px;bottom:16px;width:4px;border-radius:4px;background:var(--renk);box-shadow:0 0 14px var(--renk)}
.ykm.kapali::before{box-shadow:none;opacity:.5}
.ykm-bas{display:flex;align-items:center;gap:12px;min-width:0}
.ykm-ikon{width:46px;height:46px;border-radius:13px;display:grid;place-items:center;background:color-mix(in srgb,var(--renk) 20%,transparent);color:var(--renk);flex:0 0 auto}
.ykm-ikon svg{width:26px;height:26px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.ykm-ad{flex:1;min-width:0}
.ykm-ad b{display:block;font-size:17px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ykm-ad span{display:block;font-size:12px;color:var(--m3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ykm-islem{display:flex;gap:6px;flex:0 0 auto}
.ykm button{font:inherit;cursor:pointer}
.ykm-islem button,.ykm-sekme button{border:1px solid var(--cizgi2);background:var(--yuzey2);color:var(--m2);border-radius:9px;padding:6px 11px;font-size:12.5px;font-weight:600;transition:.12s}
.ykm-islem button:hover,.ykm-sekme button:hover{border-color:var(--renk);color:var(--m)}
.ykm-islem button.sil:hover{border-color:var(--kt);color:var(--kt)}
.ykm-uzak{display:flex;gap:7px;align-items:center;flex-wrap:wrap;background:var(--bg2);border:1px solid var(--cizgi);border-radius:11px;padding:7px 10px}
.ykm-uzak small{font-size:10px;letter-spacing:.12em;color:var(--m3);font-weight:700}
.ykm-uzak span{flex:1;min-width:120px;font-size:12.5px;color:var(--m2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ykm-uzak span.kt{color:var(--kt)} .ykm-uzak span.uy{color:var(--uy)} .ykm-uzak span.ok{color:var(--ok)}
.ykm-uzak button{border:1px solid var(--cizgi2);background:var(--yuzey2);color:var(--m);border-radius:9px;padding:6px 12px;font-size:12.5px;font-weight:700;transition:.12s}
.ykm-uzak button:hover:not(:disabled){border-color:var(--renk)}
.ykm-uzak button.bas{border-color:rgba(52,211,153,.5);color:var(--ok)} .ykm-uzak button.dur{border-color:rgba(248,113,113,.5);color:var(--kt)}
.ykm-uzak button:disabled{opacity:.4;cursor:not-allowed}
.ykm-rozetler{display:flex;gap:6px;flex-wrap:wrap}
.ykm-rozet{font-size:11.5px;font-weight:700;letter-spacing:.04em;border-radius:99px;padding:3px 10px;border:1px solid var(--cizgi2);color:var(--m2);white-space:nowrap}
.ykm-rozet.ok{color:var(--ok);border-color:rgba(52,211,153,.4);background:rgba(52,211,153,.1)}
.ykm-rozet.uy{color:var(--uy);border-color:rgba(251,191,36,.4);background:rgba(251,191,36,.08)}
.ykm-rozet.kt{color:var(--kt);border-color:rgba(248,113,113,.4);background:rgba(248,113,113,.08)}
.ykm-rozet.ok i{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--ok);margin-right:6px;animation:ykm-nabiz 1.6s infinite}
@keyframes ykm-nabiz{0%{box-shadow:0 0 0 0 rgba(52,211,153,.6)}100%{box-shadow:0 0 0 8px rgba(52,211,153,0)}}
.ykm-canli{display:grid;grid-template-columns:repeat(auto-fit,minmax(78px,1fr));gap:8px}
.ykm-kutu{background:var(--bg2);border:1px solid var(--cizgi);border-radius:11px;padding:8px 10px;min-width:0;cursor:default;transition:.12s}
.ykm-kutu.sec{cursor:pointer}
.ykm-kutu.sec:hover{border-color:var(--cizgi2)}
.ykm-kutu.secili{border-color:var(--renk);background:color-mix(in srgb,var(--renk) 10%,var(--bg2))}
.ykm-kutu small{display:block;font-size:10px;letter-spacing:.12em;color:var(--m3);font-weight:700;white-space:nowrap}
.ykm-kutu b{display:block;font-size:17px;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ykm-kutu b em{font-style:normal;font-size:11px;color:var(--m3);margin-left:3px;font-weight:500}
.ykm-kutu.uy b{color:var(--uy)} .ykm-kutu.kt b{color:var(--kt)} .ykm-kutu.ok b{color:var(--ok)}
.ykm-grafik{position:relative;background:var(--bg2);border:1px solid var(--cizgi);border-radius:12px;overflow:hidden}
.ykm-grafik.kopuk{border-color:rgba(248,113,113,.45)}
.ykm-grafik header{display:flex;align-items:center;gap:8px;padding:8px 10px 0}
.ykm-grafik header b{font-size:11px;letter-spacing:.14em;color:var(--m3);flex:1}
.ykm-grafik header span{font-size:13px;font-weight:700;font-variant-numeric:tabular-nums}
.ykm-grafik canvas{display:block;width:100%;height:112px;cursor:crosshair}
.ykm-ipucu{position:absolute;top:30px;pointer-events:none;background:#060a11;border:1px solid var(--cizgi2);border-radius:8px;padding:4px 9px;font-size:12px;white-space:nowrap;transform:translateX(-50%);z-index:2}
.ykm-ipucu b{font-variant-numeric:tabular-nums} .ykm-ipucu small{color:var(--m3);margin-left:6px}
.ykm-sekme{display:flex;gap:6px;flex-wrap:wrap}
.ykm-sekme button{padding:4px 10px;font-size:12px;border-radius:99px}
.ykm-sekme button.secili{border-color:var(--renk);color:var(--renk);background:color-mix(in srgb,var(--renk) 12%,transparent)}
.ykm-bilgi{display:grid;grid-template-columns:repeat(auto-fit,minmax(104px,1fr));gap:8px 12px}
.ykm-bilgi small{display:block;color:var(--m3);font-size:11px}
.ykm-bilgi b{font-size:13px;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block}
.ykm-alt{display:flex;gap:7px;flex-wrap:wrap;align-items:center;border-top:1px solid var(--cizgi);padding-top:12px}
.ykm-alt small{color:var(--m3);font-size:12px;margin-right:2px}
.ykm-alt button{border:0;border-radius:10px;padding:8px 13px;font-weight:700;font-size:13px;color:#06121c;background:linear-gradient(135deg,color-mix(in srgb,var(--renk) 85%,#fff),var(--renk));transition:.12s}
.ykm-alt button:hover{filter:brightness(1.12);transform:translateY(-1px)}
.ykm-alt button.hepsi{background:var(--yuzey2);color:var(--m2);border:1px solid var(--cizgi2)}
.ykm-alt button i{font-style:normal;opacity:.6;margin-right:6px}
@media(max-width:560px){.ykm-bas{flex-wrap:wrap}.ykm-islem{width:100%}.ykm-islem button{flex:1}}
`;
const IKON = {
  plane: '<svg viewBox="0 0 24 24"><path d="M12 3l1.6 6.2L21 13v1.6l-7.2-1.4-.5 4.6 2.2 1.6V21L12 20l-3.5 1v-1.6l2.2-1.6-.5-4.6L3 14.600V13l7.4-3.800z"/></svg>',
  copter: '<svg viewBox="0 0 24 24"><circle cx="5.5" cy="5.5" r="2.8"/><circle cx="18.5" cy="5.5" r="2.8"/><circle cx="5.5" cy="18.5" r="2.8"/><circle cx="18.5" cy="18.5" r="2.8"/><path d="M7.5 7.500l9 9M16.5 7.500l-9 9"/><rect x="9.5" y="9.5" width="5" height="5" rx="1.2"/></svg>',
  kamera: '<svg viewBox="0 0 24 24"><rect x="2.5" y="6.5" width="13" height="11" rx="2.2"/><path d="M15.5 10.500l6-3v9l-6-3z"/></svg>',
};
// grafik dizileri: anahtar → [başlık, birim, ondalık, değer(k, onceki, dt)]
const DIZI = {
  drones: { ag: ['AĞ TRAFİĞİ', 'paket/sn', 0], irtifa: ['İRTİFA', 'm', 0], batarya: ['BATARYA', '%', 0], uydu: ['UYDU', '', 0] },
  cameras: { hiz: ['BİT HIZI', 'kbps', 0], fps: ['KARE HIZI', 'fps', 0] },
};
const ORNEK_MAKS = 240;
const kartlar = new Map();   // 'drones:3' → kart durumu (DOM + örnek geçmişi); sayfa yeniden çizilse de grafik geçmişi korunur
let stilVar = false;
const sayi = (v, n = 0) => (v === null || v === undefined || Number.isNaN(Number(v)) ? '—' : Number(v).toLocaleString('tr-TR', { minimumFractionDigits: n, maximumFractionDigits: n }));
const saatMetni = t => { const d = new Date(t); return [d.getHours(), d.getMinutes(), d.getSeconds()].map(x => String(x).padStart(2, '0')).join(':'); };

function grafikCiz(q) {
  const cv = q.cv, o = window.devicePixelRatio || 1, w = cv.clientWidth, hh = cv.clientHeight; if (!w) return;
  if (cv.width !== Math.round(w * o) || cv.height !== Math.round(hh * o)) { cv.width = Math.round(w * o); cv.height = Math.round(hh * o); }
  const c = cv.getContext('2d'); c.setTransform(o, 0, 0, o, 0, 0); c.clearRect(0, 0, w, hh);
  const [, birim, ond] = DIZI[q.tur][q.dizi], renk = q.k.color || '#22d3ee', kt = '#f87171', seri = q.ornek, N = ORNEK_MAKS;
  const deger = s => s.v[q.dizi], acik = s => (q.dizi === 'ag' ? s.on : s.canli);
  let tepe = 0; for (const s of seri) if (deger(s) > tepe) tepe = deger(s);
  const ust = q.dizi === 'batarya' ? 100 : Math.max(q.dizi === 'ag' ? 10 : 5, tepe * 1.18), alt = hh - 6, ustY = 10;
  const X = i => w - 4 - (seri.length - 1 - i) * ((w - 8) / (N - 1)), Y = v => alt - (Math.min(ust, Math.max(0, v || 0)) / ust) * (alt - ustY);
  c.strokeStyle = 'rgba(255,255,255,.06)'; c.lineWidth = 1; c.font = '10px Segoe UI, sans-serif'; c.fillStyle = 'rgba(165,178,198,.55)';
  for (const oran of [0.5, 1]) { const y = Math.round(Y(ust * oran)) + .5; c.beginPath(); c.moveTo(0, y); c.lineTo(w, y); c.stroke(); c.fillText(sayi(ust * oran, ust < 10 ? 1 : 0), 6, y + 11); }
  if (!seri.length) return;
  for (let i = 0; i < seri.length; i++) if (!acik(seri[i])) { c.fillStyle = 'rgba(248,113,113,.14)'; c.fillRect(X(i) - (w - 8) / (N - 1) / 2, 0, (w - 8) / (N - 1) + .6, hh); }
  for (let i = 1; i < seri.length; i++) {            // parça parça: bağlantısız aralık kırmızı
    const a = seri[i - 1], b = seri[i], iyi = acik(a) && acik(b), r = iyi ? renk : kt;
    c.beginPath(); c.moveTo(X(i - 1), alt); c.lineTo(X(i - 1), Y(deger(a))); c.lineTo(X(i), Y(deger(b))); c.lineTo(X(i), alt); c.closePath();
    const g = c.createLinearGradient(0, ustY, 0, alt); g.addColorStop(0, r + '50'); g.addColorStop(1, r + '00'); c.fillStyle = g; c.fill();
    c.strokeStyle = r; c.lineWidth = 2; c.lineJoin = c.lineCap = 'round'; c.beginPath(); c.moveTo(X(i - 1), Y(deger(a))); c.lineTo(X(i), Y(deger(b))); c.stroke();
  }
  const son = seri[seri.length - 1];
  let i = seri.length - 1;
  if (q.fare !== null) { i = Math.max(0, Math.min(seri.length - 1, Math.round(seri.length - 1 - (w - 4 - q.fare) / ((w - 8) / (N - 1))))); c.strokeStyle = 'rgba(255,255,255,.35)'; c.lineWidth = 1; c.beginPath(); c.moveTo(X(i) + .5, 0); c.lineTo(X(i) + .5, hh); c.stroke(); }
  const s = seri[i]; c.fillStyle = acik(s) ? renk : kt; c.beginPath(); c.arc(X(i), Y(deger(s)), 4, 0, 6.3); c.fill(); c.strokeStyle = '#0f1520'; c.lineWidth = 2; c.stroke();
  q.gDeger.textContent = acik(son) ? `${sayi(deger(son), ond)} ${birim}` : (son.on ? 'veri yok' : 'bağlantı yok'); q.gDeger.style.color = acik(son) ? '' : kt;
  if (q.fare !== null) {
    q.ipucu.hidden = false; q.ipucu.style.left = `${Math.max(70, Math.min(w - 70, X(i)))}px`;
    clear(q.ipucu, h('b', null, acik(s) ? `${sayi(deger(s), ond)} ${birim}` : 'bağlantı yok'), h('small', null, saatMetni(s.t)));
  } else q.ipucu.hidden = true;
}

function kartKur(tur, k, yukle) {
  const dron = tur === 'drones', q = { tur, k, ornek: [], fare: null, dizi: dron ? 'ag' : 'hiz', onceki: null };
  const html = s => { const d = h('div', { class: 'ykm-ikon' }); d.innerHTML = s; return d; };
  q.ikon = html(''); q.ad = h('b'); q.altYazi = h('span'); q.rozetler = h('div', { class: 'ykm-rozetler' });
  const islem = h('div', { class: 'ykm-islem' },
    h('button', { onclick: () => gecmis(tur, q.k).catch(toastError) }, 'Geçmiş'),
    q.duz = h('button', { onclick: () => duzenle(tur, q.k, yukle) }, 'Düzenle'),
    q.sil = h('button', { class: 'sil', onclick: async () => {
      if (!await confirmDialog('Kaydı sil', `${q.k.name} silinsin mi? Bağlantı geçmişi de silinir; köprü programındaki kart çalışmaz hâle gelir.`, { okLabel: 'Sil', danger: true })) return;
      await api.del(`/api/gcs/${tur}/${q.k.id}`).catch(toastError); toast('Silindi'); yukle();
    } }, 'Sil'));
  // uzaktan yönetim: köprü programına (1.1.0+) başlat / durdur / yeniden başlat komutu
  q.uDurum = h('span'); q.uBas = h('button', { class: 'bas', onclick: () => uzakKomut(q, 'start') }, '▶ Başlat');
  q.uDur = h('button', { class: 'dur', onclick: () => uzakKomut(q, 'stop') }, '■ Durdur'); q.uYen = h('button', { onclick: () => uzakKomut(q, 'restart') }, '↻ Yeniden başlat');
  q.uzak = h('div', { class: 'ykm-uzak' }, h('small', null, 'KÖPRÜ'), q.uDurum, q.uBas, q.uDur, q.uYen);
  // canlı değer kutuları: grafiği olanlara tıklanınca grafik o diziye geçer
  q.kutu = {}; q.canli = h('div', { class: 'ykm-canli' });
  const kutular = dron ? [['mod', 'MOD'], ['motor', 'MOTOR'], ['irtifa', 'İRTİFA', 'irtifa'], ['batarya', 'BATARYA', 'batarya'], ['uydu', 'UYDU', 'uydu'], ['ag', 'PAKET/SN', 'ag']]
    : [['durum', 'DURUM'], ['hiz', 'BİT HIZI', 'hiz'], ['fps', 'KARE HIZI', 'fps'], ['coz', 'ÇÖZÜNÜRLÜK']];
  for (const [a, etiket, dizi] of kutular) {
    const b = h('b', null, '—'), d = h('div', { class: `ykm-kutu${dizi ? ' sec' : ''}`, title: dizi ? 'Grafikte göster' : '' }, h('small', null, etiket), b);
    if (dizi) d.addEventListener('click', () => { q.dizi = dizi; kartGuncelle(q, q.k, false); });
    q.kutu[a] = { d, b, dizi }; q.canli.appendChild(d);
  }
  q.cv = h('canvas'); q.gBaslik = h('b'); q.gDeger = h('span'); q.ipucu = h('div', { class: 'ykm-ipucu', hidden: true });
  q.grafik = h('div', { class: 'ykm-grafik' }, h('header', null, q.gBaslik, q.gDeger), q.cv, q.ipucu);
  q.cv.addEventListener('mousemove', e => { q.fare = e.offsetX; grafikCiz(q); });
  q.cv.addEventListener('mouseleave', () => { q.fare = null; grafikCiz(q); });
  q.sekme = h('div', { class: 'ykm-sekme' }, Object.entries(DIZI[tur]).map(([a, [ad]]) => { const b = h('button', { onclick: () => { q.dizi = a; kartGuncelle(q, q.k, false); } }, ad.charAt(0) + ad.slice(1).toLocaleLowerCase('tr-TR')); b.dataset.a = a; return b; }));
  q.b = {}; q.bilgi = h('div', { class: 'ykm-bilgi' });
  for (const [a, etiket] of [['basladi', 'Bağlantı başlangıcı'], ['bagli', 'Bu bağlantı'], ['toplam', 'Toplam bağlı süre'], ['sayi', 'Bağlantı sayısı'], ['kopma', 'Kopma sayısı'], ['son', 'Son görülme'], ['kopru', 'Köprü']]) {
    q.b[a] = h('b', null, '—'); q.bilgi.appendChild(h('div', null, h('small', null, etiket), q.b[a]));
  }
  const alt = h('div', { class: 'ykm-alt' }, h('small', null, dron ? 'Ekranlar' : 'Ekran'),
    dron ? EKRANLAR.map(([e, ad, no]) => h('button', { title: `${ad} ekranını ayrı pencerede aç (ayrı monitöre taşınabilir)`, onclick: () => ekranAc(e, `d=${q.k.id}`) }, h('i', null, no), ad))
      : h('button', { onclick: () => ekranAc('kamera', `k=${q.k.id}`) }, 'Kamera görüntüsü'),
    dron ? h('button', { class: 'hepsi', title: 'Beş ekranı birden açar (tarayıcı açılır pencere izni isteyebilir)', onclick: () => EKRANLAR.forEach(([e]) => ekranAc(e, `d=${q.k.id}`)) }, 'Tümünü aç') : null);
  q.kok = h('div', { class: 'ykm' }, h('div', { class: 'ykm-bas' }, q.ikon, h('div', { class: 'ykm-ad' }, q.ad, q.altYazi), islem), q.rozetler, q.uzak, q.canli, q.grafik, q.sekme, q.bilgi, alt);
  new ResizeObserver(() => grafikCiz(q)).observe(q.cv);
  return q;
}

const UZAK_AD = { start: ['Başlatılıyor…', 'Köprü başlatıldı', 'Başlatılamadı'], stop: ['Durduruluyor…', 'Köprü durduruldu', 'Durdurulamadı'], restart: ['Yeniden başlatılıyor…', 'Köprü yeniden başlatıldı', 'Yeniden başlatılamadı'] };
async function uzakKomut(q, cmd) {
  const k = q.k, dron = q.tur === 'drones', govde = { cmd };
  try {
    if (cmd === 'start') {
      const { programs } = await api.get('/api/gcs/programs');
      if (!programs.length) { toast('Açık köprü programı yok — program (1.1.0 ve üzeri) bilgisayarda açık ve oturumlu olmalı', 'err'); return; }
      if (programs.length > 1) {
        const sec = h('select', { class: 'input' }, programs.map(p => h('option', { value: p.id }, `${p.host} · v${p.ver} · ${p.user} · ${p.running} köprü çalışıyor`)));
        const tamam = await new Promise(coz => modal({ title: `${k.name}: hangi bilgisayarda başlatılsın?`, body: field('Köprü programı', sec, 'Dron / kamera hangi bilgisayara bağlıysa onu seçin.'), onClose: () => coz(false),
          actions: [{ label: 'Vazgeç', onClick: () => { coz(false); } }, { label: 'Başlat', class: 'primary', onClick: () => { coz(true); } }] }));
        if (!tamam) return;
        govde.program = sec.value;
      }
    } else {
      const ucuyor = dron && k.online && k.telemetry;
      const metin = cmd === 'stop'
        ? `${k.name} köprüsü durdurulsun mu? ${dron ? 'Telemetri ve komut bağlantısı kesilir.' : 'Görüntü kesilir.'}${ucuyor ? (k.armed ? ' DİKKAT: dron ARM durumda — uçuş sırasında durdurmayın!' : ' Drondan şu anda veri geliyor.') : ''} Program açık kaldıkça buradan yeniden başlatabilirsiniz.`
        : `${k.name} köprüsü yeniden başlatılsın mı? Bağlantı birkaç saniye kesilir.${ucuyor && k.armed ? ' DİKKAT: dron ARM durumda!' : ''}`;
      if (!await confirmDialog(cmd === 'stop' ? 'Köprüyü durdur' : 'Köprüyü yeniden başlat', metin, { okLabel: cmd === 'stop' ? 'Durdur' : 'Yeniden başlat', danger: cmd === 'stop' || (ucuyor && k.armed) })) return;
    }
    const y = await api.post(`/api/gcs/${q.tur}/${k.id}/remote`, govde);
    q.uzakN = y.n; q.uDurum.textContent = UZAK_AD[cmd][0]; q.uDurum.className = 'uy';
  } catch (e) { toastError(e); }
}

const KAM_DURUM = { canli: ['ok', 'Canlı'], kare_yok: ['kt', 'Görüntü yok'], basliyor: ['uy', 'Kaynak açılıyor'], bekliyor: ['uy', 'Bekliyor'], hata: ['kt', 'Kaynak hatası'], h265: ['uy', 'H.265 kaynak'], kopru_yok: ['', 'Köprü yok'] };
function kartGuncelle(q, k, ornekEkle = true) {
  const dron = q.tur === 'drones', simdi = Date.now(); q.k = k;
  q.kok.style.setProperty('--renk', k.color || '#22d3ee'); q.kok.classList.toggle('kapali', !k.online);
  const ik = dron ? (IKON[k.vehicle] || IKON.copter) : IKON.kamera; if (q.ikon._i !== ik) { q.ikon.innerHTML = ik; q.ikon._i = ik; }
  q.ad.textContent = k.name;
  q.altYazi.textContent = dron ? [k.vehicle_text, k.software_text, k.link_text].filter(Boolean).join(' · ') : [k.kind_text, k.url].filter(Boolean).join(' · ');
  q.duz.hidden = q.sil.hidden = !k.can_edit;
  const canli = dron ? !!(k.online && k.telemetry) : !!(k.online && k.status === 'canli');
  const roz = [];
  roz.push(k.online ? ['ok', 'Köprü çevrimiçi', true] : ['', k.sessions ? 'Çevrimdışı' : 'Hiç bağlanmadı']);
  if (dron && k.online) roz.push(k.telemetry ? ['ok', 'Dron: veri geliyor'] : ['uy', 'Dron: veri yok']);
  if (dron && canli && k.armed) roz.push(['uy', 'ARM · motor çalışıyor']);
  if (!dron && k.online) { const d = KAM_DURUM[k.status] || ['uy', k.status || '—']; roz.push([d[0], `Kamera: ${d[1].toLocaleLowerCase('tr-TR')}`]); }
  // uzaktan yönetim satırı
  const u = k.remote, bekliyor = !!(u && u.state === 'bekliyor'), pr = k.program;
  if (u && q.uzakN === u.n && !bekliyor) { q.uzakN = null; if (u.state === 'tamam') toast(`${k.name}: ${UZAK_AD[u.cmd][1]}`); else toast(`${k.name}: ${UZAK_AD[u.cmd][2]} — ${u.error || 'bilinmeyen hata'}`, 'err'); }
  q.uzak.hidden = !k.can_edit;
  q.uBas.hidden = !!pr || k.online; q.uDur.hidden = q.uYen.hidden = !pr;
  q.uBas.disabled = bekliyor || !k.programs; q.uDur.disabled = q.uYen.disabled = bekliyor;
  let um, us = '';
  if (bekliyor) { um = UZAK_AD[u.cmd][0]; us = 'uy'; }
  else if (u && u.state === 'hata' && u.age_s < 30) { um = `${UZAK_AD[u.cmd][2]}: ${u.error || ''}`; us = 'kt'; }
  else if (pr) { um = `${pr.host} · v${pr.ver} programında çalışıyor`; us = 'ok'; }
  else if (k.online) { um = 'Eski sürüm programda çalışıyor — uzaktan yönetim için 1.1.0 ve üzeri gerekir'; us = 'uy'; }
  else if (k.programs) um = 'Durdu — köprü programı açık, buradan başlatılabilir';
  else um = 'Durdu — açık köprü programı yok (uzaktan başlatılamaz)';
  q.uDurum.textContent = um; q.uDurum.title = um; q.uDurum.className = us;
  clear(q.rozetler, roz.map(([s, m, nabiz]) => h('span', { class: `ykm-rozet${s ? ` ${s}` : ''}` }, nabiz ? h('i') : null, m)));
  // örnek (grafik geçmişi)
  if (ornekEkle) {
    const v = {}; let o0 = true;
    if (dron) {
      const o = q.onceki; o0 = o; v.ag = o && k.online && k.packets >= o.p && simdi > o.t ? (k.packets - o.p) / ((simdi - o.t) / 1000) : 0; q.onceki = { p: k.packets || 0, t: simdi };
      v.irtifa = canli ? Number(k.alt_rel) || 0 : 0; v.batarya = canli && k.batt_pct >= 0 ? Number(k.batt_pct) || 0 : 0; v.uydu = canli ? Number(k.sats) || 0 : 0;
    } else { v.hiz = canli ? Number(k.kbps) || 0 : 0; v.fps = canli ? Number(k.out_fps) || 0 : 0; }
    if (!(dron && k.online && !o0)) q.ornek.push({ t: simdi, on: !!k.online, canli, v });   // ilk ölçümde paket hızı bilinmez: örnek atlanır
    if (q.ornek.length > ORNEK_MAKS) q.ornek.shift();
  }
  const son = q.ornek[q.ornek.length - 1] || { v: {} };
  const yaz = (a, metin, birim, sinif) => { const x = q.kutu[a]; clear(x.b, metin, birim && metin !== '—' ? h('em', null, birim) : null); x.d.className = `ykm-kutu${x.dizi ? ' sec' : ''}${x.dizi === q.dizi ? ' secili' : ''}${sinif ? ` ${sinif}` : ''}`; };
  if (dron) {
    yaz('mod', canli ? (k.mode || '—') : '—'); yaz('motor', canli ? (k.armed ? 'ARM' : 'DISARM') : '—', '', canli && k.armed ? 'uy' : '');
    yaz('irtifa', canli && k.alt_rel != null ? sayi(k.alt_rel) : '—', 'm');
    const bp = canli && k.batt_pct != null && k.batt_pct >= 0 ? k.batt_pct : null; yaz('batarya', bp !== null ? sayi(bp) : '—', '%', bp !== null ? (bp < 15 ? 'kt' : bp < 30 ? 'uy' : '') : '');
    yaz('uydu', canli && k.sats != null ? String(k.sats) : '—', '', canli && k.sats != null && k.sats < 6 ? 'kt' : ''); yaz('ag', k.online ? sayi(son.v.ag) : '—');
  } else {
    const d = KAM_DURUM[k.status] || ['', k.status || '—']; yaz('durum', k.online ? d[1] : 'Çevrimdışı', '', k.online ? d[0] : ''); q.kutu.durum.d.title = k.detail || '';
    yaz('hiz', canli && k.kbps != null ? sayi(k.kbps) : '—', 'kbps'); yaz('fps', canli && k.out_fps != null ? sayi(k.out_fps) : '—', 'fps'); yaz('coz', k.resolution && k.resolution !== 'kaynak' ? k.resolution : 'Kaynak');
  }
  q.gBaslik.textContent = `${DIZI[q.tur][q.dizi][0]} · son ${Math.round(ORNEK_MAKS / 60)} dk`;
  q.grafik.classList.toggle('kopuk', !k.online);
  for (const b of q.sekme.children) b.classList.toggle('secili', b.dataset.a === q.dizi);
  q.b.basladi.textContent = k.online ? zaman(k.connected_at) : '—'; q.b.bagli.textContent = k.online ? sure(k.connected_s) : '—'; q.b.toplam.textContent = sure(k.total_s);
  q.b.sayi.textContent = String(k.sessions || 0); q.b.kopma.textContent = String(k.drops || 0); q.b.son.textContent = k.online ? 'şimdi' : zaman(k.last_seen); q.b.kopru.textContent = k.host || '—';
  grafikCiz(q);
}

// Açık köprü programları (1.1.0+ yoklama yapar): bilgisayar, sürüm, çalışan köprü sayısı + "Programı kapat"
function programKarti(root) {
  const govde = h('div', { class: 'card', style: { marginBottom: '14px' } });
  root.append(govde);
  let imza = null;
  return async () => {
    const v = await api.get('/api/gcs/programs').catch(() => null); if (!v) return;
    const yeni = JSON.stringify([v.programs.map(p => [p.id, p.host, p.ver, p.user, p.running]), v.can_exit]); if (yeni === imza) return; imza = yeni;
    clear(govde, h('b', null, 'Açık köprü programları'),
      v.programs.length ? h('div', { style: { display: 'grid', gap: '8px', marginTop: '10px' } }, v.programs.map(p => h('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' } },
        h('span', { class: 'badge green' }, 'Çevrimiçi'), h('b', null, p.host), h('span', { class: 'small muted', style: { flex: '1', minWidth: '160px' } }, `v${p.ver} · ${p.user} · ${p.running} köprü çalışıyor`),
        v.can_exit ? h('button', { class: 'btn danger', onclick: async () => {
          if (!await confirmDialog('Köprü programını kapat', `${p.host} bilgisayarındaki köprü programı kapatılsın mı? ${p.running ? `Çalışan ${p.running} köprü durur (telemetri / görüntü kesilir). ` : ''}Program kapandıktan sonra buradan YENİDEN AÇILAMAZ — o bilgisayarda elle açılması gerekir.`, { okLabel: 'Programı kapat', danger: true })) return;
          try { await api.post(`/api/gcs/programs/${p.id}/exit`, {}); toast('Kapatma komutu gönderildi'); } catch (e) { toastError(e); }
        } }, 'Programı kapat') : null)))
        : h('div', { class: 'small muted', style: { marginTop: '6px' } }, 'Şu anda açık köprü programı görünmüyor. Köprüleri buradan başlatıp durdurabilmek için köprü programı (1.1.0 ve üzeri) bilgisayarda açık ve oturumlu olmalı; kapalı bir program uzaktan açılamaz.'));
  };
}

function indirmeKarti(root, meta) {
  const govde = h('div');
  const yukle = async () => {
    const a = await api.get('/api/gcs/app').catch(() => ({ version: null, files: [] }));
    clear(govde,
      h('div', { style: { display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } },
        h('div', { style: { flex: '1', minWidth: '240px' } },
          h('b', null, 'Yer Kontrol Köprüsü (Windows)'), a.version ? h('span', { class: 'badge blue', style: { marginLeft: '8px' } }, `v${a.version}`) : null,
          h('div', { class: 'small muted', style: { marginTop: '4px' } }, 'Dron ve kamerayı Hepgo’ya bağlayan masaüstü programı. İndirip çalıştırın, Hepgo kullanıcı adınız ve şifrenizle giriş yapın; “Dron Ekle” / “Yeni Kamera” ile kayıt oluşturup ▶ ile bağlayın. Kayıt burada kendiliğinden çevrimiçi görünür.')),
        a.files.length ? a.files.map(f => h('a', { class: 'btn primary', href: f.url, download: f.name, title: f.sha256 ? `SHA-256: ${f.sha256}` : '' }, `İndir · ${f.name} (${boyut(f.size)})`))
          : h('span', { class: 'badge yellow', style: { whiteSpace: 'normal' } }, 'Kurulum dosyası henüz yüklenmedi'),
        meta.sysadmin ? h('button', { class: 'btn', onclick: () => {
          const surum = h('input', { class: 'input', placeholder: '1.0.0', value: '' }), dosya = h('input', { type: 'file', accept: '.exe' }), ilerleme = h('div', { class: 'small muted' });
          modal({ title: 'Kurulum dosyası yükle', body: h('div', null, field('Sürüm', surum, 'Örn. 1.0.0'), field('Dosya (.exe)', dosya, 'GitHub Actions “yer-kontrol” iş akışının ürettiği kurulum / taşınabilir exe.'), ilerleme),
            actions: [{ label: 'Vazgeç' }, { label: 'Yükle', class: 'primary', onClick: async () => {
              if (!/^\d+\.\d+\.\d+$/.test(surum.value.trim()) || !dosya.files[0]) { toast('Sürüm (1.0.0) ve dosya gerekli', 'err'); return true; }
              const fd = new FormData(); fd.append('version', surum.value.trim()); fd.append('file', dosya.files[0]);
              try { await upload('/api/gcs/app', fd, p => { ilerleme.textContent = `Yükleniyor… %${p || 0}`; }); } catch (e) { toastError(e); return true; }
              toast('Kurulum dosyası yüklendi'); yukle();
            } }] });
        } }, 'Dosya yükle') : null));
  };
  root.append(h('div', { class: 'card', style: { marginBottom: '14px' } }, govde));
  return yukle();
}

// ---- Misafir erişimi: sistem dışından kişiler /yer-kontrol sayfasından e-posta + şifreyle girip seçilen dron / kameraları izler (app/gcs_guest.py) ----
const kopyala = async (metin, mesaj) => { try { await navigator.clipboard.writeText(metin); toast(mesaj || 'Kopyalandı'); } catch { toast('Kopyalanamadı — metni elle seçip kopyalayın', 'err'); } };
const davetMetni = (adres, g, sifre) => `Sayın ${g.name},\n\nYer Kontrol canlı izleme ekranlarına aşağıdaki bilgilerle girebilirsiniz:\n\nAdres: ${adres}\nE-posta: ${g.email}\nŞifre: ${sifre}\n${g.expires_at ? `\nErişiminiz ${fmtDateTime(g.expires_at)} tarihine kadar geçerlidir.\n` : ''}`;
function sifreGoster(adres, g, sifre, baslik) {
  const metin = davetMetni(adres, g, sifre), alan = h('textarea', { class: 'input', rows: '9', readonly: true, style: { width: '100%', fontFamily: 'inherit' } }, metin);
  modal({ title: baslik, body: h('div', null,
    h('div', { class: 'badge yellow', style: { whiteSpace: 'normal', marginBottom: '10px', display: 'block' } }, 'Şifre yalnız şimdi görünür; sistemde açık hâli saklanmaz. Bu pencereyi kapatmadan önce kopyalayın. Kaybolursa “Şifre yenile” ile yenisini üretebilirsiniz.'),
    alan), actions: [{ label: 'Yalnız şifreyi kopyala', onClick: () => { kopyala(sifre, 'Şifre kopyalandı'); return true; } }, { label: 'Davet metnini kopyala', class: 'primary', onClick: () => { kopyala(metin, 'Davet metni kopyalandı'); return true; } }, { label: 'Kapat' }] });
}
async function misafirSayfasi(kok, meta) {
  const adres = `${location.origin}/yer-kontrol`, govde = h('div');
  const [dronlar, kameralar] = await Promise.all([meta.drones ? api.get('/api/gcs/drones').catch(() => []) : [], meta.cameras ? api.get('/api/gcs/cameras').catch(() => []) : []]);
  const adlar = (ids, liste) => ids.map(i => (liste.find(x => x.id === i) || {}).name).filter(Boolean).join(', ') || '—';
  const form = (g, yukle) => {
    const eposta = h('input', { class: 'input', type: 'email', value: g ? g.email : '', placeholder: 'ad.soyad@kurum.gov.tr' }), ad = h('input', { class: 'input', value: g ? g.name : '', placeholder: 'Ad Soyad' }),
      kurum = h('input', { class: 'input', value: g ? g.org : '', placeholder: 'Kurum / unvan (isteğe bağlı)' }), sifre = h('input', { class: 'input', value: '', placeholder: g ? 'Boş bırakılırsa değişmez' : 'Boş bırakılırsa otomatik üretilir', autocomplete: 'off' }),
      gun = h('select', { class: 'input' }, [...(g ? [['', g.expires_at ? `Değiştirme (${fmtDateTime(g.expires_at)})` : 'Değiştirme (süresiz)']] : []), ['1', '1 gün'], ['3', '3 gün'], ['7', '7 gün'], ['30', '30 gün'], ['90', '90 gün'], ['0', 'Süresiz']].map(([v, m]) => h('option', { value: v }, m))),
      aktif = h('input', { type: 'checkbox', checked: g ? g.active : true });
    if (!g) gun.value = '7';
    const kutular = (liste, secili) => liste.map(x => { const c = h('input', { type: 'checkbox', checked: secili ? secili.includes(x.id) : false }); c.dataset.id = x.id; return h('label', { style: { display: 'flex', gap: '8px', alignItems: 'center', padding: '3px 0' } }, c, h('span', { style: { width: '10px', height: '10px', borderRadius: '50%', background: x.color || '#2f81f7', flex: '0 0 auto' } }), x.name); });
    const dk = h('div', null, kutular(dronlar, g ? g.drone_ids : dronlar.length === 1 ? [dronlar[0].id] : [])), kk = h('div', null, kutular(kameralar, g ? g.camera_ids : kameralar.length === 1 ? [kameralar[0].id] : []));
    const secili = kutu => [...kutu.querySelectorAll('input')].filter(c => c.checked).map(c => Number(c.dataset.id));
    modal({ title: g ? `Misafir: ${g.name}` : 'Misafir ekle', body: h('div', null,
      field('E-posta', eposta, 'Giriş adı olarak kullanılır. Sistem e-posta GÖNDERMEZ; bilgileri siz iletirsiniz.'), field('Ad soyad', ad), field('Kurum', kurum),
      field('Şifre', sifre, 'En az 8 karakter. Sistemde yalnız özeti saklanır.'), field('Erişim süresi', gun, 'Süre dolunca giriş yapılamaz, açık ekranlar kapanır.'),
      field('İzleyebileceği dronlar', dronlar.length ? dk : h('div', { class: 'small muted' }, 'Dron kaydı yok')), field('İzleyebileceği kameralar', kameralar.length ? kk : h('div', { class: 'small muted' }, 'Kamera kaydı yok')),
      g ? field('Durum', h('label', { style: { display: 'flex', gap: '8px', alignItems: 'center' } }, aktif, 'Hesap açık (kapatılırsa açık ekranları da kapanır)')) : null),
      actions: [{ label: 'Vazgeç' }, { label: g ? 'Kaydet' : 'Ekle', class: 'primary', onClick: async () => {
        const govde2 = { email: eposta.value.trim(), name: ad.value.trim(), org: kurum.value.trim(), password: sifre.value || null, drone_ids: secili(dk), camera_ids: secili(kk), days: gun.value === '' ? null : Number(gun.value), active: aktif.checked };
        let y; try { y = g ? await api.put(`/api/gcs/guests/${g.id}`, govde2) : await api.post('/api/gcs/guests', govde2); } catch (e) { toastError(e); return true; }
        yukle();
        if (!g) sifreGoster(adres, y, y.password, 'Misafir hesabı oluşturuldu'); else if (sifre.value) sifreGoster(adres, y, sifre.value, 'Şifre değiştirildi'); else toast('Kaydedildi');
      } }] });
  };
  let imza = null;
  const yukle = async () => {
    const v = await api.get('/api/gcs/guests'), yeni = JSON.stringify(v.guests); if (yeni === imza) return; imza = yeni;
    clear(govde, v.guests.length ? h('div', { class: 'card', style: { padding: '0', overflowX: 'auto' } }, h('table', { class: 'table' },
      h('thead', null, h('tr', null, ['Kişi', 'Durum', 'İzleyebildiği', 'Erişim bitişi', 'Son giriş', ''].map(x => h('th', null, x)))),
      h('tbody', null, v.guests.map(g => h('tr', null,
        h('td', null, h('b', null, g.name), h('div', { class: 'small muted' }, [g.email, g.org].filter(Boolean).join(' · '))),
        h('td', null, !g.active ? h('span', { class: 'badge gray' }, 'Kapalı') : g.expired ? h('span', { class: 'badge red' }, 'Süresi doldu') : g.online ? h('span', { class: 'badge green' }, 'Şu anda izliyor') : h('span', { class: 'badge blue' }, 'Açık')),
        h('td', null, h('div', { class: 'small' }, `Dron: ${adlar(g.drone_ids, dronlar)}`), h('div', { class: 'small' }, `Kamera: ${adlar(g.camera_ids, kameralar)}`)),
        h('td', null, g.expires_at ? zaman(g.expires_at) : 'Süresiz'),
        h('td', null, g.last_login ? h('div', null, zaman(g.last_login), h('div', { class: 'small muted' }, `${g.logins} giriş`)) : h('span', { class: 'muted' }, 'Hiç girmedi')),
        h('td', { style: { whiteSpace: 'nowrap', textAlign: 'right' } },
          h('button', { class: 'btn', onclick: () => form(g, yukle) }, 'Düzenle'), ' ',
          h('button', { class: 'btn', onclick: async () => {
            if (!await confirmDialog('Şifre yenile', `${g.name} için yeni şifre üretilsin mi? Eski şifre geçersiz olur ve açık ekranları kapanır.`, { okLabel: 'Yeni şifre üret' })) return;
            try { const y = await api.post(`/api/gcs/guests/${g.id}/password`, {}); sifreGoster(adres, g, y.password, 'Yeni şifre'); } catch (e) { toastError(e); }
          } }, 'Şifre yenile'), ' ',
          h('button', { class: 'btn danger', onclick: async () => {
            if (!await confirmDialog('Misafiri sil', `${g.name} (${g.email}) silinsin mi? Hemen erişimi kesilir, açık ekranları kapanır.`, { okLabel: 'Sil', danger: true })) return;
            try { await api.del(`/api/gcs/guests/${g.id}`); toast('Silindi'); yukle(); } catch (e) { toastError(e); }
          } }, 'Sil')))))))
      : h('div', { class: 'card empty' }, 'Henüz misafir hesabı yok. “Misafir ekle” ile sistem dışından bir kişiye yalnız izleme erişimi verebilirsiniz.'));
  };
  clear(kok, h('div', { class: 'card', style: { marginBottom: '14px' } },
    h('div', { style: { display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } },
      h('div', { style: { flex: '1', minWidth: '260px' } }, h('b', null, 'Misafir giriş adresi'),
        h('div', { style: { margin: '6px 0', fontSize: '16px', fontWeight: '600', userSelect: 'all', wordBreak: 'break-all' } }, adres),
        h('div', { class: 'small muted' }, 'Sistem dışından kişiler bu adresten, burada tanımladığınız e-posta ve şifreyle girer. Yalnız seçtiğiniz dronların ekranlarını ve kameraları izleyebilir; komut veremez, ayar göremez, Hepgo’nun başka hiçbir bölümüne erişemez.')),
      h('button', { class: 'btn', onclick: () => kopyala(adres, 'Adres kopyalandı') }, 'Adresi kopyala'),
      h('button', { class: 'btn primary', onclick: () => form(null, yukle) }, '+ Misafir ekle'))), govde);
  await yukle().catch(e => clear(govde, h('div', { class: 'card empty' }, `Liste alınamadı: ${e.message || e}`)));
  every(5000, () => { yukle().catch(() => {}); });
}

export async function render(view, params) {
  const meta = await api.get('/api/gcs/meta');
  const sekmeler = [meta.drones ? ['drones', 'Dronlar'] : null, meta.cameras ? ['cameras', 'Kameralar'] : null, meta.guests ? ['guests', 'Misafir erişimi'] : null].filter(Boolean);
  let cur = String(params[0] || '').split('?')[0];
  if (!sekmeler.some(([k]) => k === cur)) cur = sekmeler[0] ? sekmeler[0][0] : '';
  const liste = h('div'), ust = h('div');
  clear(view, pageHead('Yer Kontrol', { back: '#/', sub: 'Tek dronun uçuşunu ve kamerasını çoklu ekranla izleme',
    tabs: sekmeler.length > 1 ? segmented(sekmeler, cur, k => { location.hash = `#/gcs/${k}`; }, { tabs: true }) : null }), ust, liste);
  if (!cur) { clear(liste, h('div', { class: 'card empty' }, 'Bu modülde yetkili olduğunuz bir bölüm yok.')); return; }
  if (cur === 'guests') { await misafirSayfasi(liste, meta); return; }
  await indirmeKarti(ust, meta);
  const programlar = programKarti(ust); await programlar();
  if (!stilVar) { stilVar = true; document.head.appendChild(h('style', null, STIL)); }
  const izgara = h('div', { class: 'ykm-izgara' }), bos = h('div');
  clear(liste, bos, izgara);
  const yukle = async () => {
    const v = await api.get(`/api/gcs/${cur}`), kayitlar = Array.isArray(v) ? v : (v[cur] || v.items || []);
    const gorulen = new Set();
    for (const k of kayitlar) {
      const a = `${cur}:${k.id}`; gorulen.add(a);
      let q = kartlar.get(a);
      if (!q) { q = kartKur(cur, k, yukle); kartlar.set(a, q); }
      if (q.kok.parentNode !== izgara) izgara.appendChild(q.kok);
      kartGuncelle(q, k);
    }
    for (const [a, q] of kartlar) if (a.startsWith(`${cur}:`) && !gorulen.has(a)) { q.kok.remove(); kartlar.delete(a); }
    clear(bos, kayitlar.length ? null : h('div', { class: 'card empty' }, cur === 'drones'
      ? 'Henüz dron kaydı yok. Yer Kontrol Köprüsü programını indirip çalıştırın; “Dron Ekle” ile oluşturduğunuz kayıt burada görünür.'
      : 'Henüz kamera kaydı yok. Yer Kontrol Köprüsü programında “Yeni Kamera” ile oluşturduğunuz kayıt burada görünür.'));
  };
  await yukle().catch(e => clear(bos, h('div', { class: 'card empty' }, `Liste alınamadı: ${e.message || e}`)));
  every(1000, () => { yukle().catch(() => {}); });
  every(3000, () => { programlar().catch(() => {}); });
}
