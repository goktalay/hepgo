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
  var CEVIRI = { "BAĞLANTI": { en: "LINK" }, "paket/sn": { en: "pkt/s" }, "KESİK": { en: "LOST" }, "ELLE": { en: "MANUAL" },
    "İki hat: ● etkin hat (komutlar bu hattan gider). Hat adına tıklayınca o hat sabitlenir; yeniden tıklayınca otomatik seçime döner.": { en: "Two links: ● active link (commands use it). Click a link name to pin it; click again for automatic selection." }, "sn": { en: "s" }, "veri bekleniyor": { en: "waiting for data" },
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

  // Çift hat (uçuşta iki köprü; hepgo_ws.js hepgoHat): her hat ayrı seri ve ayrı renkte çizgi; etkin hat ● ile işaretlenir.
  var RENK2 = ["#4fdc8a", "#35d0ff"];
  function hatlar(g) { try { return window.hepgoHat ? window.hepgoHat.durum(g) : null; } catch (e) { return null; } }
  function seriOrnek(k, p, simdi) {
    var s = SERI[k] || (SERI[k] = { son: null, an: simdi, nokta: [], kesik: null, goruldu: false });
    var hiz = 0, dt = Math.max(0.25, (simdi - s.an) / 1000);
    if (p !== null && isFinite(p) && s.son !== null && p >= s.son) hiz = (p - s.son) / dt;
    if (p !== null && isFinite(p)) { if (s.son !== null && p > s.son) s.goruldu = true; s.son = p; }
    s.an = simdi;
    var ham = hiz;
    if (hiz > 0 && s.ham > 0) hiz = (hiz + s.ham) / 2;
    s.ham = ham;
    s.nokta.push(hiz);
    if (s.nokta.length > PENCERE) s.nokta.shift();
    if (hiz > 0) s.kesik = null; else if (s.goruldu && s.kesik === null) s.kesik = simdi;
    return s;
  }
  function cizCift(kart, g, hd, seriler) {
    var kutu = kart.querySelector(":scope > .hepgo-bag");
    if (!kutu) { ciz(kart, g, seriler[0]); kutu = kart.querySelector(":scope > .hepgo-bag"); }
    else if (kutu !== kart.lastElementChild) kart.appendChild(kutu);
    var hepsiKesik = seriler.every(function (s) { return s.kesik !== null; }), gorulen = seriler.some(function (s) { return s.goruldu; });
    kutu.classList.add("cift");
    kutu.classList.toggle("kesik", gorulen && hepsiKesik);
    kutu.classList.toggle("bekliyor", !gorulen);
    kutu.title = T("Drondan gelen paket sayısı (son 90 sn). Çizgi sıfıra inerse bağlantı kesilmiştir.") + "\n" + T("İki hat: ● etkin hat (komutlar bu hattan gider). Hat adına tıklayınca o hat sabitlenir; yeniden tıklayınca otomatik seçime döner.");
    var et = kutu.firstChild;
    et.firstChild.textContent = T("BAĞLANTI") + (hd.elle !== null ? " · " + T("ELLE") : "");
    var sp = et.lastChild;
    var imza = hd.hatlar.map(function (h) { return h.bridge_id; }).join(",");
    if (sp.dataset.imza !== imza) {   // düğmeler bir kez kurulur; sonra yalnız metin / sınıf güncellenir (tıklama kaçmasın)
      sp.dataset.imza = imza;
      while (sp.firstChild) sp.removeChild(sp.firstChild);
      hd.hatlar.forEach(function (h, i) {
        var b = document.createElement("button");
        b.type = "button"; b.style.color = RENK2[i % 2];
        b.addEventListener("pointerdown", function (ev) { ev.stopPropagation(); });
        b.addEventListener("click", function (ev) {
          ev.stopPropagation(); ev.preventDefault();
          var d = hatlar(g);
          window.hepgoHat.sec(g, d && d.elle === h.bridge_id ? null : h.bridge_id);
        });
        sp.appendChild(b);
      });
    }
    // iş etiketleri: hangi işlem hangi hattan gidiyor (1 / 2, hattın rengiyle); süren iş dolu, biten soluk
    var isler = [], isKutu = kutu.querySelector(".hepgo-bag-is");
    try { isler = window.hepgoHat.isler(g) || []; } catch (e) {}
    if (!isKutu) { isKutu = document.createElement("div"); isKutu.className = "hepgo-bag-is"; kutu.insertBefore(isKutu, kutu.lastChild); }
    var isImza = JSON.stringify(isler);
    if (isKutu.dataset.imza !== isImza) {
      isKutu.dataset.imza = isImza;
      while (isKutu.firstChild) isKutu.removeChild(isKutu.firstChild);
      isler.forEach(function (x) {
        var e = document.createElement("span"), no = document.createElement("b");
        e.className = "hepgo-bag-isler" + (x.surer ? " surer" : x.ok === false ? " hata" : " bitti");
        no.textContent = String(x.no); no.style.background = RENK2[(x.no - 1) % 2];
        e.appendChild(no); e.appendChild(document.createTextNode(x.name + (x.surer ? "\u2026" : x.ok === false ? " \u2715" : " \u2713")));
        isKutu.appendChild(e);
      });
    }
    hd.hatlar.forEach(function (h, i) {
      var s = seriler[i], son = s.nokta.length ? s.nokta[s.nokta.length - 1] : 0, b = sp.children[i];
      var sinif = "hepgo-bag-hat" + (h.aktif ? " aktif" : "") + (s.kesik !== null && s.goruldu ? " kesik" : "") + (hd.elle === h.bridge_id ? " elle" : "");
      var metin = h.no + " " + (h.aktif ? "\u25cf " : "") + h.ad + " " + (!s.goruldu ? "\u2014" : s.kesik !== null ? T("KESİK") : Math.round(son));
      if (b.className !== sinif) b.className = sinif;
      if (b.textContent !== metin) b.textContent = metin;
    });
    var c = kutu.lastChild, w = c.clientWidth, hh = c.clientHeight;
    if (!w || !hh) return;
    var o = window.devicePixelRatio || 1;
    if (c.width !== Math.round(w * o) || c.height !== Math.round(hh * o)) { c.width = Math.round(w * o); c.height = Math.round(hh * o); }
    var x = c.getContext("2d");
    x.setTransform(o, 0, 0, o, 0, 0); x.clearRect(0, 0, w, hh);
    var tepe = 10, i, j;
    for (j = 0; j < seriler.length; j++) for (i = 0; i < seriler[j].nokta.length; i++) if (seriler[j].nokta[i] > tepe) tepe = seriler[j].nokta[i];
    tepe *= 1.15;
    var adim = w / (PENCERE - 1), taban = hh - 1.5;
    x.strokeStyle = "rgba(255,255,255,.10)"; x.lineWidth = 1;
    x.beginPath(); x.moveTo(0, taban + 0.5); x.lineTo(w, taban + 0.5); x.stroke();
    for (j = 0; j < seriler.length; j++) {
      var nk = seriler[j].nokta, n = nk.length, bas = PENCERE - n;
      x.lineWidth = hd.hatlar[j].aktif ? 2 : 1.3; x.lineJoin = "round";
      for (i = 1; i < n; i++) {
        var sifir = nk[i] <= 0 && nk[i - 1] <= 0, kay = sifir ? j * 2.5 : 0;   // sıfırda iki çizgi üst üste binmesin
        x.strokeStyle = sifir ? "#ff5a5a" : RENK2[j % 2];
        x.beginPath(); x.moveTo((bas + i - 1) * adim, taban - (nk[i - 1] / tepe) * (hh - 4) - kay); x.lineTo((bas + i) * adim, taban - (nk[i] / tepe) * (hh - 4) - kay); x.stroke();
      }
    }
  }

  function ornekle() {
    var kartlar = document.querySelectorAll("[id^='dronKart_']"), i, simdi = Date.now();
    for (i = 0; i < kartlar.length; i++) {
      var g = Number(kartlar[i].id.slice(9));
      if (!isFinite(g)) continue;
      var k = anahtar(g);   // uçuşa bağlı: bağlantı kopunca kart yer tutucuya dönse de geçmiş korunur
      var hd = hatlar(g);
      if (hd && hd.hatlar.length > 1) {
        var kk = "f" + hd.ucus;
        cizCift(kartlar[i], g, hd, hd.hatlar.map(function (h) { return seriOrnek(kk + ":" + h.bridge_id, h.pkt, simdi); }));
        continue;
      }
      var eskiKutu = kartlar[i].querySelector(":scope > .hepgo-bag.cift");
      if (eskiKutu) eskiKutu.remove();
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
