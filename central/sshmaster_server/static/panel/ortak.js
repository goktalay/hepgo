/* Skyrex Hesap panelleri — ortak yardımcılar (Hesabım + Yönetim).
   Düz betik; genel ad alanı: window.SK. Sunucudan gelen her metin textContent ile yazılır;
   innerHTML yalnız bu dosyadaki sabit simge şablonları için kullanılır. */
'use strict';
(function () {
  const SK = {};
  window.SK = SK;

  /* ---------- tema (sitenin diğer sayfalarıyla aynı anahtar: mt-theme) ---------- */
  const depo = {
    al(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    yaz(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* gizli sekme */ } },
  };
  const acikMi = () => window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches;
  SK.tema = {
    tercih() { const t = depo.al('mt-theme'); return t === 'light' || t === 'dark' ? t : 'auto'; },
    gecerli() { const t = SK.tema.tercih(); return t === 'auto' ? (acikMi() ? 'light' : 'dark') : t; },
    uygula() {
      const t = SK.tema.gecerli();
      document.documentElement.dataset.theme = t;
      document.documentElement.style.colorScheme = t;
      document.querySelectorAll('[data-tema-dugme]').forEach(b => {
        b.setAttribute('aria-label', t === 'dark' ? 'Açık temaya geç' : 'Koyu temaya geç');
        b.setAttribute('aria-pressed', String(t === 'light'));
      });
      try { dispatchEvent(new Event('mt-theme')); } catch (e) { /* yok say */ }
    },
    sec(t) { depo.yaz('mt-theme', t); SK.tema.uygula(); },
    cevir() { SK.tema.sec(SK.tema.gecerli() === 'dark' ? 'light' : 'dark'); },
  };
  SK.tema.uygula();
  if (window.matchMedia) {
    const mq = matchMedia('(prefers-color-scheme: light)');
    const dinle = () => { if (SK.tema.tercih() === 'auto') SK.tema.uygula(); };
    if (mq.addEventListener) mq.addEventListener('change', dinle); else if (mq.addListener) mq.addListener(dinle);
  }

  /* ---------- DOM ---------- */
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  SK.$ = $; SK.$$ = $$;

  function ekle(e, cocuklar) {
    for (const c of cocuklar.flat(Infinity)) {
      if (c == null || c === false || c === '') continue;
      e.append(c.nodeType ? c : document.createTextNode(String(c)));
    }
    return e;
  }
  /** h('div', {class:'x', onclick:fn, data:{a:1}}, ...çocuklar). Metinler her zaman metin düğümü olur. */
  function h(etiket, oz, ...cocuklar) {
    const e = document.createElement(etiket);
    if (oz) for (const [n, v] of Object.entries(oz)) {
      if (v == null || v === false) continue;
      if (n === 'class') e.className = v;
      else if (n === 'text') e.textContent = v;
      else if (n === 'data') for (const [dk, dv] of Object.entries(v)) { if (dv != null) e.dataset[dk] = dv; }
      else if (n.startsWith('on') && typeof v === 'function') e.addEventListener(n.slice(2), v);
      else if (n === 'value') e.value = v;
      else if (v === true) e.setAttribute(n, '');
      else e.setAttribute(n, v);
    }
    return ekle(e, cocuklar);
  }
  SK.h = h; SK.ekle = ekle;

  /** Sunucudan gelen adresler: yalnız site içi yol ya da http(s). */
  SK.guvenliUrl = function (u) {
    u = String(u == null ? '' : u).trim();
    if (/^\/(?!\/)/.test(u)) return u;
    if (/^https?:\/\//i.test(u)) return u;
    return '#';
  };
  const disMi = u => /^https?:\/\//i.test(u);
  SK.bag = function (url, metin, oz) {
    const u = SK.guvenliUrl(url);
    const a = h('a', Object.assign({ href: u }, oz || {}), metin);
    if (disMi(u)) { a.target = '_blank'; a.rel = 'noopener'; }
    return a;
  };

  /* ---------- simgeler (sabit şablonlar) ---------- */
  const YOL = {
    genel: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    kullanim: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    guvenlik: '<path d="M12 3l8 3v6c0 4.5-3.2 7.9-8 9-4.8-1.1-8-4.5-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    indir: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    uyelik: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3 10h18M7 15h4"/>',
    destek: '<path d="M4 5h16v11H9l-5 4z"/>',
    ayar: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    cikis: '<path d="M10 4H5v16h5M15 8l4 4-4 4M19 12H9"/>',
    gunes: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/>',
    ay: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
    kapat: '<path d="M6 6l12 12M18 6L6 18"/>',
    dis: '<path d="M14 5h5v5M19 5l-8 8M11 7H6v11h11v-5"/>',
    yenile: '<path d="M20 11a8 8 0 1 0-2.3 6M20 5v6h-6"/>',
    hesaplar: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.600-3.5 3.2-5.5 6.5-5.5s5.9 2 6.5 5.5M16 5.2a3.5 3.5 0 0 1 0 6.6M18.5 14.8c1.7.800 2.7 2.5 3 5.2"/>',
    firma: '<path d="M4 21V5l8-2v18M12 9l8 2v10M2 21h20M7.5 8.5v0M7.5 12.5v0M7.5 16.5v0M16 14.5v0M16 17.5v0"/>',
    onay: '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.7 2.7L16 9.8"/>',
    kayit: '<path d="M5 4h14v16H5zM9 9h6M9 13h6M9 17h3"/>',
    paket: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9"/>',
    odeme: '<path d="M12 3v18M16.5 7.5c-.800-1.3-2.4-2-4.5-2-2.6 0-4.2 1.2-4.2 3 0 4.4 9.2 1.8 9.2 6.5 0 1.9-1.8 3.2-4.8 3.2-2.3 0-4.1-.800-5-2.3"/>',
    uyari: '<path d="M12 4l9 16H3zM12 10v4.5M12 17.5v0"/>',
    bos: '<path d="M4 7l2.5-3h11L20 7v12H4zM4 7h5l1 2.5h4L15 7h5"/>',
    ok: '<path d="M9 6l6 6-6 6"/>',
    geri: '<path d="M15 6l-6 6 6 6"/>',
    ara: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    cihaz: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M12 17v4"/>',
    saat: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    kalkan: '<path d="M12 3l8 3v6c0 4.5-3.2 7.9-8 9-4.8-1.1-8-4.5-8-9V6z"/>',
  };
  SK.ikon = function (ad, sinif) {
    const s = h('span', { class: 'ikon' + (sinif ? ' ' + sinif : ''), 'aria-hidden': 'true' });
    s.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' + (YOL[ad] || '') + '</svg>';
    return s;
  };

  /* ---------- biçimler (tr-TR) ---------- */
  const nf = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 });
  const nf1 = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 1 });
  SK.sayi = v => (v == null || isNaN(v) ? '–' : nf.format(Number(v)));
  /** 1.234 · 12,3 B · 1,2 Mn · 3,4 Mr */
  SK.kisa = function (v) {
    if (v == null || isNaN(v)) return '–';
    const n = Number(v), a = Math.abs(n);
    if (a >= 1e9) return nf1.format(n / 1e9) + ' Mr';
    if (a >= 1e6) return nf1.format(n / 1e6) + ' Mn';
    if (a >= 1e4) return nf1.format(n / 1e3) + ' B';
    return nf.format(n);
  };
  SK.para = v => (v == null || isNaN(v) ? '–' : nf.format(Number(v)) + ' ₺');
  const tarihNesne = function (ts) {
    if (ts == null || ts === '') return null;
    const d = typeof ts === 'number' ? new Date(ts * 1000) : new Date(/^\d+(\.\d+)?$/.test(ts) ? Number(ts) * 1000 : ts);
    return isNaN(d) ? null : d;
  };
  SK.tarih = function (ts) { const d = tarihNesne(ts); return d ? d.toLocaleDateString('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' }) : '–'; };
  SK.tarihKisa = function (ts) { const d = tarihNesne(ts); return d ? d.toLocaleDateString('tr-TR', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '–'; };
  SK.tarihSaat = function (ts) {
    const d = tarihNesne(ts);
    return d ? d.toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', year: 'numeric' }) + ' ' + d.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' }) : '–';
  };
  SK.goreli = function (ts) {
    const d = tarihNesne(ts);
    if (!d) return '–';
    const s = (Date.now() - d.getTime()) / 1000;
    if (s < 0) { const g = Math.ceil(-s / 86400); return g <= 1 ? 'yarın' : g + ' gün sonra'; }
    if (s < 60) return 'az önce';
    if (s < 3600) return Math.floor(s / 60) + ' dk önce';
    if (s < 86400) return Math.floor(s / 3600) + ' sa önce';
    if (s < 86400 * 2) return 'dün';
    if (s < 86400 * 30) return Math.floor(s / 86400) + ' gün önce';
    return SK.tarihKisa(d.getTime() / 1000);
  };
  /** <time> öğesi: görünen metin göreli, başlıkta tam tarih. */
  SK.zaman = function (ts, tam) {
    const d = tarihNesne(ts);
    if (!d) return h('span', { class: 'soluk' }, '–');
    return h('time', { datetime: d.toISOString(), title: SK.tarihSaat(d.getTime() / 1000) }, tam ? SK.tarihSaat(d.getTime() / 1000) : SK.goreli(d.getTime() / 1000));
  };
  SK.gunEtiket = function (g) {   // 'YYYY-MM-DD' → '21 Kas'
    const p = String(g).split('-');
    if (p.length !== 3) return String(g);
    return new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2])).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short' });
  };

  /* ---------- sözlükler ---------- */
  SK.URUN = { hz: 'Hürzeka', hp: 'Hepgo', gt: 'Göktungu', mt: 'Mastertool', skyrex: 'Skyrex Hesap', hs: 'Skyrex Hesap', sm: 'SSH Master', fm: 'FTP Masters', sq: 'SQL Master', np: 'Notepad Master', cv: 'Convert Master' };
  SK.URUN_TANIM = {
    hz: 'Yapay zekâ sohbeti',
    hp: 'Ön muhasebe ve ERP',
    gt: 'İHA komuta kontrol',
    mt: 'Windows araçları',
  };
  SK.OLAY = {
    kayit: ['Hesap oluşturuldu', 'iyi'], dogrulama: ['E-posta doğrulandı', 'iyi'], giris: ['Giriş', 'iyi'],
    giris_hatali: ['Başarısız giriş', 'kotu'], cikis: ['Çıkış', ''], sifre: ['Şifre değişti', 'uyari'],
    sifre_sifirlama: ['Şifre sıfırlama', 'uyari'], oturum_kapat: ['Oturum kapatıldı', 'uyari'],
    urun_giris: ['Ürüne giriş', 'bilgi'], indirme: ['İndirme', 'bilgi'], paket: ['Paket değişikliği', 'bilgi'],
    odeme: ['Ödeme', 'iyi'], yonetim: ['Yönetici işlemi', 'uyari'], hesap: ['Hesap durumu', 'uyari'],
  };
  /* Ürünlerin kendi olay türleri (bağlayıcıdan ham gelir); süzgeç listesine girmez, yalnız etiketlenir. */
  SK.OLAY_URUN = {
    login: ['Giriş', 'iyi'], login_failed: ['Başarısız giriş', 'kotu'], logout: ['Çıkış', ''], register: ['Hesap oluşturuldu', 'iyi'], verified: ['E-posta doğrulandı', 'iyi'],
    password: ['Şifre değişti', 'uyari'], reset_request: ['Şifre sıfırlama isteği', 'uyari'], reset: ['Şifre sıfırlandı', 'uyari'], sessions_closed: ['Oturumlar kapatıldı', 'uyari'],
    name: ['Ad değişti', ''], kvkk_consent: ['KVKK onayı', 'bilgi'], consent: ['Açık rıza', 'bilgi'], approved: ['Üyelik onaylandı', 'iyi'], blocked: ['Hesap engellendi', 'kotu'], unblocked: ['Engel kaldırıldı', 'iyi'],
    plan: ['Paket değişikliği', 'bilgi'], skyrex_plan: ['Skyrex paketi uygulandı', 'bilgi'], tokens: ['Token tanımlandı', 'bilgi'], features: ['Özellikler değişti', 'bilgi'],
    code_device: ['Cihaz bağlandı', 'bilgi'], code_remote: ['Uzak oturum', 'bilgi'], mcp_install: ['Bağlayıcı kuruldu', 'bilgi'], app_install: ['Uygulama kuruldu', 'bilgi'], apps_saved: ['Uygulamalar kaydedildi', ''],
    esitleme: ['Eşitleme', 'bilgi'], sohbet: ['Sohbet', ''], ucus: ['Uçuş', 'bilgi'], fatura: ['Fatura', 'bilgi'],
  };
  const olayT = k => SK.OLAY[k] || SK.OLAY_URUN[k];
  SK.olayAd = k => (olayT(k) ? olayT(k)[0] : (k ? String(k).replace(/_/g, ' ') : 'Olay'));
  SK.olayRozet = k => SK.rozet(SK.olayAd(k), olayT(k) ? olayT(k)[1] : '');
  SK.boyut = n => { n = Number(n) || 0; const f = (x, b) => x.toLocaleString('tr-TR', { maximumFractionDigits: 1 }) + ' ' + b; return n >= 1073741824 ? f(n / 1073741824, 'GB') : n >= 1048576 ? f(n / 1048576, 'MB') : n >= 1024 ? Math.round(n / 1024) + ' KB' : n + ' B'; };
  SK.sure = n => { n = Number(n) || 0; const f = (x, b) => x.toLocaleString('tr-TR', { maximumFractionDigits: 1 }) + ' ' + b; return n >= 5400 ? f(n / 3600, 'sa') : n >= 90 ? f(n / 60, 'dk') : f(n, 'sn'); };
  /** Bağlayıcı sayacı {ad, deger, birim} → [gösterilecek değer, birim]: bayt ve saniye okunur biçime, ada zaten yazılmış birim tekrar edilmez. */
  SK.sayacBicim = function (c) {
    if (typeof c.deger !== 'number') return [c.deger == null ? null : String(c.deger), ''];
    if (c.birim === 'bayt') return [SK.boyut(c.deger), ''];
    if (c.birim === 'sn') return [SK.sure(c.deger), ''];
    const b = c.birim && c.birim !== 'adet' && !String(c.ad || '').toLocaleLowerCase('tr-TR').includes(String(c.birim).toLocaleLowerCase('tr-TR')) ? c.birim : '';
    return [c.deger, b];
  };
  SK.urunAd = k => SK.URUN[k] || k || '';
  const AYR_AD = { neden: 'neden', tur: 'tür', surum: 'sürüm', islem: 'işlem', yol: 'yol', plan: 'paket', period: 'dönem', days: 'gün', gun: 'gün', hedef: 'hedef', adim: 'adım', oturum: 'oturum', cihaz: 'cihaz', kaynak: 'kaynak', adet: 'adet', alanlar: 'alanlar', paket: 'paket', hediye: 'hediye no', reason: 'neden', iyziEventType: 'bildirim', degisen: 'değişen', note: 'not', kind: 'tür', role: 'rol', name: 'ad', urun: 'ürün', marka: 'marka', status: 'durum', tutar: 'tutar' };
  const AYR_DEGER = { hatali: 'şifre yanlış', bilinmeyen: 'hesap yok', dogrulanmamis: 'e-posta doğrulanmamış', askida: 'hesap askıda', aylik: 'aylık', yillik: 'yıllık', abonelik_etkin: 'abonelik başladı', abonelik_iptal: 'abonelik iptal edildi',
    paket_yukseltildi: 'paket yükseltildi', paket_dusurme_planlandi: 'dönem sonunda alt pakete geçiş', paket_verildi: 'hediye paket verildi', paket_geri_alindi: 'hediye paket geri alındı', odeme_basarisiz: 'ödeme alınamadı',
    aski: 'askıya alındı', aktif: 'etkinleştirildi', silme: 'silindi', istek: 'istek', uygulandi: 'uygulandı', hepsi: 'tümü', yonetim: 'yönetim', hesap_guncelle: 'hesap güncellendi', onay: 'onaylandı', onay_ret: 'başvuru reddedildi', ret: 'ret', oturum_kapat: 'oturumlar kapatıldı', dogrulama_postasi: 'doğrulama postası gönderildi', sifirlama_postasi: 'sıfırlama postası gönderildi', hediye_ver: 'hediye paket verildi', hediye_sil: 'hediye paket kaldırıldı', paket_guncelle: 'paket güncellendi', odeme_baslatildi: 'ödeme başlatıldı', monthly: 'aylık fiyat', yearly: 'yıllık fiyat', rights: 'haklar', active: 'satış durumu', ad: 'ad değişti', uye: 'üye', yonetici: 'yönetici', silver: 'Silver', gold: 'Gold', ucretsiz: 'Ücretsiz', skyrex: 'Skyrex Hesap', hz: 'Hürzeka', hp: 'Hepgo', gt: 'Göktungu', mt: 'Mastertool', hs: 'Skyrex Hesap', SUCCESS: 'başarılı', FAILURE: 'başarısız', 'subscription.order.success': 'abonelik ödemesi alındı', 'subscription.order.failure': 'abonelik ödemesi alınamadı', kurumsal: 'kurumsal', bireysel: 'bireysel', AKTIF: 'aktif', ASKIDA: 'askıda', BEKLIYOR: 'onay bekliyor', uygulama: 'uygulama', portable: 'taşınabilir', setup: 'kurulum' };
  /** events.detail: JSON metni ya da nesne olabilir → kısa okunur metin. */
  SK.ayrinti = function (d) {
    if (d == null || d === '') return '';
    if (typeof d === 'string') { try { d = JSON.parse(d); } catch (e) { return d; } }
    if (typeof d !== 'object') return String(d);
    return Object.entries(d).filter(([, v]) => v != null && v !== '').map(([k, v]) => (k === 'ayrinti' ? '' : (AYR_AD[k] || k) + ': ') + (v && typeof v === 'object' ? (Array.isArray(v) ? v.map(x => AYR_DEGER[x] || x).join(' / ') : Object.entries(v).map(([a, b]) => (AYR_AD[a] || a) + (b === true ? '' : ' → ' + (AYR_DEGER[b] || b))).join(' / ')) : (AYR_DEGER[v] || v))).join(', ');
  };
  SK.degerAd = v => AYR_DEGER[v] || v;
  SK.ABONE = { ACTIVE: ['Etkin', 'iyi'], UNPAID: ['Ödeme alınamadı', 'kotu'], CANCELED: ['İptal edildi', 'uyari'], EXPIRED: ['Sona erdi', ''], PENDING: ['Bekliyor', 'uyari'] };
  SK.HESAP_DURUM = { AKTIF: ['Aktif', 'iyi'], BEKLIYOR: ['Onay bekliyor', 'uyari'], ASKIDA: ['Askıda', 'kotu'] };

  /* ---------- API ---------- */
  SK.girisGit = function () { location.href = '/giris?next=' + encodeURIComponent(location.pathname + location.search); };
  SK.api = async function (yol, sec) {
    sec = sec || {};
    const yontem = (sec.method || 'GET').toUpperCase();
    const basliklar = {};
    if (yontem !== 'GET') basliklar['X-SSHM'] = '1';
    if (sec.body !== undefined) basliklar['Content-Type'] = 'application/json';
    let r;
    try {
      r = await fetch(yol, { method: yontem, credentials: 'same-origin', headers: basliklar, body: sec.body !== undefined ? JSON.stringify(sec.body) : undefined });
    } catch (e) {
      const ag = new Error('Sunucuya ulaşılamadı. Bağlantınızı denetleyip yeniden deneyin.'); ag.status = 0; throw ag;
    }
    let j = null;
    try { j = await r.json(); } catch (e) { /* gövde yok */ }
    if (r.status === 401 && !sec.sessiz401) { SK.girisGit(); const o = new Error('Oturum süresi doldu, giriş sayfasına yönlendiriliyorsunuz.'); o.status = 401; throw o; }
    if (!r.ok) {
      const hata = new Error((j && (j.message || j.detail)) || ('İşlem tamamlanamadı (' + r.status + ')'));
      hata.status = r.status; hata.code = j && j.code; throw hata;
    }
    return j == null ? {} : j;
  };
  SK.sorgu = function (o) {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(o)) if (v != null && v !== '') p.set(k, v);
    const s = p.toString();
    return s ? '?' + s : '';
  };

  /* ---------- şifre türetme: hesap.js ile birebir aynı adımlar ----------
     master = PBKDF2-SHA256(şifre, tuz, iter, 32B); auth_hash = b64(PBKDF2-SHA256(master, şifre, 1, 32B)) */
  const enc = new TextEncoder();
  const b64 = buf => btoa(String.fromCharCode(...new Uint8Array(buf)));
  const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  SK.authHash = async function (password, kdf) {
    const pw = enc.encode(password);
    const base = await crypto.subtle.importKey('raw', pw, 'PBKDF2', false, ['deriveBits']);
    const master = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: unb64(kdf.salt), iterations: kdf.iter }, base, 256);
    const mk = await crypto.subtle.importKey('raw', master, 'PBKDF2', false, ['deriveBits']);
    return b64(await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: pw, iterations: 1 }, mk, 256));
  };

  /* ---------- küçük parçalar ---------- */
  SK.rozet = (metin, tur) => h('span', { class: 'rozet' + (tur ? ' ' + tur : '') }, metin);
  SK.dugme = function (metin, oz, simge) {
    const b = h('button', Object.assign({ type: 'button', class: 'dugme' }, oz || {}));
    if (simge) b.append(SK.ikon(simge));
    b.append(h('span', null, metin));
    return b;
  };
  /** Düğmeyi işlem süresince kilitler; hata bildirimi gösterir. */
  SK.mesgul = async function (dugme, is) {
    if (dugme.disabled) return undefined;
    dugme.disabled = true; dugme.classList.add('mesgul');
    try { return await is(); }
    catch (e) { if (e.status !== 401) SK.bildir(e.message, 'kotu'); return undefined; }
    finally { dugme.disabled = false; dugme.classList.remove('mesgul'); }
  };
  SK.iskelet = function (tur) {
    const k = h('div', { class: 'iskelet-kap', 'aria-busy': 'true', 'aria-label': 'Yükleniyor' });
    const blok = (c) => h('div', { class: 'iskelet ' + c });
    if (tur === 'tablo') { for (let i = 0; i < 6; i++) k.append(blok('satir')); }
    else if (tur === 'grafik') k.append(blok('grafik'));
    else if (tur === 'kartlar') { const g = h('div', { class: 'izgara dort' }); for (let i = 0; i < 4; i++) g.append(blok('kart')); k.append(g); }
    else { const g = h('div', { class: 'izgara dort' }); for (let i = 0; i < 4; i++) g.append(blok('kart')); k.append(blok('baslik'), g, blok('grafik'), blok('satir'), blok('satir')); }
    return k;
  };
  SK.hataKutu = function (hata, yeniden) {
    return h('div', { class: 'durum hata', role: 'alert' }, SK.ikon('uyari'),
      h('div', null, h('p', { class: 'durum-b' }, 'Veri yüklenemedi'), h('p', { class: 'durum-m' }, (hata && hata.message) || 'Bilinmeyen hata')),
      yeniden ? SK.dugme('Yeniden dene', { class: 'dugme kucuk', onclick: yeniden }, 'yenile') : null);
  };
  SK.bos = function (baslik, metin, eylem) {
    return h('div', { class: 'durum bos' }, SK.ikon('bos'),
      h('div', null, h('p', { class: 'durum-b' }, baslik), metin ? h('p', { class: 'durum-m' }, metin) : null), eylem || null);
  };
  /** Kapsayıcıya iskelet koyar, veriyi getirir, çizer; hata olursa "yeniden dene" kutusu. Eski istek yanıtı yok sayılır. */
  SK.yukle = async function (kap, getir, ciz, iskeletTur) {
    const j = (kap._j = (kap._j || 0) + 1);
    kap.replaceChildren(SK.iskelet(iskeletTur));
    try {
      const d = await getir();
      if (kap._j !== j) return;
      kap.replaceChildren();
      await ciz(d, kap);
    } catch (e) {
      if (kap._j !== j || e.status === 401) return;
      if (window.console) console.warn('[panel]', e.message);
      kap.replaceChildren(SK.hataKutu(e, () => SK.yukle(kap, getir, ciz, iskeletTur)));
    }
  };
  /** Bölüm kutusu: başlık + isteğe bağlı sağ araçlar + gövde. */
  SK.kutu = function (baslik, sec) {
    sec = sec || {};
    const govde = h('div', { class: 'kutu-g' + (sec.dolgusuz ? ' dolgusuz' : '') });
    const bas = baslik ? h('header', { class: 'kutu-b' }, h('div', null, h(sec.seviye || 'h2', null, baslik), sec.alt ? h('p', { class: 'alt' }, sec.alt) : null), sec.arac ? h('div', { class: 'kutu-arac' }, sec.arac) : null) : null;
    const k = h('section', { class: 'kutu' + (sec.sinif ? ' ' + sec.sinif : '') }, bas, govde);
    k.govde = govde;
    return k;
  };
  /** Seçmeli düğme grubu (aralık, dizi seçimi). */
  SK.secici = function (secenekler, secili, degisti, etiket) {
    const g = h('div', { class: 'secici', role: 'group', 'aria-label': etiket || 'Seçim' });
    secenekler.forEach(([deger, ad]) => {
      g.append(h('button', { type: 'button', 'aria-pressed': String(String(deger) === String(secili)), onclick: (e) => {
        $$('button', g).forEach(b => b.setAttribute('aria-pressed', 'false'));
        e.currentTarget.setAttribute('aria-pressed', 'true'); degisti(deger);
      } }, ad));
    });
    return g;
  };
  /** sutunlar: [{b:'Başlık', d: satır => düğüm|metin, sinif:'sag|dar-gizle|sayi'}] */
  SK.tablo = function (sec) {
    if (!sec.satirlar || !sec.satirlar.length) return SK.bos(sec.bosBaslik || 'Kayıt yok', sec.bos || '');
    const t = h('table', { class: 'tablo' });
    if (sec.baslik) t.append(h('caption', { class: 'gizli' }, sec.baslik));
    t.append(h('thead', null, h('tr', null, sec.sutunlar.map(s => h('th', { scope: 'col', class: s.sinif || null }, s.b)))));
    const tb = h('tbody');
    sec.satirlar.forEach(r => {
      const tr = h('tr', null, sec.sutunlar.map(s => { const v = s.d(r); return h('td', { class: s.sinif || null, 'data-b': s.b }, v == null || v === '' ? h('span', { class: 'soluk' }, '–') : v); }));
      if (sec.tikla) {
        tr.classList.add('tikla'); tr.tabIndex = 0; tr.setAttribute('role', 'link');
        tr.addEventListener('click', e => { if (!e.target.closest('a,button,input,select')) sec.tikla(r); });
        tr.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target === tr) sec.tikla(r); });
      }
      tb.append(tr);
    });
    t.append(tb);
    return h('div', { class: 'tablo-kap', tabindex: '0', role: 'region', 'aria-label': sec.baslik || 'Tablo' }, t);
  };
  SK.sayfalama = function (sayfa, adet, toplam, git) {
    const son = Math.max(1, Math.ceil((toplam || 0) / (adet || 50)));
    sayfa = Math.min(Math.max(1, sayfa || 1), son);
    const ilk = toplam ? (sayfa - 1) * adet + 1 : 0, bit = Math.min(toplam || 0, sayfa * adet);
    return h('nav', { class: 'sayfalama', 'aria-label': 'Sayfalar' },
      h('span', { class: 'soluk' }, toplam ? SK.sayi(ilk) + '–' + SK.sayi(bit) + ' / ' + SK.sayi(toplam) : 'Kayıt yok'),
      h('div', null,
        SK.dugme('Önceki', { class: 'dugme kucuk', disabled: sayfa <= 1, onclick: () => git(sayfa - 1) }, 'geri'),
        h('span', { class: 'sayfa-no' }, sayfa + ' / ' + son),
        (function () { const b = SK.dugme('Sonraki', { class: 'dugme kucuk ters', disabled: sayfa >= son, onclick: () => git(sayfa + 1) }, 'ok'); return b; })()));
  };
  SK.csv = function (dosya, basliklar, satirlar) {
    const hucre = v => {
      let s = v == null ? '' : String(v);
      if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;   // hesap tablosunda formül olarak çalışmasın
      return /[";\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    const metin = '\ufeff' + [basliklar].concat(satirlar).map(r => r.map(hucre).join(';')).join('\r\n');
    const url = URL.createObjectURL(new Blob([metin], { type: 'text/csv;charset=utf-8' }));
    const a = h('a', { href: url, download: dosya });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    SK.bildir(dosya + ' indirildi');
  };
  SK.csvZaman = ts => { const d = tarihNesne(ts); if (!d) return ''; const p = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds()); };
  SK.bugunAd = () => { const d = new Date(), p = n => String(n).padStart(2, '0'); return d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()); };

  /* ---------- bildirim ---------- */
  SK.bildir = function (metin, tur) {
    let kap = $('#bildirimler');
    if (!kap) { kap = h('div', { id: 'bildirimler', 'aria-live': 'polite' }); document.body.append(kap); }
    const b = h('div', { class: 'bildirim ' + (tur || 'iyi'), role: tur === 'kotu' ? 'alert' : 'status' }, SK.ikon(tur === 'kotu' ? 'uyari' : 'onay'), h('span', null, metin),
      h('button', { type: 'button', class: 'simge-dugme', 'aria-label': 'Bildirimi kapat', onclick: () => b.remove() }, SK.ikon('kapat')));
    kap.append(b);
    setTimeout(() => { b.classList.add('gidiyor'); setTimeout(() => b.remove(), 250); }, tur === 'kotu' ? 7000 : 4200);
  };

  /* ---------- onay / form penceresi (<dialog>) ----------
     sec: {baslik, metin, onay:'Düğme', tehlike:bool, yaz:'yazılması gereken metin', alanlar:[{k, etiket, tur:'text|number|select|textarea|checkbox', secenekler:[[deger,ad]], deger, ipucu, gerekli}]}
     Sonuç: vazgeçilirse null; onaylanırsa alan değerleri nesnesi. */
  SK.pencere = function (sec) {
    return new Promise(coz => {
      const girdiler = {};
      const govde = h('div', { class: 'pencere-g' });
      if (sec.metin) govde.append(h('p', null, sec.metin));
      (sec.alanlar || []).forEach((a, i) => {
        const id = 'pa' + i;
        let g;
        if (a.tur === 'select') { g = h('select', { id }, a.secenekler.map(([v, ad]) => h('option', { value: v }, ad))); g.value = a.deger == null ? a.secenekler[0][0] : a.deger; }
        else if (a.tur === 'textarea') { g = h('textarea', { id, rows: '4', maxlength: a.en || '2000' }); g.value = a.deger || ''; }
        else if (a.tur === 'checkbox') { g = h('input', { id, type: 'checkbox' }); g.checked = !!a.deger; }
        else { g = h('input', { id, type: a.tur || 'text', maxlength: a.en || null, min: a.min, max: a.max, step: a.adim, inputmode: a.tur === 'number' ? 'decimal' : null, autocomplete: 'off' }); g.value = a.deger == null ? '' : a.deger; }
        if (a.gerekli) g.required = true;
        girdiler[a.k] = g;
        govde.append(a.tur === 'checkbox' ? h('label', { class: 'onay-kutu', for: id }, g, h('span', null, a.etiket)) : h('div', { class: 'alan' }, h('label', { for: id }, a.etiket), g, a.ipucu ? h('p', { class: 'ipucu' }, a.ipucu) : null));
      });
      let yaz = null;
      if (sec.yaz) {
        yaz = h('input', { id: 'pyaz', type: 'text', autocomplete: 'off', spellcheck: 'false' });
        govde.append(h('div', { class: 'alan' }, h('label', { for: 'pyaz' }, 'Onaylamak için ', h('b', null, sec.yaz), ' yazın'), yaz));
      }
      const tamam = h('button', { type: 'submit', class: 'dugme ' + (sec.tehlike ? 'tehlike' : 'ana') }, sec.onay || 'Onayla');
      const vazgec = h('button', { type: 'button', class: 'dugme' }, 'Vazgeç');
      const form = h('form', { method: 'dialog', novalidate: null }, h('h2', { id: 'pb' }, sec.baslik), govde, h('div', { class: 'pencere-d' }, vazgec, tamam));
      const d = h('dialog', { class: 'pencere', 'aria-labelledby': 'pb' }, form);
      let sonuc = null;
      const denetle = () => { if (yaz) tamam.disabled = yaz.value.trim().toLowerCase() !== String(sec.yaz).trim().toLowerCase(); };
      if (yaz) { yaz.addEventListener('input', denetle); denetle(); }
      vazgec.addEventListener('click', () => d.close());
      form.addEventListener('submit', e => {
        e.preventDefault();
        if (!form.checkValidity()) { form.reportValidity(); return; }
        sonuc = {};
        for (const [k, g] of Object.entries(girdiler)) sonuc[k] = g.type === 'checkbox' ? g.checked : g.value.trim();
        d.close();
      });
      d.addEventListener('click', e => { if (e.target === d) d.close(); });
      d.addEventListener('close', () => { d.remove(); coz(sonuc); });
      document.body.append(d);
      d.showModal();
      const ilk = yaz || Object.values(girdiler)[0] || (sec.tehlike ? vazgec : tamam);
      ilk.focus();
    });
  };
  SK.onayla = sec => SK.pencere(sec).then(r => r !== null);

  /* ---------- kabuk: çekmece, tema düğmesi, çıkış, etkin bağlantı ---------- */
  SK.kabuk = function () {
    const yan = $('#yan'), ac = $('#cekmece-ac'), perde = $('#perde');
    const kapat = () => { document.body.classList.remove('cekmece'); if (ac) ac.setAttribute('aria-expanded', 'false'); };
    if (ac) ac.addEventListener('click', () => {
      const acik = document.body.classList.toggle('cekmece');
      ac.setAttribute('aria-expanded', String(acik));
      if (acik && yan) { const a = $('a[aria-current], a', yan); if (a) a.focus(); }
    });
    if (perde) perde.addEventListener('click', kapat);
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && document.body.classList.contains('cekmece')) { kapat(); if (ac) ac.focus(); } });
    $$('[data-tema-dugme]').forEach(b => { b.replaceChildren(SK.ikon('gunes', 'acikta'), SK.ikon('ay', 'koyuda')); b.addEventListener('click', SK.tema.cevir); });
    $$('[data-cikis]').forEach(b => b.addEventListener('click', SK.cikis));
    $$('[data-ikon]').forEach(e => e.prepend(SK.ikon(e.dataset.ikon)));
    SK.tema.uygula();
    SK.cekmeceKapat = kapat;
  };
  SK.cikis = async function () {
    try { await SK.api('/api/mt/auth/logout', { method: 'POST', sessiz401: true }); } catch (e) { /* oturum zaten kapalı olabilir */ }
    location.href = '/giris?durum=cikis';
  };
  SK.kimlik = function (ad, eposta) {
    $$('[data-ad]').forEach(e => { e.textContent = ad || ''; });
    $$('[data-eposta]').forEach(e => { e.textContent = eposta || ''; });
    $$('[data-bas-harf]').forEach(e => { e.textContent = SK.basHarf(ad || eposta); });
  };
  SK.basHarf = function (ad) {
    const p = String(ad || '?').trim().split(/[\s@.]+/).filter(Boolean);
    return ((p[0] || '?')[0] + (p.length > 1 ? p[1][0] : '')).toLocaleUpperCase('tr-TR');
  };

  /* ---------- istemci tarafı yönlendirme (history API) ---------- */
  SK.yonlendirici = function (kok, ciz) {
    const parcalar = () => location.pathname.slice(kok.length).split('/').filter(Boolean).map(p => { try { return decodeURIComponent(p); } catch (e) { return p; } });
    const isaretle = () => {
      const yol = location.pathname.replace(/\/+$/, '') || kok;
      let en = null;
      $$('#yan a[href]').forEach(a => {
        const y = a.getAttribute('href').replace(/\/+$/, '');
        a.removeAttribute('aria-current');
        if (y === yol || (y !== kok && yol.startsWith(y + '/'))) { if (!en || y.length > en.getAttribute('href').length) en = a; }
      });
      if (en) en.setAttribute('aria-current', 'page');
    };
    const calis = (odak) => {
      isaretle();
      if (SK.cekmeceKapat) SK.cekmeceKapat();
      ciz(parcalar());
      if (odak) { window.scrollTo(0, 0); const ic = $('#ic'); if (ic) ic.focus({ preventScroll: true }); }
    };
    const git = (yol, degistir) => {
      if (yol === location.pathname + location.search) { calis(true); return; }
      history[degistir ? 'replaceState' : 'pushState'](null, '', yol);
      calis(true);
    };
    document.addEventListener('click', e => {
      if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target.closest && e.target.closest('a[href]');
      if (!a || a.target || a.hasAttribute('download')) return;
      let u;
      try { u = new URL(a.href); } catch (x) { return; }
      if (u.origin !== location.origin) return;
      if (u.pathname === kok || u.pathname.startsWith(kok + '/')) { e.preventDefault(); git(u.pathname + u.search); }
    });
    addEventListener('popstate', () => calis(false));
    calis(false);
    return git;
  };
  SK.baslik = function (sayfa, panel) { document.title = sayfa + ' — ' + (panel || 'Skyrex Hesap'); };

  /** Sayfa başlığı bloğu. */
  SK.sayfaBasi = function (baslik, alt, arac) {
    return h('header', { class: 'sayfa-b' }, h('div', null, h('h1', null, baslik), alt ? h('p', { class: 'alt' }, alt) : null), arac ? h('div', { class: 'sayfa-arac' }, arac) : null);
  };
  /** Sayaç kartı: büyük rakam + etiket (+ kıvılcım çizgi). */
  SK.sayac = function (ad, deger, sec) {
    sec = sec || {};
    const tam = typeof deger === 'number' ? SK.sayi(deger) : null;
    const cizgili = !!(sec.seri && window.Grafik);
    if (cizgili && sec.birim) { sec = Object.assign({}, sec, { alt: sec.alt ? sec.birim + ' · ' + sec.alt : sec.birim, birim: '' }); }   // birim kıvılcım çizginin altında kalmasın
    const k = h('div', { class: 'sayac' + (cizgili ? ' cizgili' : '') + (sec.sinif ? ' ' + sec.sinif : '') },
      h('p', { class: 'sayac-ad' }, ad),
      h('p', { class: 'sayac-d', title: tam }, typeof deger === 'number' ? (sec.para ? SK.para(deger) : SK.kisa(deger)) : (deger == null ? '–' : deger), sec.birim ? h('span', { class: 'birim' }, ' ' + sec.birim) : null),
      sec.alt ? h('p', { class: 'sayac-alt' }, sec.alt) : null);
    if (sec.seri && window.Grafik) { const g = h('div', { class: 'sayac-ciz' }); k.append(g); Grafik.kivilcim(g, sec.seri, { renk: sec.renk, etiket: ad }); }
    return k;
  };
  SK.tanim = function (ciftler) {
    return h('dl', { class: 'tanim' }, ciftler.filter(Boolean).map(([k, v]) => [h('dt', null, k), h('dd', null, v == null || v === '' ? '–' : v)]));
  };
  /** Olay akışı (son etkinlikler). */
  SK.akis = function (olaylar, sec) {
    sec = sec || {};
    if (!olaylar || !olaylar.length) return SK.bos('Henüz etkinlik yok', sec.bos || 'Giriş, indirme ve paket işlemleriniz burada listelenir.');
    return h('ol', { class: 'akis' }, olaylar.map(o => {
      const tur = olayT(o.kind) ? olayT(o.kind)[1] : '';
      const yer = [o.device || '', o.ip || ''].filter(Boolean).join(', ');
      return h('li', { class: tur || null },
        h('div', { class: 'akis-u' }, h('b', null, SK.olayAd(o.kind)), o.product ? h('span', { class: 'urun-etiket', data: { urun: o.product } }, SK.urunAd(o.product)) : null),
        sec.eposta && o.email ? h('div', { class: 'akis-e' }, o.email) : null,
        h('div', { class: 'akis-a' }, SK.zaman(o.at), yer ? h('span', null, yer) : null));
    }));
  };
})();
