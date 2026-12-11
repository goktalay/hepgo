// Canlı Yayın izleme sayfası (/yayin/<token>): durum 3 sn'de bir sorulur; yayın başlayınca HLS oynatıcı kendiliğinden açılır,
// bitince "yayın bekleniyor" ekranına döner. Safari / iOS yerleşik HLS'i, diğer tarayıcılar hls.js'i (MSE) kullanır.
(function () {
  'use strict';
  var token = (location.pathname.split('/')[2] || '').replace(/[^A-Za-z0-9_-]/g, '');
  var $ = function (id) { return document.getElementById(id); };
  var v = $('v'), bekle = $('bekle'), rozet = $('rozet'), izleyen = $('izleyen'), ses = $('ses'), canliya = $('canliya');
  var kaynak = '/yayin/' + token + '/hls/index.m3u8';
  var hls = null, oynuyor = false, sonIlerleme = 0, sonZaman = -1, gecersiz = 0;

  function ekran(canli, baslik, metin) {
    v.hidden = !canli; bekle.hidden = canli;
    rozet.textContent = canli ? 'CANLI' : 'YAYIN YOK';
    rozet.className = 'rozet ' + (canli ? 'canli' : 'kapali');
    if (!canli) { ses.hidden = true; canliya.hidden = true; izleyen.hidden = true; }
    if (baslik) $('b1').textContent = baslik;
    if (metin) $('b2').textContent = metin;
  }

  function durdur() {
    oynuyor = false;
    if (hls) { try { hls.destroy(); } catch (e) { /* */ } hls = null; }
    try { v.pause(); v.removeAttribute('src'); v.load(); } catch (e) { /* */ }
  }

  function baslat() {
    if (oynuyor) return;
    oynuyor = true; sonIlerleme = Date.now(); sonZaman = -1;
    var H = window.Hls;
    if (H && H.isSupported()) {
      hls = new H({ liveSyncDurationCount: 2, liveMaxLatencyDurationCount: 6, maxLiveSyncPlaybackRate: 1.5, backBufferLength: 20,
        manifestLoadingMaxRetry: 2, levelLoadingMaxRetry: 3, fragLoadingMaxRetry: 3 });
      hls.on(H.Events.ERROR, function (olay, d) {
        if (!d || !d.fatal) return;
        if (d.type === H.ErrorTypes.MEDIA_ERROR) { try { hls.recoverMediaError(); return; } catch (e) { /* */ } }
        durdur();   // ağ hatası / yayın bitti: durum sorgusu yeniden başlatır
      });
      hls.loadSource(kaynak + '?t=' + Date.now());
      hls.attachMedia(v);
    } else if (v.canPlayType('application/vnd.apple.mpegurl')) {
      v.src = kaynak + '?t=' + Date.now();
    } else {
      oynuyor = false;
      ekran(false, 'Tarayıcı desteklemiyor', 'Bu tarayıcı canlı görüntüyü oynatamıyor. Güncel Chrome, Edge, Firefox ya da Safari ile açın.');
      $('halka').className = 'halka dur';
      return;
    }
    var p = v.play();
    if (p && p.catch) p.catch(function () { /* otomatik oynatma engellendi: denetimler görünür */ });
  }

  ses.addEventListener('click', function () { v.muted = false; ses.hidden = true; v.play().catch(function () {}); });
  v.addEventListener('volumechange', function () { if (!v.muted) ses.hidden = true; });
  canliya.addEventListener('click', function () {
    try {
      if (hls && hls.liveSyncPosition) v.currentTime = hls.liveSyncPosition;
      else if (v.seekable.length) v.currentTime = Math.max(0, v.seekable.end(v.seekable.length - 1) - 2);
      v.play().catch(function () {});
    } catch (e) { /* */ }
  });

  function gecikme() {
    try {
      if (hls && hls.liveSyncPosition) return hls.liveSyncPosition - v.currentTime;
      if (v.seekable.length) return v.seekable.end(v.seekable.length - 1) - v.currentTime - 2;
    } catch (e) { /* */ }
    return 0;
  }

  function sor() {
    fetch('/api/pub/yayin/' + token, { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) {
      if (d.name) { $('ad').textContent = d.name; document.title = d.name + ' · Canlı Yayın'; }
      if (!d.ok) {
        gecersiz++;
        durdur();
        ekran(false, 'Yayın bulunamadı', 'Bu izleme linki geçersiz ya da yayın kapatılmış. Linki size gönderen kişiden güncel linki isteyin.');
        if (gecersiz > 2) $('halka').className = 'halka dur';
        return;
      }
      gecersiz = 0; $('halka').className = 'halka';
      if (d.live) {
        ekran(true);
        izleyen.hidden = false; izleyen.textContent = '👁 ' + (d.viewers || 1);
        ses.hidden = !v.muted;
        baslat();
        // takılma: 12 sn ilerlemediyse oynatıcıyı yeniden kur
        if (v.currentTime !== sonZaman) { sonZaman = v.currentTime; sonIlerleme = Date.now(); }
        else if (!v.paused && Date.now() - sonIlerleme > 12000) { durdur(); baslat(); }
        canliya.hidden = !(gecikme() > 8 || (v.paused && v.currentTime > 0));
      } else {
        durdur();
        ekran(false, 'Yayın bekleniyor', 'Yayın başladığında görüntü kendiliğinden açılır; sayfayı yenilemeniz gerekmez.');
      }
    }).catch(function () {
      rozet.textContent = 'BAĞLANTI YOK'; rozet.className = 'rozet kapali';
    });
  }

  if (!token) { ekran(false, 'Yayın bulunamadı', 'İzleme linki eksik.'); $('halka').className = 'halka dur'; return; }
  sor();
  setInterval(sor, 3000);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) sor(); });
}());
