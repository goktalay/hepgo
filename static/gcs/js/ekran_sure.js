// Yer Kontrol › SÜRE ekranı: yalnız süre bilgileri — ortada dev "kalkıştan beri" sayacı (hane hane kayan rakamlar, çevresinde saniye halkası),
// altında başlama / yerden yükselme / iniş saatleri, motor ve bağlantı süreleri, görev bitişine kalan süre.
// Sözleşme: ekran.js başındaki "EKRAN MODÜLÜ SÖZLEŞMESİ". Sayaçlar 250 ms'lik tik ile ctx.now() üzerinden yerel akar.
export const baslik = 'SÜRE';

const NAV = new Set([16, 17, 18, 19, 20, 21, 22, 82, 84, 85]);   // mesafe hesabına giren navigasyon komutları
const HIZ_ESIK = 0.5;   // m/sn; altında süre tahmini yapılmaz

const CSS = `
.yk-sur{--u:min(1vh,.5625vw);position:absolute;inset:0;display:grid;grid-template-rows:minmax(0,1.22fr) minmax(0,1fr) auto;gap:calc(var(--u)*1.6);
  padding:calc(var(--u)*1.6) calc(var(--u)*2.6) calc(var(--u)*2);font-size:calc(var(--u)*2.2);font-variant-numeric:tabular-nums}
.yk-sur-ana{position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:calc(var(--u)*1.2);min-height:0}
.yk-sur-ana::before{content:"";position:absolute;left:50%;top:55%;width:calc(var(--u)*110);height:calc(var(--u)*34);transform:translate(-50%,-50%);pointer-events:none;
  background:radial-gradient(closest-side,rgba(92,200,255,.13),transparent);transition:opacity 1s,background 1s}
.yk-sur-ana.bekle::before{opacity:.35}
.yk-sur-ana.indi::before{background:radial-gradient(closest-side,rgba(87,208,138,.12),transparent)}
.yk-sur-bas{display:flex;align-items:center;gap:calc(var(--u)*1.8);position:relative}
.yk-sur-bas b{font-size:calc(var(--u)*2.9);letter-spacing:.3em;font-weight:600;color:var(--soluk2);margin-right:-.3em}
.yk-sur-rozet{font-size:calc(var(--u)*2);font-weight:700;letter-spacing:.14em;padding:.22em .9em;border-radius:99px;border:1px solid rgba(92,200,255,.35);color:var(--siyan);
  background:rgba(92,200,255,.1);white-space:nowrap;transition:color .5s,background .5s,border-color .5s}
.yk-sur-rozet::before{content:"";display:inline-block;width:.55em;height:.55em;border-radius:50%;background:currentColor;margin-right:.6em}
.yk-sur-ana.ucus .yk-sur-rozet::before{animation:yk-nabiz 1.2s infinite}
.yk-sur-ana.bekle .yk-sur-rozet{color:var(--soluk2);border-color:var(--cizgi2);background:rgba(133,152,169,.08)}
.yk-sur-ana.arm .yk-sur-rozet{color:var(--kehribar);border-color:rgba(242,178,74,.4);background:rgba(242,178,74,.12)}
.yk-sur-ana.indi .yk-sur-rozet{color:var(--iyi);border-color:rgba(87,208,138,.4);background:rgba(87,208,138,.13)}
.yk-sur-cerceve{position:relative;padding:calc(var(--u)*1.4) calc(var(--u)*7);border-radius:calc(var(--u)*13);
  background:linear-gradient(180deg,rgba(17,30,41,.72),rgba(10,17,25,.55));box-shadow:inset 0 1px 0 rgba(255,255,255,.04),0 calc(var(--u)*2) calc(var(--u)*6) rgba(0,0,0,.45)}
.yk-sur-cerceve>svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none}
.yk-sur-cerceve rect{fill:none;stroke-linecap:butt}
.yk-sur-cerceve .iz{stroke:rgba(92,200,255,.3);stroke-width:5;stroke-dasharray:.12 .88}
.yk-sur-cerceve .dolu{stroke:var(--siyan);stroke-width:2.5;stroke-dasharray:0 60;opacity:.85;transition:stroke-dasharray .25s linear,stroke .6s,opacity .6s}
.yk-sur-cerceve .dolu.sicra{transition:stroke .6s,opacity .6s}
.yk-sur-cerceve .bas{stroke:#fff;stroke-width:4.5;stroke-linecap:round;stroke-dasharray:.5 59.5;filter:drop-shadow(0 0 6px var(--siyan)) drop-shadow(0 0 12px var(--siyan));transition:stroke-dashoffset .25s linear,opacity .6s}
.yk-sur-ana.bekle .dolu,.yk-sur-ana.bekle .bas{opacity:0}
.yk-sur-ana.bekle .iz{animation:yk-sur-nefes 3.2s ease-in-out infinite}
.yk-sur-ana.indi .dolu{stroke:var(--iyi);opacity:.9}
.yk-sur-ana.indi .bas{opacity:0}
.yk-sur-dalga{position:absolute;inset:0;border-radius:inherit;border:2px solid var(--siyan);opacity:0;pointer-events:none}
.yk-sur-dalga.vur{animation:yk-sur-dalga 1.5s cubic-bezier(.2,.7,.2,1)}
.yk-sur-dalga.vur.iki{animation-delay:.22s}
.yk-sur-sayac{display:flex;align-items:center;justify-content:center;font-size:calc(var(--u)*21);font-weight:700;line-height:1.08;color:var(--metin);white-space:nowrap;
  transition:color .8s,opacity .8s}
.yk-sur-ana.ucus .yk-sur-sayac{color:#F4FAFF}
.yk-sur-ana.bekle .yk-sur-sayac{color:var(--soluk);opacity:.7}
.yk-sur-ana.indi .yk-sur-sayac{color:var(--iyi)}
.yk-sur-hane{position:relative;display:inline-block;width:.62em;height:1.08em;overflow:hidden;text-align:center}
.yk-sur-ayrac{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;gap:.24em;width:.3em;height:1.08em;opacity:.6}
.yk-sur-ayrac i{display:block;width:.13em;height:.13em;border-radius:50%;background:currentColor}
.yk-sur-ayrac.cizgi{width:.7em}
.yk-sur-ana.ucus .yk-sur-sayac>.yk-sur-ayrac{animation:yk-sur-ikinokta 1s steps(1) infinite}
.yk-sur-rakam{display:block;position:absolute;inset:0}
.yk-sur-rakam.gir{animation:yk-sur-gir .42s cubic-bezier(.2,.85,.25,1) both}
.yk-sur-rakam.cik{animation:yk-sur-cik .42s cubic-bezier(.2,.85,.25,1) both}
.yk-sur-kartlar{display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) minmax(0,1.55fr);grid-template-rows:repeat(2,minmax(0,1fr));gap:calc(var(--u)*1.6);min-height:0}
.yk-sur-kart{position:relative;min-width:0;min-height:0;border-radius:calc(var(--u)*1.8);border:1px solid var(--cizgi);padding:calc(var(--u)*1.2) calc(var(--u)*2.4);overflow:hidden;
  background:linear-gradient(180deg,rgba(17,30,41,.9),rgba(14,23,32,.8));box-shadow:0 calc(var(--u)*1) calc(var(--u)*3) rgba(0,0,0,.35);
  display:flex;flex-direction:column;justify-content:center;gap:calc(var(--u)*.3);transition:opacity .6s,border-color .6s}
.yk-sur-kart::before{content:"";position:absolute;left:10%;right:10%;top:0;height:1px;background:linear-gradient(90deg,transparent,rgba(92,200,255,.55),transparent)}
.yk-sur-kart::after{content:"";position:absolute;left:0;top:22%;bottom:22%;width:3px;border-radius:0 3px 3px 0;background:var(--renk,var(--siyan));box-shadow:0 0 12px var(--renk,var(--siyan));transition:opacity .6s}
.yk-sur-etiket{font-size:calc(var(--u)*1.8);letter-spacing:.1em;color:var(--soluk2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.yk-sur-deger{font-size:calc(var(--u)*5.6);font-weight:700;line-height:1.08;white-space:nowrap;color:var(--metin);transition:color .6s}
.yk-sur-not{font-size:calc(var(--u)*1.9);color:var(--soluk2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-height:1.2em}
.yk-sur-kart.bos{opacity:.5}
.yk-sur-kart.bos .yk-sur-deger{color:var(--soluk)}
.yk-sur-kart.bos::after{opacity:.25}
.yk-sur-kart.parla{animation:yk-sur-parla 1.8s ease-out}
.yk-sur-kalan{grid-column:4;grid-row:1/3;--renk:var(--kehribar);border-color:rgba(242,178,74,.3);align-items:center;text-align:center;gap:calc(var(--u)*.8)}
.yk-sur-kalan::before{background:linear-gradient(90deg,transparent,rgba(242,178,74,.7),transparent)}
.yk-sur-kalan .yk-sur-etiket{font-size:calc(var(--u)*2.3);letter-spacing:.2em}
.yk-sur-kalan .yk-sur-sayac{font-size:calc(var(--u)*12.5);color:var(--kehribar)!important;opacity:1!important;text-shadow:none}
.yk-sur-kalan.bos .yk-sur-sayac{color:var(--soluk)!important}
.yk-sur-kalan .yk-sur-not{font-size:calc(var(--u)*2.2)}
.yk-sur-serit{display:flex;align-items:center;gap:calc(var(--u)*3.4);padding:calc(var(--u)*1.1) calc(var(--u)*2.6);border-radius:calc(var(--u)*1.6);border:1px solid var(--cizgi);
  background:rgba(14,23,32,.7);white-space:nowrap;min-width:0}
.yk-sur-serit>div{display:flex;align-items:baseline;gap:calc(var(--u)*1.2)}
.yk-sur-serit span{font-size:calc(var(--u)*1.8);letter-spacing:.14em;color:var(--soluk2)}
.yk-sur-serit b{font-size:calc(var(--u)*3.2);font-weight:700}
.yk-sur-serit .yk-sur-gorev{flex:1;min-width:0;align-items:center}
.yk-sur-cubuk{flex:1;min-width:0;height:calc(var(--u)*1);border-radius:99px;background:rgba(92,200,255,.12);overflow:hidden}
.yk-sur-cubuk i{display:block;height:100%;width:0;border-radius:99px;background:linear-gradient(90deg,rgba(92,200,255,.5),var(--siyan));box-shadow:0 0 calc(var(--u)*1.2) rgba(92,200,255,.7);
  transition:width .8s cubic-bezier(.2,.8,.2,1)}
.yk-sur .yok{color:var(--soluk)}
@keyframes yk-sur-gir{from{transform:translateY(62%);opacity:0;filter:blur(3px)}to{transform:none;opacity:1;filter:none}}
@keyframes yk-sur-cik{from{transform:none;opacity:1}to{transform:translateY(-62%);opacity:0;filter:blur(3px)}}
@keyframes yk-sur-ikinokta{0%{opacity:.75}50%{opacity:.3}}
@keyframes yk-sur-nefes{50%{opacity:.4}}
@keyframes yk-sur-dalga{0%{opacity:.95;transform:scale(1)}100%{opacity:0;transform:scale(1.09,1.38)}}
@keyframes yk-sur-parla{0%{box-shadow:0 0 0 2px var(--renk,var(--siyan)),0 0 calc(var(--u)*6) var(--renk,var(--siyan));border-color:var(--renk,var(--siyan))}
  100%{box-shadow:0 calc(var(--u)*1) calc(var(--u)*3) rgba(0,0,0,.35);border-color:var(--cizgi)}}
@media (prefers-reduced-motion:reduce){.yk-sur *{animation:none!important;transition:none!important}}
`;

/* ---- hesap (görev ekranındakiyle aynı mantık; iki dosya birbirini içe almaz) ---- */
const derece = v => { v = Number(v) || 0; return Math.abs(v) > 180 ? v / 1e7 : v; };
function haversine(a, b) {
  const R = 6371000, r = Math.PI / 180, dLat = (b[0] - a[0]) * r, dLon = (b[1] - a[1]) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}
const poz = v => { v = Number(v); return Number.isFinite(v) && v > 0 ? v : 0; };
// Görev öğeleri → [{seq, nav, bacak (önceki navigasyon noktasından m), bekle (sn)}]
function bacaklar(items, d) {
  const sirali = (items || []).slice().sort((a, b) => (a.seq || 0) - (b.seq || 0)), cikti = [];
  // Köprü ev kaydını (drondaki sıra 0) listeye koymaz ve yeniden numaralar: items[i].seq = i, drondaki sıra = seq + 1.
  const ev = d && (d.home_lat || d.home_lon) ? [Number(d.home_lat), Number(d.home_lon)] : null;
  let onceki = ev;
  for (let i = 0; i < sirali.length; i++) {
    const it = sirali[i], cmd = Number(it.command), seq = (Number.isFinite(Number(it.seq)) ? Number(it.seq) : i) + 1, lat = derece(it.x), lon = derece(it.y), konumlu = !!(lat || lon);
    const a = { seq, nav: NAV.has(cmd), bacak: 0, bekle: 0 };
    if (a.nav) {
      const konum = cmd === 20 ? (ev || onceki) : (konumlu ? [lat, lon] : onceki);
      if (konum && onceki) a.bacak = haversine(onceki, konum);
      if (konum) onceki = konum;
      if (cmd === 19) a.bekle = poz(it.param1);
    } else if (cmd === 93) a.bekle = poz(it.param1);
    cikti.push(a);
  }
  cikti.evVar = !!ev;
  return cikti;
}
// Kalan süre (sn) = (sıradaki noktaya mesafe + sonraki bacaklar) / yer hızı + kalan bekleme süreleri
function kalanSure(adimlar, d, hiz) {
  if (!(hiz >= HIZ_ESIK)) return null;
  const seq = Number(d.mission_seq) || 0, wp = d.wp_dist === null || d.wp_dist === undefined ? null : Math.max(0, Number(d.wp_dist) || 0);
  let m = 0, bekle = 0, etkinNav = false;
  for (const a of adimlar) {
    if (a.nav && (seq <= 0 || a.seq > seq)) m += a.bacak;
    if (a.seq === seq && a.nav) etkinNav = true;
    if (a.seq >= seq) bekle += a.bekle;
  }
  if (seq > 0 && etkinNav && wp !== null) m += wp;
  return m / hiz + bekle;
}

function el(etiket, sinif, metin) { const e = document.createElement(etiket); if (sinif) e.className = sinif; if (metin !== undefined) e.textContent = metin; return e; }
function ayracYap(ch) { const h = el('span', 'yk-sur-ayrac'); if (ch === ':') h.append(el('i'), el('i')); else { h.classList.add('cizgi'); h.textContent = ch; } return h; }
function haneYap(ch) { const h = el('span', 'yk-sur-hane'); h.appendChild(el('span', 'yk-sur-rakam', ch)); return h; }
function yaz(e, metin) { if (e._m !== metin) { e._m = metin; e.textContent = metin; } }

// Hane hane kayan sayaç: yalnız değişen rakam yukarı kayarak çıkar, yenisi alttan girer.
function sayacKur(kap, hareketli) {
  let haneler = [], onceki = null;
  return function (metin) {
    if (metin === onceki) return; onceki = metin;
    if (metin.length !== haneler.length) {
      kap.textContent = ''; haneler = [];
      for (const ch of metin) {
        const rakam = /\d/.test(ch), h = rakam ? haneYap(ch) : ayracYap(ch);
        kap.appendChild(h); haneler.push({ h, ch, rakam });
      }
      return;
    }
    for (let i = 0; i < metin.length; i++) {
      const o = haneler[i], ch = metin[i];
      if (o.ch === ch) continue;
      const rakam = /\d/.test(ch);
      if (rakam !== o.rakam || !rakam) { const h = rakam ? haneYap(ch) : ayracYap(ch); o.h.replaceWith(h); o.h = h; o.ch = ch; o.rakam = rakam; continue; }
      o.ch = ch;
      const eski = Array.from(o.h.children);
      if (!hareketli()) { o.h.textContent = ''; o.h.appendChild(el('span', 'yk-sur-rakam', ch)); continue; }
      for (let k = 0; k < eski.length - 1; k++) eski[k].remove();
      const sonEski = eski[eski.length - 1];
      if (sonEski) { sonEski.className = 'yk-sur-rakam cik'; setTimeout(() => sonEski.remove(), 440); }
      o.h.appendChild(el('span', 'yk-sur-rakam gir', ch));
    }
  };
}

export function init(kok, ctx) {
  ctx.css(CSS);
  const fmt = ctx.fmt;
  const azHareket = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const hareketli = () => !azHareket && !document.hidden;

  /* --- iskelet --- */
  const ana = el('div', 'yk-sur');
  const ust = el('section', 'yk-sur-ana bekle'), bas = el('div', 'yk-sur-bas'), anaEtiket = el('b', '', 'KALKIŞ BEKLENİYOR'), rozet = el('span', 'yk-sur-rozet', 'BEKLEMEDE');
  bas.append(anaEtiket, rozet);
  const cerceve = el('div', 'yk-sur-cerceve'), dalga1 = el('div', 'yk-sur-dalga'), dalga2 = el('div', 'yk-sur-dalga iki');
  const NS = 'http://www.w3.org/2000/svg', cizim = document.createElementNS(NS, 'svg');
  const dik = sinif => { const r = document.createElementNS(NS, 'rect'); r.setAttribute('class', sinif); r.setAttribute('pathLength', '60'); cizim.appendChild(r); return r; };
  const rIz = dik('iz'), rDolu = dik('dolu'), rBas = dik('bas');
  const anaSayacKap = el('div', 'yk-sur-sayac'), anaSayac = sayacKur(anaSayacKap, hareketli);
  cerceve.append(dalga1, dalga2, cizim, anaSayacKap);
  ust.append(bas, cerceve);
  function cerceveOlc() {   // saniye halkası çerçevenin kenarını izler (yuvarlak köşeli dikdörtgen)
    const w = cerceve.clientWidth, h = cerceve.clientHeight; if (!w || !h) return;
    for (const r of [rIz, rDolu, rBas]) { r.setAttribute('x', 1.5); r.setAttribute('y', 1.5); r.setAttribute('width', Math.max(0, w - 3)); r.setAttribute('height', Math.max(0, h - 3)); r.setAttribute('rx', Math.max(0, h / 2 - 1.5)); }
  }
  if (window.ResizeObserver) new ResizeObserver(cerceveOlc).observe(cerceve);
  window.addEventListener('resize', cerceveOlc);

  const kartlar = el('section', 'yk-sur-kartlar');
  function kart(etiket, renk) {
    const k = el('div', 'yk-sur-kart bos'), d = el('div', 'yk-sur-deger', '—'), n = el('div', 'yk-sur-not');
    if (renk) k.style.setProperty('--renk', renk);
    k.append(el('div', 'yk-sur-etiket', etiket), d, n); kartlar.appendChild(k);
    return { k, d, n, yaz(deger, not) { yaz(d, deger === null ? '—' : deger); k.classList.toggle('bos', deger === null); if (not !== undefined) yaz(n, not); } };
  }
  const kBaslama = kart('BAŞLAMA SAATİ', 'var(--kehribar)'), kYukselme = kart('YERDEN YÜKSELME SAATİ', 'var(--siyan)'), kInis = kart('İNİŞ SAATİ', 'var(--iyi)');
  const kMotor = kart('MOTOR ÇALIŞMA SÜRESİ', 'var(--kehribar)'), kBag = kart('BAĞLANTI SÜRESİ', 'var(--dron)'), kBitis = kart('TAHMİNİ BİTİŞ SAATİ', 'var(--kehribar)');
  const kKalan = el('div', 'yk-sur-kart yk-sur-kalan bos'), kalanKap = el('div', 'yk-sur-sayac'), kalanSayac = sayacKur(kalanKap, hareketli), kalanNot = el('div', 'yk-sur-not');
  kKalan.append(el('div', 'yk-sur-etiket', 'GÖREV BİTİŞİNE KALAN'), kalanKap, kalanNot); kartlar.appendChild(kKalan);

  const serit = el('section', 'yk-sur-serit');
  const olcu = etiket => { const k = el('div'), b = el('b', '', '—'); k.append(el('span', '', etiket), b); serit.appendChild(k); return b; };
  const sMesafe = olcu('KAT EDİLEN MESAFE'), sIrtifa = olcu('AZAMİ İRTİFA');
  const sGorevKap = el('div', 'yk-sur-gorev'), cubuk = el('div', 'yk-sur-cubuk'), cubukDolu = el('i'), sAdim = el('b', '', '—');
  cubuk.appendChild(cubukDolu); sGorevKap.append(el('span', '', 'GÖREV İLERLEMESİ'), cubuk, sAdim); serit.appendChild(sGorevKap);
  ana.append(ust, kartlar, serit); kok.appendChild(ana);

  /* --- durum --- */
  let adimlar = null, hizO = null, bitis = null, kalanNeden = 'görev okunmadı';
  let onceki = null;   // {armed_at, takeoff_at, land_at} — geçiş vurguları için
  let sonSn = -1, sonDurum = '';

  function vurgu(renk, ...ks) {   // durum geçişi: halka dalgası + kart parlaması
    if (azHareket) return;
    for (const d of [dalga1, dalga2]) { d.style.borderColor = renk; d.classList.remove('vur'); void d.offsetWidth; d.classList.add('vur'); }
    for (const k of ks) { k.k.classList.remove('parla'); void k.k.offsetWidth; k.k.classList.add('parla'); }
  }
  function gorevKur() { adimlar = ctx.mission ? bacaklar(ctx.mission.items, ctx.d) : null; bitis = null; }

  function durumIsle() {
    const s = ctx.s, d = ctx.d, f = s && s.flight, canli = !!(s && s.online && s.telemetry && d);
    const simdiki = { armed_at: f && f.armed_at || null, takeoff_at: f && f.takeoff_at || null, land_at: f && f.land_at || null };
    if (onceki) {
      if (simdiki.land_at && !onceki.land_at) vurgu('var(--iyi)', kInis);
      else if (simdiki.takeoff_at && !onceki.takeoff_at) vurgu('var(--siyan)', kYukselme);
      else if (simdiki.armed_at && !onceki.armed_at) vurgu('var(--kehribar)', kBaslama, kMotor);
    }
    if (s) onceki = simdiki;
    // görev bitişine kalan: yumuşatılmış tahmini bitiş anı (tik bundan geri sayar)
    if (!canli) { hizO = null; bitis = null; kalanNeden = s && s.online ? 'telemetri yok' : 'dron çevrimdışı'; return; }
    const gs = Math.max(0, Number(d.groundspeed) || 0);
    hizO = hizO === null ? gs : hizO + (gs - hizO) * 0.2;
    if (adimlar && !adimlar.evVar && (d.home_lat || d.home_lon)) gorevKur();   // ev konumu sonradan geldi: ilk bacağı hesapla
    if (!adimlar) { bitis = null; kalanNeden = 'görev okunmadı'; return; }
    if (simdiki.land_at) { bitis = null; kalanNeden = 'iniş yapıldı'; return; }
    if (!simdiki.takeoff_at && !d.armed) { bitis = null; kalanNeden = 'kalkış bekleniyor'; return; }
    const k = kalanSure(adimlar, d, hizO);
    if (k === null) { bitis = null; kalanNeden = 'yer hızı çok düşük'; return; }
    const yeni = ctx.now() + k;
    bitis = (bitis === null || Math.abs(yeni - bitis) > 20) ? yeni : bitis + (yeni - bitis) * 0.15;
    kalanNeden = '';
  }

  function ciz() {
    const s = ctx.s, d = ctx.d, f = s && s.flight, simdi = ctx.now(), canli = !!(s && s.online && s.telemetry && d);
    const armAt = f && f.armed_at || null, kalkAt = f && f.takeoff_at || null, inAt = f && f.land_at || null;
    // ana sayaç
    const durum = kalkAt ? (inAt ? 'indi' : 'ucus') : (canli && d.armed ? 'arm' : 'bekle');
    if (durum !== sonDurum) {
      sonDurum = durum;
      ust.className = 'yk-sur-ana ' + (durum === 'arm' ? 'bekle arm' : durum);
      anaEtiket.textContent = kalkAt ? 'KALKIŞTAN BERİ' : 'KALKIŞ BEKLENİYOR';
      rozet.textContent = { indi: 'İNDİ', ucus: 'UÇUŞTA', arm: 'ARM EDİLDİ', bekle: 'BEKLEMEDE' }[durum];
      cerceveOlc();
    }
    const gecen = kalkAt ? Math.max(0, (inAt || simdi) - kalkAt) : 0;
    anaSayac(fmt.sure(gecen));
    if (durum === 'indi') { rDolu.style.strokeDasharray = '60 0'; }
    else if (durum === 'ucus') {
      const sn = gecen % 60;
      rDolu.classList.toggle('sicra', sn < sonSn); sonSn = sn;
      rDolu.style.strokeDasharray = sn.toFixed(3) + ' 60';
      rBas.style.strokeDashoffset = (-(gecen - 0.25)).toFixed(3);
    } else rDolu.style.strokeDasharray = '0 60';
    // kartlar
    kBaslama.yaz(armAt ? fmt.saat(armAt) : null, armAt ? 'motorlar ARM edildi' : 'ARM bekleniyor');
    kYukselme.yaz(kalkAt ? fmt.saat(kalkAt) : null, kalkAt && armAt && kalkAt >= armAt ? "ARM'dan " + fmt.sure(kalkAt - armAt) + ' sonra' : (kalkAt ? '' : 'kalkış bekleniyor'));
    kInis.yaz(inAt ? fmt.saat(inAt) : null, inAt ? 'uçuş tamamlandı' : (kalkAt ? 'uçuş sürüyor' : ''));
    let motor = null;
    if (armAt) motor = canli && d.armed ? simdi - armAt : (d && d.flight_s ? Number(d.flight_s) : (inAt ? inAt - armAt : null));
    else if (canli && d.armed && d.flight_s) motor = Number(d.flight_s);
    kMotor.yaz(motor === null ? null : fmt.sure(motor), canli && d.armed ? 'motorlar çalışıyor' : (motor === null ? '' : 'motorlar durdu'));
    const bagli = s && s.online && s.connected_at;
    kBag.yaz(bagli ? fmt.sure(simdi - s.connected_at) : null, bagli ? fmt.saat(s.connected_at) + "'den beri" : 'dron çevrimdışı');
    const kalan = bitis === null ? null : Math.max(0, bitis - simdi);
    kalanSayac(kalan === null ? '—' : fmt.sure(kalan));
    kKalan.classList.toggle('bos', kalan === null);
    yaz(kalanNot, kalan === null ? kalanNeden : 'anlık yer hızına göre tahmin');
    kBitis.yaz(kalan === null ? null : fmt.saat(Math.round(bitis)), kalan === null ? kalanNeden : 'tahmini iniş / görev sonu');
    // şerit
    const ms = d && d.dist_m !== null && d.dist_m !== undefined ? fmt.mesafe(Number(d.dist_m)) : '—';
    yaz(sMesafe, ms); sMesafe.classList.toggle('yok', ms === '—');
    const ir = f && f.max_alt !== null && f.max_alt !== undefined ? fmt.sayi(f.max_alt) + ' m' : '—';
    yaz(sIrtifa, ir); sIrtifa.classList.toggle('yok', ir === '—');
    const adet = (d ? Number(d.mission_count) || 0 : 0) || (ctx.mission && ctx.mission.items ? ctx.mission.items.length + 1 : 0), seq = d ? Number(d.mission_seq) || 0 : 0, top = Math.max(0, adet - 1);   // 0. öğe ev kaydıdır
    yaz(sAdim, canli && top > 0 ? Math.min(seq, top) + ' / ' + top : '—'); sAdim.classList.toggle('yok', !(canli && top > 0));
    cubukDolu.style.width = canli && top > 0 ? (Math.min(1, seq / top) * 100).toFixed(1) + '%' : '0';
  }

  ctx.on('mission', () => { gorevKur(); durumIsle(); ciz(); });
  ctx.on('state', () => { durumIsle(); if (!document.hidden) ciz(); });
  ctx.on('conn', bagli => { if (!bagli) { hizO = null; bitis = null; kalanNeden = 'sunucu bağlantısı yok'; ciz(); } });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) ciz(); });
  setInterval(() => { if (!document.hidden) ciz(); }, 250);   // sayaçlar veri paketinden bağımsız, yerel akar
  gorevKur(); durumIsle(); ciz(); cerceveOlc();
}
