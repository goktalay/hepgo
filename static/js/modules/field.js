// Saha Yönetimi: görevler; görev detayında Uçuş, Masraf ve Yol alt modülleri; görev yerleri ve araçlar
import { api, fileUrl, uploadChunked, uploadLarge } from '../api.js';
import { icons } from '../icons.js';
import { printTaskForm, printTaskReport } from '../print.js';
import { TASK_STATES, USAGE_TYPES, badge, queuePlate } from '../status.js';
import { segIcon } from '../segicons.js';
import { stockPicker } from '../stockpick.js';
import {
  clear, confirmDialog, dateTimeInput, every, field, fmtDate, fmtDateTime, fmtDuration, fold, h, matches, modal, moduleToolbar, pageHead, pref,
  progressBar, secondsSince, segmented, selectInput, setPref, statStrip, svgIcon, toast, toastError, uploadPanel, localUploadNotice,
  internTag, nameWithIntern, periodFilter, t as tr, FLIGHT_LOG_ACCEPT,
} from '../ui.js';
import { clock } from '../chart.js';
import { qrSvgEl } from '../qr.js';
import { render3D } from './replay3d.js';
import { renderFlight } from './flight.js';
import { logBadge, logFormatBadge, renderReportView } from './tools.js';
import * as droneMod from './drone.js';

const DRONE_PAGES = ['drones', 'live', 'routes', 'bridges'];   // Dron Yönetimi alt sayfaları (#/field/drones …; #/field/live?task=<id>)

// Görev başlatma ekranında gösterilen uyarılar. İhtiyaca göre düzenlenir.
const START_WARNINGS = [
  'Hava durumu ve rüzgâr hızını kontrol edin.',
  'Uçuş bölgesi izinlerinin geçerli olduğundan emin olun.',
  'Batarya ve yedek batarya şarj seviyelerini kontrol edin.',
  'Kumanda ve telemetri bağlantısını test edin.',
  'Ekipteki herkesin koruyucu ekipmanı tam olmalı.',
];
const LAUNCH = { ARAC_USTU: 'Araç Üstü', RAMPA: 'Fırlatma Rampası', TASIYICI_DRON: 'Taşıyıcı Dron' };
const LAUNCH_BADGE = { ARAC_USTU: 'blue', RAMPA: 'purple', TASIYICI_DRON: 'teal' };
const IN_ASSEMBLY = ['MONTAJ', 'SAHADA_MONTAJ'];   // montajı bitmemiş uçak
const TASK_OPEN = ['BASLANGIC', 'GOREVDE'];        // uçuş eklenip kaldırılabilen görev durumları
// Uçuş bağlantısı (field_flights.bridge_id / link / sysid): bağlantı bilgisi dron kaydına değil, görevdeki uçuşa yazılır
const PROTOCOL_TEXT = { mavlink: 'MAVLink', sanal: 'Sanal Dron', dji: 'DJI' };
const LINK_TYPES = [['serial', 'Seri'], ['tcp', 'TCP'], ['udp', 'UDP']];
const LINK_DEFAULT_PORT = { tcp: 5760, udp: 14550 };
const BAUDS = [57600, 115200, 921600, 38400, 19200, 9600];
// Uydu / ücretli hat (TCP-UDP) veri kısıtı: link.rate_pm = dakikadaki telemetri güncellemesi (0 = sınırsız),
// link.video_pm = dakikadaki görüntü karesi (0 = sınırsız canlı). Tahmini saatlik veri (MB) ve Certus ~5 $/MB ile maliyet.
const RATE_OPTS = [[0, 'Sınırsız'], [30, 'Dakikada 30'], [10, 'Dakikada 10'], [5, 'Dakikada 5'], [1, 'Dakikada 1']];
const VIDEO_OPTS = [[0, 'Sınırsız (canlı)'], [6, 'Dakikada 6 kare'], [2, 'Dakikada 2 kare'], [1, 'Dakikada 1 kare']];
const USD_PER_MB = 5;
const rateMbH = pm => (pm ? pm * 60 * 400 / 1e6 : 12);         // SITL ölçümü: dakikada 10 → 0,24 MB/sa (güncelleme ~400 B), sınırsız ≈ 12 MB/sa
const videoMbH = pm => (pm ? pm * 60 * 12000 / 1e6 : 450);     // küçük JPEG ~12 KB; canlı ~1 Mbit/sn ≈ 450 MB/sa
const costText = (rpm, vpm) => {
  const t = rateMbH(rpm), v = videoMbH(vpm), f = n => (n >= 10 ? Math.round(n).toLocaleString('tr') : n.toFixed(n >= 1 ? 1 : 2).replace('.', ','));
  return tr('Tahmini (uydu, ~{usd} $/MB): telemetri {t} MB/sa (~{tc} $), görüntü yalnız izlenirken {v} MB/sa (~{vc} $). Komutlar her zaman anında gider.',
    { usd: USD_PER_MB, t: f(t), tc: f(t * USD_PER_MB), v: f(v), vc: f(v * USD_PER_MB) });
};
const isVirtual = f => (f.protocol || f.drone_protocol) === 'sanal';   // sanal dron: sunucu içi simülatör, köprü gerekmez
// Bağlantı özeti: "UDP 14550" · "TCP 5760" · "Seri /dev/ttyUSB0 @57600"
const linkText = l => (!l?.type ? '' : l.type === 'serial' ? `Seri ${l.serial || '?'} @${l.baud || '?'}`
  : `${String(l.type).toUpperCase()} ${l.port || '?'}${l.rate_pm ? ` · ${l.rate_pm}/dk` : ''}${l.video_pm ? ` · ${l.video_pm} kare/dk` : ''}`);
const tl = v => `${Number(v || 0).toLocaleString('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₺`;
const km = v => (v === null || v === undefined ? '—' : `${Number(v).toLocaleString('tr-TR')} km`);
const isManager = ctx => ctx.user.roles.some(r => r === 'Sistem Yöneticisi' || r === 'Saha Sorumlusu');

// Görevin şoförleri: araç satırlarındaki şoförler (eski görevlerde görev düzeyindeki şoför)
const driverPairs = t => [...(t.driver_id ? [[t.driver_id, t.driver_name]] : []),
  ...t.vehicles.filter(v => v.driver_id).map(v => [v.driver_id, v.driver_name])];
export const driversOf = t => [...new Set(driverPairs(t).map(([, n]) => n))].join(', ');

export async function render(view, params, ctx) {
  if (params[0] === 'report' && params[2] === '3d') return render3D(view, Number(params[1]), `#/field/report/${params[1]}`);
  if (params[0] === 'report') return renderReportView(view, Number(params[1]), '#/field', ctx);
  if (params[0] === 'task') return renderTask(view, Number(params[1]), ctx);
  if (params[0] === 'flight') return renderFlight(view, Number(params[1]), ctx, params[2]);
  if (params[0] === 'places') return renderPlaces(view, ctx, 'locations');
  if (params[0] === 'vehicles') return renderPlaces(view, ctx, 'vehicles');
  if (params[0] === 'flights') { location.replace('#/field'); return; }   // Uçuş Yönetimi alt modülü kaldırıldı: uçuşlar görevin içinden
  // Dron Yönetimi sayfaları sorgu taşıyabilir (#/field/live?task=5 → params[0] 'live?task=5'); sayfa adı '?' öncesidir
  const fp = String(params[0] || '').split('?')[0];
  if (fp === 'live') return droneMod.render(view, params, ctx);   // görevden açılan Canlı Uçuş
  if (DRONE_PAGES.includes(fp)) { location.replace(`#/drone/${params.join('/')}`); return; }   // eski adresler: Dron Yönetimi artık ayrı modül
  return renderList(view, ctx);
}

// ---------- Görev listesi ----------
async function renderList(view, ctx) {
  const manager = isManager(ctx);
  const q = h('input', { class: 'input', type: 'search', placeholder: 'Görev, uçak, kişi, yer ara…', style: { width: '220px' } });
  const status = selectInput(Object.entries(TASK_STATES).map(([k, s]) => [k, s.label]), { all: 'Tüm durumlar' });
  const driver = h('select', { class: 'input' });
  const place = h('select', { class: 'input' });
  const stats = statStrip();
  const body = h('div');
  let tasks = [];
  let available = null;

  const refill = (sel, pairs, all) => {
    const cur = sel.value;
    clear(sel, h('option', { value: '' }, all), pairs.map(([v, l]) => h('option', { value: v, selected: String(v) === cur }, l)));
  };
  const draw = () => {
    const n = k => tasks.filter(t => t.status === k).length;
    const open = tasks.filter(t => !['RAPOR_TAMAMLANDI', 'IPTAL'].includes(t.status));
    stats.set([
      { icon: 'field', label: 'Toplam görev', value: tasks.length },
      { icon: 'production', label: 'Görevde', value: n('GOREVDE'), tone: n('GOREVDE') ? 'ok' : '' },
      { icon: 'warning', label: 'Rapor bekleyen', value: n('GOREV_TAMAMLANDI') + n('BASARISIZ'), tone: n('GOREV_TAMAMLANDI') + n('BASARISIZ') ? 'alert' : '' },
      { icon: 'finance', label: 'Toplam masraf', value: tl(tasks.reduce((a, t) => a + t.expense_total, 0)) },
    ]);
    refill(driver, [...new Map(tasks.flatMap(driverPairs))], 'Tüm şoförler');
    refill(place, [...new Map(tasks.filter(t => t.location_id).map(t => [t.location_id, t.location_name]))], 'Tüm görev yerleri');
    const list = tasks.filter(t => (!status.value || t.status === status.value) &&
      (!driver.value || driverPairs(t).some(([d]) => String(d) === driver.value)) &&
      (!place.value || String(t.location_id) === place.value) &&
      matches(q.value, t.code, t.aircraft, t.lead_name, driversOf(t), t.pilot_name, t.location_name, t.vehicle_plate,
        ...t.staff.map(s => s.full_name), ...t.flights.map(f => f.order_code)));
    // Satır: temel bilgi kalın, ayrıntılar altında küçük yazıyla (kişi adları taşmasın)
    const line = (label, value) => (value ? h('div', { class: 'task-sub' }, h('span', null, `${label}: `), value) : null);
    clear(body, list.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'task-table' },
      h('thead', null, h('tr', null, ['Görev', 'Uçaklar', 'Ekip', 'Görev yeri / araçlar', 'Rapor', 'Oluşturma']
        .map(c => h('th', null, c)))),
      h('tbody', null, list.map(t => h('tr', { class: 'click', onclick: () => { location.hash = `#/field/task/${t.id}`; } },
        h('td', null, h('b', { class: 'mono' }, t.code), h('div', { style: { marginTop: '4px' } }, badge(TASK_STATES, t.status))),
        h('td', null, h('b', { class: 'mono' }, t.aircraft || '—'), h('div', { class: 'task-sub' }, tr('{n} uçuş', { n: t.flights.length }))),
        h('td', null,
          h('b', null, t.lead_name || '—'), h('span', { class: 'small muted' }, ' · saha sorumlusu'),
          line('Pilot', t.pilot_name),
          line('Şoför', driversOf(t)),
          line('Personel', t.staff.map(x => x.full_name).join(', '))),
        h('td', null, h('b', null, t.location_name || '—'),
          t.vehicles.length ? h('div', { class: 'task-sub mono' }, t.vehicles.map(v => v.plate).join(' · ')) : null,
          t.distance_km != null ? line('Yol', km(t.distance_km)) : null),
        h('td', null, h('b', null, `${t.logs_ready}/${t.flights.length}`), h('div', { class: 'task-sub' }, 'hazır rapor')),
        h('td', { class: 'muted' }, fmtDateTime(t.created_at)))))))
      : h('div', { class: 'empty' }, 'Filtreye uyan görev yok'));
  };
  const period = periodFilter('fieldTasks', () => load(), { title: 'Açık görevler her zaman; bitenler seçilen dönemde' });
  const load = async () => {
    [tasks, available] = await Promise.all([api.get(`/api/field/tasks?${period.qs()}`),
      manager ? api.get('/api/field/available-aircraft').then(a => a.length).catch(() => null) : null]);
    draw();
  };
  q.addEventListener('input', draw);
  [status, driver, place].forEach(el => el.addEventListener('change', draw));
  // Görev Listesi: filtreler tek kapsülde (solda), Yeni Saha Görevi + Excel tek kapsülde (sağda; listexport.js Excel'i
  // .filters .module-pills içine ekler); filtre/eylem paneli listeyle aynı kartın başlığında
  clear(view,
    pageHead('Saha Yönetimi', { back: '#/', tabs: fieldTabs('tasks') }),
    stats,
    h('div', { class: 'card task-list-card' },
      h('div', { class: 'filters' },
        h('div', { class: 'filter-pill' }, q, status, driver, place, period.el),
        h('span', { class: 'spacer' }),
        manager ? h('div', { class: 'pill-group module-pills' },
          h('button', { class: 'btn primary', onclick: () => newTask(ctx, load) }, svgIcon(icons.plus), 'Yeni Saha Görevi')) : null),
      body));
  await load();
  every(30000, () => load().catch(() => {}));
}

// ---------- Alt modüller: Görev Listesi | Görev Yerleri | Araçlar (uçuşlara görevin içinden erişilir)
const FIELD_TABS = [['tasks', 'Görev Listesi'], ['locations', 'Görev Yerleri'], ['vehicles', 'Araçlar']];
const FIELD_TAB_HASH = { tasks: '#/field', locations: '#/field/places', vehicles: '#/field/vehicles' };
const fieldTabs = current => segmented(FIELD_TABS, current, v => { location.hash = FIELD_TAB_HASH[v]; }, { tabs: true });

// ---------- Yeni görev ----------
async function newTask(ctx, done) {
  const role = r => api.get(`/api/people?role=${encodeURIComponent(r)}`);
  const [aircraft, leads, admins, drivers, staff, locations, pilots, drones] = await Promise.all([
    api.get('/api/field/available-aircraft'), role('Saha Sorumlusu'), role('Sistem Yöneticisi'), role('Şoför'),
    role('Saha Personeli'), api.get('/api/field/locations'), role('Pilot'),
    api.get('/api/field/available-drones').catch(() => []),   // Dron Yönetimi (Dron Envanteri) — tablo yoksa/yetki yoksa boş
  ]);
  const leadList = [...new Map([...leads, ...admins].map(u => [u.id, u])).values()];
  const picked = new Set();
  // Dronlar (Dron Envanteri): aktif ve açık görevde olmayanlar; görevde her dron bir uçuş olur (uçak gibi)
  const pickedD = new Set();
  const droneList = drones.length ? h('div', { class: 'pick-list', style: { maxHeight: '160px' } }, drones.map(d => {
    const cb = h('input', { type: 'checkbox' });
    const el = h('label', { class: 'pick' }, cb, h('div', { class: 'grow' }, h('b', { class: 'mono' }, d.code),
      h('span', { class: 'small muted' }, [d.name, d.model, d.bridge_name].filter(Boolean).join(' · '))),
      d.past_tasks ? h('span', { class: 'badge blue', title: 'Daha önce saha görevine gitti' }, tr('{n} görev yaptı', { n: d.past_tasks })) : null,
      h('span', { class: `badge ${d.bridge_status === 'CEVRIMICI' ? 'green' : 'gray'}` }, d.bridge_status === 'CEVRIMICI' ? 'Köprü çevrimiçi' : 'Dron'));
    cb.addEventListener('change', () => { cb.checked ? pickedD.add(d.id) : pickedD.delete(d.id); el.classList.toggle('on', cb.checked); });
    return el;
  })) : null;
  const planes = h('div', { class: 'pick-list', style: { maxHeight: '220px' } }, aircraft.length ? aircraft.map(a => {
    // Uçulmadan dönen tek kullanımlık uçak (carry_over): uçuş deposunda kaldı; yeni göreve otomatik devredilir (varsayılan seçili).
    const cb = h('input', { type: 'checkbox', checked: !!a.carry_over });
    if (a.carry_over) picked.add(a.id);
    const el = h('label', { class: `pick${a.carry_over ? ' on' : ''}` }, cb, h('div', { class: 'grow' }, a.queue_no ? queuePlate(a.queue_no) : h('b', { class: 'mono' }, a.code),
      h('span', { class: 'small muted' }, [a.queue_no ? a.code : null, a.product_name, a.note].filter(Boolean).join(' · '))),
      h('span', { class: `badge ${USAGE_TYPES[a.usage_type]?.badge || 'gray'}`,
        title: a.usage_type === 'TEK' ? 'Uçtuktan sonra hurdaya ayrılır, yeniden sahaya gidemez' : 'Görev bittikten sonra yeniden sahaya gidebilir' },
        USAGE_TYPES[a.usage_type]?.label || a.usage_type),
      a.carry_over ? h('span', { class: 'badge blue', title: 'Önceki görevde uçulmadı; uçuş deposunda kaldı ve bu göreve otomatik devredildi (isterseniz seçimi kaldırın)' }, 'Uçulmadı · devredildi')
        : a.past_tasks ? h('span', { class: 'badge blue', title: 'Daha önce saha görevine gitti (uçmadı ya da çoklu kullanım)' }, tr('{n} görev yaptı', { n: a.past_tasks })) : null,
      a.status === 'MONTAJ' ? h('span', { class: 'badge yellow', title: 'Montajı sahada tamamlanacak' }, 'Montajda')
        : h('span', { class: 'badge green' }, 'Saha deposu'));
    cb.addEventListener('change', () => { cb.checked ? picked.add(a.id) : picked.delete(a.id); el.classList.toggle('on', cb.checked); });
    return el;
  }) : h('div', { class: 'empty small' }, 'Saha deposunda ya da montajda göreve götürülebilecek uçak yok (tek kullanımlık uçaklar uçtuktan sonra hurdaya ayrılır)'));
  const lead = h('select', { class: 'input' }, leadList.map(u => h('option', { value: u.id, selected: u.id === ctx.user.id }, u.full_name)));
  const pilot = h('select', { class: 'input' }, h('option', { value: '' }, pilots.length ? 'Pilot seçin' : 'Pilot rolünde kullanıcı yok'),
    pilots.map(p => h('option', { value: p.id }, p.full_name)));
  const place = h('select', { class: 'input' }, h('option', { value: '' }, 'Sonra seçilecek'),
    locations.filter(l => l.active).map(l => h('option', { value: l.id }, l.name)));
  const person = h('select', { class: 'input' });
  const chosen = new Map();
  const chips = h('div', { class: 'chips', style: { justifyContent: 'flex-start', marginTop: '8px' } });
  const note = h('textarea', { class: 'input', rows: 2, placeholder: 'İsteğe bağlı' });
  const drawStaff = () => {
    clear(person, h('option', { value: '' }, 'Personel seçin'),
      staff.filter(s => !chosen.has(s.id)).map(s => h('option', { value: s.id }, nameWithIntern(s))));
    clear(chips, chosen.size ? [...chosen.values()].map(s => h('span', { class: `chip x ${s.intern ? 'intern' : ''}` }, s.full_name, internTag(s),
      h('button', { type: 'button', 'aria-label': 'Çıkar', onclick: () => { chosen.delete(s.id); drawStaff(); } }, '×')))
      : h('span', { class: 'small muted' }, 'Henüz personel eklenmedi'));
  };
  drawStaff();
  modal({
    title: 'Yeni Saha Görevi',
    wide: true,
    body: h('div', null,
      field('Götürülecek uçaklar (saha deposu ve montajdakiler)', planes, 'Her uçak görevde bir uçuş olarak listelenir. Montajdaki uçağın montajı sahada Üretim ekranından sürdürülür.'),
      droneList ? field('Götürülecek dronlar (Dron Envanteri)', droneList, 'Dronlar da görevde birer uçuş olarak listelenir; canlı telemetri Dron Yönetimi › Canlı Uçuş\'tan izlenir.') : null,
      h('div', { class: 'row' }, field('Saha sorumlusu', lead), field('Pilot', pilot)),
      h('div', { class: 'small muted', style: { marginTop: '-6px', marginBottom: '10px' } },
        'Araçlar ve şoförleri görev oluşturulduktan sonra görevin Yol Yönetimi bölümünden eklenir (birden fazla olabilir).'),
      field('Saha personeli', h('div', null,
        h('div', { style: { display: 'flex', gap: '8px' } }, person,
          h('button', { class: 'btn', type: 'button', onclick: () => {
            const s = staff.find(x => x.id === Number(person.value));
            if (s) { chosen.set(s.id, s); drawStaff(); }
          } }, 'Ekle')),
        chips)),
      h('div', { class: 'row' }, field('Görev yeri', place), field('Not', note))),
    actions: [
      { label: 'Vazgeç' },
      {
        label: 'Görevi Oluştur', class: 'primary', onClick: async () => {
          if (!picked.size && !pickedD.size) throw new Error(droneList ? 'En az bir uçak ya da dron seçin' : 'En az bir uçak seçin');
          if (!lead.value) throw new Error('Saha sorumlusu seçin');
          if (!pilot.value) throw new Error('Pilot seçin');
          if (!chosen.size) throw new Error('En az bir saha personeli ekleyin');
          const { id, code } = await api.post('/api/field/tasks', {
            order_ids: [...picked], drone_ids: [...pickedD], lead_id: Number(lead.value), pilot_id: Number(pilot.value),
            staff_ids: [...chosen.keys()], location_id: place.value ? Number(place.value) : null, note: note.value.trim() || null,
          });
          toast(tr('{code} görev kodu ile oluşturuldu', { code }));
          done?.();
          location.hash = `#/field/task/${id}`;
        },
      },
    ],
  });
}

// ---------- Görev detayı ----------
async function renderTask(view, id, ctx) {
  let tab = pref('field.tab', 'flights');
  const head = h('div');
  // Yerleşim: üstte görev bilgileri (katlanabilir), altında alt modül sekmeleri, en altta seçili alt modül
  const TABS = [['flights', 'Uçuş Yönetimi'], ['expenses', 'Masraf Yönetimi'], ['road', 'Yol Yönetimi'], ['exits', 'Araç Çıkışı (QR)'], ['equipment', 'Ekipman Listesi'], ['isg', 'İSG Kontrol'], ['watch', 'İzleme']];
  // Sekme çubuğu: solda alt modüller, en sağda seçili alt modülün işlemleri (Ekle vb.; formlar açılır pencerede)
  const tabList = h('div', { class: 'tabbar', role: 'tablist' });
  const tabActs = h('div', { class: 'task-tab-acts' });
  const tabSeg = h('div', { class: 'task-tabs' }, tabList, h('span', { class: 'spacer' }), tabActs);
  const setTabActions = (...nodes) => clear(tabActs, nodes.flat().filter(Boolean));
  const drawTabs = () => clear(tabList, TABS.map(([k, l]) => h('button', { class: `tab ${k === tab ? 'on' : ''}`, type: 'button', role: 'tab',
    'aria-selected': k === tab ? 'true' : 'false', onclick: () => { tab = k; setPref('field.tab', k); drawTabs(); drawTab(); } }, segIcon(l), l)));
  drawTabs();
  const stats = statStrip();
  const infoOpen = true;   // Görev Bilgileri üstte sabit açık (katlanmaz)
  const info = h('div', { class: 'card task-info no-collapse' });
  const body = h('div');
  let t;

  const load = async () => {
    t = await api.get(`/api/field/tasks/${id}`);
    drawHead();
    await drawTab();
  };

  function drawHead() {
    const c = t.can;
    // Başlığın en sağında iki birleşik düğme grubu: görev durumu · belgeler (sade, tek renk; vurgu yalnız ikon renginde)
    const actions = [];
    const ico = (d, tone) => { const e = svgIcon(`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`); if (tone) e.classList.add(tone); return e; };
    const I = {
      play: '<path d="M7 5l12 7-12 7z"/>', stop: '<path d="M6 6l12 12M18 6L6 18"/>',
      ok: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', fail: '<path d="M6 6l12 12M18 6L6 18"/>',
      form: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M8 13h8M8 17h5"/>',
      print: '<path d="M7 9V3h10v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 14h10v7H7z"/>',
      live: '<path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4z"/>',
    };
    if (c.manage && t.status === 'BASLANGIC') {
      actions.push(h('div', { class: 'btn-join', role: 'group', 'aria-label': 'Görev durumu' },
        h('button', { class: 'btn', type: 'button', onclick: cancel }, ico(I.stop, 'ic-bad'), 'İptal Et'),
        h('button', { class: 'btn', type: 'button', onclick: start }, ico(I.play, 'ic-pri'), 'Görevi Başlat')));
    } else if (c.manage && t.status === 'GOREVDE') {
      actions.push(h('div', { class: 'btn-join', role: 'group', 'aria-label': 'Görevi tamamla' },
        h('button', { class: 'btn', type: 'button', title: 'Görevi başarılı olarak tamamla', onclick: () => finish(true) }, ico(I.ok, 'ic-ok'), 'Başarılı'),
        h('button', { class: 'btn', type: 'button', title: 'Görevi başarısız olarak tamamla', onclick: () => finish(false) }, ico(I.fail, 'ic-bad'), 'Başarısız')));
    }
    const formBtn = h('button', { class: 'btn', type: 'button', title: 'Boş / doldurulacak görev formu', onclick: () => printTaskForm(t, ctx.meta.company) }, ico(I.form), 'Görev Formu');
    const repBtn = h('button', { class: 'btn', type: 'button', title: 'Adım adım yapılan işlemler, görev tanımları, İSG, ekipman, imza ve uçuş raporları — tek belgede' }, ico(I.print), 'Görev Raporu');
    repBtn.addEventListener('click', async () => {
      repBtn.disabled = true;
      try { printTaskReport(await api.get(`/api/field/tasks/${id}/report`), ctx.meta.company); }
      catch (err) { toastError(err); } finally { repBtn.disabled = false; }
    });
    actions.push(h('div', { class: 'btn-join', role: 'group', 'aria-label': 'Belgeler' }, formBtn, repBtn));
    // Canlı Uçuş: harekât ekranı yalnız bu görevin uçaklarını/dronlarını gösterir (#/field/live?task=<id>); serbest uçuş yok.
    // Görevde uçuş yoksa ya da görev iptalse pasif. Tek .btn olduğu için toolbar'da ayrı baloncuğa gider; Excel düğmesi (listexport) de oraya gelir.
    const canLive = t.flights.length > 0 && t.status !== 'IPTAL';
    actions.push(canLive
      ? h('a', { class: 'btn', href: `#/field/live?task=${id}`, title: 'Bu görevin uçakları ve dronları için canlı uçuş (harekât ekranı)' }, ico(I.live, 'ic-pri'), 'Canlı Uçuş')
      : h('button', { class: 'btn', type: 'button', disabled: true,
        title: t.status === 'IPTAL' ? 'İptal edilmiş görevde canlı uçuş açılmaz' : 'Göreve uçak ya da dron eklenince canlı uçuş açılır' }, ico(I.live), 'Canlı Uçuş'));
    // Canlı izleme linki: dışarıdan kişiler seçilen dron(lar)ı ve kamera(lar)ı şifreyle, hesap açmadan izler (/izle/<token>)
    if (ctx.user.modules.includes('field.live')) {
      I.share = '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 10.7l6.8-4M8.6 13.3l6.8 4"/>';
      actions.push(h('button', { class: 'btn', type: 'button', disabled: !t.flights.length,
        title: t.flights.length ? 'Dışarıdan kişilerin uçuşu şifreyle canlı izlemesi için link' : 'Göreve uçak ya da dron eklenince izleme linki oluşturulur',
        onclick: () => shareModal(t) }, ico(I.share), 'İzleme Linki'));
    }
    clear(head, pageHead(tr('Saha görevi {code}', { code: t.code }), {
      back: '#/field',
      sub: h('span', null, badge(TASK_STATES, t.status), '  ', tr('Saha sorumlusu: {name}', { name: t.lead_name || '—' })),
    }), moduleToolbar(actions));
    stats.set([
      { icon: 'flightlog', label: 'Uçuş', value: t.flights.length },
      { icon: 'documents', label: 'Raporu hazır uçuş', value: `${t.logs_ready}/${t.flights.length}`, tone: t.logs_ready === t.flights.length && t.flights.length ? 'ok' : '' },
      { icon: 'finance', label: 'Toplam masraf', value: tl(t.expense_total), sub: tr('{n} kalem', { n: t.expense_count }) },
      { icon: 'calendar', label: 'Görev süresi', value: t.started_at ? fmtDuration(t.duration_seconds) : '—' },
    ]);
    const plates = t.flights.length ? h('span', { class: 'task-plates' }, t.flights.map(f => f.queue_no ? queuePlate(f.queue_no) : h('span', { class: 'mono' }, f.order_code))) : '—';
    const kv = (k, v) => h('div', { class: 'task-kv' }, h('span', null, k), h('b', null, v || '—'));
    const summary = h('div', { class: 'task-sum fixed' },
      h('b', null, 'Görev Bilgileri'), badge(TASK_STATES, t.status),
      t.result ? h('span', { class: `badge ${t.result === 'BASARILI' ? 'green' : 'red'}` }, t.result === 'BASARILI' ? 'Başarılı' : 'Başarısız') : null,
      h('span', { class: 'task-sum-txt' }, [t.lead_name, t.pilot_name, t.location_name].filter(Boolean).join(' · ')),
      h('span', { class: 'spacer' }));
    clear(info, summary, infoOpen ? h('div', { class: 'task-info-body' },
      stats,
      h('div', { class: 'task-kv-grid' },
        kv('Saha sorumlusu', t.lead_name), kv('Pilot', t.pilot_name), kv('Şoför', driversOf(t)),
        kv('Personel', t.staff.map(s => s.full_name).join(', ')), kv('Görev yeri', t.location_name), kv('Araç plakası', t.vehicle_plate),
        kv('Oluşturan', `${t.created_by_name || '—'} · ${fmtDateTime(t.created_at)}`),
        kv('Başlama / bitiş', t.started_at ? `${fmtDateTime(t.started_at)} – ${t.finished_at ? fmtDateTime(t.finished_at) : 'devam ediyor'}` : 'Başlamadı'),
        h('div', { class: 'task-kv wide' }, h('span', null, 'Uçaklar'), plates),
        t.note ? h('div', { class: 'task-kv wide' }, h('span', null, 'Not'), h('b', null, t.note)) : null)) : null);
  }

  function drawTab() {
    setTabActions();
    if (tab === 'expenses') return drawExpenses();
    if (tab === 'road') return drawRoad();
    if (tab === 'exits') return drawExits();
    if (tab === 'equipment') return drawEquipment();
    if (tab === 'isg') return drawIsg();
    if (tab === 'watch') return drawWatch();
    return drawFlights();
  }

  // İzleme: canlı izleme linklerini şu an kimlerin izlediği. Sistem Yöneticisi ad soyad / cihaz / IP görür ve izleyiciyi çıkarabilir;
  // diğer kullanıcılar yalnız kişi sayısını görür (ayrıntı sunucudan da gelmez).
  async function drawWatch(quiet = false) {
    let d;
    try { d = await api.get(`/api/field/tasks/${id}/shares`); } catch (err) { return quiet ? null : clear(body, h('div', { class: 'card empty' }, err.message)); }
    if (tab !== 'watch') return;
    const act = async (fn, msg) => { try { await fn(); toast(msg); await drawWatch(); } catch (err) { toastError(err); } };
    const live = d.shares.filter(s => s.state === 'ETKIN');
    const total = live.reduce((n, s) => n + (s.watching || 0), 0);
    clear(body, h('div', { class: 'card card-pad' },
      h('div', { style: { display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' } },
        h('b', null, tr('Şu an {n} kişi izliyor', { n: total })),
        h('span', { class: 'small muted' }, tr('{n} etkin izleme linki', { n: live.length })),
        h('span', { class: 'spacer', style: { flex: '1' } }),
        h('button', { class: 'btn small', type: 'button', onclick: () => shareModal(t) }, 'İzleme Linkleri')),
      !live.length ? h('div', { class: 'empty small', style: { marginTop: '10px' } }, 'Bu görev için etkin izleme linki yok. Sağ üstteki "İzleme Linki" ile oluşturabilirsiniz.')
        : live.map(s => h('div', { style: { marginTop: '14px' } },
          h('div', { style: { display: 'flex', alignItems: 'baseline', gap: '8px', flexWrap: 'wrap' } },
            h('b', null, s.title || s.drones.join(', ')),
            h('span', { class: 'small muted' }, [s.drones.join(', '), s.cameras.length ? s.cameras.join(', ') : 'Kamera yok', tr('{n} kişi izliyor', { n: s.watching || 0 })].join(' · '))),
          !d.can_kick ? null : !(s.viewers.length || s.blocked.length) ? h('div', { class: 'small muted', style: { marginTop: '4px' } }, 'Şu an izleyen yok.')
            : h('div', { class: 'table-wrap', style: { marginTop: '6px' } }, h('table', { class: 'table' },
              h('thead', null, h('tr', null, ['Ad soyad', 'Cihaz', 'IP', 'Ne zamandan beri', 'Durum', ''].map(x => h('th', null, x)))),
              h('tbody', null,
                s.viewers.map(v => h('tr', null,
                  h('td', null, h('b', null, v.name || 'Adsız izleyici')), h('td', null, v.device + (v.tabs > 1 ? ` · ${tr('{n} sekme', { n: v.tabs })}` : '')),
                  h('td', { class: 'mono' }, v.ip || '—'), h('td', { class: 'muted' }, fmtDateTime(v.since)),
                  h('td', null, h('span', { class: 'badge green' }, 'İzliyor')),
                  h('td', { style: { textAlign: 'right' } }, h('button', { class: 'btn small danger', type: 'button',
                    title: 'Yayını hemen kesilir; bu cihaz şifreyi yeniden girse de izleyemez', onclick: async () => {
                      if (!await confirmDialog(tr('{n} yayından çıkarılsın mı?', { n: v.name || 'İzleyici' }),
                        'Yayını hemen kesilir ve bu cihaz, engel kaldırılana kadar şifreyle de yeniden giremez.', { okLabel: 'Çıkar', danger: true })) return;
                      await act(() => api.post(`/api/field/shares/${s.id}/kick`, { vid: v.vid }), 'İzleyici çıkarıldı');
                    } }, 'Çıkar')))),
                s.blocked.map(v => h('tr', null,
                  h('td', { class: 'muted' }, v.name || 'Adsız izleyici'), h('td', { class: 'muted' }, v.device || '—'), h('td', { class: 'mono muted' }, v.ip || '—'),
                  h('td', { class: 'muted' }, fmtDateTime(v.at)), h('td', null, h('span', { class: 'badge gray' }, 'Çıkarıldı')),
                  h('td', { style: { textAlign: 'right' } }, h('button', { class: 'btn small', type: 'button',
                    onclick: () => act(() => api.post(`/api/field/shares/${s.id}/unblock`, { vid: v.vid }), 'Engel kaldırıldı') }, 'Engeli Kaldır'))))))))),
      d.can_kick ? null : h('div', { class: 'small muted', style: { marginTop: '12px' } }, 'İzleyenlerin kim olduğunu yalnız Sistem Yöneticisi görebilir.')));
  }

  // §8.5 "Simüle et" görünürlüğü: Uçuş Simülatörü (drone.sim) YAZMA izni (oturum açar)
  const canSimulate = () => !!(ctx.user?.master || ['drone.sim', 'drone'].some(k => (ctx.user?.write_modules || []).includes(k)));

  // Uçuş Yönetimi: görevin uçakları/dronları. Eylem alanında "Dron Ekle" (saha yöneticisi, açık görev); satırda Düzenle / Kaldır.
  function drawFlights() {
    const open = TASK_OPEN.includes(t.status);
    if (t.can.manage && open) setTabActions(h('button', { class: 'btn primary', type: 'button', onclick: () => addFlightModal().catch(toastError) }, svgIcon(icons.plus), 'Dron Ekle'));
    clear(body, h('div', { class: 'table-wrap' }, h('table', null,
      h('thead', null, h('tr', null, ['Uçak', 'Ürün', 'Fırlatma sistemi', 'Bağlantı', 'Uçuş logu', 'Havada', 'Video', ''].map(c => h('th', null, c)))),
      h('tbody', null, t.flights.map(f => h('tr', { class: 'click', title: IN_ASSEMBLY.includes(f.order_status)
        ? 'Uçak sahada montajda: montaj detayına git' : 'Uçuş detayına git', onclick: e => { if (!e.target.closest('a,button')) openAircraft(f); } },
        h('td', null, f.drone_id ? h('b', { class: 'mono' }, f.drone_code) : (queuePlate(f.queue_no) || '—'), h('div', { class: 'small muted' }, f.order_code || f.drone_name || ''),
          f.drone_id ? h('span', { class: `badge ${isVirtual(f) ? 'purple' : 'blue'}`, style: { marginTop: '3px' } }, PROTOCOL_TEXT[f.protocol || f.drone_protocol] || 'Dron') : null,
          IN_ASSEMBLY.includes(f.order_status) ? h('span', { class: 'badge yellow', style: { marginTop: '3px' } }, 'Sahada montaj') : null),
        h('td', null, f.product_name || f.drone_model || '—', h('div', { class: 'small muted mono' }, f.product_serial || '')),
        h('td', null, f.launch ? h('span', { class: `badge ${LAUNCH_BADGE[f.launch] || 'blue'}` }, LAUNCH[f.launch] || f.launch) : h('span', { class: 'muted' }, 'Seçilmedi')),
        h('td', null, linkCell(f)),
        h('td', null, f.log_status ? logBadge(f.log_status) : h('span', { class: 'muted' }, 'Yüklenmedi'),
          f.log_file ? h('div', { class: 'small muted' }, f.log_file) : null,
          f.log_error ? h('div', { class: 'small', style: { color: 'var(--danger)', whiteSpace: 'normal' } }, f.log_error) : null),
        h('td', null, f.flight_s != null ? clock(f.flight_s) : '—'),
        h('td', null, f.videos.length ? h('span', { class: 'badge blue' }, `${f.videos.length} video`) : h('span', { class: 'muted' }, '—')),
        h('td', { class: 'num' }, h('div', { class: 'pill-group' },
          f.log_status === 'TAMAM' ? h('a', { class: 'btn sm', href: `#/field/report/${f.log_id}` }, 'Uçuş Raporu') : null,
          // §8.5 Uçuş Simülatörü "Simüle et": bu uçuşun logu kayıttan oynat sihirbazında sabit açılır (atmosfer, rampa, kamera orada sorulur)
          f.log_status === 'TAMAM' && canSimulate() ? h('a', { class: 'btn sm fs-simulate', href: `#/drone/sim?simulate=${encodeURIComponent(f.log_id)}`, title: 'Uçuş Simülatörü\'nde bu logu oynat: dünya, hava, rampa ve kamera sorulur' }, 'Simüle et') : null,
          t.can.flights ? h('button', { class: 'btn sm primary', onclick: () => flightModal(f) }, 'Düzenle') : null,
          // Kaldır: yalnız saha yöneticisi, açık görev, logu ve videosu olmayan uçuş (sunucu da aynı kuralı uygular)
          t.can.manage && open && !f.log_id && !f.videos.length
            ? h('button', { class: 'btn sm danger', title: 'Uçuşu görevden kaldır (yalnız logu ve videosu olmayan uçuş)', onclick: () => removeFlight(f) }, 'Kaldır') : null)))))),
      h('p', { class: 'small muted', style: { margin: '8px 2px 0' } },
        'Uçağa tıklayınca uçuş detayı açılır (rapor, 3B izleme, notlar, video ve resimler); sahada montajdaki uçak montaj detayına gider. "Düzenle" ile fırlatma sistemi, bağlantı (köprü / seri-TCP-UDP / sysid) ve log. "Dron Ekle" ile göreve sonradan uçak ya da dron eklenir. Görev bittiğinde tüm uçuşların raporu hazırsa görev "Rapor Tamamlandı" olur.')));
  }

  // Bağlantı sütunu: köprü adı + tür/port ("Pilot Tableti · UDP 14550"), çevrimiçi rozeti ve sysid; sanal dron "Sanal"; seçilmemişse "Seçilmedi"
  function linkCell(f) {
    if (isVirtual(f)) return h('span', { class: 'badge purple', title: 'Sunucu içi simülatör; köprü gerekmez' }, 'Sanal');
    if (!f.bridge_id) return h('span', { class: 'muted' }, 'Seçilmedi');
    return h('div', { title: f.link?.host ? `${f.link.host}:${f.link.port}` : '' },
      h('b', null, f.bridge_name || tr('Köprü #{id}', { id: f.bridge_id })), f.link?.type ? ` · ${linkText(f.link)}` : null,
      h('div', { class: 'small muted', style: { marginTop: '3px' } },
        h('span', { class: `badge ${f.bridge_online ? 'green' : 'gray'}` }, f.bridge_online ? 'Çevrimiçi' : 'Çevrimdışı'),
        f.sysid ? ` sysid ${f.sysid}` : null, f.link?.type ? null : ' · bağlantı ayarı yok'),
      // İkinci hat (çift haberleşme, ör. GSM + RFD900)
      f.bridge2_id ? h('div', { class: 'small', style: { marginTop: '4px' }, title: f.link2?.host ? `${f.link2.host}:${f.link2.port}` : '' },
        h('span', { class: 'muted' }, '2. hat: '), h('b', null, f.bridge2_name || tr('Köprü #{id}', { id: f.bridge2_id })), f.link2?.type ? ` · ${linkText(f.link2)}` : null, ' ',
        h('span', { class: `badge ${f.bridge2_online ? 'green' : 'gray'}` }, f.bridge2_online ? 'Çevrimiçi' : 'Çevrimdışı')) : null);
  }

  // Uçuşu görevden kaldır (DELETE): sipariş sahada montaja geçmişse geri alınmaz, yalnız uçuş kaydı silinir
  async function removeFlight(f) {
    const label = f.queue_no || f.order_code || f.drone_code;
    if (!await confirmDialog('Uçuşu kaldır', tr('{id} bu görevden kaldırılsın mı?', { id: label }), { okLabel: 'Kaldır', danger: true })) return;
    try { await api.del(`/api/field/flights/${f.id}`); toast(tr('{id} görevden kaldırıldı', { id: label })); await load(); } catch (err) { toastError(err); }
  }

  // Dron Ekle: uygun uçaklar (saha deposu / montaj, başka açık görevde değil) + Dron Envanteri'ndeki uygun dronlar (GET addable); tek seçim → POST flights
  async function addFlightModal() {
    const a = await api.get(`/api/field/tasks/${id}/addable`);
    const orders = a.orders || [], drones = a.drones || [];
    let pick = null;   // { order_id } | { drone_id }
    const rows = [];
    const row = (choice, main, sub, ...badges) => {
      const rb = h('input', { type: 'radio', name: 'field-addable' });
      const el = h('label', { class: 'pick' }, rb, h('div', { class: 'grow' }, main, h('span', { class: 'small muted' }, sub)), badges);
      rb.addEventListener('change', () => { pick = choice; rows.forEach(x => x.classList.toggle('on', x === el)); });
      rows.push(el);
      return el;
    };
    const list = h('div', { class: 'pick-list', style: { maxHeight: '55vh' } },
      orders.length ? [h('div', { class: 'pick-group' }, tr('Uçaklar ({n})', { n: orders.length })), orders.map(o => row({ order_id: o.id },
        o.queue_no ? queuePlate(o.queue_no) : h('b', { class: 'mono' }, o.code),
        [o.queue_no ? o.code : null, o.product_name, o.note].filter(Boolean).join(' · '),
        h('span', { class: `badge ${USAGE_TYPES[o.usage_type]?.badge || 'gray'}` }, USAGE_TYPES[o.usage_type]?.label || o.usage_type || '—'),
        o.carry_over ? h('span', { class: 'badge blue', title: 'Önceki görevde uçulmadı; uçuş deposunda kaldı' }, 'Uçulmadı · devredildi')
          : o.past_tasks ? h('span', { class: 'badge blue', title: 'Daha önce saha görevine gitti' }, tr('{n} görev yaptı', { n: o.past_tasks })) : null,
        o.status === 'MONTAJ' ? h('span', { class: 'badge yellow', title: 'Montajı sahada tamamlanacak' }, 'Montajda') : h('span', { class: 'badge green' }, 'Saha deposu')))] : null,
      drones.length ? [h('div', { class: 'pick-group' }, tr('Dronlar ({n})', { n: drones.length })), drones.map(d => row({ drone_id: d.id },
        h('b', { class: 'mono' }, d.code), [d.name, d.model].filter(Boolean).join(' · '),
        h('span', { class: `badge ${d.protocol === 'sanal' ? 'purple' : 'blue'}` }, d.protocol_text || PROTOCOL_TEXT[d.protocol] || 'Dron'),
        d.past_tasks ? h('span', { class: 'badge blue', title: 'Daha önce saha görevine gitti' }, tr('{n} görev yaptı', { n: d.past_tasks })) : null))] : null,
      !orders.length && !drones.length ? h('div', { class: 'empty small' },
        'Eklenebilecek uçak ya da dron yok. Saha deposundaki / montajdaki uçaklar ve Dron Envanteri\'ndeki aktif, başka açık görevde olmayan dronlar listelenir.') : null);
    modal({
      title: tr('{code} — Dron Ekle', { code: t.code }),
      body: h('div', null, field('Göreve eklenecek uçak ya da dron', list,
        'Tek seçim. Montajdaki uçak eklenince sahada montaj durumuna geçer. Bağlantı (köprü, seri/TCP/UDP, sysid) eklendikten sonra satırdaki "Düzenle" ile seçilir.')),
      actions: [{ label: 'Vazgeç' }, { label: 'Göreve Ekle', class: 'primary', onClick: async () => {
        if (!pick) throw new Error('Bir uçak ya da dron seçin');
        await api.post(`/api/field/tasks/${id}/flights`, pick);
        toast('Göreve eklendi');
        await load();
      } }],
    });
  }

  // Canlı izleme linki penceresi: mevcut linkler (kopyala / iptal) + yeni link (dron, kamera, şifre, süre)
  async function shareModal(t) {
    const d = await api.get(`/api/field/tasks/${t.id}/shares`);
    const abs = path => `${location.origin}${path}`;
    const copy = async (txt, what) => { try { await navigator.clipboard.writeText(txt); toast(what); } catch { toast('Kopyalanamadı; metni elle seçin', 'err'); } };
    const STATE = { ETKIN: ['green', 'Etkin'], IPTAL: ['gray', 'İptal edildi'], SURESI_DOLDU: ['gray', 'Süresi doldu'] };
    const listEl = h('div');
    const reload = async () => drawList((await api.get(`/api/field/tasks/${t.id}/shares`)).shares);
    // Kim izliyor (yalnız Sistem Yöneticisi; diğer kullanıcılar yalnız sayıyı görür): ad soyad · cihaz · IP · ne zamandır + Çıkar
    const viewerRows = s => !d.can_kick || !(s.viewers?.length || s.blocked?.length) ? null : h('div', { style: { marginTop: '6px', display: 'grid', gap: '4px' } },
      (s.viewers || []).map(v => h('div', { class: 'small', style: { display: 'flex', alignItems: 'center', gap: '8px' } },
        h('div', { class: 'grow', style: { minWidth: '0' } }, h('b', null, v.name || 'Adsız izleyici'),
          h('span', { class: 'muted' }, ` · ${[v.device, v.ip, tr('{d} tarihinden beri', { d: fmtDateTime(v.since) }), v.tabs > 1 ? tr('{n} sekme', { n: v.tabs }) : null].filter(Boolean).join(' · ')}`)),
        h('button', { class: 'btn small', type: 'button', title: 'Yayını hemen kesilir; bu cihaz şifreyi yeniden girse de izleyemez', onclick: async () => {
          if (!await confirmDialog(tr('{n} yayından çıkarılsın mı?', { n: v.name || 'İzleyici' }), 'Yayını hemen kesilir ve bu cihaz, engel kaldırılana kadar şifreyle de yeniden giremez.', { okLabel: 'Çıkar', danger: true })) return;
          try { await api.post(`/api/field/shares/${s.id}/kick`, { vid: v.vid }); toast('İzleyici çıkarıldı'); await reload(); } catch (err) { toastError(err); }
        } }, 'Çıkar'))),
      (s.blocked || []).map(v => h('div', { class: 'small muted', style: { display: 'flex', alignItems: 'center', gap: '8px' } },
        h('div', { class: 'grow', style: { minWidth: '0' } }, `${v.name || 'Adsız izleyici'} · ${[v.device, v.ip].filter(Boolean).join(' · ')} — ${tr('çıkarıldı')}`),
        h('button', { class: 'btn small', type: 'button', onclick: async () => {
          try { await api.post(`/api/field/shares/${s.id}/unblock`, { vid: v.vid }); toast('Engel kaldırıldı'); await reload(); } catch (err) { toastError(err); }
        } }, 'Engeli Kaldır'))));
    const drawList = shares => clear(listEl, shares.length ? h('div', { class: 'pick-list', style: { maxHeight: '32vh' } }, shares.map(s => {
      const live = s.state === 'ETKIN';
      return h('div', { class: 'pick', style: { cursor: 'default', alignItems: 'flex-start' } },
        h('div', { class: 'grow', style: { minWidth: '0' } },
          h('b', null, s.title || s.drones.join(', ')),
          h('div', { class: 'small muted' }, [s.drones.join(', '), s.cameras.length ? s.cameras.join(', ') : 'Kamera yok'].join(' · ')),
          h('div', { class: 'small muted' }, [s.expires_at ? tr('{d} tarihine kadar', { d: fmtDateTime(s.expires_at) }) : 'Görev bitene kadar',
            tr('{n} giriş', { n: s.views }), s.watching ? tr('{n} kişi izliyor', { n: s.watching }) : null].filter(Boolean).join(' · ')),
          live ? h('div', { class: 'small mono', style: { wordBreak: 'break-all', userSelect: 'all' } }, abs(s.path)) : null,
          live ? viewerRows(s) : null),
        h('span', { class: `badge ${STATE[s.state][0]}` }, STATE[s.state][1]),
        live ? h('button', { class: 'btn small', type: 'button', onclick: () => copy(abs(s.path), 'Link kopyalandı') }, 'Kopyala') : null,
        live && d.can_edit ? h('button', { class: 'btn small', type: 'button', title: 'Link hemen çalışmaz olur; izleyenlerin yayını kesilir', onclick: async () => {
          if (!await confirmDialog('İzleme linki iptal edilsin mi?', 'Link hemen çalışmaz olur ve şu an izleyenlerin yayını kesilir.', { okLabel: 'İptal Et', danger: true })) return;
          try { await api.del(`/api/field/shares/${s.id}`); toast('İzleme linki iptal edildi'); await reload(); }
          catch (err) { toastError(err); }
        } }, 'İptal Et') : null);
    })) : h('div', { class: 'empty small' }, 'Bu görev için henüz izleme linki yok.'));
    drawList(d.shares);
    // izleyen sayısı / listesi pencere açıkken kendiliğinden tazelenir
    const tick = setInterval(() => { if (!listEl.isConnected) return clearInterval(tick); reload().catch(() => {}); }, 5000);

    const pickF = new Set(d.drones.length === 1 ? [d.drones[0].id] : []), pickC = new Set();
    const picker = (items, set, label) => h('div', { class: 'pick-list multi', style: { maxHeight: '150px' } }, items.map(it => {
      const cb = h('input', { type: 'checkbox', checked: set.has(it.id) });
      const el = h('label', { class: `pick ${set.has(it.id) ? 'on' : ''}` }, cb, h('div', { class: 'grow' }, label(it)));
      cb.addEventListener('change', () => { cb.checked ? set.add(it.id) : set.delete(it.id); el.classList.toggle('on', cb.checked); });
      return el;
    }));
    const title = h('input', { class: 'input', type: 'text', maxlength: 80, placeholder: 'Örn. Tanıtım uçuşu' });
    const pw = h('input', { class: 'input', style: { width: '100%' }, type: 'text', maxlength: 64, autocomplete: 'off', spellcheck: false, placeholder: 'En az 4 karakter' });
    const gen = h('button', { class: 'btn small', type: 'button', onclick: () => {
      const abc = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789', r = crypto.getRandomValues(new Uint8Array(8));
      pw.value = [...r].map(x => abc[x % abc.length]).join('');
    } }, 'Şifre üret');
    const hours = selectInput([['0', 'Görev bitene kadar'], ['2', '2 saat'], ['6', '6 saat'], ['24', '24 saat'], ['72', '3 gün'], ['168', '7 gün']], { all: null, value: '0' });
    const canCreate = d.can_edit && d.task.open;
    const form = canCreate ? h('div', null,
      h('h3', { style: { margin: '14px 0 6px' } }, 'Yeni link'),
      field('İzlenecek dronlar', picker(d.drones, pickF, f => [h('b', { class: 'mono' }, String(f.label || '')), ' ', f.name || ''])),
      field('İzlenecek kameralar', d.cameras.length ? picker(d.cameras, pickC, c => c.name)
        : h('div', { class: 'empty small' }, 'Bu görevin dronlarına ya da köprülerine bağlı aktif kamera yok; link yalnız harita ve telemetri gösterir.'),
      d.cameras.length ? 'Kamera seçmezseniz izleyici yalnız haritayı ve uçuş bilgilerini görür.' : null),
      field('Başlık (izleyicinin göreceği ad)', title, 'Boş bırakılırsa dronun adı gösterilir. Görev kodu, köprü ve sistemle ilgili başka hiçbir bilgi izleyiciye gösterilmez.'),
      field('Şifre', h('div', { style: { display: 'flex', gap: '8px', alignItems: 'center' } }, h('div', { style: { flex: '1' } }, pw), gen), 'Şifre sistemde saklanmaz (yalnız özeti); sonradan görüntülenemez. Linki ve şifreyi izleyiciye ayrı ayrı iletin.'),
      field('Geçerlilik', hours, 'Görev tamamlanınca ya da iptal edilince link kendiliğinden kapanır.'))
      : h('div', { class: 'empty small' }, d.task.open ? 'Link oluşturmak için Canlı Uçuş yazma izni gerekir.' : 'Görev açık değil (tamamlandı / iptal); yeni izleme linki oluşturulamaz.');

    modal({
      title: tr('{code} — Canlı İzleme Linki', { code: t.code }), wide: true,
      body: h('div', null, h('p', { class: 'small muted', style: { marginTop: '0' } },
        'Dışarıdan kişiler bu linki açıp şifreyi girerek seçtiğiniz dronun konumunu, uçuş bilgilerini ve kamera görüntüsünü canlı izler. Hesap gerekmez; komut gönderemez, sistemin başka hiçbir bölümünü göremez.'),
      listEl, form),
      actions: canCreate ? [{ label: 'Kapat' }, { label: 'Link Oluştur', class: 'primary', onClick: async () => {
        if (!pickF.size) throw new Error('En az bir dron seçin');
        if (pw.value.length < 4) throw new Error('Şifre en az 4 karakter olmalı');
        const password = pw.value;
        const r = await api.post(`/api/field/tasks/${t.id}/shares`, { flight_ids: [...pickF], camera_ids: [...pickC], password, title: title.value.trim() || null, hours: Number(hours.value) || 0 });
        const url = abs(r.path);
        modal({
          title: 'İzleme linki hazır',
          body: h('div', null,
            field('Link', h('input', { class: 'input', type: 'text', readonly: true, value: url, onfocus: e => e.target.select() })),
            field('Şifre', h('input', { class: 'input', type: 'text', readonly: true, value: password, onfocus: e => e.target.select() }), 'Şifre bir daha gösterilmez; şimdi not edin.')),
          actions: [{ label: 'Linki Kopyala', onClick: async () => { await copy(url, 'Link kopyalandı'); return true; } },
            { label: 'Link + Şifre Kopyala', onClick: async () => { await copy(`${url}\n${tr('Şifre')}: ${password}`, 'Link ve şifre kopyalandı'); return true; } },
            'spacer', { label: 'Tamam', class: 'primary' }],
        });
      } }] : [{ label: 'Kapat' }],
    });
  }

  // Uçağa tıklayınca: montajı bitmemişse (sahada montaj) üretim detayına, bitmişse uçuş detayına
  function openAircraft(f) {
    if (IN_ASSEMBLY.includes(f.order_status)) {
      if (!ctx.user.modules.includes('production')) {
        toast('Uçak sahada montaj aşamasında; montaj Üretim Yönetimi\'nden tamamlanır');
        return;
      }
      location.hash = `#/production/${f.order_id}`;
      return;
    }
    location.hash = `#/field/flight/${f.id}`;
  }

  function flightModal(f) {
    const can = t.can.flights;
    let launch = f.launch || '';
    const choice = h('div', { class: 'seg' }, Object.entries(LAUNCH).map(([k, label]) => {
      const b = h('button', { type: 'button', class: k === launch ? 'on' : '', disabled: !can }, label);
      b.addEventListener('click', () => { launch = k; choice.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); });
      return b;
    }));
    const launchHint = (f.protocol || f.drone_protocol) === 'sanal'
      ? h('div', { class: 'hint' }, 'Sanal sabit kanatta: rampa seçilirse haritada 3B rampa belirir ve uçak rampadan fırlatılır; araç üstünde bırakma hızına dek yerde hızlanır; taşıyıcı drondan bırakma benzetilmez.') : null;
    const note = h('textarea', { class: 'input', rows: 2, disabled: !can }, f.note || '');
    // --- Bağlantı: köprü (Dron Köprüleri) → tür (seri/TCP/UDP) → erişim alanları → MAVLink sysid. Köprü seçilmeden tür/alanlar görünmez.
    // Bağlantı bilgisi dron kaydına değil, bu uçuşa (field_flights) yazılır. Sanal dron: köprü yok, yalnız sysid.
    const virtual = isVirtual(f);
    let bridgeId = f.bridge_id || null;
    let linkType = f.link?.type || '';
    let bridgesFailed = false;   // köprü listesi alınamadı (ör. 403): bağlantı alanları PUT body'ye konmaz, mevcut değer korunur
    const bridgeSel = h('select', { class: 'input', disabled: !can }, h('option', { value: '' }, 'Köprü seçilmedi'));
    const hostIn = h('input', { class: 'input mono', value: f.link?.host || '', placeholder: '192.168.4.1', disabled: !can });
    const portIn = h('input', { class: 'input mono', type: 'number', min: '1', max: '65535', value: f.link?.port ?? '', disabled: !can });
    const serialIn = h('input', { class: 'input mono', value: f.link?.serial || '', placeholder: '/dev/ttyUSB0 ya da COM3', disabled: !can });
    const baudSel = h('select', { class: 'input', disabled: !can }, BAUDS.map(b => h('option', { value: b, selected: b === Number(f.link?.baud || 57600) }, String(b))));
    const sysidIn = h('input', { class: 'input mono', type: 'number', min: '1', max: '255', value: f.sysid ?? '', placeholder: '1', disabled: !can, style: { maxWidth: '140px' } });
    const rateSel = h('select', { class: 'input', disabled: !can }, RATE_OPTS.map(([v, l]) => h('option', { value: v, selected: v === Number(f.link?.rate_pm || 0) }, l)));
    const videoSel = h('select', { class: 'input', disabled: !can }, VIDEO_OPTS.map(([v, l]) => h('option', { value: v, selected: v === Number(f.link?.video_pm || 0) }, l)));
    const costNote = h('div', { class: 'small muted', style: { margin: '-4px 0 12px' } });
    const drawCost = () => { costNote.textContent = costText(Number(rateSel.value), Number(videoSel.value)); };
    rateSel.addEventListener('change', drawCost);
    videoSel.addEventListener('change', drawCost);
    // Veri Paketleri: uydu hattı tüketimi seçilen pakete yazılır (her bağlantı türünde; dron ↔ köprü hattı yalnız TCP/UDP)
    const pkgSel = h('select', { class: 'input', disabled: !can }, h('option', { value: '' }, 'Pakete bağlı değil'));
    let satLine = f.link?.sat_line || 'kopru_sunucu';
    const lineSeg = segmented([['kopru_sunucu', 'Köprü ↔ sunucu'], ['dron_kopru', 'Dron ↔ köprü']], satLine, v => { satLine = v; });
    if (!can) lineSeg.querySelectorAll('button').forEach(b => { b.disabled = true; });
    const pkgNote = h('div', { class: 'small muted', style: { margin: '-4px 0 12px' } });
    const pkgBox = h('div');
    let pkgs = [];
    const drawPkg = () => {
      const p = pkgs.find(x => String(x.id) === pkgSel.value);
      pkgNote.textContent = p ? tr('Kalan {r} / {q} MB (%{u} kullanıldı) · dönem sonu {d} · {days} gün', { r: Math.round(p.remaining_mb), q: Math.round(p.quota_mb), u: p.pct ?? 0, d: p.period_end, days: p.days_left }) : '';
      clear(pkgBox, h('div', { class: 'row' }, field('Veri paketi', pkgSel, 'Dron Yönetimi › Veri Paketleri. Harcanan veri bu paketten düşer.'),
        p ? field('Uydu hattı', lineSeg, 'Köprü dronda (ör. Jetson): köprü ↔ sunucu. Köprü yerde, dron uydu ile bağlanıyorsa: dron ↔ köprü (TCP/UDP).') : null), p ? pkgNote : null);
    };
    pkgSel.addEventListener('change', drawPkg);
    api.get('/api/drone/packages/options').then(r => {
      pkgs = r.items || [];
      const cur = f.link?.package_id;
      if (cur && !pkgs.some(p => p.id === cur)) pkgs.push({ id: cur, name: tr('Paket #{id} (pasif)', { id: cur }), remaining_mb: 0, quota_mb: 0 });
      pkgSel.append(...pkgs.map(p => h('option', { value: p.id, selected: p.id === cur }, `${p.name}${p.remaining_mb != null && p.quota_mb ? ` · ${Math.round(p.remaining_mb)} MB` : ''}`)));
      drawPkg();
    }).catch(() => { pkgBox.hidden = true; });
    const linkFields = h('div');
    const drawLinkFields = () => {
      drawCost();
      clear(linkFields,
        linkType === 'serial' ? h('div', { class: 'row' }, field('Seri port', serialIn), field('Baud', baudSel))
          : linkType ? [h('div', { class: 'row' }, field('Sunucu / IP', hostIn), field('Port', portIn)),
            // Uydu modemi gibi ücretli hatlar: sürekli akan telemetri ve görüntü seyreltilir (köprü 1.1.7+)
            h('div', { class: 'row' }, field('Veri kısıtı (telemetri)', rateSel, 'Konum, irtifa, hız, yön, batarya ve uçuş kipi bu sıklıkla gelir.'),
              field('Video', videoSel, 'Sınırlıysa canlı yayın yerine belirli aralıkla tek kare.')), costNote]
            : h('div', { class: 'small muted', style: { marginBottom: '12px' } }, 'Bağlantı türünü seçin: Seri (USB telemetri), TCP ya da UDP (MAVLink akışı).'));
    };
    const typeSeg = segmented(LINK_TYPES, linkType, v => {
      linkType = v;
      if (!portIn.value && LINK_DEFAULT_PORT[v]) portIn.value = LINK_DEFAULT_PORT[v];   // tür seçilince port boşsa yaygın varsayılan
      drawLinkFields();
    });
    if (!can) typeSeg.querySelectorAll('button').forEach(b => { b.disabled = true; });
    const sysidField = () => field('MAVLink sysid', sysidIn, virtual ? 'Simülatörün dron kimliği (varsayılan 1).' : 'Aynı köprüde birden fazla dron varsa ayırt eder (1–255). Boş bırakılırsa köprünün ilk dronu.');
    const linkDetail = h('div', { class: 'flight-link' }, field('Bağlantı türü', typeSeg), linkFields, pkgBox, sysidField());
    // --- İkinci hat (isteğe bağlı): aynı drona ikinci köprü (ör. biri GSM, öteki RFD900). Canlı Uçuş iki hattı birlikte izler,
    // iyi olan hattı kendisi seçer; biri kesilince ötekine geçer. sysid ortaktır.
    let bridge2Id = f.bridge2_id || null;
    let link2Type = f.link2?.type || '';
    const bridge2Sel = h('select', { class: 'input', disabled: !can }, h('option', { value: '' }, 'İkinci hat yok'));
    const host2In = h('input', { class: 'input mono', value: f.link2?.host || '', placeholder: '192.168.4.1', disabled: !can });
    const port2In = h('input', { class: 'input mono', type: 'number', min: '1', max: '65535', value: f.link2?.port ?? '', disabled: !can });
    const serial2In = h('input', { class: 'input mono', value: f.link2?.serial || '', placeholder: '/dev/ttyUSB0 ya da COM3', disabled: !can });
    const baud2Sel = h('select', { class: 'input', disabled: !can }, BAUDS.map(b => h('option', { value: b, selected: b === Number(f.link2?.baud || 57600) }, String(b))));
    const link2Fields = h('div');
    const drawLink2Fields = () => clear(link2Fields,
      link2Type === 'serial' ? h('div', { class: 'row' }, field('Seri port', serial2In), field('Baud', baud2Sel))
        : link2Type ? h('div', { class: 'row' }, field('Sunucu / IP', host2In), field('Port', port2In))
          : h('div', { class: 'small muted', style: { marginBottom: '12px' } }, 'İkinci hattın bağlantı türünü seçin.'));
    const type2Seg = segmented(LINK_TYPES, link2Type, v => {
      link2Type = v;
      if (!port2In.value && LINK_DEFAULT_PORT[v]) port2In.value = LINK_DEFAULT_PORT[v];
      drawLink2Fields();
    });
    if (!can) type2Seg.querySelectorAll('button').forEach(b => { b.disabled = true; });
    const link2Detail = h('div', null, field('Bağlantı türü (2. hat)', type2Seg), link2Fields);
    const link2Box = h('div', { class: 'flight-link', style: { marginTop: '12px', paddingTop: '12px', borderTop: '1px dashed var(--line, #d5dbe3)' } },
      field('İkinci hat — köprü (isteğe bağlı)', bridge2Sel, 'Aynı drona ikinci haberleşme (ör. biri GSM, öteki RFD900). Canlı Uçuş iki hattı birlikte izler, iyi olanı kullanır; biri kesilince ötekine geçer.'),
      link2Detail);
    const drawLink2 = () => { link2Box.hidden = !bridgeId; link2Detail.hidden = !bridge2Id; if (bridge2Id) drawLink2Fields(); };
    bridge2Sel.addEventListener('change', () => { bridge2Id = bridge2Sel.value ? Number(bridge2Sel.value) : null; drawLink2(); });
    const drawLink = () => { linkDetail.hidden = !bridgeId; if (bridgeId) drawLinkFields(); drawLink2(); };
    const linkBody = h('div', null, h('div', { class: 'small muted' }, 'Köprüler yükleniyor…'));
    const linkFold = fold('Bağlantı', linkBody, { badge: virtual ? 'Sanal' : bridgeId ? `${f.bridge_name || tr('Köprü #{id}', { id: bridgeId })}${f.link?.type ? ` · ${linkText(f.link)}` : ''}` : 'Seçilmedi' });
    bridgeSel.addEventListener('change', () => {
      bridgeId = bridgeSel.value ? Number(bridgeSel.value) : null;
      drawLink();
      // Panel başlığındaki rozet seçimi izler (köprü adı; kaydedince tabloda tür/port da görünür)
      const b = linkFold.querySelector('.fold-badge');
      if (b) b.textContent = bridgeId ? bridgeSel.selectedOptions[0].textContent.split(' · ')[0] : 'Seçilmedi';
    });
    if (virtual) {
      clear(linkBody, h('div', { class: 'alert info', style: { marginBottom: '10px' } }, h('b', null, 'Sanal dron: '),
        'sunucu içi simülatör; köprü ve bağlantı ayarı gerekmez. Canlı Uçuş\'ta gerçek dron gibi uçar.'), sysidField());
    } else {
      api.get('/api/drone/bridges').then(list => {
        const bridges = [...list];
        // Uçuşun köprüsü listede yoksa (pasif/silinmiş) seçim kaybolmasın
        if (bridgeId && !bridges.some(b => b.id === bridgeId)) bridges.push({ id: bridgeId, name: f.bridge_name || tr('Köprü #{id}', { id: bridgeId }), online: !!f.bridge_online, missing: true });
        bridgeSel.append(...bridges.map(b => h('option', { value: b.id, selected: b.id === bridgeId },
          `${b.name} · ${b.online ? 'çevrimiçi' : 'çevrimdışı'}${b.missing ? ' · listede yok' : ''}`)));
        clear(linkBody, field('Dron köprüsü', bridgeSel, bridges.length
          ? 'Pilot cihazındaki köprü yazılımı (Dron Yönetimi › Dron Köprüleri). Köprü seçilince bağlantı türü ve erişim ayarları açılır.'
          : 'Kayıtlı köprü yok; Dron Yönetimi › Dron Köprüleri\'nden ekleyin.'), linkDetail, link2Box);
        const bridges2 = [...list];
        if (bridge2Id && !bridges2.some(b => b.id === bridge2Id)) bridges2.push({ id: bridge2Id, name: f.bridge2_name || tr('Köprü #{id}', { id: bridge2Id }), online: !!f.bridge2_online, missing: true });
        bridge2Sel.append(...bridges2.map(b => h('option', { value: b.id, selected: b.id === bridge2Id },
          `${b.name} · ${b.online ? 'çevrimiçi' : 'çevrimdışı'}${b.missing ? ' · listede yok' : ''}`)));
        drawLink();
      }).catch(err => {
        bridgesFailed = true;
        clear(linkBody, h('div', { class: 'alert warn', style: { marginBottom: 0 } },
          err?.status === 403 ? 'Dron Köprüleri yetkisi yok; bağlantı ayarını Dron Köprüleri yetkisi olan bir yönetici yapar.' : tr('Köprüler yüklenemedi: {msg}', { msg: err?.message || String(err) })),
          bridgeId ? h('div', { class: 'small muted', style: { marginTop: '8px' } },
            `Mevcut bağlantı: ${f.bridge_name || ''}${f.link?.type ? ` · ${linkText(f.link)}` : ''}${f.sysid ? ` · sysid ${f.sysid}` : ''}`) : null);
      });
    }
    // PUT body'ye eklenecek bağlantı alanları; istemci doğrulaması (hata varsa Bağlantı paneli açılır)
    const pkgPart = () => (pkgSel.value ? { package_id: Number(pkgSel.value), sat_line: satLine } : {});
    const link2Payload = fail => {
      if (!bridgeId || !bridge2Id) return { bridge2_id: null, link2: null };
      if (bridge2Id === bridgeId) fail('İkinci hat birinci hatla aynı köprü olamaz');
      if (!link2Type) fail('İkinci hattın bağlantı türünü seçin (Seri / TCP / UDP)');
      if (link2Type === 'serial') {
        if (!serial2In.value.trim()) fail('İkinci hat için seri port girin');
        return { bridge2_id: bridge2Id, link2: { type: 'serial', serial: serial2In.value.trim(), baud: Number(baud2Sel.value) } };
      }
      const port2 = Number(port2In.value);
      if (!host2In.value.trim()) fail('İkinci hat için sunucu adresi / IP girin');
      if (!Number.isInteger(port2) || port2 < 1 || port2 > 65535) fail('İkinci hat portu 1–65535 arası olmalı');
      return { bridge2_id: bridge2Id, link2: { type: link2Type, host: host2In.value.trim(), port: port2 } };
    };
    const linkPayload = () => {
      if (bridgesFailed) return {};
      const fail = msg => { linkFold.toggle(true); throw new Error(msg); };
      const sysid = sysidIn.value === '' ? null : Number(sysidIn.value);
      if (sysid !== null && (!Number.isInteger(sysid) || sysid < 1 || sysid > 255)) fail('MAVLink sysid 1–255 arası olmalı');
      if (virtual) return { bridge_id: null, sysid, link: null };
      if (!bridgeId) return { bridge_id: null, sysid: null, link: null };
      if (!linkType) fail('Bağlantı türünü seçin (Seri / TCP / UDP)');
      if (linkType === 'serial') {
        if (!serialIn.value.trim()) fail('Seri port girin (ör. /dev/ttyUSB0 ya da COM3)');
        if (pkgSel.value && satLine === 'dron_kopru') fail('Dron ↔ köprü uydu hattı yalnız TCP / UDP bağlantıda olabilir');
        return { bridge_id: bridgeId, sysid, link: { type: 'serial', serial: serialIn.value.trim(), baud: Number(baudSel.value), ...pkgPart() }, ...link2Payload(fail) };
      }
      const port = Number(portIn.value);
      if (!hostIn.value.trim()) fail('Sunucu adresi / IP girin');
      if (!Number.isInteger(port) || port < 1 || port > 65535) fail('Port 1–65535 arası olmalı');
      const rate = Number(rateSel.value), video = Number(videoSel.value);
      return { bridge_id: bridgeId, sysid, link: { type: linkType, host: hostIn.value.trim(), port, ...(rate ? { rate_pm: rate } : {}), ...(video ? { video_pm: video } : {}), ...pkgPart() }, ...link2Payload(fail) };
    };
    const file = h('input', { class: 'input', type: 'file', accept: FLIGHT_LOG_ACCEPT, style: { height: 'auto', padding: '6px' } });
    const progress = uploadPanel();
    const remote = ctx.meta.remote;   // internetten bağlanıldı: video/log yalnızca yerel ağdan yüklenir
    const canUpload = can && !['BASLANGIC', 'IPTAL'].includes(t.status) && f.log_status !== 'ISLENIYOR';
    const canVideo = can && !['BASLANGIC', 'IPTAL'].includes(t.status);
    const videoInput = h('input', { class: 'input', type: 'file', accept: 'video/*', multiple: true, style: { height: 'auto', padding: '6px' } });
    const videoProgress = uploadPanel();
    const videoList = h('div', { class: 'video-list' }, f.videos.length ? f.videos.map(v => h('div', { class: 'video-item' },
      h('button', { class: 'btn sm primary', type: 'button', onclick: () => playVideo(v) }, '▶ İzle'),
      h('div', { class: 'grow' }, h('b', null, v.file_name),
        h('div', { class: 'small muted' }, `${(v.size / 1048576).toFixed(1)} MB · ${v.uploaded_by_name || ''} · ${fmtDateTime(v.uploaded_at)}`)),
      (t.can.manage || v.uploaded_by === ctx.user.id) ? h('button', { class: 'btn sm ghost', type: 'button', onclick: async () => {
        if (!await confirmDialog('Videoyu sil', tr('{name} silinsin mi?', { name: v.file_name }), { okLabel: 'Sil', danger: true })) return;
        try { await api.del(`/api/field/videos/${v.id}`); toast('Video silindi'); await load(); } catch (err) { toastError(err); }
      } }, 'Sil') : null)) : h('div', { class: 'small muted' }, 'Henüz video yüklenmedi'));
    modal({
      title: tr('Uçuş — {id}', { id: f.queue_no || f.order_code || f.drone_code }),
      onClose: () => { progress.abort(); videoProgress.abort(); },   // pencere kapanırsa süren yükleme iptal edilir
      // Katlanabilir paneller: [Uçuş bilgileri] [Bağlantı] [Uçuş logu] [Uçuş videoları (n)] — ilk panel açık
      body: h('div', { class: 'flight-edit' },
        fold('Uçuş bilgileri', [field('Fırlatma sistemi', h('div', null, choice, launchHint)), field('Uçuş notu', note)], { open: true }),
        linkFold,
        fold('Uçuş logu', h('div', null,
          f.log_status ? h('div', { style: { marginBottom: '8px' } }, logBadge(f.log_status), ' ', logFormatBadge({ file_name: f.log_file }), ' ', h('span', { class: 'small muted' }, f.log_file || ''),
            f.log_status === 'TAMAM' ? [' · ', h('a', { href: `#/field/report/${f.log_id}` }, 'Raporu aç')] : null) : null,
          canUpload ? (remote ? localUploadNotice(ctx.meta, 'Uçuş logu') : [file, progress]) : h('div', { class: 'small muted' },
            t.status === 'BASLANGIC' ? 'Log, görev başladıktan sonra yüklenebilir.' : f.log_status === 'ISLENIYOR' ? 'Log analiz ediliyor…' : 'Log yükleme yetkiniz yok.'),
          canUpload ? h('div', { class: 'hint', style: { marginTop: '6px' } }, 'Yeni log yüklerseniz bu uçuşun raporu yeniden oluşturulur. En fazla 2 GB.') : null),
        { badge: f.log_status ? logBadge(f.log_status) : 'Yüklenmedi' }),
        fold(tr('Uçuş videoları ({n})', { n: f.videos.length }), h('div', null, videoList,
          canVideo ? h('div', { style: { marginTop: '8px' } }, remote ? localUploadNotice(ctx.meta, 'Uçuş videosu') : [videoInput, videoProgress]) : null,
          canVideo ? h('div', { class: 'hint', style: { marginTop: '6px' } }, 'Birden fazla video seçebilirsiniz; boyut sınırı yoktur, büyük dosyalar parça parça yüklenir.') : null))),
      actions: can ? [
        { label: 'Vazgeç' },
        {
          label: 'Kaydet', class: 'primary', onClick: async () => {
            // Bağlantı alanları (bridge_id / sysid / link) doğrulanıp body'ye eklenir; köprü listesi alınamadıysa gönderilmez
            await api.put(`/api/field/flights/${f.id}`, { launch: launch || null, note: note.value.trim() || null, ...linkPayload() });
            const vids = remote ? [] : [...(videoInput.files || [])];
            try {
              if (vids.length) {
                const signal = videoProgress.start();
                for (const [i, v] of vids.entries()) {
                  await uploadChunked(v, `/api/field/flights/${f.id}/videos`,
                    pct => videoProgress.set(tr('{name} ({i}/{total}) yükleniyor…', { name: v.name, i: i + 1, total: vids.length }), pct), signal);
                }
                videoProgress.done();
                toast(tr('{n} video yüklendi', { n: vids.length }));
              }
              if (!remote && file.files?.[0]) {
                const signal = progress.start();
                const uploadId = await uploadLarge(file.files[0], 'flightlogs', pct => progress.set(tr('{name} yükleniyor…', { name: file.files[0].name }), pct), signal);
                progress.done();
                await api.post(`/api/field/flights/${f.id}/flight-log/chunked`, { upload_id: uploadId });
                toast('Log yüklendi, analiz ediliyor');
              } else if (!vids.length) {
                toast('Uçuş bilgisi kaydedildi');
              }
            } catch (err) {
              progress.done();
              videoProgress.done();
              if (!err.canceled) throw err;
              toast('Yükleme iptal edildi');
              await load();
              return true;   // pencere açık kalır; yeniden dosya seçilebilir
            }
            await load();
          },
        },
      ] : [{ label: 'Kapat' }],
    });
  }

  function playVideo(v) {
    const player = h('video', { src: fileUrl(v.file), controls: true, autoplay: true, playsinline: true, preload: 'metadata', class: 'video-player' });
    modal({
      title: v.file_name, wide: true, onClose: () => { player.pause(); player.removeAttribute('src'); player.load(); },
      body: h('div', null, player,
        h('div', { class: 'small muted', style: { marginTop: '6px' } },
          'Oynatılamıyorsa (ör. iPhone HEVC .mov) ', h('a', { href: fileUrl(v.file), download: v.file_name }, 'dosyayı indirin'), '.')),
      actions: [{ label: 'Kapat', class: 'primary' }],
    });
  }

  // Masraf Yönetimi
  async function drawExpenses() {
    const [meta, people] = await Promise.all([api.get('/api/field/meta'), api.get('/api/people')]);
    if (tab !== 'expenses') return;   // beklerken başka sekmeye geçildi
    const spender = h('select', { class: 'input' }, people.map(p => h('option', { value: p.id, selected: p.id === ctx.user.id }, p.full_name)));
    const date = h('input', { class: 'input', type: 'date', value: new Date().toISOString().slice(0, 10) });
    const cat = h('select', { class: 'input' }, meta.expense_categories.map(c => h('option', { value: c }, c)));
    const amount = h('input', { class: 'input', type: 'number', min: '0', step: '0.01', placeholder: '0,00' });
    const desc = h('input', { class: 'input', placeholder: 'Açıklama' });
    const receipt = h('input', { class: 'input', type: 'file', accept: 'image/*,.pdf', style: { height: 'auto', padding: '6px' } });
    const addModal = () => modal({
      title: 'Masraf Ekle',
      body: h('div', null,
        h('div', { class: 'row' }, field('Tarih', date), field('Tutar (₺)', amount)),
        h('div', { class: 'row' }, field('Masrafı yapan', spender), field('Kategori', cat)),
        field('Açıklama', desc), field('Fiş / fatura (isteğe bağlı)', receipt)),
      actions: [{ label: 'Vazgeç' }, { label: 'Masraf Ekle', class: 'primary', onClick: async () => {
        if (!(Number(amount.value) > 0)) throw new Error('Tutar girin');
        const fd = new FormData();
        fd.append('spent_on', date.value);
        fd.append('category', cat.value);
        fd.append('amount', amount.value);
        fd.append('description', desc.value.trim());
        if (spender.value) fd.append('spent_by', spender.value);
        if (receipt.files[0]) fd.append('receipt', receipt.files[0]);
        await api.post(`/api/field/tasks/${id}/expenses`, fd);
        toast('Masraf eklendi');
        await load();
      } }],
    });
    if (t.can.expenses) setTabActions(h('button', { class: 'btn primary', type: 'button', onclick: addModal }, svgIcon(icons.plus), 'Masraf Ekle'));
    const byCat = {};
    const byPerson = {};
    t.expenses.forEach(e => {
      byCat[e.category] = (byCat[e.category] || 0) + e.amount;
      const who = e.spent_by_name || e.created_by_name || '—';
      byPerson[who] = (byPerson[who] || 0) + e.amount;
    });
    clear(body,
      Object.keys(byCat).length ? h('div', { class: 'chips', style: { justifyContent: 'flex-start', margin: '0 0 10px' } },
        Object.entries(byCat).map(([k, v]) => h('span', { class: 'chip' }, `${k}: ${tl(v)}`)),
        h('span', { class: 'chip', style: { fontWeight: 700 } }, tr('Toplam: {amount}', { amount: tl(t.expense_total) }))) : null,
      Object.keys(byPerson).length > 1 ? h('div', { class: 'chips', style: { justifyContent: 'flex-start', margin: '0 0 10px' } },
        Object.entries(byPerson).map(([k, v]) => h('span', { class: 'chip' }, `${k}: ${tl(v)}`))) : null,
      t.expenses.length ? h('div', { class: 'table-wrap' }, h('table', null,
        h('thead', null, h('tr', null, ['Tarih', 'Masrafı yapan', 'Kategori', 'Açıklama', 'Tutar', 'Fiş', 'Giren', ''].map(c => h('th', { class: c === 'Tutar' ? 'num' : '' }, c)))),
        h('tbody', null, t.expenses.map(e => h('tr', null,
          h('td', null, fmtDate(e.spent_on)),
          h('td', null, h('b', null, e.spent_by_name || e.created_by_name || '—')),
          h('td', null, e.category),
          h('td', { style: { whiteSpace: 'normal' } }, e.description || '—'),
          h('td', { class: 'num' }, h('b', null, tl(e.amount))),
          h('td', null, e.receipt ? h('a', { href: `/api/files/${e.receipt}`, target: '_blank' }, 'Görüntüle') : '—'),
          h('td', { class: 'muted' }, e.created_by_name || '—'),
          h('td', { class: 'num' }, (t.can.manage || e.created_by === ctx.user.id)
            ? h('button', { class: 'btn sm ghost', onclick: async () => {
              if (!await confirmDialog('Masrafı sil', tr('{cat} · {amount} silinsin mi?', { cat: e.category, amount: tl(e.amount) }), { okLabel: 'Sil', danger: true })) return;
              try { await api.del(`/api/field/expenses/${e.id}`); toast('Silindi'); await load(); } catch (err) { toastError(err); }
            } }, 'Sil') : null))))))
        : h('div', { class: 'card empty' }, 'Bu görev için masraf girilmedi'));
  }

  // Yol Yönetimi: görev yeri + göreve giden araçlar (her aracın şoförü ve km'leri ayrı)
  // İSG Kontrol: görevdeki her kişinin KKD maddeleri için saha sorumlusunun Yaptı / Yapmadı işareti (raporda da görünür)
  async function drawIsg() {
    let list;
    try { list = await api.get(`/api/field/tasks/${id}/isg`); } catch (err) { return clear(body, h('div', { class: 'card empty' }, err.message)); }
    const can = t.can.isg;
    const set = async (p, item, status) => {
      try { list = await api.put(`/api/field/tasks/${id}/isg`, { user_id: p.user_id, item: item.name, status, note: item.note || '' }); render(); }
      catch (err) { toastError(err); }
    };
    const render = () => {
      const total = list.reduce((a, p) => a + p.ppe.length, 0), done = list.reduce((a, p) => a + p.ppe.filter(x => x.status).length, 0);
      clear(body, h('div', { class: 'isgc' },
        h('div', { class: 'card card-pad isgc-head' }, h('b', null, tr('İSG Kontrolü · {done}/{total} madde işaretlendi', { done, total })),
          h('span', { class: 'small muted' }, can ? 'Her kişinin KKD maddeleri için sahada “Yaptı” ya da “Yapmadı” işaretleyin. Görev raporunda görünür.'
            : 'İşaretlemeyi saha sorumlusu yapar.')),
        list.map(p => h('section', { class: 'card card-pad isgc-person' },
          h('div', { class: 'isgc-ph' }, h('b', null, p.name), h('span', { class: 'small muted' }, p.roles.join(', ')),
            p.position ? h('span', { class: 'badge blue' }, p.position) : null),
          p.emergency ? h('div', { class: 'isgc-em' }, h('b', null, 'Acil durum görevi: '), p.emergency) : null,
          p.trainings_expired.length || p.trainings_missing.length ? h('div', { class: 'isgc-warn' },
            p.trainings_expired.length ? tr('Süresi dolan eğitim: {list}. ', { list: p.trainings_expired.join(', ') }) : '',
            p.trainings_missing.length ? tr('Alındığı tarihi girilmemiş eğitim: {n}', { n: p.trainings_missing.length }) : '') : null,
          p.ppe.length ? h('table', { class: 'table isgc-table' },
            h('thead', null, h('tr', null, ['KKD', 'Kullanım yeri / zamanı', 'Durum'].map(c => h('th', null, c)))),
            h('tbody', null, p.ppe.map(x => h('tr', { class: x.status === 'YAPMADI' ? 'no' : x.status === 'YAPTI' ? 'yes' : '' },
              h('td', null, x.name), h('td', { class: 'small' }, x.usage || ''),
              h('td', { class: 'nowrap' },
                h('button', { class: `isgc-btn yes ${x.status === 'YAPTI' ? 'on' : ''}`, type: 'button', disabled: !can, onclick: () => set(p, x, x.status === 'YAPTI' ? null : 'YAPTI') }, '✓ Yaptı'),
                h('button', { class: `isgc-btn no ${x.status === 'YAPMADI' ? 'on' : ''}`, type: 'button', disabled: !can, onclick: () => set(p, x, x.status === 'YAPMADI' ? null : 'YAPMADI') }, '✗ Yapmadı'),
                x.checked_by_name ? h('div', { class: 'small muted' }, `${x.checked_by_name} · ${fmtDateTime(x.checked_at)}`) : null)))))
            : h('div', { class: 'small muted' }, 'Bu kişi için İK’da KKD tanımlı değil (İK › personel › İSG › KKD).')))));
    };
    render();
  }

  // Ekipman Listesi: Modül Ayarları'ndaki standart liste göreve kopyalanır; saha yöneticisi göreve özel çıkarır / ekler / miktar girer
  function drawEquipment() {
    const can = t.can.manage;
    const list = t.equipment || [];
    const fmtQ = v => Number(v).toLocaleString('tr-TR', { maximumFractionDigits: 2 });
    const save = async (e, patch) => {
      try { t.equipment = await api.put(`/api/field/tasks/${id}/equipment/${e.id}`, patch); drawEquipment(); } catch (err) { toastError(err); }
    };
    const rows = list.map((e, i) => {
      const q = h('input', { class: 'input eq-qty', type: 'number', min: '0', step: 'any', value: e.qty, disabled: !can });
      q.addEventListener('change', () => save(e, { qty: Number(q.value) || 0 }));
      return h('tr', null,
        h('td', { class: 'num muted' }, i + 1),
        h('td', null, h('b', null, e.name), e.product_code ? h('span', { class: 'eq-code', style: { marginLeft: '6px' } }, e.product_code) : null, e.std_id ? null : h('span', { class: 'badge blue', style: { marginLeft: '6px' } }, 'göreve özel'),
          e.note ? h('div', { class: 'small muted' }, e.note) : null),
        h('td', { class: 'nowrap' }, can ? q : fmtQ(e.qty), ' ', h('span', { class: 'muted' }, e.unit || '')),
        h('td', { class: 'num' }, can ? h('button', { class: 'btn sm danger', title: 'Bu görevden çıkar', onclick: async () => {
          try { t.equipment = await api.del(`/api/field/tasks/${id}/equipment/${e.id}`); drawEquipment(); } catch (err) { toastError(err); }
        } }, 'Çıkar') : null));
    });
    let chosen = null;
    const unit0 = () => unit;
    const pick = stockPicker({ onPick: p => { chosen = p; if (p?.unit) unit0().value = p.unit; } });
    const qty = h('input', { class: 'input eq-qty', type: 'number', min: '0', step: 'any', value: '1' });
    const unit = h('input', { class: 'input eq-unit', placeholder: 'birim', value: 'adet' });
    const addModal = () => modal({
      title: 'Ekipman Ekle',
      body: h('div', null, field('Ekipman (stoktan)', pick.el), h('div', { class: 'row' }, field('Miktar', qty), field('Birim', unit)),
        h('p', { class: 'small muted' }, 'Stoktaki tüm ürünlerden aranır (en az 3 harf). Yalnızca bu göreve eklenir; standart liste Program Ayarları › Modül Ayarları’ndan değişir.')),
      actions: [{ label: 'Vazgeç' }, { label: 'Ekle', class: 'primary', onClick: async () => {
        if (!chosen) throw new Error('Ekipmanı stoktaki ürünlerden arayıp seçin');
        t.equipment = await api.post(`/api/field/tasks/${id}/equipment`, { product_id: chosen.id, qty: Number(qty.value) || 1, unit: unit.value.trim() });
        drawEquipment();
      } }],
    });
    if (can) setTabActions(h('div', { class: 'btn-join' },
      h('button', { class: 'btn', type: 'button', title: 'Görevdeki değişiklikleri silip standart listeyi yeniden yükle', onclick: async () => {
        if (!await confirmDialog('Standart listeye dön', 'Bu görevdeki ekipman değişiklikleri silinip standart liste yeniden yüklensin mi?', { okLabel: 'Standart listeyi yükle' })) return;
        try { t.equipment = await api.post(`/api/field/tasks/${id}/equipment/reset`, {}); drawEquipment(); } catch (err) { toastError(err); }
      } }, 'Standart Liste')),
      h('button', { class: 'btn primary', type: 'button', onclick: addModal }, svgIcon(icons.plus), 'Ekipman Ekle'));
    clear(body, h('div', { class: 'card card-pad' },
      h('div', { class: 'eq-head' }, h('div', null, h('b', null, tr('Ekipman Listesi ({n} kalem)', { n: list.length })),
        h('div', { class: 'small muted' }, 'Program Ayarları › Modül Ayarları › Saha Yönetimi’ndeki standart liste her göreve otomatik eklenir. Bu görev için çıkarabilir, ekleyebilir ve miktarları değiştirebilirsiniz.'))),
      list.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'eq-table' },
        h('thead', null, h('tr', null, ['#', 'Ekipman', 'Miktar', ''].map(c => h('th', null, c)))), h('tbody', null, rows)))
        : h('div', { class: 'empty small' }, 'Bu görev için ekipman listesi boş.')));
  }

  async function drawRoad() {
    const [locations, vehicles, drivers] = await Promise.all([api.get('/api/field/locations'), api.get('/api/field/vehicles'),
      api.get(`/api/people?role=${encodeURIComponent('Şoför')}`)]);
    if (tab !== 'road') return;
    const can = t.can.road;
    const opt = (list, cur, label, text) => [h('option', { value: '' }, label),
      ...list.filter(x => x.active !== 0 || x.id === cur).map(x => h('option', { value: x.id, selected: x.id === cur }, text(x)))];
    const num = v => (v === '' ? null : Number(v));
    const kmInput = (value, disabled) => h('input', { class: 'input', type: 'number', min: '0', step: '1', value: value ?? '', disabled, style: { width: '120px' } });

    // Görev geneli: görev yeri ve not
    const place = h('select', { class: 'input', disabled: !can }, opt(locations, t.location_id, 'Görev yeri seçin', l => l.name));
    const note = h('input', { class: 'input', value: t.road_note || '', disabled: !can, placeholder: 'Güzergâh, açıklama…' });
    const saveTask = h('button', { class: 'btn primary', onclick: async () => {
      saveTask.disabled = true;
      try {
        await api.put(`/api/field/tasks/${id}/road`, { location_id: place.value ? Number(place.value) : null, road_note: note.value.trim() || null });
        toast('Görev yeri kaydedildi');
        await load();
      } catch (err) { toastError(err); } finally { saveTask.disabled = false; }
    } }, 'Kaydet');

    // Araç satırları
    const rows = t.vehicles.map(v => {
      const editable = can || t.can.road_own.includes(v.id);
      const drv = h('select', { class: 'input', disabled: !can }, opt(drivers, v.driver_id, 'Şoför seçin', d => d.full_name));
      const s0 = kmInput(v.start_km, !editable), s1 = kmInput(v.end_km, !editable);
      const dist = h('b', { class: 'road-dist' });
      const calc = () => {
        dist.textContent = s0.value !== '' && s1.value !== '' ? (Number(s1.value) >= Number(s0.value) ? km(Number(s1.value) - Number(s0.value)) : 'Hatalı') : '—';
      };
      [s0, s1].forEach(i => i.addEventListener('input', calc));
      calc();
      const save = h('button', { class: 'btn sm primary', onclick: async () => {
        try {
          await api.put(`/api/field/task-vehicles/${v.id}`, { driver_id: drv.value ? Number(drv.value) : null, start_km: num(s0.value), end_km: num(s1.value), note: v.note });
          toast(tr('{plate} kaydedildi', { plate: v.plate }));
          await load();
        } catch (err) { toastError(err); }
      } }, 'Kaydet');
      const del = h('button', { class: 'btn sm danger', onclick: async () => {
        if (!await confirmDialog('Aracı çıkar', tr('{plate} bu görevden çıkarılsın mı?', { plate: v.plate }), { okLabel: 'Çıkar', danger: true })) return;
        try { await api.del(`/api/field/task-vehicles/${v.id}`); toast('Araç çıkarıldı'); await load(); } catch (err) { toastError(err); }
      } }, 'Çıkar');
      return h('tr', null,
        h('td', null, h('b', { class: 'mono' }, v.plate), v.vehicle_description ? h('div', { class: 'small muted' }, v.vehicle_description) : null),
        h('td', null, drv), h('td', null, s0), h('td', null, s1), h('td', null, dist),
        h('td', { style: { whiteSpace: 'nowrap' } }, editable ? save : null, ' ', can ? del : null));
    });

    // Araç ekleme
    const used = new Set(t.vehicles.map(v => v.vehicle_id));
    const newPlate = h('select', { class: 'input' }, h('option', { value: '' }, 'Araç seçin'),
      vehicles.filter(v => v.active && !used.has(v.id)).map(v => h('option', { value: v.id }, `${v.plate}${v.description ? ` · ${v.description}` : ''}`)));
    const newDriver = h('select', { class: 'input' }, opt(drivers, t.driver_id, 'Şoför seçin', d => d.full_name));
    const newStart = kmInput('', false);
    newStart.placeholder = 'Başlangıç km';
    const addModal = () => modal({
      title: 'Göreve Araç Ekle',
      body: h('div', null, field('Araç', newPlate), field('Şoför', newDriver), field('Başlangıç km', newStart),
        h('p', { class: 'small muted' }, 'Bitiş km’sini görev dönüşünde şoför ya da saha yöneticisi girer. Listede olmayan araç için: ',
          h('a', { href: '#/field/places' }, 'görev yerlerini ve araçları yönet'), '.')),
      actions: [{ label: 'Vazgeç' }, { label: 'Araç Ekle', class: 'primary', onClick: async () => {
        if (!newPlate.value) throw new Error('Araç seçin');
        await api.post(`/api/field/tasks/${id}/vehicles`, { vehicle_id: Number(newPlate.value),
          driver_id: newDriver.value ? Number(newDriver.value) : null, start_km: num(newStart.value) });
        toast('Araç eklendi');
        await load();
      } }],
    });
    if (can) setTabActions(h('button', { class: 'btn primary', type: 'button', onclick: addModal }, svgIcon(icons.plus), 'Araç Ekle'));

    clear(body,
      h('div', { class: 'card card-pad', style: { marginBottom: '12px' } },
        h('div', { class: 'row' }, field('Görev yeri', place), field('Not', note)),
        can ? h('div', { style: { display: 'flex', justifyContent: 'flex-end' } }, saveTask) : null),
      h('div', { class: 'card card-pad' },
        h('div', { style: { display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '10px', flexWrap: 'wrap' } },
          h('h2', { style: { fontSize: '15px', margin: 0 } }, tr('Göreve giden araçlar ({n})', { n: t.vehicles.length })),
          h('span', { style: { flex: 1 } }),
          h('span', null, 'Toplam gidilen yol: ', h('b', null, km(t.distance_km)))),
        t.vehicles.length ? h('div', { class: 'table-wrap' }, h('table', null,
          h('thead', null, h('tr', null, ['Araç', 'Şoför', 'Başlangıç km', 'Bitiş km', 'Gidilen yol', ''].map(c => h('th', null, c)))),
          h('tbody', null, rows))) : h('div', { class: 'empty small' }, 'Bu göreve henüz araç eklenmedi'),
        h('div', { style: { display: 'flex', alignItems: 'center', gap: '10px', marginTop: '10px' } },
          h('a', { href: '#/field/places' }, 'Görev yerlerini ve araçları yönet'),
          h('span', { style: { flex: 1 } }),
          h('span', { class: 'small muted' }, can ? 'Her aracın km bilgisini kendi şoförü de girebilir.'
            : 'Yalnızca şoförü olduğunuz aracın km bilgisini girebilirsiniz.'))));
  }

  // Araç Çıkışı (QR): saha görevine giden personel araç bazında gruplanır; her grup için onaysız QR çıkış kodu üretilir.
  // Güvenlikte okutulunca personel "şirket dışında" sayılır (görev formundan farklı olarak yönetici onayı gerekmez).
  async function drawExits() {
    const [staffRes, groupsRes, vehRes] = await Promise.all([
      api.get('/api/me/duties/staff').catch(() => ({ items: [] })),
      api.get(`/api/field/tasks/${id}/vehicles-exit`).catch(() => ({ items: [] })),
      api.get('/api/me/duties/vehicles').catch(() => ({ items: [] })),
    ]);
    if (tab !== 'exits') return;
    const employees = staffRes.items || [];
    const groups = groupsRes.items || [];
    const vehicles = vehRes.items || [];
    const can = t.can.manage || t.can.expenses;   // saha sorumlusu/sistem yöneticisi ya da görevdeki kişi

    // Şirkete döndü: grup "Görevde"den düşer VE aracı güvenlik kaydında içeri alınır.
    const markReturn = async (g) => {
      if (!await confirmDialog('Şirkete Döndü', tr('{plate} grubu fabrikaya döndü mü? Araç içeri alınacak.',
        { plate: g.vehicle_plate || 'Araçsız' }), { okLabel: 'Şirkete Döndü' })) return;
      try { await api.post(`/api/field/vehicles-exit/${g.id}/return`, {}); toast('Şirkete döndü işaretlendi'); await drawExits(); }
      catch (err) { toastError(err); }
    };
    // Görevi Bitir: grubu tamamlar (araca dokunulmaz). Modal: "Uçuş yapıldı mı?" — Hayır ise açıklama zorunlu.
    const completeGroup = (g) => {
      let flew = true;
      const note = h('textarea', { class: 'input', rows: 3, placeholder: 'Görev / uçuş açıklaması' });
      const noteField = field('Açıklama', note, 'Uçuş yapılmadıysa zorunlu.');
      const mkRadio = (val, label) => {
        const r = h('label', { class: 'radio', style: { marginRight: '14px' } },
          h('input', { type: 'radio', name: 'flew', checked: val, onchange: () => { flew = val; } }), ' ' + label);
        return r;
      };
      modal({
        title: tr('Görevi Bitir · {plate}', { plate: g.vehicle_plate || 'Araçsız' }),
        body: h('div', null,
          field('Uçuş yapıldı mı?', h('div', null, mkRadio(true, 'Evet'), mkRadio(false, 'Hayır'))),
          noteField),
        actions: [{ label: 'Vazgeç' }, { label: 'Görevi Bitir', class: 'primary', onClick: async () => {
          const n = note.value.trim();
          if (!flew && !n) { toast('Uçuş yapılmadıysa açıklama girin', 'err'); return true; }
          await api.post(`/api/field/vehicles-exit/${g.id}/complete`, { flew, note: n || null });
          toast('Görev grubu bitirildi');
          await drawExits();
        } }],
      });
    };

    // Mevcut çıkış grupları (QR göster / iptal)
    const groupCards = groups.map(g => {
      const returned = !!g.returned_at;
      const retBadge = returned
        ? h('span', { class: 'badge green' }, g.return_kind === 'bitir'
          ? (g.flew === 0 ? 'Bitti · uçulmadı' : 'Görev bitti') : 'Şirkete döndü')
        : null;
      return h('div', { class: 'card card-pad', style: { marginBottom: '8px' } },
        h('div', { style: { display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' } },
          g.vehicle_plate ? h('b', { class: 'mono' }, g.vehicle_plate) : h('span', { class: 'muted' }, 'Araçsız / kendi aracı'),
          retBadge,
          h('span', { style: { flex: 1, minWidth: '120px' } }, g.people_names || '—'),
          g.pass_token && !returned ? h('button', { class: 'btn sm primary', type: 'button', onclick: () => showExitQr(g) }, 'QR Göster') : null,
          can && !returned ? h('button', { class: 'btn sm', type: 'button', onclick: () => markReturn(g) }, 'Şirkete Döndü') : null,
          can && !returned ? h('button', { class: 'btn sm', type: 'button', onclick: () => completeGroup(g) }, 'Görevi Bitir') : null,
          can && !returned ? h('button', { class: 'btn sm danger', type: 'button', onclick: async () => {
            if (!await confirmDialog('Çıkışı iptal et', tr('{plate} çıkış grubu iptal edilsin mi? QR geçersiz olur.',
              { plate: g.vehicle_plate || 'Araçsız' }), { okLabel: 'İptal Et', danger: true })) return;
            try { await api.del(`/api/field/vehicles-exit/${g.id}`); toast('Çıkış grubu iptal edildi'); await drawExits(); }
            catch (err) { toastError(err); }
          } }, 'İptal') : null));
    });

    // Yeni araç grupları: her araç için plaka (serbest) + yolcu seçimi; "Araç Ekle" ile satır eklenir
    const rowsBox = h('div');
    const vehicleRows = [];
    const addRow = () => {
      // Plaka serbest metin değil; şirket araçları (Fleet / Saha) arasından seçilir.
      const plate = h('select', { class: 'input', style: { maxWidth: '220px' } }, h('option', { value: '' }, 'Araçsız / kendi aracı'),
        vehicles.map(v => h('option', { value: v.plate }, v.plate + (v.description ? ` · ${v.description}` : ''))));
      const sel = h('select', { class: 'input', multiple: true, size: Math.min(Math.max(employees.length, 3), 8) },
        employees.map(e => h('option', { value: e.id }, e.name + (e.title ? ` · ${e.title}` : ''))));
      const row = { plate, sel, el: null };
      const rm = h('button', { class: 'btn sm ghost', type: 'button', onclick: () => { row.el.remove(); const i = vehicleRows.indexOf(row); if (i >= 0) vehicleRows.splice(i, 1); } }, 'Kaldır');
      row.el = h('div', { class: 'card card-pad', style: { marginBottom: '8px' } },
        h('div', { style: { display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '6px' } },
          h('b', null, 'Araç'), plate, h('span', { style: { flex: 1 } }), vehicleRows.length ? rm : null),
        field('Yolcular (birden fazla seçmek için Ctrl/Cmd ile tıklayın)', sel));
      vehicleRows.push(row);
      rowsBox.append(row.el);
    };
    addRow();

    const save = h('button', { class: 'btn primary', type: 'button', onclick: async () => {
      const vehicles = vehicleRows.map(r => ({
        plate: r.plate.value.trim() || null,
        employee_ids: [...r.sel.selectedOptions].map(o => Number(o.value)),
      })).filter(v => v.employee_ids.length);
      if (!vehicles.length) { toast('En az bir araç için yolcu seçin', 'err'); return; }
      save.disabled = true;
      try {
        await api.post(`/api/field/tasks/${id}/vehicles-exit`, { vehicles });
        toast('Araç çıkış grupları oluşturuldu; QR hazır');
        await drawExits();
      } catch (err) { toastError(err); } finally { save.disabled = false; }
    } }, 'Çıkış Gruplarını Oluştur');

    clear(body,
      h('div', { class: 'card card-pad', style: { marginBottom: '12px' } },
        h('p', { class: 'small muted', style: { marginTop: 0 } },
          'Saha görevine giden personel araç bazında gruplanır; her grup için güvenlikte okutulacak QR üretilir. '
          + 'Görev formundan farklı olarak yönetici onayı gerekmez; QR okutulan personel "şirket dışında" sayılır.'),
        groups.length ? h('div', null, h('h2', { style: { fontSize: '14px', margin: '4px 0 8px' } }, tr('Oluşturulan çıkış grupları ({n})', { n: groups.length })), groupCards) : null,
        can ? h('div', null,
          h('h2', { style: { fontSize: '14px', margin: '12px 0 8px' } }, 'Yeni araç çıkış grupları'),
          rowsBox,
          h('div', { style: { display: 'flex', gap: '8px', marginTop: '4px' } },
            h('button', { class: 'btn', type: 'button', onclick: () => addRow() }, svgIcon(icons.plus), 'Araç Ekle'),
            h('span', { style: { flex: 1 } }), save))
          : (groups.length ? null : h('div', { class: 'empty small' }, 'Bu görev için henüz araç çıkışı oluşturulmadı'))));
  }

  // Saha çıkış grubunun QR kodunu gösterir (güvenlikte okutulur) — Görev Formu QR kalıbı
  function showExitQr(g) {
    modal({
      title: 'Saha Çıkışı · QR',
      body: h('div', null,
        h('div', { class: 'qr-box' }, qrSvgEl(g.pass_token, { cell: 5, margin: 2 })),
        h('p', { class: 'small muted', style: { textAlign: 'center' } }, 'Fabrika çıkışında güvenliğe okutun.'),
        h('dl', { class: 'duty-kv' },
          h('dt', null, 'Araç'), h('dd', null, g.vehicle_plate || 'Araçsız / kendi aracı'),
          h('dt', null, 'Personel'), h('dd', null, g.people_names || '—'),
          h('dt', null, 'Gideceği yer'), h('dd', null, g.destination || '—'))),
      actions: [{ label: 'Kapat', class: 'primary' }],
    });
  }

  async function start() {
    const when = dateTimeInput({ min: t.created_at });
    modal({
      title: tr('Göreve başlat — {code}', { code: t.code }),
      body: h('div', null, h('div', { class: 'alert warn' }, h('b', null, 'Başlamadan önce'), h('ul', null, START_WARNINGS.map(w => h('li', null, w)))),
        field('Başlama zamanı', when)),
      actions: [{ label: 'Vazgeç' }, {
        label: 'Görevi Başlat', class: 'primary',
        onClick: async () => { await api.post(`/api/field/tasks/${id}/start`, { at: when.getValue() }); toast('Görev başladı'); await load(); },
      }],
    });
  }
  async function cancel() {
    if (!await confirmDialog('Görevi iptal et', tr('{code} iptal edilsin mi? Uçaklar depoya geri döner.', { code: t.code }), { okLabel: 'İptal Et', danger: true })) return;
    try { await api.post(`/api/field/tasks/${id}/cancel`); toast('Görev iptal edildi'); await load(); } catch (err) { toastError(err); }
  }
  function finish(success) {
    const when = dateTimeInput({ min: t.started_at });
    modal({
      title: success ? 'Başarılı tamamla' : 'Başarısız tamamla',
      body: h('div', null,
        h('p', { style: { marginTop: 0 } }, tr('{code} görevi {result} olarak kapatılsın mı? ', { code: t.code, result: success ? 'başarılı' : 'başarısız' })
          + tr('Şu ana kadarki süre: {dur}', { dur: fmtDuration(secondsSince(t.started_at)) })),
        field('Bitiş zamanı', when)),
      actions: [{ label: 'Vazgeç' }, {
        label: 'Tamamla', class: success ? 'success' : 'danger',
        onClick: async () => { await api.post(`/api/field/tasks/${id}/finish`, { success, at: when.getValue() }); toast('Görev tamamlandı'); await load(); },
      }],
    });
  }

  clear(view, head, info, tabSeg, body);
  await load();
  every(8000, () => { if (tab === 'flights' && t.flights.some(f => f.log_status === 'ISLENIYOR')) load().catch(() => {}); });
  every(5000, () => { if (tab === 'watch' && !document.querySelector('.modal-back')) drawWatch(true); });   // izleyen listesi canlı tazelenir (pencere açıkken değil)
}

// ---------- Görev yerleri ve araçlar ----------
async function renderPlaces(view, ctx, kind) {
  const canEdit = ctx.user.roles.some(r => ['Sistem Yöneticisi', 'Saha Sorumlusu', 'Şoför'].includes(r));
  const box = h('div', { class: 'card card-pad' });
  const stats = statStrip();
  const isLoc = kind === 'locations';
  const load = async () => {
    const rows = await api.get(`/api/field/${kind}`);
    const top = [...rows].sort((a, b) => b.task_count - a.task_count)[0];
    stats.set(isLoc ? [
      { icon: 'field', label: 'Görev yeri', value: rows.length, sub: tr('aktif {n}', { n: rows.filter(l => l.active).length }) },
      { icon: 'radar', label: 'En çok gidilen yer', value: top?.task_count || 0, sub: top?.name || '—' },
    ] : [
      { icon: 'fleet', label: 'Araç', value: rows.length, sub: tr('aktif {n}', { n: rows.filter(v => v.active).length }) },
      { icon: 'radar', label: 'En çok kullanılan araç', value: top?.task_count || 0, sub: top?.plate || '—' },
    ]);
    if (isLoc) drawList(box, 'Görev yerleri', rows, { key: 'name', label: 'Görev yeri adı', path: 'locations', noun: 'görev yeri' });
    else drawList(box, 'Araçlar', rows, { key: 'plate', label: 'Plaka', path: 'vehicles', noun: 'araç', mono: true });
  };
  function drawList(box, title, rows, o) {
    const name = h('input', { class: `input ${o.mono ? 'mono' : ''}`, placeholder: o.label });
    const desc = h('input', { class: 'input', placeholder: 'Açıklama (isteğe bağlı)' });
    const q = h('input', { class: 'input', type: 'search', placeholder: tr('{title} içinde ara…', { title }) });
    const tbody = h('tbody');
    const payload = r => ({ [o.key]: r[o.key], description: r.description, active: !!r.active });
    const toggle = async r => {
      try { await api.put(`/api/field/${o.path}/${r.id}`, { ...payload(r), active: !r.active }); await load(); } catch (err) { toastError(err); }
    };
    const remove = async r => {
      if (!await confirmDialog('Sil', tr('{name} silinsin mi?', { name: r[o.key] }), { okLabel: 'Sil', danger: true })) return;
      try { await api.del(`/api/field/${o.path}/${r.id}`); toast('Silindi'); await load(); } catch (err) { toastError(err); }
    };
    const edit = r => {
      const n = h('input', { class: `input ${o.mono ? 'mono' : ''}`, value: r[o.key] });
      const d = h('input', { class: 'input', value: r.description || '' });
      modal({
        title: tr('{name} — düzenle', { name: r[o.key] }),
        body: h('div', null, field(o.label, n), field('Açıklama', d)),
        actions: [{ label: 'Vazgeç' }, {
          label: 'Kaydet', class: 'primary',
          onClick: async () => {
            await api.put(`/api/field/${o.path}/${r.id}`, { ...payload(r), [o.key]: n.value, description: d.value || null });
            toast('Kaydedildi');
            await load();
          },
        }],
      });
    };
    const draw = () => clear(tbody, rows.filter(r => matches(q.value, r[o.key], r.description)).map(r => h('tr', null,
      h('td', null, h('b', { class: o.mono ? 'mono' : '' }, r[o.key]), r.description ? h('div', { class: 'small muted' }, r.description) : null),
      h('td', null, r.active ? h('span', { class: 'badge green' }, 'Aktif') : h('span', { class: 'badge gray' }, 'Pasif')),
      h('td', null, r.task_count),
      h('td', { class: 'num' }, canEdit ? [
        h('button', { class: 'btn sm ghost', onclick: () => edit(r) }, 'Düzenle'),
        h('button', { class: 'btn sm ghost', onclick: () => toggle(r) }, r.active ? 'Pasife al' : 'Aktifleştir'),
        h('button', { class: 'btn sm ghost', onclick: () => remove(r) }, 'Sil')] : null))));
    q.addEventListener('input', draw);
    const add = h('button', { class: 'btn primary' }, svgIcon(icons.plus), 'Ekle');
    add.addEventListener('click', async () => {
      try {
        await api.post(`/api/field/${o.path}`, { [o.key]: name.value, description: desc.value || null });
        toast('Eklendi');
        await load();
      } catch (err) { toastError(err); }
    });
    clear(box, h('h2', { class: 'side-title' }, `${title} (${rows.length})`),
      canEdit ? h('div', { class: 'row', style: { alignItems: 'flex-end', marginBottom: '10px' } }, name, desc,
        h('div', { style: { flex: '0 0 auto' } }, add)) : null,
      rows.length ? [h('div', { style: { marginBottom: '8px' } }, q), h('div', { class: 'table-wrap' }, h('table', null,
        h('thead', null, h('tr', null, [o.label, 'Durum', 'Görev', ''].map(c => h('th', null, c)))), tbody))]
        : h('div', { class: 'empty' }, tr('Kayıtlı {noun} yok', { noun: o.noun })));
    draw();
  }
  clear(view, pageHead('Saha Yönetimi', { back: '#/', tabs: fieldTabs(kind) }), stats, box);
  await load();
}
