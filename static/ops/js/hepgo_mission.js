// =================================================================
// HEPGO - dron kartı › MISSION (drondaki yüklü görev) — hepgo_mission.js
// -----------------------------------------------------------------
// GÖKTUNGU dosyaları DEĞİŞTİRİLMEZ. Kart içinde (telemetri ızgarası; LUA / MP kutularının yanında) "MISSION" kutusu; tıklayınca
// yüzen panel:
//   - "Drondan oku": mission_download; ilerleme durum paketindeki mis_dl = [alınan, toplam] (app/drone_hub.py) ile gösterilir
//   - adım listesi: tamamlanan ✓, etkin adımda ilerleme çubuğu (hedefe kalan mesafe), sonrakiler "bekliyor"
//   - kip AUTO değilse "AUTO'ya al": sunucu komutu mission_run (ARM ise AUTO; değilse GUIDED → ARM → AUTO → MISSION_START)
//   - adıma çift tık: mission_jump {seq, auto} (araç sırası = listedeki sıra + 1; ev öğesi 0)
// Harita (Cesium, 3B): görev çizgisi ayak ayak (tamamlanan / etkin / bekleyen ayrı renk ve kalınlık), her adımda yarı saydam numara
// etiketi, etiketten yere inen dikey çizgi ve üzerinde irtifa. Sabit kanatta ayrıca TAHMİNİ uçuş yolu (dönüş yarıçapı sınırlı basit
// kinematik benzetim; planlanan çizgiden farklı renk, kesikli).
// Klasik <script>; yalnız var + function kullanılır.
// =================================================================
/* global KOPRU_OF, DURUM, Cesium, viewer, cmdGonder */
(function () {
  "use strict";
  // Dış izleme linki (hepgo_ws.js IZLE): SALT OKUNUR — okuma / AUTO / adım atlama yok; görev sunucudan "mission" paketiyle gelir (içeride
  // okunan son görev; app/drone_hub.py _mission_cache). Aynı paket içerideki öteki ekranlara da gider (biri okuyunca herkes görür).
  var IZLE = !!document.documentElement.dataset.hepgoIzle;
  var SOZ = {
    "Görev": { en: "Mission" }, "adım": { en: "steps" }, "Drondan oku": { en: "Read from drone" }, "Yeniden oku": { en: "Read again" },
    "Görev drondan okunuyor…": { en: "Reading mission from drone…" }, "Görev henüz okunmadı.": { en: "Mission not read yet." },
    "Dronda yüklü görev yok.": { en: "No mission on the drone." }, "AUTO'ya al · göreve başla": { en: "Switch to AUTO · start mission" },
    "tamamlandı": { en: "done" }, "bekliyor": { en: "waiting" }, "sıradaki": { en: "next" }, "gidiliyor": { en: "en route" },
    "kaldı": { en: "left" }, "Haritada göster": { en: "Show on map" }, "Kip": { en: "Mode" }, "Okundu": { en: "Read" },
    "Bir adıma çift tıklayınca dron o adıma yönelir.": { en: "Double-click a step to send the drone to it." },
    "adımına gitsin mi?": { en: ": go to this step?" }, "AUTO kipine alınıp yüklü görev çalıştırılsın mı?": { en: ": switch to AUTO and run the loaded mission?" },
    "Dron ARM değil: GUIDED → ARM → AUTO sırasıyla kalkıp göreve başlar.": { en: "Drone is disarmed: it will arm and start the mission (GUIDED → ARM → AUTO)." },
    "Dron ARM değilse yalnız adım seçilir; görev AUTO'ya alınınca bu adımdan başlar.": { en: "If the drone is disarmed only the step is selected; the mission starts from it once in AUTO." },
    "Komut yetkiniz yok (yalnız izleme)": { en: "No command permission (view only)" }, "Hata": { en: "Error" },
    "planlanan": { en: "planned" }, "tahmini uçuş yolu": { en: "estimated flight path" }, "etkin": { en: "active" },
    "Drondaki yüklü görev": { en: "Mission loaded on the drone" }, "Görev bilgisi henüz paylaşılmadı.": { en: "Mission details are not available yet." }
  };
  function T(s) {
    var d = "tr";
    try { d = (typeof hepgoDil === "function" ? hepgoDil() : document.documentElement.lang) || "tr"; } catch (e) {}
    d = String(d).slice(0, 2);
    return (d !== "tr" && SOZ[s] && (SOZ[s][d] || SOZ[s].en)) || s;
  }
  var KOMUT = { 16: "WAYPOINT", 17: "LOITER", 18: "LOITER TURNS", 19: "LOITER TIME", 20: "RTL", 21: "LAND", 22: "TAKEOFF", 31: "LOITER TO ALT",
    82: "SPLINE WP", 84: "VTOL TAKEOFF", 85: "VTOL LAND", 92: "GUIDED ENABLE", 93: "DELAY", 112: "CONDITION DELAY", 113: "CONDITION ALT",
    114: "CONDITION DIST", 115: "CONDITION YAW", 176: "DO SET MODE", 177: "DO JUMP", 178: "DO CHANGE SPEED", 179: "DO SET HOME",
    181: "DO SET RELAY", 183: "DO SET SERVO", 189: "DO LAND START", 201: "DO SET ROI", 203: "DO DIGICAM CONTROL", 205: "DO MOUNT CONTROL",
    206: "DO CAM TRIGG DIST", 208: "DO PARACHUTE", 211: "DO GRIPPER", 212: "DO AUTOTUNE", 3000: "DO VTOL TRANSITION" };
  var KONUMLU = { 16: 1, 17: 1, 18: 1, 19: 1, 21: 1, 22: 1, 31: 1, 82: 1, 84: 1, 85: 1 };
  var RENK = { bitti: "#3fd07a", etkin: "#ffd23f", bekleyen: "#ff9f43", gercek: "#35d0ff" };

  function ucus(g) { try { return (typeof window.hepgoUcusBul === "function") ? window.hepgoUcusBul(g) : null; } catch (e) { return null; } }
  function hedef(g) { try { return (typeof KOPRU_OF !== "undefined" && KOPRU_OF) ? KOPRU_OF[Number(g)] : null; } catch (e) { return null; } }
  function durum(g) {
    var h = hedef(g);
    try { return (h && typeof DURUM !== "undefined" && DURUM[h.bridge_id + ":" + h.sysid]) ? DURUM[h.bridge_id + ":" + h.sysid].state : null; } catch (e) { return null; }
  }
  function anahtar(g) { var f = ucus(g); return f ? "f" + f.id : "g" + g; }
  function yetki() { return !!window.HEPGO_YETKI; }
  function bildir(m, sev) { if (typeof hwToast === "function") hwToast(m, sev || "bilgi", "MISSION"); }
  function onay(m, cb) {
    if (typeof onayIste === "function") { try { onayIste(m, cb); return; } catch (e) {} }
    if (window.confirm(m)) cb();
  }
  function el(etiket, sinif, metin) {
    var e = document.createElement(etiket);
    if (sinif) e.className = sinif;
    if (metin !== undefined && metin !== null) e.textContent = metin;
    return e;
  }
  function dugme(sinif, metin, is) {
    var b = el("button", sinif, metin);
    b.type = "button";
    b.addEventListener("click", function (ev) { ev.stopPropagation(); is(ev); });
    return b;
  }
  function ucakMi(st) { var t = st ? Number(st.type) : NaN; return t === 1; }   // sabit kanat (VTOL çok rotorlu gibi dönebilir: hariç)
  function mesafe(a, b) {   // m (yer)
    var R = 6371000, r = Math.PI / 180;
    var x = Math.sin((b.lat - a.lat) * r / 2), y = Math.sin((b.lon - a.lon) * r / 2);
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(x * x + Math.cos(a.lat * r) * Math.cos(b.lat * r) * y * y)));
  }

  // ---- görev kaydı: uçuş → {ogeler, okundu, okunuyor, hata, harita} ----
  var GOREVLER = {};
  function kayit(g) { var k = anahtar(g); return GOREVLER[k] || (GOREVLER[k] = { ogeler: null, okundu: null, okunuyor: false, hata: null, harita: true }); }
  function simdiki(st) { var s = st ? st.mission_seq : null; return (typeof s === "number" && s >= 0) ? s : null; }   // araç sırası (0 = ev)
  function gorevde(st) { return !!st && String(st.mode || "").toUpperCase() === "AUTO" && !!st.armed; }

  /** Görev öğeleri → konumlu noktalar [{sira (araç sırası), lat, lon, irt (eve göre m), komut}], başa ev / dron konumu (sira 0). */
  function noktalar(ogeler, st) {
    var ev = (st && st.home_lat != null && st.home_lon != null) ? { lat: Number(st.home_lat), lon: Number(st.home_lon) }
      : (st && st.lat != null && st.lon != null) ? { lat: Number(st.lat), lon: Number(st.lon) } : null;
    var evIrt = (st && st.home_alt != null) ? Number(st.home_alt) : null;
    var out = [], son = ev ? { sira: 0, lat: ev.lat, lon: ev.lon, irt: 0, komut: 0 } : null;
    if (son) out.push(son);
    for (var i = 0; i < ogeler.length; i++) {
      var o = ogeler[i], k = Number(o.command), n = null;
      var lat = Number(o.x) / 1e7, lon = Number(o.y) / 1e7, z = Number(o.z) || 0;
      var mutlak = (Number(o.frame) === 0 || Number(o.frame) === 5) && evIrt !== null;
      var irt = mutlak ? z - evIrt : z;   // arazi çerçevesi (10/11) yaklaşık: eve göre sayılır
      if (KONUMLU[k]) {
        if (Math.abs(lat) < 1e-6 && Math.abs(lon) < 1e-6) {   // konumsuz TAKEOFF / LAND: bulunduğu yerde
          if (!son) continue;
          n = { sira: i + 1, lat: son.lat, lon: son.lon, irt: (k === 21 || k === 85) ? 0 : irt, komut: k };
        } else n = { sira: i + 1, lat: lat, lon: lon, irt: (k === 21 || k === 85) ? 0 : irt, komut: k };
      } else if (k === 20 && ev && son) n = { sira: i + 1, lat: ev.lat, lon: ev.lon, irt: son.irt, komut: k };   // RTL: eve, son irtifada
      if (n) { out.push(n); son = n; }
    }
    return out;
  }

  /** Sabit kanat TAHMİNİ uçuş yolu: sabit hız, dönüş yarıçapı R ile sınırlı yön değişimi, ayağın ilerisindeki noktaya yönelme (L1 benzeri);
   *  hedefe WP yarıçapı kadar yaklaşınca / bitiş çizgisini geçince sonraki ayağa. Yerel düzlem (m). Dönüş [{lat, lon, irt}]. */
  function tahminiYol(nk, R, wpR) {
    if (nk.length < 3) return null;
    var r = Math.PI / 180, lat0 = nk[0].lat, lon0 = nk[0].lon, kx = 111320 * Math.cos(lat0 * r), ky = 110540;
    var P = nk.map(function (n) { return { x: (n.lon - lon0) * kx, y: (n.lat - lat0) * ky, irt: n.irt }; });
    var adim = Math.max(3, R / 12), L1 = Math.max(R * 1.3, 35);
    var x = P[0].x, y = P[0].y, i = 1, yon = Math.atan2(P[1].y - P[0].y, P[1].x - P[0].x), out = [], say = 0;
    while (i < P.length && say++ < 40000) {
      var A = P[i - 1], B = P[i], dx = B.x - A.x, dy = B.y - A.y, boy = Math.sqrt(dx * dx + dy * dy);
      if (boy < 1) { i++; continue; }
      var ux = dx / boy, uy = dy / boy, iz = (x - A.x) * ux + (y - A.y) * uy;
      var kalan = Math.sqrt((B.x - x) * (B.x - x) + (B.y - y) * (B.y - y));
      if (kalan < wpR || iz >= boy) { i++; continue; }
      var ileri = Math.min(boy, Math.max(0, iz) + L1), hx = A.x + ux * ileri, hy = A.y + uy * ileri;
      var istenen = Math.atan2(hy - y, hx - x), fark = istenen - yon;
      while (fark > Math.PI) fark -= 2 * Math.PI;
      while (fark < -Math.PI) fark += 2 * Math.PI;
      var sinir = adim / R;
      yon += Math.max(-sinir, Math.min(sinir, fark));
      x += Math.cos(yon) * adim; y += Math.sin(yon) * adim;
      var oran = Math.max(0, Math.min(1, iz / boy));
      out.push({ lat: lat0 + y / ky, lon: lon0 + x / kx, irt: A.irt + (B.irt - A.irt) * oran });
    }
    return out.length > 1 ? out : null;
  }
  function donusYaricapi(g) {   // m: parametre önbelleğinden (varsa) hız ve yatış sınırı; yoksa 80 m
    var p = null;
    try { p = (typeof dronAyarOnbellek === "function") ? dronAyarOnbellek()[g] : null; } catch (e) {}
    p = p || {};
    var v = Number(p.AIRSPEED_CRUISE) || (Number(p.TRIM_ARSPD_CM) / 100) || 0;
    var yatis = Number(p.ROLL_LIMIT_DEG) || (Number(p.LIM_ROLL_CD) / 100) || 0;
    var wp = Number(p.WP_RADIUS) || 60;
    if (v > 3 && yatis > 5) return { R: Math.max(20, v * v / (9.81 * Math.tan(yatis * 0.75 * Math.PI / 180))), wp: wp };
    return { R: 80, wp: wp };
  }

  // ---- harita (Cesium) ----
  var CIZIM = {};   // anahtar → {idler: [], ayaklar: [{ent, sira}], gercek: ent, imza}
  function haritaVar() { return typeof Cesium !== "undefined" && typeof viewer !== "undefined" && viewer && viewer.entities; }
  function haritaSil(k) {
    var c = CIZIM[k];
    if (!c) return;
    for (var i = 0; i < c.idler.length; i++) { try { viewer.entities.removeById(c.idler[i]); } catch (e) {} }
    delete CIZIM[k];
  }
  function zemin(lat, lon) {
    try { var h = viewer.scene.globe.getHeight(Cesium.Cartographic.fromDegrees(lon, lat)); return isFinite(h) ? h : 0; } catch (e) { return 0; }
  }
  function haritaCiz(g) {
    if (!haritaVar()) return;
    var k = anahtar(g), kyt = GOREVLER[k], st = durum(g);
    if (!kyt || !kyt.ogeler || !kyt.ogeler.length || !kyt.harita) { haritaSil(k); return; }
    var nk = noktalar(kyt.ogeler, st);
    if (nk.length < 2) { haritaSil(k); return; }
    var ucak = ucakMi(st), yr = ucak ? donusYaricapi(g) : null;
    var taban = zemin(nk[0].lat, nk[0].lon);
    var imza = JSON.stringify([nk, ucak, yr, Math.round(taban)]);
    if (CIZIM[k] && CIZIM[k].imza === imza) { haritaBoya(g); return; }
    haritaSil(k);
    var c = CIZIM[k] = { idler: [], ayaklar: [], gercek: null, imza: imza, boya: null };
    function ekle(id, tanim) { tanim.id = id; c.idler.push(id); return viewer.entities.add(tanim); }
    function konum(n) { return Cesium.Cartesian3.fromDegrees(n.lon, n.lat, taban + n.irt); }
    var i, n;
    for (i = 1; i < nk.length; i++) {   // ayak ayak: tamamlandıkça renk / kalınlık değişir
      var e = ekle("hepgoMis_" + k + "_a" + i, { polyline: { positions: [konum(nk[i - 1]), konum(nk[i])], width: 3,
        material: Cesium.Color.fromCssColorString(RENK.bekleyen).withAlpha(0.9), arcType: Cesium.ArcType.NONE } });
      c.ayaklar.push({ ent: e, sira: nk[i].sira });
    }
    for (i = 1; i < nk.length; i++) {
      n = nk[i];
      var ust = konum(n), alt = Cesium.Cartesian3.fromDegrees(n.lon, n.lat, zemin(n.lat, n.lon));
      if (n.irt > 1) {
        ekle("hepgoMis_" + k + "_d" + i, { polyline: { positions: [ust, alt], width: 1.2, arcType: Cesium.ArcType.NONE,
          material: new Cesium.PolylineDashMaterialProperty({ color: Cesium.Color.WHITE.withAlpha(0.45), dashLength: 10 }) } });
        ekle("hepgoMis_" + k + "_i" + i, { position: Cesium.Cartesian3.midpoint(ust, alt, new Cesium.Cartesian3()),
          label: { text: Math.round(n.irt) + " m", font: "600 11px monospace", fillColor: Cesium.Color.WHITE.withAlpha(0.8),
            showBackground: true, backgroundColor: Cesium.Color.BLACK.withAlpha(0.35), backgroundPadding: new Cesium.Cartesian2(4, 2),
            pixelOffset: new Cesium.Cartesian2(22, 0), disableDepthTestDistance: Number.POSITIVE_INFINITY,
            distanceDisplayCondition: new Cesium.DistanceDisplayCondition(0, 12000) } });
      }
      ekle("hepgoMis_" + k + "_n" + i, { position: ust,
        point: { pixelSize: 7, color: Cesium.Color.WHITE.withAlpha(0.85), outlineColor: Cesium.Color.BLACK.withAlpha(0.5), outlineWidth: 1,
          disableDepthTestDistance: Number.POSITIVE_INFINITY },
        label: { text: String(n.sira), font: "700 15px sans-serif", fillColor: Cesium.Color.WHITE.withAlpha(0.78),
          outlineColor: Cesium.Color.BLACK.withAlpha(0.55), outlineWidth: 2, style: Cesium.LabelStyle.FILL_AND_OUTLINE,
          showBackground: true, backgroundColor: Cesium.Color.fromCssColorString("#0b1118").withAlpha(0.35),
          backgroundPadding: new Cesium.Cartesian2(6, 3), pixelOffset: new Cesium.Cartesian2(0, -18),
          disableDepthTestDistance: Number.POSITIVE_INFINITY } });
    }
    if (ucak) {   // sabit kanat: planlanan çizginin yanında tahmini uçuş yolu (farklı renk, kesikli)
      var yol = tahminiYol(nk, yr.R, yr.wp);
      if (yol) c.gercek = ekle("hepgoMis_" + k + "_g", { polyline: { positions: yol.map(function (p) { return Cesium.Cartesian3.fromDegrees(p.lon, p.lat, taban + p.irt); }),
        width: 2.5, arcType: Cesium.ArcType.NONE,
        material: new Cesium.PolylineDashMaterialProperty({ color: Cesium.Color.fromCssColorString(RENK.gercek).withAlpha(0.95), dashLength: 14 }) } });
    }
    haritaBoya(g);
    try { viewer.scene.requestRender(); } catch (e2) {}
  }
  function haritaBoya(g) {
    var c = CIZIM[anahtar(g)], st = durum(g);
    if (!c) return;
    var s = simdiki(st), aktif = gorevde(st), imza = s + ":" + aktif;
    if (c.boya === imza) return;
    c.boya = imza;
    for (var i = 0; i < c.ayaklar.length; i++) {
      var a = c.ayaklar[i], tur = (s === null || s === 0) ? "bekleyen" : a.sira < s ? "bitti" : (a.sira === s ? "etkin" : "bekleyen");
      // sıra konumsuz bir adımdaysa (DO_…) ondan sonraki ilk konumlu ayak etkin sayılır
      if (tur === "bekleyen" && s !== null && s > 0 && a.sira > s && (i === 0 || c.ayaklar[i - 1].sira < s)) tur = "etkin";
      var renk = Cesium.Color.fromCssColorString(RENK[tur]);
      if (tur === "etkin") {
        a.ent.polyline.width = aktif ? 7 : 5;
        a.ent.polyline.material = new Cesium.PolylineGlowMaterialProperty({ color: renk, glowPower: aktif ? 0.3 : 0.15 });
      } else {
        a.ent.polyline.width = tur === "bitti" ? 2 : 3.5;
        a.ent.polyline.material = renk.withAlpha(tur === "bitti" ? 0.75 : 0.9);
      }
    }
    try { viewer.scene.requestRender(); } catch (e) {}
  }

  // ---- komutlar ----
  function komut(g, ad, params, geri) {
    if (typeof cmdGonder !== "function") { geri(false, null, "komut kanalı yok"); return; }
    var ek = { geri: geri }, rid = cmdGonder(g, ad, params || {}, "hepgo_mission", ek);
    if (!rid) geri(false, null, T("Komut yetkiniz yok (yalnız izleme)"));
    return ek;   // çift hatta ek.kopru = işin gittiği köprü (hepgo_ws.js hatIsSec)
  }
  function oku(g, sonra) {
    var k = kayit(g);
    if (k.okunuyor) return;
    k.okunuyor = true; k.hata = null;
    var st0 = durum(g);
    k.dlBas = JSON.stringify(st0 ? st0.mis_dl : null);   // önceki okumadan kalan sayaç ilerleme sayılmaz
    k.dlKopru = null;
    var ek = komut(g, "mission_download", {}, function (ok, sonuc, hata) {
      k.okunuyor = false;
      if (ok && sonuc && Array.isArray(sonuc.items)) { k.ogeler = sonuc.items; k.okundu = Date.now(); haritaCiz(g); }
      else k.hata = hata || "okunamadı";
      if (sonra) sonra();
    });
    if (ek && ek.kopru != null) {   // çift hat: ilerleme, okumayı yapan hattın sayacından
      k.dlKopru = ek.kopru;
      var ds = window.hepgoHat.durumOf(ek.kopru, g);
      k.dlBas = JSON.stringify(ds ? ds.mis_dl : null);
    }
    if (sonra) sonra();
  }

  // ---- kart kutusu ----
  function kartKutulari() {
    var kartlar = document.querySelectorAll("[id^='dronKart_']");
    for (var i = 0; i < kartlar.length; i++) {
      var kart = kartlar[i], g = Number(kart.id.slice(9));
      var izgara = kart.querySelector(".dk-telemetri"), dinamik = izgara ? izgara.querySelector(".dk-tel-dinamik") : null;
      var btn = kart.querySelector(".hepgo-mis-hucre");
      if (!izgara || !dinamik || !ucus(g) || !hedef(g)) { if (btn) btn.remove(); continue; }
      if (!btn) {
        btn = el("button", "dk-tel-hucre dk-hucre-btn hepgo-hucre hepgo-mis-hucre");
        btn.type = "button";
        btn.appendChild(el("i", "fa-solid fa-route"));
        btn.appendChild(el("span", "dk-tel-deger"));
        btn.appendChild(el("span", "dk-tel-etiket", "MISSION"));
        (function (gg, b) {
          b.addEventListener("click", function (ev) { ev.stopPropagation(); ev.preventDefault(); pencereAc(gg, { x: ev.clientX, y: ev.clientY }); });
        })(g, btn);
        var once = izgara.querySelector(".hepgo-mp-hucre") || izgara.querySelector(".hepgo-scr-hucre") || dinamik;
        izgara.insertBefore(btn, once.nextSibling);   // sıra: … LUA, MP, MISSION …
      }
      var st = durum(g), kyt = GOREVLER[anahtar(g)];
      var toplam = (kyt && kyt.ogeler) ? kyt.ogeler.length : (st && typeof st.mission_count === "number" && st.mission_count > 0 ? st.mission_count : null)   // MISSION_CURRENT.total: ev hariç;
      var s = simdiki(st), aktif = gorevde(st);
      var deger = (toplam === null || toplam <= 0) ? "—" : (aktif && s !== null) ? Math.min(s, toplam) + "/" + toplam : toplam + " " + T("adım");
      if (btn.children[1].textContent !== deger) btn.children[1].textContent = deger;
      btn.classList.toggle("gorevde", aktif);
      btn.classList.toggle("okundu", !!(kyt && kyt.ogeler && kyt.ogeler.length));
      btn.title = T("Drondaki yüklü görev") + (toplam ? " · " + toplam + " " + T("adım") : "") + (aktif ? " · AUTO" : "");
      if (kyt && kyt.ogeler) haritaCiz(g);   // ev / araç tipi sonradan gelirse yeniden kurulur; aksi hâlde yalnız renkler
    }
  }

  // ---- pencere ----
  function pencereAc(g, fare) {
    var kimlik = "dkPopupMis_" + g;
    if (typeof dkPopupTekil === "function" && dkPopupTekil(kimlik)) return;
    var pop = el("div", "dk-mini-popup hepgo-mis-pop");
    pop.id = kimlik;
    var baslik = "MISSION — D" + g;
    if (typeof dkMiniPopupBaslikKur === "function") dkMiniPopupBaslikKur(pop, baslik, "pp_dkMis_" + g, "fa-route");
    else pop.appendChild(el("div", "dk-mp-baslik", baslik));
    var ust = el("div", "hepgo-mis-ust"), liste = el("div", "hepgo-mis-liste"), alt = el("div", "hepgo-mis-alt");
    pop.appendChild(ust); pop.appendChild(liste); pop.appendChild(alt);
    var zaman = null, mesgul = false, sonImza = null;

    function ustCiz(st, k) {
      var imza = JSON.stringify([k.okunuyor, k.hata, k.ogeler ? k.ogeler.length : null, st ? st.mode : null, st ? !!st.armed : null, mesgul, yetki(), k.harita,
        k.okunuyor ? Date.now() >> 9 : null]);
      if (imza === ust.dataset.imza) return;
      ust.dataset.imza = imza;
      while (ust.firstChild) ust.removeChild(ust.firstChild);
      var satir = el("div", "hepgo-mis-satir");
      var kip = el("span", "hepgo-mis-rozet" + (gorevde(st) ? " auto" : ""), T("Kip") + ": " + ((st && st.mode) || "—"));
      satir.appendChild(kip);
      if (!IZLE) {
        var ob = dugme("", k.ogeler ? T("Yeniden oku") : T("Drondan oku"), function () { oku(g, ciz); });
        ob.disabled = k.okunuyor || !yetki();
        if (!k.ogeler) ob.classList.add("birincil");
        satir.appendChild(ob);
      }
      ust.appendChild(satir);
      if (k.okunuyor) {
        var dst = (k.dlKopru != null && window.hepgoHat && window.hepgoHat.durumOf) ? (window.hepgoHat.durumOf(k.dlKopru, g) || st) : st;
        var dl = (dst && Array.isArray(dst.mis_dl) && JSON.stringify(dst.mis_dl) !== k.dlBas) ? dst.mis_dl : null, yuzde = (dl && dl[1] > 0) ? Math.round(100 * dl[0] / dl[1]) : 0;
        var kutu = el("div", "hepgo-mis-okuma");
        kutu.appendChild(el("div", "hepgo-mis-not", T("Görev drondan okunuyor…") + (dl && dl[1] > 0 ? "  " + dl[0] + " / " + dl[1] : "")));
        var cubuk = el("div", "hepgo-mis-cubuk" + (dl && dl[1] > 0 ? "" : " belirsiz")), ic = el("i");
        ic.style.width = (dl && dl[1] > 0 ? yuzde : 35) + "%"; cubuk.appendChild(ic); kutu.appendChild(cubuk);
        ust.appendChild(kutu);
      }
      if (k.hata) ust.appendChild(el("div", "hepgo-mis-hata", T("Hata") + ": " + k.hata));
      if (!IZLE && k.ogeler && k.ogeler.length && st && String(st.mode || "").toUpperCase() !== "AUTO") {
        var ab = dugme("basla", T("AUTO'ya al · göreve başla"), function () {
          onay("D" + g + " " + T("AUTO kipine alınıp yüklü görev çalıştırılsın mı?") + (st.armed ? "" : "\n" + T("Dron ARM değil: GUIDED → ARM → AUTO sırasıyla kalkıp göreve başlar.")), function () {
            mesgul = true; ciz();
            komut(g, "mission_run", {}, function (ok, s2, hata) { mesgul = false; if (!ok) bildir("D" + g + " " + (hata || ""), "hata"); ciz(); });
          });
        });
        ab.disabled = mesgul || !yetki();
        ust.appendChild(ab);
      }
      if (!yetki() && !IZLE) ust.appendChild(el("div", "hepgo-mis-not", T("Komut yetkiniz yok (yalnız izleme)")));
    }

    function listeCiz(st, k) {
      var s = simdiki(st), aktif = gorevde(st);
      var imza = JSON.stringify([k.ogeler ? k.ogeler.length : null, k.okundu, s, aktif, yetki()]);
      if (imza !== sonImza) {
        sonImza = imza;
        while (liste.firstChild) liste.removeChild(liste.firstChild);
        if (!k.ogeler) { liste.appendChild(el("div", "hepgo-mis-not", k.okunuyor ? "…" : IZLE ? T("Görev bilgisi henüz paylaşılmadı.") : T("Görev henüz okunmadı."))); return; }
        if (!k.ogeler.length) { liste.appendChild(el("div", "hepgo-mis-not", T("Dronda yüklü görev yok."))); return; }
        k.ogeler.forEach(function (o, i) {
          var sira = i + 1, kod = Number(o.command);
          var tur = (s === null || s === 0) ? "bekliyor" : sira < s ? "bitti" : sira === s ? "etkin" : "bekliyor";
          var st2 = el("div", "hepgo-mis-adim " + tur);
          st2.dataset.sira = String(sira);
          var ikon = el("span", "durum");
          ikon.innerHTML = tur === "bitti" ? "<i class='fa-solid fa-check'></i>" : tur === "etkin" ? "<i class='fa-solid fa-location-arrow'></i>" : "<i class='fa-regular fa-clock'></i>";
          st2.appendChild(ikon);
          st2.appendChild(el("span", "no", String(sira)));
          var orta = el("span", "ad");
          orta.appendChild(el("b", null, KOMUT[kod] || ("CMD " + kod)));
          var ek = [];
          if (KONUMLU[kod] && (Math.abs(Number(o.x)) > 10 || Math.abs(Number(o.y)) > 10)) ek.push((Number(o.x) / 1e7).toFixed(5) + ", " + (Number(o.y) / 1e7).toFixed(5));
          if (KONUMLU[kod] && kod !== 21 && kod !== 85) ek.push(Math.round(Number(o.z) || 0) + " m");
          if (kod === 178) ek.push((Number(o.param2) || 0) + " m/s");
          if (kod === 177) ek.push("→ " + Math.round(Number(o.param1)) + " ×" + Math.round(Number(o.param2)));
          if (kod === 19 || kod === 93) ek.push(Math.round(Number(o.param1)) + " sn");
          if (ek.length) orta.appendChild(el("small", null, ek.join(" · ")));
          st2.appendChild(orta);
          var sag = el("span", "sag", tur === "bitti" ? T("tamamlandı") : tur === "etkin" ? (aktif ? T("gidiliyor") : T("sıradaki")) : T("bekliyor"));
          st2.appendChild(sag);
          if (tur === "etkin") { var c = el("div", "hepgo-mis-cubuk adim"); c.appendChild(el("i")); st2.appendChild(c); }
          if (yetki()) {
            st2.title = T("Bir adıma çift tıklayınca dron o adıma yönelir.");
            st2.addEventListener("dblclick", function (ev) {
              ev.stopPropagation(); ev.preventDefault();
              var d2 = durum(g);
              onay("D" + g + " " + sira + ". " + (KOMUT[kod] || "") + " " + T("adımına gitsin mi?") + (d2 && d2.armed ? "" : "\n" + T("Dron ARM değilse yalnız adım seçilir; görev AUTO'ya alınınca bu adımdan başlar.")), function () {
                mesgul = true; ciz();
                komut(g, "mission_jump", { seq: sira, auto: true }, function (ok, s2, hata) { mesgul = false; if (!ok) bildir("D" + g + " " + (hata || ""), "hata"); ciz(); });
              });
            });
          }
          liste.appendChild(st2);
        });
        var etkinEl = liste.querySelector(".hepgo-mis-adim.etkin");
        if (etkinEl && etkinEl.scrollIntoView) try { etkinEl.scrollIntoView({ block: "nearest" }); } catch (e) {}
      }
      // etkin adımın ilerlemesi: ayağın boyuna göre hedefe kalan mesafe (yalnız genişlik / metin güncellenir, liste yeniden kurulmaz)
      var cb = liste.querySelector(".hepgo-mis-adim.etkin .hepgo-mis-cubuk i"), sg = liste.querySelector(".hepgo-mis-adim.etkin .sag");
      if (cb && k.ogeler && st) {
        var kalan = (typeof st.wp_dist === "number") ? st.wp_dist : null;
        // ayağın boyu: adım etkin olduğundan beri görülen en büyük kalan mesafe (adım atlanınca da doğru: dron nereden yöneldiyse oradan)
        if (k.etkinSira !== s) { k.etkinSira = s; k.etkinBoy = 0; }
        if (aktif && kalan !== null && kalan > k.etkinBoy) k.etkinBoy = kalan;
        var boy = k.etkinBoy;
        var oran = (aktif && boy && boy > 1 && kalan !== null) ? Math.max(0, Math.min(1, 1 - kalan / boy)) : 0;
        cb.style.width = Math.round(oran * 100) + "%";
        if (sg && aktif && kalan !== null && boy) sg.textContent = Math.round(oran * 100) + "% · " + Math.round(kalan) + " m " + T("kaldı");
      }
    }

    function altCiz(st, k) {
      var imza = JSON.stringify([k.okundu, k.harita, ucakMi(st), !!(k.ogeler && k.ogeler.length)]);
      if (imza === alt.dataset.imza) return;
      alt.dataset.imza = imza;
      while (alt.firstChild) alt.removeChild(alt.firstChild);
      if (!k.ogeler || !k.ogeler.length) return;
      var lb = el("label", "hepgo-mis-harita"), cb = el("input");
      cb.type = "checkbox"; cb.checked = !!k.harita;
      cb.addEventListener("change", function () { k.harita = cb.checked; haritaCiz(g); });
      lb.appendChild(cb); lb.appendChild(el("span", null, T("Haritada göster")));
      alt.appendChild(lb);
      var gos = el("span", "hepgo-mis-gosterge");
      [["bitti", T("tamamlandı")], ["etkin", T("etkin")], ["bekleyen", T("bekliyor")]].concat(ucakMi(st) ? [["gercek", T("tahmini uçuş yolu")]] : []).forEach(function (x) {
        var s2 = el("span", null, x[1]), nokta = el("i"); nokta.style.background = RENK[x[0]]; s2.insertBefore(nokta, s2.firstChild); gos.appendChild(s2);
      });
      alt.appendChild(gos);
      if (k.okundu) alt.appendChild(el("span", "hepgo-mis-not", T("Okundu") + ": " + new Date(k.okundu).toLocaleTimeString()));
    }

    function ciz() {
      if (!document.body.contains(pop)) { if (zaman) clearInterval(zaman); return; }
      var st = durum(g), k = kayit(g);
      ustCiz(st, k); listeCiz(st, k); altCiz(st, k);
    }
    pop.kapat = function () { if (zaman) clearInterval(zaman); pop.remove(); };
    pop.style.position = "fixed";
    if (typeof dkPopupOneGetirKur === "function") dkPopupOneGetirKur(pop);
    document.body.appendChild(pop);
    if (typeof dkMiniPopupKonumla === "function") dkMiniPopupKonumla(pop, fare || {});
    ciz();
    zaman = setInterval(ciz, 500);
  }
  /** Sunucudan gelen "mission" paketi (hepgo_ws.js): uçuşun görevi yerine konur; items null → görev düştü (yeniden yüklendi / silindi). */
  function al(ucusId, ogeler, an) {
    var k = "f" + ucusId, kyt = GOREVLER[k] || (GOREVLER[k] = { ogeler: null, okundu: null, okunuyor: false, hata: null, harita: true });
    if (kyt.okunuyor) return;   // bu ekran kendisi okuyor: sonucu komut yanıtı yazar
    if (Array.isArray(ogeler)) { kyt.ogeler = ogeler; kyt.okundu = an ? Math.round(Number(an) * 1000) : Date.now(); kyt.hata = null; }
    else { kyt.ogeler = null; kyt.okundu = null; haritaSil(k); }
  }
  window.hepgoMissionPencereAc = pencereAc;
  window.hepgoMission = { gorevler: GOREVLER, cizim: CIZIM, noktalar: noktalar, tahminiYol: tahminiYol, oku: oku, al: al };

  setInterval(kartKutulari, 1000);
})();
