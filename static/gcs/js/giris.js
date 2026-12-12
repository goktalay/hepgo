// Yer Kontrol misafir girişi (/yer-kontrol): e-posta + şifre → izinli dronların ekranları ve kameralar. Arka uç: app/gcs_guest.py (/api/gcs/guest/…).
const $ = id => document.getElementById(id);
const EKRANLAR = [['harita', 'Harita', '1'], ['gosterge', 'Göstergeler', '2'], ['telemetri', 'Telemetri', '3'], ['gorev', 'Görev', '4'], ['sure', 'Süre', '5']];
const KAM = { canli: ['ok', 'Canlı'], kare_yok: ['uy', 'Görüntü yok'], basliyor: ['uy', 'Açılıyor'], bekliyor: ['uy', 'Bekliyor'], hata: ['uy', 'Kaynak hatası'] };
let zamanlayici = 0;
const kartlar = new Map();
const el = (tag, sinif, metin) => { const e = document.createElement(tag); if (sinif) e.className = sinif; if (metin !== undefined) e.textContent = metin; return e; };
const sayi = (v, birim = '') => (v === null || v === undefined || Number.isNaN(Number(v)) ? '—' : Math.round(Number(v)).toLocaleString('tr-TR') + birim);

async function cagir(yol, govde) {
  const r = await fetch(yol, { method: govde ? 'POST' : 'GET', credentials: 'same-origin', headers: govde ? { 'Content-Type': 'application/json' } : {}, body: govde ? JSON.stringify(govde) : undefined });
  let v = null; try { v = await r.json(); } catch { /* boş yanıt */ }
  if (!r.ok) { const e = new Error((v && typeof v.detail === 'string' && v.detail) || `Sunucu hatası (${r.status})`); e.kod = r.status; throw e; }
  return v;
}
function ekranAc(e, q) {
  const w = Math.min(1600, screen.availWidth), hh = Math.min(900, screen.availHeight);
  window.open(`/static/gcs/ekran.html?e=${e}&${q}`, `yk_${e}_${q}`, `popup=yes,width=${w},height=${hh}`);
}
function girisGoster(mesaj) {
  clearInterval(zamanlayici); try { localStorage.removeItem('yk-misafir'); } catch { /* özel kip */ }
  $('g-panel').hidden = true; $('g-giris').hidden = false; $('g-liste').textContent = ''; kartlar.clear();
  const h = $('g-hata'); h.hidden = !mesaj; h.textContent = mesaj || '';
}
function kart(tur, k) {
  const a = `${tur}:${k.id}`; let q = kartlar.get(a);
  if (!q) {
    q = { kok: el('div', 'g-oge'), ad: el('b'), tip: el('small'), roz: el('span', 'g-roz'), deger: el('div', 'g-deger'), b: {} };
    const bas = el('header'); q.ad.appendChild(q.tip); bas.append(q.ad, q.roz);
    for (const [x, etiket] of (tur === 'd' ? [['mod', 'MOD'], ['motor', 'MOTOR'], ['irtifa', 'İRTİFA'], ['batarya', 'BATARYA']] : [['durum', 'DURUM'], ['coz', 'ÇÖZÜNÜRLÜK'], ['hiz', 'BİT HIZI'], ['fps', 'KARE HIZI']])) {
      const d = el('div'); q.b[x] = el('b', '', '—'); d.append(el('small', '', etiket), q.b[x]); q.deger.appendChild(d);
    }
    const ekran = el('div', 'g-ekran');
    const dugme = (metin, no, tikla, sinif) => { const b = el('button', sinif || ''); b.type = 'button'; if (no) b.appendChild(el('i', '', no)); b.appendChild(document.createTextNode(metin)); b.onclick = tikla; ekran.appendChild(b); };
    if (tur === 'd') { for (const [e, ad, no] of EKRANLAR) dugme(ad, no, () => ekranAc(e, `d=${k.id}`)); dugme('Tümünü aç', '', () => EKRANLAR.forEach(([e]) => ekranAc(e, `d=${k.id}`)), 'hepsi'); }
    else dugme('Kamera görüntüsü', '', () => ekranAc('kamera', `k=${k.id}`));
    q.kok.append(bas, q.deger, ekran); q.adMetin = document.createTextNode(''); q.ad.insertBefore(q.adMetin, q.tip);
    kartlar.set(a, q); $('g-liste').appendChild(q.kok);
  }
  q.kok.style.setProperty('--renk', k.color || '#5CC8FF'); q.kok.classList.toggle('kapali', !k.online);
  q.adMetin.textContent = k.name;
  if (tur === 'd') {
    const canli = !!(k.online && k.telemetry);
    q.tip.textContent = k.vehicle_text || '';
    q.roz.textContent = canli ? (k.armed ? 'UÇUŞTA / ARM' : 'CANLI') : k.online ? 'VERİ BEKLENİYOR' : 'ÇEVRİMDIŞI'; q.roz.className = 'g-roz' + (canli ? (k.armed ? ' uy' : ' ok') : '');
    q.b.mod.textContent = canli ? (k.mode || '—') : '—'; q.b.motor.textContent = canli ? (k.armed ? 'ARM' : 'DISARM') : '—';
    q.b.irtifa.textContent = canli ? sayi(k.alt_rel, ' m') : '—'; q.b.batarya.textContent = canli && k.batt_pct >= 0 ? sayi(k.batt_pct, ' %') : '—';
  } else {
    const d = KAM[k.status] || ['', k.status || '—'], canli = k.online && k.status === 'canli';
    q.tip.textContent = k.kind_text || 'Kamera';
    q.roz.textContent = k.online ? d[1].toLocaleUpperCase('tr-TR') : 'ÇEVRİMDIŞI'; q.roz.className = 'g-roz' + (k.online && d[0] ? ' ' + d[0] : '');
    q.b.durum.textContent = k.online ? d[1] : 'Çevrimdışı'; q.b.coz.textContent = k.resolution && k.resolution !== 'kaynak' ? k.resolution : 'Kaynak';
    q.b.hiz.textContent = canli ? sayi(k.kbps, ' kbps') : '—'; q.b.fps.textContent = canli ? sayi(k.out_fps, ' fps') : '—';
  }
  return a;
}
function panelCiz(v) {
  $('g-giris').hidden = true; $('g-panel').hidden = false;
  $('g-ad').textContent = v.guest.name;
  const bitis = v.guest.expires_at ? ' · erişim ' + new Date(v.guest.expires_at).toLocaleDateString('tr-TR') + ' tarihine kadar' : '';
  $('g-alt').textContent = [v.guest.org, v.guest.email].filter(Boolean).join(' · ') + bitis;
  const gorulen = new Set();
  for (const d of v.drones) gorulen.add(kart('d', d));
  for (const k of v.cameras) gorulen.add(kart('k', k));
  for (const [a, q] of kartlar) if (!gorulen.has(a)) { q.kok.remove(); kartlar.delete(a); }
  let bos = $('g-liste').querySelector('.g-bos');
  if (!gorulen.size && !bos) $('g-liste').appendChild(el('div', 'g-bos', 'Bu hesap için tanımlı dron ya da kamera yok.'));
  else if (gorulen.size && bos) bos.remove();
}
async function yenile(ilk) {
  try { const v = await cagir('/api/gcs/guest/me'); try { localStorage.setItem('yk-misafir', '1'); } catch { /* özel kip */ } panelCiz(v); return true; }
  catch (e) { if (e.kod === 401) girisGoster(ilk ? '' : 'Oturumunuz kapandı. Yeniden giriş yapın.'); return false; }
}
function basla() { clearInterval(zamanlayici); zamanlayici = setInterval(() => { if (!document.hidden) yenile(false); }, 3000); }

$('g-goz').onclick = () => { const s = $('g-sifre'), ac = s.type === 'password'; s.type = ac ? 'text' : 'password'; $('g-goz').textContent = ac ? 'Gizle' : 'Göster'; };
$('g-form').addEventListener('submit', async ev => {
  ev.preventDefault();
  const dugme = $('g-gir'), h = $('g-hata'); dugme.disabled = true; dugme.textContent = 'Giriş yapılıyor…'; h.hidden = true;
  try {
    await cagir('/api/gcs/guest/login', { email: $('g-eposta').value.trim(), password: $('g-sifre').value });
    $('g-sifre').value = '';
    if (await yenile(true)) basla();
  } catch (e) { h.textContent = e.kod ? e.message : 'Sunucuya ulaşılamadı. Bağlantınızı denetleyin.'; h.hidden = false; }
  dugme.disabled = false; dugme.textContent = 'Giriş yap';
});
$('g-cik').onclick = async () => { try { await cagir('/api/gcs/guest/logout', {}); } catch { /* yine de çık */ } girisGoster(''); };
(async () => { if (await yenile(true)) basla(); else $('g-giris').hidden = false; })();
