// Yer Kontrol · Ekran 3 — TELEMETRİ: yalnız seçilebilir telemetri değerleri (HUD / kamera yok). Kutular "+ Değer ekle" ile seçilir, sürüklenerek sıralanır,
// seçim dron başına tarayıcıda saklanır. Sözleşme: ekran.js başındaki yorum.
import { komutKur } from './ekran_komut.js?v=150';

export const baslik = 'TELEMETRİ';
// Kutuya tıklanınca açılan komut paneli (ekran_komut.js): mod kutusu → modlar, motor → ARM/DISARM, irtifa → uçuş komutları …
const PANEL = { mode: 'mod', armed: 'motor', alt_rel: 'ucus', alt: 'ucus', climb: 'ucus', flight_s: 'ucus', ev: 'ucus', wp: 'gorev', wp_dist: 'gorev', last_text: 'konsol', type_name: 'sistem', scr: 'script' };

const FIX = ['Yok', 'Fix yok', '2B', '3B', 'DGPS', 'RTK float', 'RTK fix'];
function mesafe(a1, o1, a2, o2) { const R = 6371000, r = Math.PI / 180, x = Math.sin((a2 - a1) * r / 2), y = Math.sin((o2 - o1) * r / 2); return 2 * R * Math.asin(Math.sqrt(x * x + Math.cos(a1 * r) * Math.cos(a2 * r) * y * y)); }
const var_ = v => v !== null && v !== undefined && !Number.isNaN(Number(v));
// ad, birim, ondalık | değer(d, ctx) → sayı/metin | null ; grup: seçim penceresindeki başlık ; uyari(v) → '' | 'uyari' | 'kotu'
const ALAN = {
  alt_rel: { ad: 'İrtifa (eve göre)', b: 'm', n: 1, g: 'Konum' }, alt: { ad: 'İrtifa (deniz sev.)', b: 'm', n: 0, g: 'Konum' },
  lat: { ad: 'Enlem', b: '°', n: 6, g: 'Konum' }, lon: { ad: 'Boylam', b: '°', n: 6, g: 'Konum' },
  ev: { ad: 'Eve uzaklık', b: 'm', n: 0, g: 'Konum', f: d => (var_(d.lat) && var_(d.home_lat) && (d.home_lat || d.home_lon) ? mesafe(d.lat, d.lon, d.home_lat, d.home_lon) : null) },
  dist_m: { ad: 'Kat edilen mesafe', b: 'm', n: 0, g: 'Konum' },
  groundspeed: { ad: 'Yer hızı', b: 'm/sn', n: 1, g: 'Hız' }, airspeed: { ad: 'Hava hızı', b: 'm/sn', n: 1, g: 'Hız' },
  kmh: { ad: 'Yer hızı', b: 'km/sa', n: 0, g: 'Hız', f: d => (var_(d.groundspeed) ? d.groundspeed * 3.6 : null) },
  climb: { ad: 'Tırmanma', b: 'm/sn', n: 1, g: 'Hız', isaret: true }, throttle: { ad: 'Gaz', b: '%', n: 0, g: 'Hız' },
  hdg: { ad: 'Yön', b: '°', n: 0, g: 'Durum' }, roll: { ad: 'Yatış', b: '°', n: 1, g: 'Durum', isaret: true, u: v => (Math.abs(v) > 45 ? 'uyari' : '') },
  pitch: { ad: 'Yunuslama', b: '°', n: 1, g: 'Durum', isaret: true }, yaw: { ad: 'Sapma', b: '°', n: 0, g: 'Durum' },
  batt_pct: { ad: 'Batarya', b: '%', n: 0, g: 'Güç', f: d => (var_(d.batt_pct) && d.batt_pct >= 0 ? d.batt_pct : null), u: v => (v < 15 ? 'kotu' : v < 30 ? 'uyari' : '') },
  volt: { ad: 'Gerilim', b: 'V', n: 2, g: 'Güç' }, curr: { ad: 'Akım', b: 'A', n: 1, g: 'Güç' }, mah: { ad: 'Tüketilen', b: 'mAh', n: 0, g: 'Güç' },
  watt: { ad: 'Güç', b: 'W', n: 0, g: 'Güç', f: d => (var_(d.volt) && var_(d.curr) ? d.volt * d.curr : null) },
  sats: { ad: 'Uydu', b: '', n: 0, g: 'GPS', u: v => (v < 6 ? 'kotu' : v < 9 ? 'uyari' : '') }, hdop: { ad: 'HDOP', b: '', n: 2, g: 'GPS', u: v => (v > 2.5 ? 'kotu' : v > 1.5 ? 'uyari' : '') },
  fix: { ad: 'GPS fix', b: '', g: 'GPS', metin: true, f: d => (var_(d.fix) ? (FIX[d.fix] || String(d.fix)) : null) },
  mode: { ad: 'Uçuş modu', b: '', g: 'Uçuş', metin: true }, armed: { ad: 'Motor', b: '', g: 'Uçuş', metin: true, f: d => (d.armed === null || d.armed === undefined ? null : d.armed ? 'ARM' : 'DISARM') },
  flight_s: { ad: 'Uçuş süresi', b: '', g: 'Uçuş', metin: true, f: (d, c) => (var_(d.flight_s) ? c.fmt.sure(d.flight_s) : null) },
  wp_dist: { ad: 'Sıradaki noktaya', b: 'm', n: 0, g: 'Uçuş' },
  wp: { ad: 'Görev adımı', b: '', g: 'Uçuş', metin: true, f: d => (var_(d.mission_seq) ? d.mission_seq + (var_(d.mission_count) && d.mission_count ? ' / ' + (d.mission_count - 1) : '') : null) },
  rpm: { ad: 'Devir', b: 'rpm', n: 0, g: 'Uçuş' }, type_name: { ad: 'Araç tipi', b: '', g: 'Uçuş', metin: true },
  scr: { ad: 'Lua script', b: '', g: 'Uçuş', metin: true, f: d => (d.scr === null || d.scr === undefined ? null : d.scr ? 'AÇIK' : 'KAPALI'), m: v => (v === 'KAPALI' ? 'uyari' : '') },
  last_text: { ad: 'Son mesaj', b: '', g: 'Uçuş', metin: true, genis: true },
};
const VARSAYILAN = ['alt_rel', 'groundspeed', 'climb', 'hdg', 'batt_pct', 'volt', 'curr', 'sats', 'mode', 'flight_s', 'ev', 'wp_dist', 'scr'];

const STIL = `
.yk-tel{position:absolute;inset:0;display:flex;flex-direction:column;padding:clamp(10px,1.6vh,22px);gap:clamp(8px,1.2vh,16px)}
.yk-tel-ust{display:flex;align-items:center;gap:10px;flex:0 0 auto}
.yk-tel-ust span{color:var(--soluk2);font-size:13px}
.yk-tel-ust .bos{flex:1}
.yk-tel-kom{display:flex;gap:6px;flex-wrap:wrap}
.yk-tel-kom .yk-dugme{padding:8px 13px;font-size:12.5px;letter-spacing:.08em}
.yk-tel-goz.tikla{cursor:pointer}
.yk-tel-goz.tikla:hover{border-color:var(--siyan)}
.yk-tel-goz.tikla::after{content:"KOMUT ▸";position:absolute;right:14px;bottom:10px;font-size:10px;letter-spacing:.14em;font-weight:700;color:var(--siyan);opacity:.75}
.yk-tel-mp{flex:0 0 auto;display:flex;align-items:center;gap:clamp(10px,1.6vw,26px);flex-wrap:wrap;padding:clamp(8px,1.2vh,14px) clamp(12px,1.4vw,22px);border:1px solid var(--cizgi2);
  border-radius:14px;background:linear-gradient(165deg,rgba(17,30,41,.9),rgba(6,11,16,.9))}
.yk-tel-mp.acik{border-color:rgba(92,200,255,.55)} .yk-tel-mp.bagli{border-color:rgba(87,208,138,.7)}
.yk-tel-mp-bas{display:flex;flex-direction:column;gap:2px;min-width:0}
.yk-tel-mp-bas b{font-size:clamp(12px,1.5vh,15px);letter-spacing:.14em}
.yk-tel-mp-bas span{font-size:12px;color:var(--soluk2)}
.yk-tel-mp-alan{display:flex;flex-direction:column;gap:1px}
.yk-tel-mp-alan small{font-size:10px;letter-spacing:.16em;color:var(--soluk2);font-weight:700}
.yk-tel-mp-alan b{font-size:clamp(16px,2.4vh,26px);font-variant-numeric:tabular-nums;font-weight:650;user-select:all;white-space:nowrap}
.yk-tel-mp-durum{flex:1;min-width:160px;font-size:13px;color:var(--soluk2)}
.yk-tel-mp-durum b{display:block;font-size:clamp(13px,1.7vh,16px);color:var(--metin);letter-spacing:.06em}
.yk-tel-mp.bagli .yk-tel-mp-durum b{color:var(--iyi)} .yk-tel-mp.acik:not(.bagli) .yk-tel-mp-durum b{color:var(--siyan)}
.yk-tel-mp .yk-dugme.kucuk{min-width:0;font-size:12px;letter-spacing:.06em;padding:7px 12px}
.yk-tel-mp-red{flex:1 1 100%;display:flex;align-items:center;gap:10px;flex-wrap:wrap;border-top:1px solid rgba(242,178,74,.35);padding-top:9px;font-size:13px;color:var(--kehribar)}
.yk-tel-mp-red .yk-dugme{border-color:rgba(242,178,74,.6);color:var(--kehribar)}
.yk-tel-mp .yk-dugme{min-width:132px;font-size:clamp(14px,1.8vh,17px);letter-spacing:.1em;padding:11px 22px}
.yk-tel-mp .yk-dugme.baslat{background:rgba(87,208,138,.16);border-color:rgba(87,208,138,.7);color:var(--iyi)}
.yk-tel-mp .yk-dugme.durdur{background:rgba(255,91,91,.16);border-color:rgba(255,91,91,.7);color:var(--kotu)}
.yk-tel-boy{display:flex;border:1px solid var(--cizgi2);border-radius:10px;overflow:hidden}
.yk-tel-boy button{border:0;background:var(--kart2);color:var(--soluk2);font:inherit;font-weight:700;padding:8px 13px;cursor:pointer}
.yk-tel-boy button.secili{background:rgba(92,200,255,.16);color:var(--siyan)}
.yk-tel-izgara{flex:1;min-height:0;overflow:auto;display:grid;gap:clamp(8px,1.2vh,16px);grid-template-columns:repeat(auto-fill,minmax(var(--yk-tel-en,300px),1fr));
  grid-auto-rows:minmax(var(--yk-tel-boy,150px),1fr);align-content:stretch;scrollbar-width:thin}
.yk-tel-goz{position:relative;border-radius:16px;background:linear-gradient(180deg,var(--kart2),var(--kart));border:1px solid var(--cizgi);padding:16px 22px;display:flex;flex-direction:column;
  justify-content:center;overflow:hidden;cursor:grab;transition:border-color .15s,opacity .2s,transform .15s;container-type:size}
.yk-tel-goz::before{content:"";position:absolute;left:0;top:16px;bottom:16px;width:4px;border-radius:4px;background:var(--siyan);opacity:.6;transition:background .2s}
.yk-tel-goz.genis{grid-column:span 2}
.yk-tel-goz .deger{font-size:clamp(26px,min(44cqh,19cqw),170px);font-weight:750;letter-spacing:-.01em;line-height:1;font-variant-numeric:tabular-nums;display:flex;align-items:baseline;gap:.2em;white-space:nowrap}
.yk-tel-goz.metin .deger{font-size:clamp(22px,min(34cqh,15cqw),120px)}
.yk-tel-goz.genis .deger{font-size:clamp(18px,24cqh,60px);white-space:normal;line-height:1.15;font-weight:650}
.yk-tel-goz .deger i{font-style:normal;font-size:.36em;font-weight:600;color:var(--soluk2);letter-spacing:0}
.yk-tel-goz .etiket{margin-top:.7em;font-size:clamp(11px,min(10cqh,5.2cqw),22px);letter-spacing:.14em;text-transform:uppercase;color:var(--siyan);font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.yk-tel-goz.bayat .deger{color:var(--soluk)}
.yk-tel-goz.uyari .deger{color:var(--kehribar)} .yk-tel-goz.uyari::before{background:var(--kehribar);opacity:1}
.yk-tel-goz.kotu .deger{color:var(--kotu)} .yk-tel-goz.kotu::before{background:var(--kotu);opacity:1}
.yk-tel-goz.suru{opacity:.35} .yk-tel-goz.uzeri{border-color:var(--siyan);transform:scale(1.02)}
.yk-tel-goz .sil{position:absolute;top:8px;right:8px;width:30px;height:30px;border-radius:8px;border:1px solid var(--cizgi2);background:rgba(8,14,20,.8);color:var(--soluk2);cursor:pointer;
  font-size:16px;opacity:0;transition:opacity .12s}
.yk-tel-goz:hover .sil{opacity:1} .yk-tel-goz .sil:hover{color:var(--kotu);border-color:rgba(255,91,91,.5)}
.yk-tel-perde{position:fixed;inset:0;background:rgba(2,5,9,.74);backdrop-filter:blur(3px);display:flex;align-items:center;justify-content:center;padding:20px;z-index:40}
.yk-tel-secim{width:min(720px,100%);max-height:84vh;overflow:auto;background:var(--kart);border:1px solid var(--cizgi2);border-radius:16px;box-shadow:0 24px 60px rgba(0,0,0,.6)}
.yk-tel-secim header{display:flex;align-items:center;padding:16px 20px;border-bottom:1px solid var(--cizgi);position:sticky;top:0;background:var(--kart2);font-weight:700}
.yk-tel-secim header button{margin-left:auto}
.yk-tel-secim h4{margin:16px 20px 8px;font-size:12px;letter-spacing:.16em;color:var(--soluk2);text-transform:uppercase}
.yk-tel-secim .liste{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px;padding:0 20px 8px}
.yk-tel-secim label{display:flex;align-items:center;gap:10px;padding:10px 12px;border:1px solid var(--cizgi);border-radius:10px;cursor:pointer;font-size:14px}
.yk-tel-secim label:hover{border-color:var(--cizgi2)} .yk-tel-secim label.secili{border-color:rgba(92,200,255,.5);background:rgba(92,200,255,.08)}
.yk-tel-secim label small{margin-left:auto;color:var(--soluk)}
.yk-tel-secim input{accent-color:#5CC8FF;width:17px;height:17px}
.yk-tel-secim footer{padding:14px 20px;display:flex;gap:10px;justify-content:flex-end;border-top:1px solid var(--cizgi);position:sticky;bottom:0;background:var(--kart2)}
`;
const el = (e, s, m) => { const x = document.createElement(e); if (s) x.className = s; if (m !== undefined) x.textContent = m; return x; };
const BOY = { K: [220, 110], O: [300, 150], B: [420, 210] };

export function init(kok, ctx) {
  ctx.css(STIL);
  const anahtar = 'yk_tel_' + ctx.drone.id;
  let secili = VARSAYILAN.slice(), boy = 'O';
  try { const k = JSON.parse(localStorage.getItem(anahtar) || 'null'); if (k && Array.isArray(k.s)) { secili = k.s.filter(x => ALAN[x]); boy = BOY[k.b] ? k.b : 'O'; if (!k.scr && !secili.includes('scr')) secili.push('scr'); } } catch { /* varsayılan */ }
  const kaydet = () => { try { localStorage.setItem(anahtar, JSON.stringify({ s: secili, b: boy, scr: 1 })); } catch { /* yok */ } };

  const sar = el('div', 'yk-tel'), ust = el('div', 'yk-tel-ust'), izgara = el('div', 'yk-tel-izgara'); sar.append(ust, izgara); kok.appendChild(sar);

  // ---- alt şerit: Mission Planner / QGroundControl TCP bağlantısı (sunucudaki aktarım portu; app/drone_mprelay.py)
  const mp = el('div', 'yk-tel-mp'), mpBas = el('div', 'yk-tel-mp-bas'), mpDurum = el('div', 'yk-tel-mp-durum'), mpDugme = el('button', 'yk-dugme baslat', 'BAŞLAT');
  mpBas.append(el('b', '', 'MISSION PLANNER / QGROUNDCONTROL'), el('span', '', 'Bağlantı türü TCP · aşağıdaki sunucu ve port ile bağlanın'));
  const mpAlan = {};
  mp.appendChild(mpBas);
  for (const [k, ad] of [['tur', 'TÜR'], ['host', 'SUNUCU'], ['port', 'PORT']]) { const a = el('div', 'yk-tel-mp-alan'); a.append(el('small', '', ad), mpAlan[k] = el('b', '', '—')); mp.appendChild(a); }
  mpAlan.tur.textContent = 'TCP';
  const mpDurumB = el('b', '', 'KAPALI'), mpDurumS = el('span', '', ''); mpDurum.append(mpDurumB, mpDurumS);
  // kilit dışı kalan yer istasyonu: aktarım ilk bağlanan adrese kilitlenir; başka adresten gelen bağlantı reddedilir → buradan izin verilir
  const mpRed = el('div', 'yk-tel-mp-red'); mpRed.hidden = true;
  const mpSifirla = el('button', 'yk-dugme kucuk', 'KİLİDİ KALDIR'); mpSifirla.type = 'button'; mpSifirla.hidden = true;
  mpSifirla.title = 'Adres kilidini kaldırır: bağlı yer istasyonu kopar, sıradaki bağlanan adres kilitlenir';
  mpSifirla.onclick = async () => { const r = await ctx.mpKilit(null); ctx.toast(r.ok ? 'Adres kilidi kaldırıldı — yer istasyonundan yeniden bağlanın' : (r.error || 'Yapılamadı'), !r.ok); mpCiz(); };
  mpDugme.type = 'button'; mp.append(mpDurum, mpSifirla, mpDugme, mpRed); sar.appendChild(mp);
  let redImza = '';
  let mpAcik = false, mpIs = false;
  mpDugme.onclick = async () => {
    if (mpIs) return;
    mpIs = true; mpDugme.disabled = true;
    const ac = !mpAcik, r = await ctx.mpRelay(ac);
    mpIs = false; mpDugme.disabled = false;
    if (!r.ok) ctx.toast(r.error || 'İşlem yapılamadı', true);
    mpCiz();
  };
  function mpCiz() {
    const m = ctx.s && ctx.s.mp;
    if (!m) { mpDugme.disabled = true; return; }
    if (!mpIs) mpDugme.disabled = !ctx.canCommand;
    mpDugme.title = ctx.canCommand ? '' : 'Yer Kontrol › Dronlar yazma yetkisi gerekir';
    mpAcik = !!m.active;
    mp.classList.toggle('acik', mpAcik); mp.classList.toggle('bagli', mpAcik && !!m.connected);
    mpAlan.host.textContent = m.host || location.hostname; mpAlan.port.textContent = m.port ? String(m.port) : '—';
    mpDugme.textContent = mpAcik ? 'DURDUR' : 'BAŞLAT'; mpDugme.className = 'yk-dugme ' + (mpAcik ? 'durdur' : 'baslat');
    const red = (mpAcik && ctx.canCommand && m.rejected) || [], imza = red.join(',') + '|' + (m.locked_ip || '');
    mpSifirla.hidden = !(mpAcik && ctx.canCommand && m.locked_ip);
    mpRed.hidden = !red.length;
    if (imza !== redImza) {
      redImza = imza; mpRed.textContent = '';
      if (red.length) {
        mpRed.appendChild(el('span', '', 'Bağlanmak isteyen başka adres reddedildi (aktarım ' + (m.locked_ip || '—') + ' adresine kilitli). İzin verirseniz o adres bağlanır, şu anki bağlantı kopar:'));
        for (const ip of red) {
          const b = el('button', 'yk-dugme kucuk', ip + ' ADRESİNE İZİN VER'); b.type = 'button';
          b.onclick = async () => { const r = await ctx.mpKilit(ip); ctx.toast(r.ok ? ip + ' adresine izin verildi — o bilgisayarda yeniden “Bağlan”a basın' : (r.error || 'Yapılamadı'), !r.ok); mpCiz(); };
          mpRed.appendChild(b);
        }
      }
    }
    if (!mpAcik) { mpDurumB.textContent = 'KAPALI'; mpDurumS.textContent = 'Başlat’a basınca port açılır; dron bağlıyken çalışır.'; return; }
    if (m.connected) {
      mpDurumB.textContent = 'YER İSTASYONU BAĞLI';
      mpDurumS.textContent = (m.clients && m.clients.length > 1 ? m.clients.length + ' bağlantı: ' + m.clients.join(', ') : (m.peer || '')) + ' · gelen ' + ctx.fmt.sayi(m.rx_packets) + ' / giden ' + ctx.fmt.sayi(m.tx_packets) + ' paket';
    } else {
      mpDurumB.textContent = 'AÇIK · BAĞLANTI BEKLENİYOR';
      mpDurumS.textContent = (m.locked_ip ? 'Yalnız ' + m.locked_ip + ' adresinden bağlanılabilir (değiştirmek için “Kilidi kaldır”) · ' : m.open ? 'Her adresten doğrudan bağlanılabilir · ' : 'İlk bağlanan adrese kilitlenir · ')
        + 'bağlantı olmazsa ' + ctx.fmt.sure(m.closes_in_s) + ' sonra kapanır';
    }
  }
  const ekle = el('button', 'yk-dugme', '+ Değer ekle'); ekle.type = 'button'; ekle.onclick = secimAc;
  const kom = komutKur(ctx), komG = el('div', 'yk-tel-kom');
  for (const [k, ad] of [['mod', 'MOD'], ['motor', 'ARM / DISARM'], ['ucus', 'UÇUŞ'], ['gorev', 'GÖREV'], ['parametreler', 'PARAMETRELER'], ['konsol', 'KONSOL'], ['script', 'SCRIPT'], ['sistem', 'SİSTEM']]) {
    const b = el('button', 'yk-dugme', ad); b.type = 'button'; b.onclick = () => kom[k](); komG.appendChild(b);
  }
  // Misafir (/yer-kontrol) yalnız izler: komut panelleri ve Mission Planner aktarımı gizlenir
  ctx.on('drone', () => { komG.hidden = not.hidden = mp.hidden = !!ctx.guest; });
  const not = el('span', '', 'Kutuları sürükleyin; “KOMUT ▸” yazan kutuya tıklayınca ilgili panel açılır.');
  const boyG = el('div', 'yk-tel-boy');
  for (const [k, ad] of [['K', 'Küçük'], ['O', 'Orta'], ['B', 'Büyük']]) { const b = el('button', k === boy ? 'secili' : '', ad); b.type = 'button'; b.onclick = () => { boy = k; kaydet(); boyUygula(); }; b.dataset.k = k; boyG.appendChild(b); }
  ekle.title = not.textContent; ekle.style.whiteSpace = 'nowrap';
  ust.append(ekle, komG, el('span', 'bos'), boyG);
  function boyUygula() { izgara.style.setProperty('--yk-tel-en', BOY[boy][0] + 'px'); izgara.style.setProperty('--yk-tel-boy', BOY[boy][1] + 'px'); for (const b of boyG.children) b.classList.toggle('secili', b.dataset.k === boy); }

  let gozler = {}, suruklenen = null;
  function kur() {
    izgara.innerHTML = ''; gozler = {};
    if (!secili.length) { const b = el('div', 'yk-bos'); b.append(el('b', '', 'Gösterilecek değer seçilmedi'), el('span', '', '“+ Değer ekle” ile istediğiniz telemetri değerlerini seçin.')); izgara.appendChild(b); return; }
    for (const k of secili) {
      const a = ALAN[k], g = el('div', 'yk-tel-goz' + (a.metin ? ' metin' : '') + (a.genis ? ' genis' : '')); g.draggable = true; g.dataset.k = k;
      const deger = el('div', 'deger'), sayi = el('span', '', '—'); deger.appendChild(sayi); if (a.b) deger.appendChild(el('i', '', a.b));
      const sil = el('button', 'sil', '×'); sil.type = 'button'; sil.title = 'Kaldır'; sil.onclick = e => { e.stopPropagation(); secili = secili.filter(x => x !== k); kaydet(); kur(); ciz(); };
      g.append(deger, el('div', 'etiket', a.ad + (a.b && ALAN[k].g === 'Hız' && k === 'kmh' ? '' : '')), sil);
      g.addEventListener('dragstart', e => { suruklenen = k; g.classList.add('suru'); e.dataTransfer.effectAllowed = 'move'; try { e.dataTransfer.setData('text/plain', k); } catch { /* */ } });
      g.addEventListener('dragend', () => { suruklenen = null; g.classList.remove('suru'); for (const x of izgara.children) x.classList.remove('uzeri'); });
      g.addEventListener('dragover', e => { if (suruklenen && suruklenen !== k) { e.preventDefault(); g.classList.add('uzeri'); } });
      g.addEventListener('dragleave', () => g.classList.remove('uzeri'));
      g.addEventListener('drop', e => {
        e.preventDefault(); if (!suruklenen || suruklenen === k) return;
        const i = secili.indexOf(suruklenen), j = secili.indexOf(k); secili.splice(i, 1); secili.splice(j, 0, suruklenen); kaydet(); kur(); ciz();
      });
      if (PANEL[k]) { g.classList.add('tikla'); g.title = 'Komut panelini aç'; g.addEventListener('click', e => { if (e.target !== sil && !ctx.guest) kom[PANEL[k]](); }); }
      izgara.appendChild(g); gozler[k] = { g, sayi, son: null };
    }
  }
  function ciz() {
    const s = ctx.s, d = s && s.d, canli = !!(s && s.online && s.telemetry && d);
    for (const k of secili) {
      const a = ALAN[k], q = gozler[k]; if (!q) continue;
      let v = null; if (d) { try { v = a.f ? a.f(d, ctx) : d[k]; } catch { v = null; } }
      let metin = '—', sinif = '';
      if (v !== null && v !== undefined && v !== '') {
        if (a.metin) { metin = String(v); if (a.m && canli) sinif = a.m(metin) || ''; }
        else { const n = Number(v); metin = (a.isaret && n > 0 ? '+' : '') + ctx.fmt.sayi(n, a.n || 0); if (a.u && canli) sinif = a.u(n) || ''; }
      }
      if (q.son !== metin) { q.sayi.textContent = metin; q.son = metin; }
      q.g.classList.toggle('bayat', !canli); q.g.classList.toggle('uyari', sinif === 'uyari'); q.g.classList.toggle('kotu', sinif === 'kotu');
    }
  }
  function secimAc() {
    const perde = el('div', 'yk-tel-perde'), kutu = el('div', 'yk-tel-secim'), bas = el('header', '', 'Telemetri değerleri'); perde.appendChild(kutu);
    const kapat = el('button', 'yk-dugme', 'Kapat'); kapat.type = 'button'; bas.appendChild(kapat); kutu.appendChild(bas);
    const gecici = new Set(secili), gruplar = {};
    for (const [k, a] of Object.entries(ALAN)) (gruplar[a.g] = gruplar[a.g] || []).push(k);
    for (const [g, liste] of Object.entries(gruplar)) {
      kutu.appendChild(el('h4', '', g)); const l = el('div', 'liste');
      for (const k of liste) {
        const lb = el('label', gecici.has(k) ? 'secili' : ''), cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = gecici.has(k);
        cb.onchange = () => { if (cb.checked) gecici.add(k); else gecici.delete(k); lb.classList.toggle('secili', cb.checked); };
        lb.append(cb, el('span', '', ALAN[k].ad), el('small', '', ALAN[k].b)); l.appendChild(lb);
      }
      kutu.appendChild(l);
    }
    const alt = el('footer'), vars = el('button', 'yk-dugme', 'Varsayılan'), tamam = el('button', 'yk-dugme', 'Uygula'); vars.type = tamam.type = 'button'; alt.append(vars, tamam); kutu.appendChild(alt);
    const bitir = () => perde.remove();
    kapat.onclick = bitir; perde.addEventListener('click', e => { if (e.target === perde) bitir(); });
    vars.onclick = () => { secili = VARSAYILAN.slice(); kaydet(); kur(); ciz(); bitir(); };
    tamam.onclick = () => { secili = secili.filter(k => gecici.has(k)).concat([...gecici].filter(k => !secili.includes(k))); kaydet(); kur(); ciz(); bitir(); };
    document.body.appendChild(perde);
  }
  boyUygula(); kur(); ciz();
  ctx.on('state', ciz); ctx.on('conn', ciz);
  ctx.on('state', mpCiz); ctx.on('conn', mpCiz); mpCiz();
}
