// =================================================================
// HEPGO - dron kartı ekleri (GÖKTUNGU dronlar.js DEĞİŞTİRİLMEZ; hepgo_mp.js'ten sonra yüklenir)
// -----------------------------------------------------------------
// Kullanıcı isteği: "her dronu ayrı dron izleme sayfasından takip edebileyim … dron paneline bir düğme" ve "canlı uçuş ekranındaki
// dron panellerini de kapatabileyim; kapatınca küçük bir dron ikonu ve dron ismi ekranın sol üstünde alt alta gelsin".
//  * İZLEME düğmesi (ekran ikonu): dronun canlı telemetrisini AYRI tarayıcı penceresinde açar (/static/dron.html?task=&drone=;
//    çok ekranlı kullanım). Sanal ve gerçek dronlarda aynıdır; uçuşa bağlanmamış köprüde (dron kimliği yok) ve dış izleme linkinde yoktur.
//  * KAPAT düğmesi (göz ikonu): kartı gizler; sol üstteki çip sütununa küçük bir çip (ikon + dron adı) eklenir, çipe tıklayınca kart
//    geri gelir. Kartlar gizlenince kalanlar yukarı kayar; çip sütunu sol üstteki açık kartların ALTINA, hepsi kapalıysa en üste dizilir.
//    Kapalı kartlar görev başına localStorage 'hepgo.kart.kapali.<görev>' altında saklanır.
// Klasik <script>; yalnız var + function kullanılır.
// =================================================================
(function () {
  "use strict";
  var IZLE = !!document.documentElement.dataset.hepgoIzle;
  var SOZ = {
    "Dronu ayrı pencerede izle (telemetri, HUD, kamera)": { en: "Watch this drone in a separate window (telemetry, HUD, camera)" },
    "Paneli kapat (sol üstte küçük simge kalır)": { en: "Close panel (a small icon stays at the top left)" },
    "Paneli aç": { en: "Open panel" },
    "Pencere açılamadı; tarayıcının açılır pencere engelini kaldırın.": { en: "Could not open the window; allow pop-ups for this site." }
  };
  function T(s) {
    var d = "tr";
    try { d = (typeof hepgoDil === "function" ? hepgoDil() : document.documentElement.lang) || "tr"; } catch (e) {}
    d = String(d).slice(0, 2);
    return (d !== "tr" && SOZ[s] && (SOZ[s][d] || SOZ[s].en)) || s;
  }
  function gorev() { try { return (typeof GOREV_ID !== "undefined") ? GOREV_ID : null; } catch (e) { return null; } }
  function ucus(g) {
    try { var f = (typeof window.hepgoUcusBul === "function") ? window.hepgoUcusBul(g) : null; if (f) return f; } catch (e) {}
    // Telemetrisi henüz gelmeyen dron (yer tutucu kart; hepgo_ws.js hepgo_yer): uçuş, karttaki uçuş kimliğinden bulunur → izleme düğmesi
    // bağlantı kurulmadan da görünür (pencere açılır, veri gelince dolar).
    try {
      var d = (typeof sonVeri !== "undefined" && sonVeri) ? sonVeri[g] : null;
      if (d && d.hepgo_yer && typeof FLIGHTS !== "undefined") for (var i = 0; i < FLIGHTS.length; i++) if (FLIGHTS[i].id === d.hepgo_ucus) return FLIGHTS[i];
    } catch (e2) {}
    return null;
  }
  function hedef(g) { try { return (typeof KOPRU_OF !== "undefined" && KOPRU_OF) ? KOPRU_OF[Number(g)] : null; } catch (e) { return null; } }
  function durum(g) {
    var h = hedef(g);
    try { return (h && typeof DURUM !== "undefined" && DURUM[h.bridge_id + ":" + h.sysid]) ? DURUM[h.bridge_id + ":" + h.sysid].state : null; } catch (e) { return null; }
  }
  function anahtar(g) { var f = ucus(g); return f ? "f" + f.id : "g" + g; }

  // ---- kapalı kart kaydı ----
  var KAPALI = null;
  function depoAdi() { return "hepgo.kart.kapali." + (gorev() || "x"); }
  function kapaliYukle() {
    if (KAPALI) return KAPALI;
    KAPALI = {};
    try { (JSON.parse(localStorage.getItem(depoAdi()) || "[]") || []).forEach(function (k) { KAPALI[String(k)] = 1; }); } catch (e) {}
    return KAPALI;
  }
  function kapaliYaz() { try { localStorage.setItem(depoAdi(), JSON.stringify(Object.keys(KAPALI || {}))); } catch (e) {} }

  function dugme(sinif, ikon, baslik, is) {
    var b = document.createElement("button");
    b.type = "button"; b.className = "hepgo-kart-btn " + sinif; b.title = baslik;
    b.innerHTML = "<i class='fa-solid " + ikon + "'></i>";
    var durdur = function (ev) { ev.stopPropagation(); };   // başlık tıklaması kartı açıp kapatmasın / sürüklemesin
    b.addEventListener("pointerdown", durdur);
    b.addEventListener("pointerup", durdur);
    b.addEventListener("mousedown", durdur);
    b.addEventListener("dblclick", durdur);
    b.addEventListener("click", function (ev) { ev.stopPropagation(); ev.preventDefault(); is(); });
    return b;
  }
  function izlemeAc(g) {
    var f = ucus(g), gid = gorev(), h = hedef(g);
    if (!f || !gid) return;
    var w = null;
    // Pencere adı KARTA özgüdür (köprü + sysid): aynı köprüdeki iki dron aynı uçuşa eşlense bile her dron AYRI pencerede açılır; aynı
    // karta yeniden basılınca o dronun penceresi öne gelir. ?bridge=&sysid= sayfaya tam olarak bu kartın telemetrisini gösterir.
    var ek = h ? "&bridge=" + encodeURIComponent(h.bridge_id) + "&sysid=" + encodeURIComponent(h.sysid) : "";
    var ad = "hepgo-dron-" + gid + "-" + (h ? String(h.bridge_id).replace("-", "s") + "-" + h.sysid : "d" + f.drone_id);
    try { w = window.open("/static/dron.html?task=" + encodeURIComponent(gid) + "&drone=" + encodeURIComponent(f.drone_id) + ek, ad, "popup=yes,width=1180,height=720"); } catch (e) {}
    if (w) { try { w.focus(); } catch (e) {} } else if (typeof hwToast === "function") hwToast(T("Pencere açılamadı; tarayıcının açılır pencere engelini kaldırın."), "uyari", "HEPGO");
  }
  function kapat(g, kapali) {
    kapaliYukle();
    if (kapali) KAPALI[anahtar(g)] = 1; else delete KAPALI[anahtar(g)];
    kapaliYaz();
    tara();
  }
  function sutun() {
    var s = document.getElementById("hepgoKartCipler");
    if (!s) { s = document.createElement("div"); s.id = "hepgoKartCipler"; document.body.appendChild(s); }
    return s;
  }
  function ucakMi(st) { var t = st ? Number(st.type) : NaN; return t === 1 || (t >= 19 && t <= 25) || t === 28; }   // sabit kanat / VTOL

  function tara() {
    kapaliYukle();
    var kartlar = document.querySelectorAll("[id^='dronKart_']");
    var canli = {};
    for (var i = 0; i < kartlar.length; i++) {
      var kart = kartlar[i], g = Number(kart.id.slice(9));
      var bas = kart.querySelector(".dron-kart-baslik");
      if (!bas) continue;
      var f = ucus(g);
      // --- başlık düğmeleri ---
      var bIzle = bas.querySelector(".hepgo-izle-btn"), bKapat = bas.querySelector(".hepgo-kapat-btn");
      var once = bas.querySelector(".hepgo-mp-kart-btn") || bas.querySelector(".hk-bagla");
      if (f && f.drone_id && !IZLE) {
        if (!bIzle) {
          bIzle = (function (gg) { return dugme("hepgo-izle-btn", "fa-display", T("Dronu ayrı pencerede izle (telemetri, HUD, kamera)"), function () { izlemeAc(gg); }); })(g);
          if (once) bas.insertBefore(bIzle, once); else bas.appendChild(bIzle);
        }
      } else if (bIzle) bIzle.remove();
      if (!bKapat) {
        bKapat = (function (gg) { return dugme("hepgo-kapat-btn", "fa-eye-slash", T("Paneli kapat (sol üstte küçük simge kalır)"), function () { kapat(gg, true); }); })(g);
        var ilk = bas.querySelector(".hepgo-izle-btn") || once;
        if (ilk) bas.insertBefore(bKapat, ilk); else bas.appendChild(bKapat);
      }
      // --- kapalı kart → çip ---
      var k = anahtar(g), gizli = !!KAPALI[k];
      var cip = document.getElementById("hepgoKartCip_" + g);
      kart.classList.toggle("hepgo-kart-gizli", gizli);
      if (gizli) {
        canli[g] = 1;
        if (!cip) {
          cip = document.createElement("button");
          cip.type = "button"; cip.id = "hepgoKartCip_" + g; cip.className = "hepgo-kart-cip"; cip.title = T("Paneli aç");
          cip.innerHTML = "<i class='fa-solid'></i><span></span>";
          (function (gg) { cip.addEventListener("click", function (ev) { ev.stopPropagation(); kapat(gg, false); }); })(g);
        }
        var kutu = sutun();
        if (cip.parentNode !== kutu) kutu.appendChild(cip);
        var adEl = bas.querySelector(".dk-ad"), ad = adEl ? adEl.textContent.trim() : "";
        if (!ad && f) ad = f.label || f.name || "";
        var st = durum(g), sp = cip.querySelector("span"), ik = cip.querySelector("i");
        if (sp.textContent !== ad) sp.textContent = ad || ("D" + g);
        ik.className = "fa-solid " + (ucakMi(st) ? "fa-plane" : "fa-helicopter");
        cip.classList.toggle("armed", !!(st && st.armed));
      } else if (cip) cip.remove();
    }
    var cipler = document.querySelectorAll(".hepgo-kart-cip");   // kartı kalmayan çipler
    for (var j = 0; j < cipler.length; j++) if (!canli[Number(cipler[j].id.slice(13))]) cipler[j].remove();
    // çip sütunu: sol üstte duran açık kartların altı (yoksa en üst)
    var s = document.getElementById("hepgoKartCipler");
    if (s) {
      var alt = 10, solK = 52;
      for (var n = 0; n < kartlar.length; n++) {
        if (kartlar[n].classList.contains("hepgo-kart-gizli")) continue;
        var r = kartlar[n].getBoundingClientRect();
        if (r.width && r.left < 140 && r.top < window.innerHeight * 0.6) { alt = Math.max(alt, r.bottom + 6); solK = Math.round(r.left); }
      }
      s.style.left = solK + "px"; s.style.top = Math.round(alt) + "px";
      s.hidden = !s.children.length;
    }
  }
  window.hepgoKartTara = tara;
  setInterval(tara, 1000);
  document.addEventListener("click", function () { setTimeout(tara, 60); setTimeout(tara, 350); }, true);   // kart açılıp kapanınca sütun hemen yer değiştirsin
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", tara); else setTimeout(tara, 0);
})();
