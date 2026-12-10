// HEPGO — dron kartının en altında BAĞLANTI ZAMAN ÇİZGİSİ: drondan sunucuya ulaşan MAVLink paket sayısı (paket/sn), son 90 saniye.
// Kaynak: durum paketindeki birikimli sayaç (state.pkt; app/drone_hub.py _feed_msgs). Her saniye sayaç farkı örneklenir; bağlantı
// kesilince durum paketi gelmez → fark 0 → çizgi sıfıra iner ve kesinti kırmızı görünür. Sayaç geri giderse (sanal dron yeniden
// başladı) o örnek 0 sayılır. Sayfa açıkken geçmiş tutulur; kart yeniden çizilse de grafik kaybolmaz.
// Klasik <script>; yalnız var + function kullanılır.
/* global KOPRU_OF, DURUM, FLIGHTS */
(function () {
  "use strict";
  var PENCERE = 90;          // sn
  var SERI = {};             // uçuş (f<id>) ya da kart (g<no>) → {son: sayaç, an: ms, nokta: [paket/sn …], kesik: ms | null}
  var CEVIRI = { "BAĞLANTI": { en: "LINK" }, "paket/sn": { en: "pkt/s" }, "KESİK": { en: "LOST" }, "sn": { en: "s" }, "veri bekleniyor": { en: "waiting for data" },
    "Drondan gelen paket sayısı (son 90 sn). Çizgi sıfıra inerse bağlantı kesilmiştir.": { en: "Packets received from the drone (last 90 s). A flat zero line means the link is lost." } };
  function T(s) {
    var d = (document.documentElement.lang || "tr").slice(0, 2);
    if (d === "tr") return s;
    var c = CEVIRI[s];
    return (c && (c[d] || c.en)) || s;
  }
  function anahtar(g) {
    try { var f = (typeof window.hepgoUcusBul === "function") ? window.hepgoUcusBul(g) : null; if (f) return "f" + f.id; } catch (e) {}
    try {   // bağlantı kopunca kart yer tutucuya döner (sysid 900 + uçuş id; hepgo_ws.js)
      if (g >= 900 && typeof FLIGHTS !== "undefined") for (var i = 0; i < FLIGHTS.length; i++) if (Number(FLIGHTS[i].id) === g - 900) return "f" + FLIGHTS[i].id;
    } catch (e2) {}
    return "g" + g;
  }
  function sayac(g) {
    try {
      var h = KOPRU_OF[Number(g)];
      var d = h ? DURUM[h.bridge_id + ":" + h.sysid] : null;
      var s = d && d.state ? d.state.pkt : null;
      return (s === null || s === undefined) ? null : Number(s);
    } catch (e) { return null; }
  }

  function ornekle() {
    var kartlar = document.querySelectorAll("[id^='dronKart_']"), i, simdi = Date.now();
    for (i = 0; i < kartlar.length; i++) {
      var g = Number(kartlar[i].id.slice(9));
      if (!isFinite(g)) continue;
      var k = anahtar(g);   // uçuşa bağlı: bağlantı kopunca kart yer tutucuya dönse de geçmiş korunur
      var s = SERI[k] || (SERI[k] = { son: null, an: simdi, nokta: [], kesik: null, goruldu: false });
      var p = sayac(g), hiz = 0, dt = Math.max(0.25, (simdi - s.an) / 1000);
      if (p !== null && s.son !== null && p >= s.son) hiz = (p - s.son) / dt;
      if (p !== null) { if (s.son !== null && p > s.son) s.goruldu = true; s.son = p; }
      s.an = simdi;
      var ham = hiz;   // durum paketi hız sınırlı gelir → saniyelik örnek titrer: paket varken iki örneğin ortalaması (sıfır hemen sıfır kalır)
      if (hiz > 0 && s.ham > 0) hiz = (hiz + s.ham) / 2;
      s.ham = ham;
      s.nokta.push(hiz);
      if (s.nokta.length > PENCERE) s.nokta.shift();
      if (hiz > 0) s.kesik = null; else if (s.goruldu && s.kesik === null) s.kesik = simdi;
      ciz(kartlar[i], g, s);
    }
  }

  function ciz(kart, g, s) {
    var kutu = kart.querySelector(":scope > .hepgo-bag");
    if (!kutu) {
      kutu = document.createElement("div"); kutu.className = "hepgo-bag";
      kutu.title = T("Drondan gelen paket sayısı (son 90 sn). Çizgi sıfıra inerse bağlantı kesilmiştir.");
      var et = document.createElement("div"); et.className = "hepgo-bag-et";
      et.appendChild(document.createElement("b")); et.appendChild(document.createElement("span"));
      kutu.appendChild(et); kutu.appendChild(document.createElement("canvas"));
      kart.appendChild(kutu);
    } else if (kutu !== kart.lastElementChild) kart.appendChild(kutu);   // hep en altta
    var son = s.nokta.length ? s.nokta[s.nokta.length - 1] : 0, kesik = s.kesik !== null;
    kutu.classList.toggle("kesik", kesik);
    kutu.classList.toggle("bekliyor", !s.goruldu);
    kutu.firstChild.firstChild.textContent = T("BAĞLANTI");
    kutu.firstChild.lastChild.textContent = !s.goruldu ? T("veri bekleniyor")
      : kesik ? T("KESİK") + " · " + Math.round((Date.now() - s.kesik) / 1000) + " " + T("sn") : Math.round(son) + " " + T("paket/sn");
    var c = kutu.lastChild, w = c.clientWidth, h = c.clientHeight;
    if (!w || !h) return;   // kart kapalı / gizli
    var o = window.devicePixelRatio || 1;
    if (c.width !== Math.round(w * o) || c.height !== Math.round(h * o)) { c.width = Math.round(w * o); c.height = Math.round(h * o); }
    var x = c.getContext("2d");
    x.setTransform(o, 0, 0, o, 0, 0);
    x.clearRect(0, 0, w, h);
    var n = s.nokta.length, tepe = 10, i;
    for (i = 0; i < n; i++) if (s.nokta[i] > tepe) tepe = s.nokta[i];
    tepe *= 1.15;
    var adim = w / (PENCERE - 1), bas = PENCERE - n, taban = h - 1.5;
    function X(k) { return (bas + k) * adim; }
    function Y(v) { return taban - (v / tepe) * (h - 4); }
    x.strokeStyle = "rgba(255,255,255,.10)"; x.lineWidth = 1;
    x.beginPath(); x.moveTo(0, taban + 0.5); x.lineTo(w, taban + 0.5); x.stroke();
    if (!n) return;
    // dolgu
    x.beginPath(); x.moveTo(X(0), taban);
    for (i = 0; i < n; i++) x.lineTo(X(i), Y(s.nokta[i]));
    x.lineTo(X(n - 1), taban); x.closePath();
    x.fillStyle = "rgba(60,200,110,.22)"; x.fill();
    // çizgi: paket varken yeşil, sıfırken kırmızı
    x.lineWidth = 1.6; x.lineJoin = "round";
    for (i = 1; i < n; i++) {
      var sifir = s.nokta[i] <= 0 && s.nokta[i - 1] <= 0;
      x.strokeStyle = sifir ? "#ff5a5a" : "#4fdc8a";
      x.beginPath(); x.moveTo(X(i - 1), Y(s.nokta[i - 1])); x.lineTo(X(i), Y(s.nokta[i])); x.stroke();
    }
  }

  window.hepgoBaglanti = { seri: SERI, ornekle: ornekle };
  setInterval(ornekle, 1000);
})();
