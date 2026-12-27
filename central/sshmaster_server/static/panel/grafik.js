/* Skyrex Hesap panelleri — SVG grafikler (kütüphanesiz). Genel ad alanı: window.Grafik.
   cizgi (çizgi/alan, çok dizili), cubuk (tek/yığılmış), halka (kota), dilim (dağılım halkası),
   kivilcim (sparkline), isi (gün × hafta takvimi), yatay (sıralı çubuk listesi).
   Renkler CSS değişkenlerinden gelir; tema değişince yeniden çizim gerekmez. */
'use strict';
(function () {
  const NS = 'http://www.w3.org/2000/svg';
  const PALET = ['var(--d1)', 'var(--d2)', 'var(--d3)', 'var(--d4)', 'var(--d5)', 'var(--d6)'];
  const sayi = v => (window.SK ? SK.sayi(v) : String(v));
  const kisa = v => (window.SK ? SK.kisa(v) : String(v));
  const gunEt = g => (window.SK ? SK.gunEtiket(g) : String(g));

  function s(etiket, oz, cocuklar) {
    const e = document.createElementNS(NS, etiket);
    if (oz) for (const k in oz) { if (oz[k] != null && oz[k] !== false) e.setAttribute(k, oz[k]); }
    if (cocuklar) for (const c of [].concat(cocuklar)) { if (c) e.append(c); }
    return e;
  }
  function d(etiket, sinif, metin) {
    const e = document.createElement(etiket);
    if (sinif) e.className = sinif;
    if (metin != null) e.textContent = metin;
    return e;
  }
  const num = v => (typeof v === 'number' && isFinite(v) ? v : (v == null || v === '' || isNaN(Number(v)) ? 0 : Number(v)));

  /** Okunur üst sınır ve basamaklar: 0, adım, 2·adım … */
  function olcek(enBuyuk, adet) {
    adet = adet || 4;
    if (!(enBuyuk > 0)) return { ust: 1, adimlar: [0, 1] };
    const kaba = enBuyuk / adet, us = Math.pow(10, Math.floor(Math.log10(kaba))), k = kaba / us;
    let adim = (k <= 1 ? 1 : k <= 2 ? 2 : k <= 2.5 ? 2.5 : k <= 5 ? 5 : 10) * us;
    if (enBuyuk <= adet && adim < 1) adim = 1;
    const adimlar = [];
    for (let v = 0; v < enBuyuk + adim * 0.999; v += adim) adimlar.push(Math.round(v * 1e6) / 1e6);
    return { ust: adimlar[adimlar.length - 1], adimlar };
  }

  /** Kapsayıcı genişliği değişince yeniden çizer; ilk çizimi hemen yapar. */
  function duyarli(kap, ciz) {
    let son = -1, bekle = 0;
    const calis = () => {
      const w = Math.round(kap.clientWidth);
      if (!w || w === son) return;
      son = w; ciz(w);
    };
    if (kap._go) kap._go.disconnect();
    if (window.ResizeObserver) {
      kap._go = new ResizeObserver(() => { cancelAnimationFrame(bekle); bekle = requestAnimationFrame(calis); });
      kap._go.observe(kap);
    }
    calis();
    if (son < 0) { son = 640; ciz(640); }
  }

  function bosYazi(kap, yukseklik, metin) {
    const b = d('div', 'gr-bos', metin || 'Bu aralıkta veri yok');
    b.style.minHeight = yukseklik + 'px';
    kap.replaceChildren(b);
  }

  /** Ekran okuyucu ve klavye için veri tablosu (görsel olarak gizli). */
  function eslenikTablo(baslik, etiketler, diziler) {
    const sar = d('div', 'gizli');
    const t = d('table');
    const cap = d('caption', null, baslik || 'Grafik verisi');
    const hr = d('tr');
    hr.append(d('th', null, 'Gün'));
    diziler.forEach(z => hr.append(d('th', null, z.ad + (z.birim ? ' (' + z.birim + ')' : ''))));
    const th = d('thead'); th.append(hr);
    const tb = d('tbody');
    const adim = Math.max(1, Math.ceil(etiketler.length / 120));   // çok uzun dizilerde seyrelt
    for (let i = 0; i < etiketler.length; i += adim) {
      const tr = d('tr'); tr.append(d('th', null, etiketler[i]));
      diziler.forEach(z => tr.append(d('td', null, sayi(num(z.veri[i])))));
      tb.append(tr);
    }
    t.append(cap, th, tb);
    sar.append(t);
    return sar;
  }

  function aciklama(diziler, gizli, degisti) {
    const l = d('div', 'gr-aciklama');
    diziler.forEach((z, i) => {
      const b = d(degisti ? 'button' : 'span', 'gr-anahtar');
      if (degisti) { b.type = 'button'; b.setAttribute('aria-pressed', String(!gizli.has(i))); b.title = 'Diziyi göster ya da gizle'; b.addEventListener('click', () => degisti(i)); }
      const n = d('i'); n.style.background = z.renk;
      b.append(n, d('span', null, z.ad));
      l.append(b);
    });
    return l;
  }

  function balonKur(sar) {
    const b = d('div', 'gr-balon'); b.hidden = true; b.setAttribute('role', 'status');
    sar.append(b);
    return {
      goster(x, w, baslik, satirlar) {
        b.replaceChildren(d('b', null, baslik));
        satirlar.forEach(r => { const p = d('p'); const n = d('i'); n.style.background = r.renk; p.append(n, d('span', null, r.ad), d('em', null, r.deger)); b.append(p); });
        b.hidden = false;
        const bw = b.offsetWidth || 150;
        let sol = x + 14;
        if (sol + bw > w - 4) sol = x - bw - 14;
        b.style.left = Math.max(4, sol) + 'px';
      },
      gizle() { b.hidden = true; },
    };
  }

  function hazirla(o) {
    const etiketler = (o.etiketler || []).slice();
    const diziler = (o.diziler || []).filter(z => z && Array.isArray(z.veri)).map((z, i) => ({ ad: z.ad || z.k || ('Dizi ' + (i + 1)), birim: z.birim || '', veri: z.veri.map(num), renk: z.renk || PALET[i % PALET.length] }));
    const n = Math.max(etiketler.length, ...diziler.map(z => z.veri.length), 0);
    while (etiketler.length < n) etiketler.push('');
    return { etiketler, diziler, n };
  }
  function xEtiketleri(n, w) {
    const kac = Math.max(2, Math.min(n, Math.floor(w / 76)));
    if (n <= kac) return Array.from({ length: n }, (_, i) => i);
    const out = [];
    for (let i = 0; i < kac; i++) out.push(Math.round(i * (n - 1) / (kac - 1)));
    return Array.from(new Set(out));
  }
  const etiketBicim = (o, e) => (o.hamEtiket ? String(e) : gunEt(e));

  /* ---------- çizgi / alan ---------- */
  function cizgi(kap, o) {
    o = o || {};
    const H = o.yukseklik || 240;
    const v = hazirla(o);
    kap.classList.add('gr');
    if (!v.n || !v.diziler.length) { bosYazi(kap, H, o.bos); return; }
    const gizli = new Set();
    const sar = d('div', 'gr-alan');
    const ust = aciklama(v.diziler, gizli, v.diziler.length > 1 ? (i) => { if (gizli.has(i)) gizli.delete(i); else if (gizli.size < v.diziler.length - 1) gizli.add(i); yeniden(); } : null);
    kap.replaceChildren(v.diziler.length > 1 || o.aciklama ? ust : '', sar, eslenikTablo(o.baslik, v.etiketler.map(e => etiketBicim(o, e)), v.diziler));
    let sonW = 0;
    function yeniden() { ciz(sonW || 640); ust.querySelectorAll('button').forEach((b, i) => b.setAttribute('aria-pressed', String(!gizli.has(i)))); }
    function ciz(W) {
      sonW = W;
      const gor = v.diziler.map((z, i) => ({ z, i })).filter(x => !gizli.has(x.i));
      const enB = Math.max(0, ...gor.map(x => Math.max(...x.z.veri, 0)));
      const ol = olcek(enB, 4);
      const sol = Math.max(30, String(kisa(ol.ust)).length * 7 + 12), sag = 10, ustB = 10, alt = 26;
      const iw = Math.max(10, W - sol - sag), ih = H - ustB - alt;
      const X = i => sol + (v.n === 1 ? iw / 2 : i * iw / (v.n - 1));
      const Y = val => ustB + ih - (val / ol.ust) * ih;
      const svg = s('svg', { viewBox: '0 0 ' + W + ' ' + H, width: W, height: H, role: 'img', tabindex: '0', 'aria-label': (o.baslik || 'Çizgi grafik') + '. ' + v.n + ' gün. ' + v.diziler.map(z => z.ad + ' toplam ' + sayi(z.veri.reduce((a, b) => a + b, 0)) + (z.birim ? ' ' + z.birim : '')).join('; ') + '. Değerler için ok tuşlarını kullanın.' });
      ol.adimlar.forEach(a => {
        svg.append(s('line', { x1: sol, x2: W - sag, y1: Y(a), y2: Y(a), class: a === 0 ? 'gr-taban' : 'gr-izgara' }));
        const t = s('text', { x: sol - 8, y: Y(a) + 4, 'text-anchor': 'end', class: 'gr-eksen' }); t.textContent = kisa(a); svg.append(t);
      });
      xEtiketleri(v.n, iw).forEach((i, sira, hepsi) => {
        const t = s('text', { x: X(i), y: H - 7, 'text-anchor': v.n === 1 ? 'middle' : sira === 0 ? 'start' : sira === hepsi.length - 1 ? 'end' : 'middle', class: 'gr-eksen' });
        t.textContent = etiketBicim(o, v.etiketler[i]); svg.append(t);
      });
      gor.forEach(({ z }) => {
        if (v.n === 1) { svg.append(s('circle', { cx: X(0), cy: Y(z.veri[0] || 0), r: 4.5, fill: z.renk })); return; }
        let yol = '';
        for (let i = 0; i < v.n; i++) yol += (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(z.veri[i] || 0).toFixed(1);
        if (o.alan !== false) svg.append(s('path', { d: yol + 'L' + X(v.n - 1).toFixed(1) + ' ' + Y(0) + 'L' + X(0).toFixed(1) + ' ' + Y(0) + 'Z', fill: z.renk, class: 'gr-dolgu' }));
        svg.append(s('path', { d: yol, stroke: z.renk, class: 'gr-cizgi' }));
        if (v.n <= 14) for (let i = 0; i < v.n; i++) svg.append(s('circle', { cx: X(i), cy: Y(z.veri[i] || 0), r: 2.6, fill: z.renk }));
      });
      const imlec = s('g', { class: 'gr-imlec', visibility: 'hidden' });
      const dik = s('line', { y1: ustB, y2: ustB + ih, class: 'gr-dik' });
      imlec.append(dik);
      const noktalar = gor.map(({ z }) => { const c = s('circle', { r: 4.5, fill: z.renk, class: 'gr-nokta' }); imlec.append(c); return c; });
      svg.append(imlec);
      sar.querySelectorAll('svg').forEach(e => e.remove());
      sar.prepend(svg);
      const balon = sar._balon || (sar._balon = balonKur(sar));
      let secili = -1;
      const sec = i => {
        secili = Math.max(0, Math.min(v.n - 1, i));
        dik.setAttribute('x1', X(secili)); dik.setAttribute('x2', X(secili));
        gor.forEach(({ z }, k) => { noktalar[k].setAttribute('cx', X(secili)); noktalar[k].setAttribute('cy', Y(z.veri[secili] || 0)); });
        imlec.setAttribute('visibility', 'visible');
        balon.goster(X(secili), W, etiketBicim(o, v.etiketler[secili]), gor.map(({ z }) => ({ ad: z.ad, renk: z.renk, deger: sayi(z.veri[secili] || 0) + (z.birim ? ' ' + z.birim : '') })));
      };
      const birak = () => { secili = -1; imlec.setAttribute('visibility', 'hidden'); balon.gizle(); };
      svg.addEventListener('pointermove', e => { const r = svg.getBoundingClientRect(); const x = (e.clientX - r.left) * (W / r.width); sec(v.n === 1 ? 0 : Math.round((x - sol) / iw * (v.n - 1))); });
      svg.addEventListener('pointerleave', birak);
      svg.addEventListener('blur', birak);
      svg.addEventListener('keydown', e => {
        if (e.key === 'ArrowRight') { sec(secili < 0 ? v.n - 1 : secili + 1); e.preventDefault(); }
        else if (e.key === 'ArrowLeft') { sec(secili < 0 ? v.n - 1 : secili - 1); e.preventDefault(); }
        else if (e.key === 'Home') { sec(0); e.preventDefault(); }
        else if (e.key === 'End') { sec(v.n - 1); e.preventDefault(); }
        else if (e.key === 'Escape') birak();
      });
    }
    duyarli(sar, ciz);
  }

  /* ---------- çubuk (tek dizi ya da yığılmış) ---------- */
  function cubuk(kap, o) {
    o = o || {};
    const H = o.yukseklik || 240;
    const v = hazirla(o);
    kap.classList.add('gr');
    if (!v.n || !v.diziler.length) { bosYazi(kap, H, o.bos); return; }
    const sar = d('div', 'gr-alan');
    kap.replaceChildren(v.diziler.length > 1 ? aciklama(v.diziler, new Set(), null) : '', sar, eslenikTablo(o.baslik, v.etiketler.map(e => etiketBicim(o, e)), v.diziler));
    const toplam = i => v.diziler.reduce((a, z) => a + (z.veri[i] || 0), 0);
    function ciz(W) {
      let enB = 0;
      for (let i = 0; i < v.n; i++) enB = Math.max(enB, toplam(i));
      const ol = olcek(enB, 4);
      const sol = Math.max(30, String(kisa(ol.ust)).length * 7 + 12), sag = 6, ustB = 10, alt = 26;
      const iw = Math.max(10, W - sol - sag), ih = H - ustB - alt;
      const bant = iw / v.n, gen = Math.max(1.5, Math.min(34, bant * 0.72));
      const X = i => sol + bant * i + bant / 2;
      const Y = val => ustB + ih - (val / ol.ust) * ih;
      const svg = s('svg', { viewBox: '0 0 ' + W + ' ' + H, width: W, height: H, role: 'img', tabindex: '0', 'aria-label': (o.baslik || 'Çubuk grafik') + '. ' + v.n + ' gün. ' + v.diziler.map(z => z.ad + ' toplam ' + sayi(z.veri.reduce((a, b) => a + b, 0))).join('; ') + '. Değerler için ok tuşlarını kullanın.' });
      ol.adimlar.forEach(a => {
        svg.append(s('line', { x1: sol, x2: W - sag, y1: Y(a), y2: Y(a), class: a === 0 ? 'gr-taban' : 'gr-izgara' }));
        const t = s('text', { x: sol - 8, y: Y(a) + 4, 'text-anchor': 'end', class: 'gr-eksen' }); t.textContent = kisa(a); svg.append(t);
      });
      xEtiketleri(v.n, iw).forEach(i => { const t = s('text', { x: X(i), y: H - 7, 'text-anchor': 'middle', class: 'gr-eksen' }); t.textContent = etiketBicim(o, v.etiketler[i]); svg.append(t); });
      const vurgu = s('rect', { y: ustB, width: bant, height: ih, class: 'gr-bant', visibility: 'hidden' });
      svg.append(vurgu);
      for (let i = 0; i < v.n; i++) {
        let taban = 0;
        v.diziler.forEach((z, zi) => {
          const val = z.veri[i] || 0;
          if (val <= 0) return;
          const y1 = Y(taban + val), hh = Math.max(1, Y(taban) - y1 - (zi < v.diziler.length - 1 ? 0 : 0));
          const ustMu = taban + val >= toplam(i) - 1e-9;
          svg.append(s('rect', { x: X(i) - gen / 2, y: y1, width: gen, height: hh, rx: ustMu ? Math.min(3, gen / 2, hh) : 0, fill: z.renk, class: 'gr-cubuk' }));
          if (!ustMu) svg.append(s('rect', { x: X(i) - gen / 2, y: y1 - 0.75, width: gen, height: 1.5, class: 'gr-ayrac' }));
          taban += val;
        });
      }
      sar.querySelectorAll('svg').forEach(e => e.remove());
      sar.prepend(svg);
      const balon = sar._balon || (sar._balon = balonKur(sar));
      let secili = -1;
      const sec = i => {
        secili = Math.max(0, Math.min(v.n - 1, i));
        vurgu.setAttribute('x', sol + bant * secili); vurgu.setAttribute('visibility', 'visible');
        const satirlar = v.diziler.map(z => ({ ad: z.ad, renk: z.renk, deger: sayi(z.veri[secili] || 0) + (z.birim ? ' ' + z.birim : '') }));
        balon.goster(X(secili), W, etiketBicim(o, v.etiketler[secili]), satirlar);
      };
      const birak = () => { secili = -1; vurgu.setAttribute('visibility', 'hidden'); balon.gizle(); };
      svg.addEventListener('pointermove', e => { const r = svg.getBoundingClientRect(); const x = (e.clientX - r.left) * (W / r.width); sec(Math.floor((x - sol) / bant)); });
      svg.addEventListener('pointerleave', birak);
      svg.addEventListener('blur', birak);
      svg.addEventListener('keydown', e => {
        if (e.key === 'ArrowRight') { sec(secili < 0 ? v.n - 1 : secili + 1); e.preventDefault(); }
        else if (e.key === 'ArrowLeft') { sec(secili < 0 ? v.n - 1 : secili - 1); e.preventDefault(); }
        else if (e.key === 'Home') { sec(0); e.preventDefault(); }
        else if (e.key === 'End') { sec(v.n - 1); e.preventDefault(); }
        else if (e.key === 'Escape') birak();
      });
    }
    duyarli(sar, ciz);
  }

  /* ---------- halka (kota) ---------- */
  function halka(kap, o) {
    o = o || {};
    const B = o.boyut || 96, kal = o.kalinlik || Math.max(6, Math.round(B * 0.095)), r = (B - kal) / 2, cevre = 2 * Math.PI * r;
    const kullanilan = num(o.deger), sinir = num(o.sinir);
    const oran = sinir > 0 ? Math.min(1, kullanilan / sinir) : 0;
    const renk = o.renk || 'var(--u, var(--vurgu))';
    const durum = sinir > 0 && oran >= 1 ? 'dolu' : sinir > 0 && oran >= 0.85 ? 'yakin' : '';
    const svg = s('svg', { viewBox: '0 0 ' + B + ' ' + B, width: B, height: B, class: 'gr-halka ' + durum, role: 'img',
      'aria-label': (o.etiket || 'Kota') + ': ' + (sinir > 0 ? sayi(kullanilan) + ' / ' + sayi(sinir) + ' (yüzde ' + Math.round(oran * 100) + ')' : (o.sinirsiz || 'sınır yok')) });
    svg.append(s('circle', { cx: B / 2, cy: B / 2, r, class: 'gr-halka-iz', 'stroke-width': kal }));
    if (oran > 0) svg.append(s('circle', { cx: B / 2, cy: B / 2, r, stroke: renk, 'stroke-width': kal, 'stroke-linecap': 'round', class: 'gr-halka-d',
      'stroke-dasharray': Math.max(0.01, cevre * oran).toFixed(2) + ' ' + cevre.toFixed(2), transform: 'rotate(-90 ' + B / 2 + ' ' + B / 2 + ')' }));
    const t = s('text', { x: B / 2, y: B / 2 + (B >= 80 ? 1 : 0), 'text-anchor': 'middle', 'dominant-baseline': 'middle', class: 'gr-halka-y', 'font-size': Math.round(B * (sinir > 0 ? 0.23 : 0.2)) });
    t.textContent = sinir > 0 ? '%' + Math.round(oran * 100) : (o.kisaBos || '∞');
    svg.append(t);
    kap.replaceChildren(svg);
    kap.classList.add('gr-halka-kap');
  }

  /* ---------- dağılım halkası (paket dağılımı) ---------- */
  function dilim(kap, ogeler, o) {
    o = o || {};
    const B = o.boyut || 168, kal = o.kalinlik || 22, r = (B - kal) / 2, cevre = 2 * Math.PI * r;
    const liste = (ogeler || []).map((x, i) => ({ ad: x.ad, deger: Math.max(0, num(x.deger)), renk: x.renk || PALET[i % PALET.length] }));
    const toplam = liste.reduce((a, x) => a + x.deger, 0);
    kap.classList.add('gr', 'gr-dilim');
    if (!toplam) { bosYazi(kap, B, o.bos || 'Henüz veri yok'); return; }
    const svg = s('svg', { viewBox: '0 0 ' + B + ' ' + B, width: B, height: B, role: 'img', 'aria-label': (o.baslik || 'Dağılım') + ': ' + liste.map(x => x.ad + ' ' + sayi(x.deger)).join(', ') });
    svg.append(s('circle', { cx: B / 2, cy: B / 2, r, class: 'gr-halka-iz', 'stroke-width': kal }));
    let bas = 0;
    const bosluk = liste.filter(x => x.deger > 0).length > 1 ? 2.5 : 0;
    liste.forEach(x => {
      if (!x.deger) return;
      const uz = cevre * x.deger / toplam;
      const c = s('circle', { cx: B / 2, cy: B / 2, r, stroke: x.renk, 'stroke-width': kal, fill: 'none', 'stroke-dasharray': Math.max(0.5, uz - bosluk).toFixed(2) + ' ' + cevre.toFixed(2), 'stroke-dashoffset': (-bas).toFixed(2), transform: 'rotate(-90 ' + B / 2 + ' ' + B / 2 + ')' });
      const tt = s('title'); tt.textContent = x.ad + ': ' + sayi(x.deger); c.append(tt);
      svg.append(c); bas += uz;
    });
    const t1 = s('text', { x: B / 2, y: B / 2 - 4, 'text-anchor': 'middle', class: 'gr-halka-y', 'font-size': 26 }); t1.textContent = kisa(toplam);
    const t2 = s('text', { x: B / 2, y: B / 2 + 18, 'text-anchor': 'middle', class: 'gr-eksen' }); t2.textContent = o.orta || 'toplam';
    svg.append(t1, t2);
    const ul = d('ul', 'gr-dilim-liste');
    liste.forEach(x => { const li = d('li'); const n = d('i'); n.style.background = x.renk; li.append(n, d('span', null, x.ad), d('b', null, sayi(x.deger)), d('em', null, '%' + Math.round(x.deger * 100 / toplam))); ul.append(li); });
    kap.replaceChildren(svg, ul);
  }

  /* ---------- kıvılcım çizgi ---------- */
  function kivilcim(kap, veri, o) {
    o = o || {};
    const W = o.w || 120, H = o.h || 34, p = 3;
    const v = (veri || []).map(num);
    const renk = o.renk || 'var(--u, var(--vurgu))';
    const svg = s('svg', { viewBox: '0 0 ' + W + ' ' + H, preserveAspectRatio: 'none', class: 'gr-kiv', role: 'img', 'aria-label': (o.etiket || 'Eğilim') + (v.length ? ': son değer ' + sayi(v[v.length - 1]) + ', en yüksek ' + sayi(Math.max(...v)) : ': veri yok') });
    const enB = Math.max(...v, 0);
    if (!v.length || enB <= 0) {
      svg.append(s('line', { x1: p, x2: W - p, y1: H - p, y2: H - p, class: 'gr-kiv-bos' }));
    } else if (v.length === 1) {
      svg.append(s('circle', { cx: W / 2, cy: H / 2, r: 3, fill: renk }));
    } else {
      const X = i => p + i * (W - 2 * p) / (v.length - 1), Y = val => H - p - (val / enB) * (H - 2 * p);
      let yol = '';
      v.forEach((val, i) => { yol += (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(val).toFixed(1); });
      svg.append(s('path', { d: yol + 'L' + X(v.length - 1) + ' ' + (H - p) + 'L' + p + ' ' + (H - p) + 'Z', fill: renk, class: 'gr-dolgu' }));
      svg.append(s('path', { d: yol, stroke: renk, class: 'gr-cizgi ince', 'vector-effect': 'non-scaling-stroke' }));
    }
    kap.replaceChildren(svg);
  }

  /* ---------- ısı haritası: gün × hafta ---------- */
  function isi(kap, o) {
    o = o || {};
    const gunler = o.gun || [], veri = (o.veri || []).map(num);
    kap.classList.add('gr', 'gr-isi');
    if (!gunler.length) { bosYazi(kap, 120, o.bos || 'Henüz etkinlik yok'); return; }
    const harita = new Map(gunler.map((g, i) => [g, veri[i] || 0]));
    const ayr = g => { const p = g.split('-'); return new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2])); };
    const yaz = dt => dt.getFullYear() + '-' + String(dt.getMonth() + 1).padStart(2, '0') + '-' + String(dt.getDate()).padStart(2, '0');
    const ilk = ayr(gunler[0]), son = ayr(gunler[gunler.length - 1]);
    const enB = Math.max(...veri, 0);
    const seviye = val => (val <= 0 || enB <= 0 ? 0 : Math.min(4, 1 + Math.floor((val / enB) * 3.999)));
    const sar = d('div', 'gr-alan');
    const ozet = d('div', 'gr-isi-alt');
    const etkinGun = veri.filter(x => x > 0).length;
    const lej = d('span', 'gr-isi-lej');
    lej.append(d('span', null, 'Az'));
    for (let i = 0; i <= 4; i++) lej.append(d('i', 's' + i));
    lej.append(d('span', null, 'Çok'));
    ozet.append(d('span', null, sayi(gunler.length) + ' günün ' + sayi(etkinGun) + ' gününde etkinlik var'), lej);
    kap.replaceChildren(sar, ozet);
    const GUN = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz'];
    function ciz(W) {
      const solB = 30, ustB = 16, bosluk = 3;
      const bas = new Date(ilk); bas.setDate(bas.getDate() - ((bas.getDay() + 6) % 7));   // haftanın pazartesisi
      let hafta = Math.ceil(((son - bas) / 86400000 + 1) / 7);
      let hucre = Math.floor((W - solB) / hafta) - bosluk;
      hucre = Math.max(9, Math.min(16, hucre));
      const sigan = Math.max(1, Math.floor((W - solB) / (hucre + bosluk)));
      const atla = Math.max(0, hafta - sigan);   // dar ekranda en yeni haftalar
      hafta -= atla;
      const Wg = solB + hafta * (hucre + bosluk), H = ustB + 7 * (hucre + bosluk);
      const svg = s('svg', { viewBox: '0 0 ' + Wg + ' ' + H, width: Wg, height: H, role: 'img', 'aria-label': (o.baslik || 'Etkinlik takvimi') + ': ' + gunler.length + ' günün ' + etkinGun + ' gününde etkinlik var, en yoğun gün ' + sayi(enB) + '.' });
      [0, 2, 4].forEach(g => { const t = s('text', { x: 0, y: ustB + g * (hucre + bosluk) + hucre - 2, class: 'gr-eksen' }); t.textContent = GUN[g]; svg.append(t); });
      let oncekiAy = -1, sonEtiketX = -100;
      for (let w = 0; w < hafta; w++) {
        for (let g = 0; g < 7; g++) {
          const dt = new Date(bas); dt.setDate(bas.getDate() + (w + atla) * 7 + g);
          if (dt < ilk || dt > son) continue;
          const anahtar = yaz(dt), val = harita.get(anahtar) || 0;
          const x = solB + w * (hucre + bosluk), y = ustB + g * (hucre + bosluk);
          const rc = s('rect', { x, y, width: hucre, height: hucre, rx: 2.5, class: 'gr-isi-h s' + seviye(val) });
          const tt = s('title'); tt.textContent = dt.toLocaleDateString('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' }) + ': ' + (val ? sayi(val) + ' ' + (o.birim || 'etkinlik') : 'etkinlik yok');
          rc.append(tt); svg.append(rc);
          if (dt.getMonth() !== oncekiAy && (g === 0 || dt.getDate() === 1 || w === 0)) {
            if (x - sonEtiketX > 30) { const t = s('text', { x, y: 10, class: 'gr-eksen' }); t.textContent = dt.toLocaleDateString('tr-TR', { month: 'short' }); svg.append(t); sonEtiketX = x; }
            oncekiAy = dt.getMonth();
          }
        }
      }
      sar.replaceChildren(svg);
    }
    duyarli(sar, ciz);
  }

  /* ---------- yatay sıralı çubuk listesi ---------- */
  function yatay(kap, ogeler, o) {
    o = o || {};
    const liste = (ogeler || []).map(x => ({ ad: x.ad, deger: num(x.deger), renk: x.renk, alt: x.alt }));
    kap.classList.add('gr');
    const enB = Math.max(...liste.map(x => x.deger), 0);
    if (!liste.length || enB <= 0) { bosYazi(kap, 80, o.bos || 'Henüz veri yok'); return; }
    const ul = d('ul', 'gr-yatay');
    liste.forEach(x => {
      const li = d('li');
      const cb = d('div', 'gr-yatay-c'); const ic = d('i'); ic.style.width = Math.max(1.5, x.deger / enB * 100) + '%'; if (x.renk) ic.style.background = x.renk; cb.append(ic);
      li.append(d('span', 'gr-yatay-ad', x.ad), d('b', null, sayi(x.deger) + (o.birim ? ' ' + o.birim : '')), cb);
      ul.append(li);
    });
    kap.replaceChildren(ul);
  }

  window.Grafik = { cizgi, cubuk, halka, dilim, kivilcim, isi, yatay, olcek, PALET };
})();
