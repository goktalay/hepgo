// Yer Kontrol › GÖREV ekranı: drondan okunan yüklü görevin adımları (solda büyük liste; etkin adım ortalanır) ve
// sıradaki nokta / kalan mesafe / tahmini süre özeti (sağda). Sözleşme: ekran.js başındaki "EKRAN MODÜLÜ SÖZLEŞMESİ".
export const baslik = 'GÖREV';

const NAV = new Set([16, 17, 18, 19, 20, 21, 22, 82, 84, 85]);   // mesafe / süre hesabına giren navigasyon komutları
const KOMUT = {
  16: ['Rota noktası', 'nokta'], 17: ['Bekleme (süresiz)', 'bekle'], 18: ['Bekleme (tur)', 'bekle'], 19: ['Bekleme (süre)', 'bekle'],
  20: ['Eve dönüş (RTL)', 'ev'], 21: ['İniş', 'inis'], 22: ['Kalkış', 'kalkis'], 82: ['Eğri nokta', 'egri'], 84: ['VTOL kalkış', 'kalkis'], 85: ['VTOL iniş', 'inis'],
  93: ['Gecikme', 'saat'], 112: ['Koşul: gecikme', 'saat'], 113: ['Koşul: irtifa', 'kalkis'], 115: ['Koşul: yön', 'hedef'],
  176: ['Mod değiştir', 'ayar'], 177: ['Atla (DO_JUMP)', 'atla'], 178: ['Hız değiştir', 'hiz'], 179: ['Ev konumu ayarla', 'ev'],
  181: ['Röle', 'ayar'], 183: ['Servo', 'ayar'], 189: ['İniş başlangıcı', 'inis'], 195: ['İlgi noktası (ROI)', 'hedef'], 201: ['İlgi noktası (ROI)', 'hedef'],
  203: ['Kamera kontrol', 'kamera'], 206: ['Kamera tetik mesafesi', 'kamera'], 2000: ['Fotoğraf', 'kamera'], 2500: ['Video başlat', 'kamera'],
  2501: ['Video durdur', 'kamera'], 3000: ['VTOL geçiş', 'gecis'],
};
const SIMGE = {   // 24×24, çizgi simgeler (sabit metin; veri içermez)
  nokta: '<path d="M12 21s-6-5.6-6-10.5a6 6 0 1 1 12 0C18 15.4 12 21 12 21z"/><circle cx="12" cy="10.5" r="2.2"/>',
  bekle: '<path d="M20 12a8 8 0 1 1-2.6-5.9"/><path d="M20 4v4.5h-4.5"/>',
  ev: '<path d="M4 11.5 12 4l8 7.5"/><path d="M6.5 10v9.5h11V10"/><path d="M10 19.5v-5h4v5"/>',
  inis: '<path d="M12 3v12"/><path d="m7 10.5 5 5 5-5"/><path d="M4 20.5h16"/>',
  kalkis: '<path d="M12 17V5"/><path d="m7 9.5 5-5 5 5"/><path d="M4 20.5h16"/>',
  saat: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  kamera: '<path d="M4 8h3l1.5-2h7L17 8h3v11H4z"/><circle cx="12" cy="13.2" r="3.2"/>',
  hiz: '<path d="M4.5 17a8.5 8.5 0 1 1 15 0"/><path d="m12 13 4-4.5"/>',
  atla: '<path d="M5 19V10a4 4 0 0 1 4-4h9"/><path d="m14.5 2.5 3.5 3.5-3.5 3.5"/>',
  hedef: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
  ayar: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
  egri: '<path d="M4 18c4 0 4-12 8-12s4 12 8 12"/>',
  gecis: '<path d="M4 8h13"/><path d="m14 4.5 3.5 3.5-3.5 3.5"/><path d="M20 16H7"/><path d="m10 12.5-3.5 3.5 3.5 3.5"/>',
  genel: '<path d="m12 3 9 9-9 9-9-9z"/>',
};
const HIZ_ESIK = 0.5;   // m/sn; altında süre tahmini yapılmaz

const CSS = `
.yk-gor{--u:min(1vh,.5625vw);position:absolute;inset:0;display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:calc(var(--u)*1.8);
  padding:calc(var(--u)*1.8) calc(var(--u)*2.4) calc(var(--u)*2);font-size:calc(var(--u)*2.2);font-variant-numeric:tabular-nums}
.yk-gor-sol{display:flex;flex-direction:column;min-width:0;min-height:0;gap:calc(var(--u)*1.2)}
.yk-gor-ust{flex:0 0 auto;display:flex;align-items:center;gap:calc(var(--u)*1.6);min-width:0;white-space:nowrap}
.yk-gor-ust b{font-size:calc(var(--u)*2.5);letter-spacing:.16em;color:var(--metin)}
.yk-gor-ozet{color:var(--soluk2);font-size:calc(var(--u)*2.2);overflow:hidden;text-overflow:ellipsis;min-width:0}
.yk-gor-bosluk{flex:1 1 0;min-width:0}
.yk-gor-okundu{color:var(--soluk2);font-size:calc(var(--u)*2)}
.yk-gor-uyar{flex:0 0 auto;align-self:flex-start;max-width:100%;display:flex;align-items:center;gap:calc(var(--u)*.9);padding:calc(var(--u)*.8) calc(var(--u)*1.4);border-radius:calc(var(--u)*1.1);
  font-size:calc(var(--u)*2);color:var(--kehribar);background:rgba(242,178,74,.1);border:1px solid rgba(242,178,74,.38);animation:yk-gor-belir .4s ease both}
.yk-gor-uyar::before{content:"";width:.6em;height:.6em;border-radius:50%;background:currentColor;flex:0 0 auto;animation:yk-nabiz 1.6s infinite}
.yk-gor-oku{flex:0 0 auto;display:inline-flex;align-items:center;gap:.6em;font-size:calc(var(--u)*2.1);padding:calc(var(--u)*.9) calc(var(--u)*1.8);border-radius:calc(var(--u)*1.1);white-space:nowrap;
  transition:border-color .2s,color .2s,box-shadow .2s}
.yk-gor-oku:hover:not(:disabled){box-shadow:0 0 0 1px rgba(92,200,255,.25),0 0 calc(var(--u)*2) rgba(92,200,255,.18)}
.yk-gor-oku svg{width:1.15em;height:1.15em;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.yk-gor-oku.surer svg{animation:yk-gor-don .9s linear infinite}
.yk-gor-oku.surer:disabled{opacity:.85;color:var(--siyan);border-color:rgba(92,200,255,.5)}
.yk-gor-liste{flex:1 1 0;min-height:0;overflow-y:auto;overflow-x:hidden;scrollbar-width:none;display:flex;flex-direction:column;gap:calc(var(--u)*1);
  padding:calc(var(--u)*1.6) calc(var(--u)*1.2) calc(var(--u)*3) calc(var(--u)*.4);position:relative;
  -webkit-mask-image:linear-gradient(180deg,transparent 0,#000 calc(var(--u)*1.8),#000 calc(100% - var(--u)*4),transparent 100%);
  mask-image:linear-gradient(180deg,transparent 0,#000 calc(var(--u)*1.8),#000 calc(100% - var(--u)*4),transparent 100%)}
.yk-gor-liste::-webkit-scrollbar{display:none}
.yk-gor-adim{flex:0 0 auto;position:relative;display:grid;grid-template-columns:auto auto minmax(0,1fr) auto;align-items:center;column-gap:calc(var(--u)*1.8);
  padding:calc(var(--u)*1.3) calc(var(--u)*2.2);border-radius:calc(var(--u)*1.6);border:1px solid var(--cizgi);
  background:linear-gradient(180deg,rgba(17,30,41,.9),rgba(14,23,32,.82));
  transition:padding .45s cubic-bezier(.2,.8,.2,1),border-color .45s,box-shadow .45s,opacity .45s,background .45s,margin .45s}
.yk-gor-adim::before{content:"";position:absolute;left:calc(var(--u)*2);right:calc(var(--u)*2);top:-1px;height:1px;
  background:linear-gradient(90deg,transparent,rgba(92,200,255,.35),transparent);opacity:.6;transition:opacity .45s}
.yk-gor-no{width:calc(var(--u)*5.4);height:calc(var(--u)*5.4);border-radius:50%;display:grid;place-items:center;font-weight:700;font-size:calc(var(--u)*2.5);
  color:var(--soluk2);border:1.5px solid var(--cizgi2);background:rgba(4,7,12,.5);transition:all .45s}
.yk-gor-sim{width:calc(var(--u)*4);height:calc(var(--u)*4);color:var(--soluk2);transition:all .45s}
.yk-gor-sim svg,.yk-gor-ara svg{width:100%;height:100%;display:block;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.yk-gor-govde{min-width:0}
.yk-gor-ad{font-size:calc(var(--u)*3.4);font-weight:600;line-height:1.15;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transition:font-size .45s cubic-bezier(.2,.8,.2,1),color .45s}
.yk-gor-alt{font-size:calc(var(--u)*2.2);color:var(--soluk2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:calc(var(--u)*.2)}
.yk-gor-olcu{text-align:right;white-space:nowrap}
.yk-gor-bacak{font-size:calc(var(--u)*3.4);font-weight:600;line-height:1.15;transition:font-size .45s cubic-bezier(.2,.8,.2,1),color .45s}
.yk-gor-bacak small,.yk-gor-buyuk small,.yk-gor-deger small{font-size:.5em;font-weight:500;color:var(--soluk2);margin-left:.25em}
.yk-gor-kum{font-size:calc(var(--u)*2.1);color:var(--soluk2);margin-top:calc(var(--u)*.2)}
.yk-gor-ilerleme{grid-column:1/-1;display:flex;align-items:center;gap:calc(var(--u)*1.6);height:0;opacity:0;overflow:hidden;transition:height .45s cubic-bezier(.2,.8,.2,1),opacity .45s,margin .45s}
.yk-gor-cubuk{flex:1;height:calc(var(--u)*.9);border-radius:99px;background:rgba(92,200,255,.12);overflow:hidden;position:relative}
.yk-gor-cubuk i{position:absolute;left:0;top:0;bottom:0;width:0;border-radius:99px;background:linear-gradient(90deg,rgba(92,200,255,.55),var(--siyan));
  box-shadow:0 0 calc(var(--u)*1.2) rgba(92,200,255,.7);transition:width .5s linear}
.yk-gor-cubuk.belirsiz i{width:32%!important;animation:yk-gor-kay 1.6s ease-in-out infinite}
.yk-gor-canli{font-size:calc(var(--u)*2.6);font-weight:600;color:var(--siyan);white-space:nowrap;min-width:6em;text-align:right}
.yk-gor-adim.tamam{opacity:.5}
.yk-gor-adim.tamam .yk-gor-no{color:var(--iyi);border-color:rgba(87,208,138,.5);background:rgba(87,208,138,.1)}
.yk-gor-adim.tamam::before{opacity:0}
.yk-gor-adim.etkin{padding:calc(var(--u)*2.2) calc(var(--u)*2.6);border-color:rgba(92,200,255,.75);margin:calc(var(--u)*.6) 0;
  background:linear-gradient(180deg,rgba(20,44,62,.95),rgba(13,28,40,.92));animation:yk-gor-isil 2.6s ease-in-out infinite}
.yk-gor-adim.etkin::before{opacity:1;background:linear-gradient(90deg,transparent,var(--siyan),transparent)}
.yk-gor-adim.etkin .yk-gor-no{color:#04121c;background:var(--siyan);border-color:var(--siyan);box-shadow:0 0 calc(var(--u)*2) rgba(92,200,255,.6)}
.yk-gor-adim.etkin .yk-gor-sim{color:var(--siyan)}
.yk-gor-adim.etkin .yk-gor-ad,.yk-gor-adim.etkin .yk-gor-bacak{font-size:calc(var(--u)*4.5)}
.yk-gor-adim.etkin .yk-gor-ilerleme{height:calc(var(--u)*3.4);opacity:1;margin-top:calc(var(--u)*1.2)}
.yk-gor-adim.evk .yk-gor-no{font-size:calc(var(--u)*1.9)}
.yk-gor-ara{flex:0 0 auto;display:flex;align-items:center;gap:calc(var(--u)*1.2);padding:0 calc(var(--u)*2.2) 0 calc(var(--u)*3.6);font-size:calc(var(--u)*2.2);color:var(--soluk2);
  white-space:nowrap;min-width:0;transition:color .45s,opacity .45s}
.yk-gor-ara::before{content:"";width:calc(var(--u)*1.6);height:1px;background:var(--cizgi2);flex:0 0 auto}
.yk-gor-ara svg{width:calc(var(--u)*2.6);height:calc(var(--u)*2.6);flex:0 0 auto}
.yk-gor-ara em{font-style:normal;color:var(--soluk);min-width:2.2em}
.yk-gor-ara span{overflow:hidden;text-overflow:ellipsis}
.yk-gor-ara u{text-decoration:none;color:var(--soluk);overflow:hidden;text-overflow:ellipsis}
.yk-gor-ara.tamam{opacity:.45}
.yk-gor-ara.etkin{color:var(--siyan)}
.yk-gor-ara.etkin::before{background:var(--siyan);box-shadow:0 0 8px var(--siyan)}
.yk-gor-yok{margin:auto;color:var(--soluk2);font-size:calc(var(--u)*2.8);text-align:center}
.yk-gor-sag{display:grid;grid-template-rows:minmax(0,1.3fr) minmax(0,1.15fr) minmax(0,.8fr);gap:calc(var(--u)*1.6);min-width:0;min-height:0}
.yk-gor-kart{position:relative;min-width:0;min-height:0;border-radius:calc(var(--u)*1.8);border:1px solid var(--cizgi);padding:calc(var(--u)*1.8) calc(var(--u)*2.4);
  background:linear-gradient(180deg,rgba(17,30,41,.9),rgba(14,23,32,.8));box-shadow:0 calc(var(--u)*1) calc(var(--u)*3) rgba(0,0,0,.35);display:flex;flex-direction:column;justify-content:center;overflow:hidden}
.yk-gor-kart::before{content:"";position:absolute;left:10%;right:10%;top:0;height:1px;background:linear-gradient(90deg,transparent,rgba(92,200,255,.55),transparent)}
.yk-gor-etiket{font-size:calc(var(--u)*1.9);letter-spacing:.16em;color:var(--soluk2);text-transform:uppercase;white-space:nowrap}
.yk-gor-sira{border-color:rgba(92,200,255,.32)}
.yk-gor-sirad{font-size:calc(var(--u)*3.8);font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:calc(var(--u)*.4)}
.yk-gor-sirad i{font-style:normal;color:var(--siyan);margin-right:.35em}
.yk-gor-ikili{display:flex;align-items:flex-end;justify-content:space-between;gap:calc(var(--u)*2);margin-top:calc(var(--u)*.6)}
.yk-gor-buyuk{font-size:calc(var(--u)*11.5);font-weight:700;line-height:1;color:var(--siyan);white-space:nowrap;text-shadow:0 0 calc(var(--u)*3) rgba(92,200,255,.35)}
.yk-gor-buyuk small{font-size:.36em;color:var(--siyan);opacity:.75}
.yk-gor-varis{text-align:right;white-space:nowrap}
.yk-gor-varis b{display:block;font-size:calc(var(--u)*6.6);line-height:1.05;color:var(--kehribar);font-weight:700}
.yk-gor-orta{flex-direction:row;align-items:center;justify-content:flex-start;gap:calc(var(--u)*2.6)}
.yk-gor-halka{position:relative;flex:0 0 auto;height:100%;max-height:calc(var(--u)*24);aspect-ratio:1}
.yk-gor-halka svg{width:100%;height:100%;display:block;transform:rotate(-90deg)}
.yk-gor-halka circle{fill:none;stroke-width:7}
.yk-gor-halka .iz{stroke:rgba(92,200,255,.12)}
.yk-gor-halka .dolu{stroke:var(--siyan);stroke-linecap:round;stroke-dasharray:0 100;transition:stroke-dasharray .8s cubic-bezier(.2,.8,.2,1);filter:drop-shadow(0 0 4px rgba(92,200,255,.7))}
.yk-gor-halkai{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;line-height:1.05}
.yk-gor-halkai b{font-size:calc(var(--u)*5.2);font-weight:700}
.yk-gor-halkai b small{font-size:.55em;color:var(--soluk2);font-weight:500}
.yk-gor-halkai span{font-size:calc(var(--u)*1.7);letter-spacing:.16em;color:var(--soluk2);margin-top:calc(var(--u)*.4)}
.yk-gor-cift{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:center;gap:calc(var(--u)*1.6)}
.yk-gor-deger{font-size:calc(var(--u)*5.6);font-weight:700;line-height:1.1;white-space:nowrap}
.yk-gor-deger.vurgu{color:var(--siyan)}
.yk-gor-deger.sari{color:var(--kehribar)}
.yk-gor-uclu{flex-direction:row;align-items:stretch;justify-content:space-between;gap:calc(var(--u)*1.6);padding-left:calc(var(--u)*2);padding-right:calc(var(--u)*2)}
.yk-gor-uclu>div{flex:1 1 0;min-width:0;display:flex;flex-direction:column;justify-content:center;gap:calc(var(--u)*.5)}
.yk-gor-uclu>div+div{border-left:1px solid var(--cizgi);padding-left:calc(var(--u)*1.6)}
.yk-gor-uclu .yk-gor-etiket{font-size:calc(var(--u)*1.65);letter-spacing:.1em;white-space:normal;line-height:1.2}
.yk-gor-uclu .yk-gor-deger{font-size:calc(var(--u)*5)}
.yk-gor-gec{animation:yk-gor-rakam .28s ease-out}
.yk-gor .soluk{color:var(--soluk)!important;text-shadow:none!important}
.yk-gor-bos .yk-gor-oku{font-size:clamp(16px,2.4vh,26px);padding:.6em 1.4em;margin-top:8px}
.yk-gor-bos b{font-size:clamp(24px,4.6vh,52px)}
.yk-gor-bos>span{font-size:clamp(15px,2.3vh,26px);max-width:34em}
.yk-gor-bos svg.buyuk{width:clamp(70px,15vh,160px);height:auto;fill:none;stroke:var(--siyan);stroke-width:1.1;stroke-linecap:round;stroke-linejoin:round;opacity:.8;animation:yk-gor-sal 4s ease-in-out infinite}
@keyframes yk-gor-don{to{transform:rotate(360deg)}}
@keyframes yk-gor-isil{0%,100%{box-shadow:0 0 0 1px rgba(92,200,255,.18),0 0 calc(var(--u)*2.4) rgba(92,200,255,.16)}50%{box-shadow:0 0 0 1px rgba(92,200,255,.4),0 0 calc(var(--u)*4.4) rgba(92,200,255,.34)}}
@keyframes yk-gor-kay{0%{left:-34%}100%{left:102%}}
@keyframes yk-gor-rakam{from{opacity:.35;transform:translateY(.12em)}to{opacity:1;transform:none}}
@keyframes yk-gor-belir{from{opacity:0;transform:translateY(-6px)}to{opacity:1;transform:none}}
@keyframes yk-gor-sal{50%{transform:translateY(-6px);opacity:1}}
@media (prefers-reduced-motion:reduce){
  .yk-gor *,.yk-gor-bos *{animation:none!important;transition:none!important}
  .yk-gor-adim.etkin{box-shadow:0 0 0 1px rgba(92,200,255,.4),0 0 calc(var(--u)*3) rgba(92,200,255,.25)}
}
`;

/* ---- hesap ---- */
const derece = v => { v = Number(v) || 0; return Math.abs(v) > 180 ? v / 1e7 : v; };
function haversine(a, b) {
  const R = 6371000, r = Math.PI / 180, dLat = (b[0] - a[0]) * r, dLon = (b[1] - a[1]) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}
const sn = v => { v = Number(v); return Number.isFinite(v) && v > 0 ? v : 0; };
// Görev öğelerini adımlara çevirir: her navigasyon adımına bir önceki navigasyon noktasından mesafe (bacak) ve kümülatif mesafe.
function cozumle(items, d) {
  const sirali = (items || []).slice().sort((a, b) => (a.seq || 0) - (b.seq || 0));
  // Köprü ev kaydını (drondaki sıra 0) listeye koymaz ve yeniden numaralar: items[i].seq = i, drondaki sıra = seq + 1.
  const ev = d && (d.home_lat || d.home_lon) ? [Number(d.home_lat), Number(d.home_lon)] : null;
  let onceki = ev, kum = 0, navSay = 0;
  const adimlar = [{ seq: 0, cmd: 0, ad: 'Ev / kalkış noktası', simge: 'ev', z: 0, p: [0, 0, 0, 0, 0], nav: false, ev: true, konum: ev, bacak: 0, kum: 0, bekle: 0 }];
  for (let i = 0; i < sirali.length; i++) {
    const it = sirali[i], cmd = Number(it.command), seq = (Number.isFinite(Number(it.seq)) ? Number(it.seq) : i) + 1, lat = derece(it.x), lon = derece(it.y), konumlu = !!(lat || lon);
    const tanim = KOMUT[cmd], a = { seq, cmd, ad: tanim ? tanim[0] : 'Komut ' + cmd, simge: tanim ? tanim[1] : 'genel', z: Number(it.z) || 0, p: [0, it.param1, it.param2, it.param3, it.param4].map(Number),
      nav: false, ev: false, konum: null, bacak: 0, kum: 0, bekle: 0 };
    if (NAV.has(cmd)) {
      a.nav = true; navSay++;
      const konum = cmd === 20 ? (ev || onceki) : (konumlu ? [lat, lon] : onceki);   // RTL eve; konumsuz kalkış / iniş / bekleme bulunduğu yerde
      if (konum && onceki) a.bacak = haversine(onceki, konum);
      if (konum) onceki = konum;
      a.konum = konum; kum += a.bacak; a.kum = kum;
      if (cmd === 19) a.bekle = sn(a.p[1]);
    } else if (cmd === 93) a.bekle = sn(a.p[1]);
    adimlar.push(a);
  }
  return { adimlar, toplam: kum, navSay, evVar: !!ev };
}
function ayrinti(a) {   // adımın alt satırı / ara satır açıklaması
  const p = a.p, t = v => (Math.round(v * 10) / 10).toLocaleString('tr-TR');
  switch (a.cmd) {
    case 18: return p[1] > 0 ? t(p[1]) + ' tur' : '';
    case 19: case 93: case 112: return p[1] > 0 ? t(p[1]) + ' sn' : '';
    case 113: return t(a.z) + ' m';
    case 115: return t(p[1]) + '°';
    case 176: return 'mod ' + t(p[1]);
    case 177: return '→ #' + t(p[1]) + (p[2] < 0 ? ' · sürekli' : p[2] > 0 ? ' · ' + t(p[2]) + ' kez' : '');
    case 178: return p[2] > 0 ? t(p[2]) + ' m/sn' : '';
    case 181: return '#' + t(p[1]) + (p[2] ? ' açık' : ' kapalı');
    case 183: return '#' + t(p[1]) + ' → ' + t(p[2]) + ' PWM';
    case 206: return p[1] > 0 ? t(p[1]) + ' m' : 'kapalı';
    default: return '';
  }
}

/* ---- DOM yardımcıları ---- */
function el(etiket, sinif, metin) { const e = document.createElement(etiket); if (sinif) e.className = sinif; if (metin !== undefined) e.textContent = metin; return e; }
function svg(ad, sinif) { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 24 24'); if (sinif) s.setAttribute('class', sinif); s.innerHTML = SIMGE[ad] || SIMGE.genel; return s; }
function yaz(e, metin, gecis) {   // yalnız değişince yazar; gecis: rakam değişiminde hafif geçiş
  if (e._m === metin) return; e._m = metin; e.textContent = metin;
  if (gecis) { e.classList.remove('yk-gor-gec'); void e.offsetWidth; e.classList.add('yk-gor-gec'); }
}
function yazBirim(e, sayi, birim) {   // "1,24" + küçük "km"
  const m = sayi + '|' + birim; if (e._m === m) return; e._m = m;
  e.textContent = sayi; if (birim) e.appendChild(el('small', '', birim));
}

export function init(kok, ctx) {
  ctx.css(CSS);
  const fmt = ctx.fmt;
  const parca = m => (m === null || m === undefined || !Number.isFinite(m)) ? ['—', ''] : m >= 1000 ? [fmt.sayi(m / 1000, m >= 10000 ? 1 : 2), 'km'] : [fmt.sayi(m), 'm'];
  const dugmeler = [];
  function dugme() {
    const b = el('button', 'yk-dugme yk-gor-oku'); b.type = 'button';
    b.appendChild(svg('bekle')); b.appendChild(el('span', '', 'Drondan Oku'));
    b.addEventListener('click', () => oku(false)); dugmeler.push(b); return b;
  }

  /* --- iskelet --- */
  const ana = el('div', 'yk-gor'); ana.hidden = true;
  const sol = el('section', 'yk-gor-sol'), ust = el('div', 'yk-gor-ust');
  const ozet = el('span', 'yk-gor-ozet'), uyar = el('span', 'yk-gor-uyar', 'Drondaki görev değişmiş olabilir — yeniden okuyun'), okundu = el('span', 'yk-gor-okundu');
  uyar.hidden = true;
  ust.append(el('b', '', 'GÖREV ADIMLARI'), ozet, el('span', 'yk-gor-bosluk'), okundu, dugme());
  const liste = el('div', 'yk-gor-liste');
  sol.append(ust, uyar, liste);

  const sag = el('aside', 'yk-gor-sag');
  const kSira = el('div', 'yk-gor-kart yk-gor-sira');
  const siraAd = el('div', 'yk-gor-sirad'), siraNo = el('i'), siraMetin = el('span');
  siraAd.append(siraNo, siraMetin);
  const ikili = el('div', 'yk-gor-ikili'), siraMes = el('div', 'yk-gor-buyuk'), varis = el('div', 'yk-gor-varis'), varisDeger = el('b');
  varis.append(el('span', 'yk-gor-etiket', 'Tahmini varış'), varisDeger); ikili.append(siraMes, varis);
  kSira.append(el('div', 'yk-gor-etiket', 'Sıradaki nokta'), siraAd, ikili);

  const kOrta = el('div', 'yk-gor-kart yk-gor-orta'), halka = el('div', 'yk-gor-halka');
  halka.innerHTML = '<svg viewBox="0 0 100 100"><circle class="iz" cx="50" cy="50" r="44"/><circle class="dolu" cx="50" cy="50" r="44" pathLength="100"/></svg>';
  const halkaIc = el('div', 'yk-gor-halkai'), halkaSayi = el('b'), halkaDolu = halka.querySelector('.dolu');
  halkaIc.append(halkaSayi, el('span', '', 'ADIM')); halka.appendChild(halkaIc);
  const cift = el('div', 'yk-gor-cift');
  const kutu = (ebeveyn, etiket, sinif) => { const k = el('div'), v = el('div', 'yk-gor-deger' + (sinif ? ' ' + sinif : '')); k.append(el('div', 'yk-gor-etiket', etiket), v); ebeveyn.appendChild(k); return v; };
  const dToplam = kutu(cift, 'Toplam rota'), dKalanM = kutu(cift, 'Kalan mesafe', 'vurgu');
  kOrta.append(halka, cift);

  const kAlt = el('div', 'yk-gor-kart yk-gor-uclu');
  const dKalanS = kutu(kAlt, 'Tahmini kalan süre', 'sari'), dGecen = kutu(kAlt, 'Geçen uçuş süresi'), dTahmin = kutu(kAlt, 'Tahmini toplam');
  sag.append(kSira, kOrta, kAlt);
  ana.append(sol, sag);

  const bos = el('div', 'yk-bos yk-gor-bos');
  const bosAcik = el('span');
  bos.append(svg('nokta', 'buyuk'), el('b', '', 'Yüklü görev henüz okunmadı'), bosAcik, dugme());
  kok.append(ana, bos);

  /* --- durum --- */
  let gorev = null;            // cozumle() sonucu
  let satirlar = new Map();    // seq → {a, kok, cubuk, dolu, canli}
  let etkinSeq = -1, sonSeq = -1, okunuyor = false, otoDenendi = false, hizO = null;
  let varisBitis = null, gorevBitis = null;   // yumuşatılmış tahmini bitiş anları (epoch sn)
  let son = null;              // son durum paketinden türetilen canlı değerler
  const azHareket = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function dugmeCiz() {
    for (const b of dugmeler) {
      b.hidden = !ctx.canCommand; b.disabled = okunuyor; b.classList.toggle('surer', okunuyor);
      b.lastChild.textContent = okunuyor ? 'Okunuyor…' : (ctx.mission ? 'Yeniden Oku' : 'Drondan Oku');
    }
    bosAcik.textContent = ctx.canCommand
      ? 'Drona yüklü görevi okumak için düğmeye basın. Dron çevrimiçi olunca bir kez kendiliğinden denenir.'
      : 'Görevi okutmak için komut yetkisi gerekir. Yetkili bir kullanıcı okuttuğunda adımlar burada görünür.';
  }
  async function oku(sessiz) {
    if (okunuyor || !ctx.canCommand) return;
    okunuyor = true; dugmeCiz();
    let r; try { r = await ctx.readMission(); } catch (e) { r = { ok: false, error: String(e && e.message || e) }; }
    okunuyor = false; dugmeCiz();
    if (sessiz) return;
    if (r && r.ok) ctx.toast('Görev okundu: ' + fmt.sayi(r.count || 0) + ' öğe');
    else ctx.toast((r && r.error) || 'Görev okunamadı', true);
  }

  function listeKur() {
    const m = ctx.mission;
    ana.hidden = !m; bos.hidden = !!m; dugmeCiz();
    liste.textContent = ''; satirlar = new Map(); etkinSeq = -1; varisBitis = gorevBitis = null;
    if (!m) { gorev = null; return; }
    gorev = cozumle(m.items, ctx.d);
    for (const a of gorev.adimlar) {
      let k;
      if (a.nav || a.ev) {
        k = el('div', 'yk-gor-adim' + (a.ev ? ' evk' : ''));
        const no = el('div', 'yk-gor-no', a.ev ? 'EV' : String(a.seq)), sim = el('div', 'yk-gor-sim'); sim.appendChild(svg(a.simge));
        const govde = el('div', 'yk-gor-govde'), alt = [];
        if (!a.ev && a.cmd !== 20 && (a.z || a.cmd === 22)) alt.push('İrtifa ' + fmt.sayi(a.z) + ' m');
        const ek = ayrinti(a); if (ek) alt.push(ek + (a.cmd === 19 ? ' bekleme' : ''));
        if (a.ev && !a.konum) alt.push('konum yok');
        govde.append(el('div', 'yk-gor-ad', a.ad), el('div', 'yk-gor-alt', alt.join(' · ') || ' '));
        const olcu = el('div', 'yk-gor-olcu');
        if (!a.ev) {
          const b = el('div', 'yk-gor-bacak'), p = parca(a.bacak); yazBirim(b, a.bacak > 0.5 ? p[0] : '—', a.bacak > 0.5 ? p[1] : '');
          olcu.append(b, el('div', 'yk-gor-kum', 'Toplam ' + fmt.mesafe(a.kum)));
        }
        const il = el('div', 'yk-gor-ilerleme'), cubuk = el('div', 'yk-gor-cubuk'), dolu = el('i'), canli = el('div', 'yk-gor-canli');
        cubuk.appendChild(dolu); il.append(cubuk, canli);
        k.append(no, sim, govde, olcu, il);
        satirlar.set(a.seq, { a, kok: k, no, cubuk, dolu, canli });
      } else {
        k = el('div', 'yk-gor-ara');
        k.append(el('em', '', '#' + a.seq), svg(a.simge), el('span', '', a.ad));
        const ek = ayrinti(a); if (ek) k.appendChild(el('u', '', ek));
        satirlar.set(a.seq, { a, kok: k });
      }
      liste.appendChild(k);
    }
    if (gorev.adimlar.length <= 1 && !gorev.navSay) liste.appendChild(el('div', 'yk-gor-yok', 'Dronda yüklü görev adımı yok'));
    const at = m.at || (ctx.s && ctx.s.mission_at);
    okundu.textContent = at ? 'Okundu: ' + fmt.saat(at) : '';
    ozet.textContent = gorev.navSay + ' adım · ' + fmt.mesafe(gorev.toplam);
    yazBirim(dToplam, ...parca(gorev.toplam));
    siniflar(sonSeq, true); canliCiz();
  }

  function ortala(aninda) {
    const s = satirlar.get(etkinSeq); if (!s) return;
    const hedef = s.kok.offsetTop - (liste.clientHeight - s.kok.offsetHeight) / 2;
    liste.scrollTo({ top: Math.max(0, hedef), behavior: aninda || azHareket ? 'auto' : 'smooth' });
  }
  function siniflar(seq, aninda) {
    if (!gorev) return;
    etkinSeq = seq;
    for (const [n, s] of satirlar) {
      const tamam = seq >= 0 && n < seq, etkin = n === seq;
      s.kok.classList.toggle('tamam', tamam); s.kok.classList.toggle('etkin', etkin);
      if (s.no && !s.a.ev) s.no.textContent = tamam ? '✓' : String(n);
    }
    ortala(aninda);
    if (!aninda) setTimeout(() => ortala(false), 480);   // kart büyüme geçişi bitince yeniden ortala
  }

  // Durum paketinden canlı değerleri türetir (5 Hz); arada canliCiz() bunları yerel olarak akıtır.
  function durumIsle() {
    const s = ctx.s, d = ctx.d, canli = !!(s && s.online && s.telemetry && d);
    if (canli && !otoDenendi) {   // dron çevrimiçi olunca bir kez kendiliğinden oku (görev yoksa, yetki varsa)
      otoDenendi = true;
      setTimeout(() => { if (!ctx.mission && ctx.canCommand) oku(true); }, 1500);
    }
    if (!gorev) { son = null; return; }
    if (!gorev.evVar && d && (d.home_lat || d.home_lon)) { listeKur(); return durumIsle(); }   // ev konumu sonradan geldi: ilk bacağı hesapla
    if (!canli) { son = null; hizO = null; varisBitis = gorevBitis = null; uyar.hidden = true; return; }
    const seq = Number.isFinite(Number(d.mission_seq)) ? Number(d.mission_seq) : -1;
    if (seq !== sonSeq) { sonSeq = seq; varisBitis = null; siniflar(seq, false); }
    else if (etkinSeq !== seq) siniflar(seq, false);
    const adet = gorev.adimlar.length;
    uyar.hidden = !(Number(d.mission_count) > 0 && Number(d.mission_count) !== adet);   // 0 / boş: araç toplamı bildirmiyor (eski yazılım) → uyarı yok
    const gs = Math.max(0, Number(d.groundspeed) || 0);
    hizO = hizO === null ? gs : hizO + (gs - hizO) * 0.2;
    const wp = Number.isFinite(Number(d.wp_dist)) && d.wp_dist !== null ? Math.max(0, Number(d.wp_dist)) : null;
    const etkin = satirlar.get(seq), ea = etkin && etkin.a;
    let sonraki = 0, bekle = 0, tamamNav = 0, siradaki = null;
    for (const a of gorev.adimlar) {
      if (a.ev) continue;
      if (a.nav && a.seq < seq) tamamNav++;
      if (a.nav && a.seq > seq) sonraki += a.bacak;
      if (a.seq >= seq) bekle += a.bekle;
      if (a.nav && !siradaki && a.seq >= Math.max(seq, 1)) siradaki = a;
    }
    const etkinNav = !!(ea && ea.nav && seq > 0);
    const kalanM = seq <= 0 ? gorev.toplam : (etkinNav && wp !== null ? wp : 0) + sonraki;
    const hizli = hizO >= HIZ_ESIK, simdi = ctx.now();
    const yumusat = (eski, yeni) => (eski === null || Math.abs(yeni - eski) > 20) ? yeni : eski + (yeni - eski) * 0.15;
    varisBitis = hizli && etkinNav && wp !== null ? yumusat(varisBitis, simdi + wp / hizO) : null;
    gorevBitis = hizli ? yumusat(gorevBitis, simdi + kalanM / hizO + bekle) : null;
    son = { at: simdi, seq, wp: etkinNav ? wp : null, gs, kalanM, sonraki, etkinNav, tamamNav, siradaki, ea, armed: !!d.armed, ucus: Number(d.flight_s) || 0 };
  }

  function canliCiz() {
    if (!gorev) return;
    const c = son, simdi = ctx.now(), S = (e, v) => e.classList.toggle('soluk', v);
    // sıradaki nokta
    const sira = c ? c.siradaki : gorev.adimlar.find(a => a.nav);
    yaz(siraNo, sira ? '#' + sira.seq : ''); yaz(siraMetin, sira ? sira.ad : (c ? 'Görev tamamlandı' : '—'), true);
    const dt = c ? Math.min(3, Math.max(0, simdi - c.at)) : 0;
    const wp = c && c.wp !== null ? Math.max(0, c.wp - c.gs * dt) : null;   // paketler arasında yerel azaltma
    yazBirim(siraMes, ...parca(wp)); S(siraMes, wp === null);
    const vs = c && varisBitis !== null ? Math.max(0, varisBitis - simdi) : null;
    yaz(varisDeger, vs === null ? '—' : fmt.sure(vs), true); S(varisDeger, vs === null);
    // halka
    const tamam = c ? c.tamamNav : 0, oran = gorev.navSay ? tamam / gorev.navSay : 0;
    const hm = (c ? tamam : '—') + '/' + gorev.navSay;
    if (halkaSayi._m !== hm) { halkaSayi._m = hm; halkaSayi.textContent = c ? String(tamam) : '—'; halkaSayi.appendChild(el('small', '', '/' + gorev.navSay)); }
    halkaDolu.style.strokeDasharray = (oran * 100).toFixed(2) + ' 100';
    // toplamlar
    const kalanM = c ? (c.etkinNav && wp !== null ? wp + c.sonraki : c.kalanM) : null;
    yazBirim(dKalanM, ...parca(kalanM)); S(dKalanM, kalanM === null);
    const ks = c && gorevBitis !== null ? Math.max(0, gorevBitis - simdi) : null;
    yaz(dKalanS, ks === null ? '—' : fmt.sure(ks), true); S(dKalanS, ks === null);
    const gecen = c ? c.ucus + (c.armed ? dt : 0) : null;
    yaz(dGecen, gecen === null ? '—' : fmt.sure(gecen), true); S(dGecen, gecen === null);
    const tt = gecen !== null && ks !== null ? gecen + ks : null;
    yaz(dTahmin, tt === null ? '—' : fmt.sure(tt), true); S(dTahmin, tt === null);
    // etkin kartın ilerleme çubuğu
    const s = satirlar.get(etkinSeq);
    if (s && s.cubuk) {
      const belirli = !!(c && c.etkinNav && wp !== null && s.a.bacak > 1);
      s.cubuk.classList.toggle('belirsiz', !!c && !belirli);
      s.dolu.style.width = belirli ? (Math.min(1, Math.max(0, 1 - wp / s.a.bacak)) * 100).toFixed(1) + '%' : '0';
      yaz(s.canli, c && wp !== null && c.etkinNav ? fmt.mesafe(wp) + ' kaldı' : (c ? 'sürüyor' : '—'));
    }
  }

  ctx.on('mission', () => { listeKur(); durumIsle(); canliCiz(); });
  ctx.on('state', () => { durumIsle(); canliCiz(); });
  ctx.on('conn', bagli => { if (!bagli) { son = null; hizO = null; varisBitis = gorevBitis = null; canliCiz(); } });
  window.addEventListener('resize', () => ortala(true));
  setInterval(() => { if (!document.hidden) canliCiz(); }, 250);
  listeKur(); durumIsle(); canliCiz();
}
