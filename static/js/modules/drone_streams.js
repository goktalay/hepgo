// Dron Yönetimi › Kameralar › Canlı Yayın (RTMP). Köprü gerektirmeyen yayın yolu: DJI kumanda (RC 2 / RC Pro / DJI Fly "Canlı yayın › RTMP"),
// OBS ya da RTMP gönderebilen herhangi bir cihaz, burada üretilen RTMP adresine yayın yapar; sunucu görüntüyü yeniden kodlamadan HLS'e çevirir ve
// /yayin/<belirteç> linkinden (oturumsuz, herkese açık) izletir. Arka uç: app/live_rtmp.py + /api/drone/streams (yetki 'drone.cameras').
// RTMP adresi yayın anahtarını içerir → yalnız yazma yetkisi olanlara gelir; izleme linki anahtardan bağımsızdır (ayrı yenilenir).
import { api } from '../api.js';
import { clear, confirmDialog, every, field, h, modal, toast, t as tr } from '../ui.js';

const sure = s => { s = Math.max(0, Math.round(s || 0)); const d = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return d ? `${d} sa ${m} dk` : m ? `${m} dk ${s % 60} sn` : `${s} sn`; };
const boyut = b => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b >= 1e6 ? `${(b / 1e6).toFixed(0)} MB` : `${Math.round((b || 0) / 1e3)} KB`);

async function kopyala(metin, mesaj) {
  try { await navigator.clipboard.writeText(metin); toast(mesaj); } catch { window.prompt(tr('Kopyalayın'), metin); }
}

function adresKutusu(etiket, deger, mesaj, gizli) {
  const i = h('input', { class: 'input mono', readonly: true, value: deger || '', type: gizli ? 'password' : 'text', style: { flex: '1', minWidth: '0' }, onfocus: e => e.target.select() });
  return h('div', { class: 'field', style: { margin: '0' } }, h('label', null, etiket),
    h('div', { style: { display: 'flex', gap: '6px' } }, i,
      gizli ? h('button', { class: 'btn sm', type: 'button', onclick: e => { i.type = i.type === 'password' ? 'text' : 'password'; e.target.textContent = tr(i.type === 'password' ? 'Göster' : 'Gizle'); } }, 'Göster') : null,
      h('button', { class: 'btn sm primary', type: 'button', onclick: () => kopyala(deger, mesaj) }, 'Kopyala')));
}

function nasil() {
  modal({ title: 'DJI kumandadan canlı yayın nasıl başlatılır?', wide: true, actions: [{ label: 'Kapat' }], body: h('div', null,
    h('ol', { style: { paddingLeft: '20px', lineHeight: '1.7' } },
      h('li', null, 'Bu ekranda “＋ Yeni Yayın” ile bir yayın oluşturun ve RTMP adresini kopyalayın (adresi kumandaya e-posta / mesajla gönderip yapıştırabilirsiniz).'),
      h('li', null, 'Kumandayı internete bağlayın (Wi-Fi ya da telefonunuzun kişisel erişim noktası).'),
      h('li', null, 'DJI Fly kamera görünümünde sağ üstteki “⋯” › İletim (Transmission) › Canlı Yayın Platformları (Live Streaming Platforms) › RTMP’yi açın.'),
      h('li', null, 'RTMP adresi alanına kopyaladığınız adresi yapıştırın; çözünürlük ve bit hızını seçip yayını başlatın. Bağlantınız zayıfsa 720p / 2–3 Mbit seçin.'),
      h('li', null, 'İzleme linkini izleyicilerle paylaşın: yayın başladığında sayfa kendiliğinden açılır, bitince “yayın bekleniyor” ekranına döner.')),
    h('p', { class: 'small muted' }, 'RTMP adresi parola gibidir: bilen herkes bu kayda yayın yapabilir. Sızdığını düşünürseniz “Anahtarı yenile” ile değiştirin. İzleme linki ayrıdır; onu yenilemek kumandadaki adresi etkilemez. Görüntü yeniden kodlanmaz; izleyiciye birkaç saniye gecikmeyle ulaşır.')) });
}

async function form(s, done) {
  const drones = await api.get('/api/drone/drones').catch(() => []);
  const name = h('input', { class: 'input', value: s?.name || '', maxlength: 80, placeholder: 'Örn. Mavic 4 Pro · saha yayını' });
  const drone = h('select', { class: 'input' }, h('option', { value: '' }, '— (bağlı değil)'),
    drones.map(d => h('option', { value: d.id, selected: d.id === s?.drone_id }, `${d.code || ''} · ${d.name || ''}`)));
  const note = h('input', { class: 'input', value: s?.note || '', maxlength: 500 });
  const active = h('input', { type: 'checkbox', checked: s ? s.active : true });
  modal({ title: s ? tr('{name} · canlı yayın', { name: s.name }) : 'Yeni Yayın',
    body: h('div', null, field('Yayın adı', name, 'İzleme sayfasının başlığında görünür.'), field('Bağlı dron (isteğe bağlı)', drone), field('Not', note),
      h('label', { style: { display: 'flex', gap: '8px', alignItems: 'center' } }, active, 'Etkin (pasif kayda yayın yapılamaz, izleme linki çalışmaz)')),
    actions: [{ label: 'Vazgeç' }, { label: 'Kaydet', class: 'primary', onClick: async () => {
      const body = { name: name.value.trim(), drone_id: drone.value ? Number(drone.value) : null, note: note.value.trim() || null, active: active.checked };
      if (!body.name) { toast('Yayın adı gerekli', 'err'); return true; }
      if (s) await api.put(`/api/drone/streams/${s.id}`, body); else await api.post('/api/drone/streams', body);
      toast(s ? 'Yayın kaydı güncellendi' : 'Yayın oluşturuldu'); done();
    } }] });
}

function onizle(s) {
  const f = h('iframe', { src: s.watch_url.replace(/^https?:\/\/[^/]+/, ''), allow: 'fullscreen; autoplay', style: { width: '100%', height: '62vh', border: '0', borderRadius: '8px', background: '#000' } });
  modal({ title: tr('{name} · önizleme', { name: s.name }), wide: true, body: f, actions: [{ label: 'Kapat' }] });
}

export async function streamsCard(root, canWrite) {
  let veri = { ingest: {}, streams: [] };
  const govde = h('div');
  const ciz = () => {
    const g = veri.ingest || {};
    const uyari = !g.enabled ? 'RTMP alımı bu sunucuda kapalı (LIVE_RTMP_PORT tanımlı değil). Yayın kaydı oluşturabilirsiniz, ancak sistem yöneticisi alımı açana kadar kumandadan yayın yapılamaz.'
      : !g.listening ? 'RTMP alım portu açılamadı (port başka bir süreçte olabilir). Sunucu günlüğüne bakın.'
        : !g.ffmpeg ? 'Sunucuda ffmpeg bulunamadı; gelen yayın izleme linkine çevrilemez.' : '';
    clear(govde,
      uyari ? h('div', { class: 'badge yellow', style: { display: 'block', whiteSpace: 'normal', padding: '8px 10px', marginBottom: '10px' } }, uyari) : null,
      veri.streams.length ? veri.streams.map(s => {
        const d = s.status || {}, b = d.info || {};
        return h('div', { class: 'card', style: { marginBottom: '10px' } },
          h('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap', marginBottom: '8px' } },
            h('b', null, s.name),
            !s.active ? h('span', { class: 'badge gray' }, 'Pasif') : d.live ? h('span', { class: 'badge red' }, '● CANLI') : d.publishing ? h('span', { class: 'badge yellow' }, 'Bağlanıyor') : h('span', { class: 'badge gray' }, 'Yayın yok'),
            s.drone_code ? h('span', { class: 'small muted' }, `${s.drone_code} · ${s.drone_name || ''}`) : null,
            d.publishing ? h('span', { class: 'small muted' }, [b.width ? `${b.width}×${b.height}` : null, b.fps ? `${Math.round(b.fps)} fps` : null, `${b.kbps || 0} kbit/sn`, sure(b.seconds), tr('{n} izleyici', { n: d.viewers || 0 })].filter(Boolean).join(' · '))
              : h('span', { class: 'small muted' }, s.last_live_at ? tr('Son yayın: {t} · toplam {s} · {b}', { t: String(s.last_live_at).slice(0, 16).replace('T', ' '), s: sure(s.total_seconds), b: boyut(s.total_bytes) }) : 'Henüz yayın yapılmadı'),
            h('span', { style: { flex: '1' } }),
            h('div', { class: 'pill-group' },
              s.active ? h('button', { class: 'btn sm primary', onclick: () => onizle(s) }, 'Önizle') : null,
              h('a', { class: 'btn sm', href: s.watch_url, target: '_blank', rel: 'noopener' }, 'İzleme sayfası'),
              canWrite ? h('button', { class: 'btn sm', onclick: () => form(s, yukle) }, 'Düzenle') : null,
              canWrite ? h('button', { class: 'btn sm', title: 'Yeni RTMP adresi üretir; kumandadaki eski adres çalışmaz, süren yayın düşer', onclick: async () => {
                if (!await confirmDialog('Anahtarı yenile', tr('{name} için yeni RTMP adresi üretilsin mi? Kumandaya girilmiş eski adres artık çalışmaz; süren yayın kesilir.', { name: s.name }), { okLabel: 'Yenile', danger: true })) return;
                await api.post(`/api/drone/streams/${s.id}/rekey?what=key`, {}); toast('Yeni RTMP adresi üretildi'); yukle();
              } }, 'Anahtarı yenile') : null,
              canWrite ? h('button', { class: 'btn sm', title: 'Yeni izleme linki üretir; paylaşılmış eski link çalışmaz', onclick: async () => {
                if (!await confirmDialog('İzleme linkini yenile', tr('{name} için yeni izleme linki üretilsin mi? Paylaştığınız eski link artık açılmaz. Kumandadaki RTMP adresi değişmez.', { name: s.name }), { okLabel: 'Yenile', danger: true })) return;
                await api.post(`/api/drone/streams/${s.id}/rekey?what=link`, {}); toast('Yeni izleme linki üretildi'); yukle();
              } }, 'Linki yenile') : null,
              canWrite ? h('button', { class: 'btn sm danger', onclick: async () => {
                if (!await confirmDialog('Yayın kaydını sil', tr('{name} silinsin mi? RTMP adresi ve izleme linki geçersiz olur; süren yayın kesilir.', { name: s.name }), { okLabel: 'Sil', danger: true })) return;
                await api.del(`/api/drone/streams/${s.id}`); toast('Yayın kaydı silindi'); yukle();
              } }, 'Sil') : null)),
          h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '10px' } },
            canWrite ? adresKutusu('RTMP adresi (kumandaya girilecek — gizli tutun)', s.rtmp_url, 'RTMP adresi kopyalandı', true) : null,
            adresKutusu('İzleme linki (paylaşılacak)', s.watch_url, 'İzleme linki kopyalandı', false)),
          s.note ? h('div', { class: 'small muted', style: { marginTop: '6px' } }, s.note) : null);
      }) : h('div', { class: 'card empty' }, 'Henüz yayın yok. Bir yayın oluşturun; verilen RTMP adresini DJI kumandanın (ya da RTMP gönderebilen herhangi bir cihazın) canlı yayın ayarına girin, izleme linkini paylaşın.'));
  };
  const yukle = async () => { veri = await api.get('/api/drone/streams'); ciz(); };
  clear(root,
    h('div', { style: { display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap', marginBottom: '10px' } },
      h('h3', { style: { margin: '0' } }, 'Canlı Yayın (RTMP)'),
      h('span', { class: 'small muted', style: { flex: '1', minWidth: '200px' } }, 'DJI kumanda, OBS vb. RTMP kaynağından gelen görüntü; köprü gerektirmez, internetten herkese açık linkle izlenir.'),
      h('button', { class: 'btn sm', onclick: nasil }, 'Nasıl kullanılır?'),
      canWrite ? h('button', { class: 'btn sm primary', onclick: () => form(null, yukle) }, '＋ Yeni Yayın') : null),
    govde);
  await yukle().catch(e => clear(govde, h('div', { class: 'card empty' }, tr('Canlı yayın listesi alınamadı: {e}', { e: e.message || e }))));
  // adres kutusunda seçim / "Göster" durumu bozulmasın: odak bir girdideyken yeniden çizme
  every(4000, () => { if (!root.contains(document.activeElement) || document.activeElement.tagName !== 'INPUT') yukle().catch(() => {}); });
}
