// Dron izleme sayfası çekirdeği (static/js/modules/dron_page_core.js): kutu kataloğu, biçimleme, tercih kaydı, köprü/sysid seçimi.
import assert from 'node:assert/strict';
import { DEFAULT_WIDGETS, EN, LAYOUTS, LINK_WINDOW, SIZES, WIDGETS, bridgeOf, distance, linkSample, newLinkSeries, loadPrefs, moveWidget, pickSysid, savePrefs, toggleWidget, widgetValue } from '../static/js/modules/dron_page_core.js';

// varsayılan kutular: kullanıcının örnek ekranındaki 16 temel veri, hepsi katalogda
assert.equal(DEFAULT_WIDGETS.length, 16);
for (const k of DEFAULT_WIDGETS) assert.ok(WIDGETS[k], k);
for (const [k, w] of Object.entries(WIDGETS)) { assert.ok(w.label && w.color && typeof w.get === 'function', k); assert.ok(EN[w.label], `EN çevirisi yok: ${w.label}`); }
for (const v of Object.values(LAYOUTS)) assert.ok(EN[v], v);

// biçimleme: örnek ekrandaki gibi virgüllü sabit ondalık; veri yoksa —
const st = { alt_rel: 2.618, groundspeed: 0.13, sats: 30, climb: -0.01, hdop: 0.47, flight_s: 13778, mah: 3044, volt: 15.28, throttle: 30, rpm: -1,
  lat: 40.18, lon: 33.33, home_lat: 40.18, home_lon: 33.33, dist_m: 565467.81, wp_dist: 483, mode: 'STABILIZE', armed: true, fix: 3, mission_seq: 2, mission_count: 9, curr: 10 };
assert.equal(widgetValue('alt_rel', st, 'tr'), '2,62');
assert.equal(widgetValue('groundspeed', st, 'tr'), '0,13');
assert.equal(widgetValue('sats', st, 'tr'), '30');
assert.equal(widgetValue('climb', st, 'tr'), '-0,01');
assert.equal(widgetValue('dist_m', st, 'tr'), '565467,81');
assert.equal(widgetValue('alt_rel', st, 'en'), '2.62');
assert.equal(widgetValue('airspeed', st, 'tr'), '—');
assert.equal(widgetValue('alt_rel', null, 'tr'), '—');
assert.equal(widgetValue('yok', st, 'tr'), '—');
assert.equal(widgetValue('home_dist', st, 'tr'), '0,00');
assert.equal(widgetValue('mode', st), 'STABILIZE');
assert.equal(widgetValue('armed', st), 'ARMED');
assert.equal(widgetValue('fix', st), '3D');
assert.equal(widgetValue('mission', st), '2 / 9');
assert.equal(widgetValue('power', st, 'tr'), '153');
assert.equal(widgetValue('climb', { vz: 1.5 }, 'tr'), '-1,50');   // climb yoksa -vz (NED)
const d = distance(40, 33, 40.001, 33);
assert.ok(d > 110 && d < 112, d);
assert.equal(distance(40, 33, null, 33), null);

// tercih kaydı: bozuk girdi varsayılana döner; bilinmeyen kutu / geçersiz alan atılır; gidiş-dönüş korunur
let p = loadPrefs(null);
assert.deepEqual(p, { layout: 'yan', size: 'orta', widgets: DEFAULT_WIDGETS, cams: {} });
assert.deepEqual(loadPrefs('{bozuk'), p);
p = loadPrefs(JSON.stringify({ layout: 'x', size: 'dev', widgets: ['volt', 'yok', 'volt', 7, 'lat'], cams: { 14: 3, a: 1, 15: -2, 16: '4' } }));
assert.deepEqual(p, { layout: 'yan', size: 'orta', widgets: ['volt', 'lat'], cams: { 14: 3 } });
assert.deepEqual(loadPrefs(JSON.stringify({ widgets: [] })).widgets, []);   // kullanıcı hepsini kaldırdıysa boş kalır
assert.deepEqual(loadPrefs(savePrefs({ layout: 'ust', size: 'buyuk', widgets: ['rpm'], cams: { 5: 2 } })), { layout: 'ust', size: 'buyuk', widgets: ['rpm'], cams: { 5: 2 } });
assert.ok(SIZES.kucuk < SIZES.orta && SIZES.orta < SIZES.buyuk);

// ekle / çıkar / sırala
p = { layout: 'yan', size: 'orta', widgets: ['a1'].filter(() => false).concat(['volt', 'lat', 'lon']), cams: {} };
assert.deepEqual(toggleWidget(p, 'rpm', true).widgets, ['volt', 'lat', 'lon', 'rpm']);
assert.equal(toggleWidget(p, 'volt', true), p);
assert.deepEqual(toggleWidget(p, 'lat', false).widgets, ['volt', 'lon']);
assert.equal(toggleWidget(p, 'yok', true), p);
assert.deepEqual(moveWidget(p, 'lon', 'volt').widgets, ['lon', 'volt', 'lat']);
assert.deepEqual(moveWidget(p, 'volt', 'lon').widgets, ['lat', 'lon', 'volt']);
assert.equal(moveWidget(p, 'volt', 'volt'), p);
assert.equal(moveWidget(p, 'yok', 'volt'), p);

// köprü / sysid: sanal dron sunucudaki SITL (-dron kimliği), gerçek dron atanmış köprü
assert.equal(bridgeOf({ sim_bridge_id: -14, bridge_id: null }), -14);
assert.equal(bridgeOf({ sim_bridge_id: null, bridge_id: 3 }), 3);
assert.equal(bridgeOf({ sim_bridge_id: null, bridge_id: null }), null);
assert.equal(bridgeOf(null), null);
assert.equal(pickSysid({ bridge_id: 3, sysid: 7 }, ['3:8']), 7);
assert.equal(pickSysid({ bridge_id: 3, sysid: null }, ['3:8', '3:2', '4:1']), 2);
assert.equal(pickSysid({ sim_bridge_id: -14, sysid: null }, ['-14:1', '3:2']), 1);
assert.equal(pickSysid({ bridge_id: 3, sysid: null }, ['4:1']), null);
// bağlantı zaman çizgisi: birikimli paket sayacı → paket/sn; kesintide sıfır; sayaç geri giderse 0
{
  const s = newLinkSeries();
  assert.equal(linkSample(s, null, 1000), 0);          // henüz durum yok
  assert.equal(s.seen, false); assert.equal(s.lostAt, null);
  assert.equal(linkSample(s, 100, 2000), 0);           // ilk sayaç: fark bilinmez
  assert.equal(linkSample(s, 140, 3000), 40);
  assert.equal(s.seen, true);
  assert.equal(linkSample(s, 200, 5000), 30);          // 2 sn'de 60 paket
  assert.equal(linkSample(s, 200, 6000), 0);           // durum gelmedi → kesinti başlar
  assert.equal(s.lostAt, 6000);
  assert.equal(linkSample(s, 200, 7000), 0);
  assert.equal(s.lostAt, 6000);                        // kesinti başlangıcı korunur
  assert.equal(linkSample(s, 250, 8000), 50);          // geri geldi
  assert.equal(s.lostAt, null);
  assert.equal(linkSample(s, 5, 9000), 0);             // sayaç geri gitti (sanal dron yeniden başladı)
  assert.equal(linkSample(s, 25, 10000), 20);
  assert.deepEqual(s.points, [0, 0, 40, 30, 0, 0, 50, 0, 20]);
  for (let i = 0; i < LINK_WINDOW + 30; i++) linkSample(s, 25 + i, 11000 + i * 1000);
  assert.equal(s.points.length, LINK_WINDOW);
  assert.ok(EN['BAĞLANTI'] && EN['paket/sn'] && EN['KESİK']);
}
console.log('dron izleme sayfası çekirdek testleri geçti.');
