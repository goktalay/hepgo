// Yer Kontrol: tek bir dronun (ve kameranın) özel işlevlerle izlenmesi. Kayıtlar Windows köprü programından (Yer Kontrol Köprüsü) eklenir ve oradaki
// "▶" ile çevrimiçi olur; burada bağlantı durumu / geçmişi görülür ve ayrı monitörler için ekranlar (static/gcs/ekran.html) açılır.
// Arka uç: app/gcs.py (/api/gcs/…). Alt modüller: gcs.drones (Dronlar), gcs.cameras (Kameralar).
import { api, upload } from '../api.js';
import { clear, confirmDialog, every, field, fmtDateTime, h, modal, pageHead, segmented, toast, toastError } from '../ui.js';

const EKRANLAR = [['harita', 'Harita', '1'], ['gosterge', 'Göstergeler', '2'], ['telemetri', 'Telemetri', '3'], ['gorev', 'Görev', '4'], ['sure', 'Süre', '5']];
const sure = s => { s = Math.max(0, Math.round(s || 0)); const g = Math.floor(s / 86400), sa = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return g ? `${g} g ${sa} sa` : sa ? `${sa} sa ${m} dk` : m ? `${m} dk ${s % 60} sn` : `${s} sn`; };
const boyut = b => (b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.round((b || 0) / 1e3)} KB`);
const zaman = iso => (iso ? fmtDateTime(iso) : '—');
const DURUM = { ACIK: ['green', 'Açık'], KAPANDI: ['gray', 'Kapandı'], KOPTU: ['red', 'Koptu'], KESILDI: ['yellow', 'Kesildi'] };

function ekranAc(e, q) {
  const w = Math.min(1600, screen.availWidth), hh = Math.min(900, screen.availHeight);
  window.open(`/static/gcs/ekran.html?e=${e}&${q}`, `yk_${e}_${q}`, `popup=yes,width=${w},height=${hh}`);
}
const renkNokta = c => h('span', { style: { display: 'inline-block', width: '12px', height: '12px', borderRadius: '50%', background: c || '#2f81f7', boxShadow: '0 0 0 2px rgba(127,127,127,.25)', flex: '0 0 auto' } });
const rozet = (online, alt) => (online ? h('span', { class: 'badge green' }, '● Çevrimiçi') : h('span', { class: 'badge gray' }, alt || 'Çevrimdışı'));
const bilgi = (etiket, deger) => h('div', { style: { minWidth: '110px' } }, h('div', { class: 'small muted' }, etiket), h('div', { style: { fontWeight: '600', fontVariantNumeric: 'tabular-nums' } }, deger));

async function gecmis(tur, kayit) {
  const v = await api.get(`/api/gcs/${tur}/${kayit.id}/sessions`);
  const oturum = v.sessions || [], ucus = v.flights || [];
  modal({ title: `${kayit.name} · bağlantı geçmişi`, wide: true, actions: [{ label: 'Kapat' }], body: h('div', null,
    h('div', { style: { display: 'flex', gap: '18px', flexWrap: 'wrap', marginBottom: '12px' } },
      bilgi('İlk bağlantı', zaman(kayit.first_at)), bilgi('Toplam bağlı süre', sure(kayit.total_s)), bilgi('Bağlantı sayısı', String(kayit.sessions || 0)), bilgi('Kopma sayısı', String(kayit.drops || 0))),
    oturum.length ? h('div', { style: { maxHeight: '46vh', overflow: 'auto' } }, h('table', { class: 'table' },
      h('thead', null, h('tr', null, h('th', null, 'Başlangıç'), h('th', null, 'Bitiş'), h('th', null, 'Süre'), h('th', null, 'Durum'), tur === 'drones' ? h('th', null, 'Paket') : null)),
      h('tbody', null, oturum.map(s => { const d = DURUM[s.status] || ['gray', s.status || '—']; return h('tr', null, h('td', null, zaman(s.started_at)), h('td', null, s.ended_at ? zaman(s.ended_at) : '—'),
        h('td', null, sure(s.seconds)), h('td', null, h('span', { class: `badge ${s.open || s.ended_at == null ? 'green' : d[0]}` }, s.open || s.ended_at == null ? 'Açık' : d[1])), tur === 'drones' ? h('td', null, String(s.packets ?? '—')) : null); }))))
      : h('div', { class: 'card empty' }, 'Henüz bağlantı kaydı yok.'),
    ucus.length ? h('div', { style: { marginTop: '14px' } }, h('h4', { style: { margin: '0 0 6px' } }, 'Uçuşlar'), h('div', { style: { maxHeight: '30vh', overflow: 'auto' } }, h('table', { class: 'table' },
      h('thead', null, h('tr', null, h('th', null, 'Motor çalıştı'), h('th', null, 'Kalkış'), h('th', null, 'İniş'), h('th', null, 'Azami irtifa'), h('th', null, 'Mesafe'))),
      h('tbody', null, ucus.map(u => h('tr', null, h('td', null, zaman(u.armed_at)), h('td', null, zaman(u.takeoff_at)), h('td', null, zaman(u.land_at)),
        h('td', null, u.max_alt != null ? `${Math.round(u.max_alt)} m` : '—'), h('td', null, u.dist_m != null ? (u.dist_m >= 1000 ? `${(u.dist_m / 1000).toFixed(2)} km` : `${Math.round(u.dist_m)} m`) : '—'))))))) : null) });
}

function duzenle(tur, kayit, done) {
  const ad = h('input', { class: 'input', value: kayit.name, maxlength: 60 }), renk = h('input', { type: 'color', value: kayit.color || '#2f81f7', style: { width: '64px', height: '36px', padding: '2px' } });
  modal({ title: `${kayit.name} · düzenle`, body: h('div', null, field('Ad', ad), field('Renk', renk),
    h('p', { class: 'small muted' }, 'Bağlantı ayarları (bağlantı tipi, adres, port…) Yer Kontrol Köprüsü programından değiştirilir.')),
  actions: [{ label: 'Vazgeç' }, { label: 'Kaydet', class: 'primary', onClick: async () => {
    if (!ad.value.trim()) { toast('Ad gerekli', 'err'); return true; }
    const govde = tur === 'drones' ? { name: ad.value.trim(), color: renk.value, vehicle: kayit.vehicle, software: kayit.software, link: kayit.link }
      : { name: ad.value.trim(), color: renk.value, kind: kayit.kind, url: kayit.url, resolution: kayit.resolution, fps: kayit.fps, bitrate_kbps: kayit.bitrate_kbps, transport: kayit.transport, rtp_port: kayit.rtp_port, codec: kayit.codec, username: kayit.username || null };
    await api.put(`/api/gcs/${tur}/${kayit.id}`, govde); toast('Kaydedildi'); done();
  } }] });
}

function satir(tur, k, yukle) {
  const dron = tur === 'drones';
  const alt = dron ? [k.vehicle_text, k.software_text, k.link_text].filter(Boolean).join(' · ') : [k.kind_text, k.resolution && k.resolution !== 'kaynak' ? k.resolution : null, k.url].filter(Boolean).join(' · ');
  const canli = dron && k.online && k.telemetry ? [k.mode, k.armed ? 'ARM' : 'DISARM', k.alt_rel != null ? `${Math.round(k.alt_rel)} m` : null, k.batt_pct != null && k.batt_pct >= 0 ? `%${Math.round(k.batt_pct)}` : null, k.sats != null ? `${k.sats} uydu` : null].filter(Boolean).join(' · ') : '';
  return h('div', { class: 'card', style: { marginBottom: '10px', borderLeft: `4px solid ${k.color || '#2f81f7'}` } },
    h('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' } },
      renkNokta(k.color), h('b', { style: { fontSize: '16px' } }, k.name),
      rozet(k.online, k.sessions ? 'Çevrimdışı' : 'Hiç bağlanmadı'),
      dron && k.online && !k.telemetry ? h('span', { class: 'badge yellow', title: 'Köprü bağlı ancak drondan veri gelmiyor' }, 'Telemetri yok') : null,
      !dron && k.online && k.status && k.status !== 'canli' ? h('span', { class: 'badge yellow', title: k.detail || '' }, { kare_yok: 'Görüntü yok', basliyor: 'Kaynak açılıyor', bekliyor: 'Bekliyor', hata: 'Kaynak hatası', h265: 'H.265 kaynak' }[k.status] || k.status) : null,
      h('span', { class: 'small muted' }, alt),
      h('span', { style: { flex: '1' } }),
      h('div', { class: 'pill-group' },
        h('button', { class: 'btn sm', onclick: () => gecmis(tur, k).catch(toastError) }, 'Geçmiş'),
        k.can_edit ? h('button', { class: 'btn sm', onclick: () => duzenle(tur, k, yukle) }, 'Düzenle') : null,
        k.can_edit ? h('button', { class: 'btn sm danger', onclick: async () => {
          if (!await confirmDialog('Kaydı sil', `${k.name} silinsin mi? Bağlantı geçmişi de silinir; köprü programındaki kart çalışmaz hâle gelir.`, { okLabel: 'Sil', danger: true })) return;
          await api.del(`/api/gcs/${tur}/${k.id}`).catch(toastError); toast('Silindi'); yukle();
        } }, 'Sil') : null)),
    h('div', { style: { display: 'flex', gap: '18px', flexWrap: 'wrap', margin: '10px 0 0' } },
      bilgi('Bağlantı başlangıcı', k.online ? zaman(k.connected_at) : '—'), bilgi('Bu bağlantı', k.online ? sure(k.connected_s) : '—'),
      bilgi('Toplam bağlı süre', sure(k.total_s)), bilgi('Bağlantı sayısı', String(k.sessions || 0)), bilgi('Kopma sayısı', String(k.drops || 0)),
      bilgi('Son görülme', k.online ? 'şimdi' : zaman(k.last_seen)),
      canli ? bilgi('Canlı', canli) : null, k.host ? bilgi('Köprü', k.host) : null),
    h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center', marginTop: '12px', paddingTop: '10px', borderTop: '1px solid var(--border, rgba(127,127,127,.2))' } },
      h('span', { class: 'small muted' }, dron ? 'Ekranlar (her biri ayrı monitöre taşınabilir):' : 'Ekran:'),
      dron ? EKRANLAR.map(([e, ad, no]) => h('button', { class: 'btn sm primary', title: `${ad} ekranını ayrı pencerede aç`, onclick: () => ekranAc(e, `d=${k.id}`) }, `${no} · ${ad}`))
        : h('button', { class: 'btn sm primary', onclick: () => ekranAc('kamera', `k=${k.id}`) }, 'Kamera görüntüsü'),
      dron ? h('button', { class: 'btn sm', title: 'Beş ekranı birden açar (tarayıcı açılır pencere izni isteyebilir)', onclick: () => EKRANLAR.forEach(([e]) => ekranAc(e, `d=${k.id}`)) }, 'Tümünü aç') : null));
}

function indirmeKarti(root, meta) {
  const govde = h('div');
  const yukle = async () => {
    const a = await api.get('/api/gcs/app').catch(() => ({ version: null, files: [] }));
    clear(govde,
      h('div', { style: { display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } },
        h('div', { style: { flex: '1', minWidth: '240px' } },
          h('b', null, 'Yer Kontrol Köprüsü (Windows)'), a.version ? h('span', { class: 'badge blue', style: { marginLeft: '8px' } }, `v${a.version}`) : null,
          h('div', { class: 'small muted', style: { marginTop: '4px' } }, 'Dron ve kamerayı Hepgo’ya bağlayan masaüstü programı. İndirip çalıştırın, Hepgo kullanıcı adınız ve şifrenizle giriş yapın; “Dron Ekle” / “Yeni Kamera” ile kayıt oluşturup ▶ ile bağlayın. Kayıt burada kendiliğinden çevrimiçi görünür.')),
        a.files.length ? a.files.map(f => h('a', { class: 'btn primary', href: f.url, download: f.name, title: f.sha256 ? `SHA-256: ${f.sha256}` : '' }, `İndir · ${f.name} (${boyut(f.size)})`))
          : h('span', { class: 'badge yellow', style: { whiteSpace: 'normal' } }, 'Kurulum dosyası henüz yüklenmedi'),
        meta.sysadmin ? h('button', { class: 'btn', onclick: () => {
          const surum = h('input', { class: 'input', placeholder: '1.0.0', value: '' }), dosya = h('input', { type: 'file', accept: '.exe' }), ilerleme = h('div', { class: 'small muted' });
          modal({ title: 'Kurulum dosyası yükle', body: h('div', null, field('Sürüm', surum, 'Örn. 1.0.0'), field('Dosya (.exe)', dosya, 'GitHub Actions “yer-kontrol” iş akışının ürettiği kurulum / taşınabilir exe.'), ilerleme),
            actions: [{ label: 'Vazgeç' }, { label: 'Yükle', class: 'primary', onClick: async () => {
              if (!/^\d+\.\d+\.\d+$/.test(surum.value.trim()) || !dosya.files[0]) { toast('Sürüm (1.0.0) ve dosya gerekli', 'err'); return true; }
              const fd = new FormData(); fd.append('version', surum.value.trim()); fd.append('file', dosya.files[0]);
              try { await upload('/api/gcs/app', fd, p => { ilerleme.textContent = `Yükleniyor… %${p || 0}`; }); } catch (e) { toastError(e); return true; }
              toast('Kurulum dosyası yüklendi'); yukle();
            } }] });
        } }, 'Dosya yükle') : null));
  };
  root.append(h('div', { class: 'card', style: { marginBottom: '14px' } }, govde));
  return yukle();
}

export async function render(view, params) {
  const meta = await api.get('/api/gcs/meta');
  const sekmeler = [meta.drones ? ['drones', 'Dronlar'] : null, meta.cameras ? ['cameras', 'Kameralar'] : null].filter(Boolean);
  let cur = String(params[0] || '').split('?')[0];
  if (!sekmeler.some(([k]) => k === cur)) cur = sekmeler[0] ? sekmeler[0][0] : '';
  const liste = h('div'), ust = h('div');
  clear(view, pageHead('Yer Kontrol', { back: '#/', sub: 'Tek dronun uçuşunu ve kamerasını çoklu ekranla izleme',
    tabs: sekmeler.length > 1 ? segmented(sekmeler, cur, k => { location.hash = `#/gcs/${k}`; }, { tabs: true }) : null }), ust, liste);
  if (!cur) { clear(liste, h('div', { class: 'card empty' }, 'Bu modülde yetkili olduğunuz bir bölüm yok.')); return; }
  await indirmeKarti(ust, meta);
  let imza = '';
  const yukle = async () => {
    const v = await api.get(`/api/gcs/${cur}`), kayitlar = Array.isArray(v) ? v : (v[cur] || v.items || []);
    const yeni = JSON.stringify(kayitlar);
    if (yeni === imza) return; imza = yeni;
    clear(liste, kayitlar.length ? kayitlar.map(k => satir(cur, k, () => { imza = ''; return yukle(); }))
      : h('div', { class: 'card empty' }, cur === 'drones'
        ? 'Henüz dron kaydı yok. Yer Kontrol Köprüsü programını indirip çalıştırın; “Dron Ekle” ile oluşturduğunuz kayıt burada görünür.'
        : 'Henüz kamera kaydı yok. Yer Kontrol Köprüsü programında “Yeni Kamera” ile oluşturduğunuz kayıt burada görünür.'));
  };
  await yukle().catch(e => clear(liste, h('div', { class: 'card empty' }, `Liste alınamadı: ${e.message || e}`)));
  every(2000, () => { if (!document.querySelector('.modal-back')) yukle().catch(() => {}); });
}
