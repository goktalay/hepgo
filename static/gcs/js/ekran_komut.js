// Yer Kontrol · komut panelleri (Telemetri ekranı): yüzen, sürüklenebilir pencereler — MOD · MOTOR · UÇUŞ · GÖREV · PARAMETRELER · KONSOL · SİSTEM.
// Komutlar ctx.cmd ile sunucuya, oradan Canlı Uçuş'un komut kurallarıyla köprüye gider. Tehlikeli her düğme iki adımlıdır (bas → ONAYLA).
// Yazma yetkisi yoksa (ctx.canCommand false) paneller açılır ama komut düğmeleri kapalıdır.
const STIL = `
.yk-kp{position:fixed;z-index:40;min-width:300px;max-width:min(94vw,760px);max-height:86vh;display:flex;flex-direction:column;border:1px solid var(--cizgi2);border-radius:14px;
  background:linear-gradient(165deg,rgba(17,30,41,.97),rgba(6,11,16,.97));box-shadow:0 24px 60px rgba(0,0,0,.6);backdrop-filter:blur(10px)}
.yk-kp.on{z-index:41;border-color:rgba(92,200,255,.5)}
.yk-kp header{display:flex;align-items:center;gap:10px;padding:10px 12px 10px 16px;border-bottom:1px solid var(--cizgi);cursor:move;user-select:none;touch-action:none}
.yk-kp header b{flex:1;font-size:13px;letter-spacing:.16em}
.yk-kp header small{color:var(--soluk2);font-size:12px}
.yk-kp header button{border:0;background:none;color:var(--soluk2);font-size:20px;line-height:1;cursor:pointer;padding:2px 8px;border-radius:6px}
.yk-kp header button:hover{color:var(--metin);background:rgba(255,255,255,.08)}
.yk-kp-ic{padding:14px 16px;overflow:auto;display:flex;flex-direction:column;gap:12px;scrollbar-width:thin}
.yk-kp-ic p{margin:0;font-size:12.5px;color:var(--soluk2);line-height:1.45}
.yk-kp-ic h5{margin:4px 0 0;font-size:11px;letter-spacing:.16em;color:var(--soluk2)}
.yk-kp-sira{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.yk-kp-izg{display:grid;grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:8px}
.yk-kp .d{border:1px solid var(--cizgi2);background:var(--kart2);color:var(--metin);border-radius:10px;padding:10px 14px;font:inherit;font-weight:700;letter-spacing:.06em;cursor:pointer;white-space:nowrap}
.yk-kp .d:hover:not(:disabled){border-color:var(--siyan);color:var(--siyan)}
.yk-kp .d:disabled{opacity:.45;cursor:default}
.yk-kp .d.secili{background:rgba(92,200,255,.18);border-color:var(--siyan);color:var(--siyan)}
.yk-kp .d.iyi{border-color:rgba(87,208,138,.7);color:var(--iyi);background:rgba(87,208,138,.12)}
.yk-kp .d.kotu{border-color:rgba(255,91,91,.7);color:var(--kotu);background:rgba(255,91,91,.12)}
.yk-kp .d.onay{border-color:var(--kehribar)!important;color:#1a1204!important;background:var(--kehribar)!important}
.yk-kp .d.kucuk{padding:6px 10px;font-size:12px}
.yk-kp input[type=number],.yk-kp input[type=text],.yk-kp input[type=search]{border:1px solid var(--cizgi2);background:#060b10;color:var(--metin);border-radius:9px;padding:9px 11px;font:inherit;min-width:0}
.yk-kp input:focus{outline:none;border-color:var(--siyan)}
.yk-kp-durum{font-size:12.5px;min-height:1.3em;color:var(--soluk2)}
.yk-kp-durum.iyi{color:var(--iyi)} .yk-kp-durum.kotu{color:var(--kotu)}
.yk-kp-liste{display:flex;flex-direction:column;border:1px solid var(--cizgi);border-radius:10px;overflow:auto;max-height:44vh;scrollbar-width:thin}
.yk-kp-satir{display:grid;gap:10px;align-items:center;padding:7px 11px;font-size:13px;border-bottom:1px solid var(--cizgi)}
.yk-kp-satir:last-child{border-bottom:0}
.yk-kp-satir.etkin{background:rgba(242,178,74,.14)}
.yk-kp-satir small{color:var(--soluk2)}
.yk-kp-satir.hata b{color:var(--kotu)} .yk-kp-satir.uyari b{color:var(--kehribar)} .yk-kp-satir.tamam b{color:var(--iyi)}
.yk-kp-kon{font-family:ui-monospace,Consolas,monospace;font-size:12.5px;line-height:1.5;border:1px solid var(--cizgi);border-radius:10px;background:#04080c;padding:9px 11px;
  height:42vh;min-width:min(86vw,560px);overflow:auto;white-space:pre-wrap;scrollbar-width:thin}
.yk-kp-kon .hata{color:var(--kotu)} .yk-kp-kon .uyari{color:var(--kehribar)} .yk-kp-kon .basari{color:var(--iyi)} .yk-kp-kon i{color:var(--soluk2);font-style:normal}
.yk-kp-par{min-width:min(88vw,620px)}
.yk-kp-par .yk-kp-satir{grid-template-columns:minmax(150px,1fr) 130px auto}
.yk-kp-par .yk-kp-satir input{padding:5px 8px;text-align:right;font-variant-numeric:tabular-nums}
.yk-kp-par .yk-kp-satir.degisti input{border-color:var(--kehribar)}
.yk-kp-ilerleme{height:5px;border-radius:5px;background:var(--cizgi);overflow:hidden}
.yk-kp-ilerleme i{display:block;height:100%;background:var(--siyan);width:0;transition:width .3s}
`;
const el = (etiket, sinif, metin) => { const e = document.createElement(etiket); if (sinif) e.className = sinif; if (metin !== undefined) e.textContent = metin; return e; };
const ONCELIK = ['MANUAL', 'STABILIZE', 'FBWA', 'FBWB', 'CRUISE', 'ALT_HOLD', 'LOITER', 'POSHOLD', 'GUIDED', 'AUTO', 'RTL', 'QRTL', 'LAND', 'QLAND', 'TAKEOFF', 'BRAKE', 'CIRCLE', 'QHOVER', 'QLOITER', 'QSTABILIZE', 'SMART_RTL', 'AUTOTUNE', 'ACRO'];
const KOMUT_ADI = { 16: 'Nokta', 17: 'Bekle (süresiz)', 18: 'Bekle (tur)', 19: 'Bekle (süre)', 20: 'Eve dön', 21: 'İniş', 22: 'Kalkış', 82: 'Eğri nokta', 84: 'VTOL kalkış', 85: 'VTOL iniş', 177: 'Atla', 178: 'Hız değiştir', 183: 'Servo', 189: 'İniş başlangıcı', 201: 'ROI', 206: 'Kamera tetik' };

export function komutKur(ctx) {
  ctx.css(STIL);
  const acik = {};          // ad → {kutu, yenile?, kapat}
  let sira = 0;
  const canli = () => !!(ctx.s && ctx.s.online && ctx.s.telemetry && ctx.d);

  // ---- ortak pencere ----
  function pencere(ad, baslik, kur) {
    if (acik[ad]) { one(acik[ad].kutu); return acik[ad]; }
    const kutu = el('div', 'yk-kp'), bas = el('header'), ic = el('div', 'yk-kp-ic'), kapat = el('button', '', '×');
    const alt = el('small', '', ctx.drone.name || '');
    kapat.type = 'button'; kapat.title = 'Kapat'; bas.append(el('b', '', baslik), alt, kapat); kutu.append(bas, ic); document.body.appendChild(kutu);
    const n = sira++ % 6; kutu.style.left = Math.max(12, Math.round(innerWidth * 0.3 + n * 40)) + 'px'; kutu.style.top = Math.min(innerHeight - 200, 190 + n * 30) + 'px';   // komut düğmelerinin altında, basamaklı
    const p = { kutu, ic, zamanlar: [], dinle: null, kapat() { for (const z of p.zamanlar) clearInterval(z); kutu.remove(); delete acik[ad]; } };
    kapat.onclick = p.kapat;
    kutu.addEventListener('pointerdown', () => one(kutu));
    bas.addEventListener('pointerdown', e => {          // sürükleme
      if (e.target === kapat) return;
      const r = kutu.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top; bas.setPointerCapture(e.pointerId);
      const tasi = h => { kutu.style.left = Math.min(innerWidth - 60, Math.max(-r.width + 80, h.clientX - dx)) + 'px'; kutu.style.top = Math.min(innerHeight - 40, Math.max(0, h.clientY - dy)) + 'px'; };
      const bitir = () => { bas.removeEventListener('pointermove', tasi); bas.removeEventListener('pointerup', bitir); bas.removeEventListener('pointercancel', bitir); };
      bas.addEventListener('pointermove', tasi); bas.addEventListener('pointerup', bitir); bas.addEventListener('pointercancel', bitir);
    });
    acik[ad] = p; kur(p); one(kutu);
    const r = kutu.getBoundingClientRect(); if (r.right > innerWidth - 8) kutu.style.left = Math.max(8, innerWidth - r.width - 8) + 'px';
    return p;
  }
  function one(kutu) { for (const a of Object.values(acik)) a.kutu.classList.toggle('on', a.kutu === kutu); }
  function durumSatiri(ust) { const d = el('div', 'yk-kp-durum'); ust.appendChild(d); return (metin, tur) => { d.textContent = metin || ''; d.className = 'yk-kp-durum' + (tur ? ' ' + tur : ''); }; }
  // Komut düğmesi: onay metni verilirse iki adımlı (4 sn içinde ikinci basış). is() → Promise<{ok, error?}>; sonuç durum satırına yazılır.
  function dugme(metin, sinif, onay, is, yazD) {
    const b = el('button', 'd' + (sinif ? ' ' + sinif : ''), metin); b.type = 'button'; b._komut = true;
    let z = 0, bekliyor = false;
    const sifirla = () => { bekliyor = false; clearTimeout(z); b.textContent = metin; b.classList.remove('onay'); };
    b.onclick = async () => {
      if (onay && !bekliyor) { bekliyor = true; b.textContent = 'ONAYLA: ' + (typeof onay === 'string' ? onay : metin); b.classList.add('onay'); z = setTimeout(sifirla, 4000); return; }
      sifirla(); b.disabled = true; if (yazD) yazD('Gönderiliyor…');
      let r; try { r = await is(); } catch (e) { r = { ok: false, error: String(e && e.message || e) }; }
      b.disabled = !ctx.canCommand;
      if (yazD && r) yazD(r.ok ? (r.mesaj || 'Komut kabul edildi') : (r.error || 'Komut reddedildi'), r.ok ? 'iyi' : 'kotu');
    };
    b.disabled = !ctx.canCommand; if (!ctx.canCommand) b.title = 'Yer Kontrol › Dronlar yazma yetkisi gerekir';
    return b;
  }
  const sayiKutu = (deger, en) => { const i = el('input'); i.type = 'number'; i.value = deger; i.style.width = (en || 90) + 'px'; return i; };

  // ---- MOD ----
  function mod() {
    pencere('mod', 'UÇUŞ MODU', p => {
      const izg = el('div', 'yk-kp-izg'); p.ic.append(el('p', '', 'Bir moda basın, ardından ONAYLA ile gönderin. Etkin mod mavi görünür.'), izg);
      const yazD = durumSatiri(p.ic); let dugmeler = {};
      const isaret = () => { const m = ctx.d && ctx.d.mode; for (const [k, b] of Object.entries(dugmeler)) b.classList.toggle('secili', k === m); };
      ctx.ask('modes').then(r => {
        if (!r.ok || !r.items || !r.items.length) { yazD(r.error || 'Mod listesi alınamadı (araç tipi henüz bilinmiyor)', 'kotu'); return; }
        const liste = r.items.slice().sort((a, b) => { const i = ONCELIK.indexOf(a), j = ONCELIK.indexOf(b); return (i < 0 ? 99 : i) - (j < 0 ? 99 : j) || a.localeCompare(b); });
        for (const m of liste) { const b = dugme(m, '', m + ' moduna geç', () => ctx.cmd('set_mode', { mode: m }).then(x => ({ ...x, mesaj: 'Mod: ' + m })), yazD); dugmeler[m] = b; izg.appendChild(b); }
        isaret();
      });
      p.zamanlar.push(setInterval(isaret, 500));
    });
  }

  // ---- MOTOR (ARM / DISARM + ARM denetimi) ----
  function motor() {
    pencere('motor', 'MOTOR · ARM / DISARM', p => {
      const durum = el('p'), sr = el('div', 'yk-kp-sira'), liste = el('div', 'yk-kp-liste'); const yazD = durumSatiri(p.ic);
      p.ic.prepend(durum, sr);
      sr.append(dugme('ARM', 'iyi', 'motorları çalıştır', () => ctx.cmd('arm', {}), yazD),
        dugme('ARM (ZORLA)', '', 'denetimleri atlayarak ARM', () => ctx.cmd('arm', { force: true }), yazD),
        dugme('DISARM', 'kotu', 'motorları DURDUR', () => ctx.cmd('disarm', {}), yazD));
      p.ic.append(el('p', '', 'DİKKAT: DISARM her zaman zorlamalıdır — araç havadaysa da motorları keser. ARM (ZORLA) otopilotun güvenlik denetimlerini atlar.'), el('h5', '', 'ARM DENETİMİ'), liste);
      const yenile = () => {
        durum.textContent = canli() ? 'Şu an: ' + (ctx.d.armed ? 'ARM (motorlar çalışıyor)' : 'DISARM') + ' · mod ' + (ctx.d.mode || '—') : 'Dron bağlı değil';
        ctx.ask('arm_check').then(r => {
          const m = r.ok && r.report && (r.report.maddeler || r.report.items) || [];
          liste.innerHTML = '';
          if (!m.length) { liste.appendChild(el('div', 'yk-kp-satir', r.error || 'Denetim verisi yok')); return; }
          for (const x of m.slice().sort((a, b) => (a.durum === 'hata' ? 0 : a.durum === 'uyari' ? 1 : 2) - (b.durum === 'hata' ? 0 : b.durum === 'uyari' ? 1 : 2))) {
            const s = el('div', 'yk-kp-satir ' + (x.durum || '')); s.style.gridTemplateColumns = '90px 1fr';
            s.append(el('b', '', { hata: 'HATA', uyari: 'UYARI', tamam: 'TAMAM' }[x.durum] || '—'), el('span', '', (x.ad || '') + (x.aciklama && x.aciklama !== x.ad ? ' — ' + x.aciklama : ''))); liste.appendChild(s);
          }
        });
      };
      yenile(); p.zamanlar.push(setInterval(yenile, 2000));
    });
  }

  // ---- UÇUŞ (kalkış, iniş, eve dön, irtifa) ----
  function ucus() {
    pencere('ucus', 'UÇUŞ KOMUTLARI', p => {
      const yazD = durumSatiri(p.ic);
      const kAlt = sayiKutu(30), iAlt = sayiKutu(Math.max(10, Math.round((ctx.d && ctx.d.alt_rel) || 50)));
      const s1 = el('div', 'yk-kp-sira'), s2 = el('div', 'yk-kp-sira'), s3 = el('div', 'yk-kp-sira');
      s1.append(dugme('KALKIŞ', 'iyi', 'kalkış akışını başlat', () => ctx.cmd('takeoff', { alt_rel_m: Number(kAlt.value) || 30 }).then(x => ({ ...x, mesaj: 'Kalkış akışı başladı (ilerleme: KONSOL)' })), yazD), kAlt, el('span', '', 'm (eve göre)'));
      s2.append(dugme('İRTİFA DEĞİŞTİR', '', 'GUIDED + yeni irtifa', () => ctx.cmd('altitude_change', { alt_rel_m: Number(iAlt.value) }), yazD), iAlt, el('span', '', 'm (eve göre)'));
      s3.append(dugme('EVE DÖN (RTL)', '', 'eve dön', () => ctx.cmd('rtl', {}), yazD), dugme('İNİŞ', 'kotu', 'bulunduğu yere in', () => ctx.cmd('land', {}), yazD));
      p.ic.prepend(el('h5', '', 'KALKIŞ'), s1, el('p', '', 'Çok rotorlu: GUIDED → ARM → kalkış. Sabit kanat: kalkış parametreleri yazılır, TAKEOFF kipi → ARM.'), el('h5', '', 'HAVADA'), s2, s3);
    });
  }

  // ---- GÖREV ----
  function gorev() {
    pencere('gorev', 'GÖREV', p => {
      const sr = el('div', 'yk-kp-sira'), sr2 = el('div', 'yk-kp-sira'), liste = el('div', 'yk-kp-liste'), bilgi = el('p'); const yazD = durumSatiri(p.ic);
      const oku = dugme('DRONDAN OKU', '', null, () => ctx.readMission().then(r => ({ ...r, mesaj: r.ok ? (r.count || 0) + ' görev öğesi okundu' : '' })), yazD);
      sr.append(oku, dugme('ÇALIŞTIR (AUTO)', 'iyi', 'yüklü görevi çalıştır', () => ctx.cmd('mission_run', {}), yazD), dugme('DEVAM', '', 'göreve devam (AUTO)', () => ctx.cmd('mission_resume', {}), yazD));
      sr2.append(dugme('DURAKLAT · BEKLE', '', 'görevi duraklat', () => ctx.cmd('mission_pause', { davranis: 'bekle' }), yazD),
        dugme('DURAKLAT · EVE DÖN', '', 'duraklat ve eve dön', () => ctx.cmd('mission_pause', { davranis: 'basa_don' }), yazD),
        dugme('GÖREVİ SİL', 'kotu', 'drondaki görev listesini SİL', () => ctx.cmd('mission_clear', {}), yazD));
      p.ic.prepend(bilgi, sr, sr2, liste);
      const ciz = () => {
        const m = ctx.mission, etkin = canli() && ctx.d.mission_seq !== null && ctx.d.mission_seq !== undefined ? Number(ctx.d.mission_seq) : null;
        bilgi.textContent = m && m.items ? m.items.length + ' öğe · okundu ' + ctx.fmt.saat(m.at) + (etkin !== null ? ' · etkin adım ' + etkin : '') : 'Görev henüz okunmadı — “DRONDAN OKU” ile yüklü görevi getirin.';
        const imza = (m ? m.at : 0) + ':' + etkin; if (liste._imza === imza) return; liste._imza = imza; liste.innerHTML = '';
        for (const it of (m && m.items) || []) {
          const no = Number(it.seq) + 1, s = el('div', 'yk-kp-satir' + (no === etkin ? ' etkin' : '')); s.style.gridTemplateColumns = '34px 1fr auto auto';
          s.append(el('b', '', String(no)), el('span', '', KOMUT_ADI[it.command] || ('Komut ' + it.command)), el('small', '', it.z ? Math.round(it.z) + ' m' : ''),
            dugme('ATLA', 'kucuk', no + '. adıma atla', () => ctx.cmd('mission_jump', { seq: no }).then(x => ({ ...x, mesaj: no + '. adıma geçildi' })), yazD));
          liste.appendChild(s);
        }
      };
      ciz(); p.zamanlar.push(setInterval(ciz, 700));
    });
  }

  // ---- PARAMETRELER ----
  function parametreler() {
    pencere('par', 'PARAMETRELER', p => {
      p.ic.classList.add('yk-kp-par');
      const sr = el('div', 'yk-kp-sira'), ara = el('input'), ilerleme = el('div', 'yk-kp-ilerleme'), cubuk = el('i'), liste = el('div', 'yk-kp-liste'), sayac = el('span', '', ''); const yazD = durumSatiri(p.ic);
      ara.type = 'search'; ara.placeholder = 'Parametre ara (ör. ARSPD, BATT_)…'; ara.style.flex = '1'; ilerleme.appendChild(cubuk);
      let veri = {}, toplam = 0, yukleniyor = false, degisen = {};
      const al = () => ctx.ask('params').then(r => { if (r.ok) { veri = r.items || {}; toplam = r.count || 0; ciz(); } return r; });
      const yukle = dugme('DRONDAN YÜKLE', '', null, async () => {
        const r = await ctx.cmd('param_list', {}); if (!r.ok) return r;
        yukleniyor = true; let onceki = -1, durgun = 0;
        for (let i = 0; i < 240 && acik.par; i++) {       // en çok ~2 dk; sayı 4 sn artmazsa tamam
          await new Promise(c => setTimeout(c, 500)); await al();
          const n = Object.keys(veri).length; durgun = n === onceki ? durgun + 1 : 0; onceki = n;
          if ((toplam && n >= toplam) || durgun >= 8) break;
        }
        yukleniyor = false; ciz();
        return { ok: true, mesaj: Object.keys(veri).length + ' parametre yüklendi' + (toplam && Object.keys(veri).length < toplam ? ' (toplam ' + toplam + '; eksikler için yeniden yükleyin)' : '') };
      }, yazD);
      const indir = el('button', 'd', '.PARAM İNDİR'); indir.type = 'button';
      indir.onclick = () => {
        const ad = Object.keys(veri).sort(); if (!ad.length) { yazD('Önce parametreleri yükleyin', 'kotu'); return; }
        const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([ad.map(k => k + ',' + Number(veri[k][0])).join('\n') + '\n'], { type: 'text/plain' }));
        a.download = (ctx.drone.name || 'dron').replace(/[^\w.-]+/g, '_') + '.param'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      };
      sr.append(yukle, indir, ara); p.ic.prepend(sr, ilerleme, sayac, liste);
      p.ic.append(el('p', '', 'Değeri değiştirip YAZ’a basın (iki adımlı). Yazılan değer drondan geri okunarak doğrulanır.'));
      const bicim = v => { const n = Number(v); return Number.isInteger(n) ? String(n) : String(+n.toFixed(6)); };
      function ciz() {
        const adlar = Object.keys(veri).sort(), q = ara.value.trim().toUpperCase(), goster = (q ? adlar.filter(k => k.includes(q)) : adlar).slice(0, 300);
        cubuk.style.width = (toplam ? Math.min(100, adlar.length / toplam * 100) : (adlar.length ? 100 : 0)) + '%';
        sayac.textContent = adlar.length ? adlar.length + (toplam ? ' / ' + toplam : '') + ' parametre' + (q ? ' · ' + goster.length + ' eşleşme' : '') + (goster.length === 300 ? ' (ilk 300 gösteriliyor; arayarak daraltın)' : '') : 'Parametreler henüz yüklenmedi.';
        sayac.className = 'yk-kp-durum';
        const imza = goster.join(',') + '|' + goster.map(k => veri[k][0]).join(','); if (liste._imza === imza) return; liste._imza = imza;
        if (liste.contains(document.activeElement) && yukleniyor) return;
        liste.innerHTML = '';
        for (const k of goster) {
          const s = el('div', 'yk-kp-satir'), g = el('input'); g.type = 'text'; g.inputMode = 'decimal'; g.value = k in degisen ? degisen[k] : bicim(veri[k][0]);
          const isaret = () => s.classList.toggle('degisti', g.value.trim() !== bicim(veri[k][0]));
          g.oninput = () => { degisen[k] = g.value; isaret(); };
          const yaz = dugme('YAZ', 'kucuk', k + ' yaz', async () => {
            const v = Number(String(g.value).replace(',', '.')); if (!Number.isFinite(v)) return { ok: false, error: 'Geçersiz sayı' };
            const r = await ctx.cmd('param_set', { name: k, value: v, type: veri[k][3] });
            if (r.ok && r.result) { veri[k][0] = r.result.value; delete degisen[k]; g.value = bicim(r.result.value); isaret(); liste._imza = ''; return { ok: true, mesaj: k + ' = ' + bicim(r.result.value) + ' (drondan doğrulandı)' }; }
            return r;
          }, yazD);
          s.append(el('b', '', k), g, yaz); isaret(); liste.appendChild(s);
        }
      }
      ara.oninput = ciz; al();
    });
  }

  // ---- KONSOL ----
  function konsol() {
    pencere('konsol', 'KONSOL · DRON MESAJLARI', p => {
      const kutu = el('div', 'yk-kp-kon'); p.ic.appendChild(kutu); let imza = '';
      const yenile = () => ctx.ask('console').then(r => {
        const l = (r.ok && r.lines) || []; const yeni = l.length + ':' + (l.length ? l[l.length - 1].ts + ':' + l[l.length - 1].repeat : '');
        if (yeni === imza) return; imza = yeni;
        const altta = kutu.scrollTop + kutu.clientHeight >= kutu.scrollHeight - 30; kutu.innerHTML = '';
        if (!l.length) kutu.appendChild(el('i', '', r.error || 'Henüz mesaj yok.'));
        for (const x of l) { const s = el('div', x.sev || ''); s.append(el('i', '', ctx.fmt.saat(x.ts) + '  ' + String(x.tag || '').padEnd(6) + ' '), document.createTextNode(x.text + (x.repeat > 1 ? '  ×' + x.repeat : ''))); kutu.appendChild(s); }
        if (altta) kutu.scrollTop = kutu.scrollHeight;
      });
      yenile(); p.zamanlar.push(setInterval(yenile, 1000));
    });
  }

  // ---- SİSTEM ----
  function sistem() {
    pencere('sistem', 'SİSTEM', p => {
      const yazD = durumSatiri(p.ic), s1 = el('div', 'yk-kp-sira'), s2 = el('div', 'yk-kp-sira');
      s1.append(dugme('EV = ŞİMDİKİ KONUM', '', 'ev konumunu buraya al', () => ctx.cmd('set_home', {}), yazD));
      s2.append(dugme('UÇUŞ KARTINI YENİDEN BAŞLAT', 'kotu', 'uçuş kartını yeniden başlat', () => ctx.cmd('reboot', {}), yazD));
      p.ic.prepend(el('h5', '', 'EV KONUMU'), s1, el('h5', '', 'YENİDEN BAŞLATMA'), s2, el('p', '', 'Yeniden başlatma yalnız DISARM durumunda kabul edilir; bağlantı kısa süre kesilir.'));
    });
  }

  // ---- SCRIPT (ArduPilot Lua) ---- durum (SCR_ENABLE), aç / kapat, drondaki dosyalar, yükle / değiştir / sil, yeniden başlat
  function script() {
    pencere('script', 'LUA SCRIPT', p => {
      p.kutu.style.width = 'min(94vw,680px)';
      const ust = el('div', 'yk-kp-sira'), rozet = el('b', '', '—'), acB = el('div', 'yk-kp-sira'); rozet.style.cssText = 'font-size:20px;letter-spacing:.08em;min-width:110px';
      const yazD = durumSatiri(p.ic), liste = el('div', 'yk-kp-liste'), isKutu = el('div'), dosya = el('input'); dosya.type = 'file'; dosya.accept = '.lua'; dosya.hidden = true;
      const dizin = el('h5', '', 'DRONDAKİ SCRİPTLER');
      let durum = null, dosyalar = null, degisecek = null, mesgul = false;
      const cagir = async (op, par, mesaj) => {
        if (mesgul) return { ok: false, error: 'Önceki işlem sürüyor' };
        mesgul = true; if (mesaj) yazD(mesaj);
        const r = await ctx.scr(op, par); mesgul = false;
        if (r.state) durum = r.state; if (r.list) dosyalar = r.list;
        ciz(); return r;
      };
      const etkin = dugme('ETKİNLEŞTİR', 'iyi', 'scriptleri aç (SCR_ENABLE = 1)', () => cagir('enable', { enabled: true }).then(r => ({ ...r, mesaj: 'Scriptler açıldı — uçuş kartı yeniden başlatılınca geçerli olur.' })), yazD);
      const kapat = dugme('DEVRE DIŞI BIRAK', 'kotu', 'scriptleri kapat (SCR_ENABLE = 0)', () => cagir('enable', { enabled: false }).then(r => ({ ...r, mesaj: 'Scriptler kapatıldı — uçuş kartı yeniden başlatılınca geçerli olur.' })), yazD);
      const yeniden = dugme('SCRİPTLERİ YENİDEN BAŞLAT', '', 'scriptleri durdurup yeniden başlat', () => cagir('restart').then(r => ({ ...r, mesaj: 'Scriptler yeniden başlatıldı.' })), yazD);
      const kart = dugme('UÇUŞ KARTINI YENİDEN BAŞLAT', '', 'uçuş kartını yeniden başlat', () => ctx.cmd('reboot', {}), yazD);
      const yukle = el('button', 'd', '+ SCRIPT YÜKLE'); yukle.type = 'button'; yukle.disabled = !ctx.canCommand; yukle.onclick = () => { degisecek = null; dosya.value = ''; dosya.click(); };
      const tazele = el('button', 'd kucuk', 'LİSTEYİ YENİLE'); tazele.type = 'button'; tazele.onclick = () => listele();
      ust.append(rozet, etkin, kapat); acB.append(yukle, yeniden, kart, tazele);
      p.ic.prepend(el('h5', '', 'DURUM'), ust, el('p', '', 'Açma / kapama SCR_ENABLE parametresini yazar; değişiklik uçuş kartı yeniden başlatılınca geçerli olur. Yeni yüklenen ya da silinen dosyalar için “Scriptleri yeniden başlat” yeterlidir.'),
        dizin, liste, isKutu, acB, dosya);
      async function listele() { const r = await cagir('status', { files: 1 }, 'Dosya listesi drondan okunuyor…'); yazD(r.ok ? '' : (r.error || 'Liste alınamadı'), r.ok ? '' : 'kotu'); }
      dosya.onchange = async () => {
        const f = dosya.files && dosya.files[0]; if (!f) return;
        if (!/\.lua$/i.test(f.name)) { yazD('Yalnız .lua dosyası yüklenebilir', 'kotu'); return; }
        if (durum && f.size > durum.max_kb * 1024) { yazD('Dosya çok büyük (en çok ' + durum.max_kb + ' KB)', 'kotu'); return; }
        const b = new Uint8Array(await f.arrayBuffer()); let ikili = ''; for (let i = 0; i < b.length; i += 0x8000) ikili += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
        if (degisecek && degisecek !== f.name) {      // değiştirme: eski dosya silinir, yenisi kendi adıyla yüklenir
          const s = await cagir('delete', { name: degisecek }, degisecek + ' siliniyor…'); if (!s.ok) { yazD(s.error || 'Eski dosya silinemedi', 'kotu'); return; }
        }
        const r = await cagir('upload', { name: f.name, data_b64: btoa(ikili) }, f.name + ' yükleniyor…');
        yazD(r.ok ? f.name + ' yükleniyor…' : (r.error || 'Yüklenemedi'), r.ok ? '' : 'kotu');
      };
      function ciz() {
        const d = durum, acik_ = d && d.enabled !== null && d.enabled !== undefined ? !!d.enabled : null;
        rozet.textContent = acik_ === null ? 'BİLİNMİYOR' : acik_ ? 'AÇIK' : 'KAPALI'; rozet.style.color = acik_ === null ? 'var(--soluk2)' : acik_ ? 'var(--iyi)' : 'var(--kehribar)';
        etkin.hidden = acik_ === true; kapat.hidden = acik_ === false;
        const yetki = ctx.canCommand, ftp = !!(d && d.ftp);
        etkin.disabled = kapat.disabled = !yetki || !(d && d.param); yukle.disabled = yeniden.disabled = !yetki || !ftp; kart.disabled = !yetki || !(d && d.reboot) || !!(d && d.armed);
        kart.title = d && d.armed ? 'Yalnız DISARM durumunda' : '';
        dizin.textContent = 'DRONDAKİ SCRİPTLER' + (d && d.dir ? ' · ' + d.dir : '');
        liste.innerHTML = '';
        if (d && !ftp) liste.appendChild(Object.assign(el('div', 'yk-kp-satir'), { textContent: 'Köprü programı dosya aktarımını desteklemiyor; yalnız açma / kapama yapılabilir.' }));
        else if (!dosyalar) liste.appendChild(Object.assign(el('div', 'yk-kp-satir'), { textContent: 'Liste okunuyor…' }));
        else if (!dosyalar.files.length) liste.appendChild(Object.assign(el('div', 'yk-kp-satir'), { textContent: dosyalar.exists ? 'Dronda script dosyası yok.' : 'Script dizini dronda yok (ilk yüklemede oluşturulur).' }));
        else for (const x of dosyalar.files) {
          const s = el('div', 'yk-kp-satir'); s.style.gridTemplateColumns = 'minmax(0,1fr) auto auto auto auto';
          const ad = el('b', '', x.name); ad.style.cssText = 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap';
          const deg = el('button', 'd kucuk', 'DEĞİŞTİR'); deg.type = 'button'; deg.disabled = !yetki; deg.title = 'Bu scripti seçeceğiniz dosyayla değiştir'; deg.onclick = () => { degisecek = x.name; dosya.value = ''; dosya.click(); };
          const sil = dugme('SİL', 'kotu kucuk', x.name + ' silinsin', () => cagir('delete', { name: x.name }, x.name + ' siliniyor…').then(r => ({ ...r, mesaj: x.name + ' silindi.' })), yazD);
          const ind = el('button', 'd kucuk', 'DIŞA AKTAR'); ind.type = 'button'; ind.title = 'Scripti drondan okuyup bu bilgisayara indir';
          ind.onclick = async () => {
            if (mesgul) return; mesgul = true; ind.disabled = true; yazD(x.name + ' drondan okunuyor…');
            const r = await ctx.scr('download', { name: x.name }, 240000); mesgul = false; ind.disabled = false;
            if (!r.ok || r.data_b64 === undefined) { yazD(r.error || 'Dosya okunamadı', 'kotu'); return; }
            const ikili = atob(r.data_b64), b = new Uint8Array(ikili.length); for (let i = 0; i < ikili.length; i++) b[i] = ikili.charCodeAt(i);
            const a = el('a'); a.href = URL.createObjectURL(new Blob([b], { type: 'text/plain' })); a.download = x.name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
            yazD(x.name + ' indirildi (' + ctx.fmt.sayi(b.length) + ' bayt).', 'iyi');
          };
          s.append(ad, el('small', '', ctx.fmt.sayi(x.size) + ' bayt'), ind, deg, sil); liste.appendChild(s);
        }
        // yükleme işi
        const j = d && d.job; isKutu.innerHTML = '';
        if (j && j.state !== 'TAMAM' && j.state !== 'IPTAL') {
          const ad = { YUKLENIYOR: 'Yükleniyor', KESILDI: 'Kesildi (sürdürülebilir)', HATA: 'Hata' }[j.state] || j.state;
          const cub = el('div', 'yk-kp-ilerleme'), ic = el('i'); ic.style.width = j.pct + '%'; cub.appendChild(ic);
          const sat = el('div', 'yk-kp-sira'); sat.append(el('small', '', j.name + ' · ' + ad + ' · %' + ctx.fmt.sayi(j.pct) + (j.error ? ' · ' + j.error : '')));
          if (j.state !== 'YUKLENIYOR') { const sur = el('button', 'd kucuk', 'SÜRDÜR'); sur.type = 'button'; sur.onclick = () => cagir('resume'); sat.appendChild(sur); }
          const ipt = el('button', 'd kucuk', j.state === 'YUKLENIYOR' ? 'İPTAL' : 'KALDIR'); ipt.type = 'button'; ipt.onclick = () => cagir('cancel'); sat.appendChild(ipt);
          isKutu.append(sat, cub);
        }
      }
      // yükleme sürerken ilerleme, bitince liste yenilenir
      let yukleniyordu = false;
      p.zamanlar.push(setInterval(async () => {
        if (mesgul) return;
        const r = await ctx.scr('status'); if (!r.state) return; durum = r.state;
        const y = !!(durum.job && durum.job.state === 'YUKLENIYOR');
        if (yukleniyordu && !y) { const j = durum.job; yazD(j && j.state === 'TAMAM' ? j.name + ' yüklendi.' : j && j.error ? j.error : '', j && j.state === 'TAMAM' ? 'iyi' : 'kotu'); yukleniyordu = false; listele(); return; }
        yukleniyordu = y; ciz();
      }, 1500));
      ciz(); listele();
    });
  }

  return { mod, motor, ucus, gorev, parametreler, konsol, sistem, script };
}
