// Yer Kontrol · Ekran 1 — HARİTA: Cesium üzerinde tek dron (3B ikon, iz, yer izdüşümü, yüklü görev rotası, ev konumu, sıradaki nokta hattı).
// Sözleşme: ekran.js başındaki yorum. Cesium, Canlı Uçuş (static/ops/index.html) ile aynı sürüm ve aynı bütünlük özetiyle CDN'den yüklenir.
export const baslik = 'HARİTA';

const CES = 'https://cdn.jsdelivr.net/npm/cesium@1.145.0/Build/Cesium/';
const KAYNAK = {
  uydu: { ad: 'Uydu', url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', maks: 19, hak: 'Esri, Maxar, Earthstar Geographics' },
  hibrit: { ad: 'Hibrit', url: 'https://mt1.google.com/vt/lyrs=y&hl=tr&x={x}&y={y}&z={z}', maks: 20, hak: 'Google' },
  sokak: { ad: 'Sokak', url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', maks: 19, hak: '© OpenStreetMap katkıcıları' },
  topo: { ad: 'Topoğrafik', url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}', maks: 19, hak: 'Esri' },
  koyu: { ad: 'Koyu', url: 'https://basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png', maks: 19, hak: '© OpenStreetMap, © CARTO' },
};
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
    let kaynak = sakla.al('kaynak', 'uydu'); if (!KAYNAK[kaynak]) kaynak = 'uydu';
    const katman = k => new C.ImageryLayer(new C.UrlTemplateImageryProvider({ url: KAYNAK[k].url, maximumLevel: KAYNAK[k].maks }));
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
    let kip = sakla.al('kip', 'takip');
    const gKip = el('div', 'yk-har-grup'), gKay = el('div', 'yk-har-grup'); ust.append(gKip, gKay);
    const kipDugme = {};
    for (const [k, ad] of [['takip', 'TAKİP'], ['serbest', 'SERBEST'], ['tumu', 'TÜMÜNÜ GÖSTER']]) {
      const b = el('button', '', ad); b.type = 'button'; b.onclick = () => kipSec(k); gKip.appendChild(b); kipDugme[k] = b;
    }
    for (const k of Object.keys(KAYNAK)) {
      const b = el('button', k === kaynak ? 'secili' : '', KAYNAK[k].ad); b.type = 'button';
      b.onclick = () => {
        kaynak = k; sakla.yaz('kaynak', k); v.imageryLayers.removeAll(); v.imageryLayers.add(katman(k)); hak.textContent = KAYNAK[k].hak;
        for (const x of gKay.children) x.classList.toggle('secili', x === b);
      };
      gKay.appendChild(b);
    }

    // ---- dron: yumuşatılmış konum / yönelim
    const hedef = { lat: null, lon: null, alt: 0, h: 0, p: 0, r: 0 }, simdi = { lat: null, lon: null, alt: 0, h: 0, p: 0, r: 0 };
    let renk = C.Color.fromCssColorString(ctx.drone.color || '#2f81f7'), tip = null, dron = null, ilkOdak = false;
    const konum = () => C.Cartesian3.fromDegrees(simdi.lon, simdi.lat, Math.max(0, simdi.alt));
    function dronKur() {
      const t = ctx.drone.vehicle === 'plane' ? 'ucak' : 'quad';
      if (dron && t === tip) return;
      if (dron) v.entities.remove(dron);
      tip = t;
      dron = v.entities.add({
        position: new C.CallbackProperty(() => (simdi.lat === null ? undefined : konum()), false),
        orientation: new C.CallbackProperty(() => (simdi.lat === null ? undefined
          : C.Transforms.headingPitchRollQuaternion(konum(), new C.HeadingPitchRoll(C.Math.toRadians(simdi.h), C.Math.toRadians(simdi.p), C.Math.toRadians(simdi.r)))), false),
        model: { uri: '/static/ops/models/' + t + '.glb', scale: 1.5, minimumPixelSize: 110, maximumScale: 6000, colorBlendMode: C.ColorBlendMode.MIX, colorBlendAmount: 0.55,
          color: new C.CallbackProperty(() => renk, false), silhouetteColor: C.Color.WHITE.withAlpha(0.85), silhouetteSize: 1.2 },
        label: { text: new C.CallbackProperty(() => ctx.drone.name || '', false), font: '600 17px "Segoe UI",sans-serif', fillColor: C.Color.WHITE, outlineColor: C.Color.BLACK, outlineWidth: 4,
          style: C.LabelStyle.FILL_AND_OUTLINE, pixelOffset: new C.Cartesian2(0, -78), disableDepthTestDistance: Number.POSITIVE_INFINITY, showBackground: true,
          backgroundColor: new C.Color(0.04, 0.07, 0.1, 0.78), backgroundPadding: new C.Cartesian2(9, 6) },
        viewFrom: new C.Cartesian3(-260, -260, 190),
      });
      if (kip === 'takip' && simdi.lat !== null) v.trackedEntity = dron;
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
    // ev
    let evKonum = null;
    const ev = v.entities.add({ show: false, position: new C.CallbackProperty(() => evKonum, false),
      point: { pixelSize: 15, color: C.Color.fromCssColorString('#57D08A'), outlineColor: C.Color.WHITE, outlineWidth: 2, disableDepthTestDistance: Number.POSITIVE_INFINITY },
      label: { text: 'EV', font: '700 14px "Segoe UI",sans-serif', fillColor: C.Color.WHITE, outlineColor: C.Color.BLACK, outlineWidth: 3, style: C.LabelStyle.FILL_AND_OUTLINE,
        pixelOffset: new C.Cartesian2(0, -20), disableDepthTestDistance: Number.POSITIVE_INFINITY } });
    // görev
    let gorevVarlik = [], gorevNokta = [], etkinSeq = null, evAlt = 0;
    const sonrakiHat = v.entities.add({ polyline: { positions: new C.CallbackProperty(() => {
      const n = gorevNokta.find(q => q.seq === etkinSeq); return (n && simdi.lat !== null) ? [konum(), n.poz] : [];
    }, false), width: 2.5, material: new C.PolylineDashMaterialProperty({ color: C.Color.fromCssColorString('#F2B24A'), dashLength: 14 }) } });
    function gorevCiz() {
      for (const e of gorevVarlik) v.entities.remove(e);
      gorevVarlik = []; gorevNokta = [];
      const m = ctx.mission; if (!m || !m.items) return;
      for (const it of m.items) {
        if (!NAV.has(Number(it.command))) continue;
        const lat = derece(Number(it.x)), lon = derece(Number(it.y)); if (!gecerli(lat, lon)) continue;
        let z = Number(it.z) || 0; if (Number(it.frame) === 0 || Number(it.frame) === 5) z -= evAlt;      // mutlak irtifa → eve göre
        gorevNokta.push({ seq: Number(it.seq) + 1, cmd: Number(it.command), poz: C.Cartesian3.fromDegrees(lon, lat, Math.max(0, z)), yer: C.Cartesian3.fromDegrees(lon, lat, 0) });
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
    }

    function kipSec(k) {
      if (k === 'tumu') {
        v.trackedEntity = undefined;
        const noktalar = iz.slice(-600).concat(gorevNokta.map(q => q.poz)); if (evKonum) noktalar.push(evKonum); if (simdi.lat !== null) noktalar.push(konum());
        if (noktalar.length) { const kure = C.BoundingSphere.fromPoints(noktalar); kure.radius = Math.max(kure.radius, 120); v.camera.flyToBoundingSphere(kure, { duration: 1.2, offset: new C.HeadingPitchRange(0, C.Math.toRadians(-55), kure.radius * 3.2) }); }
        k = 'serbest';
      }
      kip = k; sakla.yaz('kip', k);
      for (const x of Object.keys(kipDugme)) kipDugme[x].classList.toggle('secili', x === k);
      if (k === 'takip') { if (dron && simdi.lat !== null) v.trackedEntity = dron; } else v.trackedEntity = undefined;
    }
    kipSec(kip === 'takip' ? 'takip' : 'serbest');

    // ---- yumuşatma döngüsü
    let onceki = performance.now();
    const aci = (a, b, k) => { let f = ((b - a + 540) % 360) - 180; return (a + f * k + 360) % 360; };
    v.scene.preUpdate.addEventListener(() => {
      const t = performance.now(), dt = Math.min(0.5, (t - onceki) / 1000); onceki = t;
      if (hedef.lat === null) return;
      if (simdi.lat === null || mesafe(simdi.lat, simdi.lon, hedef.lat, hedef.lon) > 800) { Object.assign(simdi, hedef); return; }
      const k = 1 - Math.exp(-dt * 5);
      simdi.lat += (hedef.lat - simdi.lat) * k; simdi.lon += (hedef.lon - simdi.lon) * k; simdi.alt += (hedef.alt - simdi.alt) * k;
      simdi.h = aci(simdi.h, hedef.h, k); simdi.p += (hedef.p - simdi.p) * k; simdi.r += (hedef.r - simdi.r) * k;
    });

    function durum(s) {
      const d = s && s.d, canli = !!(s && s.online && s.telemetry && d);
      sar.classList.toggle('soluk', !canli);
      if (d && gecerli(d.lat, d.lon)) {
        hedef.lat = d.lat; hedef.lon = d.lon; hedef.alt = Number(d.alt_rel) || 0; hedef.h = Number(d.hdg ?? d.yaw) || 0; hedef.p = Number(d.pitch) || 0; hedef.r = Number(d.roll) || 0;
        if (canli) izEkle(d.lat, d.lon, hedef.alt);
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
    document.addEventListener('visibilitychange', () => { v.useDefaultRenderLoop = !document.hidden; });
  }
}
