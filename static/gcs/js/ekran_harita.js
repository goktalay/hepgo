// Yer Kontrol · Ekran 1 — HARİTA: Cesium üzerinde tek dron (3B ikon — sabit kanatta CAYMAZ gövdesi, hareketleri canlandırılır —, iz, yer izdüşümü,
// yüklü görev rotası, ev konumu, sıradaki nokta hattı) + Canlı Uçuş'taki harita kaynakları (Google, Bing, Esri, OSM, OpenTopoMap, Carto).
// Sözleşme: ekran.js başındaki yorum. Cesium, Canlı Uçuş (static/ops/index.html) ile aynı sürüm ve aynı bütünlük özetiyle CDN'den yüklenir.
export const baslik = 'HARİTA';

const CES = 'https://cdn.jsdelivr.net/npm/cesium@1.145.0/Build/Cesium/';
// Harita kaynakları: Canlı Uçuş'taki liste (static/ops/js/hepgo_patch_pre.js KARO_SABLON + hepgo_patch.js Bing) ile aynı adresler.
const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/', GOOGLE = 'https://mt1.google.com/vt/lyrs=';
const KAYNAK = {
  google: { ad: 'Google Uydu', url: GOOGLE + 's&x={x}&y={y}&z={z}', maks: 20, hak: '© Google' },
  google_hibrit: { ad: 'Google Hibrit (Uydu+Yol)', url: GOOGLE + 'y&hl=tr&x={x}&y={y}&z={z}', maks: 20, hak: '© Google' },
  google_yol: { ad: 'Google Yol', url: GOOGLE + 'm&hl=tr&x={x}&y={y}&z={z}', maks: 20, hak: '© Google' },
  google_arazi: { ad: 'Google Arazi', url: GOOGLE + 'p&hl=tr&x={x}&y={y}&z={z}', maks: 20, hak: '© Google' },
  bing: { ad: 'Bing Uydu', bing: 'a', maks: 19, hak: '© Microsoft Bing Maps' },
  bing_hibrit: { ad: 'Bing Hibrit (Uydu+Yol)', bing: 'h', maks: 19, hak: '© Microsoft Bing Maps' },
  esri: { ad: 'Esri Uydu', url: ESRI + 'World_Imagery/MapServer/tile/{z}/{y}/{x}', maks: 19, hak: 'Esri, Maxar, Earthstar Geographics' },
  esri_sokak: { ad: 'Esri Sokak', url: ESRI + 'World_Street_Map/MapServer/tile/{z}/{y}/{x}', maks: 19, hak: 'Esri' },
  esri_topo: { ad: 'Esri Topoğrafik', url: ESRI + 'World_Topo_Map/MapServer/tile/{z}/{y}/{x}', maks: 19, hak: 'Esri' },
  osm: { ad: 'OpenStreetMap', url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', maks: 19, hak: '© OpenStreetMap katkıcıları' },
  otm: { ad: 'OpenTopoMap', url: 'https://tile.opentopomap.org/{z}/{x}/{y}.png', maks: 17, hak: '© OpenTopoMap (CC-BY-SA), © OpenStreetMap' },
  carto_acik: { ad: 'Carto Açık', url: 'https://basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png', maks: 19, hak: '© OpenStreetMap, © CARTO' },
  carto_koyu: { ad: 'Carto Koyu', url: 'https://basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png', maks: 19, hak: '© OpenStreetMap, © CARTO' },
};
const ESKI_KAYNAK = { uydu: 'esri', hibrit: 'google_hibrit', sokak: 'osm', topo: 'esri_topo', koyu: 'carto_koyu' };   // önceki sürümde saklanan seçimler
const GOVDE = '/static/models/caymaz-sim.glb';                 // sabit kanat ikonu: CAYMAZ gövdesi (Canlı Uçuş'taki hepgo_govde.js ile aynı model)
// İzleme binası: gösterinin izlendiği yapı. Taban izleri uydu görüntüsünden çıkarıldı (köşeler [enlem, boylam]); yükseklikler varsayımdır.
const BINA = { ad: 'İZLEME BİNASI', lat: 37.6058578, lon: 33.4314117, merkez: [37.6057131, 33.4314609],
  bloklar: [
    { h: 9, k: [[37.605864, 33.4313294], [37.6058788, 33.4314984], [37.6057896, 33.4315306], [37.6057662, 33.4313482]] },
    { h: 6.5, k: [[37.6056727, 33.4313066], [37.60566, 33.4315386], [37.6055622, 33.4315306], [37.6055792, 33.4313026]] },
    { h: 5.5, k: [[37.6057131, 33.4315145], [37.6057046, 33.431709], [37.6056196, 33.4316996], [37.605626, 33.4315199]] },
    { h: 13, k: [[37.6057662, 33.4313965], [37.6057705, 33.4314689], [37.6056897, 33.4314743], [37.6056833, 33.4314018]] },
  ],
  zemin: [[37.605984, 33.4311725], [37.6059872, 33.4313066], [37.6057131, 33.4316486], [37.60549, 33.4316486], [37.6055006, 33.4311725]] };
const GORUS_NET_M = 1000, GORUS_SON_M = 2500;      // pencereden bakışta dron: bu mesafeye kadar net, sonrasında giderek silik, son mesafeden öte görünmez
const PIST_M = 40;      // iniş brandasının yerdeki yarıçapı (m)
const NAV = new Set([16, 17, 18, 19, 21, 22, 82, 84, 85]);     // konumu olan seyrüsefer komutları
const IZ_MAKS = 9000;

const STIL = `
.yk-har{position:absolute;inset:0}
.yk-har-harita{position:absolute;inset:0}
.yk-har .cesium-viewer-bottom{display:none}
.yk-har-ust{position:absolute;top:14px;left:14px;display:flex;gap:8px;z-index:3;flex-wrap:wrap}
.yk-har-grup{display:flex;background:rgba(10,17,25,.82);border:1px solid var(--cizgi2);border-radius:10px;overflow:hidden;backdrop-filter:blur(6px)}
.yk-har-grup button{border:0;background:none;color:var(--soluk2);font:inherit;font-size:13px;font-weight:600;padding:8px 13px;cursor:pointer;letter-spacing:.04em}
.yk-har-grup button+button{border-left:1px solid var(--cizgi)}
.yk-har-grup button:hover{color:var(--metin)}
.yk-har-grup button.secili{background:rgba(92,200,255,.16);color:var(--siyan)}
.yk-har-grup label{display:flex;align-items:center;padding:0 4px 0 12px;font-size:11px;font-weight:700;letter-spacing:.12em;color:var(--soluk2)}
.yk-har-grup select{border:0;background:transparent;color:var(--metin);font:inherit;font-size:13px;font-weight:600;padding:8px 10px 8px 4px;cursor:pointer;outline:none;max-width:46vw}
.yk-har-grup select option{background:#0a1119;color:#e8f0f6}
.yk-har-alt{position:absolute;left:50%;bottom:16px;transform:translateX(-50%);display:flex;gap:2px;z-index:3;background:rgba(10,17,25,.86);border:1px solid var(--cizgi2);
  border-radius:14px;padding:6px;backdrop-filter:blur(8px);box-shadow:0 12px 34px rgba(0,0,0,.5);max-width:calc(100% - 28px)}
.yk-har-kutu{min-width:clamp(78px,8.4vw,150px);padding:6px 14px;text-align:center;border-radius:9px}
.yk-har-kutu+.yk-har-kutu{border-left:1px solid var(--cizgi)}
.yk-har-kutu small{display:block;font-size:clamp(9px,1.05vh,12px);letter-spacing:.16em;color:var(--soluk2);margin-bottom:2px}
.yk-har-kutu b{font-size:clamp(17px,2.7vh,32px);font-variant-numeric:tabular-nums;font-weight:650;white-space:nowrap}
.yk-har-kutu b i{font-style:normal;font-size:.5em;color:var(--soluk2);margin-left:.25em;font-weight:500}
.yk-har-kutu.uyari b{color:var(--kehribar)} .yk-har-kutu.kotu b{color:var(--kotu)}
.yk-har-mesaj{position:absolute;top:14px;right:14px;z-index:3;max-width:38vw;background:rgba(10,17,25,.82);border:1px solid var(--cizgi2);border-radius:10px;padding:8px 13px;
  font-size:13px;color:var(--soluk2);backdrop-filter:blur(6px);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.yk-har-hak{position:absolute;right:8px;bottom:4px;z-index:2;font-size:10px;color:rgba(255,255,255,.55);text-shadow:0 1px 2px #000}
.yk-har.soluk .yk-har-alt{opacity:.55}
.yk-har-ok{position:absolute;top:clamp(58px,8vh,96px);left:50%;transform:translateX(-50%);z-index:3;display:flex;flex-direction:column;align-items:center;pointer-events:none;text-align:center;perspective:520px}
.yk-har-ok[hidden]{display:none}
.yk-har-ok-disk{width:clamp(72px,10.5vh,108px);aspect-ratio:1;border-radius:50%;position:relative;transform-style:preserve-3d;transform:rotateX(var(--egim,48deg));
  background:radial-gradient(circle at 50% 42%,rgba(92,200,255,.22),rgba(10,17,25,.8) 72%);border:1.5px solid rgba(150,220,255,.7);box-shadow:0 0 18px rgba(92,200,255,.35),inset 0 0 14px rgba(92,200,255,.28)}
.yk-har-ok-disk::after{content:"";position:absolute;inset:9%;border-radius:50%;border:1px dashed rgba(150,220,255,.35)}
.yk-har-ok-igne{position:absolute;inset:0;transform-style:preserve-3d;transform:rotateZ(var(--aci,0deg))}
.yk-har-ok-igne svg{position:absolute;left:17%;top:15%;width:66%;height:66%;overflow:visible}
.yk-har-ok-igne svg.golge{filter:blur(3px);opacity:.55}
.yk-har-ok b{margin-top:2px;font-size:clamp(15px,2.2vh,24px);font-weight:700;font-variant-numeric:tabular-nums;color:#fff;background:rgba(10,17,25,.82);border:1px solid var(--cizgi2);border-radius:8px;padding:1px 11px;white-space:nowrap}
.yk-har-pen{position:absolute;top:58px;right:14px;z-index:4;width:clamp(260px,27vw,520px);border-radius:12px;background:linear-gradient(160deg,#39424e,#161b22 40%,#2b333d);padding:6px;
  box-shadow:0 14px 34px rgba(0,0,0,.6),inset 0 0 0 1px rgba(255,255,255,.14)}
.yk-har-pen[hidden]{display:none}
.yk-har-pen header{display:flex;align-items:center;gap:8px;padding:2px 6px 6px;cursor:move;user-select:none;touch-action:none}
.yk-har-pen header b{font-size:11px;letter-spacing:.16em;color:#ffd58a;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.yk-har-pen header span{font-size:12px;font-weight:700;color:#e8f0f6;font-variant-numeric:tabular-nums;white-space:nowrap}
.yk-har-pen header button{border:0;background:none;color:#a5b2c6;font-size:17px;line-height:1;cursor:pointer;padding:0 2px}
.yk-har-pen-cam{position:relative;aspect-ratio:16/10;border-radius:5px;overflow:hidden;background:#0a1119;box-shadow:inset 0 0 0 2px #0b0f14}
.yk-har-pen-gor{position:absolute;inset:0;opacity:.999}      /* tam opak ikinci tuval bazı çizicilerde alttaki haritada siyah iz bırakıyor */
.yk-har-pen-gor .cesium-viewer,.yk-har-pen-gor .cesium-widget,.yk-har-pen-gor canvas{width:100%;height:100%}
.yk-har-pen-cam i{position:absolute;pointer-events:none}
.yk-har-pen-cam i.yansima{inset:0;background:linear-gradient(rgba(120,190,255,.09),rgba(120,190,255,.02));
  box-shadow:inset 0 0 38px rgba(0,0,0,.55)}
.yk-har-ok small{margin-top:3px;font-size:clamp(9px,1.1vh,12px);letter-spacing:.2em;font-weight:700;color:#ffd58a;text-shadow:0 1px 3px #000}
@media (max-width:900px){.yk-har-kutu{min-width:64px;padding:5px 8px}.yk-har-mesaj{display:none}}
`;

function yukle(etiket, oz) { return new Promise((coz, red) => { const e = document.createElement(etiket); Object.assign(e, oz); e.onload = coz; e.onerror = () => red(new Error('yüklenemedi')); document.head.appendChild(e); }); }
async function cesiumYukle() {
  if (window.Cesium) return window.Cesium;
  window.CESIUM_BASE_URL = CES;
  yukle('link', { rel: 'stylesheet', href: CES + 'Widgets/widgets.css', crossOrigin: 'anonymous', integrity: 'sha384-ghEeMdcWWzRv/BPeUcX835vcKDGrxvROXisl/Btpv3GeekBUXTSPVcFJpI1Tcrgp' }).catch(() => {});
  await yukle('script', { src: CES + 'Cesium.js', crossOrigin: 'anonymous', integrity: 'sha384-D1oR8FyBDsJWkPeydGJTh8nJg5/++9sqchzJuu+oGQPmgbwu3aJmoVj3BTowr6t6' });
  return window.Cesium;
}
const el = (etiket, sinif, metin) => { const e = document.createElement(etiket); if (sinif) e.className = sinif; if (metin !== undefined) e.textContent = metin; return e; };
const gecerli = (lat, lon) => Number.isFinite(lat) && Number.isFinite(lon) && (Math.abs(lat) > 1e-6 || Math.abs(lon) > 1e-6) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
function mesafe(a1, o1, a2, o2) { const R = 6371000, r = Math.PI / 180, x = Math.sin((a2 - a1) * r / 2), y = Math.sin((o2 - o1) * r / 2); return 2 * R * Math.asin(Math.sqrt(x * x + Math.cos(a1 * r) * Math.cos(a2 * r) * y * y)); }
const derece = v => (Math.abs(v) > 180 ? v / 1e7 : v);
const sakla = { al(k, v) { try { return localStorage.getItem('yk_har_' + k) || v; } catch { return v; } }, yaz(k, v) { try { localStorage.setItem('yk_har_' + k, v); } catch { /* yok */ } } };

export function init(kok, ctx) {
  ctx.css(STIL);
  const sar = el('div', 'yk-har'); kok.appendChild(sar);
  const harita = el('div', 'yk-har-harita'); sar.appendChild(harita);
  const ust = el('div', 'yk-har-ust'); sar.appendChild(ust);
  const mesaj = el('div', 'yk-har-mesaj'); mesaj.hidden = true; sar.appendChild(mesaj);
  const hak = el('div', 'yk-har-hak'); sar.appendChild(hak);
  const alt = el('div', 'yk-har-alt'); sar.appendChild(alt);
  // izleme binasını gösteren küçük 3B yön oku: harita düzlemine yatırılmış cam disk üstünde kalınlığı olan (katmanlı) ok
  const ok = el('div', 'yk-har-ok'); ok.hidden = true; sar.appendChild(ok);
  const disk = el('div', 'yk-har-ok-disk'), igne = el('div', 'yk-har-ok-igne'); disk.appendChild(igne); ok.appendChild(disk);
  { const YOL = 'M50 2 L80 92 L50 74 L20 92 Z', KAT = 9; let h = '<svg class="golge" viewBox="0 0 100 100" style="transform:translateZ(1px)"><path d="' + YOL + '" fill="#000"/></svg>';
    for (let i = 0; i < KAT; i++) h += '<svg viewBox="0 0 100 100" style="transform:translateZ(' + (4 + i * 1.5) + 'px)"><path d="' + YOL + '" fill="#9c3d06" stroke="#9c3d06" stroke-width="2" stroke-linejoin="round"/></svg>';
    h += '<svg viewBox="0 0 100 100" style="transform:translateZ(' + (4 + KAT * 1.5) + 'px)"><path d="M50 2 L20 92 L50 74 Z" fill="#ffc266"/><path d="M50 2 L80 92 L50 74 Z" fill="#ff7a1a"/><path d="' + YOL + '" fill="none" stroke="#fff3dc" stroke-width="2.5" stroke-linejoin="round"/></svg>';
    igne.innerHTML = h; }
  const okYazi = el('b'); ok.appendChild(okYazi); ok.appendChild(el('small', '', BINA.ad));
  const kutu = {};
  for (const [k, ad] of [['hiz', 'YER HIZI'], ['irtifa', 'İRTİFA'], ['yon', 'YÖN'], ['tirmanma', 'TIRMANMA'], ['ev', 'EVE UZAKLIK'], ['sonraki', 'SIRADAKİ NOKTA'], ['batarya', 'BATARYA'], ['gps', 'UYDU']]) {
    const d = el('div', 'yk-har-kutu'); d.appendChild(el('small', '', ad)); const b = el('b'); b.textContent = '—'; d.appendChild(b); alt.appendChild(d); kutu[k] = { d, b };
  }
  function yaz(k, deger, birim, sinif) {
    const q = kutu[k]; q.b.textContent = deger; if (birim && deger !== '—') { const i = el('i', '', birim); q.b.appendChild(i); }
    q.d.className = 'yk-har-kutu' + (sinif ? ' ' + sinif : '');
  }
  const bekle = el('div', 'yk-bos'); bekle.appendChild(el('b', '', 'Harita yükleniyor…')); sar.appendChild(bekle);

  cesiumYukle().then(C => kur(C)).catch(() => { bekle.innerHTML = ''; bekle.appendChild(el('b', '', 'Harita yüklenemedi')); bekle.appendChild(el('span', '', 'Harita kitaplığına (cdn.jsdelivr.net) erişilemiyor. İnternet bağlantısını denetleyip sayfayı yenileyin.')); });

  function kur(C) {
    bekle.remove();
    C.Ion.defaultAccessToken = '';
    let kaynak = sakla.al('kaynak', 'google_hibrit'); kaynak = ESKI_KAYNAK[kaynak] || kaynak; if (!KAYNAK[kaynak]) kaynak = 'google_hibrit';
    const saglayici = q => (q.bing
      ? new C.UrlTemplateImageryProvider({     // Bing karo adresi "quadkey" ister
        url: 'https://ecn.t{s}.tiles.virtualearth.net/tiles/' + q.bing + '{q}.jpeg?g=1&mkt=tr-TR', subdomains: ['0', '1', '2', '3'], minimumLevel: 1, maximumLevel: q.maks,
        customTags: { q(ip, x, y, level) { let a = ''; for (let i = level; i > 0; i--) { const m = 1 << (i - 1); a += ((x & m) ? 1 : 0) + ((y & m) ? 2 : 0); } return a; } } })
      : new C.UrlTemplateImageryProvider({ url: q.url, maximumLevel: q.maks }));
    const katman = k => new C.ImageryLayer(saglayici(KAYNAK[k]));
    const v = new C.Viewer(harita, {
      baseLayer: katman(kaynak), baseLayerPicker: false, geocoder: false, timeline: false, animation: false, homeButton: false, sceneModePicker: false,
      navigationHelpButton: false, fullscreenButton: false, infoBox: false, selectionIndicator: false, terrainProvider: new C.EllipsoidTerrainProvider(),
      requestRenderMode: false, shadows: false,
    });
    v.scene.globe.depthTestAgainstTerrain = false;
    v.scene.skyAtmosphere.show = true; v.scene.fog.enabled = true;
    v.clock.shouldAnimate = false;
    hak.textContent = KAYNAK[kaynak].hak;

    // ---- üst düğmeler: kamera kipi + harita kaynağı
    let kip = sakla.al('kip', 'takip'), v2 = null;
    const gKip = el('div', 'yk-har-grup'), gKay = el('div', 'yk-har-grup'); ust.append(gKip, gKay);
    const kipDugme = {};
    for (const [k, ad] of [['takip', 'TAKİP'], ['serbest', 'SERBEST'], ['tumu', 'TÜMÜNÜ GÖSTER'], ['bina', 'BİNA']]) {
      const b = el('button', '', ad); b.type = 'button'; b.onclick = () => kipSec(k); gKip.appendChild(b); kipDugme[k] = b;
    }
    const sec = el('select'); sec.id = 'yk-har-kaynak'; sec.title = 'Harita kaynağı';
    const etiket = el('label', '', 'HARİTA'); etiket.htmlFor = sec.id; gKay.append(etiket, sec);
    for (const k of Object.keys(KAYNAK)) { const o = el('option', '', KAYNAK[k].ad); o.value = k; sec.appendChild(o); }
    sec.value = kaynak;
    sec.onchange = () => {
      const k = sec.value; if (!KAYNAK[k]) return;
      kaynak = k; sakla.yaz('kaynak', k); v.imageryLayers.removeAll(); v.imageryLayers.add(katman(k)); if (v2) { v2.imageryLayers.removeAll(); v2.imageryLayers.add(katman(k)); } hak.textContent = KAYNAK[k].hak; sec.blur();
    };

    // ---- dron: yumuşatılmış konum / yönelim
    const hedef = { lat: null, lon: null, alt: 0, h: 0, p: 0, r: 0 }, simdi = { lat: null, lon: null, alt: 0, h: 0, p: 0, r: 0 };
    let renk = C.Color.fromCssColorString(ctx.drone.color || '#2f81f7'), tip = null, dron = null, ilkOdak = false;
    const konum = () => C.Cartesian3.fromDegrees(simdi.lon, simdi.lat, Math.max(0, simdi.alt));
    // Sabit kanat: CAYMAZ gövdesi. Modelde burun glTF +Z (Cesium model ekseni +X) → Cesium yön tanımı doğrudan uygulanır (yön 0 = doğu, o yüzden -90°).
    // Pervane motor çalışırken (ARM + gaz) döner; elevonlar yatış / yunuslama değişimine göre oynar (servo çıkışı telemetride yok → hareketten türetilir).
    // Çok rotorlu: Canlı Uçuş'taki quad ikonu (kendi eksen kuralıyla).
    const can = { armed: false, gaz: 0, pervane: 0, eL: 0, eR: 0 };
    const X1 = C.Cartesian3.UNIT_X, Z1 = C.Cartesian3.UNIT_Z;
    function dronKur() {
      const t = ctx.drone.vehicle === 'plane' ? 'caymaz' : 'quad';
      if (dron && t === tip) return;
      if (dron) v.entities.remove(dron);
      tip = t;
      const ucak = t === 'caymaz';
      dron = v.entities.add({
        position: new C.CallbackProperty(() => (simdi.lat === null ? undefined : konum()), false),
        orientation: new C.CallbackProperty(() => (simdi.lat === null ? undefined
          : C.Transforms.headingPitchRollQuaternion(konum(), new C.HeadingPitchRoll(C.Math.toRadians(simdi.h - (ucak ? 90 : 0)), C.Math.toRadians(simdi.p), C.Math.toRadians(simdi.r)))), false),
        model: { uri: ucak ? GOVDE : '/static/ops/models/quad.glb', scale: ucak ? 12 : 1.5, minimumPixelSize: ucak ? 150 : 110, maximumScale: 6000, colorBlendMode: C.ColorBlendMode.MIX,
          colorBlendAmount: ucak ? 0.35 : 0.55, color: new C.CallbackProperty(() => renk, false), silhouetteColor: C.Color.WHITE.withAlpha(0.85), silhouetteSize: 1.2 },
        label: { text: new C.CallbackProperty(() => ctx.drone.name || '', false), font: '600 17px "Segoe UI",sans-serif', fillColor: C.Color.WHITE, outlineColor: C.Color.BLACK, outlineWidth: 4,
          style: C.LabelStyle.FILL_AND_OUTLINE, pixelOffset: new C.Cartesian2(0, -78), disableDepthTestDistance: Number.POSITIVE_INFINITY, showBackground: true,
          backgroundColor: new C.Color(0.04, 0.07, 0.1, 0.78), backgroundPadding: new C.Cartesian2(9, 6) },
        viewFrom: new C.Cartesian3(-260, -260, 190),
      });
      if (ucak) {
        const don = (eksen, f) => ({ rotation: new C.CallbackProperty(() => C.Quaternion.fromAxisAngle(eksen, f()), false) });
        try { dron.model.nodeTransformations = { prop: don(Z1, () => can.pervane), elevon_l: don(X1, () => can.eL), elevon_r: don(X1, () => can.eR) }; } catch { /* eski Cesium: gövde yine görünür */ }
      }
      if (kip === 'takip' && simdi.lat !== null) v.trackedEntity = dron;
      if (v2) dron2Kur();
    }
    // iz (hava) + yer izdüşümü + dikme
    const iz = [], izYer = [];
    let sonIz = null;
    function izEkle(lat, lon, alt) {
      if (!gecerli(lat, lon)) return;
      if (sonIz && mesafe(sonIz[0], sonIz[1], lat, lon) < 1.5 && Math.abs((sonIz[2] || 0) - (alt || 0)) < 1) return;
      sonIz = [lat, lon, alt || 0];
      iz.push(C.Cartesian3.fromDegrees(lon, lat, Math.max(0, alt || 0))); izYer.push(C.Cartesian3.fromDegrees(lon, lat, 0));
      if (iz.length > IZ_MAKS) { iz.splice(0, iz.length - IZ_MAKS); izYer.splice(0, izYer.length - IZ_MAKS); }
    }
    v.entities.add({ polyline: { positions: new C.CallbackProperty(() => iz.slice(), false), width: 4, material: new C.PolylineGlowMaterialProperty({ glowPower: 0.22, color: new C.CallbackProperty(() => renk, false) }) } });
    v.entities.add({ polyline: { positions: new C.CallbackProperty(() => izYer.slice(), false), width: 2, material: new C.ColorMaterialProperty(new C.CallbackProperty(() => renk.withAlpha(0.35), false)) } });
    v.entities.add({ polyline: { positions: new C.CallbackProperty(() => (simdi.lat === null ? [] : [konum(), C.Cartesian3.fromDegrees(simdi.lon, simdi.lat, 0)]), false), width: 1.5,
      material: new C.PolylineDashMaterialProperty({ color: C.Color.WHITE.withAlpha(0.6), dashLength: 10 }) } });
    // ---- izleme binası: koyu cam gövde, açık çatı levhası, ışıklı kat şeritleri ve köşeler, çevresinde nabız atan halka, tepesinde ışık sütunu
    const binaMerkez = C.Cartesian3.fromDegrees(BINA.merkez[1], BINA.merkez[0], 0);
    {
      const rk = x => C.Color.fromCssColorString(x), camMavi = rk('#7fd6ff'), altin = rk('#ffd58a');
      const duz = k => C.Cartesian3.fromDegreesArray(k.flatMap(([la, lo]) => [lo, la]));
      const halka = (k, z) => C.Cartesian3.fromDegreesArrayHeights(k.concat([k[0]]).flatMap(([la, lo]) => [lo, la, z]));
      const cizgi = (positions, width, color, parlak) => v.entities.add({ polyline: { positions, width, material: parlak ? new C.PolylineGlowMaterialProperty({ glowPower: 0.25, color }) : color } });
      v.entities.add({ polygon: { hierarchy: duz(BINA.zemin), height: 0.15, material: camMavi.withAlpha(0.10) } });
      cizgi(halka(BINA.zemin, 0.2), 2, camMavi.withAlpha(0.7));
      for (const b of BINA.bloklar) {
        v.entities.add({ polygon: { hierarchy: duz(b.k), height: 0.2, extrudedHeight: b.h, material: rk('#12293d').withAlpha(0.94) } });
        v.entities.add({ polygon: { hierarchy: duz(b.k), height: b.h, extrudedHeight: b.h + 0.4, material: rk('#eef7ff') } });
        for (let z = 2.2; z < b.h - 0.8; z += 3) cizgi(halka(b.k, z), 3, camMavi.withAlpha(0.85));      // kat şeritleri (cam bantları)
        cizgi(halka(b.k, b.h + 0.45), 5, C.Color.WHITE, true);
        cizgi(halka(b.k, 0.25), 2, camMavi.withAlpha(0.6));
        for (const [la, lo] of b.k) cizgi(C.Cartesian3.fromDegreesArrayHeights([lo, la, 0.2, lo, la, b.h + 0.4]), 1.5, C.Color.WHITE.withAlpha(0.75));
      }
      // çevre halkaları (nabız) + ışık sütunu
      const cember = y => { const a = [], kLat = 111320, kLon = 111320 * Math.cos(BINA.merkez[0] * Math.PI / 180); for (let i = 0; i <= 72; i++) { const t = i / 72 * 2 * Math.PI; a.push(BINA.merkez[1] + Math.sin(t) * y / kLon, BINA.merkez[0] + Math.cos(t) * y / kLat, 0.3); } return C.Cartesian3.fromDegreesArrayHeights(a); };
      const nabiz = f => new C.CallbackProperty(() => altin.withAlpha(0.35 + 0.45 * (0.5 + 0.5 * Math.sin(performance.now() / 520 + f))), false);
      v.entities.add({ polyline: { positions: cember(42), width: 4, material: new C.PolylineGlowMaterialProperty({ glowPower: 0.3, color: nabiz(0) }) } });
      v.entities.add({ polyline: { positions: cember(58), width: 2, material: new C.ColorMaterialProperty(nabiz(1.6)) } });
      const tepe = Math.max(...BINA.bloklar.map(b => b.h));
      cizgi(C.Cartesian3.fromDegreesArrayHeights([BINA.merkez[1], BINA.merkez[0], tepe, BINA.merkez[1], BINA.merkez[0], tepe + 150]), 9, altin.withAlpha(0.8), true);
      v.entities.add({ position: C.Cartesian3.fromDegrees(BINA.merkez[1], BINA.merkez[0], tepe + 14),
        label: { text: '★  ' + BINA.ad, font: '700 17px "Segoe UI",sans-serif', fillColor: altin, outlineColor: C.Color.BLACK, outlineWidth: 4, style: C.LabelStyle.FILL_AND_OUTLINE,
          showBackground: true, backgroundColor: new C.Color(0.04, 0.07, 0.1, 0.85), backgroundPadding: new C.Cartesian2(11, 7), disableDepthTestDistance: Number.POSITIVE_INFINITY,
          verticalOrigin: C.VerticalOrigin.BOTTOM } });
    }
    // ev
    let evKonum = null;
    const ev = v.entities.add({ show: false, position: new C.CallbackProperty(() => evKonum, false),
      point: { pixelSize: 15, color: C.Color.fromCssColorString('#57D08A'), outlineColor: C.Color.WHITE, outlineWidth: 2, disableDepthTestDistance: Number.POSITIVE_INFINITY },
      label: { text: 'EV', font: '700 14px "Segoe UI",sans-serif', fillColor: C.Color.WHITE, outlineColor: C.Color.BLACK, outlineWidth: 3, style: C.LabelStyle.FILL_AND_OUTLINE,
        pixelOffset: new C.Cartesian2(0, -20), disableDepthTestDistance: Number.POSITIVE_INFINITY } });
    // görev
    let gorevVarlik = [], gorevNokta = [], etkinSeq = null, evAlt = 0, pist = null;      // pist: görevin konumu olan son noktası
    const pistResmi = (() => {      // iniş brandası: turuncu daire, beyaz çerçeve, ortada H
      const cv = document.createElement('canvas'); cv.width = cv.height = 512; const c = cv.getContext('2d');
      c.beginPath(); c.arc(256, 256, 250, 0, 7); c.fillStyle = '#ffffff'; c.fill();
      c.beginPath(); c.arc(256, 256, 222, 0, 7); c.fillStyle = '#ff6a00'; c.fill();
      c.beginPath(); c.arc(256, 256, 176, 0, 7); c.lineWidth = 12; c.strokeStyle = 'rgba(255,255,255,.9)'; c.stroke();
      c.fillStyle = '#ffffff'; c.fillRect(160, 132, 52, 248); c.fillRect(300, 132, 52, 248); c.fillRect(160, 230, 192, 52);
      return cv;
    })();
    const sonrakiHat = v.entities.add({ polyline: { positions: new C.CallbackProperty(() => {
      const n = gorevNokta.find(q => q.seq === etkinSeq); return (n && simdi.lat !== null) ? [konum(), n.poz] : [];
    }, false), width: 2.5, material: new C.PolylineDashMaterialProperty({ color: C.Color.fromCssColorString('#F2B24A'), dashLength: 14 }) } });
    function gorevCiz() {
      for (const e of gorevVarlik) v.entities.remove(e);
      gorevVarlik = []; gorevNokta = []; pist = null;
      const m = ctx.mission; if (!m || !m.items) return;
      for (const it of m.items) {
        if (!NAV.has(Number(it.command))) continue;
        const lat = derece(Number(it.x)), lon = derece(Number(it.y)); if (!gecerli(lat, lon)) continue;
        let z = Number(it.z) || 0; if (Number(it.frame) === 0 || Number(it.frame) === 5) z -= evAlt;      // mutlak irtifa → eve göre
        gorevNokta.push({ seq: Number(it.seq) + 1, cmd: Number(it.command), lat, lon, poz: C.Cartesian3.fromDegrees(lon, lat, Math.max(0, z)), yer: C.Cartesian3.fromDegrees(lon, lat, 0) });
      }
      if (!gorevNokta.length) return;
      const rota = gorevNokta.map(q => q.poz);
      gorevVarlik.push(v.entities.add({ polyline: { positions: rota, width: 3, material: C.Color.fromCssColorString('#F2B24A').withAlpha(0.9) } }));
      gorevVarlik.push(v.entities.add({ polyline: { positions: gorevNokta.map(q => q.yer), width: 1.5, material: C.Color.fromCssColorString('#F2B24A').withAlpha(0.3) } }));
      for (const q of gorevNokta) {
        gorevVarlik.push(v.entities.add({ polyline: { positions: [q.poz, q.yer], width: 1, material: C.Color.WHITE.withAlpha(0.28) } }));
        const e = v.entities.add({ position: q.poz,
          point: { pixelSize: new C.CallbackProperty(() => (q.seq === etkinSeq ? 20 : 13), false), outlineColor: C.Color.WHITE, outlineWidth: 2, disableDepthTestDistance: Number.POSITIVE_INFINITY,
            color: new C.CallbackProperty(() => (q.seq === etkinSeq ? C.Color.fromCssColorString('#F2B24A') : (etkinSeq !== null && q.seq < etkinSeq ? C.Color.fromCssColorString('#3a4a5a') : C.Color.fromCssColorString('#0E1720'))), false) },
          label: { text: (q.cmd === 22 || q.cmd === 84 ? 'K' : q.cmd === 21 || q.cmd === 85 ? 'İ' : String(q.seq)), font: '700 14px "Segoe UI",sans-serif', fillColor: C.Color.WHITE, outlineColor: C.Color.BLACK,
            outlineWidth: 3, style: C.LabelStyle.FILL_AND_OUTLINE, pixelOffset: new C.Cartesian2(0, -22), disableDepthTestDistance: Number.POSITIVE_INFINITY } });
        gorevVarlik.push(e);
      }
      // son nokta: yerde büyük H iniş brandası (uzaktan da seçilsin diye uzaklaşınca ekranda sabit boyutlu simge)
      pist = gorevNokta[gorevNokta.length - 1];
      gorevVarlik.push(v.entities.add({ position: pist.yer, ellipse: { semiMajorAxis: PIST_M, semiMinorAxis: PIST_M, height: 0.4, material: new C.ImageMaterialProperty({ image: pistResmi, transparent: true }) } }));
      gorevVarlik.push(v.entities.add({ position: pist.yer, billboard: { image: pistResmi, width: 78, height: 78, disableDepthTestDistance: Number.POSITIVE_INFINITY,
        distanceDisplayCondition: new C.DistanceDisplayCondition(PIST_M * 45, Number.MAX_VALUE) } }));
    }

    function kipSec(k) {
      if (k === 'bina') {      // izleme binasına yakın bakış
        v.trackedEntity = undefined;
        v.camera.flyToBoundingSphere(new C.BoundingSphere(binaMerkez, 45), { duration: 1.4, offset: new C.HeadingPitchRange(C.Math.toRadians(35), C.Math.toRadians(-24), 210) });
        k = 'serbest';
      }
      if (k === 'tumu') {
        v.trackedEntity = undefined;
        const noktalar = iz.slice(-600).concat(gorevNokta.map(q => q.poz)); if (evKonum) noktalar.push(evKonum); noktalar.push(binaMerkez); if (simdi.lat !== null) noktalar.push(konum());
        if (noktalar.length) { const kure = C.BoundingSphere.fromPoints(noktalar); kure.radius = Math.max(kure.radius, 120); v.camera.flyToBoundingSphere(kure, { duration: 1.2, offset: new C.HeadingPitchRange(0, C.Math.toRadians(-55), kure.radius * 3.2) }); }
        k = 'serbest';
      }
      kip = k; sakla.yaz('kip', k);
      for (const x of Object.keys(kipDugme)) kipDugme[x].classList.toggle('secili', x === k);
      if (k === 'takip') { if (dron && simdi.lat !== null) v.trackedEntity = dron; } else v.trackedEntity = undefined;
    }
    kipSec(kip === 'takip' ? 'takip' : 'serbest');

    // ---- pencere görünümü: izleme binasının penceresinden drona bakan birinin gördüğü (ayrı küçük sahne; kamera binada sabit, hep drona döner)
    const pen = el('div', 'yk-har-pen'); sar.appendChild(pen);
    pen.innerHTML = '<header><b>' + BINA.ad + ' · PENCEREDEN</b><span></span><button type="button" title="Kapat">×</button></header><div class="yk-har-pen-cam"><div class="yk-har-pen-gor"></div><i class="yansima"></i></div>';
    const penYazi = pen.querySelector('span'), penGor = pen.querySelector('.yk-har-pen-gor'), penDugme = el('button', '', 'PENCERE'); penDugme.type = 'button';
    const gPen = el('div', 'yk-har-grup'); gPen.appendChild(penDugme); ust.appendChild(gPen);
    const GOZ_M = 7, goz = C.Cartesian3.fromDegrees(BINA.lon, BINA.lat, GOZ_M), gozDik = C.Ellipsoid.WGS84.geodeticSurfaceNormal(goz);
    let dron2 = null, tip2 = null, netlik = 1;      // netlik: dronun pencereden görünürlüğü (1 net … 0 görünmez)
    function dron2Kur() {
      if (!v2 || !tip || tip === tip2) return;
      if (dron2) v2.entities.remove(dron2);
      tip2 = tip; const ucak = tip === 'caymaz';
      dron2 = v2.entities.add({
        position: new C.CallbackProperty(() => (simdi.lat === null ? undefined : konum()), false),
        orientation: new C.CallbackProperty(() => (simdi.lat === null ? undefined
          : C.Transforms.headingPitchRollQuaternion(konum(), new C.HeadingPitchRoll(C.Math.toRadians(simdi.h - (ucak ? 90 : 0)), C.Math.toRadians(simdi.p), C.Math.toRadians(simdi.r)))), false),
        model: { uri: ucak ? GOVDE : '/static/ops/models/quad.glb', scale: ucak ? 12 : 1.5, minimumPixelSize: 96, maximumScale: 6000, colorBlendMode: C.ColorBlendMode.MIX, colorBlendAmount: ucak ? 0.35 : 0.55,
          color: new C.CallbackProperty(() => renk.withAlpha(netlik), false), silhouetteColor: new C.CallbackProperty(() => C.Color.WHITE.withAlpha(0.85 * netlik), false), silhouetteSize: 1 } });
      if (ucak) { const don = (eksen, f) => ({ rotation: new C.CallbackProperty(() => C.Quaternion.fromAxisAngle(eksen, f()), false) });
        try { dron2.model.nodeTransformations = { prop: don(Z1, () => can.pervane), elevon_l: don(X1, () => can.eL), elevon_r: don(X1, () => can.eR) }; } catch { /* gövde yine görünür */ } }
    }
    function penKur() {
      v2 = new C.Viewer(penGor, { baseLayer: katman(kaynak), baseLayerPicker: false, geocoder: false, timeline: false, animation: false, homeButton: false, sceneModePicker: false,
        navigationHelpButton: false, fullscreenButton: false, infoBox: false, selectionIndicator: false, terrainProvider: new C.EllipsoidTerrainProvider(), requestRenderMode: false, shadows: false, targetFrameRate: 24 });
      v2.scene.screenSpaceCameraController.enableInputs = false; v2.clock.shouldAnimate = false; v2.scene.globe.depthTestAgainstTerrain = false;
      v2.camera.frustum.fov = C.Math.toRadians(42);
      v2.entities.add({ polyline: { positions: new C.CallbackProperty(() => iz.slice(), false), width: 3, material: new C.PolylineGlowMaterialProperty({ glowPower: 0.22, color: new C.CallbackProperty(() => renk.withAlpha(0.25 + 0.75 * netlik), false) }) } });
      const yon = new C.Cartesian3(), sag = new C.Cartesian3(), yukari = new C.Cartesian3();
      let sonMetin = '';
      v2.scene.preRender.addEventListener(() => {
        // dron yokken / çok yakınken: binanın önüne, ufka doğru bakılır
        const hedefP = simdi.lat !== null ? konum() : C.Cartesian3.fromDegrees(BINA.lon, BINA.lat + 0.01, GOZ_M);
        C.Cartesian3.subtract(hedefP, goz, yon); const uz = C.Cartesian3.magnitude(yon); if (uz < 1) return;
        C.Cartesian3.normalize(yon, yon); C.Cartesian3.cross(yon, gozDik, sag); if (C.Cartesian3.magnitude(sag) < 1e-6) return;
        C.Cartesian3.normalize(sag, sag); C.Cartesian3.cross(sag, yon, yukari);
        v2.camera.setView({ destination: goz, orientation: { direction: yon, up: yukari } });
        const yuk = simdi.lat !== null ? C.Math.toDegrees(Math.asin(Math.max(-1, Math.min(1, C.Cartesian3.dot(yon, gozDik))))) : null;
        netlik = simdi.lat === null || uz >= GORUS_SON_M ? 0 : uz <= GORUS_NET_M ? 1 : 0.07 + 0.93 * (1 - (uz - GORUS_NET_M) / (GORUS_SON_M - GORUS_NET_M)) ** 2;
        if (dron2 && dron2.show !== netlik > 0) dron2.show = netlik > 0;
        const metin = simdi.lat !== null ? ctx.fmt.mesafe(uz) + ' · ' + (yuk >= 0 ? '↑ ' : '↓ ') + Math.abs(Math.round(yuk)) + '°' + (netlik === 0 ? ' · görüş dışı' : netlik < 1 ? ' · silik' : '') : '';
        if (metin !== sonMetin) { sonMetin = metin; penYazi.textContent = metin; }
      });
      dron2Kur();
    }
    function penGoster(acik) {
      pen.hidden = !acik; penDugme.classList.toggle('secili', acik); sakla.yaz('pencere', acik ? '1' : '0');
      if (acik && !v2) penKur();
      if (v2) v2.useDefaultRenderLoop = acik && !document.hidden;
    }
    penDugme.onclick = () => penGoster(pen.hidden); pen.querySelector('button').onclick = () => penGoster(false);
    { // başlığından sürüklenir
      const bas = pen.querySelector('header'); let s0 = null;
      bas.addEventListener('pointerdown', e => { if (e.target.tagName === 'BUTTON') return; const r = pen.getBoundingClientRect(), k = sar.getBoundingClientRect(); s0 = { x: e.clientX - r.left, y: e.clientY - r.top, kx: k.left, ky: k.top, kw: k.width, kh: k.height, w: r.width, h: r.height }; bas.setPointerCapture(e.pointerId); });
      bas.addEventListener('pointermove', e => { if (!s0) return; pen.style.right = 'auto'; pen.style.left = Math.max(0, Math.min(s0.kw - s0.w, e.clientX - s0.kx - s0.x)) + 'px'; pen.style.top = Math.max(0, Math.min(s0.kh - s0.h, e.clientY - s0.ky - s0.y)) + 'px'; });
      bas.addEventListener('pointerup', () => { s0 = null; });
    }
    penGoster(sakla.al('pencere', '1') !== '0');

    // ---- yumuşatma döngüsü
    let onceki = performance.now();
    const aci = (a, b, k) => { let f = ((b - a + 540) % 360) - 180; return (a + f * k + 360) % 360; };
    const hiz = { n: 0, e: 0, d: 0, an: 0, canli: false };      // son paketteki hız (kuzey, doğu m/sn; tırmanma m/sn) + paketin geldiği an
    v.scene.preUpdate.addEventListener(() => {
      const t = performance.now(), dt = Math.min(0.5, (t - onceki) / 1000); onceki = t;
      if (hedef.lat === null) return;
      // paketler arası (~5 Hz) ara kestirim: son hızla en çok 1 sn ileri taşınır → ikon kesik kesik değil akarak uçar
      const ileri = hiz.canli ? Math.min(1, (t - hiz.an) / 1000) : 0, kLat = 111320, kLon = 111320 * Math.cos(hedef.lat * Math.PI / 180) || 1;
      const hLat = hedef.lat + hiz.n * ileri / kLat, hLon = hedef.lon + hiz.e * ileri / kLon, hAlt = hedef.alt + hiz.d * ileri;
      if (simdi.lat === null || mesafe(simdi.lat, simdi.lon, hLat, hLon) > 800) { Object.assign(simdi, hedef); return; }
      const k = 1 - Math.exp(-dt * 6);
      simdi.lat += (hLat - simdi.lat) * k; simdi.lon += (hLon - simdi.lon) * k; simdi.alt += (hAlt - simdi.alt) * k;
      const r0 = simdi.r, p0 = simdi.p;
      simdi.h = aci(simdi.h, hedef.h, k); simdi.p += (hedef.p - simdi.p) * k; simdi.r += (hedef.r - simdi.r) * k;
      // canlandırma: pervane devri gazla artar; elevonlar yatış / yunuslama hızına göre (sağa yatarken sağ elevon yukarı, burun kalkarken ikisi yukarı)
      if (can.armed && can.gaz > 3) can.pervane = (can.pervane + dt * (18 + can.gaz * 0.5)) % (2 * Math.PI);
      if (dt > 0) {
        const sinir = x => Math.max(-0.42, Math.min(0.42, x)), rH = (simdi.r - r0) / dt, pH = (simdi.p - p0) / dt, y = 1 - Math.exp(-dt * 8);
        const canli = hiz.canli ? 1 : 0;
        can.eL += (sinir((pH * 0.9 - rH * 0.7) * Math.PI / 180) * canli - can.eL) * y; can.eR += (sinir((pH * 0.9 + rH * 0.7) * Math.PI / 180) * canli - can.eR) * y;
      }
    });
    // yön oku: her karede dron → izleme binası kerterizi − kameranın baktığı yön; disk kameranın eğimi kadar yatar (harita düzlemiyle aynı görünür)
    let okAci = null, okEgim = null, okMetin = '';
    v.scene.postRender.addEventListener(() => {
      const goster = simdi.lat !== null; if (ok.hidden === goster) ok.hidden = !goster;
      if (!goster) return;
      const r = Math.PI / 180, a1 = simdi.lat * r, a2 = BINA.lat * r, dl = (BINA.lon - simdi.lon) * r;
      const kert = Math.atan2(Math.sin(dl) * Math.cos(a2), Math.cos(a1) * Math.sin(a2) - Math.sin(a1) * Math.cos(a2) * Math.cos(dl)) / r;
      const aci = Math.round((kert - C.Math.toDegrees(v.camera.heading) + 720) % 360), egim = Math.round(Math.max(0, Math.min(52, 90 + C.Math.toDegrees(v.camera.pitch))));
      if (aci !== okAci) { okAci = aci; igne.style.setProperty('--aci', aci + 'deg'); }
      if (egim !== okEgim) { okEgim = egim; disk.style.setProperty('--egim', egim + 'deg'); }
      const metin = ctx.fmt.mesafe(mesafe(simdi.lat, simdi.lon, BINA.lat, BINA.lon));
      if (metin !== okMetin) { okMetin = metin; okYazi.textContent = metin; }
    });

    function durum(s) {
      const d = s && s.d, canli = !!(s && s.online && s.telemetry && d);
      sar.classList.toggle('soluk', !canli);
      if (!canli) { hiz.canli = false; can.armed = false; }
      if (d && gecerli(d.lat, d.lon)) {
        hedef.lat = d.lat; hedef.lon = d.lon; hedef.alt = Number(d.alt_rel) || 0; hedef.h = Number(d.hdg ?? d.yaw) || 0; hedef.p = Number(d.pitch) || 0; hedef.r = Number(d.roll) || 0;
        if (canli) izEkle(d.lat, d.lon, hedef.alt);
        const sy = x => (Number.isFinite(Number(x)) ? Number(x) : 0);
        hiz.n = sy(d.vx); hiz.e = sy(d.vy); hiz.d = sy(d.climb); hiz.an = performance.now(); hiz.canli = canli && !!d.armed && Math.hypot(hiz.n, hiz.e) > 0.5;
        can.armed = canli && !!d.armed; can.gaz = sy(d.throttle);
        if (!ilkOdak) {
          ilkOdak = true; Object.assign(simdi, hedef); dronKur();
          if (kip === 'takip') v.trackedEntity = dron;
          else v.camera.flyTo({ destination: C.Cartesian3.fromDegrees(d.lon, d.lat, 900), duration: 0 });
        }
      }
      if (d && gecerli(d.home_lat, d.home_lon)) { evKonum = C.Cartesian3.fromDegrees(d.home_lon, d.home_lat, 0); ev.show = true; const ha = Number(d.home_alt) || 0; if (Math.abs(ha - evAlt) > 0.5) { evAlt = ha; gorevCiz(); } }
      const yeniSeq = d && d.mission_seq !== null && d.mission_seq !== undefined ? Number(d.mission_seq) : null;
      etkinSeq = canli ? yeniSeq : null;
      const f = ctx.fmt;
      yaz('hiz', canli ? f.sayi(d.groundspeed, 1) : '—', 'm/sn');
      yaz('irtifa', canli ? f.sayi(d.alt_rel, 0) : '—', 'm');
      yaz('yon', canli && d.hdg !== null && d.hdg !== undefined ? String(Math.round(d.hdg)).padStart(3, '0') + '°' : '—');
      yaz('tirmanma', canli ? (d.climb > 0 ? '+' : '') + f.sayi(d.climb, 1) : '—', 'm/sn');
      yaz('ev', canli && gecerli(d.lat, d.lon) && gecerli(d.home_lat, d.home_lon) ? f.mesafe(mesafe(d.lat, d.lon, d.home_lat, d.home_lon)) : '—');
      yaz('sonraki', canli && d.wp_dist !== null && d.wp_dist !== undefined && yeniSeq ? f.mesafe(d.wp_dist) : '—');
      const bp = canli ? d.batt_pct : null;
      yaz('batarya', bp !== null && bp !== undefined && bp >= 0 ? f.sayi(bp) : (canli && d.volt ? f.sayi(d.volt, 1) : '—'), bp !== null && bp !== undefined && bp >= 0 ? '%' : 'V', bp !== null && bp !== undefined && bp >= 0 ? (bp < 15 ? 'kotu' : bp < 30 ? 'uyari' : '') : '');
      yaz('gps', canli && d.sats !== null && d.sats !== undefined ? String(d.sats) : '—', '', canli && d.sats !== null && d.sats < 6 ? 'kotu' : '');
      const mt = d && d.last_text ? String(d.last_text) : ''; mesaj.hidden = !mt; mesaj.textContent = mt;
    }

    ctx.on('state', durum);
    ctx.on('mission', gorevCiz);
    ctx.on('drone', () => { renk = C.Color.fromCssColorString(ctx.drone.color || '#2f81f7'); if (ilkOdak) dronKur(); });
    ctx.on('trail', t => { if (!iz.length) for (const p of t || []) izEkle(p[0], p[1], p[2]); });
    for (const p of ctx.trail || []) izEkle(p[0], p[1], p[2]);
    if (ctx.s) durum(ctx.s);
    if (ctx.mission) gorevCiz();
    document.addEventListener('visibilitychange', () => { v.useDefaultRenderLoop = !document.hidden; if (v2) v2.useDefaultRenderLoop = !document.hidden && !pen.hidden; });
  }
}
