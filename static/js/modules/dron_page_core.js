// Dron izleme sayfası — SAF yardımcılar (DOM yok; tests/test_dron_page.mjs): veri kutusu kataloğu, değer biçimleme, tercih kaydı.
// Alan adları sunucunun durum paketindendir (app/drone_hub.py DroneState.d). Varsayılan kutular kullanıcının örnek verdiği
// Mission Planner "Flight DATA" hızlı görünümündeki temel verilerdir (aynı sıra).

export const STORE_KEY = 'hepgo.dron.sayfa';
export const LAYOUTS = { yan: 'HUD solda · veriler sağda', ust: 'HUD üstte · veriler altta', veri: 'Yalnız veriler', hud: 'Yalnız HUD' };
export const SIZES = { kucuk: 130, orta: 170, buyuk: 240 };   // kutu en küçük genişliği (px)

const R = 6371000, rad = d => d * Math.PI / 180;
/** İki konum arası yer mesafesi (m); eksik veri → null. */
export function distance(lat1, lon1, lat2, lon2) {
  if ([lat1, lon1, lat2, lon2].some(v => v == null || !Number.isFinite(Number(v)))) return null;
  const a = Math.sin(rad(lat2 - lat1) / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(rad(lon2 - lon1) / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
}
const GPS_FIX = { 0: 'GPS YOK', 1: 'FIX YOK', 2: '2D', 3: '3D', 4: 'DGPS', 5: 'RTK FLOAT', 6: 'RTK FIX' };

/** key → {label (TR kaynak metin), unit, color, dec (ondalık), get(state) → sayı | metin | null, text?} */
export const WIDGETS = {
  alt_rel:    { label: 'İrtifa', unit: 'm', color: '#e89cf0', dec: 2, get: s => s.alt_rel },
  groundspeed:{ label: 'Yer hızı', unit: 'm/s', color: '#f0a03c', dec: 2, get: s => s.groundspeed },
  sats:       { label: 'Uydu sayısı', unit: '', color: '#38c8c8', dec: 0, get: s => s.sats },
  climb:      { label: 'Dikey hız', unit: 'm/s', color: '#ff7b6b', dec: 2, get: s => (s.climb != null ? s.climb : (s.vz != null ? -s.vz : null)) },
  airspeed:   { label: 'Hava hızı', unit: 'm/s', color: '#57d657', dec: 2, get: s => s.airspeed },
  hdop:       { label: 'GPS HDOP', unit: '', color: '#4a8cff', dec: 2, get: s => s.hdop },
  flight_s:   { label: 'Havada süre', unit: 'sn', color: '#f2d66b', dec: 0, get: s => s.flight_s },
  mah:        { label: 'Kullanılan batarya', unit: 'mAh', color: '#6f7dff', dec: 0, get: s => s.mah },
  lat:        { label: 'Enlem', unit: '°', color: '#f0c040', dec: 6, get: s => s.lat },
  lon:        { label: 'Boylam', unit: '°', color: '#f2ee4a', dec: 6, get: s => s.lon },
  volt:       { label: 'Batarya voltajı', unit: 'V', color: '#3ed8e8', dec: 2, get: s => s.volt },
  throttle:   { label: 'Gaz', unit: '%', color: '#f0b8d0', dec: 0, get: s => s.throttle },
  rpm:        { label: 'RPM', unit: '', color: '#ff5a3c', dec: 0, get: s => s.rpm },
  home_dist:  { label: 'Eve uzaklık', unit: 'm', color: '#5ee05e', dec: 2, get: s => distance(s.lat, s.lon, s.home_lat, s.home_lon) },
  dist_m:     { label: 'Kat edilen mesafe', unit: 'm', color: '#ff6ee0', dec: 2, get: s => s.dist_m },
  wp_dist:    { label: 'Hedef noktaya uzaklık', unit: 'm', color: '#c8d0f0', dec: 0, get: s => s.wp_dist },
  // --- isteğe bağlı ekler ---
  alt:        { label: 'İrtifa (deniz seviyesi)', unit: 'm', color: '#d0a0ff', dec: 1, get: s => s.alt },
  hdg:        { label: 'Yön', unit: '°', color: '#8fd3ff', dec: 0, get: s => (s.hdg != null ? s.hdg : s.yaw) },
  roll:       { label: 'Yatış', unit: '°', color: '#ffb48a', dec: 1, get: s => s.roll },
  pitch:      { label: 'Yunuslama', unit: '°', color: '#a8e6a1', dec: 1, get: s => s.pitch },
  curr:       { label: 'Akım', unit: 'A', color: '#ffd166', dec: 1, get: s => s.curr },
  batt_pct:   { label: 'Batarya', unit: '%', color: '#7be07b', dec: 0, get: s => s.batt_pct },
  power:      { label: 'Güç', unit: 'W', color: '#ff9f5a', dec: 0, get: s => (s.volt != null && s.curr != null ? s.volt * s.curr : null) },
  mission:    { label: 'Görev noktası', unit: '', color: '#b8c4ff', text: true, get: s => (s.mission_seq != null ? `${s.mission_seq}${s.mission_count ? ` / ${s.mission_count}` : ''}` : null) },
  mode:       { label: 'Uçuş kipi', unit: '', color: '#ffffff', text: true, get: s => s.mode },
  armed:      { label: 'Motor durumu', unit: '', color: '#ff8a80', text: true, get: s => (s.armed == null ? null : s.armed ? 'ARMED' : 'DISARMED') },
  fix:        { label: 'GPS durumu', unit: '', color: '#7fe0d0', text: true, get: s => (s.fix == null ? null : GPS_FIX[s.fix] || String(s.fix)) },
};
export const DEFAULT_WIDGETS = ['alt_rel', 'groundspeed', 'sats', 'climb', 'airspeed', 'hdop', 'flight_s', 'mah', 'lat', 'lon', 'volt', 'throttle', 'rpm',
  'home_dist', 'dist_m', 'wp_dist'];

/** Kutu metni: sayı yerel biçimde sabit ondalıkla ("2,62"), metin olduğu gibi, veri yoksa "—". */
export function widgetValue(key, state, lang = 'tr') {
  const w = WIDGETS[key];
  if (!w || !state) return '—';
  let v;
  try { v = w.get(state); } catch { v = null; }
  if (v == null || v === '') return '—';
  if (w.text) return String(v);
  const n = Number(v);
  if (!Number.isFinite(n)) return '—';
  try { return n.toLocaleString(lang, { minimumFractionDigits: w.dec, maximumFractionDigits: w.dec, useGrouping: false }); } catch { return n.toFixed(w.dec); }
}

/** Kayıtlı tercih metni → geçerli tercih nesnesi (bozuk / eksik alanlar varsayılana döner; bilinmeyen kutular atılır). */
export function loadPrefs(raw) {
  let p = null;
  try { p = raw ? JSON.parse(raw) : null; } catch { p = null; }
  p = p && typeof p === 'object' ? p : {};
  const widgets = Array.isArray(p.widgets) ? [...new Set(p.widgets.filter(k => typeof k === 'string' && WIDGETS[k]))] : [...DEFAULT_WIDGETS];
  const cams = {};
  if (p.cams && typeof p.cams === 'object') for (const [k, v] of Object.entries(p.cams)) if (/^\d+$/.test(k) && Number.isInteger(v) && v >= 0) cams[k] = v;
  return { layout: LAYOUTS[p.layout] ? p.layout : 'yan', size: SIZES[p.size] ? p.size : 'orta', widgets, cams };
}
export const savePrefs = p => JSON.stringify({ layout: p.layout, size: p.size, widgets: p.widgets, cams: p.cams });

/** Kutuyu ekler (sona) ya da çıkarır; yeni tercih nesnesi döner. */
export function toggleWidget(p, key, on) {
  if (!WIDGETS[key]) return p;
  const has = p.widgets.includes(key);
  if (on === has) return p;
  return { ...p, widgets: on ? [...p.widgets, key] : p.widgets.filter(k => k !== key) };
}
/** Sürükle-bırak: `key` kutusunu `before` kutusunun yerine taşır (aşağı taşırken sonrasına, yukarı taşırken öncesine). */
export function moveWidget(p, key, before) {
  const from = p.widgets.indexOf(key), to = p.widgets.indexOf(before);
  if (from < 0 || to < 0 || from === to) return p;
  const list = [...p.widgets];
  list.splice(from, 1);
  list.splice(to, 0, key);
  return { ...p, widgets: list };
}

/** Uçuşun telemetri köprüsü: sanal dronda sunucudaki SITL (-dron kimliği), gerçekte atanmış köprü; yoksa null. */
export function bridgeOf(flight) {
  if (!flight) return null;
  if (flight.sim_bridge_id != null) return Number(flight.sim_bridge_id);
  return flight.bridge_id != null ? Number(flight.bridge_id) : null;
}
/** Uçuşun sysid'i; atanmamışsa o köprüde görülen ilk (en küçük) sysid. keys: `${bridge}:${sysid}` listesi. */
export function pickSysid(flight, keys) {
  if (flight && flight.sysid != null) return Number(flight.sysid);
  const bid = bridgeOf(flight);
  if (bid == null) return null;
  const seen = keys.filter(k => k.startsWith(`${bid}:`)).map(k => Number(k.split(':')[1])).filter(Number.isFinite).sort((a, b) => a - b);
  return seen.length ? seen[0] : null;
}

// ---- bağlantı zaman çizgisi: drondan gelen paket sayısı (durum paketindeki birikimli sayaç state.pkt) → paket/sn ----
export const LINK_WINDOW = 120;   // sn (saniyede bir örnek)
export const newLinkSeries = () => ({ last: null, at: null, points: [], seen: false, lostAt: null });
/** Saniyelik örnek: sayaç farkı / süre. Durum gelmiyorsa (pkt değişmedi / null) 0 → çizgi sıfıra iner. Sayaç geri giderse
 *  (sanal dron yeniden başladı) o örnek 0. `seen`: en az bir kez paket görüldü; `lostAt`: kesintinin başladığı an (ms) | null. */
export function linkSample(s, pkt, now) {
  const p = pkt == null || !Number.isFinite(Number(pkt)) ? null : Number(pkt);
  const dt = s.at == null ? 1 : Math.max(0.25, (now - s.at) / 1000);
  let rate = 0;
  if (p != null && s.last != null && p >= s.last) rate = (p - s.last) / dt;
  if (p != null) { if (s.last != null && p > s.last) s.seen = true; s.last = p; }
  s.at = now;
  s.points.push(rate);
  if (s.points.length > LINK_WINDOW) s.points.shift();
  if (rate > 0) s.lostAt = null; else if (s.seen && s.lostAt == null) s.lostAt = now;
  return rate;
}

export const EN = {
  'BAĞLANTI': 'LINK', 'paket/sn': 'pkt/s', 'KESİK': 'LOST', 'veri bekleniyor': 'waiting for data',
  'Drondan gelen paket sayısı (son 2 dk). Çizgi sıfıra inerse bağlantı kesilmiştir.': 'Packets received from the drone (last 2 min). A flat zero line means the link is lost.',
  'HUD solda · veriler sağda': 'HUD left · data right', 'HUD üstte · veriler altta': 'HUD top · data below', 'Yalnız veriler': 'Data only', 'Yalnız HUD': 'HUD only',
  'İrtifa': 'Altitude', 'Yer hızı': 'Ground speed', 'Uydu sayısı': 'Sat count', 'Dikey hız': 'Vertical speed', 'Hava hızı': 'Airspeed', 'Havada süre': 'Time in air',
  'Kullanılan batarya': 'Battery used', 'Enlem': 'Latitude', 'Boylam': 'Longitude', 'Batarya voltajı': 'Battery voltage', 'Gaz': 'Throttle', 'Eve uzaklık': 'Dist to home',
  'Kat edilen mesafe': 'Dist traveled', 'Hedef noktaya uzaklık': 'Dist to WP', 'İrtifa (deniz seviyesi)': 'Altitude (MSL)', 'Yön': 'Heading', 'Yatış': 'Roll',
  'Yunuslama': 'Pitch', 'Akım': 'Current', 'Batarya': 'Battery', 'Güç': 'Power', 'Görev noktası': 'Waypoint', 'Uçuş kipi': 'Flight mode', 'Motor durumu': 'Arm state',
  'GPS durumu': 'GPS status', 'GPS HDOP': 'GPS HDOP', 'RPM': 'RPM', 'sn': 's', 'Görünüm': 'View', 'Kamera': 'Camera', 'Kutu boyutu': 'Tile size', 'Küçük': 'Small', 'Orta': 'Medium', 'Büyük': 'Large',
  'Veri ekle': 'Add data', 'Gösterilecek veriler': 'Data to show', 'Varsayılana dön': 'Reset to default', 'Kapat': 'Close', 'Kutuyu kaldır': 'Remove tile',
  '— kamera yok —': '— no camera —', 'Tam ekran': 'Full screen', 'Dron': 'Drone', 'Dron izleme': 'Drone monitor', 'CANLI': 'LIVE', 'VERİ GELMİYOR': 'NO DATA',
  'BAĞLI DEĞİL': 'NOT CONNECTED', 'Veri kutusu yok. Sağ üstteki "Veri ekle" ile ekleyin.': 'No data tiles. Add some with "Add data" at the top right.',
  'Görev seçilmedi. Bu sayfa Canlı Uçuş ekranındaki dron kartından açılır.': 'No task selected. This page opens from a drone card on the Live Flight screen.',
  'Görev bilgisi alınamadı.': 'Could not load the task.', 'Bu görevde dron yok.': 'This task has no drones.',
};
