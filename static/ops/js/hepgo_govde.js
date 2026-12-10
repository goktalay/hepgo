// =================================================================
// HEPGO - harita ekleri: CAYMAZ gövdeli sabit kanat ikonu + sanal fırlatma rampası (hepgo_govde.js)
// -----------------------------------------------------------------
// GÖKTUNGU dosyaları (dronlar.js, harita_ikon_3d.js) DEĞİŞTİRİLMEZ; hepgo_kart.js'ten sonra yüklenir.
// Kullanıcı isteği: "sabit kanat seçmiş isek harita ikonu olarak bizim CAYMAZ gövdesini kullanalım ve caymazın hareketlerini ikona
// yansıtalım" + "sanal dron ise haritada 3 boyutlu bir rampa gelmeli ve rampadan fırlatılmalı".
//  * GÖVDE: 3B ikon motoru (IkonMuh) sabit kanat için "dron_<g>__r3" varlığını models/ucak.glb ile kurar. Dronun araç tipi sabit kanatsa
//    (dron kaydındaki tip; tip yoksa telemetrideki MAV_TYPE 1) aynı varlığın modeli /static/models/caymaz-sim.glb yapılır ve yönelimi
//    canlı telemetriden (yön, yunuslama, yatış) hesaplanır; motor çalışırken pervane döner. VTOL ve çok rotorlular olduğu gibi kalır.
//    3B ikonlar kapalıysa (harita düğmesi) varlık yoktur, bir şey yapılmaz.
//  * RAMPA: sanal + sabit kanat + fırlatma yöntemi "Fırlatma Rampası" olan uçuşta sunucu köprü bilgisinde rampa konumunu verir
//    (drone_hub.SitlDrone.info → ramp {lat, lon, hdg, angle}; SITL ev konumu ve yönü). Rampa birkaç kutudan çizilir (eğimli ray, iki ayak,
//    taban); her yakınlıkta seçilebilsin diye boyu uçak ikonu gibi ekran ölçeğiyle büyür (en az RAMPA_BOY_M metre).
// Klasik <script>; yalnız var + function kullanılır.
// =================================================================
(function () {
  "use strict";
  var GOVDE = "/static/models/caymaz-sim.glb";
  var GOVDE_OLCEK = 12;       // CAYMAZ ~3,3 m kanat açıklığı; ucak.glb ikonuyla (≈45 m) aynı görünür boyut
  var RAMPA_BOY_M = 40;       // rampanın en küçük boyu (m) — ikon ölçeği
  var RAMPA_BOY_PX = 170;     // uzaktan bakışta rampanın ekrandaki boyu (piksel)

  function V() { try { return (typeof viewer !== "undefined" && viewer && viewer.entities) ? viewer : null; } catch (e) { return null; } }
  function veri(g) { try { return (typeof sonVeri !== "undefined" && sonVeri) ? sonVeri[g] : null; } catch (e) { return null; } }
  function ucus(g) { try { return (typeof window.hepgoUcusBul === "function") ? window.hepgoUcusBul(g) : null; } catch (e) { return null; } }
  function hedefler() { try { return (typeof KOPRU_OF !== "undefined" && KOPRU_OF) ? KOPRU_OF : {}; } catch (e) { return {}; } }
  function kopru(bid) { try { return (typeof KOPRULER !== "undefined" && KOPRULER) ? KOPRULER[String(bid)] : null; } catch (e) { return null; } }
  function rad(d) { return Cesium.Math.toRadians(Number(d) || 0); }

  // ---- CAYMAZ gövdesi ----
  function sabitKanatMi(g) {
    var f = ucus(g), d = veri(g);
    if (f && f.frame) return f.frame === "sabit_kanat";
    return !!d && Number(d.arac_tipi) === 1;   // MAV_TYPE_FIXED_WING
  }
  function govdeUygula(g, ent) {
    if (ent.__hepgoGovde || !ent.model) return;
    ent.__hepgoGovde = true;
    var konum = ent.position;
    ent.model.uri = GOVDE;
    ent.model.scale = GOVDE_OLCEK;
    ent.model.colorBlendAmount = 0.35;   // CAYMAZ'ın kendi renkleri seçilsin; dron rengi yine ayırt ettirir
    // CAYMAZ modelinde burun glTF +Z (Cesium model ekseni +X): Cesium yön/yunuslama/yatış tanımı doğrudan uygulanır
    // (yön 0 = doğu olduğundan -90°; Cesium yunuslaması da burun yukarı pozitiftir; tarayıcıda doğrulandı).
    ent.orientation = new Cesium.CallbackProperty(function (zaman) {
      var d = veri(g) || {};
      var p = konum.getValue(zaman);
      if (!p) return undefined;
      var hpr = new Cesium.HeadingPitchRoll(rad((Number(d.heading) || 0) - 90), rad(d.pitch), rad(d.roll));
      return Cesium.Transforms.headingPitchRollQuaternion(p, hpr);
    }, false);
    try {   // pervane: motor çalışırken (ARM + gaz) döner
      ent.model.nodeTransformations = {
        prop: {
          rotation: new Cesium.CallbackProperty(function () {
            var d = veri(g) || {};
            var gaz = Number(d.gaz) || 0;
            var aci = (d.armed && gaz > 3) ? (Date.now() / 1000) * (6 + gaz * 0.3) : 0;
            return Cesium.Quaternion.fromAxisAngle(Cesium.Cartesian3.UNIT_Z, aci % (2 * Math.PI));
          }, false)
        }
      };
    } catch (e) {}
  }

  // ---- 3B rampa ----
  var rampalar = {};   // köprü kimliği → {ents: [...], r: {lat, lon, hdg, angle}}
  function rampaBoyu(r) {
    var v = V();
    try {
      var mpp = v.camera.getPixelSize(new Cesium.BoundingSphere(Cesium.Cartesian3.fromDegrees(r.lon, r.lat, 0), 1),
        v.scene.drawingBufferWidth, v.scene.drawingBufferHeight);
      if (isFinite(mpp) && mpp > 0) return Math.max(RAMPA_BOY_M, mpp * RAMPA_BOY_PX);
    } catch (e) {}
    return RAMPA_BOY_M;
  }
  function ileri(r, m, yuk) {   // rampa başından yön doğrultusunda m metre ilerideki nokta (yerden yuk metre)
    var h = rad(r.hdg), k = 111320;
    return Cesium.Cartesian3.fromDegrees(r.lon + (m * Math.sin(h)) / (k * Math.cos(rad(r.lat))), r.lat + (m * Math.cos(h)) / k, yuk);
  }
  function kutu(v, kimlik, r, renk, hesap) {   // hesap(L) → {m, yuk, boyut:[x, y, z], egim}
    return v.entities.add({
      id: kimlik,
      position: new Cesium.CallbackProperty(function () { var q = hesap(rampaBoyu(r)); return ileri(r, q.m, q.yuk); }, false),
      orientation: new Cesium.CallbackProperty(function () {
        var q = hesap(rampaBoyu(r));
        return Cesium.Transforms.headingPitchRollQuaternion(ileri(r, q.m, q.yuk), new Cesium.HeadingPitchRoll(rad(r.hdg - 90), rad(q.egim || 0), 0));
      }, false),
      box: {
        dimensions: new Cesium.CallbackProperty(function () { var b = hesap(rampaBoyu(r)).boyut; return new Cesium.Cartesian3(b[0], b[1], b[2]); }, false),
        material: Cesium.Color.fromCssColorString(renk),
        outline: true, outlineColor: Cesium.Color.BLACK.withAlpha(0.55),
        heightReference: Cesium.HeightReference.RELATIVE_TO_GROUND
      }
    });
  }
  function rampaKur(bid, r) {
    var v = V(); if (!v) return;
    var es = rampalar[bid];
    if (es && es.r.lat === r.lat && es.r.lon === r.lon && es.r.hdg === r.hdg && es.r.angle === r.angle) return;
    rampaSil(bid);
    var a = rad(r.angle || 15), c = Math.cos(a), s = Math.sin(a), on = "hepgo_rampa_" + bid + "_";
    var ayak = function (oran) {
      return function (L) { var yuk = oran * L * s; return { m: (oran - 0.12) * L * c, yuk: yuk / 2, boyut: [0.035 * L, 0.035 * L, yuk] }; };
    };
    rampalar[bid] = { r: r, ents: [
      // ray: uçağın durduğu noktanın biraz gerisinden başlar, yön doğrultusunda yükselir
      kutu(v, on + "ray", r, "#f2c230", function (L) { return { m: 0.38 * L * c, yuk: 0.5 * L * s + 0.02 * L, boyut: [L, 0.07 * L, 0.025 * L], egim: r.angle || 15 }; }),
      kutu(v, on + "ayak1", r, "#6b7785", ayak(0.92)),
      kutu(v, on + "ayak2", r, "#6b7785", ayak(0.5)),
      kutu(v, on + "taban", r, "#4a5560", function (L) { return { m: 0.38 * L * c, yuk: 0.006 * L, boyut: [L * c, 0.13 * L, 0.012 * L] }; })
    ] };
  }
  function rampaSil(bid) {
    var es = rampalar[bid], v = V();
    if (!es) return;
    es.ents.forEach(function (e) { try { v && v.entities.remove(e); } catch (x) {} });
    delete rampalar[bid];
  }

  function tara() {
    var v = V();
    if (!v || typeof Cesium === "undefined") return;
    var h = hedefler(), gorulen = {}, g, f, ent, k;
    for (g in h) {
      if (!h.hasOwnProperty(g)) continue;
      try {
        ent = v.entities.getById("dron_" + g + "__r3");
        if (ent && sabitKanatMi(Number(g))) govdeUygula(Number(g), ent);
        f = ucus(Number(g));
        if (f && f.protocol === "sanal" && f.frame === "sabit_kanat" && f.launch === "RAMPA") {
          k = kopru(h[g].bridge_id);
          if (k && k.ramp && isFinite(k.ramp.lat) && isFinite(k.ramp.lon)) { rampaKur(String(h[g].bridge_id), k.ramp); gorulen[String(h[g].bridge_id)] = 1; }
        }
      } catch (e) {}
    }
    for (k in rampalar) if (rampalar.hasOwnProperty(k) && !gorulen[k]) rampaSil(k);
  }
  setInterval(tara, 1000);
  window.hepgoGovde = { tara: tara, rampalar: rampalar };
})();
