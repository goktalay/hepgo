// Yer Kontrol › UÇUŞ GÖSTERGELERİ ekranı (ekran.html?e=gosterge&d=<dron>)
// Altılı analog panel (ufuk, hız, irtifa, yön, tırmanma, gaz) + alt şerit (batarya, GPS, devir, sıradaki nokta) + en altta AĞ TRAFİĞİ çizgi grafiği
// (drondan sunucuya ulaşan MAVLink paketi/sn; bağlantı yokken çizgi ve çerçeve kırmızı).
// Hepsi satır içi SVG; veri ~5 Hz gelir, ibreler requestAnimationFrame ile üstel yumuşatılır.
export const baslik = 'UÇUŞ GÖSTERGELERİ';

const NS = 'http://www.w3.org/2000/svg';
const RAD = Math.PI / 180;
const TAU = 0.16;                       // yumuşatma zaman sabiti (sn)
const R = { siyan: 'var(--siyan)', keh: 'var(--kehribar)', kotu: 'var(--kotu)', iyi: 'var(--iyi)', soluk: 'var(--soluk2)', metin: 'var(--metin)', ak: '#fff' };

// ── küçük yardımcılar ─────────────────────────────────────────────────────────
const sinir = (v, a, b) => Math.min(b, Math.max(a, v));
const say = v => (v === null || v === undefined || v === '' || !Number.isFinite(Number(v))) ? null : Number(v);
const n2 = v => +v.toFixed(2);
const kutup = (r, a, cx = 100, cy = 100) => [n2(cx + r * Math.sin(a * RAD)), n2(cy - r * Math.cos(a * RAD))];   // a: yukarıdan saat yönünde derece
function sv(ad, oz, ust, metin) {
  const o = document.createElementNS(NS, ad);
  for (const k in oz) o.setAttribute(k, oz[k]);
  if (metin !== undefined) o.textContent = metin;
  if (ust) ust.appendChild(o);
  return o;
}
function div(sinif, ust, metin) { const o = document.createElement('div'); o.className = sinif; if (metin) o.textContent = metin; ust.appendChild(o); return o; }
function yay(r, a0, a1, cx, cy) {
  const [x0, y0] = kutup(r, a0, cx, cy), [x1, y1] = kutup(r, a1, cx, cy);
  return `M${x0} ${y0}A${r} ${r} 0 ${Math.abs(a1 - a0) > 180 ? 1 : 0} ${a1 > a0 ? 1 : 0} ${x1} ${y1}`;
}
function cizgi(g, a, r0, r1, sinif, cx, cy) { const [x1, y1] = kutup(r0, a, cx, cy), [x2, y2] = kutup(r1, a, cx, cy); return sv('line', { x1, y1, x2, y2, class: sinif }, g); }
function rakam(g, a, r, metin, boyut, sinif = 'yk-gos-no', cx, cy) {
  const [x, y] = kutup(r, a, cx, cy);
  return sv('text', { x, y: n2(y + boyut * 0.35), 'text-anchor': 'middle', 'font-size': boyut, class: sinif }, g, metin);
}
// Yalnız değişince DOM'a yaz (kare başına gereksiz iş olmasın)
function koy(o, ad, deger) { const k = o._yk || (o._yk = {}); if (k[ad] !== deger) { k[ad] = deger; o.setAttribute(ad, deger); } }
function yaz(o, metin) { if (o._m !== metin) { o._m = metin; o.textContent = metin; } }
function boya(o, renk) { if (o._r !== renk) { o._r = renk; o.style.color = renk; } }
function doldur(o, yuzde) { const p = sinir(yuzde || 0, 0, 100).toFixed(1); if (o._p !== p) { o._p = p; o.style.strokeDasharray = p + ' 200'; } }   // pathLength=100 olan yol
function kerteriz(lat1, lon1, lat2, lon2) {
  const f1 = lat1 * RAD, f2 = lat2 * RAD, dl = (lon2 - lon1) * RAD;
  return (Math.atan2(Math.sin(dl) * Math.cos(f2), Math.cos(f1) * Math.sin(f2) - Math.sin(f1) * Math.cos(f2) * Math.cos(dl)) / RAD + 360) % 360;
}
function uzaklik(lat1, lon1, lat2, lon2) {
  const a = Math.sin((lat2 - lat1) * RAD / 2) ** 2 + Math.cos(lat1 * RAD) * Math.cos(lat2 * RAD) * Math.sin((lon2 - lon1) * RAD / 2) ** 2;
  return 12742000 * Math.asin(Math.sqrt(a));
}

const CSS = `
.yk-gos{position:absolute;inset:0;display:grid;grid-template-rows:minmax(0,1fr) minmax(0,18%) minmax(0,15%);gap:clamp(5px,1.1vmin,14px);padding:clamp(6px,1.3vmin,16px);overflow:hidden;font-variant-numeric:tabular-nums}
.yk-gos-izgara{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));gap:inherit;min-height:0}
.yk-gos-serit{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:inherit;min-height:0}
.yk-gos-kart{position:relative;min-width:0;min-height:0;overflow:hidden;border-radius:clamp(8px,1.5vmin,18px);border:1px solid var(--cizgi);
  background:radial-gradient(120% 90% at 50% 0%,rgba(92,200,255,.055),transparent 60%),linear-gradient(165deg,rgba(17,30,41,.82),rgba(6,11,16,.82));
  box-shadow:inset 0 1px 0 rgba(255,255,255,.06),inset 0 -24px 40px rgba(0,0,0,.28),0 8px 22px rgba(0,0,0,.32)}
.yk-gos-kart::before{content:"";position:absolute;left:12%;right:12%;top:0;height:2px;background:linear-gradient(90deg,transparent,var(--dron),transparent);opacity:.75}
.yk-gos-ic{position:absolute;inset:clamp(4px,.9vmin,11px);transition:opacity .45s,filter .45s}
.yk-gos-ic svg{display:block;width:100%;height:100%;overflow:visible;font-family:inherit}
.yk-gos-bant{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);display:none;padding:.32em .95em;border-radius:999px;white-space:nowrap;
  background:rgba(4,7,12,.9);border:1px solid rgba(255,91,91,.5);color:var(--kotu);font-weight:700;letter-spacing:.16em;font-size:clamp(9px,1.5vmin,15px);box-shadow:0 4px 16px rgba(0,0,0,.5)}
.yk-gos-yok .yk-gos-ic,.yk-gos-bos .yk-gos-ic{opacity:.3;filter:grayscale(.9)}
.yk-gos-yok .yk-gos-bant,.yk-gos-bos .yk-gos-bant{display:block}
.yk-gos text{font-variant-numeric:tabular-nums;fill:var(--metin)}
.yk-gos .yk-gos-bas{font-size:9px;font-weight:700;letter-spacing:.13em}
.yk-gos .yk-gos-et{font-size:6.5px;font-weight:600;letter-spacing:.1em;fill:var(--soluk2)}
.yk-gos .yk-gos-dg{font-weight:700;fill:currentColor;color:#fff;transition:color .3s}
.yk-gos .yk-gos-no{font-weight:600}
.yk-gos .yk-gos-renk{fill:currentColor;transition:color .3s}
.yk-gos-t1{stroke:#e8f0f6;stroke-width:1.6}
.yk-gos-t2{stroke:var(--soluk2);stroke-width:.8}
.yk-gos-halka{fill:none;stroke:currentColor;color:var(--siyan);stroke-width:.7;opacity:.55;transition:color .3s}
.yk-gos-ag{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:stretch;gap:clamp(8px,1.4vmin,20px);padding:clamp(5px,1vmin,12px) clamp(10px,1.6vmin,22px);transition:border-color .3s,background .3s}
.yk-gos-ag.kopuk{border-color:rgba(255,91,91,.6);background:linear-gradient(165deg,rgba(58,14,16,.85),rgba(16,6,8,.85))}
.yk-gos-ag.kopuk::before{background:linear-gradient(90deg,transparent,var(--kotu),transparent)}
.yk-gos-ag-bilgi{display:flex;flex-direction:column;justify-content:center;min-width:clamp(120px,15vw,250px)}
.yk-gos-ag-bilgi small{font-size:clamp(9px,1.25vmin,13px);letter-spacing:.18em;color:var(--soluk2);font-weight:700}
.yk-gos-ag-bilgi b{font-size:clamp(18px,4vmin,44px);font-weight:650;line-height:1.05;color:var(--siyan);white-space:nowrap}
.yk-gos-ag-bilgi b i{font-style:normal;font-size:.4em;color:var(--soluk2);margin-left:.35em;font-weight:500;letter-spacing:.04em}
.yk-gos-ag-bilgi span{font-size:clamp(9px,1.2vmin,13px);color:var(--soluk2);white-space:nowrap}
.yk-gos-ag.kopuk .yk-gos-ag-bilgi b,.yk-gos-ag.kopuk .yk-gos-ag-bilgi small{color:var(--kotu)}
.yk-gos-ag-cizim{position:relative;min-width:0;min-height:0}
.yk-gos-ag-cizim canvas{position:absolute;inset:0;width:100%;height:100%;display:block}
.yk-gos-iz{fill:none;stroke:var(--cizgi2)}
.yk-gos-dolgu{fill:none;stroke:currentColor;color:var(--siyan);stroke-dasharray:0 200;transition:color .3s}
.yk-gos-gecis{transition:stroke-dasharray .3s linear,color .3s}
.yk-gos-ibre{fill:currentColor;color:var(--siyan);stroke:rgba(0,0,0,.55);stroke-width:.5;transition:color .3s}
.yk-gos-pen{fill:#04080d;stroke:var(--cizgi2);stroke-width:.8}
.yk-gos-kay{transition:transform .3s linear}
@media (orientation:portrait){
  .yk-gos{grid-template-rows:minmax(0,1fr) minmax(0,21%) minmax(0,13%)}
  .yk-gos-izgara{grid-template-columns:repeat(2,minmax(0,1fr));grid-template-rows:repeat(3,minmax(0,1fr))}
  .yk-gos-serit{grid-template-columns:repeat(2,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr))}
}`;

// Ortak renk geçişleri (bütün SVG'ler buradan başvurur)
const TANIM = `<defs>
<linearGradient id="yk-gos-kasa" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#55697c"/><stop offset=".45" stop-color="#17232e"/><stop offset="1" stop-color="#04070b"/></linearGradient>
<radialGradient id="yk-gos-yuz" cx=".5" cy=".36" r=".78"><stop offset="0" stop-color="#172532"/><stop offset="1" stop-color="#04080d"/></radialGradient>
<radialGradient id="yk-gos-golge"><stop offset=".8" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".62"/></radialGradient>
<linearGradient id="yk-gos-cam" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".14"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<linearGradient id="yk-gos-gok" gradientUnits="userSpaceOnUse" x1="0" y1="-60" x2="0" y2="100"><stop offset="0" stop-color="#0a2c57"/><stop offset="1" stop-color="#3f9de3"/></linearGradient>
<linearGradient id="yk-gos-yer" gradientUnits="userSpaceOnUse" x1="0" y1="100" x2="0" y2="260"><stop offset="0" stop-color="#8b5d34"/><stop offset="1" stop-color="#2a1a0c"/></linearGradient>
<radialGradient id="yk-gos-gobek" cx=".4" cy=".35" r=".7"><stop offset="0" stop-color="#7c90a3"/><stop offset="1" stop-color="#0b131b"/></radialGradient>
</defs>`;

// ── ortak kadran: kasa, yüz, parlak halka, cam yansıması, köşe yazıları ───────
function kadran(izgara, ad) {
  const kart = div('yk-gos-kart', izgara), ic = div('yk-gos-ic', kart);
  const svg = sv('svg', { viewBox: '-5 -5 210 210', preserveAspectRatio: 'xMidYMid meet' }, ic);
  const tanim = sv('defs', {}, svg);
  sv('circle', { cx: 100, cy: 100, r: 97.5, fill: 'url(#yk-gos-kasa)' }, svg);
  sv('circle', { cx: 100, cy: 100, r: 93, fill: 'url(#yk-gos-yuz)', stroke: '#000', 'stroke-width': 1.2 }, svg);
  sv('circle', { cx: 100, cy: 100, r: 93, fill: 'url(#yk-gos-golge)' }, svg);                    // iç gölge
  const g = sv('g', {}, svg);                                                                   // gösterge içeriği
  sv('ellipse', { cx: 100, cy: 52, rx: 66, ry: 38, fill: 'url(#yk-gos-cam)', 'pointer-events': 'none' }, svg);   // cam yansıması
  const halka = sv('circle', { cx: 100, cy: 100, r: 95.3, class: 'yk-gos-halka' }, svg);
  sv('text', { x: -3, y: 4.5, class: 'yk-gos-bas' }, svg, ad);
  div('yk-gos-bant', kart, 'VERİ YOK');
  return {
    kart, svg, g, tanim, halka,
    ust(metin) { return sv('text', { x: 203, y: 4, 'text-anchor': 'end', class: 'yk-gos-et' }, svg, metin); },   // sağ üst köşe
    alt(sagda, etiket) {                                                                                           // alt köşe: etiket + değer
      const x = sagda ? 203 : -3, c = sagda ? 'end' : 'start';
      sv('text', { x, y: 190.5, 'text-anchor': c, class: 'yk-gos-et' }, svg, etiket);
      const d = sv('text', { x, y: 202, 'text-anchor': c, 'font-size': 10, class: 'yk-gos-dg' }, svg, '—');
      return d;
    },
  };
}
function ibre(g, uc, kuyruk, en, renk) {
  const o = sv('g', {}, sv('g', { transform: 'translate(100 100)' }, g));
  const p = sv('path', { d: `M${-en} ${kuyruk}L${-en * 0.3} ${-uc + 5}L0 ${-uc}L${en * 0.3} ${-uc + 5}L${en} ${kuyruk}Z`, class: 'yk-gos-ibre' }, o);
  if (renk) p.style.color = renk;
  return o;
}
function gobek(g, r = 6.5) { sv('circle', { cx: 100, cy: 100, r, fill: 'url(#yk-gos-gobek)', stroke: '#000', 'stroke-width': .8 }, g); sv('circle', { cx: 100, cy: 100, r: r * .28, fill: '#05090e' }, g); }
function pencere(g, x, y, w, h, boyut) {
  sv('rect', { x, y, width: w, height: h, rx: 3.5, class: 'yk-gos-pen' }, g);
  return sv('text', { x: x + w / 2, y: n2(y + h / 2 + boyut * 0.35), 'text-anchor': 'middle', 'font-size': boyut, class: 'yk-gos-dg' }, g, '—');
}
const don = (o, a) => koy(o, 'transform', `rotate(${a.toFixed(2)})`);

// ── 1) Yapay ufuk ─────────────────────────────────────────────────────────────
function ufukKur(izgara, F) {
  const k = kadran(izgara, 'UFUK'), g = k.g;
  sv('circle', { cx: 100, cy: 100, r: 81 }, sv('clipPath', { id: 'yk-gos-k-ufuk' }, k.tanim));
  sv('circle', { cx: 100, cy: 100, r: 55 }, sv('clipPath', { id: 'yk-gos-k-merdiven' }, k.tanim));
  const kirp = sv('g', { 'clip-path': 'url(#yk-gos-k-ufuk)' }, g);
  const yat = sv('g', {}, kirp);                         // yatışla döner
  const zemin = sv('g', {}, yat);                        // yunuslamayla kayar: gök + yer
  sv('rect', { x: -400, y: -900, width: 1000, height: 1000, fill: 'url(#yk-gos-gok)' }, zemin);
  sv('rect', { x: -400, y: 100, width: 1000, height: 1000, fill: 'url(#yk-gos-yer)' }, zemin);
  sv('line', { x1: -400, x2: 600, y1: 100, y2: 100, stroke: '#fff', 'stroke-width': 1.3 }, zemin);
  const merdiven = sv('g', {}, sv('g', { 'clip-path': 'url(#yk-gos-k-merdiven)' }, yat));   // pitch merdiveni (2 px/°)
  for (let p = -90; p <= 90; p += 5) {
    if (!p) continue;
    const y = 100 - p * 2, on = p % 10 === 0, w = on ? 17 : 8;
    sv('line', { x1: 100 - w, x2: 100 + w, y1: y, y2: y, stroke: '#fff', 'stroke-width': on ? 1.1 : .7, opacity: on ? .95 : .7 }, merdiven);
    if (on) for (const x of [100 - w - 7, 100 + w + 7]) sv('text', { x, y: y + 2.4, 'text-anchor': 'middle', 'font-size': 6.5, class: 'yk-gos-no', style: 'fill:#fff' }, merdiven, String(Math.abs(p)));
  }
  // sabit yatış yayı + gökle dönen işaretçi
  sv('path', { d: yay(81, -60, 60), fill: 'none', stroke: 'rgba(255,255,255,.35)', 'stroke-width': .8 }, kirp);
  for (const a of [-60, -45, -30, -20, -10, 10, 20, 30, 45, 60]) cizgi(kirp, a, 81, Math.abs(a) % 30 === 0 ? 70 : 75, 'yk-gos-t1').style.strokeWidth = Math.abs(a) % 30 === 0 ? 1.5 : 1;
  sv('path', { d: 'M100 72L96 81.5H104Z', fill: '#fff' }, kirp);
  const isaret = sv('path', { d: 'M100 72.5L95.2 63.5H104.8Z', class: 'yk-gos-renk', stroke: 'rgba(0,0,0,.6)', 'stroke-width': .6, style: 'color:#fff' }, yat);
  // sabit uçak simgesi
  for (const [renk, en] of [['#000', 5.2], ['var(--kehribar)', 2.8]]) {
    sv('path', { d: 'M54 100H84V107M146 100H116V107', fill: 'none', stroke: renk, 'stroke-width': en, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, kirp);
    sv('circle', { cx: 100, cy: 100, r: en * .62, fill: renk }, kirp);
  }
  sv('circle', { cx: 100, cy: 100, r: 81, fill: 'none', stroke: '#000', 'stroke-width': 1.6 }, g);
  sv('circle', { cx: 100, cy: 100, r: 78.5, fill: 'none', stroke: 'rgba(0,0,0,.22)', 'stroke-width': 4 }, g);
  const uyari = k.ust('DERECE'), tYat = k.alt(false, 'YATIŞ'), tYun = k.alt(true, 'YUNUSLAMA');
  return {
    kart: k.kart,
    metin(d) {
      const r = say(d.roll), p = say(d.pitch), asiri = r !== null && Math.abs(r) > 45;
      yaz(tYat, r === null ? '—' : (r > 0.5 ? 'SAĞ ' : r < -0.5 ? 'SOL ' : '') + F.sayi(Math.abs(r)) + '°');
      yaz(tYun, p === null ? '—' : (p > 0.5 ? '+' : p < -0.5 ? '−' : '') + F.sayi(Math.abs(p)) + '°');
      boya(tYat, asiri ? R.keh : R.ak); boya(isaret, asiri ? R.keh : R.ak); boya(k.halka, asiri ? R.keh : R.siyan);
      yaz(uyari, asiri ? 'AŞIRI YATIŞ' : 'DERECE'); uyari.style.fill = asiri ? R.keh : '';
    },
    ciz(Y) {
      koy(yat, 'transform', `rotate(${(-Y.yatis.v).toFixed(2)} 100 100)`);
      const t = `translate(0 ${(sinir(Y.yunus.v, -90, 90) * 2).toFixed(2)})`;
      koy(zemin, 'transform', t); koy(merdiven, 'transform', t);
    },
  };
}

// ── 2) Hız ────────────────────────────────────────────────────────────────────
function hizKur(izgara, F) {
  const k = kadran(izgara, 'HIZ'), g = k.g;
  let azami = 25;
  sv('path', { d: yay(90.5, -135, 135), class: 'yk-gos-iz', 'stroke-width': 3 }, g);
  const dolgu = sv('path', { d: yay(90.5, -135, 135), pathLength: 100, class: 'yk-gos-dolgu', 'stroke-width': 3 }, g);
  const olcek = sv('g', {}, g);
  const deger = pencere(g, 72, 135, 56, 24, 16);
  sv('text', { x: 100, y: 170, 'text-anchor': 'middle', class: 'yk-gos-et' }, g, 'm/sn');
  const ib = ibre(g, 80, 16, 2.8); gobek(g);
  const kaynak = k.ust('YER HIZI'), tYer = k.alt(false, 'YER HIZI'), tHava = k.alt(true, 'HAVA HIZI');
  function olcekCiz(tip) {
    azami = tip === 'plane' ? 40 : 25;
    olcek.textContent = '';
    for (let i = 0; i <= azami; i++) {
      const a = -135 + 270 * i / azami, ana = i % 5 === 0;
      cizgi(olcek, a, 87, ana ? 77.5 : 82.5, ana ? 'yk-gos-t1' : 'yk-gos-t2');
      if (ana) rakam(olcek, a, 66.5, String(i), 10.5);
    }
  }
  olcekCiz('copter');
  return {
    kart: k.kart, olcekCiz,
    // airspeed yoksa / 0 ise yer hızı gösterilir
    sec(d) { const h = say(d.airspeed), y = say(d.groundspeed); return h !== null && h > 0 ? h : y; },
    metin(d) {
      const h = say(d.airspeed), y = say(d.groundspeed), hava = h !== null && h > 0, v = hava ? h : y;
      yaz(deger, v === null ? '—' : F.sayi(v, 1));
      yaz(kaynak, hava ? 'HAVA HIZI' : 'YER HIZI');
      yaz(tYer, y === null ? '—' : F.sayi(y, 1)); yaz(tHava, hava ? F.sayi(h, 1) : '—');
      boya(deger, v !== null && v > azami ? R.keh : R.ak);
    },
    ciz(Y) { const o = sinir(Y.hiz.v / azami, 0, 1); don(ib, -135 + 270 * o); doldur(dolgu, o * 100); },
  };
}

// ── 3) Altimetre: uzun ibre 100 m/tur, kısa ibre 1000 m/tur + sayısal tambur ──
function irtifaKur(izgara, F) {
  const k = kadran(izgara, 'İRTİFA'), g = k.g;
  for (let i = 0; i < 50; i++) cizgi(g, i * 7.2, 88, i % 5 === 0 ? 78 : 83.5, i % 5 === 0 ? 'yk-gos-t1' : 'yk-gos-t2');
  for (let i = 0; i < 10; i++) rakam(g, i * 36, 67, String(i), 12.5);
  sv('text', { x: 100, y: 62, 'text-anchor': 'middle', class: 'yk-gos-et' }, g, '×10 m');
  // tambur: onlar basamağına kadar sabit yazı, birler basamağı dönen şerit
  const X = 64, YY = 123, W = 72, H = 22, ADIM = 21;
  sv('rect', { x: X, y: YY, width: W, height: H, rx: 3.5, class: 'yk-gos-pen' }, g);
  sv('rect', { x: X + 58.3, y: YY + .8, width: 12.9, height: H - 1.6, rx: 2.5, fill: '#0e1c29' }, g);
  sv('rect', { x: X, y: YY, width: W, height: H, rx: 3.5 }, sv('clipPath', { id: 'yk-gos-k-tambur' }, k.tanim));
  const sabit = sv('text', { x: X + 58.6, y: YY + 16.4, 'text-anchor': 'end', 'font-size': 15.5, class: 'yk-gos-dg' }, g, '');
  const serit = sv('g', {}, sv('g', { 'clip-path': 'url(#yk-gos-k-tambur)' }, g));
  for (let i = -1; i <= 11; i++) sv('text', { x: X + 64.8, y: YY + 16.4 - i * ADIM, 'text-anchor': 'middle', 'font-size': 15.5, class: 'yk-gos-dg' }, serit, String((i + 10) % 10));
  sv('text', { x: X + W + 3, y: YY + 15.5, class: 'yk-gos-et' }, g, 'm');
  const kisa = ibre(g, 50, 12, 4.6, '#dce7f0'), uzun = ibre(g, 82, 18, 2.6); gobek(g);
  k.ust('EVE GÖRE · m');
  const tAzami = k.alt(false, 'AZAMİ'), tAmsl = k.alt(true, 'AMSL');
  return {
    kart: k.kart,
    metin(d, s) {
      const a = say(d.alt), m = s.flight ? say(s.flight.max_alt) : null;
      yaz(tAmsl, a === null ? '—' : F.sayi(a) + ' m'); yaz(tAzami, m === null ? '—' : F.sayi(m) + ' m');
    },
    ciz(Y) {
      const v = Y.irtifa.v, m = Math.abs(v), tam = Math.floor(m), kesir = m - tam;
      don(uzun, (v % 100) * 3.6); don(kisa, (v % 1000) * 0.36);
      const u = tam % 10 + (kesir > .7 ? (kesir - .7) / .3 : 0);          // basamak yalnız son %30'da döner (durağanken okunaklı kalsın)
      koy(serit, 'transform', `translate(0 ${(u * ADIM).toFixed(2)})`);
      const onlar = Math.floor(tam / 10);
      yaz(sabit, (v < -0.5 ? '−' : '') + (onlar ? String(onlar) : ''));
    },
  };
}

// ── 4) Pusula / HSI ───────────────────────────────────────────────────────────
function yonKur(izgara, F) {
  const k = kadran(izgara, 'YÖN'), g = k.g;
  const gul = sv('g', {}, sv('g', { transform: 'translate(100 100)' }, g));
  const HARF = { 0: 'K', 90: 'D', 180: 'G', 270: 'B' };
  for (let a = 0; a < 360; a += 5) {
    const ana = a % 30 === 0;
    cizgi(gul, a, 89, ana ? 79 : a % 10 === 0 ? 82.5 : 85.5, ana || a % 10 === 0 ? 'yk-gos-t1' : 'yk-gos-t2', 0, 0).style.strokeWidth = ana ? 1.6 : 1;
    if (!ana) continue;
    const harf = HARF[a], t = sv('text', { x: 0, y: harf ? -62.5 : -65.5, 'text-anchor': 'middle', 'font-size': harf ? 14 : 9, class: harf ? 'yk-gos-dg' : 'yk-gos-no', transform: `rotate(${a})` }, gul, harf || String(a / 10));
    if (a === 0) t.style.color = 'var(--siyan)';
  }
  // ev yönü işaretçisi (gülle birlikte değil, kendi kerterizine göre döner)
  const ev = sv('g', { visibility: 'hidden' }, sv('g', { transform: 'translate(100 100)' }, g));
  sv('path', { d: 'M0 -58L6.5 -52V-45H-6.5V-52Z', fill: 'var(--iyi)', stroke: '#03130a', 'stroke-width': .8, 'stroke-linejoin': 'round' }, ev);
  sv('rect', { x: -1.6, y: -49.5, width: 3.2, height: 4.5, fill: '#03130a' }, ev);
  sv('path', { d: 'M100 78L103.2 91L117 100V103.4L103.2 99.6L102.2 110L106.5 113.2V115.6L100 113.8L93.5 115.6V113.2L97.8 110L96.8 99.6L83 103.4V100L96.8 91Z', fill: 'var(--dron)', stroke: '#fff', 'stroke-width': .7, 'stroke-linejoin': 'round' }, g);
  const deger = pencere(g, 77, 122, 46, 20, 14);
  ev.parentNode.parentNode.appendChild(ev.parentNode);                      // ev işareti pencerenin üstünde kalsın
  sv('path', { d: 'M100 14.5L94.2 3.5H105.8Z', fill: 'var(--kehribar)', stroke: '#000', 'stroke-width': .7 }, g);   // sabit üst işaret
  for (const a of [90, 180, 270]) cizgi(g, a, 92.5, 89.5, 'yk-gos-t1');
  const tAna = k.ust('—'), tUzak = k.alt(false, 'EVE UZAKLIK'), tEv = k.alt(true, 'EV YÖNÜ');
  const ANA = ['KUZEY', 'KUZEYDOĞU', 'DOĞU', 'GÜNEYDOĞU', 'GÜNEY', 'GÜNEYBATI', 'BATI', 'KUZEYBATI'];
  return {
    kart: k.kart,
    // ev kerterizi (°) ya da null
    ev(d) {
      const a = say(d.lat), b = say(d.lon), c = say(d.home_lat), e = say(d.home_lon);
      if (a === null || b === null || c === null || e === null || (!c && !e) || (!a && !b)) return null;
      const m = uzaklik(a, b, c, e);
      return { m, aci: m < 2 ? null : kerteriz(a, b, c, e) };
    },
    metin(d, s, evB) {
      const h = say(d.hdg);
      yaz(deger, h === null ? '—' : String(Math.round(h) % 360).padStart(3, '0') + '°');
      yaz(tAna, h === null ? '—' : ANA[Math.round(((h % 360) + 360) % 360 / 45) % 8]);
      yaz(tUzak, evB ? F.mesafe(evB.m) : '—');
      yaz(tEv, evB && evB.aci !== null ? String(Math.round(evB.aci) % 360).padStart(3, '0') + '°' : '—');
      koy(ev, 'visibility', evB && evB.aci !== null ? 'visible' : 'hidden');
    },
    ciz(Y) { don(gul, -Y.yon.v); don(ev, Y.ev.v - Y.yon.v); },
  };
}

// ── 5) Varyometre (±10 m/sn; sıfır solda, yukarı saat yönünde) ────────────────
function tirmanmaKur(izgara, F) {
  const k = kadran(izgara, 'TIRMANMA'), g = k.g;
  sv('path', { d: yay(90.5, -240, 60), class: 'yk-gos-iz', 'stroke-width': 3 }, g);
  const yukari = sv('path', { d: yay(90.5, -90, 60), pathLength: 100, class: 'yk-gos-dolgu', 'stroke-width': 3, style: 'color:var(--iyi)' }, g);
  const asagi = sv('path', { d: yay(90.5, -90, -240), pathLength: 100, class: 'yk-gos-dolgu', 'stroke-width': 3, style: 'color:var(--kehribar)' }, g);
  for (let v = -10; v <= 10; v++) {
    const a = -90 + v * 15, ana = v % 2 === 0;
    cizgi(g, a, 87, ana ? 77.5 : 82.5, ana ? 'yk-gos-t1' : 'yk-gos-t2');
    if (ana) rakam(g, a, 66.5, String(Math.abs(v)), v ? 10.5 : 12);
  }
  sv('path', { d: 'M58 80L62.5 72L67 80Z', fill: 'var(--iyi)' }, g);
  sv('path', { d: 'M58 120L62.5 128L67 120Z', fill: 'var(--kehribar)' }, g);
  const deger = pencere(g, 111, 89, 50, 22, 14);
  const ib = ibre(g, 80, 16, 2.8); gobek(g);
  k.ust('m/sn');
  const tDurum = k.alt(true, 'DURUM'), tDikey = k.alt(false, 'DİKEY HIZ');
  return {
    kart: k.kart,
    metin(d) {
      const v = say(d.climb), z = say(d.vz);
      yaz(deger, v === null ? '—' : (v > 0.05 ? '+' : v < -0.05 ? '−' : '') + F.sayi(Math.abs(v), 1));
      boya(deger, v === null || Math.abs(v) < 0.3 ? R.ak : v > 0 ? R.iyi : R.keh);
      yaz(tDurum, v === null ? '—' : v > 0.3 ? 'TIRMANIYOR' : v < -0.3 ? 'ALÇALIYOR' : 'DÜZ');
      boya(tDurum, v === null || Math.abs(v) <= 0.3 ? R.ak : v > 0 ? R.iyi : R.keh);
      yaz(tDikey, z === null ? '—' : F.sayi(-z, 1));      // vz aşağı artı (NED) → yukarı artı göster
    },
    ciz(Y) {
      const v = sinir(Y.dikey.v, -10, 10);
      don(ib, -90 + v * 15); doldur(yukari, v > 0 ? v * 10 : 0); doldur(asagi, v < 0 ? -v * 10 : 0);
    },
  };
}

// ── 6) Gaz kolu ───────────────────────────────────────────────────────────────
function gazKur(izgara, F) {
  const k = kadran(izgara, 'GAZ'), g = k.g;
  sv('path', { d: yay(81, -135, 135), class: 'yk-gos-iz', 'stroke-width': 11, opacity: .7 }, g);
  const dolgu = sv('path', { d: yay(81, -135, 135), pathLength: 100, class: 'yk-gos-dolgu', 'stroke-width': 11 }, g);
  for (let i = 0; i <= 10; i++) {
    const a = -135 + 27 * i;
    cizgi(g, a, 72.5, i % 2 ? 69.5 : 67, i % 2 ? 'yk-gos-t2' : 'yk-gos-t1');
    if (i % 2 === 0) rakam(g, a, 58.5, String(i * 10), 8.5, 'yk-gos-no');
  }
  const uc = sv('g', {}, sv('g', { transform: 'translate(100 100)' }, g));
  sv('path', { d: 'M-1.6 -73H1.6V-89H-1.6Z', fill: '#fff', stroke: 'rgba(0,0,0,.6)', 'stroke-width': .5 }, uc);
  const deger = sv('text', { x: 100, y: 110, 'text-anchor': 'middle', 'font-size': 32, class: 'yk-gos-dg' }, g, '—');
  sv('text', { x: 100, y: 125, 'text-anchor': 'middle', 'font-size': 10, class: 'yk-gos-no', style: 'fill:var(--soluk2)' }, g, '%');
  sv('text', { x: 100, y: 161, 'text-anchor': 'middle', class: 'yk-gos-et' }, g, 'GAZ KOLU');
  k.ust('YÜZDE');
  const tMotor = k.alt(true, 'MOTOR'), tAkim = k.alt(false, 'AKIM');
  return {
    kart: k.kart,
    metin(d) {
      const v = say(d.throttle), c = say(d.curr);
      yaz(deger, v === null ? '—' : F.sayi(sinir(v, 0, 100)));
      boya(dolgu, v !== null && v >= 90 ? R.keh : R.siyan);
      yaz(tMotor, d.armed ? 'ARM' : 'DISARM'); boya(tMotor, d.armed ? R.keh : R.soluk);
      yaz(tAkim, c === null ? '—' : F.sayi(c, 1) + ' A');
    },
    ciz(Y) { const o = sinir(Y.gaz.v, 0, 100) / 100; don(uc, -135 + 270 * o); doldur(dolgu, o * 100); },
  };
}

// ── alt şerit kartları ────────────────────────────────────────────────────────
function seritKart(serit, ad) {
  const kart = div('yk-gos-kart', serit), ic = div('yk-gos-ic', kart);
  const svg = sv('svg', { viewBox: '0 0 300 96', preserveAspectRatio: 'xMidYMid meet' }, ic);
  sv('text', { x: 6, y: 14, class: 'yk-gos-bas' }, svg, ad);
  const sag = sv('text', { x: 294, y: 14, 'text-anchor': 'end', 'font-size': 9, class: 'yk-gos-dg' }, svg, '');
  div('yk-gos-bant', kart, 'VERİ YOK');
  return { kart, svg, sag };
}
function kucukYay(svg, cx, cy, r, en, etiket) {
  sv('path', { d: yay(r, -125, 125, cx, cy), class: 'yk-gos-iz', 'stroke-width': en, 'stroke-linecap': 'round' }, svg);
  const dolgu = sv('path', { d: yay(r, -125, 125, cx, cy), pathLength: 100, class: 'yk-gos-dolgu yk-gos-gecis', 'stroke-width': en }, svg);
  const deger = sv('text', { x: cx, y: cy + 5, 'text-anchor': 'middle', 'font-size': r * .52, class: 'yk-gos-dg' }, svg, '—');
  sv('text', { x: cx, y: cy + r * .95, 'text-anchor': 'middle', class: 'yk-gos-et' }, svg, etiket);
  return { dolgu, deger };
}
function cubuk(svg, x, y, w, en, etiket) {
  sv('text', { x, y: y - en / 2 - 4, class: 'yk-gos-et' }, svg, etiket);
  const deger = sv('text', { x: x + w, y: y - en / 2 - 3.5, 'text-anchor': 'end', 'font-size': 11, class: 'yk-gos-dg' }, svg, '—');
  sv('path', { d: `M${x} ${y}H${x + w}`, class: 'yk-gos-iz', 'stroke-width': en }, svg);
  const dolgu = sv('path', { d: `M${x} ${y}H${x + w}`, pathLength: 100, class: 'yk-gos-dolgu yk-gos-gecis', 'stroke-width': en }, svg);
  return { dolgu, deger };
}
const ikili = (svg, x, y, c, etiket, boyut) => { sv('text', { x, y, 'text-anchor': c, class: 'yk-gos-et' }, svg, etiket); return sv('text', { x, y: y + boyut * 1.02, 'text-anchor': c, 'font-size': boyut, class: 'yk-gos-dg' }, svg, '—'); };

function bataryaKur(serit, F) {
  const k = seritKart(serit, 'BATARYA'), s = k.svg;
  const y = kucukYay(s, 50, 58, 31, 7, '%');
  const tVolt = ikili(s, 100, 32, 'start', 'GERİLİM', 17), tMah = ikili(s, 294, 32, 'end', 'TÜKETİM', 12);
  const akim = cubuk(s, 100, 82, 194, 6, 'AKIM');
  let tepe = 20;
  return {
    kart: k.kart,
    metin(d) {
      const p = say(d.batt_pct), v = say(d.volt), c = say(d.curr), m = say(d.mah);
      const renk = p === null ? R.siyan : p < 15 ? R.kotu : p < 30 ? R.keh : R.iyi;
      yaz(y.deger, p === null ? '—' : F.sayi(sinir(p, 0, 100))); doldur(y.dolgu, p === null ? 0 : p); boya(y.dolgu, renk); boya(y.deger, p !== null && p < 30 ? renk : R.ak);
      yaz(k.sag, p === null ? '' : p < 15 ? 'KRİTİK' : p < 30 ? 'DÜŞÜK' : ''); boya(k.sag, renk);
      yaz(tVolt, v === null ? '—' : F.sayi(v, 1) + ' V'); yaz(tMah, m === null ? '—' : F.sayi(m) + ' mAh');
      if (c !== null && c > tepe) tepe = Math.ceil(c / 10) * 10;       // akım ölçeği görülen en yüksek değere göre büyür
      yaz(akim.deger, c === null ? '—' : F.sayi(c, 1) + ' A'); doldur(akim.dolgu, c === null ? 0 : 100 * c / tepe);
    },
  };
}

function gpsKur(serit, F) {
  const k = seritKart(serit, 'GPS'), s = k.svg;
  const FIX = ['GPS YOK', 'KONUM YOK', '2B KONUM', '3B KONUM', 'DGPS', 'RTK YÜZEN', 'RTK SABİT'];
  const cub = [];
  for (let i = 0; i < 12; i++) { const h = 9 + i * 4; cub.push(sv('rect', { x: 8 + i * 7.6, y: 88 - h, width: 5.4, height: h, rx: 1.2, class: 'yk-gos-renk', style: 'color:var(--cizgi2)' }, s)); }
  const tUydu = ikili(s, 134, 44, 'middle', 'UYDU', 24);
  const h = kucukYay(s, 236, 56, 29, 6.5, 'HDOP');
  return {
    kart: k.kart,
    metin(d) {
      const u = say(d.sats), hd = say(d.hdop), f = say(d.fix);
      const ur = u !== null && u < 6 ? R.kotu : R.siyan;
      yaz(tUydu, u === null ? '—' : F.sayi(u)); boya(tUydu, u !== null && u < 6 ? R.kotu : R.ak);
      cub.forEach((c, i) => boya(c, u !== null && u >= (i + 1) * 2 - 1 ? ur : 'var(--cizgi2)'));   // her çubuk 2 uydu
      yaz(h.deger, hd === null ? '—' : F.sayi(hd, hd < 10 ? 1 : 0));
      doldur(h.dolgu, hd === null ? 0 : 100 * sinir((5 - hd) / 4.4, 0.04, 1));                       // düşük HDOP = dolu yay
      boya(h.dolgu, hd === null ? R.siyan : hd <= 1.5 ? R.iyi : hd <= 2.5 ? R.keh : R.kotu);
      yaz(k.sag, f === null ? '' : FIX[f] || 'FIX ' + f); boya(k.sag, f === null ? R.ak : f >= 3 ? R.iyi : f === 2 ? R.keh : R.kotu);
    },
  };
}

function devirKur(serit, F) {
  const k = seritKart(serit, 'DEVİR'), s = k.svg, CX = 74, CY = 84, RR = 52;
  let azami = 3000;
  sv('path', { d: yay(RR, -90, 90, CX, CY), class: 'yk-gos-iz', 'stroke-width': 6 }, s);
  const dolgu = sv('path', { d: yay(RR, -90, 90, CX, CY), pathLength: 100, class: 'yk-gos-dolgu', 'stroke-width': 6 }, s);
  for (let i = 0; i <= 10; i++) cizgi(s, -90 + i * 18, RR - 5.5, RR - (i % 5 ? 9 : 12.5), i % 5 ? 'yk-gos-t2' : 'yk-gos-t1', CX, CY);
  const ib = sv('g', {}, sv('g', { transform: `translate(${CX} ${CY})` }, s));
  sv('path', { d: 'M-2.2 5L-.6 -40L0 -44L.6 -40L2.2 5Z', class: 'yk-gos-ibre', style: 'color:#fff' }, ib);
  sv('circle', { cx: CX, cy: CY, r: 4.6, fill: 'url(#yk-gos-gobek)', stroke: '#000', 'stroke-width': .7 }, s);
  const deger = sv('text', { x: 294, y: 54, 'text-anchor': 'end', 'font-size': 25, class: 'yk-gos-dg' }, s, '—');
  sv('text', { x: 294, y: 66, 'text-anchor': 'end', class: 'yk-gos-et' }, s, 'dev/dk');
  const olcek = sv('text', { x: 294, y: 87, 'text-anchor': 'end', class: 'yk-gos-et' }, s, '');
  k.kart.lastChild.textContent = 'ALGILAYICI YOK';
  return {
    kart: k.kart,
    metin(d, tumYok) {
      const v = say(d.rpm);
      if (v !== null && v > azami) azami = Math.ceil(v / 1000) * 1000;
      yaz(deger, v === null ? '—' : F.sayi(v)); yaz(olcek, 'ÖLÇEK 0 – ' + F.sayi(azami));
      k.kart.classList.toggle('yk-gos-bos', v === null && !tumYok);
      return v;
    },
    ciz(Y) { const o = sinir(Y.devir.v / azami, 0, 1); don(ib, -90 + 180 * o); doldur(dolgu, o * 100); },
  };
}

function noktaKur(serit, F) {
  const k = seritKart(serit, 'SIRADAKİ NOKTA'), s = k.svg, X0 = 12, X1 = 282;
  const tUzak = sv('text', { x: 6, y: 52, 'font-size': 25, class: 'yk-gos-dg' }, s, '—');
  const tVaris = ikili(s, 294, 30, 'end', 'TAHMİNİ VARIŞ', 14);
  sv('path', { d: `M${X0} 70H${X1}`, class: 'yk-gos-iz', 'stroke-width': 5 }, s);
  const dolgu = sv('path', { d: `M${X0} 70H${X1}`, pathLength: 100, class: 'yk-gos-dolgu yk-gos-gecis', 'stroke-width': 5 }, s);
  sv('path', { d: `M${X1} 76V58L${X1 + 10} 61.5L${X1} 65`, fill: 'var(--kehribar)', stroke: 'var(--kehribar)', 'stroke-width': 1.4, 'stroke-linejoin': 'round' }, s);   // hedef bayrağı
  const isaret = sv('g', { class: 'yk-gos-kay' }, s);
  sv('path', { d: `M${X0 + 6} 70L${X0 - 5} 63.5L${X0 - 2} 70L${X0 - 5} 76.5Z`, fill: 'var(--dron)', stroke: '#fff', 'stroke-width': 1, 'stroke-linejoin': 'round' }, isaret);
  sv('text', { x: 6, y: 91, class: 'yk-gos-et' }, s, 'İLERLEME');
  const tYuzde = sv('text', { x: 294, y: 91.5, 'text-anchor': 'end', 'font-size': 10, class: 'yk-gos-dg' }, s, '—');
  let sira = null, tepe = 0;
  return {
    kart: k.kart,
    metin(d) {
      const m = say(d.wp_dist), q = say(d.mission_seq), n = say(d.mission_count), hiz = say(d.groundspeed);
      if (q !== sira) { sira = q; tepe = 0; }                         // yeni noktaya geçildi: ölçek sıfırlanır
      if (m !== null && m > tepe) tepe = m;
      const o = m === null || tepe < 1 ? 0 : sinir(1 - m / tepe, 0, 1);
      yaz(tUzak, m === null ? '—' : F.mesafe(m));
      yaz(tVaris, m !== null && hiz !== null && hiz > 1 ? F.sure(m / hiz) : '—');
      yaz(k.sag, n ? 'NOKTA ' + (q === null ? '—' : q) + ' / ' + (n - 1) : 'GÖREV YOK'); boya(k.sag, n ? R.siyan : R.soluk);
      doldur(dolgu, o * 100); yaz(tYuzde, m === null || tepe < 1 ? '—' : '%' + F.sayi(o * 100));
      const t = `translateX(${(o * (X1 - X0 - 8)).toFixed(1)}px)`;
      if (isaret._t !== t) { isaret._t = t; isaret.style.transform = t; }
    },
  };
}

// ── ağ trafiği: saniyede bir örnek (paket sayacı farkı), son AG_SN saniye; bağlantısız örnekler kırmızı çizilir ───────────────
const AG_SN = 120;
function agKur(ust, F) {
  const kart = div('yk-gos-kart yk-gos-ag', ust), bilgi = div('yk-gos-ag-bilgi', kart);
  const etiket = document.createElement('small'); etiket.textContent = 'AĞ TRAFİĞİ'; bilgi.appendChild(etiket);
  const deger = document.createElement('b'); bilgi.appendChild(deger);
  const altYazi = document.createElement('span'); bilgi.appendChild(altYazi);
  const cizim = div('yk-gos-ag-cizim', kart), tuval = document.createElement('canvas'); cizim.appendChild(tuval);
  const g = tuval.getContext('2d'), ornek = [];            // {v: paket/sn, ok: bağlantı var mı}
  const renk = ad => getComputedStyle(kart).getPropertyValue(ad).trim();
  let kopuk = null;
  function ciz() {
    const o = window.devicePixelRatio || 1, w = Math.round(cizim.clientWidth * o), h = Math.round(cizim.clientHeight * o);
    if (w < 8 || h < 8) return;
    if (tuval.width !== w || tuval.height !== h) { tuval.width = w; tuval.height = h; }
    g.clearRect(0, 0, w, h);
    const siyan = renk('--siyan') || '#5cc8ff', kotu = renk('--kotu') || '#ff5b5b', soluk = 'rgba(255,255,255,.09)';
    const yazi = Math.max(9, Math.round(h * 0.13)), sol = Math.round(yazi * 2.6), ust2 = Math.round(yazi * 0.7), alt2 = h - Math.round(yazi * 1.4);
    let tepe = 10; for (const q of ornek) if (q.v > tepe) tepe = q.v;
    const adim = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find(a => a >= tepe * 1.12) || Math.ceil(tepe * 1.12 / 1000) * 1000;
    const X = i => sol + (w - sol - 2) * (1 - (ornek.length - 1 - i) / (AG_SN - 1)), Yk = v => alt2 - (alt2 - ust2) * Math.min(1, v / adim);
    g.font = '600 ' + yazi + 'px "Segoe UI",sans-serif'; g.textBaseline = 'middle'; g.lineWidth = 1;
    for (const oran of [0, 0.5, 1]) {                       // yatay ızgara + ölçek
      const y = Math.round(Yk(adim * oran)) + 0.5;
      g.strokeStyle = soluk; g.beginPath(); g.moveTo(sol, y); g.lineTo(w, y); g.stroke();
      g.fillStyle = 'rgba(255,255,255,.42)'; g.textAlign = 'right'; g.fillText(String(Math.round(adim * oran)), sol - Math.round(yazi * 0.45), y);
    }
    g.textBaseline = 'alphabetic'; g.textAlign = 'center';
    for (let sn = 0; sn < AG_SN; sn += 30) {               // zaman ekseni: şimdi sağda
      const x = Math.round(sol + (w - sol - 2) * (1 - sn / (AG_SN - 1))) + 0.5;
      if (sn) { g.strokeStyle = soluk; g.beginPath(); g.moveTo(x, ust2); g.lineTo(x, alt2); g.stroke(); }
      g.fillStyle = 'rgba(255,255,255,.42)'; g.textAlign = sn ? 'center' : 'right'; g.fillText(sn ? '-' + sn + ' sn' : 'şimdi', sn ? x : w - 2, h - 2);
    }
    if (ornek.length < 2) return;
    g.lineJoin = 'round'; g.lineCap = 'round';
    for (let i = 1; i < ornek.length; i++) {                // parça parça: bağlantısız aralıklar kırmızı
      const a = ornek[i - 1], b = ornek[i], iyi = a.ok && b.ok, r = iyi ? siyan : kotu;
      g.beginPath(); g.moveTo(X(i - 1), alt2); g.lineTo(X(i - 1), Yk(a.v)); g.lineTo(X(i), Yk(b.v)); g.lineTo(X(i), alt2); g.closePath();
      g.globalAlpha = iyi ? 0.16 : 0.22; g.fillStyle = r; g.fill(); g.globalAlpha = 1;
      g.strokeStyle = r; g.lineWidth = Math.max(2, h * 0.022); g.beginPath(); g.moveTo(X(i - 1), Yk(a.v)); g.lineTo(X(i), Yk(b.v)); g.stroke();
    }
    const son = ornek[ornek.length - 1]; g.fillStyle = son.ok ? siyan : kotu; g.beginPath(); g.arc(X(ornek.length - 1), Yk(son.v), Math.max(3, h * 0.04), 0, 6.3); g.fill();
  }
  new ResizeObserver(ciz).observe(cizim);
  return {
    ekle(v, ok, neden) {
      ornek.push({ v: ok ? Math.max(0, v) : 0, ok }); if (ornek.length > AG_SN) ornek.shift();
      if (kopuk !== !ok) { kopuk = !ok; kart.classList.toggle('kopuk', kopuk); }
      deger.textContent = ok ? F.sayi(v, 0) : 'BAĞLANTI YOK';
      if (ok) { const i = document.createElement('i'); i.textContent = 'paket/sn'; deger.appendChild(i); }
      const iyi = ornek.filter(q => q.ok);
      altYazi.textContent = ok ? 'ort. ' + F.sayi(iyi.reduce((t, q) => t + q.v, 0) / iyi.length, 0) + ' · en çok ' + F.sayi(Math.max(...iyi.map(q => q.v)), 0) + ' paket/sn' : neden;
      if (!document.hidden) ciz();
    },
    ciz,
  };
}

// ── ekran ─────────────────────────────────────────────────────────────────────
export function init(kok, ctx) {
  ctx.css(CSS);
  const F = ctx.fmt;
  const ana = div('yk-gos yk-gos-yok', kok);
  sv('svg', { width: 0, height: 0, style: 'position:absolute', 'aria-hidden': 'true' }, ana).innerHTML = TANIM;   // sabit metin (telemetri değil)
  const izgara = div('yk-gos-izgara', ana), serit = div('yk-gos-serit', ana);
  const ufuk = ufukKur(izgara, F), hiz = hizKur(izgara, F), irtifa = irtifaKur(izgara, F);
  const yon = yonKur(izgara, F), tirmanma = tirmanmaKur(izgara, F), gaz = gazKur(izgara, F);
  const batarya = bataryaKur(serit, F), gps = gpsKur(serit, F), devir = devirKur(serit, F), nokta = noktaKur(serit, F);
  const ag = agKur(ana, F);
  const analog = [ufuk, hiz, irtifa, yon, tirmanma, gaz, devir];

  // yumuşatılan değerler: v = çizilen, h = hedef; aci → en kısa yoldan sarılır
  const Y = {};
  for (const [ad, aci] of [['yatis', 1], ['yunus', 0], ['hiz', 0], ['irtifa', 0], ['yon', 1], ['ev', 1], ['dikey', 0], ['gaz', 0], ['devir', 0]]) Y[ad] = { v: 0, h: 0, aci, var: false };
  function hedef(ad, v) { const y = Y[ad]; if (v === null) return; y.h = v; if (!y.var) { y.v = v; y.var = true; } }   // ilk değer: süpürmeden otur

  let yok = true, bagli = true, sonPaket = 0, kareNo = 0, sonKare = 0;
  function durum(y) { if (y !== yok) { yok = y; ana.classList.toggle('yk-gos-yok', y); } }

  function veri(s) {
    const d = s && s.d;
    const y = !(bagli && s && s.online && s.telemetry && d);
    durum(y);
    if (y) return;                                   // veri yokken son değerler güncellenmez, soluk kalır
    sonPaket = performance.now();
    const evB = yon.ev(d);
    hedef('yatis', say(d.roll)); hedef('yunus', say(d.pitch)); hedef('hiz', hiz.sec(d)); hedef('irtifa', say(d.alt_rel));
    hedef('yon', say(d.hdg)); hedef('ev', evB ? evB.aci : null); hedef('dikey', say(d.climb)); hedef('gaz', say(d.throttle));
    ufuk.metin(d); hiz.metin(d); irtifa.metin(d, s); yon.metin(d, s, evB); tirmanma.metin(d); gaz.metin(d);
    batarya.metin(d); gps.metin(d); nokta.metin(d);
    hedef('devir', devir.metin(d, false));
  }

  function kare(t) {
    kareNo = 0;
    if (document.hidden || !ana.isConnected) return;
    const dt = sonKare ? Math.min(0.25, (t - sonKare) / 1000) : 0; sonKare = t;
    const k = dt ? 1 - Math.exp(-dt / TAU) : 1;
    for (const ad in Y) {
      const y = Y[ad];
      let fark = y.h - y.v;
      if (y.aci) fark = ((fark % 360) + 540) % 360 - 180;            // 359 → 1: ters dönme
      y.v = Math.abs(fark) < 0.002 ? y.h : y.v + fark * k;
      if (y.aci) y.v = ((y.v % 360) + 360) % 360;
    }
    for (const g of analog) g.ciz(Y);
    kareNo = requestAnimationFrame(kare);
  }
  function baslat() { if (!kareNo && !document.hidden) { sonKare = 0; kareNo = requestAnimationFrame(kare); } }

  // ağ trafiği örnekleyicisi: paket sayacının (d.pkt) sunucu saatine göre farkı. Sunucu ya da köprü bağlantısı yoksa örnek "bağlantısız" (kırmızı) girer.
  let agPkt = null, agAn = 0, agSon = 0;
  setInterval(() => {
    const s = ctx.s, d = s && s.d, taze = performance.now() - agSon < 3000;
    if (!bagli || !taze) { agPkt = null; ag.ekle(0, false, 'Sunucuya ulaşılamıyor'); return; }
    if (!s.online) { agPkt = null; ag.ekle(0, false, 'Köprü programı bağlı değil'); return; }
    const p = d ? say(d.pkt) : null;
    if (!s.telemetry || p === null) { agPkt = p; agAn = s.now; ag.ekle(0, false, 'Drondan veri gelmiyor'); return; }
    let v = 0;
    if (agPkt !== null && p >= agPkt && s.now > agAn) v = (p - agPkt) / (s.now - agAn);
    else if (agPkt !== null && s.now <= agAn) return;      // aynı durum paketi: yeni örnek yok
    agPkt = p; agAn = s.now;
    ag.ekle(v, true);
  }, 1000);
  ctx.on('state', () => { agSon = performance.now(); });
  ctx.on('state', veri);
  ctx.on('conn', b => { bagli = !!b; if (!b) durum(true); });
  ctx.on('drone', dr => hiz.olcekCiz(dr && dr.vehicle));
  hiz.olcekCiz(ctx.drone && ctx.drone.vehicle);
  document.addEventListener('visibilitychange', () => { if (document.hidden) { cancelAnimationFrame(kareNo); kareNo = 0; } else { baslat(); ag.ciz(); } });
  setInterval(() => { if (!yok && performance.now() - sonPaket > 3000) durum(true); }, 1000);   // paket kesildiyse (WS takıldı) canlı görünmesin
  if (ctx.s) veri(ctx.s);
  baslat();
}
