/* Skyrex Hesap — Hesabım paneli (/hesabim ve altı). ortak.js (SK) ve grafik.js (Grafik) üzerine kurulur.
   Veri: /api/panel/*, /api/mt/account, /api/mt/sessions, /api/mt/auth/*, /api/uyelik/*, /api/mt/tickets*.
   Kart bilgisi bu sayfaya girilmez: ödeme iyzico'nun formunda yapılır. */
'use strict';
(function () {
  const { h, $, $$, api } = SK;
  const KOK = '/hesabim';
  const ic = $('#ic');
  const URUN_SIRA = ['hz', 'hp', 'gt', 'mt'];
  let git = null;
  let OZET = null;        // /api/panel/ozet (genel bakış ve kimlik için)
  let HESAP = null;       // /api/mt/account (oturumlar, kurulum dosyaları)

  let hesapP = null, ozetP = null;   // aynı anda tek istek
  const hesapAl = (taze) => { if (taze || !hesapP) hesapP = api('/api/mt/account').then(a => (HESAP = a)).catch(e => { hesapP = null; throw e; }); return hesapP; };
  const ozetAl = (taze) => { if (taze || !ozetP) ozetP = api('/api/panel/ozet').then(o => { OZET = o; kimlik(o.user); return o; }).catch(e => { ozetP = null; throw e; }); return ozetP; };
  function kimlik(u) {
    if (!u) return;
    SK.kimlik(u.name, u.email);
    const y = $('#yan-yonetim'); if (y) y.hidden = u.role !== 'yonetici';
  }
  const renk = k => 'var(--' + (URUN_SIRA.includes(k) ? k : 'vurgu') + ')';
  const diziRenk = z => { const u = z.urun || (String(z.k || '').includes('.') ? String(z.k).split('.')[0] : ''); return URUN_SIRA.includes(u) ? 'var(--' + u + ')' : null; };
  const boyut = SK.boyut;

  /* ---------- paket cümlesi ---------- */
  function paketCumle(p) {
    if (!p) return '';
    if (p.kaynak === 'hediye') return 'Hesabınıza ' + SK.tarih(p.bitis) + ' tarihine kadar tanımlı.';
    if (p.kaynak === 'abonelik') {
      const donem = p.period === 'yillik' ? 'Yıllık' : 'Aylık';
      if (p.status === 'CANCELED') return 'Abonelik iptal edildi; paket ' + SK.tarih(p.bitis) + ' tarihine kadar açık.';
      if (p.status === 'UNPAID') return 'Ödeme alınamadı. Kartınızı güncellemezseniz paket ' + SK.tarih(p.bitis) + ' tarihinde Ücretsiz’e döner.';
      return donem + ' abonelik' + (p.bitis ? ', ' + SK.tarih(p.bitis) + ' tarihinde yenilenir.' : '.');
    }
    return 'Ücretsiz paket. Kart gerekmez.';
  }
  function urunDurum(u) {
    if (!u.bagli && u.neden === 'hazir_degil') return ['Yakında', '', 'yakinda'];
    if (u.bayat) return ['Veri alınamadı', 'uyari', 'bayat'];
    if (!u.bagli) return ['Henüz kullanılmıyor', '', 'yok'];
    return ['Bağlı', 'iyi', 'bagli'];
  }
  function kotaMetin(k) {
    if (!k) return null;
    const birim = /token/i.test(k.ad || '') ? ' token' : '';
    return h('p', { class: 'kota-m' }, h('b', null, SK.kisa(k.kullanilan)), k.sinir > 0 ? ' / ' + SK.kisa(k.sinir) + birim : birim,
      h('small', null, k.ad || 'Kota', k.yenilenme ? [', ', SK.goreli(k.yenilenme) === 'yarın' ? 'yarın yenilenir' : SK.tarihSaat(k.yenilenme) + ' yenilenir'] : null));
  }

  /* ================= GENEL BAKIŞ ================= */
  function genel() {
    SK.baslik('Genel bakış');
    SK.yukle(ic, () => ozetAl(true), (o) => {
      const u = o.user || {}, p = o.paket || {}, s = o.sayilar || {};
      const ad = (u.name || '').trim().split(/\s+/)[0] || 'hoş geldiniz';
      const ucretsiz = p.kaynak === 'ucretsiz' || !p.kaynak;
      ic.append(SK.sayfaBasi('Merhaba, ' + ad, ucretsiz ? 'Ücretsiz paketindesiniz. Dört ürünü de bu hesapla kullanabilirsiniz.' : (p.name ? p.name + ' paketindesiniz. ' : '') + paketCumle(p),
        [h('a', { class: 'dugme', href: KOK + '/kullanim' }, 'Kullanım ayrıntısı'), h('a', { class: 'dugme ana', href: KOK + '/uyelik' }, p.kaynak === 'ucretsiz' || !p.kaynak ? 'Paketi yükselt' : 'Paketi yönet')]));

      /* ürün şeridi */
      const serit = h('section', { class: 'serit', 'aria-label': 'Ürünlerim' });
      (o.urunler || []).forEach(x => serit.append(urunKart(x)));
      ic.append(serit);

      /* etkinlik + paket/güvenlik */
      const seri = o.seri || { gun: [], diziler: [] };
      const sayim = (seri.diziler || []).filter(z => !String(z.k).includes('.'));
      const urunDizi = (seri.diziler || []).filter(z => String(z.k).includes('.'));
      const et = SK.kutu('Son 30 gün', { alt: 'Girişler ve indirmeler, gün gün' });
      const gr = h('div'); et.govde.append(gr);
      Grafik.cubuk(gr, { baslik: 'Son 30 günde giriş ve indirmeler', etiketler: seri.gun, diziler: sayim.map((z, i) => ({ ad: z.ad, veri: z.veri, birim: z.birim, renk: i === 0 ? 'var(--vurgu)' : i === 1 ? 'var(--d3)' : 'var(--d4)' })), yukseklik: 230, bos: 'Son 30 günde etkinlik yok' });
      if (urunDizi.length) {
        const ul = h('ul', { class: 'mini-dizi' });
        urunDizi.forEach(z => {
          const cz = h('div', { class: 'mini-ciz' });
          const k = String(z.k).split('.')[0];
          ul.append(h('li', { data: { urun: k } }, h('span', { class: 'mini-ad' }, z.ad), cz, h('b', { title: SK.sayi((z.veri || []).reduce((a, b) => a + Number(b || 0), 0)) }, SK.kisa((z.veri || []).reduce((a, b) => a + Number(b || 0), 0)), z.birim ? h('small', null, ' ' + z.birim) : null)));
          Grafik.kivilcim(cz, z.veri, { renk: renk(k), w: 260, h: 30, etiket: z.ad });
        });
        et.govde.append(ul);
      }

      const yanK = h('div', { class: 'yigin' });
      const pk = SK.kutu(null, { sinif: 'paket-kart' });
      pk.govde.append(h('p', { class: 'etiket' }, 'Paketiniz'), h('p', { class: 'paket-ad' }, p.name || 'Ücretsiz', p.status && SK.ABONE[p.status] && p.kaynak === 'abonelik' ? SK.rozet(SK.ABONE[p.status][0], SK.ABONE[p.status][1]) : null),
        h('p', { class: 'paket-m' }, paketCumle(p)),
        h('a', { class: 'dugme ana tam', href: KOK + '/uyelik' }, p.kaynak === 'ucretsiz' || !p.kaynak ? 'Paketi yükselt' : 'Üyelik ve ödeme'));
      const gv = SK.kutu('Güvenlik', { arac: h('a', { href: KOK + '/guvenlik' }, 'Ayrıntı') });
      const hataliYer = h('dd', null, h('span', { class: 'soluk' }, '…'));
      gv.govde.append(h('dl', { class: 'tanim' },
        h('dt', null, 'Açık oturum'), h('dd', null, SK.sayi(s.oturum || 0)),
        h('dt', null, 'Son giriş'), h('dd', null, SK.zaman(u.last_login)),
        h('dt', null, 'Son başarısız giriş'), hataliYer));
      api('/api/panel/kayitlar' + SK.sorgu({ tur: 'giris_hatali', sayfa: 1, adet: 1 })).then(r => {
        const k = (r.kayitlar || [])[0];
        hataliYer.replaceChildren(k ? h('span', { class: 'kotu-m' }, SK.zaman(k.at), k.ip ? ' (' + k.ip + ')' : '') : 'Yok');
      }).catch(() => { hataliYer.replaceChildren(h('span', { class: 'soluk' }, 'Alınamadı')); });
      yanK.append(pk, gv);
      const solK = h('div', { class: 'yigin' }, et);
      ic.append(h('div', { class: 'izgara iki-bir' }, solK, yanK));

      /* ısı haritası + akış */
      const ih = SK.kutu('Etkinlik takvimi', { alt: 'Hesabınızı kullandığınız günler' });
      const ihg = h('div'); ih.govde.append(ihg);
      const isiCiz = (gun, diziler, birim) => {
        const say = diziler.filter(z => !String(z.k).includes('.'));
        const kay = say.length ? say : diziler;
        const veri = gun.map((_, i) => kay.reduce((a, z) => a + (say.length ? Number((z.veri || [])[i] || 0) : (Number((z.veri || [])[i] || 0) > 0 ? 1 : 0)), 0));
        Grafik.isi(ihg, { gun, veri, baslik: 'Etkinlik takvimi', birim });
      };
      isiCiz(seri.gun || [], seri.diziler || [], 'işlem');
      api('/api/panel/kullanim?gun=365').then(k => { if (k && k.gun && k.gun.length > (seri.gun || []).length && ihg.isConnected) isiCiz(k.gun, k.diziler || [], (k.diziler || []).some(z => !String(z.k).includes('.')) ? 'işlem' : 'etkin ürün'); }).catch(() => { /* 30 günlük görünüm kalır */ });

      const ak = SK.kutu('Son etkinlikler', { arac: h('a', { href: KOK + '/guvenlik' }, 'Tümü') });
      ak.govde.append(SK.akis(o.son_olaylar));
      solK.append(ih); yanK.append(ak);

      /* hızlı işlemler */
      const hizli = [
        ['guvenlik', 'Şifreyi değiştir', 'Tüm ürünlerde geçerli olur', KOK + '/guvenlik#sifre'],
        ['cihaz', 'Oturumları gözden geçir', SK.sayi(s.oturum || 0) + ' açık oturum', KOK + '/guvenlik'],
        ['indir', 'Kurulum dosyaları', SK.sayi(s.indirme || 0) + ' indirme', KOK + '/indirmeler'],
        ['destek', 'Destek talebi aç', s.destek_acik ? SK.sayi(s.destek_acik) + ' açık talep' : 'Açık talebiniz yok', KOK + '/destek'],
      ];
      solK.append(h('nav', { class: 'hizli', 'aria-label': 'Hızlı işlemler' }, hizli.map(([i, b, a, yol]) => h('a', { href: yol }, SK.ikon(i), h('span', null, h('b', null, b), h('small', null, a))))));
    });
  }

  function urunKart(x) {
    const [dm, dt, dk] = urunDurum(x);
    const kart = h('article', { class: 'urun-kart ' + dk, data: { urun: x.k } });
    kart.append(h('header', null, h('h2', null, h('a', { href: KOK + '/urun/' + x.k }, x.ad || SK.urunAd(x.k))), SK.rozet(dm, dt), h('p', { class: 'alt' }, SK.URUN_TANIM[x.k] || '')));
    const orta = h('div', { class: 'urun-orta' });
    if (dk === 'yakinda') orta.append(h('p', { class: 'urun-not' }, 'Kullanım verisi yakında burada görünecek.'));
    else if (dk === 'yok') orta.append(h('p', { class: 'urun-not' }, 'Bu hesapla henüz giriş yapılmadı. Açtığınızda hesabınız kendiliğinden bağlanır.'));
    else {
      if (x.kota) { const hk = h('div'); Grafik.halka(hk, { deger: x.kota.kullanilan, sinir: x.kota.sinir, etiket: x.kota.ad, boyut: 76, renk: renk(x.k) }); orta.append(h('div', { class: 'urun-kota' }, hk, kotaMetin(x.kota))); }
      const sy = (x.sayaclar || []).slice(0, 3);
      if (sy.length) orta.append(h('dl', { class: 'urun-sayac' }, sy.map(c => h('div', null, h('dt', null, c.ad), h('dd', { title: SK.sayi(c.deger) }, typeof c.deger === 'number' ? SK.kisa(c.deger) : String(c.deger == null ? '–' : c.deger), c.birim && c.birim !== 'token' && c.birim !== 'adet' ? h('small', null, ' ' + c.birim) : null)))));
      if (!x.kota && !sy.length) orta.append(h('p', { class: 'urun-not' }, 'Henüz kullanım verisi yok.'));
      if (dk === 'bayat') orta.append(h('p', { class: 'urun-not uyari-m' }, 'Ürün sunucusuna ulaşılamadı; son bilinen değerler gösteriliyor.'));
    }
    kart.append(orta);
    kart.append(h('footer', null, h('p', { class: 'hak' }, x.hak_metin || ''),
      h('div', { class: 'urun-d' }, SK.bag(x.giris || x.site, 'Aç', { class: 'dugme kucuk urun-ac', 'aria-label': (x.ad || '') + ' ürününü aç' }), h('a', { class: 'bag-ok', href: KOK + '/urun/' + x.k }, 'Ayrıntı'))));
    return kart;
  }

  /* ================= ÜRÜN SAYFASI ================= */
  function urun(k) {
    if (!URUN_SIRA.includes(k)) return bulunamadi();
    SK.baslik(SK.urunAd(k));
    ic.dataset.urun = k;
    let aralik = 30, seciliDizi = 0;
    const getir = (yenile) => api('/api/panel/urun/' + encodeURIComponent(k) + (yenile ? '?yenile=1' : ''));
    const ciz = (r) => {
      const u = r.urun || { k, ad: SK.urunAd(k) }, o = r.ozet || {};
      const yenileD = SK.dugme('Yenile', { class: 'dugme', onclick: () => SK.mesgul(yenileD, async () => { const y = await getir(true); ic.replaceChildren(); ciz(y); SK.bildir('Veriler yenilendi'); }) }, 'yenile');
      ic.append(SK.sayfaBasi(u.ad || SK.urunAd(k), SK.URUN_TANIM[k] + (u.hak_metin ? '. Paket hakkınız: ' + u.hak_metin : ''),
        [o.bagli ? yenileD : null, SK.bag(u.giris || u.site, [h('span', null, (u.ad || 'Ürün') + ' ürününü aç'), SK.ikon('dis')], { class: 'dugme ana urun-ac' })]));
      if (r.bayat) ic.append(h('div', { class: 'serit-not uyari', role: 'status' }, SK.ikon('uyari'), h('span', null, 'Ürün sunucusuna şu an ulaşılamıyor. ', r.guncelleme ? SK.tarihSaat(r.guncelleme) + ' tarihli son veriler gösteriliyor.' : 'Son bilinen veriler gösteriliyor.')));

      if (!o.bagli) {
        const hazirDegil = o.neden === 'hazir_degil';
        const kutu = SK.kutu(null, { sinif: 'bos-buyuk' });
        kutu.govde.append(SK.ikon(hazirDegil ? 'saat' : 'bos', 'buyuk'),
          h('h2', null, hazirDegil ? 'Kullanım verisi yakında bu sayfada' : (u.ad || 'Bu ürün') + ' henüz bu hesapla kullanılmıyor'),
          h('p', null, hazirDegil ? (u.ad || 'Bu ürün') + ' kullanım ayrıntıları Skyrex Hesap’a bağlanıyor. O zamana kadar ürünü her zamanki gibi kullanabilirsiniz; paket hakkınız aşağıdadır.'
            : 'Aşağıdaki düğmeyle ürünü açın; Skyrex hesabınızla giriş yapılır ve kullanımınız birkaç dakika içinde burada görünür.'),
          u.hak_metin ? h('p', { class: 'hak-kutu' }, h('b', null, 'Paket hakkınız: '), u.hak_metin) : null,
          h('div', { class: 'dugme-sira' }, SK.bag(u.giris || u.site, (u.ad || 'Ürün') + ' ürününü aç', { class: 'dugme ana urun-ac' }), u.site ? SK.bag(u.site, 'Ürün sitesi', { class: 'dugme' }) : null));
        ic.append(kutu);
        return;
      }

      /* hesap + kota */
      const hs = o.hesap || {};
      const DURUM = { aktif: ['Aktif', 'iyi'], bekliyor: ['Onay bekliyor', 'uyari'], askida: ['Askıda', 'kotu'] };
      const ust = h('div', { class: 'izgara bir-iki' });
      const kk = SK.kutu(o.kota ? (o.kota.ad || 'Kota') : 'Hesap');
      if (o.kota) {
        const hk = h('div');
        Grafik.halka(hk, { deger: o.kota.kullanilan, sinir: o.kota.sinir, etiket: o.kota.ad, boyut: 132, renk: renk(k) });
        kk.govde.append(h('div', { class: 'kota-buyuk' }, hk, h('div', null,
          h('p', { class: 'buyuk-rakam' }, SK.sayi(o.kota.kullanilan), o.kota.sinir > 0 ? h('small', null, ' / ' + SK.sayi(o.kota.sinir)) : null),
          h('p', { class: 'soluk' }, o.kota.sinir > 0 ? 'Kalan: ' + SK.sayi(Math.max(0, o.kota.sinir - o.kota.kullanilan)) : 'Bu pakette sınır yok'),
          o.kota.yenilenme ? h('p', { class: 'soluk' }, 'Yenilenme: ', SK.zaman(o.kota.yenilenme, true)) : null)));
      }
      kk.govde.append(SK.tanim([
        ['Durum', hs.durum ? SK.rozet((DURUM[hs.durum] || [hs.durum, ''])[0], (DURUM[hs.durum] || ['', ''])[1]) : null],
        ['Rol', hs.rol === 'yonetici' ? 'Yönetici' : hs.rol === 'uye' ? 'Üye' : hs.rol],
        ['İlk kullanım', hs.olusturma ? SK.tarih(hs.olusturma) : null],
        ['Son görülme', hs.son_gorulme ? SK.zaman(hs.son_gorulme) : null],
      ]));
      const sk = SK.kutu('Toplamlar');
      if ((o.sayaclar || []).length) sk.govde.append(h('div', { class: 'izgara sayaclar' }, o.sayaclar.map(c => { const [d, b] = SK.sayacBicim(c); const el = SK.sayac(c.ad, d, { birim: b }); if (typeof c.deger === 'number') el.querySelector('.sayac-d').title = SK.sayi(c.deger) + (c.birim ? ' ' + c.birim : ''); return el; })));
      else sk.govde.append(SK.bos('Henüz sayaç yok', 'Ürünü kullandıkça toplamlar burada birikir.'));
      ic.append(sk);

      /* seri */
      const seri = o.seri || { gun: [], diziler: [] };
      const diziler = seri.diziler || [];
      const gk = SK.kutu('Kullanım grafiği');
      const gr = h('div');
      const grCiz = () => {
        const z = diziler[seciliDizi];
        if (!z) { Grafik.cizgi(gr, { diziler: [], yukseklik: 260, bos: 'Bu ürün henüz günlük veri göndermiyor' }); return; }
        const n = Math.min(aralik, (seri.gun || []).length);
        Grafik.cizgi(gr, { baslik: z.ad + ', son ' + n + ' gün', etiketler: seri.gun.slice(-n), diziler: [{ ad: z.ad, birim: z.birim, veri: (z.veri || []).slice(-n), renk: renk(k) }], yukseklik: 260 });
      };
      const araclar = [];
      if (diziler.length > 1) araclar.push(SK.secici(diziler.map((z, i) => [i, z.ad]), seciliDizi, v => { seciliDizi = Number(v); grCiz(); }, 'Dizi'));
      araclar.push(SK.secici([[7, '7 gün'], [30, '30 gün'], [90, '90 gün']], aralik, v => { aralik = Number(v); grCiz(); }, 'Aralık'));
      gk.querySelector('.kutu-b').append(h('div', { class: 'kutu-arac' }, araclar));
      gk.govde.append(gr);
      ust.append(kk, gk);
      ic.append(ust);
      grCiz();

      /* öğe grupları */
      const gruplar = new Map();
      (o.ogeler || []).forEach(x => { const g = x.grup || 'Öğeler'; if (!gruplar.has(g)) gruplar.set(g, []); gruplar.get(g).push(x); });
      if (gruplar.size) {
        const gz = h('div', { class: 'izgara uc' });
        gruplar.forEach((liste, ad) => {
          const kt = SK.kutu(ad, { arac: h('span', { class: 'soluk' }, SK.sayi(liste.length)) });
          kt.govde.append(h('ul', { class: 'oge-liste' }, liste.map(x => h('li', null, h('div', null, h('b', null, x.baslik || '–'), x.alt ? h('small', null, x.alt) : null), x.at ? SK.zaman(x.at) : null))));
          gz.append(kt);
        });
        ic.append(gz);
      }

      /* olaylar + bağlantılar */
      const alt = h('div', { class: 'izgara iki-bir' });
      const ok = SK.kutu('Ürün olayları', { dolgusuz: true });
      ok.govde.append(SK.tablo({ baslik: 'Ürün olayları', bosBaslik: 'Henüz olay yok', bos: 'Bu ürünle ilgili giriş ve işlemler burada listelenir.', satirlar: o.olaylar || [], sutunlar: [
        { b: 'Zaman', d: e => SK.zaman(e.at, true) }, { b: 'Olay', d: e => SK.olayRozet(e.tur) },
        { b: 'Cihaz', d: e => e.cihaz, sinif: 'dar-gizle' }, { b: 'IP', d: e => e.ip, sinif: 'tek dar-gizle' }, { b: 'Ayrıntı', d: e => e.ayrinti },
      ] }));
      const bk = SK.kutu('Bağlantılar');
      const bl = (o.baglantilar || []).slice();
      if (u.site && !bl.some(b => b.url === u.site)) bl.push({ ad: 'Ürün sitesi', url: u.site });
      bk.govde.append(bl.length ? h('ul', { class: 'bag-liste' }, bl.map(b => h('li', null, SK.bag(b.url, [h('span', null, b.ad || b.url), SK.ikon(/^https?:/i.test(b.url || '') ? 'dis' : 'ok')])))) : SK.bos('Bağlantı yok'));
      alt.append(ok, bk);
      ic.append(alt);
    };
    SK.yukle(ic, () => getir(false), ciz);
  }

  /* ================= KULLANIM ================= */
  function kullanim() {
    SK.baslik('Kullanım');
    let gun = 30, veri = null;
    const govde = h('div', { class: 'yigin' });
    const csvD = SK.dugme('CSV indir', { class: 'dugme', disabled: true, onclick: () => {
      if (!veri) return;
      SK.csv('skyrex-kullanim-' + gun + 'gun-' + SK.bugunAd() + '.csv', ['Gün'].concat(veri.diziler.map(z => z.ad + (z.birim ? ' (' + z.birim + ')' : ''))), veri.gun.map((g, i) => [g].concat(veri.diziler.map(z => (z.veri || [])[i] == null ? 0 : z.veri[i]))));
    } }, 'indir');
    const yukle = () => SK.yukle(govde, () => api('/api/panel/kullanim?gun=' + gun), (k) => {
      veri = { gun: k.gun || [], diziler: k.diziler || [] };
      csvD.disabled = !veri.diziler.length;
      if (!veri.diziler.length) { govde.append(SK.bos('Bu aralıkta kullanım yok', 'Ürünleri kullandıkça günlük toplamlar burada birikir.', h('a', { class: 'dugme', href: KOK }, 'Ürünlerime git'))); return; }
      const top = k.toplamlar || veri.diziler.map(z => ({ k: z.k, ad: z.ad, birim: z.birim, deger: (z.veri || []).reduce((a, b) => a + Number(b || 0), 0) }));
      govde.append(h('div', { class: 'izgara dort' }, top.map(t => {
        const z = veri.diziler.find(x => x.k === t.k);
        const [td, tb] = SK.sayacBicim(t);
        const el = SK.sayac(t.ad, td, { birim: tb, seri: z ? z.veri : null, renk: z ? diziRenk(z) : null, alt: 'Son ' + gun + ' gün' });
        const ur = z && (z.urun || (String(z.k).includes('.') ? String(z.k).split('.')[0] : '')); if (ur) el.dataset.urun = ur;
        return el;
      })));
      const gz = h('div', { class: 'izgara iki' });
      veri.diziler.forEach(z => {
        const ur = z.urun || (String(z.k).includes('.') ? String(z.k).split('.')[0] : 'skyrex');
        const toplam = (z.veri || []).reduce((a, b) => a + Number(b || 0), 0);
        const kt = SK.kutu(z.ad, { alt: SK.urunAd(ur) + ', toplam ' + SK.sayi(toplam) + (z.birim ? ' ' + z.birim : ''), arac: h('span', { class: 'urun-etiket', data: { urun: ur } }, SK.urunAd(ur)) });
        const gr = h('div'); kt.govde.append(gr);
        (gun > 90 ? Grafik.cizgi : Grafik.cubuk)(gr, { baslik: z.ad + ', son ' + gun + ' gün', etiketler: veri.gun, diziler: [{ ad: z.ad, birim: z.birim, veri: z.veri, renk: diziRenk(z) || 'var(--vurgu)' }], yukseklik: 200 });
        gz.append(kt);
      });
      govde.append(gz);
    });
    ic.replaceChildren(SK.sayfaBasi('Kullanım', 'Tüm ürünlerdeki günlük kullanımınız tek yerde.',
      [SK.secici([[30, '30 gün'], [90, '90 gün'], [365, '1 yıl']], gun, v => { gun = Number(v); yukle(); }, 'Aralık'), csvD]), govde);
    yukle();
  }

  /* ================= GÜVENLİK ================= */
  function guvenlik() {
    SK.baslik('Güvenlik');
    ic.replaceChildren(SK.sayfaBasi('Güvenlik', 'Hesabınıza nereden girildiğini görün, tanımadığınız oturumları kapatın.'));

    /* oturumlar */
    const ot = SK.kutu('Açık oturumlar ve cihazlar', { alt: 'Tanımadığınız bir cihaz görürseniz oturumu kapatın ve şifrenizi değiştirin.', dolgusuz: true });
    const otYukle = (taze) => SK.yukle(ot.govde, () => hesapAl(taze), (a) => {
      const TUR = s => (s.kind === 'web' ? 'Tarayıcı' : s.kind === 'sso' ? 'Ortak oturum' : ((a.apps || []).find(x => x.app === s.app) || {}).name || 'Uygulama');
      ot.govde.append(SK.tablo({ baslik: 'Açık oturumlar', bosBaslik: 'Açık oturum yok', satirlar: a.sessions || [], sutunlar: [
        { b: 'Cihaz', d: s => h('span', { class: 'cihaz' }, SK.ikon('cihaz'), h('span', null, s.device || (s.kind === 'web' ? 'Tarayıcı' : 'Uygulama'), s.app_version ? h('small', null, ' v' + s.app_version) : null)) },
        { b: 'Tür', d: TUR, sinif: 'dar-gizle' },
        { b: 'Son görülme', d: s => SK.zaman(s.last_seen) },
        { b: '', sinif: 'sag', d: s => (s.current ? SK.rozet('Bu oturum', 'iyi') : (function () {
          const b = SK.dugme('Kapat', { class: 'dugme kucuk tehlike-c', 'aria-label': (s.device || 'Oturum') + ' oturumunu kapat', onclick: async () => {
            if (!await SK.onayla({ baslik: 'Oturum kapatılsın mı?', metin: (s.device || 'Bu cihaz') + ' üzerindeki oturum kapanır; yeniden giriş yapılması gerekir.', onay: 'Oturumu kapat', tehlike: true })) return;
            SK.mesgul(b, async () => { await api('/api/mt/sessions/' + encodeURIComponent(s.id), { method: 'DELETE' }); SK.bildir('Oturum kapatıldı'); otYukle(true); });
          } });
          return b;
        })()) },
      ] }));
    }, 'tablo');

    /* giriş kayıtları */
    const durum = { tur: '', urun: '', sayfa: 1, adet: 25 };
    const TURLER = [['', 'Tüm olaylar'], ['giris', 'Giriş'], ['giris_hatali', 'Başarısız giriş'], ['cikis', 'Çıkış'], ['urun_giris', 'Ürüne giriş'], ['sifre', 'Şifre değişikliği'], ['sifre_sifirlama', 'Şifre sıfırlama'], ['oturum_kapat', 'Oturum kapatma'], ['indirme', 'İndirme'], ['paket', 'Paket'], ['odeme', 'Ödeme']];
    const turS = h('select', { 'aria-label': 'Olay türü', onchange: e => { durum.tur = e.target.value; durum.sayfa = 1; kyYukle(); } }, TURLER.map(([v, a]) => h('option', { value: v }, a)));
    const urunS = h('select', { 'aria-label': 'Ürün', onchange: e => { durum.urun = e.target.value; durum.sayfa = 1; kyYukle(); } }, [['', 'Tüm ürünler']].concat(URUN_SIRA.map(k => [k, SK.urunAd(k)])).map(([v, a]) => h('option', { value: v }, a)));
    const ky = SK.kutu('Giriş ve işlem kayıtları', { arac: [turS, urunS], dolgusuz: true });
    ky.id = 'kayitlar';
    const kyYukle = () => SK.yukle(ky.govde, () => api('/api/panel/kayitlar' + SK.sorgu(durum)), (r) => {
      ky.govde.append(SK.tablo({ baslik: 'Giriş ve işlem kayıtları', bosBaslik: 'Bu süzgeçle kayıt yok', bos: 'Süzgeci değiştirip yeniden deneyin.', satirlar: r.kayitlar || [], sutunlar: [
        { b: 'Zaman', d: e => SK.zaman(e.at, true) },
        { b: 'Olay', d: e => SK.olayRozet(e.kind) },
        { b: 'Ürün', d: e => (e.product ? h('span', { class: 'urun-etiket', data: { urun: e.product } }, SK.urunAd(e.product)) : null), sinif: 'dar-gizle' },
        { b: 'Cihaz', d: e => e.device || (e.ua ? String(e.ua).slice(0, 48) : '') },
        { b: 'IP', d: e => e.ip, sinif: 'tek' },
        { b: 'Ayrıntı', d: e => SK.ayrinti(e.detail), sinif: 'dar-gizle ayr' },
      ] }), SK.sayfalama(r.sayfa || durum.sayfa, r.adet || durum.adet, r.toplam || 0, s => { durum.sayfa = s; kyYukle(); }));
    }, 'tablo');

    /* şifre */
    const sf = SK.kutu('Şifreyi değiştir', { alt: 'Yeni şifre tüm Skyrex ürünlerinde ve Mastertool uygulamalarında birlikte geçerli olur.' });
    sf.id = 'sifre';
    const g = (id, etiket, oto) => { const i = h('input', { id, type: 'password', autocomplete: oto, required: true, minlength: id === 'sf-eski' ? null : '8' }); return [h('div', { class: 'alan' }, h('label', { for: id }, etiket), i), i]; };
    const [a1, eski] = g('sf-eski', 'Mevcut şifre', 'current-password');
    const [a2, yeni] = g('sf-yeni', 'Yeni şifre', 'new-password');
    const [a3, yeni2] = g('sf-yeni2', 'Yeni şifre (tekrar)', 'new-password');
    const sfM = h('div', { class: 'form-ileti', role: 'alert' });
    const sfD = h('button', { type: 'submit', class: 'dugme ana' }, 'Şifreyi değiştir');
    const form = h('form', { class: 'form dar', onsubmit: async (e) => {
      e.preventDefault(); sfM.textContent = ''; sfM.className = 'form-ileti';
      const np = yeni.value;
      if (np.length < 8) { sfM.textContent = 'Yeni şifre en az 8 karakter olmalı.'; sfM.classList.add('kotu'); yeni.focus(); return; }
      if (np !== yeni2.value) { sfM.textContent = 'Yeni şifreler aynı değil.'; sfM.classList.add('kotu'); yeni2.focus(); return; }
      sfD.disabled = true; sfD.classList.add('mesgul');
      try {   // hesap.js ile aynı akış: /me → kdf, /auth/new-salt → yeni tuz, /auth/change-password
        const me = await api('/api/mt/me');
        const taze = (await api('/api/mt/auth/new-salt', { method: 'POST' })).kdf;
        await api('/api/mt/auth/change-password', { method: 'POST', body: { old_auth_hash: await SK.authHash(eski.value, me.kdf), new_auth_hash: await SK.authHash(np, taze), new_salt: taze.salt } });
        form.reset();
        sfM.textContent = 'Şifreniz değişti. Uygulamalarda yeni şifrenizle giriş yapın.'; sfM.classList.add('iyi');
        SK.bildir('Şifre değiştirildi');
        otYukle(true);
      } catch (x) { if (x.status !== 401) { sfM.textContent = x.message; sfM.classList.add('kotu'); } }
      sfD.disabled = false; sfD.classList.remove('mesgul');
    } }, a1, a2, a3,
      h('p', { class: 'ipucu' }, 'Şifre değişince diğer cihazlardaki oturumlar kapanır ve web’deki şifreli kopyalar silinir; uygulamalarda yeni şifreyle giriş yaptığınızda bilgisayarınızdaki kayıtlar yeniden yüklenir.'),
      h('div', { class: 'dugme-sira' }, sfD), sfM);
    sf.govde.append(form);

    ic.append(ot, ky, sf);
    otYukle(false); kyYukle();
    if (location.hash === '#sifre') setTimeout(() => { sf.scrollIntoView({ block: 'start' }); eski.focus({ preventScroll: true }); }, 60);
  }

  /* ================= İNDİRMELER ================= */
  function indirmeler() {
    SK.baslik('İndirmeler');
    ic.replaceChildren(SK.sayfaBasi('İndirmeler', 'Kurulum dosyaları ve bu hesapla yapılan indirmelerin geçmişi.'));
    const kur = SK.kutu('Kurulum dosyaları', { alt: 'Bağlantılar size özeldir ve yalnız bu hesapla oturum açıkken çalışır.' });
    const gecmis = h('div', { class: 'yigin' });
    ic.append(kur, gecmis);
    SK.yukle(kur.govde, () => hesapAl(false), (a) => {
      const liste = [];
      if (a.launcher && a.launcher.release) liste.push({ ad: a.launcher.name, r: a.launcher.release, url: a.launcher.download_url, one: true });
      (a.apps || []).forEach(x => { if (x.release && x.license === 'AKTIF') liste.push({ ad: x.name, r: x.release, url: x.download_url, web: x.web }); });
      if (!liste.length) { kur.govde.append(SK.bos('İndirilebilir sürüm yok', 'Yeni sürümler yayımlandığında burada listelenir.')); return; }
      kur.govde.append(h('ul', { class: 'dosya-liste' }, liste.map(x => h('li', { class: x.one ? 'one' : null },
        h('div', null, h('b', null, x.ad), h('small', null, 'Sürüm ' + x.r.version + ', ' + boyut(x.r.size) + (x.r.date ? ', ' + SK.tarihKisa(x.r.date) : ''))),
        h('div', { class: 'dugme-sira' }, x.r.portable ? h('a', { class: 'dugme kucuk', href: SK.guvenliUrl(x.url) + '?tur=portable', download: '' }, 'Taşınabilir') : null,
          h('a', { class: 'dugme kucuk ana', href: SK.guvenliUrl(x.url), download: '' }, SK.ikon('indir'), h('span', null, 'İndir')))))));
    }, 'tablo');
    SK.yukle(gecmis, () => api('/api/panel/indirmeler'), (r) => {
      const satir = r.indirmeler || [];
      const ust = h('div', { class: 'izgara iki-bir' });
      const gk = SK.kutu('İndirme geçmişi', { alt: 'Gün gün indirme sayısı' });
      const gr = h('div'); gk.govde.append(gr);
      const seri = r.seri || { gun: [], diziler: [] };
      Grafik.cubuk(gr, { baslik: 'Günlük indirmeler', etiketler: seri.gun, diziler: (seri.diziler || []).map(z => ({ ad: z.ad, veri: z.veri, renk: 'var(--mt)' })), yukseklik: 200, bos: 'Henüz indirme yok' });
      const uk = SK.kutu('Uygulamaya göre');
      const ug = h('div'); uk.govde.append(ug);
      Grafik.yatay(ug, (r.uygulamalar || []).slice().sort((a, b) => b.adet - a.adet).map(x => ({ ad: x.ad || x.app, deger: x.adet, renk: 'var(--mt)' })), { bos: 'Henüz indirme yok' });
      ust.append(gk, uk);
      const tk = SK.kutu('Son indirmeler', { dolgusuz: true, arac: satir.length ? SK.dugme('CSV indir', { class: 'dugme kucuk', onclick: () => SK.csv('skyrex-indirmeler-' + SK.bugunAd() + '.csv', ['Zaman', 'Uygulama', 'Sürüm', 'Tür', 'IP'], satir.map(x => [SK.csvZaman(x.at), x.ad || x.app, x.version, x.kind, x.ip])) }, 'indir') : null });
      tk.govde.append(SK.tablo({ baslik: 'Son indirmeler', bosBaslik: 'Henüz indirme yok', bos: 'Yukarıdaki kurulum dosyalarından birini indirdiğinizde burada görünür.', satirlar: satir, sutunlar: [
        { b: 'Zaman', d: x => SK.zaman(x.at, true) }, { b: 'Uygulama', d: x => h('b', null, x.ad || x.app) }, { b: 'Sürüm', d: x => x.version, sinif: 'tek' },
        { b: 'Tür', d: x => (x.kind === 'portable' ? 'Taşınabilir' : x.kind === 'setup' ? 'Kurulum' : x.kind), sinif: 'dar-gizle' }, { b: 'IP', d: x => x.ip, sinif: 'tek dar-gizle' },
      ] }));
      gecmis.append(ust, tk);
    });
  }

  /* ================= ÜYELİK VE ÖDEME (uyelik.js işlevleri) ================= */
  function uyelik() {
    SK.baslik('Üyelik ve ödeme');
    const qs = new URLSearchParams(location.search);
    let S = null, P = null;
    let donem = qs.get('donem') === 'yillik' ? 'yillik' : 'aylik', secim = qs.get('paket') || '';
    let iletiUst = null;
    const govde = h('div', { class: 'yigin' });
    ic.replaceChildren(SK.sayfaBasi('Üyelik ve ödeme', 'Tek paket dört üründe geçerlidir. Kart bilgileriniz Skyrex’e değil, iyzico’nun güvenli formuna girilir.'), govde);

    const hakMetin = (k, r) => {
      r = r || {};
      if (k === 'mt') return 'Tüm uygulamalar, tam erişim';
      if (k === 'hz') return 'Günde ' + SK.sayi(r.token_gun) + ' token';
      if (k === 'gt') return 'Göktungu Başlangıç (' + (r.pilot || 1) + ' pilot)';
      if (k === 'hp') return !r.sirket ? 'Bu pakette erişim yok' : r.kullanici <= 1 ? 'Tek kullanıcılı şirket' : r.kullanici + ' kullanıcıya kadar şirket';
      return '';
    };
    const canli = () => !!(S.subscription && (S.subscription.status === 'ACTIVE' || S.subscription.status === 'UNPAID'));
    const yukle = () => SK.yukle(govde, () => Promise.all([api('/api/uyelik/durum'), api('/api/uyelik/paketler')]), ([s, p]) => { S = s; P = p; ozetP = null; ciz(); });

    function ciz() {
      govde.replaceChildren();
      const o = qs.get('odeme');
      if (o === 'ok') govde.append(not('iyi', 'Ödemeniz alındı, paketiniz açıldı. Teşekkür ederiz.'));
      else if (o === 'kart') govde.append(not('iyi', 'Kart bilgileriniz güncellendi.'));
      else if (o === 'hata') govde.append(not('kotu', 'Ödeme tamamlanamadı. Kartınızdan tahsilat yapılmadı; yeniden deneyebilirsiniz.'));
      if (iletiUst) { govde.append(not(iletiUst[0], iletiUst[1])); iletiUst = null; }
      govde.append(mevcut());
      const al = satinAl();
      if (al) govde.append(al);
      govde.append(h('nav', { class: 'yasal', 'aria-label': 'Yasal belgeler' },
        h('a', { href: '/mesafeli-satis', target: '_blank', rel: 'noopener' }, 'Mesafeli Satış Sözleşmesi'), h('a', { href: '/on-bilgilendirme', target: '_blank', rel: 'noopener' }, 'Ön Bilgilendirme Formu'),
        h('a', { href: '/teslimat-iade', target: '_blank', rel: 'noopener' }, 'Teslimat ve İade'), h('a', { href: '/gizlilik', target: '_blank', rel: 'noopener' }, 'Gizlilik ve KVKK')));
    }
    const not = (tur, metin) => h('div', { class: 'serit-not ' + tur, role: tur === 'kotu' ? 'alert' : 'status' }, SK.ikon(tur === 'kotu' ? 'uyari' : 'onay'), h('span', null, metin));

    function mevcut() {
      const s = S.subscription, p = S.plan || {};
      let satir = 'Ücretsiz paket. Kart gerekmez.';
      if (S.kaynak === 'hediye') satir = 'Bu paket hesabınıza ' + SK.tarih(S.bitis) + ' tarihine kadar tanımlandı.';
      else if (S.kaynak === 'abonelik' && s) {
        satir = s.status === 'ACTIVE' ? (s.period === 'yillik' ? 'Yıllık' : 'Aylık') + ' abonelik' + (s.period_end ? ', sonraki ödeme ' + SK.tarih(s.period_end) : '')
          : s.status === 'CANCELED' ? 'Abonelik iptal edildi; paketiniz ' + SK.tarih(s.period_end) + ' tarihine kadar açık.'
            : 'Ödeme alınamadı. Kartınızı ' + SK.tarih(s.unpaid_until) + ' tarihine kadar güncellemezseniz paketiniz Ücretsiz’e döner.';
        if (s.next_plan) satir += ' Dönem sonunda ' + (((P.plans || []).find(x => x.key === s.next_plan) || {}).name || s.next_plan) + ' paketine geçilecek.';
      }
      const st = s && S.kaynak === 'abonelik' ? SK.ABONE[s.status] : null;
      const k = SK.kutu(null, { sinif: 'uyelik-mevcut' });
      const ileti = h('div', { class: 'form-ileti', role: 'alert' });
      k.govde.append(h('p', { class: 'etiket' }, 'Geçerli paket'), h('p', { class: 'paket-ad buyuk' }, p.name || 'Ücretsiz', st ? SK.rozet(st[0], st[1]) : null), h('p', { class: 'paket-m' }, satir),
        h('ul', { class: 'hak-izgara' }, Object.entries(S.products || {}).map(([uk, v]) => h('li', { data: { urun: uk } }, SK.bag(v.site, [h('b', null, v.ad), h('span', null, hakMetin(uk, (p.rights || {})[uk]))])))));
      if (canli()) {
        const kart = SK.dugme('Kartı güncelle', { class: 'dugme', onclick: async () => {
          kart.disabled = true;
          try { location.href = SK.guvenliUrl((await api('/api/uyelik/kart', { method: 'POST' })).url); } catch (e) { kart.disabled = false; ileti.textContent = e.message; ileti.className = 'form-ileti kotu'; }
        } }, 'uyelik');
        const iptal = SK.dugme('Aboneliği iptal et', { class: 'dugme tehlike-c', onclick: async () => {
          if (!await SK.onayla({ baslik: 'Abonelik iptal edilsin mi?', metin: 'Paketiniz ödenmiş dönemin sonuna kadar açık kalır, kartınızdan yeniden ödeme alınmaz.', onay: 'Aboneliği iptal et', tehlike: true })) return;
          iptal.disabled = true;
          try { await api('/api/uyelik/iptal', { method: 'POST' }); SK.bildir('Abonelik iptal edildi'); iletiUst = ['iyi', 'Aboneliğiniz iptal edildi. Paketiniz dönem sonuna kadar açık.']; await yukle(); } catch (e) { iptal.disabled = false; ileti.textContent = e.message; ileti.className = 'form-ileti kotu'; }
        } });
        k.govde.append(h('div', { class: 'dugme-sira' }, kart, iptal));
      }
      k.govde.append(ileti);
      return k;
    }

    function satinAl() {
      const s = S.subscription, acik = canli();
      const ucretli = (P.plans || []).filter(x => x.monthly > 0);
      if (!ucretli.length) return null;
      if (acik && s.status !== 'ACTIVE') return null;
      if (acik) donem = s.period;
      const liste = ucretli.filter(x => !acik || x.key !== s.plan);
      if (!liste.length) return null;
      if (!liste.some(x => x.key === secim)) secim = liste[liste.length - 1].key;
      const b = S.billing || {};
      const odemeAcik = !!(S.payment && S.payment.enabled);
      const k = SK.kutu(acik ? 'Paketi değiştir' : 'Paket seç', { arac: acik ? null : SK.secici([['aylik', 'Aylık'], ['yillik', 'Yıllık (2 ay bizden)']], donem, v => { donem = v; ciz(); }, 'Ödeme dönemi') });
      if (!odemeAcik) k.govde.append(not('bilgi', 'Ödeme altyapısı açılış aşamasında; çok yakında buradan abone olabileceksiniz.'));
      const fs = h('fieldset', { class: 'paket-sec' }, h('legend', { class: 'gizli' }, 'Paket'));
      liste.forEach(x => {
        const r = h('input', { type: 'radio', name: 'pl', value: x.key, id: 'pl-' + x.key, onchange: () => { secim = x.key; $$('label', fs).forEach(l => l.classList.toggle('secili', l.htmlFor === 'pl-' + secim)); } });
        r.checked = x.key === secim;
        fs.append(r, h('label', { for: 'pl-' + x.key, class: x.key === secim ? 'secili' : null }, h('span', { class: 'p-ad' }, x.name),
          h('span', { class: 'p-fiyat' }, h('b', null, SK.sayi(donem === 'yillik' ? x.yearly : x.monthly)), ' ₺ / ' + (donem === 'yillik' ? 'yıl' : 'ay'), h('small', null, 'KDV dahil')),
          h('ul', null, ['hz', 'gt', 'hp'].map(uk => h('li', { data: { urun: uk } }, h('i'), hakMetin(uk, (x.rights || {})[uk]))))));
      });
      k.govde.append(fs);
      if (acik) k.govde.append(h('p', { class: 'ipucu' }, 'Üst pakete geçiş hemen, alt pakete geçiş dönem sonunda uygulanır.'));
      const alanlar = {};
      if (!acik) {
        const al = (kk, etiket, oz) => { const i = h('input', Object.assign({ id: 'b_' + kk, type: 'text' }, oz || {})); if (kk !== 'identity') i.value = b[kk] || ''; alanlar[kk] = i; return h('div', { class: 'alan' }, h('label', { for: 'b_' + kk }, etiket), i); };
        k.govde.append(h('h3', null, 'Fatura bilgileri'), h('div', { class: 'form izgara-form' },
          al('name', 'Ad', { maxlength: '50', autocomplete: 'given-name' }), al('surname', 'Soyad', { maxlength: '50', autocomplete: 'family-name' }),
          al('gsm', 'Cep telefonu', { maxlength: '20', placeholder: '05xx xxx xx xx', autocomplete: 'tel', inputmode: 'tel' }),
          al('identity', 'T.C. kimlik no (şirketler için vergi no)', { maxlength: '11', inputmode: 'numeric', placeholder: b.identity_mask || '' }),
          h('div', { class: 'genis' }, al('address', 'Adres', { maxlength: '300', autocomplete: 'street-address' })),
          al('city', 'İl', { maxlength: '50', autocomplete: 'address-level1' }), al('company', 'Şirket unvanı (isteğe bağlı)', { maxlength: '150' }),
          al('tax_office', 'Vergi dairesi (isteğe bağlı)', { maxlength: '80' })),
          h('p', { class: 'ipucu' }, 'Bu bilgiler faturanız ve ödeme güvenliği için ödeme kuruluşu iyzico’ya iletilir. Kart bilgileriniz bir sonraki adımda iyzico’nun güvenli formuna girilir.'));
      }
      const c1 = h('input', { type: 'checkbox', id: 'c1' }), c2 = h('input', { type: 'checkbox', id: 'c2' });
      k.govde.append(h('label', { class: 'onay-kutu', for: 'c1' }, c1, h('span', null, h('a', { href: '/on-bilgilendirme', target: '_blank', rel: 'noopener' }, 'Ön Bilgilendirme Formu'), '’nu ve ', h('a', { href: '/mesafeli-satis', target: '_blank', rel: 'noopener' }, 'Mesafeli Satış Sözleşmesi'), '’ni okudum, onaylıyorum.')),
        h('label', { class: 'onay-kutu', for: 'c2' }, c2, h('span', null, 'Hizmetin hemen başlamasını istiyorum; hizmet başladığında cayma hakkımın sona ereceğini ve aboneliğin seçtiğim dönemde, ben iptal edene kadar kendiliğinden yenileneceğini biliyorum.')));
      const ileti = h('div', { class: 'form-ileti', role: 'alert' });
      const gitD = h('button', { type: 'button', class: 'dugme ana buyuk', disabled: !odemeAcik }, acik ? 'Paketi değiştir' : 'Güvenli ödemeye geç');
      gitD.addEventListener('click', async () => {
        ileti.textContent = ''; ileti.className = 'form-ileti';
        if (!c1.checked || !c2.checked) { ileti.textContent = 'Devam etmek için iki onay kutusunu da işaretleyin.'; ileti.classList.add('kotu'); return; }
        gitD.disabled = true; gitD.classList.add('mesgul');
        try {
          if (acik) {
            const r = await api('/api/uyelik/degistir', { method: 'POST', body: { plan: secim, onay: true } });
            iletiUst = ['iyi', r.when === 'hemen' ? 'Paketiniz yükseltildi.' : 'Paket değişikliği dönem sonunda uygulanacak.'];
            SK.bildir(iletiUst[1]);
            await yukle();
          } else {
            const billing = {};
            ['name', 'surname', 'gsm', 'identity', 'address', 'city', 'company', 'tax_office'].forEach(kk => { billing[kk] = alanlar[kk].value.trim(); });
            location.href = SK.guvenliUrl((await api('/api/uyelik/odeme/baslat', { method: 'POST', body: { plan: secim, period: donem, billing, onay: true } })).url);
          }
        } catch (e) { gitD.disabled = false; gitD.classList.remove('mesgul'); if (e.status !== 401) { ileti.textContent = e.message; ileti.classList.add('kotu'); } }
      });
      k.govde.append(h('div', { class: 'dugme-sira' }, gitD), ileti);
      return k;
    }
    yukle();
  }

  /* ================= DESTEK ================= */
  const TALEP_DURUM = { acik: ['Açık', 'uyari'], yanit_bekliyor: ['Yanıtlandı', 'iyi'], cozuldu: ['Çözüldü', ''], kapali: ['Kapalı', ''] };
  const talepRozet = st => SK.rozet((TALEP_DURUM[st] || [st, ''])[0], (TALEP_DURUM[st] || ['', ''])[1]);
  const talepUyg = () => Object.assign({ sm: 'SSH Master', fm: 'FTP Masters', sq: 'SQL Master', np: 'Notepad Master', cv: 'Convert Master' },
    Object.fromEntries(((HESAP && HESAP.apps) || []).map(x => [x.app, x.name])), { mt: 'Hesap / genel' });

  function destek(alt) {
    SK.baslik('Destek');
    if (alt === 'yeni') return talepYeni();
    if (alt && /^\d+$/.test(alt)) return talepGor(Number(alt));
    const eski = new URLSearchParams(location.search).get('talep');
    if (eski && /^\d+$/.test(eski)) return git(KOK + '/destek/' + eski, true);
    const liste = SK.kutu('Talepleriniz', { dolgusuz: true });
    ic.replaceChildren(SK.sayfaBasi('Destek', 'Sorununuzu yazın; yanıtlar bu sayfada ve e-postanızda görünür.', h('a', { class: 'dugme ana', href: KOK + '/destek/yeni' }, 'Yeni talep')), liste);
    SK.yukle(liste.govde, async () => { await hesapAl(false).catch(() => null); return api('/api/mt/tickets'); }, (rows) => {
      rows = Array.isArray(rows) ? rows : (rows.tickets || []);
      if (!rows.length) { liste.govde.append(SK.bos('Henüz destek talebiniz yok', 'Bir sorun yaşarsanız ya da öneriniz olursa buradan yazabilirsiniz.', h('a', { class: 'dugme', href: KOK + '/destek/yeni' }, 'İlk talebi oluştur'))); return; }
      const uy = talepUyg();
      liste.govde.append(h('ul', { class: 'talep-liste' }, rows.map(x => h('li', null, h('a', { href: KOK + '/destek/' + encodeURIComponent(x.id) },
        h('span', { class: 'talep-n' + (x.unread ? ' yeni' : ''), title: x.unread ? 'Yeni yanıt' : null }),
        h('span', { class: 'talep-m' }, h('b', null, x.subject), h('small', null, [x.code, uy[x.app], SK.tarihSaat(x.updated_at)].filter(Boolean).join(', '))),
        talepRozet(x.status))))));
    }, 'tablo');
  }
  function talepYeni() {
    const qs = new URLSearchParams(location.search);
    const kapat = qs.get('konu') === 'kapat';
    const uygS = h('select', { id: 'ta' }), turS = h('select', { id: 'tc' }, h('option', { value: 'teknik' }, 'Teknik sorun'), h('option', { value: 'oneri' }, 'Öneri'), h('option', { value: 'diger' }, 'Diğer'));
    const doldur = () => { uygS.replaceChildren(...Object.entries(talepUyg()).map(([k, a]) => h('option', { value: k }, a))); uygS.value = 'mt'; };
    doldur(); hesapAl(false).then(doldur).catch(() => { /* varsayılan liste kalır */ });
    const konu = h('input', { id: 'ts', type: 'text', maxlength: '200', required: true }), metin = h('textarea', { id: 'tb', maxlength: '8000', required: true, rows: '7', placeholder: 'Ne oldu? Hangi sürümü kullanıyorsunuz? Hata iletisi varsa ekleyin.' });
    if (kapat) { konu.value = 'Hesabımı kapatmak istiyorum'; turS.value = 'diger'; metin.placeholder = 'Hesabınızı neden kapatmak istediğinizi kısaca yazın.'; }
    const ileti = h('div', { class: 'form-ileti', role: 'alert' });
    const gonder = h('button', { type: 'submit', class: 'dugme ana' }, 'Talebi gönder');
    const form = h('form', { class: 'form', onsubmit: async e => {
      e.preventDefault(); gonder.disabled = true; gonder.classList.add('mesgul'); ileti.textContent = '';
      try { const r = await api('/api/mt/tickets', { method: 'POST', body: { app: uygS.value, category: turS.value, subject: konu.value.trim(), body: metin.value.trim() } }); SK.bildir('Talebiniz gönderildi'); git(KOK + '/destek/' + encodeURIComponent(r.id), true); }
      catch (x) { gonder.disabled = false; gonder.classList.remove('mesgul'); if (x.status !== 401) { ileti.textContent = x.message; ileti.className = 'form-ileti kotu'; } }
    } },
      h('div', { class: 'izgara-form' }, h('div', { class: 'alan' }, h('label', { for: 'ta' }, 'Ürün ya da uygulama'), uygS), h('div', { class: 'alan' }, h('label', { for: 'tc' }, 'Konu türü'), turS)),
      h('div', { class: 'alan' }, h('label', { for: 'ts' }, 'Konu'), konu), h('div', { class: 'alan' }, h('label', { for: 'tb' }, 'Açıklama'), metin),
      h('div', { class: 'dugme-sira' }, gonder, h('a', { class: 'dugme', href: KOK + '/destek' }, 'Vazgeç')), ileti);
    const k = SK.kutu('Yeni destek talebi'); k.govde.append(form);
    ic.replaceChildren(h('a', { class: 'geri-bag', href: KOK + '/destek' }, SK.ikon('geri'), 'Talepler'), k);
    konu.focus();
  }
  function talepGor(id) {
    const kap = h('div', { class: 'yigin' });
    ic.replaceChildren(h('a', { class: 'geri-bag', href: KOK + '/destek' }, SK.ikon('geri'), 'Talepler'), kap);
    const yukle = () => SK.yukle(kap, async () => { await hesapAl(false).catch(() => null); return api('/api/mt/tickets/' + id); }, (tk) => {
      const kapali = ['cozuldu', 'kapali'].includes(tk.status);
      SK.baslik(tk.subject || 'Talep');
      kap.append(h('header', { class: 'sayfa-b' }, h('div', null, h('h1', null, tk.subject), h('p', { class: 'alt' }, [tk.code, talepUyg()[tk.app], SK.tarihSaat(tk.created_at)].filter(Boolean).join(', '))), h('div', { class: 'sayfa-arac' }, talepRozet(tk.status))));
      kap.append(h('ol', { class: 'yazisma' }, (tk.messages || []).map(m => (m.author_kind === 'system'
        ? h('li', { class: 'sistem' }, m.body, ' ', h('small', null, SK.tarihSaat(m.created_at)))
        : h('li', { class: m.author_kind === 'company' ? 'ben' : 'destek' }, h('p', { class: 'kim' }, h('b', null, m.author_kind === 'company' ? 'Siz' : (m.author_name || 'Destek')), h('small', null, SK.tarihSaat(m.created_at))), h('p', { class: 'ileti' }, m.body))))));
      const yanit = h('textarea', { id: 'rb', maxlength: '8000', required: true, rows: '5' });
      const ileti = h('div', { class: 'form-ileti', role: 'alert' });
      const gonder = h('button', { type: 'submit', class: 'dugme ana' }, 'Gönder');
      const kapatD = kapali ? null : SK.dugme('Sorunum çözüldü, kapat', { class: 'dugme', onclick: () => SK.mesgul(kapatD, async () => { await api('/api/mt/tickets/' + id + '/close', { method: 'POST' }); SK.bildir('Talep kapatıldı'); yukle(); }) });
      const k = SK.kutu(kapali ? 'Yeniden aç' : 'Yanıt yaz');
      k.govde.append(h('form', { class: 'form', onsubmit: async e => {
        e.preventDefault(); gonder.disabled = true; gonder.classList.add('mesgul');
        try { await api('/api/mt/tickets/' + id + '/messages', { method: 'POST', body: { body: yanit.value.trim() } }); SK.bildir('Yanıtınız gönderildi'); yukle(); }
        catch (x) { gonder.disabled = false; gonder.classList.remove('mesgul'); if (x.status !== 401) { ileti.textContent = x.message; ileti.className = 'form-ileti kotu'; } }
      } }, h('div', { class: 'alan' }, h('label', { for: 'rb' }, kapali ? 'Yanıt yazarsanız talep yeniden açılır' : 'Yanıtınız'), yanit), h('div', { class: 'dugme-sira' }, gonder, kapatD), ileti));
      kap.append(k);
    });
    yukle();
  }

  /* ================= AYARLAR ================= */
  function ayarlar() {
    SK.baslik('Ayarlar');
    ic.replaceChildren(SK.sayfaBasi('Ayarlar', 'Hesap bilgileriniz ve görünüm tercihleri.'));
    const kap = h('div', { class: 'yigin' }); ic.append(kap);
    SK.yukle(kap, () => ozetAl(false), (o) => {
      const u = o.user || {};
      /* profil */
      const pk = SK.kutu('Profil');
      const ad = h('input', { id: 'ay-ad', type: 'text', maxlength: '80', required: true, autocomplete: 'name' }); ad.value = u.name || '';
      const ileti = h('div', { class: 'form-ileti', role: 'alert' });
      const kaydet = h('button', { type: 'submit', class: 'dugme ana' }, 'Adı kaydet');
      pk.govde.append(h('form', { class: 'form dar', onsubmit: async e => {
        e.preventDefault(); ileti.textContent = ''; ileti.className = 'form-ileti';
        const yeni = ad.value.trim();
        if (!yeni) { ad.focus(); return; }
        kaydet.disabled = true; kaydet.classList.add('mesgul');
        try { await api('/api/panel/profil', { method: 'PUT', body: { name: yeni } }); u.name = yeni; SK.kimlik(yeni, u.email); SK.bildir('Adınız kaydedildi'); }
        catch (x) { if (x.status !== 401) { ileti.textContent = x.status === 404 || x.status === 405 ? 'Ad değişikliği şu an kapalı. Destek talebi açarak değiştirebilirsiniz.' : x.message; ileti.classList.add('kotu'); } }
        kaydet.disabled = false; kaydet.classList.remove('mesgul');
      } }, h('div', { class: 'alan' }, h('label', { for: 'ay-ad' }, 'Ad soyad'), ad), h('div', { class: 'dugme-sira' }, kaydet), ileti),
        SK.tanim([['E-posta', h('span', null, u.email, ' ', u.verified ? SK.rozet('Doğrulandı', 'iyi') : SK.rozet('Doğrulanmadı', 'uyari'))], ['Hesap türü', u.kind === 'kurumsal' ? 'Kurumsal' : 'Bireysel'],
          ['Üyelik tarihi', u.created_at ? SK.tarih(u.created_at) : null], ['Son giriş', u.last_login ? SK.zaman(u.last_login, true) : null]]));

      /* görünüm */
      const gk = SK.kutu('Görünüm');
      gk.govde.append(h('div', { class: 'ayar-satir' }, h('div', null, h('b', null, 'Tema'), h('p', { class: 'soluk' }, 'Skyrex sitelerinin tümünde bu tarayıcı için geçerlidir.')),
        SK.secici([['auto', 'Sistem'], ['light', 'Açık'], ['dark', 'Koyu']], SK.tema.tercih(), v => SK.tema.sec(v), 'Tema')),
        h('div', { class: 'ayar-satir' }, h('div', null, h('b', null, 'Dil'), h('p', { class: 'soluk' }, 'Skyrex Hesap şimdilik yalnız Türkçe.')), h('span', { class: 'rozet' }, 'Türkçe')));

      /* oturum */
      const ok = SK.kutu('Oturum ve hesap');
      const cik = SK.dugme('Çıkış yap', { class: 'dugme', onclick: SK.cikis }, 'cikis');
      ok.govde.append(h('div', { class: 'ayar-satir' }, h('div', null, h('b', null, 'Bu tarayıcıdan çıkış'), h('p', { class: 'soluk' }, 'Diğer cihazlardaki oturumlar açık kalır; onları Güvenlik bölümünden kapatabilirsiniz.')), cik),
        h('div', { class: 'ayar-satir' }, h('div', null, h('b', null, 'Hesabı kapatma'), h('p', { class: 'soluk' }, 'Kapatma isteği destek ekibine iletilir; etkin aboneliğiniz varsa önce iptal edilir, verileriniz yasal saklama süreleri dışında silinir.')),
          h('a', { class: 'dugme tehlike-c', href: KOK + '/destek/yeni?konu=kapat' }, 'Kapatma talebi oluştur')));
      kap.append(pk, gk, ok);
    });
  }

  function bulunamadi() {
    SK.baslik('Sayfa bulunamadı');
    ic.replaceChildren(SK.bos('Bu sayfa yok', 'Aradığınız bölüm taşınmış ya da hiç var olmamış olabilir.', h('a', { class: 'dugme ana', href: KOK }, 'Genel bakışa dön')));
  }

  function ciz(p) {
    delete ic.dataset.urun;
    ic._j = (ic._j || 0) + 1;   // süren yüklemeleri geçersiz kıl
    const b = p[0] || 'genel';
    if (b === 'genel') genel();
    else if (b === 'urun') urun(p[1] || '');
    else if (b === 'kullanim') kullanim();
    else if (b === 'guvenlik') guvenlik();
    else if (b === 'indirmeler') indirmeler();
    else if (b === 'uyelik') uyelik();
    else if (b === 'destek') destek(p[1] || '');
    else if (b === 'ayarlar') ayarlar();
    else bulunamadi();
  }

  SK.kabuk();
  const yerTut = v => (v && !/^\{\{/.test(v) ? v : '');
  SK.kimlik(yerTut(document.body.dataset.name), yerTut(document.body.dataset.email));
  if (document.body.dataset.role === 'yonetici') { const y = $('#yan-yonetim'); if (y) y.hidden = false; }
  git = SK.yonlendirici(KOK, ciz);
  ozetAl(false).catch(() => { /* kimlik satırı boş kalır; bölüm kendi hatasını gösterir */ });
})();
