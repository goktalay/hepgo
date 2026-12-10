// =================================================================
// HEPGO - dron kartı › LUA SCRIPT yönetimi (hepgo_script.js)
// -----------------------------------------------------------------
// GÖKTUNGU dosyaları DEĞİŞTİRİLMEZ; hepgo_kart.js'ten sonra yüklenir. Sunucu: app/drone_scripts.py + routers/field.py
//   GET    /api/field/flights/<uçuş>/scripts?sysid=&files=1   durum (+ drondaki .lua dosyaları)
//   POST   /api/field/flights/<uçuş>/scripts/enable            {enabled}
//   POST   /api/field/flights/<uçuş>/scripts/upload            {name, data_b64}  → iş; durum 1 sn'de bir sorulur
//   POST   /api/field/flights/<uçuş>/scripts/upload/resume     kesilen yüklemeyi kaldığı yerden sürdür
//   DELETE /api/field/flights/<uçuş>/scripts/upload            iptal / işi kapat
//   DELETE /api/field/flights/<uçuş>/scripts/files/<ad>
//   POST   /api/field/flights/<uçuş>/scripts/restart | reboot
// Kart başlığında "LUA" düğmesi: yeşil = scriptler açık (SCR_ENABLE ≥ 1), gri = kapalı, soluk = henüz bilinmiyor. Durum canlı
// telemetriden (DURUM[...].state.scr) gelir; panelden açıp kapatınca düğme de değişir.
// Klasik <script>; yalnız var + function kullanılır.
// =================================================================
(function () {
  "use strict";
  if (document.documentElement.dataset.hepgoIzle) return;   // dış izleme linki: salt okunur
  var SOZ = {
    "Lua scriptleri": { en: "Lua scripts" }, "Scriptler AÇIK": { en: "Scripts ON" }, "Scriptler KAPALI": { en: "Scripts OFF" },
    "Durum bilinmiyor": { en: "State unknown" }, "Aç": { en: "Enable" }, "Açık": { en: "On" }, "Kapalı": { en: "Off" }, "Kapat": { en: "Disable" }, "Yenile": { en: "Refresh" },
    "Script ekle": { en: "Add script" }, "Sil": { en: "Delete" }, "Sürdür": { en: "Resume" }, "İptal": { en: "Cancel" }, "Tamam": { en: "OK" },
    "Dronda script dosyası yok.": { en: "No script files on the drone." }, "Dosyalar okunuyor…": { en: "Reading files…" },
    "Yükleniyor": { en: "Uploading" }, "Yükleme kesildi": { en: "Upload interrupted" }, "Yüklendi": { en: "Uploaded" }, "Yükleme hatası": { en: "Upload failed" },
    "İptal edildi": { en: "Cancelled" }, "silinsin mi?": { en: "— delete?" },
    "Scriptleri yeniden başlat": { en: "Restart scripts" }, "Uçuş kontrolcüsünü yeniden başlat": { en: "Reboot flight controller" },
    "Açma / kapama uçuş kontrolcüsü yeniden başlatılınca geçerli olur.": { en: "Enabling / disabling takes effect after the flight controller reboots." },
    "Yeni yüklenen ya da silinen scriptler için scriptleri yeniden başlatın.": { en: "Restart scripts to apply uploaded or deleted files." },
    "Uçuş kontrolcüsü yeniden başlatılsın mı?": { en: "Reboot the flight controller?" },
    "Yalnız .lua dosyası yüklenebilir.": { en: "Only .lua files can be uploaded." }, "Yetkiniz yok (yalnız izleme)": { en: "No permission (view only)" },
    "Bağlantı kesildi; kaldığı yerden sürdürebilirsiniz.": { en: "Link dropped; you can resume where it stopped." },
    "Liste alınamadı": { en: "Could not read the list" }, "Yeniden dene": { en: "Retry" }, "Hata": { en: "Error" }, "Klasör": { en: "Folder" },
    "Dron ARM durumunda": { en: "Drone is armed" }
  };
  function T(s) {
    var d = "tr";
    try { d = (typeof hepgoDil === "function" ? hepgoDil() : document.documentElement.lang) || "tr"; } catch (e) {}
    d = String(d).slice(0, 2);
    return (d !== "tr" && SOZ[s] && (SOZ[s][d] || SOZ[s].en)) || s;
  }
  function ucus(g) { try { return (typeof window.hepgoUcusBul === "function") ? window.hepgoUcusBul(g) : null; } catch (e) { return null; } }
  function hedef(g) { try { return (typeof KOPRU_OF !== "undefined" && KOPRU_OF) ? KOPRU_OF[Number(g)] : null; } catch (e) { return null; } }
  function durum(g) {
    var h = hedef(g);
    try { return (h && typeof DURUM !== "undefined" && DURUM[h.bridge_id + ":" + h.sysid]) ? DURUM[h.bridge_id + ":" + h.sysid].state : null; } catch (e) { return null; }
  }
  function istek(url, secenek) {
    var s = secenek || {};
    var ayar = { method: s.method || "GET", credentials: "same-origin", headers: {} };
    if (s.body !== undefined) { ayar.headers["Content-Type"] = "application/json"; ayar.body = JSON.stringify(s.body); }
    return fetch(url, ayar).then(function (y) {
      return y.json().catch(function () { return {}; }).then(function (j) {
        if (!y.ok) { var e = new Error((j && j.detail) ? (typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail)) : ("HTTP " + y.status)); e.status = y.status; throw e; }
        return j;
      });
    });
  }
  function bildir(m, sev) { if (typeof hwToast === "function") hwToast(m, sev || "bilgi", "SCRIPT"); }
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
  function boyut(n) {
    if (n === null || n === undefined) return "";
    return n < 1024 ? n + " B" : (n / 1024).toFixed(n < 10240 ? 1 : 0) + " KB";
  }
  function yol(g) {
    var f = ucus(g), h = hedef(g);
    if (!f || !h) return null;
    return { taban: "/api/field/flights/" + f.id + "/scripts", sorgu: "?sysid=" + encodeURIComponent(h.sysid) };
  }

  // ---- kart kutusu (telemetri ızgarasında BAT / GPS gibi hücre; eskiden başlıkta "LUA" düğmesiydi) ----
  function kartDugmeleri() {
    var kartlar = document.querySelectorAll("[id^='dronKart_']");
    for (var i = 0; i < kartlar.length; i++) {
      var kart = kartlar[i], g = Number(kart.id.slice(9));
      var izgara = kart.querySelector(".dk-telemetri"), dinamik = izgara ? izgara.querySelector(".dk-tel-dinamik") : null;
      var btn = kart.querySelector(".hepgo-scr-hucre"), eski = kart.querySelector(".hepgo-scr-kart-btn");
      if (eski) eski.remove();
      if (!izgara || !dinamik || !ucus(g) || !hedef(g)) { if (btn) btn.remove(); continue; }
      if (!btn) {
        btn = el("button", "dk-tel-hucre dk-hucre-btn hepgo-hucre hepgo-scr-hucre");
        btn.type = "button";
        btn.appendChild(el("i", "fa-solid fa-file-code"));
        btn.appendChild(el("span", "dk-tel-deger"));
        btn.appendChild(el("span", "dk-tel-etiket", "LUA"));
        (function (gg, b) {
          b.addEventListener("click", function (ev) {   // ızgara sürüklenirken hücreler tıklama almaz (stil.css .surukleniyor)
            ev.stopPropagation(); ev.preventDefault();
            pencereAc(gg, { x: ev.clientX, y: ev.clientY });
          });
        })(g, btn);
        izgara.insertBefore(btn, dinamik.nextSibling);   // sıra: … GPS, LUA, MP, TİP …
      }
      var s = durum(g), scr = s ? s.scr : null;
      var acik = scr !== null && scr !== undefined && Number(scr) >= 1;
      var bilinmiyor = scr === null || scr === undefined;
      btn.classList.toggle("acik", acik);
      btn.classList.toggle("bilinmiyor", bilinmiyor);
      var deger = bilinmiyor ? "\u2014" : acik ? T("Açık") : T("Kapalı");
      if (btn.children[1].textContent !== deger) btn.children[1].textContent = deger;
      btn.title = T("Lua scriptleri") + " · " + (bilinmiyor ? T("Durum bilinmiyor") : acik ? T("Scriptler AÇIK") : T("Scriptler KAPALI"));
    }
  }

  // ---- pencere ----
  function pencereAc(g, fare) {
    var kimlik = "dkPopupScr_" + g;
    if (typeof dkPopupTekil === "function" && dkPopupTekil(kimlik)) return;
    var pop = el("div", "dk-mini-popup hepgo-scr-pop");
    pop.id = kimlik;
    var baslik = "LUA SCRIPT — D" + g;
    if (typeof dkMiniPopupBaslikKur === "function") dkMiniPopupBaslikKur(pop, baslik, "pp_dkScr_" + g, "fa-file-code");
    else pop.appendChild(el("div", "dk-mp-baslik", baslik));
    var govde = el("div", "hepgo-scr-govde");
    pop.appendChild(govde);
    var dosyaGir = el("input");
    dosyaGir.type = "file"; dosyaGir.accept = ".lua,text/plain"; dosyaGir.style.display = "none";
    pop.appendChild(dosyaGir);

    var son = null, liste = null, listeHata = null, listeleniyor = false, mesgul = false, zaman = null, hata = null, oncekiIs = null, degisti = false;

    function kapat() { if (zaman) clearInterval(zaman); pop.remove(); }
    pop.kapat = kapat;
    function y() { return yol(g); }
    function hataYaz(e) { hata = (e && e.message) || String(e); ciz(); }

    function durumAl() {
      var p = y();
      if (!document.body.contains(pop)) { if (zaman) clearInterval(zaman); return; }
      if (!p) { son = null; hata = "Uçuş bulunamadı"; ciz(); return; }
      istek(p.taban + p.sorgu).then(function (r) {
        var is = r.job ? r.job.state : null;
        son = r; if (hata && !mesgul) hata = null;
        if (oncekiIs === "YUKLENIYOR" && is === "TAMAM") { degisti = true; listeAl(); }
        oncekiIs = is;
        ciz();
      }).catch(function (e) { if (!son) hataYaz(e); });
    }
    function listeAl() {
      var p = y();
      if (!p || listeleniyor) return;
      listeleniyor = true; listeHata = null; ciz();
      istek(p.taban + p.sorgu + "&files=1").then(function (r) { son = r; liste = r.list || null; })
        .catch(function (e) { listeHata = (e && e.message) || String(e); })
        .then(function () { listeleniyor = false; ciz(); });
    }
    function islem(yontem, ek, govdeVeri, sonra) {
      var p = y();
      if (!p || mesgul) return;
      mesgul = true; hata = null; ciz();
      istek(p.taban + ek + p.sorgu, { method: yontem, body: govdeVeri }).then(function (r) {
        son = r; if (r.list) liste = r.list;
        oncekiIs = r.job ? r.job.state : null;
        if (sonra) sonra(r);
      }).catch(function (e) { hata = (e && e.message) || String(e); bildir(T("Hata") + ": " + hata, "hata"); })
        .then(function () { mesgul = false; ciz(); });
    }
    function dosyaSecildi() {
      var d = dosyaGir.files && dosyaGir.files[0];
      dosyaGir.value = "";
      if (!d) return;
      if (!/\.lua$/i.test(d.name)) { bildir(T("Yalnız .lua dosyası yüklenebilir."), "hata"); return; }
      var okur = new FileReader();
      okur.onload = function () {
        var b = new Uint8Array(okur.result), ikili = "", i;
        for (i = 0; i < b.length; i += 8192) ikili += String.fromCharCode.apply(null, b.subarray(i, i + 8192));
        islem("POST", "/upload", { name: d.name, data_b64: btoa(ikili) });
      };
      okur.onerror = function () { bildir(T("Hata") + ": " + d.name, "hata"); };
      okur.readAsArrayBuffer(d);
    }
    dosyaGir.addEventListener("change", dosyaSecildi);

    var sonImza = null;
    function ciz() {
      // yalnız görünen durum değişince yeniden çizilir (saniyelik sorgu düğmeleri koparmasın: tıklama kaçmaz)
      var imza = JSON.stringify([son, liste, listeHata, hata, mesgul, listeleniyor, degisti], function (k, v) { return (k === "age_s" || k === "idle_s") ? undefined : v; });
      if (imza === sonImza) return;
      sonImza = imza;
      while (govde.firstChild) govde.removeChild(govde.firstChild);
      if (!son) { govde.appendChild(el("div", hata ? "hepgo-scr-hata" : "hepgo-scr-not", hata || "…")); return; }
      var r = son, yetki = !!r.can_manage, is = r.job;
      var yukleniyor = !!(is && is.state === "YUKLENIYOR");
      var bilinmiyor = r.enabled === null || r.enabled === undefined, acik = !bilinmiyor && Number(r.enabled) >= 1;

      // durum + aç/kapat
      var ust = el("div", "hepgo-scr-satir");
      ust.appendChild(el("span", "hepgo-scr-rozet " + (bilinmiyor ? "bilinmiyor" : acik ? "acik" : "kapali"),
        bilinmiyor ? T("Durum bilinmiyor") : acik ? T("Scriptler AÇIK") : T("Scriptler KAPALI")));
      if (yetki && r.param) {
        if (bilinmiyor || !acik) ust.appendChild(dugme("", T("Aç"), function () { islem("POST", "/enable", { enabled: true }, function () { degisti = true; }); }));
        if (bilinmiyor || acik) ust.appendChild(dugme("tehlikeli", T("Kapat"), function () { islem("POST", "/enable", { enabled: false }, function () { degisti = true; }); }));
      }
      govde.appendChild(ust);
      if (degisti) {
        var yb = el("div", "hepgo-scr-not uyari", T("Açma / kapama uçuş kontrolcüsü yeniden başlatılınca geçerli olur.") + " " + T("Yeni yüklenen ya da silinen scriptler için scriptleri yeniden başlatın."));
        govde.appendChild(yb);
        if (yetki) {
          var ys = el("div", "hepgo-scr-satir");
          if (r.ftp) ys.appendChild(dugme("", T("Scriptleri yeniden başlat"), function () { islem("POST", "/restart", undefined, function () { bildir(T("Scriptleri yeniden başlat") + " ✓", "basari"); }); }));
          if (r.reboot) {
            var rb = dugme("tehlikeli", T("Uçuş kontrolcüsünü yeniden başlat"), function () {
              onay(T("Uçuş kontrolcüsü yeniden başlatılsın mı?"), function () { islem("POST", "/reboot", undefined, function () { degisti = false; }); });
            });
            rb.disabled = !!r.armed; if (r.armed) rb.title = T("Dron ARM durumunda");
            ys.appendChild(rb);
          }
          govde.appendChild(ys);
        }
      }

      // yükleme işi
      if (is) {
        var kutu = el("div", "hepgo-scr-is " + String(is.state).toLowerCase());
        var etiket = { YUKLENIYOR: T("Yükleniyor"), KESILDI: T("Yükleme kesildi"), TAMAM: T("Yüklendi"), HATA: T("Yükleme hatası"), IPTAL: T("İptal edildi") }[is.state] || is.state;
        var bas = el("div", "hepgo-scr-is-bas");
        bas.appendChild(el("b", null, is.name));
        bas.appendChild(el("span", null, etiket + " · %" + Math.floor(is.pct) + " · " + boyut(is.sent) + " / " + boyut(is.total)));
        kutu.appendChild(bas);
        var cubuk = el("div", "hepgo-scr-cubuk"), dolgu = el("div");
        dolgu.style.width = Math.max(0, Math.min(100, is.pct)) + "%";
        cubuk.appendChild(dolgu); kutu.appendChild(cubuk);
        if (is.state === "KESILDI") kutu.appendChild(el("div", "hepgo-scr-not uyari", T("Bağlantı kesildi; kaldığı yerden sürdürebilirsiniz.") + (is.error ? " (" + is.error + ")" : "")));
        else if (is.error) kutu.appendChild(el("div", "hepgo-scr-hata", is.error));
        if (yetki) {
          var id = el("div", "hepgo-scr-satir");
          if (is.state === "KESILDI" || is.state === "HATA") id.appendChild(dugme("", T("Sürdür"), function () { islem("POST", "/upload/resume"); }));
          id.appendChild(dugme(yukleniyor ? "tehlikeli" : "", yukleniyor ? T("İptal") : T("Tamam"), function () { islem("DELETE", "/upload"); }));
          kutu.appendChild(id);
        }
        govde.appendChild(kutu);
      }

      // dosya listesi
      var lb = el("div", "hepgo-scr-satir baslik");
      lb.appendChild(el("b", null, T("Klasör") + ": " + (r.dir || "")));
      var yen = dugme("", T("Yenile"), listeAl); yen.disabled = listeleniyor || yukleniyor || !r.ftp; lb.appendChild(yen);
      if (yetki && r.ftp) { var ek = dugme("", "+ " + T("Script ekle"), function () { dosyaGir.click(); }); ek.disabled = mesgul || yukleniyor; lb.appendChild(ek); }
      govde.appendChild(lb);
      var lk = el("div", "hepgo-scr-liste");
      if (!r.ftp) lk.appendChild(el("div", "hepgo-scr-hata", "Köprü dosya aktarımını desteklemiyor; köprüyü güncelleyin."));
      else if (listeleniyor) lk.appendChild(el("div", "hepgo-scr-not", T("Dosyalar okunuyor…")));
      else if (listeHata) {
        lk.appendChild(el("div", "hepgo-scr-hata", T("Liste alınamadı") + ": " + listeHata));
        lk.appendChild(dugme("", T("Yeniden dene"), listeAl));
      } else if (!liste || !liste.files.length) lk.appendChild(el("div", "hepgo-scr-not", liste ? T("Dronda script dosyası yok.") : "…"));
      else liste.files.forEach(function (d) {
        var st = el("div", "hepgo-scr-dosya");
        st.appendChild(el("i", "fa-solid fa-file-code"));
        var ad = el("span", "ad", d.name); ad.title = d.name; st.appendChild(ad);
        st.appendChild(el("span", "boy", boyut(d.size)));
        if (yetki) {
          var sb = dugme("tehlikeli", "", function () { onay(d.name + " " + T("silinsin mi?"), function () { islem("DELETE", "/files/" + encodeURIComponent(d.name), undefined, function () { degisti = true; }); }); });
          sb.title = T("Sil"); sb.innerHTML = "<i class='fa-solid fa-trash'></i>"; sb.disabled = mesgul || yukleniyor;
          st.appendChild(sb);
        }
        lk.appendChild(st);
      });
      govde.appendChild(lk);
      if (hata) govde.appendChild(el("div", "hepgo-scr-hata", hata));
      if (!yetki) govde.appendChild(el("div", "hepgo-scr-not", T("Yetkiniz yok (yalnız izleme)")));
    }

    pop.style.position = "fixed";
    if (typeof dkPopupOneGetirKur === "function") dkPopupOneGetirKur(pop);
    document.body.appendChild(pop);
    if (typeof dkMiniPopupKonumla === "function") dkMiniPopupKonumla(pop, fare || {});
    ciz();
    var p0 = y();
    if (p0) istek(p0.taban + p0.sorgu).then(function (r) { son = r; oncekiIs = r.job ? r.job.state : null; ciz(); if (r.ftp && !(r.job && r.job.state === "YUKLENIYOR")) listeAl(); }).catch(hataYaz);
    else hataYaz(new Error("Uçuş bulunamadı"));
    zaman = setInterval(durumAl, 1000);
  }
  window.hepgoScriptPencereAc = pencereAc;

  setInterval(kartDugmeleri, 1000);
  document.addEventListener("click", function () { setTimeout(kartDugmeleri, 0); }, true);
})();
