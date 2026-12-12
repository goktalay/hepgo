// Yer Kontrol · Kamera ekranı: ekran.html?e=kamera&k=<Yer Kontrol kamera no> — kameranın canlı görüntüsü tam ekran (Dron Yönetimi oynatıcısı; HUD yok).
// Dron veri kanalını kullanmaz (kanalsiz): başlıktaki ad / durum buradan, /api/gcs/cameras kaydından yönetilir.
import { createPlayer } from '/static/js/modules/drone_camera.js';
export const baslik = 'KAMERA';
export const kanalsiz = true;

const STIL = `
.yk-kam{position:absolute;inset:0;background:#000;display:flex;align-items:center;justify-content:center}
.yk-kam .drc-player{width:100%;height:100%;border-radius:0;border:0}
.yk-kam .drc-player video,.yk-kam .drc-player .drc-snap{width:100%;height:100%;object-fit:contain;background:#000}
`;
const $ = id => document.getElementById(id);

export function init(kok, ctx) {
  ctx.css(STIL);
  const kid = Number(ctx.params.get('k')) || 0;
  const sar = document.createElement('div'); sar.className = 'yk-kam'; kok.appendChild(sar);
  const bos = (b, m) => { sar.innerHTML = ''; const d = document.createElement('div'); d.className = 'yk-bos'; const x = document.createElement('b'), y = document.createElement('span'); x.textContent = b; y.textContent = m; d.append(x, y); sar.appendChild(d); };
  if (!kid) { bos('Kamera seçilmedi', 'Ekranı Yer Kontrol › Kameralar satırından açın.'); return; }
  const durum = $('yk-durum'); durum.hidden = false;
  let oynatici = null, kameraNo = null, misafir = false;
  async function yenile() {
    let liste;
    try {
      let r = misafir ? null : await fetch('/api/gcs/cameras', { credentials: 'same-origin' });
      if (!r || r.status === 401 || r.status === 403) {      // Hepgo oturumu yok: misafir erişimi (/yer-kontrol) denenir
        const m = await fetch('/api/gcs/guest/cameras', { credentials: 'same-origin' });
        if (m.ok) { r = m; misafir = true; }
        else {
          if (oynatici) { oynatici.stop(); oynatici = null; }
          if (misafir) { bos('Oturum kapalı', 'Erişiminiz sona ermiş ya da oturumunuz kapanmış olabilir. Giriş sayfasından yeniden girin.'); return; }
          bos('Yetki yok', 'Oturum açmış olmanız ve Yer Kontrol › Kameralar yetkiniz olması gerekir.'); return;
        }
      }
      liste = await r.json();
    } catch { durum.textContent = 'SUNUCU YOK'; durum.className = 'yk-rozet kapali'; return; }
    const k = (liste.cameras || liste || []).find(x => x.id === kid);
    if (!k) { if (oynatici) { oynatici.stop(); oynatici = null; } bos('Kamera kaydı bulunamadı', 'Kayıt silinmiş olabilir.'); return; }
    document.documentElement.style.setProperty('--dron', k.color || '#2f81f7');
    $('yk-ad').textContent = k.name; $('yk-tip').textContent = (k.kind_text || '') + (k.resolution && k.resolution !== 'kaynak' ? ' · ' + k.resolution : '');
    durum.textContent = k.online ? 'ÇEVRİMİÇİ' : 'ÇEVRİMDIŞI'; durum.className = 'yk-rozet ' + (k.online ? 'acik' : 'kapali');
    $('yk-ek').textContent = k.online && k.connected_s ? 'Bağlı: ' + ctx.fmt.sure(k.connected_s) : '';
    document.title = k.name + ' · KAMERA';
    if (k.camera_id && (!oynatici || kameraNo !== k.camera_id)) {
      if (oynatici) oynatici.stop();
      sar.innerHTML = ''; kameraNo = k.camera_id;
      oynatici = createPlayer({ cameraId: k.camera_id, hud: false, autostart: true, ...(misafir ? { watchPath: `/ws/gcs/guest/video?k=${kid}`, snapshotUrl: `/api/gcs/guest/cameras/${kid}/snapshot.jpg` } : {}) }); sar.appendChild(oynatici.el);
    }
  }
  yenile(); setInterval(yenile, 5000);
}
