/* Skyrex Hesap — Yönetim paneli (/yonetim ve altı; yalnız role='yonetici'). ortak.js (SK) ve grafik.js (Grafik) üzerine kurulur.
   Veri: /api/yonetim/*. Yıkıcı işlemler onay penceresiyle yapılır; her işlem sonunda bildirim gösterilir. */
'use strict';
(function () {
  const { h, $, $$, api } = SK;
  const KOK = '/yonetim';
  const PANEL = 'Skyrex Yönetim';
  const ic = $('#ic');
  const URUNLER = ['hz', 'hp', 'gt', 'mt'];
  let git = null;
  let PAKET = null;   // /api/yonetim/paketler

  const paketAl = async (taze) => { if (!PAKET || taze) { const r = await api('/api/yonetim/paketler'); PAKET = r.plans || r.paketler || []; PAKET._sayim = r.aboneler || r.counts || {}; } return PAKET; };
  const renk = k => 'var(--' + (URUNLER.includes(k) ? k : 'vurgu') + ')';
  const durumRozet = d => SK.rozet((SK.HESAP_DURUM[d] || [d || '–', ''])[0], (SK.HESAP_DURUM[d] || ['', ''])[1]);
  const turAd = k => (k === 'kurumsal' ? 'Kurumsal' : 'Bireysel');
  const KAYNAK = { abonelik: 'Abonelik', hediye: 'Hediye', ucretsiz: 'Ücretsiz' };
  const DONEM = { aylik: 'Aylık', yillik: 'Yıllık' };
  const onaySayi = n => { const e = $('#onay-sayi'); if (!e) return; e.hidden = !(n > 0); e.textContent = n > 99 ? '99+' : String(n || ''); if (n > 0) e.setAttribute('aria-label', n + ' bekleyen onay'); };
  function sorguOku() { return Object.fromEntries(new URLSearchParams(location.search)); }
  function sorguYaz(o) { history.replaceState(null, '', location.pathname + SK.sorgu(o)); }
  function gecikmeli(fn, ms) { let t = 0; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms || 280); }; }
  function kaynakRozetleri(kaynaklar) {
    if (!kaynaklar || !kaynaklar.length) return null;
    const NEDEN = { hazir_degil: 'bağlantı hazır değil', hata: 'ulaşılamadı', zaman_asimi: 'zaman aşımı', bayat: 'eski veri' };
    return h('ul', { class: 'kaynak-sira', 'aria-label': 'Veri kaynakları' }, kaynaklar.map(k => h('li', { class: k.bagli ? 'iyi' : 'yok', data: { urun: k.urun } },
      h('i'), h('b', null, SK.urunAd(k.urun)), h('span', null, k.bagli ? (k.bayat ? 'eski veri' : 'bağlı') : (NEDEN[k.neden] || k.neden || 'bağlı değil')))));
  }
  const urunEtiket = k => (k ? h('span', { class: 'urun-etiket', data: { urun: k } }, SK.urunAd(k)) : null);

  /* ================= GENEL ================= */
  function genel() {
    SK.baslik('Genel', PANEL);
    SK.yukle(ic, () => api('/api/yonetim/ozet'), (o) => {
      const s = o.sayilar || {}, seri = o.seri || { gun: [], diziler: [] };
      onaySayi(s.onay_bekleyen || 0);
      const dz = k => ((seri.diziler || []).find(z => z.k === k) || {}).veri || null;
      const son = (v, n) => (v ? v.slice(-n) : null);
      ic.append(SK.sayfaBasi('Genel durum', 'Dört ürün, tek hesap sistemi. Rakamlar şu anki durumu, grafikler son 90 günü gösterir.',
        s.onay_bekleyen ? h('a', { class: 'dugme ana', href: KOK + '/onaylar' }, SK.sayi(s.onay_bekleyen) + ' onay bekliyor') : null));
      ic.append(h('div', { class: 'izgara dort' },
        SK.sayac('Hesap', s.hesap, { alt: SK.sayi(s.aktif) + ' aktif, ' + SK.sayi(s.bekleyen) + ' bekliyor', seri: son(dz('kayit'), 30) }),
        SK.sayac('Ücretli abone', s.abone, { alt: 'Aylık gelir ' + SK.para(s.aylik_gelir), renk: 'var(--iyi)' }),
        SK.sayac('Son 24 saatte giriş', s.giris_24s, { alt: SK.sayi(s.hatali_giris_24s) + ' başarısız deneme', seri: son(dz('giris'), 30), sinif: s.hatali_giris_24s > s.giris_24s ? 'uyari' : '' }),
        SK.sayac('30 günde indirme', s.indirme_30g, { alt: SK.sayi(s.oturum) + ' açık oturum', seri: son(dz('indirme'), 30), renk: 'var(--mt)' })));
      ic.append(h('ul', { class: 'ozet-sira' },
        h('li', null, h('a', { href: KOK + '/hesaplar?tur=kurumsal' }, h('b', null, SK.sayi(s.kurumsal)), ' kurumsal hesap')),
        h('li', null, h('a', { href: KOK + '/hesaplar?durum=ASKIDA' }, h('b', null, SK.sayi(s.askida)), ' askıda')),
        h('li', null, h('a', { href: KOK + '/hesaplar?durum=BEKLIYOR' }, h('b', null, SK.sayi(s.bekleyen)), ' e-posta doğrulaması bekliyor')),
        h('li', null, h('a', { href: KOK + '/kayitlar?tur=giris_hatali' }, h('b', null, SK.sayi(s.hatali_giris_24s)), ' başarısız giriş (24 sa)'))));

      /* 90 günlük grafik + paket dağılımı */
      let aralik = 90;
      const gk = SK.kutu('Hesap hareketleri', { alt: 'Diziyi gizlemek için adına tıklayın', arac: SK.secici([[30, '30 gün'], [90, '90 gün']], aralik, v => { aralik = Number(v); grCiz(); }, 'Aralık') });
      const gr = h('div'); gk.govde.append(gr);
      const RENK = { kayit: 'var(--d2)', giris: 'var(--vurgu)', giris_hatali: 'var(--kotu)', indirme: 'var(--mt)', urun_giris: 'var(--d3)' };
      const grCiz = () => {
        const n = Math.min(aralik, (seri.gun || []).length);
        Grafik.cizgi(gr, { baslik: 'Hesap hareketleri, son ' + n + ' gün', etiketler: (seri.gun || []).slice(-n), alan: false, yukseklik: 280,
          diziler: (seri.diziler || []).map(z => ({ ad: z.ad || SK.olayAd(z.k), veri: (z.veri || []).slice(-n), renk: RENK[z.k] })) });
      };
      const pk = SK.kutu('Paket dağılımı', { arac: h('a', { href: KOK + '/paketler' }, 'Paketler') });
      const pg = h('div'); pk.govde.append(pg);
      const PR = ['var(--cizgi2)', 'var(--d1)', 'var(--d2)', 'var(--d4)', 'var(--d3)', 'var(--d5)'];
      Grafik.dilim(pg, (o.paket_dagilim || []).map((x, i) => ({ ad: x.name || x.key, deger: x.adet, renk: PR[i % PR.length] })), { baslik: 'Paket dağılımı', orta: 'hesap' });
      ic.append(h('div', { class: 'izgara iki-bir' }, gk, pk));
      grCiz();

      /* ürünler */
      const us = h('section', { class: 'serit', 'aria-label': 'Ürünler' });
      (o.urunler || []).forEach(x => {
        const yakinda = !x.bagli;
        const kart = h('article', { class: 'urun-kart ' + (yakinda ? 'yakinda' : x.bayat ? 'bayat' : 'bagli'), data: { urun: x.k } });
        kart.append(h('header', null, h('h2', null, x.ad || SK.urunAd(x.k)),
          SK.rozet(yakinda ? 'Bağlı değil' : x.bayat ? 'Eski veri' : 'Bağlı', yakinda ? '' : x.bayat ? 'uyari' : 'iyi'), h('p', { class: 'alt' }, SK.URUN_TANIM[x.k] || '')));
        const orta = h('div', { class: 'urun-orta' });
        if (yakinda) orta.append(h('p', { class: 'urun-not' }, 'Bu ürün yönetim verisi göndermiyor. Bağlayıcı açıldığında üye ve kullanım sayıları burada görünür.'));
        else {
          orta.append(h('dl', { class: 'urun-sayac' },
            h('div', null, h('dt', null, 'Üye'), h('dd', null, SK.kisa(x.uye))), h('div', null, h('dt', null, '24 sa etkin'), h('dd', null, SK.kisa(x.aktif_24s))),
            h('div', null, h('dt', null, 'Bekleyen'), h('dd', { class: x.bekleyen ? 'uyari-m' : null }, SK.kisa(x.bekleyen || 0)))));
          const z = x.seri && (x.seri.diziler || [])[0];
          if (z) { const cz = h('div', { class: 'urun-ciz' }); Grafik.kivilcim(cz, (z.veri || []).slice(-30), { renk: renk(x.k), w: 260, h: 40, etiket: z.ad + ' (30 gün)' }); orta.append(cz, h('p', { class: 'urun-ciz-ad' }, z.ad + ', son 30 gün')); }
          const sy = (x.sayaclar || []).slice(0, 3);
          if (sy.length) orta.append(h('ul', { class: 'urun-ek' }, sy.map(c => h('li', null, h('span', null, c.ad), h('b', { title: SK.sayi(c.deger) }, typeof c.deger === 'number' ? SK.kisa(c.deger) : String(c.deger))))));
        }
        kart.append(orta, h('footer', null, h('div', { class: 'urun-d' }, h('a', { class: 'bag-ok', href: KOK + '/firmalar?urun=' + x.k }, 'Firmalar'), h('a', { class: 'bag-ok', href: KOK + '/kayitlar?kaynak=' + x.k }, 'Kayıtlar'))));
        us.append(kart);
      });
      ic.append(us);

      const ak = SK.kutu('Son olaylar', { arac: h('a', { href: KOK + '/kayitlar' }, 'Tüm kayıtlar') });
      ak.govde.append(SK.akis(o.son_olaylar, { eposta: true, bos: 'Hesap hareketleri burada listelenir.' }));
      ak.classList.add('akis-genis');
      ic.append(ak);
    });
  }

  /* ================= HESAPLAR ================= */
  function hesaplar() {
    SK.baslik('Hesaplar', PANEL);
    const q = sorguOku();
    const d = { ara: q.ara || '', tur: q.tur || '', durum: q.durum || '', paket: q.paket || '', rol: q.rol || '', sirala: q.sirala || '', sayfa: Number(q.sayfa) || 1, adet: 25 };
    const sonuc = h('div');
    const kutu = SK.kutu(null, { dolgusuz: true });
    const yenile = (ilkSayfa) => { if (ilkSayfa) d.sayfa = 1; sorguYaz(Object.assign({}, d, { adet: null, sayfa: d.sayfa > 1 ? d.sayfa : null })); yukle(); };
    const sec = (etiket, alan, sece) => { const s = h('select', { 'aria-label': etiket, onchange: e => { d[alan] = e.target.value; yenile(true); } }, sece.map(([v, a]) => h('option', { value: v }, a))); s.value = d[alan]; return s; };
    const ara = h('input', { type: 'search', placeholder: 'Ad, e-posta ya da şirket ara', 'aria-label': 'Hesap ara', value: d.ara, oninput: gecikmeli(e => { d.ara = e.target.value.trim(); yenile(true); }) });
    const paketS = sec('Paket', 'paket', [['', 'Tüm paketler']]);
    paketAl(false).then(pl => { paketS.append(...pl.map(p => h('option', { value: p.key }, p.name))); paketS.value = d.paket; }).catch(() => { /* süzgeç boş kalır */ });
    const toplamY = h('span', { class: 'soluk' });
    kutu.govde.append(h('div', { class: 'suzgec' }, h('label', { class: 'ara-kutu' }, SK.ikon('ara'), ara),
      sec('Hesap türü', 'tur', [['', 'Tüm türler'], ['bireysel', 'Bireysel'], ['kurumsal', 'Kurumsal']]),
      sec('Durum', 'durum', [['', 'Tüm durumlar'], ['AKTIF', 'Aktif'], ['BEKLIYOR', 'Onay bekliyor'], ['ASKIDA', 'Askıda']]), paketS,
      sec('Rol', 'rol', [['', 'Tüm roller'], ['uye', 'Üye'], ['yonetici', 'Yönetici']]),
      sec('Sıralama', 'sirala', [['', 'En yeni kayıt'], ['eski', 'En eski kayıt'], ['son_giris', 'Son giriş'], ['ad', 'Ada göre'], ['email', 'E-postaya göre']])), sonuc);
    ic.replaceChildren(SK.sayfaBasi('Hesaplar', 'Bireysel ve kurumsal tüm Skyrex hesapları.', toplamY), kutu);
    const yukle = () => SK.yukle(sonuc, () => api('/api/yonetim/hesaplar' + SK.sorgu(d)), (r) => {
      toplamY.textContent = SK.sayi(r.toplam || 0) + ' hesap';
      sonuc.append(SK.tablo({ baslik: 'Hesaplar', bosBaslik: 'Bu süzgeçle hesap bulunamadı', bos: 'Aramayı ya da süzgeçleri değiştirin.', satirlar: r.hesaplar || [], tikla: x => git(KOK + '/hesaplar/' + x.id), sutunlar: [
        { b: 'Hesap', d: x => h('span', { class: 'kisi-h2' }, h('span', { class: 'kisi-h', 'aria-hidden': 'true' }, SK.basHarf(x.name || x.email)), h('span', null, h('a', { href: KOK + '/hesaplar/' + x.id }, x.name || '(adsız)'), h('small', null, x.email))) },
        { b: 'Tür', d: x => [turAd(x.kind), x.company ? h('small', { class: 'blok' }, x.company) : null], sinif: 'dar-gizle' },
        { b: 'Durum', d: x => [durumRozet(x.status), x.role === 'yonetici' ? [' ', SK.rozet('Yönetici', 'bilgi')] : null] },
        { b: 'Paket', d: x => (x.paket ? [h('b', null, x.paket.name || x.paket.key), x.paket.kaynak && x.paket.kaynak !== 'ucretsiz' ? h('small', { class: 'blok' }, KAYNAK[x.paket.kaynak] || x.paket.kaynak) : null] : null) },
        { b: 'Oturum', d: x => SK.sayi(x.oturum || 0), sinif: 'sayi dar-gizle' }, { b: 'İndirme', d: x => SK.sayi(x.indirme || 0), sinif: 'sayi dar-gizle' },
        { b: 'Kayıt', d: x => SK.tarihKisa(x.created_at), sinif: 'tek dar-gizle' }, { b: 'Son giriş', d: x => (x.last_login ? SK.zaman(x.last_login) : null), sinif: 'tek' },
      ] }), SK.sayfalama(d.sayfa, d.adet, r.toplam || 0, s => { d.sayfa = s; yenile(false); }));
    }, 'tablo');
    yukle();
  }

  /* ================= HESAP AYRINTISI ================= */
  function hesap(id) {
    if (!/^\d+$/.test(id)) return bulunamadi();
    SK.baslik('Hesap', PANEL);
    const kap = h('div', { class: 'yigin' });
    ic.replaceChildren(h('a', { class: 'geri-bag', href: KOK + '/hesaplar' }, SK.ikon('geri'), 'Hesaplar'), kap);
    const yol = '/api/yonetim/hesaplar/' + id;
    const yukle = () => SK.yukle(kap, () => api(yol), ciz);
    /** İşlemi yapar, bildirir, sayfayı yeniler. */
    const islem = async (dugme, is, ileti) => SK.mesgul(dugme, async () => { await is(); SK.bildir(ileti); await yukle(); });

    function ciz(r) {
      const u = r.user || {}, p = r.paket || {}, sub = r.subscription;
      SK.baslik(u.name || u.email || 'Hesap', PANEL);
      const kendisi = !!u.email && String(document.body.dataset.email || '').toLowerCase() === String(u.email).toLowerCase();

      /* başlık */
      const duzenle = SK.dugme('Düzenle', { class: 'dugme', onclick: async () => {
        const v = await SK.pencere({ baslik: 'Hesabı düzenle', onay: 'Değişiklikleri kaydet', alanlar: [
          { k: 'name', etiket: 'Ad soyad', deger: u.name, en: '80', gerekli: true },
          { k: 'kind', etiket: 'Hesap türü', tur: 'select', secenekler: [['bireysel', 'Bireysel'], ['kurumsal', 'Kurumsal']], deger: u.kind || 'bireysel' },
          { k: 'role', etiket: 'Rol', tur: 'select', secenekler: [['uye', 'Üye'], ['yonetici', 'Yönetici']], deger: u.role || 'uye', ipucu: 'Yönetici bu panele tam erişir. Son yönetici düşürülemez; kendi rolünüzü düşüremezsiniz.' },
        ] });
        if (!v) return;
        const degisen = {};
        ['name', 'kind', 'role'].forEach(k => { if (v[k] !== (u[k] || (k === 'kind' ? 'bireysel' : k === 'role' ? 'uye' : ''))) degisen[k] = v[k]; });
        if (!Object.keys(degisen).length) { SK.bildir('Değişiklik yok'); return; }
        if (degisen.role === 'yonetici' && !await SK.onayla({ baslik: 'Yönetici yetkisi verilsin mi?', metin: (u.email || 'Bu hesap') + ' tüm hesapları, paketleri ve kayıtları yönetebilecek.', onay: 'Yönetici yap', tehlike: true })) return;
        islem(duzenle, () => api(yol, { method: 'PUT', body: degisen }), 'Hesap güncellendi');
      } });
      const aski = u.status === 'ASKIDA'
        ? SK.dugme('Askıyı kaldır', { class: 'dugme', onclick: () => islem(aski, () => api(yol, { method: 'PUT', body: { status: 'AKTIF' } }), 'Hesap yeniden etkin') })
        : SK.dugme('Askıya al', { class: 'dugme tehlike-c', onclick: async () => {
          if (!await SK.onayla({ baslik: 'Hesap askıya alınsın mı?', metin: (u.email || 'Bu hesap') + ' hiçbir ürüne giriş yapamaz; açık oturumları kapanır. Veriler silinmez, askıyı istediğiniz zaman kaldırabilirsiniz.', onay: 'Askıya al', tehlike: true })) return;
          islem(aski, () => api(yol, { method: 'PUT', body: { status: 'ASKIDA' } }), 'Hesap askıya alındı');
        } });
      kap.append(h('header', { class: 'sayfa-b hesap-b' },
        h('div', { class: 'kisi-buyuk' }, h('span', { class: 'kisi-h buyuk', 'aria-hidden': 'true' }, SK.basHarf(u.name || u.email)),
          h('div', null, h('h1', null, u.name || '(adsız)'), h('p', { class: 'alt' }, u.email), h('p', { class: 'rozet-sira' }, durumRozet(u.status), SK.rozet(turAd(u.kind)), u.role === 'yonetici' ? SK.rozet('Yönetici', 'bilgi') : null, SK.rozet((p.name || 'Ücretsiz') + ' paketi', p.kaynak && p.kaynak !== 'ucretsiz' ? 'vurgu' : '')))),
        h('div', { class: 'sayfa-arac' }, duzenle, kendisi ? null : aski)));

      /* profil + paket */
      const pk = SK.kutu('Profil');
      pk.govde.append(SK.tanim([
        ['Hesap no', '#' + u.id], ['E-posta', u.email], ['Doğrulama', u.verified || u.verified_at ? SK.rozet('Doğrulandı', 'iyi') : SK.rozet('Doğrulanmadı', 'uyari')],
        ['Şirket', u.company || (r.billing || {}).company || null], ['Kayıt', SK.tarihSaat(u.created_at)], ['Son giriş', u.last_login ? SK.zaman(u.last_login, true) : null],
      ]));
      const not = h('textarea', { id: 'hs-not', rows: '3', maxlength: '2000', placeholder: 'Yalnız yöneticiler görür' }); not.value = u.note || '';
      const notD = SK.dugme('Notu kaydet', { class: 'dugme kucuk', onclick: () => SK.mesgul(notD, async () => { await api(yol, { method: 'PUT', body: { note: not.value.trim() } }); u.note = not.value.trim(); SK.bildir('Not kaydedildi'); }) });
      pk.govde.append(h('div', { class: 'alan' }, h('label', { for: 'hs-not' }, 'Yönetici notu'), not), h('div', { class: 'dugme-sira' }, notD));

      const ak = SK.kutu('Paket ve abonelik');
      ak.govde.append(SK.tanim([
        ['Geçerli paket', h('b', null, p.name || 'Ücretsiz')], ['Kaynak', KAYNAK[p.kaynak] || p.kaynak], ['Bitiş', p.bitis ? SK.tarih(p.bitis) : null],
        sub ? ['Abonelik', h('span', null, ((PAKET || []).find(x => x.key === sub.plan) || {}).name || sub.plan, ', ', DONEM[sub.period] || sub.period, ' ', SK.rozet((SK.ABONE[sub.status] || [sub.status, ''])[0], (SK.ABONE[sub.status] || ['', ''])[1]))] : ['Abonelik', 'Yok'],
        sub && sub.started_at ? ['Başlangıç', SK.tarih(sub.started_at)] : null, sub && sub.period_end ? ['Dönem sonu', SK.tarih(sub.period_end)] : null,
        sub && sub.next_plan ? ['Dönem sonunda', sub.next_plan] : null,
      ]));
      const hediyeD = SK.dugme('Hediye paket ver', { class: 'dugme kucuk ana', onclick: async () => {
        let pl = [];
        try { pl = (await paketAl(false)).filter(x => x.monthly > 0 && x.active !== false); } catch (e) { SK.bildir(e.message, 'kotu'); return; }
        if (!pl.length) { SK.bildir('Tanımlı ücretli paket yok', 'kotu'); return; }
        const v = await SK.pencere({ baslik: 'Hediye paket ver', metin: (u.email || 'Hesap') + ' seçtiğiniz süre boyunca bu paketin haklarını ücretsiz kullanır.', onay: 'Paketi tanımla', alanlar: [
          { k: 'plan', etiket: 'Paket', tur: 'select', secenekler: pl.map(x => [x.key, x.name]) },
          { k: 'gun', etiket: 'Süre (gün)', tur: 'number', deger: 30, min: '1', max: '3650', adim: '1', gerekli: true },
          { k: 'neden', etiket: 'Neden', deger: '', en: '200', ipucu: 'Kayıtlarda görünür; örnek: deneme, iş ortağı, telafi.' },
        ] });
        if (!v) return;
        const gun = parseInt(v.gun, 10);
        if (!(gun >= 1 && gun <= 3650)) { SK.bildir('Süre 1 ile 3650 gün arasında olmalı', 'kotu'); return; }
        islem(hediyeD, () => api(yol + '/hediye', { method: 'POST', body: { plan: v.plan, gun, neden: v.neden } }), 'Hediye paket tanımlandı');
      } });
      const grants = r.grants || [];
      ak.govde.append(h('h3', null, 'Hediye paketler'), grants.length ? h('ul', { class: 'oge-liste' }, grants.map(g => {
        const sil = SK.dugme('Kaldır', { class: 'dugme kucuk tehlike-c', 'aria-label': 'Hediye paketi kaldır', onclick: async () => {
          if (!await SK.onayla({ baslik: 'Hediye paket kaldırılsın mı?', metin: 'Hesap, varsa aboneliğindeki pakete ya da Ücretsiz pakete döner.', onay: 'Hediyeyi kaldır', tehlike: true })) return;
          islem(sil, () => api(yol + '/hediye/' + encodeURIComponent(g.id), { method: 'DELETE' }), 'Hediye paket kaldırıldı');
        } });
        return h('li', null, h('div', null, h('b', null, ((PAKET || []).find(x => x.key === g.plan) || {}).name || g.plan), h('small', null, SK.tarih(g.until) + ' tarihine kadar' + (g.reason ? ', ' + g.reason : ''))), sil);
      })) : h('p', { class: 'soluk' }, 'Tanımlı hediye paket yok.'), h('div', { class: 'dugme-sira' }, hediyeD));
      if (r.billing) {
        const b = r.billing;
        ak.govde.append(h('h3', null, 'Fatura bilgileri'), SK.tanim([['Ad soyad', [b.name, b.surname].filter(Boolean).join(' ')], ['Telefon', b.gsm], ['Kimlik / vergi no', b.identity_mask], ['Adres', [b.address, b.city].filter(Boolean).join(', ')], b.company ? ['Şirket', b.company + (b.tax_office ? ' (' + b.tax_office + ')' : '')] : null]));
      }
      kap.append(h('div', { class: 'izgara iki' }, pk, ak));

      /* ürün özetleri */
      if ((r.urunler || []).length) {
        const us = h('section', { class: 'serit', 'aria-label': 'Ürün özetleri' });
        r.urunler.forEach(x => {
          const yok = !x.bagli;
          const kart = h('article', { class: 'urun-kart ' + (yok ? (x.neden === 'hazir_degil' ? 'yakinda' : 'yok') : x.bayat ? 'bayat' : 'bagli'), data: { urun: x.k } });
          kart.append(h('header', null, h('h2', null, x.ad || SK.urunAd(x.k)), SK.rozet(yok ? (x.neden === 'hazir_degil' ? 'Veri yok' : 'Kullanmıyor') : x.bayat ? 'Eski veri' : 'Bağlı', yok ? '' : x.bayat ? 'uyari' : 'iyi'), h('p', { class: 'alt' }, x.hak_metin || '')));
          const orta = h('div', { class: 'urun-orta' });
          if (yok) orta.append(h('p', { class: 'urun-not' }, x.neden === 'hazir_degil' ? 'Bu ürün henüz kullanım verisi göndermiyor.' : 'Bu hesap ürünü henüz kullanmadı.'));
          else {
            if (x.kota) { const hk = h('div'); Grafik.halka(hk, { deger: x.kota.kullanilan, sinir: x.kota.sinir, etiket: x.kota.ad, boyut: 64, renk: renk(x.k) }); orta.append(h('div', { class: 'urun-kota' }, hk, h('p', { class: 'kota-m' }, h('b', null, SK.kisa(x.kota.kullanilan)), x.kota.sinir > 0 ? ' / ' + SK.kisa(x.kota.sinir) : '', h('small', null, x.kota.ad || 'Kota')))); }
            const sy = (x.sayaclar || []).slice(0, 3);
            if (sy.length) orta.append(h('dl', { class: 'urun-sayac' }, sy.map(c => h('div', null, h('dt', null, c.ad), h('dd', null, typeof c.deger === 'number' ? SK.kisa(c.deger) : String(c.deger))))));
            if (x.son_gorulme) orta.append(h('p', { class: 'urun-not' }, 'Son görülme: ', SK.zaman(x.son_gorulme)));
          }
          kart.append(orta);
          us.append(kart);
        });
        kap.append(us);
      }

      /* etkinlik grafiği */
      const seri = r.seri || { gun: [], diziler: [] };
      const say = (seri.diziler || []).filter(z => !String(z.k).includes('.'));
      if ((seri.gun || []).length) {
        const gk = SK.kutu('Son 30 gün', { alt: 'Bu hesabın giriş ve indirmeleri' });
        const gr = h('div'); gk.govde.append(gr);
        Grafik.cubuk(gr, { baslik: 'Hesabın son 30 günü', etiketler: seri.gun, yukseklik: 200, diziler: (say.length ? say : seri.diziler).map((z, i) => ({ ad: z.ad, veri: z.veri, renk: ['var(--vurgu)', 'var(--d3)', 'var(--d4)', 'var(--d2)'][i % 4] })), bos: 'Son 30 günde etkinlik yok' });
        kap.append(gk);
      }

      /* oturumlar */
      const ok = SK.kutu('Oturumlar', { dolgusuz: true, arac: (function () {
        const b = SK.dugme('Tüm oturumları kapat', { class: 'dugme kucuk tehlike-c', disabled: !(r.sessions || []).length, onclick: async () => {
          if (!await SK.onayla({ baslik: 'Tüm oturumlar kapatılsın mı?', metin: (u.email || 'Hesap') + ' tüm cihazlarda ve uygulamalarda yeniden giriş yapmak zorunda kalır.', onay: 'Oturumları kapat', tehlike: true })) return;
          islem(b, () => api(yol + '/oturum-kapat', { method: 'POST' }), 'Oturumlar kapatıldı');
        } });
        return b;
      })() });
      ok.govde.append(SK.tablo({ baslik: 'Oturumlar', bosBaslik: 'Açık oturum yok', satirlar: r.sessions || [], sutunlar: [
        { b: 'Cihaz', d: s => [s.device || (s.kind === 'web' ? 'Tarayıcı' : 'Uygulama'), s.app_version ? h('small', null, ' v' + s.app_version) : null] },
        { b: 'Tür', d: s => (s.kind === 'web' ? 'Web' : s.kind === 'sso' ? 'Ortak oturum' : (s.app_ad || s.app || s.kind)), sinif: 'dar-gizle' },
        { b: 'IP', d: s => s.ip, sinif: 'tek' }, { b: 'Açılış', d: s => (s.created_at ? SK.tarihSaat(s.created_at) : null), sinif: 'tek dar-gizle' }, { b: 'Son görülme', d: s => SK.zaman(s.last_seen), sinif: 'tek' },
      ] }));
      kap.append(ok);

      /* kayıtlar + indirmeler */
      const kk = SK.kutu('Kayıtlar', { alt: 'Son 100 olay', dolgusuz: true, arac: h('a', { href: KOK + '/kayitlar?ara=' + encodeURIComponent(u.email || '') }, 'Tüm kayıtlarda ara') });
      kk.govde.append(SK.tablo({ baslik: 'Hesap kayıtları', bosBaslik: 'Kayıt yok', satirlar: r.kayitlar || [], sutunlar: [
        { b: 'Zaman', d: e => SK.zaman(e.at, true), sinif: 'tek' },
        { b: 'Olay', d: e => [SK.olayRozet(e.kind), e.product ? [' ', h('span', { class: 'urun-etiket', data: { urun: e.product } }, SK.urunAd(e.product))] : null] },
        { b: 'Cihaz ve IP', d: e => (e.device || e.ip ? h('span', null, e.device || '–', e.ip ? h('small', { class: 'blok tek' }, e.ip) : null) : null) },
        { b: 'Ayrıntı', d: e => SK.ayrinti(e.detail), sinif: 'ayr dar-gizle' },
      ] }));
      kk.classList.add('kaydir');
      const ik = SK.kutu('İndirmeler', { alt: 'Son 50', dolgusuz: true });
      ik.govde.append(SK.tablo({ baslik: 'Hesabın indirmeleri', bosBaslik: 'İndirme yok', satirlar: r.indirmeler || [], sutunlar: [
        { b: 'Zaman', d: x => SK.zaman(x.at, true), sinif: 'tek' }, { b: 'Uygulama', d: x => h('span', null, h('b', null, x.ad || x.app), h('small', { class: 'blok tek' }, [x.version ? 'Sürüm ' + x.version : '', x.ip].filter(Boolean).join(', '))) },
      ] }));
      ik.classList.add('kaydir');
      kap.append(h('div', { class: 'izgara iki-bir' }, kk, ik));

      /* postalar + silme */
      const sifD = SK.dugme('Şifre sıfırlama postası gönder', { class: 'dugme', onclick: async () => {
        if (!await SK.onayla({ baslik: 'Sıfırlama postası gönderilsin mi?', metin: (u.email || '') + ' adresine şifre sıfırlama bağlantısı gider. Mevcut şifre, kullanıcı yenisini belirleyene kadar geçerli kalır.', onay: 'Postayı gönder' })) return;
        SK.mesgul(sifD, async () => { await api(yol + '/sifirlama-postasi', { method: 'POST' }); SK.bildir('Sıfırlama postası gönderildi'); });
      } });
      const dogD = SK.dugme('Doğrulama postası gönder', { class: 'dugme', disabled: !!(u.verified || u.verified_at) && u.status !== 'BEKLIYOR', onclick: () => SK.mesgul(dogD, async () => { await api(yol + '/dogrulama-postasi', { method: 'POST' }); SK.bildir('Doğrulama postası gönderildi'); }) });
      const silD = SK.dugme('Hesabı sil', { class: 'dugme tehlike', disabled: u.role === 'yonetici', onclick: async () => {
        const v = await SK.pencere({ baslik: 'Hesap kalıcı olarak silinsin mi?', metin: 'Hesap, oturumları, şifreli kopyaları ve paket bilgileri silinir. Bu işlem geri alınamaz; etkin abonelik varsa önce iptal edin.', onay: 'Hesabı kalıcı olarak sil', tehlike: true, yaz: u.email });
        if (!v) return;
        SK.mesgul(silD, async () => { await api(yol, { method: 'DELETE', body: { email: u.email } }); SK.bildir('Hesap silindi'); git(KOK + '/hesaplar', true); });
      } });
      const tk = SK.kutu('Hesap işlemleri');
      tk.govde.append(h('div', { class: 'ayar-satir' }, h('div', null, h('b', null, 'E-posta gönder'), h('p', { class: 'soluk' }, 'Kullanıcının şifresini siz göremez ve belirleyemezsiniz; yalnız bağlantı gönderilir.')), h('div', { class: 'dugme-sira' }, sifD, dogD)),
        h('div', { class: 'ayar-satir tehlike-satir' }, h('div', null, h('b', null, 'Hesabı sil'), h('p', { class: 'soluk' }, u.role === 'yonetici' ? 'Yönetici hesabı silinemez; önce rolünü Üye yapın.' : 'Onay için hesabın e-posta adresini yazmanız istenir.')), silD));
      kap.append(tk);
    }
    paketAl(false).catch(() => null).then(yukle);
  }

  /* ================= FİRMALAR ================= */
  function firmalar() {
    SK.baslik('Firmalar', PANEL);
    const q = sorguOku();
    const d = { ara: q.ara || '', urun: q.urun || '' };
    const sonuc = h('div'), kaynakY = h('div');
    const ara = h('input', { type: 'search', placeholder: 'Firma ya da yönetici e-postası ara', 'aria-label': 'Firma ara', value: d.ara, oninput: gecikmeli(e => { d.ara = e.target.value.trim(); sorguYaz(d); yukle(); }) });
    const urunS = h('select', { 'aria-label': 'Ürün', onchange: e => { d.urun = e.target.value; sorguYaz(d); yukle(); } }, [['', 'Tüm kaynaklar'], ['skyrex', 'Skyrex Hesap']].concat(URUNLER.map(k => [k, SK.urunAd(k)])).map(([v, a]) => h('option', { value: v }, a)));
    urunS.value = d.urun;
    const kutu = SK.kutu(null, { dolgusuz: true });
    kutu.govde.append(h('div', { class: 'suzgec' }, h('label', { class: 'ara-kutu' }, SK.ikon('ara'), ara), urunS), sonuc);
    ic.replaceChildren(SK.sayfaBasi('Firmalar', 'Skyrex’teki kurumsal hesaplar ile ürünlerin kendi firma ve ekip kayıtları tek listede.'), kaynakY, kutu);
    const FD = { aktif: ['Aktif', 'iyi'], AKTIF: ['Aktif', 'iyi'], bekliyor: ['Bekliyor', 'uyari'], BEKLIYOR: ['Bekliyor', 'uyari'], askida: ['Askıda', 'kotu'], ASKIDA: ['Askıda', 'kotu'], pasif: ['Pasif', ''] };
    const yukle = () => SK.yukle(sonuc, () => api('/api/yonetim/firmalar' + SK.sorgu(d)), (r) => {
      kaynakY.replaceChildren(kaynakRozetleri(r.kaynaklar) || '');
      sonuc.append(SK.tablo({ baslik: 'Firmalar', bosBaslik: 'Firma bulunamadı', bos: d.ara || d.urun ? 'Aramayı ya da ürün süzgecini değiştirin.' : 'Kurumsal hesap açıldığında ya da ürünlerde ekip kurulduğunda burada listelenir.', satirlar: r.firmalar || [], sutunlar: [
        { b: 'Firma', d: x => h('span', null, h('b', null, x.ad || '(adsız)'), x.id != null ? h('small', { class: 'blok', title: String(x.id) }, '#' + (String(x.id).length > 12 ? String(x.id).slice(0, 8) : x.id)) : null) }, { b: 'Kaynak', d: x => urunEtiket(x.urun) },
        { b: 'Tür', d: x => turAd(x.tur), sinif: 'dar-gizle' }, { b: 'Durum', d: x => (x.durum ? SK.rozet((FD[x.durum] || [x.durum, ''])[0], (FD[x.durum] || ['', ''])[1]) : null) },
        { b: 'Kullanıcı', d: x => (x.kullanici == null ? null : SK.sayi(x.kullanici)), sinif: 'sayi' }, { b: 'Paket', d: x => x.paket, sinif: 'dar-gizle' },
        { b: 'Yönetici', d: x => (x.hesap_id ? h('a', { href: KOK + '/hesaplar/' + x.hesap_id }, x.yonetici_email || 'Hesabı aç') : x.yonetici_email) },
        { b: 'Açılış', d: x => (x.olusturma ? SK.tarihKisa(x.olusturma) : null), sinif: 'tek dar-gizle' }, { b: 'Son görülme', d: x => (x.son_gorulme ? SK.zaman(x.son_gorulme) : null), sinif: 'tek' },
      ] }), h('p', { class: 'tablo-alt soluk' }, SK.sayi((r.firmalar || []).length) + ' kayıt'));
    }, 'tablo');
    yukle();
  }

  /* ================= ONAYLAR ================= */
  function onaylar() {
    SK.baslik('Onaylar', PANEL);
    const sonuc = h('div'), kaynakY = h('div');
    const kutu = SK.kutu('Bekleyen kullanıcılar', { dolgusuz: true }); kutu.govde.append(sonuc);
    ic.replaceChildren(SK.sayfaBasi('Onaylar', 'E-postasını doğrulamamış Skyrex üyeleri ve ürünlerde onay bekleyen kullanıcılar.'), kaynakY, kutu);
    const yukle = () => SK.yukle(sonuc, () => api('/api/yonetim/onaylar'), (r) => {
      const liste = r.onaylar || [];
      onaySayi(liste.length);
      kaynakY.replaceChildren(kaynakRozetleri(r.kaynaklar) || '');
      if (!liste.length) { sonuc.append(SK.bos('Bekleyen onay yok', 'Yeni kayıtlar ve ürünlerdeki onay istekleri burada görünür.')); return; }
      const karar = async (x, k, dugme) => {
        const ret = k === 'ret';
        if (ret && !await SK.onayla({ baslik: 'Başvuru reddedilsin mi?', metin: (x.email || 'Bu kullanıcı') + (x.urun === 'skyrex' ? ' için açılmış doğrulanmamış hesap silinir.' : ' ' + SK.urunAd(x.urun) + ' üzerinde reddedilir.'), onay: 'Reddet', tehlike: true })) return;
        SK.mesgul(dugme, async () => { await api('/api/yonetim/onaylar', { method: 'POST', body: { urun: x.urun, id: x.id, karar: k } }); SK.bildir(ret ? 'Başvuru reddedildi' : 'Kullanıcı onaylandı'); yukle(); });
      };
      sonuc.append(SK.tablo({ baslik: 'Bekleyen onaylar', satirlar: liste, sutunlar: [
        { b: 'Kullanıcı', d: x => h('span', null, h('b', null, x.ad || '(adsız)'), h('small', { class: 'blok' }, x.email)) }, { b: 'Kaynak', d: x => urunEtiket(x.urun) },
        { b: 'Başvuru', d: x => SK.zaman(x.at), sinif: 'tek' }, { b: 'Ayrıntı', d: x => x.ayrinti, sinif: 'ayr dar-gizle' },
        { b: '', sinif: 'sag', d: x => { const o = SK.dugme('Onayla', { class: 'dugme kucuk ana', 'aria-label': (x.email || '') + ' onayla', onclick: () => karar(x, 'onay', o) }); const rd = SK.dugme('Reddet', { class: 'dugme kucuk tehlike-c', 'aria-label': (x.email || '') + ' reddet', onclick: () => karar(x, 'ret', rd) }); return h('div', { class: 'dugme-sira sag' }, rd, o); } },
      ] }));
    }, 'tablo');
    yukle();
  }

  /* ================= KAYITLAR ================= */
  function kayitlar() {
    SK.baslik('Kayıtlar', PANEL);
    const q = sorguOku();
    const d = { ara: q.ara || '', tur: q.tur || '', urun: q.urun || '', kaynak: q.kaynak || '', sayfa: Number(q.sayfa) || 1, adet: 50 };
    const sonuc = h('div');
    const yenile = (ilk) => { if (ilk) d.sayfa = 1; sorguYaz(Object.assign({}, d, { adet: null, sayfa: d.sayfa > 1 ? d.sayfa : null })); yukle(); };
    const sec = (etiket, alan, sece) => { const s = h('select', { 'aria-label': etiket, onchange: e => { d[alan] = e.target.value; yenile(true); } }, sece.map(([v, a]) => h('option', { value: v }, a))); s.value = d[alan]; return s; };
    const ara = h('input', { type: 'search', placeholder: 'E-posta, IP ya da ayrıntı ara', 'aria-label': 'Kayıt ara', value: d.ara, oninput: gecikmeli(e => { d.ara = e.target.value.trim(); yenile(true); }) });
    const SUTUN = ['Zaman', 'Kaynak', 'E-posta', 'Olay', 'Ürün', 'IP', 'Cihaz', 'Ayrıntı', 'İşlemi yapan'];
    const satirCsv = e => [SK.csvZaman(e.at), SK.urunAd(e.kaynak || d.kaynak || 'skyrex'), e.email, SK.olayAd(e.kind), SK.urunAd(e.product), e.ip, e.device || e.ua, SK.ayrinti(e.detail), e.actor_email];
    const csvD = SK.dugme('CSV indir', { class: 'dugme', onclick: () => SK.mesgul(csvD, async () => {
      const hepsi = [];
      for (let s = 1; s <= 25; s++) {   // en çok 5.000 satır (sunucu sayfa başına en çok 200 verir)
        const r = await api('/api/yonetim/kayitlar' + SK.sorgu(Object.assign({}, d, { sayfa: s, adet: 200 })));
        hepsi.push(...(r.kayitlar || []));
        if (!(r.kayitlar || []).length || hepsi.length >= (r.toplam || 0)) break;
      }
      if (!hepsi.length) { SK.bildir('Bu süzgeçle dışa aktarılacak kayıt yok', 'kotu'); return; }
      SK.csv('skyrex-kayitlar-' + SK.bugunAd() + '.csv', SUTUN, hepsi.map(satirCsv));
    }) }, 'indir');
    const kutu = SK.kutu(null, { dolgusuz: true });
    const kaynakY = h('div');
    kutu.govde.append(h('div', { class: 'suzgec' }, h('label', { class: 'ara-kutu' }, SK.ikon('ara'), ara),
      sec('Kaynak', 'kaynak', [['', 'Skyrex Hesap']].concat(URUNLER.filter(k => k !== 'mt').map(k => [k, SK.urunAd(k) + ' kayıtları']))),
      sec('Olay türü', 'tur', [['', 'Tüm olaylar']].concat(Object.entries(SK.OLAY).map(([k, v]) => [k, v[0]]))),
      sec('Ürün', 'urun', [['', 'Tüm ürünler']].concat(URUNLER.map(k => [k, SK.urunAd(k)])))), sonuc);
    ic.replaceChildren(SK.sayfaBasi('Kayıtlar', 'Skyrex Hesap ve bağlı ürünlerdeki giriş, işlem ve yönetici kayıtları. Kayıtlar 400 gün saklanır.', csvD), kaynakY, kutu);
    const yukle = () => SK.yukle(sonuc, () => api('/api/yonetim/kayitlar' + SK.sorgu(d)), (r) => {
      kaynakY.replaceChildren(kaynakRozetleri(r.kaynaklar) || '');   // ürün kaynağı seçiliyken bağlı / eski veri / ulaşılamadı durumu
      sonuc.append(SK.tablo({ baslik: 'Kayıtlar', bosBaslik: 'Bu süzgeçle kayıt yok', bos: 'Aramayı ya da süzgeçleri değiştirin.', satirlar: r.kayitlar || [], sutunlar: [
        { b: 'Zaman', d: e => SK.zaman(e.at, true), sinif: 'tek' }, { b: 'Kaynak', d: e => urunEtiket(e.kaynak || d.kaynak || 'skyrex'), sinif: 'dar-gizle' },
        { b: 'Hesap', d: e => (e.user_id ? h('a', { href: KOK + '/hesaplar/' + e.user_id }, e.email || '#' + e.user_id) : e.email) },
        { b: 'Olay', d: e => [SK.olayRozet(e.kind), e.product ? [' ', h('span', { class: 'urun-etiket', data: { urun: e.product } }, SK.urunAd(e.product))] : null] },
        { b: 'IP', d: e => e.ip, sinif: 'tek' }, { b: 'Cihaz', d: e => e.device || (e.ua ? String(e.ua).slice(0, 40) : ''), sinif: 'dar-gizle' },
        { b: 'Ayrıntı', d: e => [SK.ayrinti(e.detail), e.actor_email ? h('small', { class: 'blok' }, 'Yapan: ' + e.actor_email) : null], sinif: 'ayr dar-gizle' },
      ] }), SK.sayfalama(d.sayfa, d.adet, r.toplam || 0, s => { d.sayfa = s; yenile(false); }));
    }, 'tablo');
    yukle();
  }

  /* ================= PAKETLER ================= */
  function paketler() {
    SK.baslik('Paketler', PANEL);
    const kap = h('div');
    ic.replaceChildren(SK.sayfaBasi('Paketler', 'Fiyat, ad ve satış durumu. Fiyat değişikliği yalnız yeni satışlara uygulanır; mevcut aboneler eski fiyatla sürer.'), kap);
    const hak = (k, r) => {
      r = r || {};
      if (k === 'hz') return 'Günde ' + SK.sayi(r.token_gun) + ' token';
      if (k === 'gt') return (r.pilot || 1) + ' pilot';
      if (k === 'hp') return !r.sirket ? 'Erişim yok' : r.kullanici <= 1 ? 'Tek kullanıcı' : r.kullanici + ' kullanıcı';
      return 'Tam erişim';
    };
    const yukle = () => SK.yukle(kap, () => paketAl(true), (pl) => {
      if (!pl.length) { kap.append(SK.bos('Tanımlı paket yok')); return; }
      const sayim = pl._sayim || {};
      kap.append(h('div', { class: 'izgara uc paket-izgara' }, pl.map(p => {
        const ucretsiz = !(p.monthly > 0) && !(p.yearly > 0);
        const duz = SK.dugme('Düzenle', { class: 'dugme kucuk', 'aria-label': p.name + ' paketini düzenle', onclick: async () => {
          const v = await SK.pencere({ baslik: p.name + ' paketini düzenle', onay: 'Paketi kaydet', alanlar: [
            { k: 'name', etiket: 'Paket adı', deger: p.name, en: '40', gerekli: true },
            ucretsiz ? null : { k: 'monthly', etiket: 'Aylık fiyat (₺, KDV dahil)', tur: 'number', deger: p.monthly, min: '0', max: '1000000', adim: '0.01', gerekli: true },
            ucretsiz ? null : { k: 'yearly', etiket: 'Yıllık fiyat (₺, KDV dahil)', tur: 'number', deger: p.yearly, min: '0', max: '1000000', adim: '0.01', gerekli: true, ipucu: 'Yeni fiyat ilk yeni satışta geçerli olur; mevcut abonelerin ödemesi değişmez.' },
            ucretsiz ? null : { k: 'active', etiket: 'Satışta (kapalıysa yeni abonelik alınamaz)', tur: 'checkbox', deger: p.active !== false },
          ].filter(Boolean) });
          if (!v) return;
          const g = {};
          if (v.name && v.name !== p.name) g.name = v.name;
          if (!ucretsiz) {
            const m = Number(String(v.monthly).replace(',', '.')), y = Number(String(v.yearly).replace(',', '.'));
            if (!(m >= 0) || !(y >= 0)) { SK.bildir('Fiyat geçersiz', 'kotu'); return; }
            if (m !== Number(p.monthly)) g.monthly = m;
            if (y !== Number(p.yearly)) g.yearly = y;
            if (v.active !== (p.active !== false)) g.active = v.active;
          }
          if (!Object.keys(g).length) { SK.bildir('Değişiklik yok'); return; }
          if (g.active === false && !await SK.onayla({ baslik: 'Paket satıştan kaldırılsın mı?', metin: p.name + ' için yeni abonelik alınamaz. Mevcut aboneler etkilenmez.', onay: 'Satıştan kaldır', tehlike: true })) return;
          SK.mesgul(duz, async () => { await api('/api/yonetim/paketler/' + encodeURIComponent(p.key), { method: 'PUT', body: g }); SK.bildir(p.name + ' paketi kaydedildi'); yukle(); });
        } });
        const k = SK.kutu(null, { sinif: 'paket-yon' + (p.active === false ? ' kapali' : '') });
        k.govde.append(h('header', null, h('div', null, h('h2', null, p.name), h('p', { class: 'soluk tek' }, p.key)), ucretsiz ? SK.rozet('Ücretsiz') : p.active === false ? SK.rozet('Satışta değil', 'uyari') : SK.rozet('Satışta', 'iyi')),
          ucretsiz ? h('p', { class: 'buyuk-rakam' }, '0 ₺') : h('div', { class: 'fiyat-cift' }, h('p', null, h('b', null, SK.sayi(p.monthly)), ' ₺', h('small', null, 'aylık')), h('p', null, h('b', null, SK.sayi(p.yearly)), ' ₺', h('small', null, 'yıllık'))),
          h('ul', { class: 'hak-liste' }, URUNLER.map(u => h('li', { data: { urun: u } }, h('i'), h('span', null, SK.urunAd(u)), h('b', null, hak(u, (p.rights || {})[u]))))),
          h('footer', null, h('span', { class: 'soluk' }, sayim[p.key] != null ? SK.sayi(sayim[p.key]) + ' abone' : ''), duz));
        return k;
      })));
    }, 'kartlar');
    yukle();
  }

  /* ================= ÖDEMELER ================= */
  function odemeler() {
    SK.baslik('Ödemeler', PANEL);
    const ab = SK.kutu('Abonelikler', { dolgusuz: true }), od = SK.kutu('Ödeme hareketleri', { dolgusuz: true });
    const hd = SK.kutu('Tanımlı hediye paketler', { dolgusuz: true }), olayK = SK.kutu('Ödeme olayları', { alt: 'Son 100 bildirim', dolgusuz: true, sinif: 'kaydir' });
    const ozet = h('div');
    hd.hidden = true;
    ic.replaceChildren(SK.sayfaBasi('Ödemeler ve abonelikler', 'iyzico üzerinden yürüyen abonelikler, ödemeler ve hediye paketler.'), ozet, ab, hd, od, olayK);
    SK.yukle(ab.govde, async () => { await paketAl(false).catch(() => null); return api('/api/yonetim/abonelikler'); }, (r) => {
      const liste = r.abonelikler || r.subscriptions || [];
      const pAd = k => ((PAKET || []).find(x => x.key === k) || {}).name || k;
      const say = st => liste.filter(x => x.status === st).length;
      ozet.replaceChildren(h('div', { class: 'izgara dort' }, SK.sayac('Etkin abonelik', say('ACTIVE'), { renk: 'var(--iyi)' }), SK.sayac('Ödeme alınamadı', say('UNPAID'), { sinif: say('UNPAID') ? 'uyari' : '' }), SK.sayac('İptal edildi', say('CANCELED')),
        SK.sayac('Yıllık dönem', liste.filter(x => x.period === 'yillik' && x.status === 'ACTIVE').length, { alt: 'etkin aboneliklerin içinde' })));
      ab.govde.append(SK.tablo({ baslik: 'Abonelikler', bosBaslik: 'Henüz abonelik yok', bos: 'İlk ücretli paket satıldığında burada görünür.', satirlar: liste, tikla: x => (x.user_id ? git(KOK + '/hesaplar/' + x.user_id) : null), sutunlar: [
        { b: 'Hesap', d: x => h('span', null, x.user_id ? h('a', { href: KOK + '/hesaplar/' + x.user_id }, x.name || x.email) : (x.name || x.email), x.name ? h('small', { class: 'blok' }, x.email) : null) },
        { b: 'Paket', d: x => h('b', null, pAd(x.plan)) }, { b: 'Dönem', d: x => DONEM[x.period] || x.period, sinif: 'dar-gizle' },
        { b: 'Durum', d: x => SK.rozet((SK.ABONE[x.status] || [x.status, ''])[0], (SK.ABONE[x.status] || ['', ''])[1]) },
        { b: 'Başlangıç', d: x => (x.started_at ? SK.tarihKisa(x.started_at) : null), sinif: 'tek dar-gizle' }, { b: 'Dönem sonu', d: x => (x.period_end ? SK.tarihKisa(x.period_end) : null), sinif: 'tek' },
        { b: 'Sonraki paket', d: x => (x.next_plan ? pAd(x.next_plan) : null), sinif: 'dar-gizle' },
      ] }));
      const hediye = r.hediyeler || [];
      hd.hidden = !hediye.length;
      if (hediye.length) hd.govde.replaceChildren(SK.tablo({ baslik: 'Hediye paketler', satirlar: hediye, tikla: x => (x.user_id ? git(KOK + '/hesaplar/' + x.user_id) : null), sutunlar: [
        { b: 'Hesap', d: x => h('span', null, x.user_id ? h('a', { href: KOK + '/hesaplar/' + x.user_id }, x.name || x.email) : (x.name || x.email), x.name ? h('small', { class: 'blok' }, x.email) : null) },
        { b: 'Paket', d: x => h('b', null, pAd(x.plan)) }, { b: 'Bitiş', d: x => SK.tarihKisa(x.until), sinif: 'tek' }, { b: 'Neden', d: x => x.reason, sinif: 'dar-gizle' }, { b: 'Verildi', d: x => (x.created_at ? SK.tarihKisa(x.created_at) : null), sinif: 'tek dar-gizle' },
      ] }));
    }, 'tablo');
    let sayfa = 1;
    const OD = { abonelik: 'Abonelik ödemesi', kart: 'Kart güncelleme' };
    const OS = { SUCCESS: ['Başarılı', 'iyi'], success: ['Başarılı', 'iyi'], PAID: ['Ödendi', 'iyi'], paid: ['Ödendi', 'iyi'], FAILURE: ['Başarısız', 'kotu'], failed: ['Başarısız', 'kotu'], FAILED: ['Başarısız', 'kotu'], PENDING: ['Bekliyor', 'uyari'], pending: ['Bekliyor', 'uyari'], INIT: ['Başlatıldı', ''], init: ['Başlatıldı', ''], baslatildi: ['Tamamlanmadı', ''], tamam: ['Tamamlandı', 'iyi'] };
    const pAd2 = k => ((PAKET || []).find(x => x.key === k) || {}).name || k;
    const odYukle = () => SK.yukle(od.govde, () => api('/api/yonetim/odemeler' + SK.sorgu({ sayfa, adet: 50 })), (r) => {
      const liste = r.odemeler || [];
      od.govde.append(SK.tablo({ baslik: 'Ödeme hareketleri', bosBaslik: 'Henüz ödeme hareketi yok', bos: 'Ödeme formu açıldığında ya da kart güncellendiğinde burada görünür.', satirlar: liste, sutunlar: [
        { b: 'Zaman', d: x => SK.zaman(x.created_at != null ? x.created_at : x.at, true), sinif: 'tek' },
        { b: 'Hesap', d: x => h('span', null, x.user_id ? h('a', { href: KOK + '/hesaplar/' + x.user_id }, x.name || x.email || '#' + x.user_id) : (x.name || x.email), x.name && x.email ? h('small', { class: 'blok' }, x.email) : null) },
        { b: 'İşlem', d: x => OD[x.kind] || x.kind }, { b: 'Paket', d: x => (x.plan ? pAd2(x.plan) + (x.period ? ', ' + (DONEM[x.period] || x.period).toLocaleLowerCase('tr-TR') : '') : null), sinif: 'dar-gizle' },
        { b: 'Tutar', d: x => (x.amount != null ? SK.para(x.amount) : null), sinif: 'sayi' },
        { b: 'Durum', d: x => (x.status ? SK.rozet((OS[x.status] || [x.status, ''])[0], (OS[x.status] || ['', ''])[1]) : null) },
      ] }), SK.sayfalama(r.sayfa || sayfa, r.adet || 50, r.toplam != null ? r.toplam : liste.length, s => { sayfa = s; odYukle(); }));
      if (sayfa === 1) {
        olayK.govde.replaceChildren(SK.tablo({ baslik: 'Ödeme olayları', bosBaslik: 'Henüz ödeme olayı yok', satirlar: r.olaylar || [], sutunlar: [
          { b: 'Zaman', d: x => SK.zaman(x.at, true), sinif: 'tek' }, { b: 'Hesap', d: x => (x.user_id ? h('a', { href: KOK + '/hesaplar/' + x.user_id }, x.email || '#' + x.user_id) : x.email) },
          { b: 'Olay', d: x => SK.degerAd(x.kind) }, { b: 'Ayrıntı', d: x => SK.ayrinti(x.detail), sinif: 'ayr' },
        ] }));
      }
    }, 'tablo');
    odYukle();
  }

  function bulunamadi() {
    SK.baslik('Sayfa bulunamadı', PANEL);
    ic.replaceChildren(SK.bos('Bu sayfa yok', 'Aradığınız bölüm taşınmış ya da hiç var olmamış olabilir.', h('a', { class: 'dugme ana', href: KOK }, 'Genel duruma dön')));
  }

  function ciz(p) {
    ic._j = (ic._j || 0) + 1;
    const b = p[0] || 'genel';
    if (b === 'genel') genel();
    else if (b === 'hesaplar') (p[1] ? hesap(p[1]) : hesaplar());
    else if (b === 'firmalar') firmalar();
    else if (b === 'onaylar') onaylar();
    else if (b === 'kayitlar') kayitlar();
    else if (b === 'paketler') paketler();
    else if (b === 'odemeler') odemeler();
    else bulunamadi();
  }

  SK.kabuk();
  SK.kimlik(document.body.dataset.name && !/^\{\{/.test(document.body.dataset.name) ? document.body.dataset.name : 'Yönetici', '');
  git = SK.yonlendirici(KOK, ciz);
})();
