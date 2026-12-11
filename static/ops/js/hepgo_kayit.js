// =================================================================
// HEPGO - Canlı Uçuş › EKRANI VİDEO OLARAK KAYDET (hepgo_kayit.js)
// -----------------------------------------------------------------
// Harita düğme grubundaki kayıt düğmesi: tarayıcının ekran yakalama izniyle (getDisplayMedia; bu sekme önerilir) Canlı Uçuş
// ekranını — harita, dron kartları, yüzen kamera pencereleri dahil sekmenin tamamını — video dosyasına kaydeder. Kayıt TARAYICIDA
// yapılır, sunucuya gönderilmez; dosya bilgisayarın İndirilenler klasörüne iner. Uzun uçuşlarda bellek dolmasın diye kayıt
// PARCA_DK dakikada bir ayrı dosyaya bölünür (…_p2, …_p3; her parça tek başına oynatılır). Sekme kapatılırsa / sayfadan çıkılırsa
// o ana kadarki parça indirilir (tarayıcı izin verdiği ölçüde). Dış izleme linkinde düğme yoktur.
// Klasik <script>; yalnız var + function kullanılır.
// =================================================================
/* global GOREV_BILGI, hwToast */
(function () {
  "use strict";
  if (document.documentElement.dataset.hepgoIzle) return;
  var PARCA_DK = 10, BIT_HIZI = 5000000;
  var SOZ = {
    "Ekranı video olarak kaydet": { en: "Record the screen as video" }, "Kaydı durdur ve indir": { en: "Stop recording and download" },
    "Bu tarayıcı ekran kaydını desteklemiyor (Chrome, Edge ya da Firefox'un güncel sürümünü kullanın).": { en: "This browser does not support screen recording (use a current Chrome, Edge or Firefox)." },
    "Ekran kaydı başlatılamadı": { en: "Screen recording could not start" }, "Ekran kaydı izni verilmedi.": { en: "Screen capture permission was not granted." },
    "Ekran kaydı başladı. Durdurmak için aynı düğmeye basın.": { en: "Screen recording started. Press the same button to stop." },
    "Ekran kaydı indirildi": { en: "Screen recording downloaded" }, "parça": { en: "part" }, "KAYIT": { en: "REC" }
  };
  function T(s) {
    var d = "tr";
    try { d = (typeof hepgoDil === "function" ? hepgoDil() : document.documentElement.lang) || "tr"; } catch (e) {}
    d = String(d).slice(0, 2);
    return (d !== "tr" && SOZ[s] && (SOZ[s][d] || SOZ[s].en)) || s;
  }
  function bildir(m, sev) { try { if (typeof hwToast === "function") hwToast(m, sev || "bilgi", T("KAYIT")); } catch (e) {} }
  // Yakalama ve indirme ÜST pencerede yapılır (HEPGO kabuğu; aynı köken): sekmenin tamamı — harekât ekranı çerçevesi + üstündeki yüzen
  // kamera pencereleri — kayda girer. Üst pencereye erişilemezse (doğrudan açılmış sayfa) bu pencere kullanılır.
  function pencere() { try { if (window.top && window.top.location.origin === location.origin && window.top.navigator.mediaDevices) return window.top; } catch (e) {} return window; }
  function tur(W) {
    var adaylar = ["video/mp4;codecs=avc1.640028", "video/mp4", "video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"];
    for (var i = 0; i < adaylar.length; i++) { try { if (W.MediaRecorder.isTypeSupported(adaylar[i])) return adaylar[i]; } catch (e) {} }
    return "";
  }
  function iki(n) { return (n < 10 ? "0" : "") + n; }
  function dosyaAdi(k) {
    var t = k.bas, kod = "canli-ucus";
    try { if (typeof GOREV_BILGI !== "undefined" && GOREV_BILGI && GOREV_BILGI.code) kod = String(GOREV_BILGI.code).replace(/[^A-Za-z0-9_-]+/g, "_"); } catch (e) {}
    return kod + "_" + t.getFullYear() + iki(t.getMonth() + 1) + iki(t.getDate()) + "_" + iki(t.getHours()) + iki(t.getMinutes()) + iki(t.getSeconds()) +
      (k.parca > 1 || k.bolundu ? "_p" + k.parca : "") + (k.tur.indexOf("mp4") >= 0 ? ".mp4" : ".webm");
  }

  var K = null;   // {W, akis, kayitci, parcalar, tur, bas, parca, bolundu, parcaBas, zaman, bitiyor}
  var btn = null;
  function indir(k, parcalar) {
    if (!parcalar.length) return;
    var W = k.W, blob = new W.Blob(parcalar, { type: k.tur.split(";")[0] || "video/webm" }), url = W.URL.createObjectURL(blob);
    var a = W.document.createElement("a");
    a.href = url; a.download = dosyaAdi(k); a.style.display = "none";
    W.document.body.appendChild(a); a.click();
    W.setTimeout(function () { try { a.remove(); W.URL.revokeObjectURL(url); } catch (e) {} }, 60000);
    bildir(T("Ekran kaydı indirildi") + ": " + a.download + " (" + (blob.size / 1048576).toFixed(1) + " MB)", "basari");
  }
  function kayitciBaslat(k) {
    var secenek = { videoBitsPerSecond: BIT_HIZI };
    if (k.tur) secenek.mimeType = k.tur;
    var r = new k.W.MediaRecorder(k.akis, secenek), parcalar = [];
    k.kayitci = r; k.parcaBas = Date.now();
    r.ondataavailable = function (ev) { if (ev.data && ev.data.size) parcalar.push(ev.data); };
    r.onstop = function () {
      var surecek = !k.bitiyor && K === k;
      if (surecek) k.bolundu = true;   // bölünen kayıtta ilk dosya da _p1 adını alır
      indir(k, parcalar);
      if (!surecek) return;
      k.parca += 1;
      try { kayitciBaslat(k); } catch (e) { bitir(); }
    };
    r.onerror = function () { bitir(); };
    r.start(1000);
  }
  function bitir() {
    var k = K;
    if (!k) return;
    K = null; k.bitiyor = true;
    if (k.zaman) clearInterval(k.zaman);
    try { if (k.kayitci && k.kayitci.state !== "inactive") k.kayitci.stop(); } catch (e) {}
    try { k.akis.getTracks().forEach(function (t) { t.stop(); }); } catch (e2) {}
    ciz();
  }
  function ciz() {
    if (!btn) return;
    var acik = !!K;
    btn.classList.toggle("kayitta", acik);
    btn.title = acik ? T("Kaydı durdur ve indir") : T("Ekranı video olarak kaydet");
    var ik = btn.querySelector("i"), sure = btn.querySelector("span");
    if (ik) ik.className = acik ? "fa-solid fa-stop" : "fa-solid fa-video";
    if (sure) {
      if (!acik) sure.textContent = "";
      else { var s = Math.floor((Date.now() - K.bas.getTime()) / 1000); sure.textContent = (s >= 3600 ? Math.floor(s / 3600) + ":" : "") + iki(Math.floor(s % 3600 / 60)) + ":" + iki(s % 60); }
    }
  }
  function baslat() {
    var W = pencere(), md = W.navigator.mediaDevices;
    if (!md || typeof md.getDisplayMedia !== "function" || typeof W.MediaRecorder !== "function") {
      bildir(T("Bu tarayıcı ekran kaydını desteklemiyor (Chrome, Edge ya da Firefox'un güncel sürümünü kullanın)."), "hata"); return;
    }
    btn.disabled = true;
    md.getDisplayMedia({ video: { frameRate: { ideal: 30, max: 30 }, displaySurface: "browser" }, audio: false,
      preferCurrentTab: true, selfBrowserSurface: "include", surfaceSwitching: "exclude" }).then(function (akis) {
      btn.disabled = false;
      var k = K = { W: W, akis: akis, kayitci: null, tur: tur(W), bas: new Date(), parca: 1, bolundu: false, parcaBas: 0, zaman: null, bitiyor: false };
      var iz = akis.getVideoTracks()[0];
      if (iz) iz.addEventListener("ended", function () { if (K === k) bitir(); });   // tarayıcının "Paylaşımı durdur" düğmesi
      try { kayitciBaslat(k); } catch (e) { K = null; akis.getTracks().forEach(function (t) { t.stop(); }); bildir(T("Ekran kaydı başlatılamadı") + ": " + (e && e.message || e), "hata"); ciz(); return; }
      k.zaman = setInterval(function () {
        if (K !== k) return;
        ciz();
        if (Date.now() - k.parcaBas >= PARCA_DK * 60000 && k.kayitci.state === "recording") { try { k.kayitci.stop(); } catch (e) {} }   // parça böl (onstop yenisini başlatır)
      }, 1000);
      bildir(T("Ekran kaydı başladı. Durdurmak için aynı düğmeye basın."), "basari");
      ciz();
    }, function (e) {
      btn.disabled = false;
      bildir(e && e.name === "NotAllowedError" ? T("Ekran kaydı izni verilmedi.") : T("Ekran kaydı başlatılamadı") + ": " + (e && e.message || e), "uyari");
    });
  }
  function kur() {
    var yan = document.getElementById("btnHaritaAyar");
    if (!yan || document.getElementById("btnEkranKayit")) return;
    btn = document.createElement("button");
    btn.id = "btnEkranKayit"; btn.type = "button";
    btn.appendChild(document.createElement("i")); btn.appendChild(document.createElement("span"));
    btn.addEventListener("click", function (ev) { ev.stopPropagation(); if (K) bitir(); else baslat(); });
    yan.parentNode.insertBefore(btn, yan.nextSibling);
    ciz();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", kur); else kur();
  window.addEventListener("pagehide", function () { if (K) bitir(); });
  window.hepgoKayit = { durum: function () { return K ? { parca: K.parca, tur: K.tur, sure: Date.now() - K.bas.getTime() } : null; }, bitir: bitir, parcaDk: function (d) { PARCA_DK = d; } };
})();
